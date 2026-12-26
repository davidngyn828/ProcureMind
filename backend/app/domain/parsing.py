"""Turn text copied from a quotation into typed values.

Every parser returns None when the text could mean more than one thing, so that
a person decides instead of the code guessing.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

# En, em and other dashes mean the same as "-" in "1-3 years".
DASHES = str.maketrans(dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2212", "-"))

# US-style numbers only: 1,234.50 or 1234.50
_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
# Money has at most two decimals, so the European "1.250" is not read as 1.25.
_AMOUNT = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?"
_SYMBOL = r"(?:us\$|usd|eur|gbp|\$|€|£)"
_MONEY = rf"(?:{_SYMBOL} ?)?({_AMOUNT})(?: ?{_SYMBOL})?"
_PER_UNIT = (
    r"(?: ?(?:per|/) ?(?:unit|device|laptop|notebook|item|pc|piece)| (?:each|ea|per ea)|/ ?ea)"
)
_QUANTITY = (
    rf"(?:(?:qty|quantity)[: ]*)?({_AMOUNT.replace('{1,2}', '{0}')})\+?"
    r"(?: ?(?:units?|pcs|pieces|laptops|devices|notebooks|items))?(?: or more| and above)?"
)
# Words that make a figure a bound or one of several, not the figure itself.
_HEDGED = r"\bup to\b|\bfrom\b|\bstarting\b|\bor\b(?! more)"
_OTHER_DOLLARS = r"\b(?:cad|aud|mxn|nzd|sgd|hkd|twd|brl|ars|clp|cop)\b"
_WORDS = {
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
    "seven": "7", "eight": "8", "nine": "9", "ten": "10", "twelve": "12",
}


@dataclass(frozen=True)
class ChargeAmount:
    kind: Literal["flat", "per_unit", "percent"]
    value: Decimal


def _clean(raw: str) -> str:
    text = unicodedata.normalize("NFKC", raw).translate(DASHES)
    text = " ".join(text.split()).lower().rstrip(".;,")
    return re.sub(rf"\b({'|'.join(_WORDS)})\b", lambda m: _WORDS[m[1]], text)


def _decimal(number: str) -> Decimal:
    return Decimal(number.replace(",", ""))


def parse_money(raw: str) -> Decimal | None:
    match = re.fullmatch(rf"{_MONEY}{_PER_UNIT}?(?: flat)?", _clean(raw))
    return _decimal(match[1]) if match else None


def _measure(text: str, units: dict[str, int]) -> int | None:
    """One "<number> <unit>" in the text, in the base unit, or None if unclear."""
    unit = rf"(?:{'|'.join(units)})s?\b"
    names = "|".join(units)
    found = re.findall(rf"(?<![\d.,])({_NUMBER})[\s-]*(?:calendar\s+)?({names})s?\b", text)
    # "1-3 years", "8 or 16 GB", "256 GB / 512 GB"
    several = rf"\d\s*(?:{unit})?\s*(?:-|to\b|or\b|/|\+|x\b|×)\s*{_NUMBER}\s*{unit}"
    if len(found) != 1 or re.search(several, text):
        return None
    number, name = found[0]
    value = _decimal(number) * units[name]
    return int(value) if value == value.to_integral_value() else None


def parse_capacity_gb(raw: str) -> int | None:
    text = _clean(raw)
    if re.search(_HEDGED, text) or re.search(r"\d\s*[x×]\s*\d", text):
        return None
    return _measure(text, {"gb": 1, "tb": 1024})


def parse_months(raw: str) -> int | None:
    text = _clean(raw)
    if re.search(_HEDGED, text):
        return None
    return _measure(text, {"year": 12, "yr": 12, "month": 1})


def parse_days(raw: str) -> int | None:
    text = _clean(raw)
    if re.search(r"business|working|\bfrom\b|\bor\b|\bstarting\b", text):
        return None
    if re.fullmatch(r"(?:in stock|immediate(?:ly)?|ex[- ]stock)", text):
        return 0
    return _measure(text, {"day": 1, "week": 7})


def parse_payment_days(raw: str) -> int | None:
    text = _clean(raw)
    if "%" in text:
        return None
    if re.fullmatch(r"(?:payment )?(?:due )?(?:up)?on receipt", text):
        return 0
    match = re.fullmatch(r"(?:payment terms:? )?net[\s-]*(\d+)(?: days)?", text)
    return int(match[1]) if match else None


def parse_quantity(raw: str) -> int | None:
    match = re.fullmatch(_QUANTITY, _clean(raw))
    return int(match[1].replace(",", "")) if match else None


def parse_date(raw: str) -> date | None:
    text = " ".join(raw.split())
    # Numeric forms like 03/04/2026 are left out on purpose: day and month are ambiguous.
    for fmt in ("%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def parse_currency(raw: str) -> str | None:
    text = " ".join(raw.split()).upper()
    if re.search(r"[A-Z]\$", text) and "US$" not in text:
        return None  # C$, A$, HK$ ...
    if "$" in text and re.search(_OTHER_DOLLARS, text.lower()):
        return None  # CAD $, AUD $ ...
    found = set()
    for code, pattern in (("USD", r"\bUSD\b|\$"), ("EUR", r"\bEUR\b|€"), ("GBP", r"\bGBP\b|£")):
        if re.search(pattern, text):
            found.add(code)
    return found.pop() if len(found) == 1 else None


def parse_tax_inclusive(raw: str) -> bool | None:
    text = _clean(raw)
    excluded = bool(re.search(r"\bexcl|\bplus (?:tax|vat)|not include", text))
    included = not excluded and bool(re.search(r"\binclu", text))
    if excluded == included:
        return None
    return included


def parse_charge(raw: str) -> ChargeAmount | None:
    text = _clean(raw)
    percent = re.fullmatch(
        rf"({_NUMBER}) ?%(?: (?:discount|off|of (?:the )?(?:subtotal|order(?: value)?)))?", text
    )
    if percent:
        return ChargeAmount("percent", _decimal(percent[1]))
    match = re.fullmatch(rf"{_MONEY}({_PER_UNIT})?(?: flat)?", text)
    if not match:
        return None
    return ChargeAmount("per_unit" if match[2] else "flat", _decimal(match[1]))
