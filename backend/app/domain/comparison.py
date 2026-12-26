"""Totals, eligibility, scoring and review flags. Spec section 7."""

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from app.domain.parsing import ChargeAmount
from app.domain.verification import FieldStatus, FieldValue

TRUSTED = (FieldStatus.verified, FieldStatus.confirmed, FieldStatus.corrected)
UNSETTLED = (FieldStatus.unverified, FieldStatus.unparseable, FieldStatus.ambiguous)
ACKNOWLEDGEABLE = ("quantity_differs", "totals_disagree")
TOTAL_TOLERANCE = Decimal("1.00")
CENT, FOUR_PLACES = Decimal("0.01"), Decimal("0.0001")
ZERO = Decimal("0")

Fields = dict[str, FieldValue]


@dataclass(frozen=True)
class Weights:
    price: Decimal
    delivery: Decimal
    warranty: Decimal
    payment: Decimal


@dataclass(frozen=True)
class Requirements:
    quantity: int
    min_ram_gb: int
    min_storage_gb: int
    min_warranty_months: int
    budget_per_unit: Decimal
    currency: str
    max_delivery_days: int | None
    weights: Weights


@dataclass(frozen=True)
class ReviewItem:
    code: str
    path: str | None


@dataclass(frozen=True)
class QuoteCharge:
    label: str
    amount: ChargeAmount
    is_discount: bool


@dataclass
class QuoteInput:
    document_id: UUID
    vendor_name: str
    model: str | None
    unit_price: Decimal
    ram_gb: int
    storage_gb: int
    warranty_months: int
    currency: str
    delivery_days: int | None
    payment_days: int | None
    valid_until: date | None
    charges: list[QuoteCharge]
    tax: ChargeAmount | None
    notes: list[str] = field(default_factory=list)
    price_path: str = ""


@dataclass
class QuoteResult:
    document_id: UUID
    vendor_name: str
    eligible: bool
    failures: list[str]
    landed_total: Decimal
    effective_unit_cost: Decimal
    tax: Decimal | None
    score: Decimal | None = None
    parts: dict[str, Decimal] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    rank: int | None = None


# --- reading fields -------------------------------------------------------

def _trusted(fields: Fields, path: str) -> str | None:
    value = fields.get(path)
    return value.value if value and value.status in TRUSTED else None


def _unsettled(fields: Fields, path: str) -> bool:
    value = fields.get(path)
    return bool(value) and value.status in UNSETTLED


def _indices(fields: Fields, group: str) -> list[int]:
    found = {int(m[1]) for p in fields if (m := re.match(rf"{group}\[(\d+)\]", p))}
    return sorted(found)


def _line_prefix(fields: Fields, line_index: int | None) -> str:
    lines = _indices(fields, "line_items")
    index = line_index if line_index is not None else (lines[0] if lines else 0)
    return f"line_items[{index}]"


def _amount(canonical_value: str) -> ChargeAmount:
    kind, value = canonical_value.split(":", 1)
    return ChargeAmount(kind, Decimal(value))


def _price_path(fields: Fields, line: str, quantity: int) -> str:
    """Which field holds the unit price for this quantity."""
    base = f"{line}.unit_price"
    if base in fields and fields[base].status == FieldStatus.corrected:
        return base
    best = None
    for i in _indices(fields, re.escape(f"{line}.price_tiers")):
        tier = f"{line}.price_tiers[{i}]"
        minimum = _trusted(fields, f"{tier}.min_qty")
        if minimum is None or int(minimum) > quantity:
            continue
        if _trusted(fields, f"{tier}.unit_price") and (best is None or int(minimum) > best[0]):
            best = (int(minimum), f"{tier}.unit_price")
    return best[1] if best else base


@dataclass
class _Charges:
    applied: list[QuoteCharge]
    items: list[ReviewItem]
    notes: list[str]


