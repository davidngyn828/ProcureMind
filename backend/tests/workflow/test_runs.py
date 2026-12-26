import asyncio
from datetime import date

import pytest
from sqlalchemy import func, select

from app.db.models import (
    AuditEvent,
    FieldReview,
    FieldValueRow,
    LLMCall,
    PurchaseRequest,
    QuoteResultRow,
    Run,
)
from app.domain.contracts import QuoteExtraction
from app.llm.client import LLMError
from app.main import create_app
from tests.synthetic import quote_data, quote_pdf, scenarios

CLEAN = ["northwind", "contoso"]


async def make_request(client, names):
    scenario = scenarios()["demo"]
    body = {"title": "Laptops", **scenario["requirements"]}
    made = (await client.post("/api/v1/requests", json=body)).json()
    ids = {}
    for name in names:
        response = await client.post(
            f"/api/v1/requests/{made['id']}/documents",
            files={"file": (f"{name}.pdf", quote_pdf(name), "application/pdf")},
        )
        assert response.status_code == 201, response.text
        ids[name] = response.json()["id"]
    return made["id"], ids


async def view(app, client, run_id):
    await app.state.runner.wait(run_id)
    return (await client.get(f"/api/v1/runs/{run_id}")).json()


async def start(app, client, request_id, ids):
    response = await client.post(
        f"/api/v1/requests/{request_id}/runs", json={"document_ids": list(ids.values())}
    )
    assert response.status_code == 201, response.text
    return await view(app, client, response.json()["id"])


async def run_of(app, client, names):
    request_id, ids = await make_request(client, names)
    return request_id, ids, await start(app, client, request_id, ids)


def action(ids, name, type_, **more):
    return {"document_id": ids[name], "type": type_, "reason": "checked", **more}


async def review(app, client, run_id, actions):
    response = await client.post(f"/api/v1/runs/{run_id}/review", json={"actions": actions})
    if response.status_code != 200:
        return response
    return await view(app, client, run_id)


async def decide(client, run, decision="approve", **more):
    body = {"decision": decision, "reason": "agreed", **more}
    return await client.post(f"/api/v1/runs/{run['id']}/approval", json=body)


def order(run, ids):
    names = {v: k for k, v in ids.items()}
    return [names[r["document_id"]] for r in run["results"] if r["eligible"]]


def document(run, document_id):
    return next(d for d in run["documents"] if d["id"] == document_id)


async def test_clean_quotes_reach_approval(app, requester_client):
    _, ids, run = await run_of(app, requester_client, CLEAN)
    assert run["status"] == "awaiting_approval"
    assert order(run, ids) == CLEAN
    assert run["explanation"]["summary"]
    field = next(
        f for f in document(run, ids["northwind"])["fields"]
        if f["path"] == "line_items[0].unit_price"
    )
    assert (field["value"], field["status"], field["page"]) == ("580.00", "verified", 1)
    assert field["boxes"]


async def test_demo_stops_for_one_review_then_ranks(app, requester_client):
    scenario = scenarios()["demo"]
    _, ids, run = await run_of(app, requester_client, scenario["documents"])
    assert run["status"] == "needs_review"
    assert run["results"] == []
    assert document(run, ids["initech"])["review_items"] == [
        {"code": "totals_disagree", "path": "stated_total"}
    ]
    actions = [{**r, "document_id": ids[r["document_id"]]} for r in scenario["reviews"]]
    run = await review(app, requester_client, run["id"], actions)
    assert run["status"] == "awaiting_approval"
    assert order(run, ids) == scenario["expected_order"]


async def test_partial_review_stays_in_review(app, requester_client):
    _, ids, run = await run_of(
        app, requester_client, ["initech", "massive-partial-quantity"]
    )
    run = await review(
        app, requester_client, run["id"],
        [action(ids, "initech", "acknowledge", code="totals_disagree")],
    )
    assert run["status"] == "needs_review"
    assert document(run, ids["initech"])["review_items"] == []
    assert document(run, ids["massive-partial-quantity"])["review_items"]


async def test_correction_keeps_the_original(app, requester_client, users, db_session):
    _, ids, run = await run_of(app, requester_client, ["aperture-no-warranty"])
    run = await review(
        app, requester_client, run["id"],
        [action(ids, "aperture-no-warranty", "correct",
                path="line_items[0].warranty", value="36 months")],
    )
    assert run["status"] == "awaiting_approval"
    stored = await db_session.scalar(
        select(FieldValueRow).where(FieldValueRow.path == "line_items[0].warranty")
    )
    assert (stored.status, stored.value) == ("not_found", None)
    entry = await db_session.scalar(select(FieldReview))
    assert (entry.user_id, entry.reason) == (users["requester"].id, "checked")


