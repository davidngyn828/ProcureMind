from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditEvent, PurchaseRequest, User

_templates = Environment(loader=FileSystemLoader(Path(__file__).parent), autoescape=True)


async def audit_trail(session: AsyncSession, run_id) -> list[dict]:
    rows = await session.execute(
        select(AuditEvent, User.email)
        .outerjoin(User, User.id == AuditEvent.actor_id)
        .where(AuditEvent.run_id == run_id)
        .order_by(AuditEvent.created_at)
    )
    return [
        {"at": e.created_at.isoformat(), "actor_email": email, "event": e.event, "data": e.data}
        for e, email in rows.all()
    ]


async def render(session: AsyncSession, view: dict) -> str:
    """`view` is the JSON form of a decided run."""
    request = await session.get(PurchaseRequest, view["request_id"])
    chosen = next(
        (r for r in view["results"] if r["document_id"] == view["approval"]["document_id"]), None
    )
    return _templates.get_template("report.html.j2").render(
        title=request.title, chosen=chosen, audit=await audit_trail(session, view["id"]), **view
    )
