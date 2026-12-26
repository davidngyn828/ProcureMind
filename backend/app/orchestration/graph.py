"""The fixed route of a run. Every node can safely run twice."""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt
from sqlalchemy import select

from app.agents.decision import EXPLAIN_PROMPT_VERSION, explain
from app.agents.extraction import EXTRACT_PROMPT_VERSION, extract
from app.audit.log import record
from app.db.models import (
    Document,
    Extraction,
    FieldValueRow,
    LLMCall,
    QuoteResultRow,
    Ranking,
    Recommendation,
    Run,
    RunDocument,
)
from app.documents.pdf import inspect_pdf, locate
from app.documents.storage import load
from app.domain.comparison import build_quote, rank
from app.domain.verification import verify_extraction
from app.llm.client import LLMClient, LLMError
from app.orchestration.state import RunState
from app.orchestration.store import jsonable, load_documents, requirements_of

log = logging.getLogger("procuremind.run")


@dataclass
class Deps:
    sessions: Callable
    llm: LLMClient
    storage_dir: object
    today: Callable[[], date]


def _call(run_id, purpose, version, llm, result=None, outcome="ok", document_id=None):
    return LLMCall(
        run_id=run_id, document_id=document_id, purpose=purpose, prompt_version=version,
        model=result.model if result else llm.model,
        input_tokens=result.input_tokens if result else 0,
        output_tokens=result.output_tokens if result else 0,
        latency_ms=result.latency_ms if result else 0,
        outcome=outcome,
    )