@pytest.mark.parametrize(
    "extra",
    [
        {"type": "confirm", "path": "line_items[0].warranty"},
        {"type": "correct", "path": "line_items[0].warranty", "value": "lifetime"},
        {"type": "retry"},
    ],
)
async def test_impossible_review_actions_are_422(app, requester_client, extra):
    _, ids, run = await run_of(app, requester_client, ["aperture-no-warranty"])
    body = {"document_id": ids["aperture-no-warranty"], "reason": "x", **extra}
    response = await review(app, requester_client, run["id"], [body])
    assert response.status_code == 422


async def test_one_failed_extraction_can_be_retried(app, requester_client, llm, db_session):
    good = llm.handler
    broken = quote_data("contoso")["extraction"]["line_items"][0]["model"]["raw_text"]

    def flaky(system, content, output):
        result = good(system, content, output)
        if output is QuoteExtraction and result.vendor_name.raw_text == "Contoso Devices":
            raise LLMError("refusal")
        return result

    assert broken
    llm.handler = flaky
    _, ids, run = await run_of(app, requester_client, CLEAN)
    assert run["status"] == "needs_review"
    assert document(run, ids["contoso"])["status"] == "failed"
    assert document(run, ids["northwind"])["status"] == "extracted"
    outcomes = sorted((await db_session.scalars(select(LLMCall.outcome))).all())
    assert outcomes == ["ok", "refusal"]

    llm.handler = good
    run = await review(app, requester_client, run["id"], [action(ids, "contoso", "retry")])
    assert run["status"] == "awaiting_approval"
    assert document(run, ids["contoso"])["status"] == "extracted"


async def test_nothing_left_can_only_be_rejected(app, requester_client, approver_client):
    _, ids, run = await run_of(app, requester_client, ["initech"])
    run = await review(app, requester_client, run["id"], [action(ids, "initech", "exclude")])
    assert run["status"] == "awaiting_approval"
    assert run["results"] == [] and run["explanation"] is None
    approve = await decide(approver_client, run, document_id=ids["initech"])
    assert approve.status_code == 409
    assert (await decide(approver_client, run, "reject")).status_code == 200


async def test_restart_mid_run_finishes_without_duplicates(
    app, settings, requester_client, llm, db_session
):
    good = llm.handler
    stuck = asyncio.Event()

    async def hang_on_contoso(system, content, output):
        result = good(system, content, output)
        if output is QuoteExtraction and result.vendor_name.raw_text == "Contoso Devices":
            stuck.set()
            await asyncio.Event().wait()
        return result

    llm.handler = hang_on_contoso
    request_id, ids = await make_request(requester_client, CLEAN)
    run_id = (
        await requester_client.post(
            f"/api/v1/requests/{request_id}/runs", json={"document_ids": list(ids.values())}
        )
    ).json()["id"]
    await asyncio.wait_for(stuck.wait(), 10)
    for _ in range(200):
        if await db_session.scalar(select(func.count()).select_from(FieldValueRow)):
            break
        await asyncio.sleep(0.02)
    await app.state.runner.shutdown()

    llm.handler = good
    llm.calls.clear()
    second = create_app(settings, llm)
    async with second.router.lifespan_context(second):
        await second.state.runner.wait(run_id)
    assert (await db_session.get(Run, run_id, populate_existing=True)).status == (
        "awaiting_approval"
    )
    extractions = [c for c in llm.calls if c.output is QuoteExtraction]
    assert len(extractions) == 1  # only the unfinished document
    rows = (await db_session.execute(select(FieldValueRow.extraction_id, FieldValueRow.path))).all()
    assert len(rows) == len(set(rows))
    assert await db_session.scalar(select(func.count()).select_from(QuoteResultRow)) == 2
    purposes = (await db_session.scalars(select(LLMCall.purpose))).all()
    assert sorted(purposes) == ["explanation", "extraction", "extraction"]


async def test_same_file_is_not_extracted_twice(app, requester_client, approver_client, llm):
    request_id, ids, run = await run_of(app, requester_client, CLEAN)
    await decide(approver_client, run, "reject")
    llm.calls.clear()
    again = await start(app, requester_client, request_id, ids)
    assert again["status"] == "awaiting_approval"
    assert [c.output for c in llm.calls if c.output is QuoteExtraction] == []


