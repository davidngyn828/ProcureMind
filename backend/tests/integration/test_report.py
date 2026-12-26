
from tests.workflow.test_runs import CLEAN, decide, run_of


async def test_report_of_an_approved_run(app, requester_client, approver_client):
    _, ids, run = await run_of(app, requester_client, CLEAN)
    early = await requester_client.get(f"/api/v1/runs/{run['id']}/report")
    assert early.status_code == 409
    await decide(approver_client, run, document_id=ids["northwind"], reason="Best value")

    response = await requester_client.get(f"/api/v1/runs/{run['id']}/report")
    assert response.headers["content-type"].startswith("text/html")
    assert "script-src" not in response.headers["content-security-policy"]
    assert "default-src 'none'" in response.headers["content-security-policy"]
    html = response.text
    for expected in ("Northwind Systems", "Contoso Devices", "285200.00", "286000.00",
                     "Approved", "Best value", "approver@example.com",
                     "Unit price: $580.00", "page 1", "run.approved"):
        assert expected in html, expected
    assert "<script" not in html


async def test_vendor_text_is_escaped(app, requester_client, approver_client, db_session):
    from sqlalchemy import select

    from app.db.models import QuoteResultRow

    _, _, run = await run_of(app, requester_client, CLEAN)
    await decide(approver_client, run, "reject")
    row = (await db_session.scalars(select(QuoteResultRow))).first()
    row.payload = {**row.payload, "vendor_name": "<script>alert(1)</script>"}
    await db_session.commit()
    html = (await requester_client.get(f"/api/v1/runs/{run['id']}/report")).text
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


async def test_audit_events_are_in_time_order(app, requester_client, client):
    _, _, run = await run_of(app, requester_client, CLEAN)
    events = (await requester_client.get(f"/api/v1/runs/{run['id']}/audit")).json()
    assert events[0]["event"] == "run.started"
    assert events[0]["actor_email"] == "requester@example.com"
    assert [e["at"] for e in events] == sorted(e["at"] for e in events)
    client.cookies.clear()
    assert (await client.get(f"/api/v1/runs/{run['id']}/audit")).status_code == 401
