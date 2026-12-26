"""What the two Claude agents return. Spec section 8."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourcedText(Contract):
    raw_text: str | None  # exactly as written
    quote: str | None  # surrounding text, verbatim
    page: int | None
    alternatives: list[str]  # other candidates, if ambiguous


class PriceTier(Contract):
    min_qty: SourcedText
    unit_price: SourcedText


class LineItem(Contract):
    model: SourcedText
    quantity: SourcedText
    unit_price: SourcedText
    price_tiers: list[PriceTier]
    ram: SourcedText
    storage: SourcedText
    warranty: SourcedText


class Charge(Contract):
    label: SourcedText
    amount: SourcedText  # flat, per unit or percent, as written
    optional: SourcedText  # text saying the fee is optional, if any
    condition: SourcedText  # text stating a condition, if any


class QuoteExtraction(Contract):
    vendor_name: SourcedText
    quote_date: SourcedText
    valid_until: SourcedText
    currency: SourcedText
    prices_include_tax: SourcedText
    line_items: list[LineItem]
    discounts: list[Charge]
    fees: list[Charge]
    tax: SourcedText
    stated_total: SourcedText
    delivery: SourcedText
    payment_terms: SourcedText


class Reason(Contract):
    text: str
    document_id: UUID
    field_names: list[str]


class Explanation(Contract):
    summary: str
    strengths: list[Reason]
    tradeoffs: list[Reason]
    risks: list[Reason]
