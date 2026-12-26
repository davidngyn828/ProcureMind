"""Read the checked-in synthetic data set."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.domain.comparison import Requirements, Weights

ROOT = Path(__file__).resolve().parents[2] / "data" / "synthetic"


def quote_pdf(name: str) -> bytes:
    return (ROOT / "quotes" / f"{name}.pdf").read_bytes()


def quote_data(name: str) -> dict:
    return json.loads((ROOT / "quotes" / f"{name}.json").read_text())


def scenarios() -> dict[str, dict]:
    return {s["name"]: s for s in json.loads((ROOT / "scenarios.json").read_text())}


def requirements(scenario: dict) -> Requirements:
    raw = dict(scenario["requirements"])
    raw["weights"] = Weights(**{k: Decimal(v) for k, v in raw["weights"].items()})
    raw["budget_per_unit"] = Decimal(raw["budget_per_unit"])
    return Requirements(**raw)


def today(scenario: dict) -> date:
    return date.fromisoformat(scenario["today"])
