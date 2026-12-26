import pytest
from sqlalchemy import select

from app.db.models import AuditEvent, PurchaseRequest, Run, RunDocument
from tests.synthetic import quote_pdf

NEW = {
    "title": "Laptops", "quantity": 500, "min_ram_gb": 16, "min_storage_gb": 512,
    "min_warranty_months": 36, "budget_per_unit": "600", "currency": "usd",
}


async def create(client, **changes):
    response = await client.post("/api/v1/requests", json={**NEW, **changes})
    assert response.status_code == 201, response.text
    return response.json()


async def upload(client, request_id, data, name="quote.pdf"):
    return await client.post(
        f"/api/v1/requests/{request_id}/documents",
        files={"file": (name, data, "application/pdf")},
    )


async def test_create_starts_as_draft_with_default_weights(requester_client, db_session):
    body = await create(requester_client)
    assert body["status"] == "draft"
    assert body["currency"] == "USD"
    assert body["weights"] == {
        "price": "0.60", "delivery": "0.20", "warranty": "0.10", "payment": "0.10",
    }
    assert (await db_session.scalar(select(AuditEvent.event))) == "request.created"


@pytest.mark.parametrize(
    "changes",
    [
        {"weights": {"price": "0.5", "delivery": "0.2", "warranty": "0.1", "payment": "0.1"}},
        {"weights": {"price": "1.2", "delivery": "-0.2", "warranty": "0", "payment": "0"}},
        {"quantity": 0},
        {"budget_per_unit": "0"},
        {"title": "  "},
        {"currency": "dollars"},
    ],
)
async def test_invalid_requests_are_rejected(requester_client, changes):
    response = await requester_client.post("/api/v1/requests", json={**NEW, **changes})
    assert response.status_code == 422


async def test_approver_reads_but_cannot_create(requester_client, approver_client):
    made = await create(requester_client)
    assert (await approver_client.post("/api/v1/requests", json=NEW)).status_code == 403
    assert [r["id"] for r in (await approver_client.get("/api/v1/requests")).json()] == [made["id"]]
    assert (await approver_client.get(f"/api/v1/requests/{made['id']}")).status_code == 200


async def test_patch_is_blocked_during_a_run_and_after_closing(requester_client, db_session):
    made = await create(requester_client)
    url = f"/api/v1/requests/{made['id']}"
    changed = await requester_client.patch(url, json={"quantity": 400})
    assert (changed.status_code, changed.json()["quantity"]) == (200, 400)

    run = Run(request_id=made["id"], status="needs_review", requirements={})
    db_session.add(run)
    await db_session.commit()
    assert (await requester_client.patch(url, json={"quantity": 1})).status_code == 409
    response = await upload(requester_client, made["id"], quote_pdf("contoso"))
    assert response.status_code == 409

    run.status = "rejected"
    await db_session.commit()
    assert (await requester_client.patch(url, json={"quantity": 1})).status_code == 200

    row = await db_session.get(PurchaseRequest, run.request_id)
    row.status = "closed"
    await db_session.commit()
    assert (await requester_client.patch(url, json={"quantity": 2})).status_code == 409


async def test_upload_and_reading_the_file(requester_client, client):
    made = await create(requester_client)
    data = quote_pdf("northwind")
    response = await upload(requester_client, made["id"], data, "../../evil.pdf")
    assert response.status_code == 201
    document = response.json()
    assert (document["pages"], document["filename"]) == (1, "evil.pdf")

    file = await requester_client.get(f"/api/v1/documents/{document['id']}/file")
    assert file.content == data
    page = await requester_client.get(f"/api/v1/documents/{document['id']}/pages/1")
    assert page.headers["content-type"] == "image/png"
    missing = await requester_client.get(f"/api/v1/documents/{document['id']}/pages/2")
    assert missing.status_code == 404

    client.cookies.clear()
    for suffix in ("file", "pages/1"):
        anonymous = await client.get(f"/api/v1/documents/{document['id']}/{suffix}")
        assert anonymous.status_code == 401


async def test_same_file_twice_is_409(requester_client):
    made = await create(requester_client)
    assert (await upload(requester_client, made["id"], quote_pdf("contoso"))).status_code == 201
    again = await upload(requester_client, made["id"], quote_pdf("contoso"), "renamed.pdf")
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "duplicate"


async def test_eleventh_file_is_409(requester_client):
    from tests.synthetic import ROOT

    made = await create(requester_client)
    names = sorted(p.stem for p in (ROOT / "quotes").glob("*.pdf"))[:11]
    codes = [
        (await upload(requester_client, made["id"], quote_pdf(n))).status_code for n in names
    ]
    assert codes == [201] * 10 + [409]


async def test_bad_pdf_is_422_with_its_code(requester_client):
    made = await create(requester_client)
    response = await upload(requester_client, made["id"], b"%PDF-1.7 junk")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "corrupt"


async def test_delete_only_unused_documents(requester_client, db_session):
    made = await create(requester_client)
    first = (await upload(requester_client, made["id"], quote_pdf("contoso"))).json()
    second = (await upload(requester_client, made["id"], quote_pdf("initech"))).json()
    run = Run(request_id=made["id"], status="rejected", requirements={})
    db_session.add(run)
    await db_session.flush()
    db_session.add(RunDocument(run_id=run.id, document_id=first["id"]))
    await db_session.commit()

    assert (await requester_client.delete(f"/api/v1/documents/{first['id']}")).status_code == 409
    assert (await requester_client.delete(f"/api/v1/documents/{second['id']}")).status_code == 204
    detail = (await requester_client.get(f"/api/v1/requests/{made['id']}")).json()
    assert [d["id"] for d in detail["documents"]] == [first["id"]]
    assert detail["runs"][0]["status"] == "rejected"


@pytest.mark.parametrize("currency,status", [("eur", 201), ("CAD", 422), ("JPY", 422)])
async def test_only_currencies_that_quotes_can_be_read_in(requester_client, currency, status):
    body = {**NEW, "currency": currency}
    assert (await requester_client.post("/api/v1/requests", json=body)).status_code == status
