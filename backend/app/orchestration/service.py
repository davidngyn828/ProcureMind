"""What people can do to a run."""

import uuid
from dataclasses import asdict
from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.requests import ensure_editable, find_request
from app.audit.log import record
from app.db.models import (
    Approval,
    Document,
    FieldReview,
    PurchaseRequest,
    QuoteResultRow,
    Ranking,
    Recommendation,
    Run,
    RunDocument,
    User,
)
from app.domain.review import ReviewAction, ReviewError
from app.orchestration.store import load_documents, requirements_of, review_row

REQUIREMENT_FIELDS = (
    "quantity", "min_ram_gb", "min_storage_gb", "min_warranty_months", "currency",
    "max_delivery_days", "weights",
)


def refuse(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


async def find_run(session: AsyncSession, run_id: uuid.UUID, *, lock: bool = False) -> Run:
    run = await session.get(Run, run_id, with_for_update=lock or None)
    if run is None:
        raise HTTPException(404, "No such run")
    return run


async def start_run(
    session: AsyncSession, request_id: uuid.UUID, document_ids: list[uuid.UUID], user: User,
    *, check_values: bool = False,
) -> Run:
    row = await find_request(session, request_id, lock=True)
    await ensure_editable(session, row)
    wanted = set(document_ids)
    owned = set(
        await session.scalars(select(Document.id).where(Document.request_id == row.id))
    )
    if not wanted or not wanted <= owned:
        raise refuse(422, "documents", "Choose at least one document attached to this request")
    requirements = {name: getattr(row, name) for name in REQUIREMENT_FIELDS}
    requirements["budget_per_unit"] = str(row.budget_per_unit)
    run = Run(id=uuid.uuid4(), request_id=row.id, status="processing", requirements=requirements,
              check_values=check_values)
    session.add(run)
    row.status = "open"
    try:
        await session.flush()
    except IntegrityError as error:
        raise refuse(409, "active_run", "A run is in progress for this request") from error
    session.add_all(RunDocument(run_id=run.id, document_id=d) for d in wanted)
    await record(session, event="run.started", run_id=run.id, request_id=row.id, actor_id=user.id,
                 data={"document_ids": sorted(str(d) for d in wanted),
                       "requirements": requirements})
    await session.commit()
    return run


async def submit_review(
    session: AsyncSession, run_id: uuid.UUID, actions: list[ReviewAction], user: User
) -> bool:
    """Store the reviewer's actions. True when the run should continue."""
    run = await find_run(session, run_id, lock=True)
    if run.status != "needs_review":
        raise refuse(409, "not_in_review", "This run is not waiting for review")
    documents = {d.document.id: d for d in await load_documents(session, run.id)}
    req = requirements_of(run)
    # "I looked and have nothing to change" is only an answer when nothing is flagged.
    if not actions and (not run.check_values or any(d.items(req) for d in documents.values())):
        raise refuse(422, "no_actions", "Nothing to apply")

    for action in actions:
        state = documents.get(action.document_id)
        if state is None:
            raise refuse(422, "unknown_document", "That document is not part of this run")
        status = state.link.status
        if not action.reason.strip():
            raise refuse(422, "reason", "A reason is required")
        if status == "excluded":
            raise refuse(422, "excluded", "That document was already excluded")
        if action.type == "retry":
            if status != "failed":
                raise refuse(422, "retry", "Only a failed document can be retried")
            state.link.status = "pending"
        elif action.type == "exclude":
            state.link.status, state.link.exclude_reason = "excluded", action.reason
        else:
            if status != "extracted":
                raise refuse(422, "not_extracted", "That document has no values to review")
            try:
                outcome = state.reviewed([action])
            except ReviewError as error:
                raise refuse(422, "review", str(error)) from error
            state.actions.append(action)
            state.link.line_index = outcome.line_index
        session.add(review_row(run.id, user.id, action))
        await record(session, event=f"review.{action.type}", run_id=run.id,
                     request_id=run.request_id, actor_id=user.id,
                     data=action.model_dump(mode="json", exclude_none=True))
        await session.flush()

    states = documents.values()
    retrying = any(s.link.status == "pending" for s in states)
    proceed = retrying or not any(s.items(req) for s in states)
    if proceed:
        run.status = "processing"
        if not retrying:  # a retried quote has not been looked at yet
            run.check_values = False
    await session.commit()
    return proceed


async def results_of(session: AsyncSession, run_id: uuid.UUID) -> tuple[Ranking | None, list[dict]]:
    ranking = await session.scalar(select(Ranking).where(Ranking.run_id == run_id))
    if ranking is None:
        return None, []
    rows = await session.scalars(
        select(QuoteResultRow).where(QuoteResultRow.ranking_id == ranking.id)
    )
    results = sorted(
        (r.payload for r in rows),
        key=lambda q: (q["rank"] is None, q["rank"] or 0, q["vendor_name"]),
    )
    return ranking, results


async def decide(
    session: AsyncSession, run_id: uuid.UUID, decision: str, document_id: uuid.UUID | None,
    reason: str, user: User, today: date,
) -> None:
    run = await find_run(session, run_id, lock=True)
    request = await session.get(PurchaseRequest, run.request_id, with_for_update=True)
    if request.created_by == user.id:
        raise refuse(403, "own_request", "You cannot approve your own request")
    if run.status != "awaiting_approval":
        raise refuse(409, "not_awaiting", "This run is not waiting for a decision")
    if not reason.strip():
        raise refuse(422, "reason", "A reason is required")

    if decision == "approve":
        if document_id is None:
            raise refuse(422, "document", "Choose the quote to approve")
        _, results = await results_of(session, run.id)
        chosen = next((r for r in results if r["document_id"] == str(document_id)), None)
        if chosen is None or not chosen["eligible"]:
            raise refuse(409, "ineligible", "That quote is not eligible")
        if chosen["valid_until"] and date.fromisoformat(chosen["valid_until"]) < today:
            raise refuse(409, "expired", "That quote has expired; reject and start a new run")
        run.status, request.status = "approved", "closed"
    else:
        document_id = None
        run.status = "rejected"

    session.add(Approval(run_id=run.id, user_id=user.id, decision=decision,
                         document_id=document_id, reason=reason.strip()))
    await record(session, event=f"run.{run.status}", run_id=run.id, request_id=run.request_id,
                 actor_id=user.id,
                 data={"document_id": document_id and str(document_id), "reason": reason.strip()})
    await session.commit()


async def review_history(session: AsyncSession, run_id: uuid.UUID) -> dict:
    """The last thing a person did to each value, by (document, path)."""
    rows = await session.execute(
        select(FieldReview, User.email)
        .join(User, User.id == FieldReview.user_id)
        .where(FieldReview.run_id == run_id, FieldReview.path.is_not(None))
        .order_by(FieldReview.created_at)
    )
    return {(entry.document_id, entry.path): (entry, email) for entry, email in rows.all()}


def _review_of(reviews: dict, state, path: str) -> dict | None:
    if (state.document.id, path) not in reviews:
        return None
    entry, email = reviews[(state.document.id, path)]
    original = state.extracted_fields.get(path)
    return {
        "action": entry.action, "by": email, "reason": entry.reason,
        "original": original.raw_text if original else None,
    }


async def view(session: AsyncSession, run_id: uuid.UUID) -> dict:
    run = await find_run(session, run_id)
    req = requirements_of(run)
    reviews = await review_history(session, run.id)
    documents = []
    for state in await load_documents(session, run.id):
        status = state.link.status
        fields = state.reviewed().fields if status == "extracted" else {}
        items = [] if status == "excluded" else state.items(req)
        documents.append({
            "id": state.document.id,
            "filename": state.document.filename,
            "status": status,
            "line_index": state.link.line_index,
            "exclude_reason": state.link.exclude_reason,
            "fields": [
                {**asdict(f), "review": _review_of(reviews, state, f.path)}
                for f in fields.values()
            ],
            "review_items": items,
        })
    ranking, results = await results_of(session, run.id)
    explanation = None
    if ranking:
        explanation = await session.scalar(
            select(Recommendation.payload).where(Recommendation.ranking_id == ranking.id)
        )
    row = (
        await session.execute(
            select(Approval, User.email)
            .join(User, User.id == Approval.user_id)
            .where(Approval.run_id == run.id)
        )
    ).first()
    approval = None
    if row:
        entry, email = row
        approval = {
            "decision": entry.decision, "document_id": entry.document_id, "reason": entry.reason,
            "approver_email": email, "at": entry.created_at.isoformat(),
        }
    return {
        "id": run.id, "request_id": run.request_id, "status": run.status, "error": run.error,
        "check_values": run.check_values, "requirements": run.requirements,
        "as_of": ranking and ranking.as_of,
        "documents": documents, "results": results, "explanation": explanation,
        "approval": approval,
    }