async def test_only_one_active_run(app, requester_client):
    request_id, ids, _ = await run_of(app, requester_client, CLEAN)
    second = await requester_client.post(
        f"/api/v1/requests/{request_id}/runs", json={"document_ids": list(ids.values())}
    )
    assert second.status_code == 409


async def test_approve_closes_the_request_once(
    app, requester_client, approver_client, db_session
):
    request_id, ids, run = await run_of(app, requester_client, CLEAN)
    response = await decide(approver_client, run, document_id=ids["northwind"])
    assert response.status_code == 200, response.text
    assert (await decide(approver_client, run, document_id=ids["northwind"])).status_code == 409
    done = await view(app, approver_client, run["id"])
    assert done["status"] == "approved"
    assert done["approval"]["approver_email"] == "approver@example.com"
    row = await db_session.get(PurchaseRequest, request_id)
    assert row.status == "closed"
    events = (await db_session.scalars(select(AuditEvent.event))).all()
    for expected in ("run.started", "extraction.completed", "ranking.computed",
                     "explanation.completed", "run.approved", "report.ready"):
        assert expected in events


async def test_reject_leaves_the_request_open(app, requester_client, approver_client, db_session):
    request_id, _, run = await run_of(app, requester_client, CLEAN)
    assert (await decide(approver_client, run, "reject")).status_code == 200
    assert (await db_session.get(PurchaseRequest, request_id)).status == "open"


async def test_who_may_approve(app, requester_client, approver_client, users, db_session):
    request_id, ids, run = await run_of(app, requester_client, CLEAN)
    assert (await decide(requester_client, run, document_id=ids["northwind"])).status_code == 403
    row = await db_session.get(PurchaseRequest, request_id)
    row.created_by = users["approver"].id
    await db_session.commit()
    assert (await decide(approver_client, run, document_id=ids["northwind"])).status_code == 403


async def test_choice_is_validated(app, requester_client, approver_client):
    _, ids, run = await run_of(app, requester_client, ["northwind", "contoso", "fabrikam"])
    no_reason = await decide(approver_client, run, document_id=ids["contoso"], reason=" ")
    assert no_reason.status_code == 422
    assert (await decide(approver_client, run)).status_code == 422
    over_budget = await decide(approver_client, run, document_id=ids["fabrikam"])
    assert over_budget.status_code == 409
    second_best = await decide(approver_client, run, document_id=ids["contoso"])
    assert second_best.status_code == 200


async def test_quote_that_expired_since_the_run_cannot_be_approved(
    app, requester_client, approver_client
):
    _, ids, run = await run_of(app, requester_client, CLEAN)
    app.state.today = lambda: date(2031, 1, 1)
    response = await decide(approver_client, run, document_id=ids["northwind"])
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "expired"


class Crash(BaseException):
    """The process dying: not an error the application gets to handle."""


async def crash_at(app, requester_client, names, method, matches):
    """Start a run and kill it when the checkpointer is about to store a matching write."""
    saver = app.state.runner.graph.checkpointer
    real = {name: getattr(saver, name) for name in ("aput", "aput_writes")}
    crashed = asyncio.Event()

    def dying(name):
        async def call(*args, **kwargs):
            # A dead process stores nothing more, through either method.
            if crashed.is_set() or (name == method and matches(*args)):
                crashed.set()
                raise Crash
            return await real[name](*args, **kwargs)

        return call

    for name in real:
        setattr(saver, name, dying(name))
    request_id, ids = await make_request(requester_client, names)
    run_id = (
        await requester_client.post(
            f"/api/v1/requests/{request_id}/runs", json={"document_ids": list(ids.values())}
        )
    ).json()["id"]
    await asyncio.wait([app.state.runner.tasks[run_id]], timeout=20)
    assert crashed.is_set()
    for name, original in real.items():
        setattr(saver, name, original)
    app.state.runner.tasks.clear()
    return ids, run_id


async def test_restart_after_a_step_finished_but_was_not_checkpointed(
    app, settings, requester_client, llm, db_session
):
    _, run_id = await crash_at(
        app, requester_client, CLEAN, "aput",
        lambda config, checkpoint, metadata, versions: metadata.get("step") == 1,
    )
    second = create_app(settings, llm)
    async with second.router.lifespan_context(second):
        await second.state.runner.wait(run_id)
    run = await db_session.get(Run, run_id, populate_existing=True)
    assert run.status == "awaiting_approval"


