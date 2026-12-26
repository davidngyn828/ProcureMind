"""Check that model-written prose only quotes numbers it was given."""

import json
import re
from decimal import Decimal

_TOKEN = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
_NOT_FACTS = ("document_id", "price_path")  # their digits mean nothing


def _numbers(text: str) -> list[tuple[str, Decimal]]:
    return [(t, Decimal(t.replace(",", ""))) for t in _TOKEN.findall(text)]


def _facts(node) -> list[str]:
    """Every value in the facts as text, leaving out ids, whose digits mean nothing."""
    if isinstance(node, dict):
        return [t for key, item in node.items() if key not in _NOT_FACTS for t in _facts(item)]
    if isinstance(node, list):
        return [t for item in node for t in _facts(item)]
    return [str(node)]


def unknown_numbers(prose: list[str], facts_json: str) -> list[str]:
    known = {value for text in _facts(json.loads(facts_json)) for _, value in _numbers(text)}
    return [token for text in prose for token, value in _numbers(text) if value not in known]
