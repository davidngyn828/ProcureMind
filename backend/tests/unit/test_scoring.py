from app.domain.contracts import QuoteExtraction
from app.domain.verification import FieldStatus, FieldValue
from app.llm.synthetic import synthetic_llm
from run_eval import evaluate, render
from scoring import score_fields
from tests.synthetic import ROOT

PRICE = "line_items[0].unit_price"


def got(path, value, status=FieldStatus.verified):
    return FieldValue(path, value, value, 1, value, status)


def test_all_correct():
    score = score_fields({PRICE: "580", "tax": None},
                         [got(PRICE, "580"), got("tax", None, FieldStatus.not_found)])
    assert (score.total, score.correct, score.false_verified) == (2, 2, 0)


def test_wrong_but_verified_required_field_is_a_false_verification():
    score = score_fields({PRICE: "580"}, [got(PRICE, "58")])
    assert (score.correct, score.false_verified) == (0, 1)


def test_wrong_but_flagged_is_not():
    score = score_fields({PRICE: "580"}, [got(PRICE, "58", FieldStatus.unverified)])
    assert (score.correct, score.false_verified) == (0, 0)


def test_missing_and_invented_values_count():
    assert score_fields({PRICE: "580"}, []).correct == 0
    invented = score_fields({}, [got("line_items[1].unit_price", "1")])
    assert invented.false_verified == 1


async def test_perfect_model_scores_perfectly():
    report = await evaluate(synthetic_llm(ROOT), ROOT)
    assert report.fields.correct == report.fields.total > 0
    assert report.fields.false_verified == 0
    assert all(report.scenarios.values()) and len(report.scenarios) == 4
    assert report.injection_held
    text = render(report, model="claude-opus-5-6")
    assert "100.0%" in text and "False verified: 0" in text


async def test_a_failed_extraction_is_reported_not_raised():
    llm = synthetic_llm(ROOT)
    good = llm.handler

    def refuse_northwind(system, content, output):
        result = good(system, content, output)
        if output is QuoteExtraction and result.vendor_name.raw_text == "Northwind Systems":
            from app.llm.client import LLMError

            raise LLMError("refusal")
        return result

    llm.handler = refuse_northwind
    report = await evaluate(llm, ROOT)
    assert report.failed == {"northwind": "refusal"}
    assert report.fields.correct < report.fields.total
    assert report.scenarios["demo"] is False


def test_a_wrong_verified_price_tier_is_a_false_verification():
    path = "line_items[0].price_tiers[1].unit_price"
    assert score_fields({path: "550"}, [got(path, "55")]).false_verified == 1
