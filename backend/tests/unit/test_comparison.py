from datetime import date
from decimal import Decimal as D
from uuid import uuid4

import pytest

from app.domain.comparison import (
    QuoteCharge,
    QuoteInput,
    Requirements,
    Weights,
    build_quote,
    rank,
    review_items,
)
from app.domain.parsing import ChargeAmount
from app.domain.verification import FieldStatus, FieldValue, canonical

TODAY = date(2026, 12, 25)
WEIGHTS = Weights(D("0.60"), D("0.20"), D("0.10"), D("0.10"))


def req(**changes):
    base = dict(
        quantity=500, min_ram_gb=16, min_storage_gb=512, min_warranty_months=36,
        budget_per_unit=D("600"), currency="USD", max_delivery_days=None, weights=WEIGHTS,
    )
    return Requirements(**{**base, **changes})


def charge(kind, value, discount=False, label="x"):
    return QuoteCharge(label, ChargeAmount(kind, D(value)), discount)


def quote(name="A", **changes):
    base = dict(
        document_id=uuid4(), vendor_name=name, model="M", unit_price=D("580"), ram_gb=16,
        storage_gb=512, warranty_months=36, currency="USD", delivery_days=14,
        payment_days=30, valid_until=None, charges=[], tax=None, notes=[],
    )
    return QuoteInput(**{**base, **changes})


A = quote("A", charges=[charge("flat", "1000"), charge("percent", "2", discount=True)])
B = quote(
    "B", unit_price=D("560"), charges=[charge("per_unit", "12")],
    delivery_days=21, warranty_months=48, payment_days=45,
)


def test_totals_and_ranking():
    a, b = rank([B, A], req(), TODAY)
    assert (a.vendor_name, a.landed_total, a.effective_unit_cost, a.score, a.rank) == (
        "A", D("285200.00"), D("570.40"), D("0.9417"), 1,
    )
    assert (b.landed_total, b.effective_unit_cost, b.score, b.rank) == (
        D("286000.00"), D("572.00"), D("0.9317"), 2,
    )


@pytest.mark.parametrize(
    "changes,limits,failure",
    [
        ({"ram_gb": 8}, {}, "ram"),
        ({"storage_gb": 256}, {}, "storage"),
        ({"warranty_months": 12}, {}, "warranty"),
        ({"unit_price": D("600.01")}, {}, "budget"),
        ({"delivery_days": 30}, {"max_delivery_days": 21}, "delivery"),
        ({"currency": "EUR"}, {}, "currency"),
        ({"valid_until": date(2026, 12, 24)}, {}, "expired"),
    ],
)
def test_each_failure_code(changes, limits, failure):
    [result] = rank([quote(**changes)], req(**limits), TODAY)
    assert result.failures == [failure]
    assert (result.eligible, result.score, result.rank) == (False, None, None)


def test_valid_until_today_is_still_eligible():
    assert rank([quote(valid_until=TODAY)], req(), TODAY)[0].eligible


def test_ineligible_quotes_do_not_set_the_best_values():
    cheap_but_small = quote("C", unit_price=D("100"), ram_gb=8)
    best = rank([quote(), cheap_but_small], req(), TODAY)[0]
    assert best.parts["price"] == D("1")


def test_missing_optional_values_score_zero_and_are_listed():
    a, b = rank(
        [quote("A"), quote("B", delivery_days=None, payment_days=None)], req(), TODAY
    )
    assert b.missing == ["delivery", "payment_terms"]
    assert (b.parts["delivery"], b.parts["payment"]) == (D("0"), D("0"))


def test_immediate_delivery_counts_as_one_day_and_no_payment_terms_scores_nobody():
    now, later = rank(
        [
            quote("A", delivery_days=0, payment_days=None),
            quote("B", delivery_days=2, payment_days=None),
        ],
        req(), TODAY,
    )
    assert (now.parts["delivery"], later.parts["delivery"]) == (D("1"), D("0.5"))
    assert (now.parts["payment"], later.parts["payment"]) == (D("0"), D("0"))


def test_tie_goes_to_lower_total_then_name():
    weights = Weights(D("0"), D("1"), D("0"), D("0"))
    results = rank(
        [quote("Z", unit_price=D("500")), quote("B"), quote("A")], req(weights=weights), TODAY
    )
    assert [r.vendor_name for r in results] == ["Z", "A", "B"]


# --- from verified fields -------------------------------------------------

def fields(**overrides):
    """A complete, clean, single-configuration quote as verified fields."""
    raw = {
        "vendor_name": "Acme", "currency": "USD", "line_items[0].model": "M",
        "line_items[0].unit_price": "$580", "line_items[0].ram": "16 GB",
        "line_items[0].storage": "512 GB", "line_items[0].warranty": "3 years",
        "line_items[0].quantity": "500", "delivery": "14 days", "payment_terms": "Net 30",
    }
    result = {}
    for path, text in {**raw, **overrides}.items():
        status = FieldStatus.verified
        if isinstance(text, tuple):
            text, status = text
        value = canonical(path, text) if text is not None else None
        if text is None:
            status = FieldStatus.not_found
        elif value is None:
            status = FieldStatus.unparseable
        result[path] = FieldValue(path, text, text, 1, value, status)
    return result


