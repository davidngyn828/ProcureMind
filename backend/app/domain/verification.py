"""Confirm that each extracted value really is written in the document."""

import re
import unicodedata
from dataclasses import dataclass, field
from enum import StrEnum

from app.domain import parsing
from app.domain.contracts import QuoteExtraction, SourcedText


class FieldStatus(StrEnum):
    verified = "verified"
    unverified = "unverified"
    unparseable = "unparseable"
    not_found = "not_found"
    ambiguous = "ambiguous"
    confirmed = "confirmed"
    corrected = "corrected"


Box = tuple[float, float, float, float]


@dataclass
class FieldValue:
    path: str
    raw_text: str | None
    quote: str | None
    page: int | None
    value: str | None
    status: FieldStatus
    boxes: list[Box] = field(default_factory=list)


_PUNCTUATION = str.maketrans(
    {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-",
     "\u2014": "-", "\u2010": "-", "\u2011": "-", "\u2212": "-", "\u00ad": ""}
)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_PUNCTUATION)
    return " ".join(text.split()).casefold()


def _contains(haystack: str, needle: str) -> bool:
    """Substring match that does not accept a number cut short: $58 is not in $580."""
    pattern = re.escape(needle)
    if needle[:1].isdigit():
        pattern = r"(?<![\d])(?<!\d[.,])" + pattern
    if needle[-1:].isdigit():
        pattern += r"(?![\d])(?![.,]\d)"
    return re.search(pattern, haystack) is not None


def _charge(raw: str) -> str | None:
    amount = parsing.parse_charge(raw)
    return f"{amount.kind}:{amount.value}" if amount else None


def _text(raw: str) -> str:
    return " ".join(raw.split())


def _bool(raw: str) -> str | None:
    included = parsing.parse_tax_inclusive(raw)
    return None if included is None else str(included).lower()


def canonical(path: str, raw: str) -> str | None:
    """The typed value of `raw` for this field, as a string; None if unparseable."""
    name = path.rsplit(".", 1)[-1]
    is_charge = path.startswith(("fees[", "discounts["))
    parser = {
        "quote_date": parsing.parse_date,
        "valid_until": parsing.parse_date,
        "currency": parsing.parse_currency,
        "prices_include_tax": _bool,
        "tax": _charge,  # an amount or a percentage
        "stated_total": parsing.parse_money,
        "delivery": parsing.parse_days,
        "payment_terms": parsing.parse_payment_days,
        "quantity": parsing.parse_quantity,
        "min_qty": parsing.parse_quantity,
        "unit_price": parsing.parse_money,
        "ram": parsing.parse_capacity_gb,
        "storage": parsing.parse_capacity_gb,
        "warranty": parsing.parse_months,
        "amount": _charge if is_charge else parsing.parse_money,
    }.get(name, _text)
    value = parser(raw)
    return None if value is None else str(value)


def _walk(ext: QuoteExtraction):
    for name in type(ext).model_fields:
        item = getattr(ext, name)
        if isinstance(item, SourcedText):
            yield name, item
            continue
        for i, entry in enumerate(item):
            for sub in type(entry).model_fields:
                part = getattr(entry, sub)
                if isinstance(part, SourcedText):
                    yield f"{name}[{i}].{sub}", part
                    continue
                for j, tier in enumerate(part):
                    for leaf in type(tier).model_fields:
                        yield f"{name}[{i}].{sub}[{j}].{leaf}", getattr(tier, leaf)


def _verify(path: str, source: SourcedText, pages: list[str]) -> FieldValue:
    value = None
    if source.alternatives:
        status = FieldStatus.ambiguous
    elif source.raw_text is None or not source.raw_text.strip():
        status = FieldStatus.not_found
    else:
        quote = normalize(source.quote or "")
        on_page = (
            quote
            and source.page is not None
            and 1 <= source.page <= len(pages)
            and _contains(normalize(pages[source.page - 1]), quote)
        )
        value = canonical(path, source.raw_text)
        if not on_page or not _contains(quote, normalize(source.raw_text)):
            status = FieldStatus.unverified
        elif value is None:
            status = FieldStatus.unparseable
        else:
            status = FieldStatus.verified
    return FieldValue(path, source.raw_text, source.quote, source.page, value, status)


def verify_extraction(ext: QuoteExtraction, pages: list[str]) -> list[FieldValue]:
    return [_verify(path, source, pages) for path, source in _walk(ext)]
