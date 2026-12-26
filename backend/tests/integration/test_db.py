import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.audit.log import record
from app.db.models import PurchaseRequest, Run, User


@pytest.fixture
async def purchase_request(db_session):
    user = User(email="u@example.com", password_hash="x", role="requester")
    db_session.add(user)
    await db_session.flush()
    request = PurchaseRequest(
        created_by=user.id, title="Laptops", quantity=500, min_ram_gb=16,
        min_storage_gb=512, min_warranty_months=36, budget_per_unit=600,
        currency="USD", weights={},
    )
    db_session.add(request)
    await db_session.commit()
    return request


async def test_health(client):
    assert (await client.get("/api/v1/health")).json() == {"status": "ok"}


async def test_audit_events_cannot_change(db_session):
    await record(db_session, event="x")
    await db_session.commit()
    with pytest.raises(DBAPIError):
        await db_session.execute(text("UPDATE audit_events SET event='y'"))


async def test_only_one_active_run_per_request(db_session, purchase_request):
    db_session.add(Run(request_id=purchase_request.id, status="processing", requirements={}))
    await db_session.commit()
    db_session.add(Run(request_id=purchase_request.id, status="needs_review", requirements={}))
    with pytest.raises(IntegrityError):
        await db_session.commit()
