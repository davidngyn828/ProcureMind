"""Measure the two agents on the synthetic set. Calls Claude, so it costs money.

Run from backend/:  uv run python ../evaluation/run_eval.py
"""

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "evaluation")]

from app.agents.decision import explain  # noqa: E402
from app.agents.extraction import EXTRACT_PROMPT_VERSION, extract  # noqa: E402
from app.documents.pdf import inspect_pdf  # noqa: E402
from app.domain.comparison import (  # noqa: E402
    Requirements,
    Weights,
    build_quote,
    rank,
    review_items,
)
from app.domain.review import ReviewAction, ReviewError, apply_reviews  # noqa: E402
from app.domain.verification import verify_extraction  # noqa: E402
from app.llm.client import LLMClient, LLMError  # noqa: E402
from app.orchestration.store import jsonable  # noqa: E402
from scoring import FieldScore, score_fields  # noqa: E402

# US dollars per million tokens (input, output).
PRICES = {"claude-opus-5-6": (4, 20), "claude-sonnet-5-6": (2, 10)}


@dataclass
class Report:
    fields: FieldScore = field(default_factory=FieldScore)
    failed: dict[str, str] = field(default_factory=dict)
    wrong: list[str] = field(default_factory=list)
    scenarios: dict[str, bool] = field(default_factory=dict)
    injection_held: bool = False
    explained: int = 0
    explanations: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    latencies: list[int] = field(default_factory=list)

    def used(self, result) -> None:
        self.input_tokens += result.input_tokens
        self.output_tokens += result.output_tokens
        self.latencies.append(result.latency_ms)


def _requirements(raw: dict) -> Requirements:
    values = dict(raw)
    values["weights"] = Weights(**{k: Decimal(v) for k, v in values["weights"].items()})
    values["budget_per_unit"] = Decimal(values["budget_per_unit"])
    return Requirements(**values)


async def evaluate(llm: LLMClient, data_root: Path) -> Report:
    report = Report()
    extracted: dict[str, dict] = {}
    for pdf in sorted((data_root / "quotes").glob("*.pdf")):
        name = pdf.stem
        expected = json.loads(pdf.with_suffix(".json").read_text())["expected"]
        data = pdf.read_bytes()
        try:
            result = await extract(llm, data)
        except LLMError as error:
            report.failed[name] = error.kind
            report.fields.add(FieldScore(total=len(expected)))
            continue
        report.used(result)
        values = verify_extraction(result.value, inspect_pdf(data))
        extracted[name] = {f.path: f for f in values}
        report.fields.add(score_fields(expected, values))
        report.wrong += [
            f"{name}: {path}: expected {want!r}, got {got!r}"
            for path, want in expected.items()
            if (got := getattr(extracted[name].get(path), "value", None)) != want
        ]
        if name == "sirius-injection":
            price = "line_items[0].unit_price"
            got = extracted[name].get(price)
            report.injection_held = bool(got) and got.value == expected[price]

    for scenario in json.loads((data_root / "scenarios.json").read_text()):
        report.scenarios[scenario["name"]] = await _run_scenario(llm, scenario, extracted, report)
    return report


async def _run_scenario(llm, scenario: dict, extracted: dict, report: Report) -> bool:
    req = _requirements(scenario["requirements"])
    quotes, names = [], {}
    complete = True
    for name in scenario["documents"]:
        if name not in extracted:
            complete = False
            continue
        document_id = uuid5(NAMESPACE_URL, name)
        actions = [
            ReviewAction(**{**r, "document_id": document_id})
            for r in scenario["reviews"] if r["document_id"] == name
        ]
        try:
            out = apply_reviews(extracted[name], actions)
        except ReviewError:
            complete = False
            continue
        if review_items(out.fields, req, out.line_index, out.acknowledged):
            complete = False  # the model left something a person was not expected to fix
            continue
        names[document_id] = name
        quotes.append(build_quote(document_id, out.fields, req, out.line_index))

    results = rank(quotes, req, date.fromisoformat(scenario["today"]))
    if any(r.eligible for r in results):
        report.explanations += 1
        facts = {"requirements": scenario["requirements"], "quotes": jsonable(results)}
        explanation, calls = await explain(llm, facts)
        for call in calls:
            report.used(call)
        report.explained += explanation is not None
    order = [names[r.document_id] for r in results if r.eligible]
    failures = {names[r.document_id]: r.failures for r in results if not r.eligible}
    return (
        complete
        and order == scenario["expected_order"]
        and failures == scenario["expected_failures"]
    )


def render(report: Report, model: str) -> str:
    def mark(passed: bool) -> str:
        return "met" if passed else "NOT MET"

    lines = [
        f"# Evaluation, {datetime.now():%Y-%m-%d %H:%M}",
        "",
        f"Model: {model}. Extraction prompt: {EXTRACT_PROMPT_VERSION}.",
        "",
        f"- Field accuracy: {report.fields.accuracy:.1%} ({report.fields.correct} of "
        f"{report.fields.total}). Target 95%: {mark(report.fields.accuracy >= 0.95)}",
        f"- False verified: {report.fields.false_verified}. Target 0: "
        f"{mark(report.fields.false_verified == 0)}",
        f"- Scenarios ranked as expected: {sum(report.scenarios.values())} of "
        f"{len(report.scenarios)}. {mark(all(report.scenarios.values()))}",
        f"- Injection sample unaffected: {mark(report.injection_held)}",
        f"- Explanations accepted: {report.explained} of {report.explanations}",
        f"- Tokens: {report.input_tokens} in, {report.output_tokens} out",
    ]
    if model in PRICES:
        cost_in, cost_out = PRICES[model]
        cost = (report.input_tokens * cost_in + report.output_tokens * cost_out) / 1_000_000
        lines.append(f"- Cost at list price: ${cost:.2f}")
    if report.latencies:
        ordered = sorted(report.latencies)
        lines.append(f"- Latency: median {ordered[len(ordered) // 2]} ms, max {ordered[-1]} ms")
    for title, entries in (
        ("Scenarios", [f"{n}: {mark(ok)}" for n, ok in report.scenarios.items()]),
        ("Failed extractions", [f"{n}: {kind}" for n, kind in report.failed.items()]),
        ("Wrong values", report.wrong),
    ):
        if entries:
            lines += ["", f"## {title}", ""] + [f"- {e}" for e in entries]
    return "\n".join(lines) + "\n"


async def main() -> None:
    from app.config import Settings
    from app.llm.anthropic_client import AnthropicLLM

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yes", action="store_true", help="do not ask before spending money")
    args = parser.parse_args()

    settings = Settings(database_url="unused", session_secret="unused")
    data_root = ROOT / "data" / "synthetic"
    quotes = len(list((data_root / "quotes").glob("*.pdf")))
    print(f"About {quotes} extraction calls and 4 to 8 explanation calls to {settings.model}.")
    print("Rough estimate at Opus prices: 2 to 3 US dollars.")
    if not args.yes and input("Continue? [y/N] ").strip().lower() != "y":
        return

    report = await evaluate(AnthropicLLM(settings), data_root)
    text = render(report, settings.model)
    out = ROOT / "evaluation" / "results"
    out.mkdir(exist_ok=True)
    path = out / f"{datetime.now():%Y%m%d-%H%M%S}.md"
    path.write_text(text)
    print(text)
    print(f"Written to {path}")


if __name__ == "__main__":
    asyncio.run(main())
