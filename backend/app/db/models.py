import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import JSON, ForeignKey, Index, Numeric, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

ACTIVE_RUN_STATUSES = ("processing", "needs_review", "awaiting_approval")


def fk(target: str, **kwargs):
    return mapped_column(ForeignKey(target, ondelete="CASCADE"), **kwargs)


class User(Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    role: Mapped[str]


class PurchaseRequest(Base):
    __tablename__ = "purchase_requests"
    created_by: Mapped[uuid.UUID] = fk("users.id")
    title: Mapped[str]
    status: Mapped[str] = mapped_column(default="draft")
    quantity: Mapped[int]
    min_ram_gb: Mapped[int]
    min_storage_gb: Mapped[int]
    min_warranty_months: Mapped[int]
    budget_per_unit: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str]
    max_delivery_days: Mapped[int | None]
    weights: Mapped[dict] = mapped_column(JSON)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("request_id", "sha256"),)
    request_id: Mapped[uuid.UUID] = fk("purchase_requests.id", index=True)
    filename: Mapped[str]
    stored_name: Mapped[str]
    sha256: Mapped[str]
    pages: Mapped[int]


class Extraction(Base):
    __tablename__ = "extractions"
    document_id: Mapped[uuid.UUID] = fk("documents.id", index=True)
    sha256: Mapped[str] = mapped_column(index=True)
    prompt_version: Mapped[str]
    model: Mapped[str]
    payload: Mapped[dict] = mapped_column(JSON)


class FieldValueRow(Base):
    __tablename__ = "field_values"
    __table_args__ = (UniqueConstraint("extraction_id", "path"),)
    extraction_id: Mapped[uuid.UUID] = fk("extractions.id", index=True)
    path: Mapped[str]
    raw_text: Mapped[str | None]
    quote: Mapped[str | None]
    page: Mapped[int | None]
    boxes: Mapped[list] = mapped_column(JSON)
    value: Mapped[str | None]
    status: Mapped[str]


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        Index(
            "one_active_run_per_request",
            "request_id",
            unique=True,
            postgresql_where=text(
                "status IN ('processing', 'needs_review', 'awaiting_approval')"
            ),
        ),
    )
    request_id: Mapped[uuid.UUID] = fk("purchase_requests.id", index=True)
    status: Mapped[str]
    requirements: Mapped[dict] = mapped_column(JSON)
    error: Mapped[str | None]
    # The requester asked to see the values before ranking, and has not yet.
    check_values: Mapped[bool] = mapped_column(default=False)


class RunDocument(Base):
    __tablename__ = "run_documents"
    __table_args__ = (UniqueConstraint("run_id", "document_id"),)
    run_id: Mapped[uuid.UUID] = fk("runs.id", index=True)
    document_id: Mapped[uuid.UUID] = fk("documents.id")
    extraction_id: Mapped[uuid.UUID | None] = fk("extractions.id")
    status: Mapped[str] = mapped_column(default="pending")
    line_index: Mapped[int | None]
    exclude_reason: Mapped[str | None]


class FieldReview(Base):
    __tablename__ = "field_reviews"
    run_id: Mapped[uuid.UUID] = fk("runs.id", index=True)
    document_id: Mapped[uuid.UUID] = fk("documents.id")
    path: Mapped[str | None]
    action: Mapped[str]
    value: Mapped[str | None]
    reason: Mapped[str]
    user_id: Mapped[uuid.UUID] = fk("users.id")


class Ranking(Base):
    __tablename__ = "rankings"
    run_id: Mapped[uuid.UUID] = fk("runs.id", unique=True)
    as_of: Mapped[date]


class QuoteResultRow(Base):
    __tablename__ = "quote_results"
    __table_args__ = (UniqueConstraint("ranking_id", "document_id"),)
    ranking_id: Mapped[uuid.UUID] = fk("rankings.id", index=True)
    document_id: Mapped[uuid.UUID] = fk("documents.id")
    payload: Mapped[dict] = mapped_column(JSON)


class Recommendation(Base):
    __tablename__ = "recommendations"
    ranking_id: Mapped[uuid.UUID] = fk("rankings.id", unique=True)
    payload: Mapped[dict | None] = mapped_column(JSON)


class Approval(Base):
    __tablename__ = "approvals"
    run_id: Mapped[uuid.UUID] = fk("runs.id", unique=True)
    user_id: Mapped[uuid.UUID] = fk("users.id")
    decision: Mapped[str]
    document_id: Mapped[uuid.UUID | None] = fk("documents.id")
    reason: Mapped[str]


# No foreign keys: the audit trail must outlive whatever it describes.
class AuditEvent(Base):
    __tablename__ = "audit_events"
    request_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    actor_id: Mapped[uuid.UUID | None]
    event: Mapped[str]
    data: Mapped[dict] = mapped_column(JSON)


class LLMCall(Base):
    __tablename__ = "llm_calls"
    run_id: Mapped[uuid.UUID] = fk("runs.id", index=True)
    document_id: Mapped[uuid.UUID | None] = fk("documents.id")
    purpose: Mapped[str]
    model: Mapped[str]
    prompt_version: Mapped[str]
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    latency_ms: Mapped[int]
    outcome: Mapped[str]
