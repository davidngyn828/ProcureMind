"""Apply a reviewer's decisions on top of the extracted fields, without changing them."""

import re
from dataclasses import dataclass, field, replace
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.domain.comparison import ACKNOWLEDGEABLE, Fields
from app.domain.verification import FieldStatus, FieldValue, canonical


class ReviewAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal[
        "confirm", "correct", "not_stated", "acknowledge", "select_line", "retry", "exclude"
    ]
    document_id: UUID
    path: str | None = None
    value: str | None = None
    line_index: int | None = None
    code: str | None = None
    reason: str


class ReviewError(Exception):
    pass


@dataclass
class Reviewed:
    fields: Fields
    line_index: int | None = None
    acknowledged: set[str] = field(default_factory=set)
    excluded: bool = False


_PATHS = re.compile(
    r"vendor_name|quote_date|valid_until|currency|prices_include_tax|tax|stated_total|delivery"
    r"|payment_terms"
    r"|line_items\[\d+\]\.(model|quantity|unit_price|ram|storage|warranty)"
    r"|line_items\[\d+\]\.price_tiers\[\d+\]\.(min_qty|unit_price)"
    r"|(fees|discounts)\[\d+\]\.(label|amount|optional|condition)"
)


# Values a ranking can do without. Saying a fee's "optional" or "condition" text is not
# there makes the fee mandatory and the discount unconditional.
_CLEARABLE = re.compile(
    r"quote_date|valid_until|prices_include_tax|tax|stated_total|delivery|payment_terms"
    r"|line_items\[\d+\]\.quantity"
    r"|line_items\[\d+\]\.price_tiers\[\d+\]\.(min_qty|unit_price)"
    r"|(fees|discounts)\[\d+\]\.(optional|condition)"
)


def apply_reviews(fields: Fields, actions: list[ReviewAction]) -> Reviewed:
    out = Reviewed(dict(fields))
    for action in actions:
        if not action.reason.strip():
            raise ReviewError("A reason is required")
        if action.type == "confirm":
            current = out.fields.get(action.path or "")
            if current is None or current.value is None:
                raise ReviewError("There is no readable value to confirm; correct it instead")
            out.fields[action.path] = replace(current, status=FieldStatus.confirmed)
        elif action.type == "correct":
            path = action.path or ""
            if not _PATHS.fullmatch(path):
                raise ReviewError(f"Unknown field: {path}")
            text = (action.value or "").strip()
            value = canonical(path, text) if text else None
            if value is None:
                raise ReviewError(f"Could not read a value from {text!r}")
            previous = out.fields.get(path)
            out.fields[path] = FieldValue(
                path, text, previous.quote if previous else None,
                previous.page if previous else None, value, FieldStatus.corrected,
            )
            out.acknowledged.clear()  # the numbers that were accepted have changed
        elif action.type == "not_stated":
            path = action.path or ""
            if not _CLEARABLE.fullmatch(path):
                raise ReviewError(f"{path} is needed for the comparison")
            out.fields[path] = FieldValue(path, None, None, None, None, FieldStatus.not_found)
            out.acknowledged.clear()
        elif action.type == "acknowledge":
            if action.code not in ACKNOWLEDGEABLE:
                raise ReviewError("This flag cannot be acknowledged")
            out.acknowledged.add(action.code)
        elif action.type == "select_line":
            prefix = f"line_items[{action.line_index}]."
            if not any(path.startswith(prefix) for path in out.fields):
                raise ReviewError("That configuration is not in the quote")
            out.line_index = action.line_index
            out.acknowledged.clear()
        elif action.type == "exclude":
            out.excluded = True
    return out
