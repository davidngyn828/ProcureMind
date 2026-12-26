import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditEvent


async def record(
    session: AsyncSession,
    *,
    event: str,
    request_id: uuid.UUID | None = None,
    run_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    data: dict | None = None,
) -> None:
    session.add(
        AuditEvent(
            event=event, request_id=request_id, run_id=run_id, actor_id=actor_id, data=data or {}
        )
    )