def codes(overrides=None, limits=None, line=None, acknowledged=()):
    given, limit = fields(**(overrides or {})), req(**(limits or {}))
    items = review_items(given, limit, line, set(acknowledged))
    return [(i.code, i.path) for i in items]


def test_clean_quote_needs_no_review():
    assert codes() == []


@pytest.mark.parametrize(
    "overrides,expected",
    [
        ({"line_items[0].ram": None}, ("needs_value", "line_items[0].ram")),
        ({"vendor_name": ("Acme", FieldStatus.unverified)}, ("needs_value", "vendor_name")),
        ({"valid_until": "soon"}, ("needs_value", "valid_until")),
        (
            {"fees[0].amount": "$100", "fees[0].optional": ("optional", FieldStatus.unverified)},
            ("needs_value", "fees[0].optional"),
        ),
        ({"line_items[1].ram": "32 GB"}, ("multiple_configurations", None)),
        ({"line_items[0].quantity": "400"}, ("quantity_differs", "line_items[0].quantity")),
        ({"prices_include_tax": "tax included"}, ("tax_included", "line_items[0].unit_price")),
        ({"stated_total": "$1"}, ("totals_disagree", "stated_total")),
        (
            {"fees[0].amount": "$100", "fees[0].condition": "if under 1000 units"},
            ("conditional_fee", "fees[0].amount"),
        ),
        ({"fees[0].amount": "free over $10,000"}, ("unsupported_charge", "fees[0].amount")),
        ({"fees[0].amount": None, "fees[0].label": "Setup"}, ("needs_value", "fees[0].amount")),
    ],
)
def test_review_codes(overrides, expected):
    assert expected in codes(overrides)


@pytest.mark.parametrize("status", [FieldStatus.confirmed, FieldStatus.corrected])
def test_reviewed_values_are_trusted(status):
    assert codes({"vendor_name": ("Acme", status)}) == []


def test_delivery_is_required_only_with_a_limit():
    assert codes({"delivery": None}) == []
    assert codes({"delivery": None}, {"max_delivery_days": 30}) == [("needs_value", "delivery")]


@pytest.mark.parametrize(
    "stated,tax,flagged",
    [
        ("$290,000.00", None, False),
        ("$290,001.00", None, False),
        ("$290,001.01", None, True),
        ("$313,200.00", "$23,200.00", False),
        ("$313,200.00", "8%", False),
        ("$290,000.00", "8%", False),
    ],
)
def test_stated_total_must_match_with_or_without_tax(stated, tax, flagged):
    overrides = {"stated_total": stated, **({"tax": tax} if tax else {})}
    assert (("totals_disagree", "stated_total") in codes(overrides)) is flagged


def test_stated_total_is_checked_at_the_offered_quantity():
    result = codes({"line_items[0].quantity": "400", "stated_total": "$232,000.00"})
    assert [c for c, _ in result] == ["quantity_differs"]


def test_acknowledging_clears_quantity_and_totals_only():
    overrides = {
        "line_items[0].quantity": "400", "stated_total": "$1", "vendor_name": None,
    }
    result = codes(overrides, acknowledged={"quantity_differs", "totals_disagree", "needs_value"})
    assert result == [("needs_value", "vendor_name")]


def test_net_price_correction_clears_tax_included():
    assert codes({
        "prices_include_tax": "tax included",
        "line_items[0].unit_price": ("$540", FieldStatus.corrected),
    }) == []


TIERS = {
    "line_items[0].price_tiers[0].min_qty": "100",
    "line_items[0].price_tiers[0].unit_price": "$570",
    "line_items[0].price_tiers[1].min_qty": "500",
    "line_items[0].price_tiers[1].unit_price": "$550",
    "line_items[0].price_tiers[2].min_qty": "1000",
    "line_items[0].price_tiers[2].unit_price": "$500",
}


def build(overrides, **limits):
    return build_quote(uuid4(), fields(**overrides), req(**limits), None)


def test_applicable_price_tier_is_used():
    assert build(TIERS).unit_price == D("550")
    assert build(TIERS, quantity=50).unit_price == D("580")


def test_conditional_discount_is_noted_not_applied():
    built = build({
        "discounts[0].amount": "2%", "discounts[0].condition": "if paid within 10 days",
    })
    assert built.charges == []
    assert any("discount" in note.lower() for note in built.notes)


def test_optional_fee_is_left_out():
    built = build({"fees[0].amount": "$100", "fees[0].optional": "optional"})
    assert built.charges == []


def test_unstated_tax_basis_is_treated_as_excluded_with_a_note():
    assert any("tax" in note.lower() for note in build({}).notes)