def _charges(fields: Fields) -> _Charges:
    out = _Charges([], [], [])
    for group, is_discount in (("discounts", True), ("fees", False)):
        for i in _indices(fields, group):
            prefix = f"{group}[{i}]"
            label = fields.get(f"{prefix}.label")
            name = (label.value or label.raw_text) if label else None
            name = name or ("Discount" if is_discount else "Fee")
            amount_path = f"{prefix}.amount"
            amount = fields.get(amount_path)

            unsettled = [
                p for p in (f"{prefix}.optional", f"{prefix}.condition") if _unsettled(fields, p)
            ]
            if unsettled:
                out.items += [ReviewItem("needs_value", p) for p in unsettled]
                continue
            conditional = _trusted(fields, f"{prefix}.condition") is not None
            if is_discount and conditional:
                out.notes.append(f"Conditional discount not applied: {name}")
                continue
            if not is_discount and _trusted(fields, f"{prefix}.optional") is not None:
                out.notes.append(f"Optional fee left out: {name}")
                continue
            corrected = amount is not None and amount.status == FieldStatus.corrected
            if conditional and not corrected:
                out.items.append(ReviewItem("conditional_fee", amount_path))
            elif amount is None or (
                amount.value is None and amount.status != FieldStatus.unparseable
            ):
                out.items.append(ReviewItem("needs_value", amount_path))
            elif amount.status == FieldStatus.unparseable:
                out.items.append(ReviewItem("unsupported_charge", amount_path))
            elif amount.status not in TRUSTED:
                out.items.append(ReviewItem("needs_value", amount_path))
            else:
                out.applied.append(QuoteCharge(name, _amount(amount.value), is_discount))
    return out


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _apply(amount: ChargeAmount, subtotal: Decimal, quantity: int) -> Decimal:
    if amount.kind == "flat":
        return amount.value
    if amount.kind == "per_unit":
        return amount.value * quantity
    return subtotal * amount.value / 100


def _landed(unit_price: Decimal, charges: list[QuoteCharge], quantity: int) -> Decimal:
    subtotal = unit_price * quantity
    total = subtotal
    for c in charges:
        value = _apply(c.amount, subtotal, quantity)
        total += -value if c.is_discount else value
    return _money(total)


# --- review ---------------------------------------------------------------

def review_items(
    fields: Fields, req: Requirements, line_index: int | None, acknowledged: set[str]
) -> list[ReviewItem]:
    items: list[ReviewItem] = []

    def need(path: str) -> None:
        item = ReviewItem("needs_value", path)
        if item not in items:
            items.append(item)

    if len(_indices(fields, "line_items")) > 1 and line_index is None:
        items.append(ReviewItem("multiple_configurations", None))
    line = _line_prefix(fields, line_index)
    price_path = _price_path(fields, line, req.quantity)

    required = ["vendor_name", "currency", f"{line}.ram", f"{line}.storage", f"{line}.warranty",
                price_path]
    if req.max_delivery_days is not None:
        required.append("delivery")
    for path in required:
        if _trusted(fields, path) is None:
            need(path)

    optional = ["valid_until", "prices_include_tax", "tax", "stated_total", "delivery",
                "payment_terms", f"{line}.quantity"]
    optional += [p for p in fields if p.startswith(f"{line}.price_tiers[")]
    for path in optional:
        if _unsettled(fields, path):
            need(path)

    charges = _charges(fields)
    items += charges.items

    offered_text = _trusted(fields, f"{line}.quantity")
    offered = int(offered_text) if offered_text else req.quantity
    if offered != req.quantity and "quantity_differs" not in acknowledged:
        items.append(ReviewItem("quantity_differs", f"{line}.quantity"))

    price_field = fields.get(price_path)
    if (
        _trusted(fields, "prices_include_tax") == "true"
        and price_field
        and price_field.status != FieldStatus.corrected
    ):
        items.append(ReviewItem("tax_included", price_path))

    stated = _trusted(fields, "stated_total")
    # The cross-check is only meaningful once everything it adds up is settled.
    offered_price = _trusted(fields, _price_path(fields, line, offered))
    if stated and offered_price and not charges.items and "totals_disagree" not in acknowledged:
        price = Decimal(offered_price)
        before_tax = _landed(price, charges.applied, offered)
        tax_text = _trusted(fields, "tax")
        with_tax = before_tax
        if tax_text:
            with_tax += _money(_apply(_amount(tax_text), before_tax, offered))
        if all(abs(Decimal(stated) - t) > TOTAL_TOLERANCE for t in (before_tax, with_tax)):
            items.append(ReviewItem("totals_disagree", "stated_total"))
    return items


