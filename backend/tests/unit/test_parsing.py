from datetime import date
from decimal import Decimal as D

import pytest

from app.domain import parsing as p
from app.domain.parsing import ChargeAmount

CASES = {
    p.parse_money: [
        ("$1,234.50", D("1234.50")), ("USD 580", D("580")), ("$580.00 per unit", D("580.00")),
        ("580 - 600", None), ("1.234,50", None), ("call us", None), ("-$50", None), ("8%", None),
    ],
    p.parse_capacity_gb: [
        ("16 GB", 16), ("1TB", 1024), ("512 GB SSD", 512), ("16GB DDR5", 16),
        ("2 x 8 GB", None), ("8 GB (up to 32 GB)", None),
    ],
    p.parse_months: [
        ("3 years", 36), ("three-year", 36), ("36 months", 36), ("3-year onsite warranty", 36),
        ("limited warranty", None), ("1-3 years", None),
    ],
    p.parse_days: [
        ("14 days", 14), ("2 weeks", 14), ("in stock", 0), ("within 21 calendar days", 21),
        ("3-4 weeks", None), ("10 business days", None), ("10 working days", None),
    ],
    p.parse_payment_days: [
        ("Net 30", 30), ("net 45 days", 45), ("due on receipt", 0), ("50% upfront", None),
        ("50% upfront, balance Net 30", None),
    ],
    p.parse_quantity: [("500 units", 500), ("1,000", 1000), ("500-600", None)],
    p.parse_date: [
        ("2026-12-31", date(2026, 12, 31)), ("December 31, 2026", date(2026, 12, 31)),
        ("31 Dec 2026", date(2026, 12, 31)), ("31 December 2026", date(2026, 12, 31)),
        ("03/04/2026", None), ("February 30, 2026", None),
    ],
    p.parse_currency: [
        ("US$", "USD"), ("$", "USD"), ("USD", "USD"), ("All prices in USD", "USD"),
        ("€", "EUR"), ("£", "GBP"), ("C$", None), ("USD or EUR", None),
    ],
    p.parse_tax_inclusive: [
        ("excl. VAT", False), ("tax included", True), ("Prices exclude sales tax", False),
        ("inclusive of all taxes", True), ("see terms", None),
    ],
    p.parse_charge: [
        ("$1,000.00", ChargeAmount("flat", D("1000.00"))),
        ("$12 per device", ChargeAmount("per_unit", D("12"))),
        ("$12/unit", ChargeAmount("per_unit", D("12"))),
        ("2%", ChargeAmount("percent", D("2"))),
        ("free over $10,000", None), ("2% or $500", None),
    ],
}


@pytest.mark.parametrize(
    "parser,raw,expected",
    [(fn, raw, exp) for fn, rows in CASES.items() for raw, exp in rows],
    ids=lambda v: getattr(v, "__name__", None) or repr(v),
)
def test_parse(parser, raw, expected):
    assert parser(raw) == expected


# Wordings that were once read as a confident, wrong value.
MISREAD = {
    p.parse_capacity_gb: [
        ("0.5 TB", 512), ("1.5 TB", 1536), ("1,024 GB", 1024), ("1.024 GB", None),
        ("8 or 16 GB", None), ("256 GB / 512 GB", None), ("up to 32 GB", None),
        ("16 GB DDR5-5600", 16),
    ],
    p.parse_months: [
        ("1.5 years", 18), ("1\u20133 years", None), ("1 or 3 years", None),
        ("up to 3 years", None), ("1.55 years", None),
    ],
    p.parse_days: [
        ("1.5 weeks", None), ("10\u201345 days", None), ("10 or 15 days", None),
        ("from 14 days", None),
    ],
    p.parse_quantity: [("1.000", None), ("500+ units", 500)],
    p.parse_money: [
        ("1.250 \u20ac", None), ("625.000 \u20ac", None), ("$5.8k", None), ("$1.2 million", None),
        ("from $500", None), ("$580.00 each", D("580.00")), ("\u20ac580,000.50", D("580000.50")),
    ],
    p.parse_charge: [
        ("$15 per notebook", ChargeAmount("per_unit", D("15"))),
        ("$15 ea", ChargeAmount("per_unit", D("15"))),
        ("$15/pc", ChargeAmount("per_unit", D("15"))),
        ("$50 per pallet", None), ("$30 per month", None), ("from $500", None),
        ("up to $500", None), ("$5.8k", None), ("1.250 \u20ac", None),
    ],
    p.parse_currency: [
        ("CAD $", None), ("AUD $1,200", None), ("MXN $", None), ("$ CAD", None),
        ("All prices in USD ($)", "USD"),
    ],
}


@pytest.mark.parametrize(
    "parser,raw,expected",
    [(fn, raw, exp) for fn, rows in MISREAD.items() for raw, exp in rows],
    ids=lambda v: getattr(v, "__name__", None) or repr(v),
)
def test_does_not_misread(parser, raw, expected):
    assert parser(raw) == expected
