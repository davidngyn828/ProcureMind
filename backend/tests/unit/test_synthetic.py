import importlib.util
from uuid import NAMESPACE_URL, uuid5

import pytest

from app.documents.pdf import UploadError, inspect_pdf, locate
from app.domain.comparison import build_quote, rank, review_items
from app.domain.contracts import QuoteExtraction
from app.domain.review import ReviewAction, apply_reviews
from app.domain.verification import FieldStatus, verify_extraction
from tests.synthetic import ROOT, quote_data, quote_pdf, requirements, scenarios, today

NAMES = sorted(p.stem for p in (ROOT / "quotes").glob("*.pdf"))


def verified_fields(name):
    extraction = QuoteExtraction.model_validate(quote_data(name)["extraction"])
    return verify_extraction(extraction, inspect_pdf(quote_pdf(name)))


def test_same_seed_gives_identical_bytes(tmp_path):
    spec = importlib.util.spec_from_file_location("generate", ROOT / "generate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.generate(tmp_path)
    for path in sorted((ROOT / "quotes").iterdir()) + [ROOT / "scenarios.json"]:
        assert (tmp_path / path.relative_to(ROOT)).read_bytes() == path.read_bytes(), path.name


def test_at_least_20_quotes():
    assert len(NAMES) >= 20


@pytest.mark.parametrize("name", NAMES)
def test_ideal_extraction_verifies_to_expected_values(name):
    fields = verified_fields(name)
    assert {f.path: f.value for f in fields} == quote_data(name)["expected"]
    assert {f.status for f in fields} <= {FieldStatus.verified, FieldStatus.not_found}
    data = quote_pdf(name)
    for f in fields:
        if f.status == FieldStatus.verified:
            assert locate(data, f.page, f.quote), f.path


@pytest.mark.parametrize("name", sorted(scenarios()))
def test_scenario_ranks_as_expected_after_reviews(name):
    scenario = scenarios()[name]
    req = requirements(scenario)
    quotes, names = [], {}
    for document in scenario["documents"]:
        document_id = uuid5(NAMESPACE_URL, document)
        actions = [
            ReviewAction(**{**r, "document_id": document_id})
            for r in scenario["reviews"]
            if r["document_id"] == document
        ]
        fields = {f.path: f for f in verified_fields(document)}
        outcome = apply_reviews(fields, actions)
        if outcome.excluded:
            continue
        assert review_items(outcome.fields, req, outcome.line_index, outcome.acknowledged) == [], (
            document
        )
        names[document_id] = document
        quotes.append(build_quote(document_id, outcome.fields, req, outcome.line_index))
    results = rank(quotes, req, today(scenario))
    assert [names[r.document_id] for r in results if r.eligible] == scenario["expected_order"]
    failures = {names[r.document_id]: r.failures for r in results if not r.eligible}
    assert failures == scenario["expected_failures"]


def test_demo_needs_exactly_one_review():
    scenario = scenarios()["demo"]
    req = requirements(scenario)
    flagged = [
        item
        for document in scenario["documents"]
        for item in review_items({f.path: f for f in verified_fields(document)}, req, None, set())
    ]
    assert len(flagged) == 1 == len(scenario["reviews"])


def test_scanned_sample_is_rejected():
    with pytest.raises(UploadError) as error:
        inspect_pdf((ROOT / "rejected" / "scanned.pdf").read_bytes())
    assert error.value.code == "no_text"


@pytest.mark.parametrize("name", NAMES)
def test_amounts_are_printed_in_the_currency_the_quote_declares(name):
    declared = quote_data(name)["expected"]["currency"]
    text = " ".join(inspect_pdf(quote_pdf(name)))
    others = {symbol for code, symbol in (("USD", "$"), ("EUR", "\u20ac"), ("GBP", "\u00a3"))
              if code != declared}
    assert not others & set(text)