async def test_review_still_works_after_a_crash_while_flagging(app, requester_client):
    ids, run_id = await crash_at(
        app, requester_client, ["initech"], "aput_writes",
        lambda config, writes, *rest: any(channel == "branch:to:review" for channel, _ in writes),
    )
    run = await review(
        app, requester_client, run_id,
        [action(ids, "initech", "acknowledge", code="totals_disagree")],
    )
    assert run["status"] == "awaiting_approval"


async def test_an_error_after_the_decision_keeps_the_decision(
    app, requester_client, approver_client, monkeypatch
):
    from app.orchestration import graph

    _, ids, run = await run_of(app, requester_client, CLEAN)
    real = graph.record

    async def broken(session, *, event, **more):
        if event == "report.ready":
            raise RuntimeError("disk full")
        return await real(session, event=event, **more)

    monkeypatch.setattr(graph, "record", broken)
    assert (await decide(approver_client, run, document_id=ids["northwind"])).status_code == 200
    assert (await view(app, approver_client, run["id"]))["status"] == "approved"


async def checked_run(app, client, names):
    request_id, ids = await make_request(client, names)
    response = await client.post(
        f"/api/v1/requests/{request_id}/runs",
        json={"document_ids": list(ids.values()), "check_values": True},
    )
    assert response.status_code == 201, response.text
    return ids, await view(app, client, response.json()["id"])


def field_of(run, document_id, path):
    return next(f for f in document(run, document_id)["fields"] if f["path"] == path)


async def test_a_requester_can_correct_a_value_that_passed_verification(
    app, requester_client, approver_client
):
    price = "line_items[0].unit_price"
    ids, run = await checked_run(app, requester_client, CLEAN)
    assert (run["status"], run["check_values"]) == ("needs_review", True)
    assert all(d["review_items"] == [] for d in run["documents"])
    run = await review(
        app, requester_client, run["id"],
        [action(ids, "northwind", "correct", path=price, value="$590.00")],
    )
    # The new price no longer adds up to the quote's printed total, so that is asked about.
    assert run["status"] == "needs_review"
    assert [i["code"] for i in document(run, ids["northwind"])["review_items"]] == [
        "totals_disagree"
    ]
    run = await review(
        app, requester_client, run["id"],
        [action(ids, "northwind", "acknowledge", code="totals_disagree")],
    )
    assert (run["status"], run["check_values"]) == ("awaiting_approval", False)
    used = next(r for r in run["results"] if r["document_id"] == ids["northwind"])
    assert used["unit_price"] == "590.00"

    # Who changed it, why, and what the document said stay visible.
    changed = field_of(run, ids["northwind"], price)
    assert changed["review"] == {
        "action": "correct", "by": "requester@example.com", "reason": "checked",
        "original": "$580.00",
    }
    await decide(approver_client, run, "reject")
    report = (await approver_client.get(f"/api/v1/runs/{run['id']}/report")).text
    assert "corrected by requester@example.com" in report and "$580.00" in report


async def test_values_can_be_checked_and_accepted_unchanged(app, requester_client):
    _, run = await checked_run(app, requester_client, CLEAN)
    run = await review(app, requester_client, run["id"], [])
    assert run["status"] == "awaiting_approval"


async def test_an_empty_review_is_refused_when_something_is_flagged(app, requester_client):
    _, run = await checked_run(app, requester_client, ["initech"])
    response = await review(app, requester_client, run["id"], [])
    assert response.status_code == 422


async def test_the_result_names_the_price_that_was_used(app, requester_client):
    _, ids, run = await run_of(app, requester_client, ["umbrella-tiers"])
    result = run["results"][0]
    assert ".price_tiers[" in result["price_path"]
    assert field_of(run, ids["umbrella-tiers"], result["price_path"])["value"] == (
        result["unit_price"]
    )


async def test_a_failed_extraction_logs_why(app, requester_client, llm, caplog):
    def refuse(system, content, output):
        raise LLMError("api", "HTTP 400: Schema is too complex")

    llm.handler = refuse
    await run_of(app, requester_client, ["northwind"])
    logged = [r.__dict__.get("detail", "") for r in caplog.records]
    assert any("Schema is too complex" in d for d in logged)