def build_quote(
    document_id: UUID, fields: Fields, req: Requirements, line_index: int | None
) -> QuoteInput:
    """Call only when review_items is empty."""
    line = _line_prefix(fields, line_index)

    def optional_int(path: str) -> int | None:
        value = _trusted(fields, path)
        return None if value is None else int(value)

    charges = _charges(fields)
    price_path = _price_path(fields, line, req.quantity)
    notes = list(charges.notes)
    if _trusted(fields, "prices_include_tax") is None:
        notes.append("Quote does not say whether prices include tax; treated as excluding tax")
    valid_until = _trusted(fields, "valid_until")
    tax = _trusted(fields, "tax")
    return QuoteInput(
        document_id=document_id,
        vendor_name=_trusted(fields, "vendor_name"),
        model=_trusted(fields, f"{line}.model"),
        unit_price=Decimal(_trusted(fields, price_path)),
        price_path=price_path,
        ram_gb=int(_trusted(fields, f"{line}.ram")),
        storage_gb=int(_trusted(fields, f"{line}.storage")),
        warranty_months=int(_trusted(fields, f"{line}.warranty")),
        currency=_trusted(fields, "currency"),
        delivery_days=optional_int("delivery"),
        payment_days=optional_int("payment_terms"),
        valid_until=date.fromisoformat(valid_until) if valid_until else None,
        charges=charges.applied,
        tax=_amount(tax) if tax else None,
        notes=notes,
    )


# --- ranking --------------------------------------------------------------

def _evaluate(quote: QuoteInput, req: Requirements, today: date) -> QuoteResult:
    landed = _landed(quote.unit_price, quote.charges, req.quantity)
    exact_unit = landed / req.quantity
    checks = {
        "ram": quote.ram_gb >= req.min_ram_gb,
        "storage": quote.storage_gb >= req.min_storage_gb,
        "warranty": quote.warranty_months >= req.min_warranty_months,
        "budget": exact_unit <= req.budget_per_unit,
        "delivery": req.max_delivery_days is None
        or (quote.delivery_days is not None and quote.delivery_days <= req.max_delivery_days),
        "currency": quote.currency == req.currency,
        "expired": quote.valid_until is None or quote.valid_until >= today,
    }
    failures = [name for name, passed in checks.items() if not passed]
    optional = {"delivery": quote.delivery_days, "payment_terms": quote.payment_days}
    missing = [name for name, value in optional.items() if value is None]
    tax = None
    if quote.tax:
        tax = _money(_apply(quote.tax, landed, req.quantity))
    return QuoteResult(
        document_id=quote.document_id, vendor_name=quote.vendor_name, eligible=not failures,
        failures=failures, landed_total=landed, effective_unit_cost=_money(exact_unit), tax=tax,
        missing=missing, notes=list(quote.notes),
    )


def rank(quotes: list[QuoteInput], req: Requirements, today: date) -> list[QuoteResult]:
    pairs = [(q, _evaluate(q, req, today)) for q in quotes]
    eligible = [(q, r) for q, r in pairs if r.eligible]

    def days(q: QuoteInput) -> Decimal | None:
        return None if q.delivery_days is None else Decimal(max(q.delivery_days, 1))

    if eligible:
        lowest = min(r.landed_total for _, r in eligible)
        fastest = min((days(q) for q, _ in eligible if days(q) is not None), default=None)
        longest = max(q.warranty_months for q, _ in eligible)
        latest = max((q.payment_days or 0 for q, _ in eligible), default=0)
    for q, r in eligible:
        parts = {
            "price": lowest / r.landed_total if r.landed_total else Decimal(1),
            "delivery": fastest / days(q) if days(q) else ZERO,
            "warranty": Decimal(q.warranty_months) / longest if longest else ZERO,
            "payment": Decimal(q.payment_days or 0) / latest if latest else ZERO,
        }
        score = sum(getattr(req.weights, name) * part for name, part in parts.items())
        r.parts = {name: part.quantize(FOUR_PLACES, ROUND_HALF_UP) for name, part in parts.items()}
        r.score = score.quantize(FOUR_PLACES, ROUND_HALF_UP)

    ranked = sorted(
        (r for _, r in eligible), key=lambda r: (-r.score, r.landed_total, r.vendor_name)
    )
    for position, result in enumerate(ranked, start=1):
        result.rank = position
    others = sorted((r for _, r in pairs if not r.eligible), key=lambda r: r.vendor_name)
    return ranked + others
