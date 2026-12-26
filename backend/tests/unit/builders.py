"""Short constructors for quote extractions used across tests."""

from app.domain.contracts import LineItem, QuoteExtraction, SourcedText

NOTHING = SourcedText(raw_text=None, quote=None, page=None, alternatives=[])


def src(raw, quote=None, page=1, alternatives=()):
    return SourcedText(
        raw_text=raw, quote=quote or raw, page=page, alternatives=list(alternatives)
    )


def line(**fields):
    base = dict.fromkeys(
        ("model", "quantity", "unit_price", "ram", "storage", "warranty"), NOTHING
    )
    return LineItem(**{**base, "price_tiers": [], **fields})


def extraction(**fields):
    base = dict.fromkeys(
        (
            "vendor_name", "quote_date", "valid_until", "currency", "prices_include_tax",
            "tax", "stated_total", "delivery", "payment_terms",
        ),
        NOTHING,
    )
    return QuoteExtraction(**{**base, "line_items": [], "discounts": [], "fees": [], **fields})