def build_graph(deps: Deps, checkpointer):
    async def extract_document(task: dict) -> dict:
        run_id, document_id = uuid.UUID(task["run_id"]), uuid.UUID(task["document_id"])
        done = lambda extraction_id: {  # noqa: E731
            "extractions": {str(document_id): extraction_id and str(extraction_id)}
        }
        async with deps.sessions() as session:
            link = await session.scalar(
                select(RunDocument).where(
                    RunDocument.run_id == run_id, RunDocument.document_id == document_id
                )
            )
            if link.status != "pending":
                return done(link.extraction_id)
            run = await session.get(Run, run_id)
            document = await session.get(Document, document_id)
            previous = await session.scalar(
                select(Extraction.id)
                .where(
                    Extraction.sha256 == document.sha256,
                    Extraction.prompt_version == EXTRACT_PROMPT_VERSION,
                    Extraction.model == deps.llm.model,
                )
                .limit(1)
            )
            if previous:
                link.status, link.extraction_id = "extracted", previous
                await record(
                    session, event="extraction.reused", run_id=run_id, request_id=run.request_id,
                    data={"document_id": str(document_id)},
                )
                await session.commit()
                return done(previous)
            request_id, stored_name, sha256 = run.request_id, document.stored_name, document.sha256

        # No session is held open while the model reads.
        data = load(deps.storage_dir, stored_name)
        result, failure = None, None
        try:
            result = await extract(deps.llm, data)
        except LLMError as error:
            failure = error.kind
            log.warning(
                "extraction call failed", extra={"run_id": str(run_id), "detail": str(error)}
            )

        async with deps.sessions() as session:
            link = await session.scalar(
                select(RunDocument)
                .where(RunDocument.run_id == run_id, RunDocument.document_id == document_id)
                .with_for_update()
            )
            if link.status != "pending":
                return done(link.extraction_id)
            extraction_id = None
            if failure:
                link.status = "failed"
            else:
                extraction_id = uuid.uuid4()
                session.add(
                    Extraction(
                        id=extraction_id, document_id=document_id, sha256=sha256,
                        prompt_version=EXTRACT_PROMPT_VERSION, model=deps.llm.model,
                        payload=result.value.model_dump(mode="json"),
                    )
                )
                await session.flush()
                for value in verify_extraction(result.value, inspect_pdf(data)):
                    if value.quote and value.page:
                        value.boxes = locate(data, value.page, value.quote)
                    session.add(FieldValueRow(extraction_id=extraction_id, **jsonable(value)))
                link.status, link.extraction_id = "extracted", extraction_id
            session.add(
                _call(run_id, "extraction", EXTRACT_PROMPT_VERSION, deps.llm, result,
                      failure or "ok", document_id)
            )
            await record(
                session, event="extraction.failed" if failure else "extraction.completed",
                run_id=run_id, request_id=request_id,
                data={"document_id": str(document_id), **({"error": failure} if failure else {})},
            )
            await session.commit()
        log.info("extraction finished", extra={"run_id": str(run_id), "outcome": failure or "ok"})
        return done(extraction_id)

    async def join(state: RunState) -> dict:
        return {}

    def fan_out(run_id: str, document_ids) -> list[Send]:
        return [Send("extract", {"run_id": run_id, "document_id": d}) for d in document_ids]

    async def route_after_join(state: RunState) -> str:
        async with deps.sessions() as session:
            run = await session.get(Run, uuid.UUID(state["run_id"]))
            req = requirements_of(run)
            documents = await load_documents(session, run.id)
        waiting = run.check_values or any(d.items(req) for d in documents)
        return "flag_review" if waiting else "rank"

    async def flag_review(state: RunState) -> dict:
        # This can run again after a crash, when the review it asked for is already done.
        if await route_after_review(state) == "flag_review":
            async with deps.sessions() as session:
                run = await session.get(Run, uuid.UUID(state["run_id"]))
                run.status = "needs_review"
                await session.commit()
        return {"review_resolved": False}

    async def route_after_flag(state: RunState):
        target = await route_after_review(state)
        return "review" if target == "flag_review" else target

    async def review(state: RunState) -> dict:
        interrupt("review")  # the reviewer's actions are already in the database
        return {}

    async def route_after_review(state: RunState):
        async with deps.sessions() as session:
            pending = await session.scalars(
                select(RunDocument.document_id).where(
                    RunDocument.run_id == uuid.UUID(state["run_id"]),
                    RunDocument.status == "pending",
                )
            )
            retries = [str(d) for d in pending]
        if retries:
            return fan_out(state["run_id"], retries)
        return await route_after_join(state)

    async def rank_quotes(state: RunState) -> dict:
        run_id = uuid.UUID(state["run_id"])
        async with deps.sessions() as session:
            existing = await session.scalar(select(Ranking.id).where(Ranking.run_id == run_id))
            if existing:
                return {"ranking_id": str(existing), "review_resolved": True}
            run = await session.get(Run, run_id)
            req = requirements_of(run)
            quotes, inputs = [], {}
            for document in await load_documents(session, run_id):
                if document.link.status != "extracted":
                    continue
                out = document.reviewed()
                quote = build_quote(document.document.id, out.fields, req, out.line_index)
                quotes.append(quote)
                inputs[quote.document_id] = quote
            today = deps.today()
            ranking = Ranking(id=uuid.uuid4(), run_id=run_id, as_of=today)
            session.add(ranking)
            await session.flush()
            for result in rank(quotes, req, today):
                quote = inputs[result.document_id]
                details = {
                    name: getattr(quote, name)
                    for name in ("model", "unit_price", "ram_gb", "storage_gb", "warranty_months",
                                 "delivery_days", "payment_days", "valid_until", "price_path")
                }
                session.add(
                    QuoteResultRow(
                        ranking_id=ranking.id, document_id=result.document_id,
                        payload={**jsonable(result), **jsonable(details)},
                    )
                )
            await record(session, event="ranking.computed", run_id=run_id,
                         request_id=run.request_id, data={"as_of": today.isoformat()})
            await session.commit()
            return {"ranking_id": str(ranking.id), "review_resolved": True}

    async def explain_ranking(state: RunState) -> dict:
        run_id, ranking_id = uuid.UUID(state["run_id"]), uuid.UUID(state["ranking_id"])
        async with deps.sessions() as session:
            existing = await session.scalar(
                select(Recommendation.id).where(Recommendation.ranking_id == ranking_id)
            )
            if existing:
                return {"recommendation_id": str(existing)}
            run = await session.get(Run, run_id)
            rows = await session.scalars(
                select(QuoteResultRow).where(QuoteResultRow.ranking_id == ranking_id)
            )
            quotes = sorted(
                (r.payload for r in rows),
                key=lambda q: (q["rank"] is None, q["rank"] or 0, q["vendor_name"]),
            )
            facts = {"requirements": run.requirements, "quotes": quotes}
            request_id = run.request_id

        explanation, calls = None, []
        if any(q["eligible"] for q in quotes):
            explanation, calls = await explain(deps.llm, facts)

        async with deps.sessions() as session:
            recommendation = Recommendation(
                id=uuid.uuid4(), ranking_id=ranking_id,
                payload=explanation.model_dump(mode="json") if explanation else None,
            )
            session.add(recommendation)
            for result in calls:
                session.add(_call(run_id, "explanation", EXPLAIN_PROMPT_VERSION, deps.llm, result))
            await record(
                session,
                event="explanation.completed" if explanation else "explanation.skipped",
                run_id=run_id, request_id=request_id,
            )
            await session.commit()
            return {"recommendation_id": str(recommendation.id)}

    async def await_approval(state: RunState) -> dict:
        async with deps.sessions() as session:
            run = await session.get(Run, uuid.UUID(state["run_id"]))
            if run.status == "processing":
                run.status = "awaiting_approval"
                await session.commit()
        return {}

    async def approval(state: RunState) -> dict:
        interrupt("approval")
        return {}

    async def report(state: RunState) -> dict:
        async with deps.sessions() as session:
            run = await session.get(Run, uuid.UUID(state["run_id"]))
            await record(session, event="report.ready", run_id=run.id, request_id=run.request_id)
            await session.commit()
        return {}

    graph = StateGraph(RunState)
    graph.add_node("extract", extract_document)
    for name, node in (
        ("join", join), ("flag_review", flag_review), ("review", review), ("rank", rank_quotes),
        ("explain", explain_ranking), ("await_approval", await_approval),
        ("approval", approval), ("report", report),
    ):
        graph.add_node(name, node)
    graph.add_conditional_edges(
        START, lambda s: fan_out(s["run_id"], s["document_ids"]), ["extract"]
    )
    graph.add_edge("extract", "join")
    graph.add_conditional_edges("join", route_after_join, ["flag_review", "rank"])
    graph.add_conditional_edges("flag_review", route_after_flag, ["extract", "review", "rank"])
    graph.add_conditional_edges("review", route_after_review, ["extract", "flag_review", "rank"])
    graph.add_edge("rank", "explain")
    graph.add_edge("explain", "await_approval")
    graph.add_edge("await_approval", "approval")
    graph.add_edge("approval", "report")
    graph.add_edge("report", END)
    return graph.compile(checkpointer=checkpointer)
