import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(
        # Set in Python too: rows written in one transaction must still sort in order.
        DateTime(timezone=True), default=lambda: datetime.now(UTC), server_default=func.now()
    )
