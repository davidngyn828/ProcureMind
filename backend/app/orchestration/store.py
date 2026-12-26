"""Reading a run back from the database."""

import uuid
from dataclasses import asdict
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Document,
    FieldReview,
    FieldValueRow,
    Run,
    RunDocument,
)
from app.domain.comparison import Requirements, ReviewItem, Weights, review_items
from app.domain.review import ReviewAction, Reviewed, apply_reviews
from app.domain.verification import FieldStatus, FieldValue


def requirements_of(run: Run) -> Requirements:
    raw = dict(run.requirements)
    raw["weights"] = Weights(**{k: Decimal(v) for k, v in raw["weights"].items()})
    raw["budget_per_unit"] = Decimal(raw["budget_per_unit"])
    return Requirements(**raw)


def to_action(row: FieldReview) -> ReviewAction:
    # line_index and code share the value column.
    return ReviewAction(
        type=row.action, document_id=row.document_id, path=row.path, reason=row.reason,
        value=row.value if row.action == "correct" else None,
        line_index=int(row.value) if row.action == "select_line" else None,
        code=row.value if row.action == "acknowledge" else None,
    )


def review_row(run_id: uuid.UUID, user_id: uuid.UUID, action: ReviewAction) -> FieldReview:
    value = {
        "correct": action.value,
        "select_line": str(action.line_index),
        "acknowledge": action.code,
    }.get(action.type)
    return FieldReview(
        run_id=run_id, user_id=user_id, document_id=action.document_id, path=action.path,
        action=action.type, value=value, reason=action.reason,
    )


class RunDocumentState:
    def __init__(self, link: RunDocument, document: Document):
        self.link = link
        self.document = document
        self.extracted_fields: dict[str, FieldValue] = {}
        self.actions: list[ReviewAction] = []

    def reviewed(self, extra: list[ReviewAction] = ()) -> Reviewed:
        # retry and exclude act on the run, not on field values.
        actions = [a for a in [*self.actions, *extra] if a.type not in ("retry", "exclude")]
        return apply_reviews(self.extracted_fields, actions)

    def items(self, req: Requirements) -> list[ReviewItem]:
        if self.link.status == "failed":
            return [ReviewItem("extraction_failed", None)]
        if self.link.status != "extracted":
            return []
        out = self.reviewed()
        return review_items(out.fields, req, out.line_index, out.acknowledged)


async def load_documents(session: AsyncSession, run_id: uuid.UUID) -> list[RunDocumentState]:
    rows = await session.execute(
        select(RunDocument, Document)
        .join(Document, Document.id == RunDocument.document_id)
        .where(RunDocument.run_id == run_id)
        .order_by(Document.created_at)
    )
    states = [RunDocumentState(link, document) for link, document in rows.all()]
    reviews = await session.scalars(
        select(FieldReview).where(FieldReview.run_id == run_id).order_by(FieldReview.created_at)
    )
    by_document = {s.document.id: s for s in states}
    for row in reviews:
        by_document[row.document_id].actions.append(to_action(row))
    for state in states:
        if state.link.extraction_id is None:
            continue
        values = await session.scalars(
            select(FieldValueRow).where(FieldValueRow.extraction_id == state.link.extraction_id)
        )
        state.extracted_fields = {
            v.path: FieldValue(
                v.path, v.raw_text, v.quote, v.page, v.value, FieldStatus(v.status),
                [tuple(b) for b in v.boxes],
            )
            for v in values
        }
    return states


def jsonable(value):
    """Decimals, UUIDs, dates and dataclasses as JSON-friendly values."""
    if hasattr(value, "__dataclass_fields__"):
        value = asdict(value)
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [jsonable(v) for v in value]
    if isinstance(value, (Decimal, uuid.UUID)):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    return value
