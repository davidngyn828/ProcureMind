import pytest

from app.domain.review import ReviewAction, ReviewError, apply_reviews
from app.domain.verification import FieldStatus, FieldValue


def field(path, raw="$580", value="580", status=FieldStatus.unverified):
    return FieldValue(path, raw, raw, 1, value, status, [(0, 0, 1, 1)])


PRICE = "line_items[0].unit_price"


def act(type_, **more):
    more.setdefault("reason", "checked with vendor")
    return ReviewAction(type=type_, document_id="00000000-0000-0000-0000-000000000001", **more)


def test_confirm_trusts_the_value_and_leaves_the_original_alone():
    original = {PRICE: field(PRICE)}
    outcome = apply_reviews(original, [act("confirm", path=PRICE)])
    assert outcome.fields[PRICE].status == FieldStatus.confirmed
    assert original[PRICE].status == FieldStatus.unverified


def test_correct_parses_the_new_text_and_drops_the_old_highlight():
    outcome = apply_reviews({PRICE: field(PRICE)}, [act("correct", path=PRICE, value="$560.00")])
    value = outcome.fields[PRICE]
    assert (value.value, value.status, value.boxes) == ("560.00", FieldStatus.corrected, [])


def test_correct_can_supply_a_field_the_extraction_lacks():
    outcome = apply_reviews({}, [act("correct", path="line_items[0].ram", value="16 GB")])
    assert outcome.fields["line_items[0].ram"].value == "16"


def test_select_acknowledge_and_exclude():
    fields = {
        "line_items[0].ram": field("line_items[0].ram"),
        "line_items[1].ram": field("line_items[1].ram"),
    }
    outcome = apply_reviews(
        fields,
        [act("select_line", line_index=1), act("acknowledge", code="totals_disagree"),
         act("exclude")],
    )
    assert (outcome.line_index, outcome.acknowledged, outcome.excluded) == (
        1, {"totals_disagree"}, True,
    )


@pytest.mark.parametrize(
    "fields,action",
    [
        ({}, act("confirm", path=PRICE)),
        ({PRICE: field(PRICE, None, None, FieldStatus.not_found)}, act("confirm", path=PRICE)),
        ({PRICE: field(PRICE, "call us", None, FieldStatus.unparseable)},
         act("confirm", path=PRICE)),
        ({}, act("correct", path=PRICE, value="ask sales")),
        ({}, act("correct", path=PRICE)),
        ({}, act("correct", path="line_items[0].colour", value="red")),
        ({}, act("correct", path=PRICE, value="$5", reason="  ")),
        ({}, act("acknowledge", code="needs_value")),
        ({PRICE: field(PRICE)}, act("select_line", line_index=3)),
    ],
)
def test_rejects_actions_that_do_not_make_sense(fields, action):
    with pytest.raises(ReviewError):
        apply_reviews(fields, [action])


@pytest.mark.parametrize(
    "path",
    ["payment_terms", "delivery", "valid_until", "tax", "stated_total", "fees[0].condition",
     "fees[0].optional", "line_items[0].quantity"],
)
def test_a_reviewer_can_say_a_value_is_not_stated(path):
    fields = {path: field(path, "50% deposit", None, FieldStatus.unparseable)}
    cleared = apply_reviews(fields, [act("not_stated", path=path)]).fields[path]
    assert (cleared.raw_text, cleared.value, cleared.status) == (None, None, FieldStatus.not_found)


@pytest.mark.parametrize(
    "path", ["vendor_name", "currency", PRICE, "line_items[0].ram", "fees[0].amount"]
)
def test_what_the_ranking_needs_cannot_be_marked_not_stated(path):
    with pytest.raises(ReviewError):
        apply_reviews({path: field(path)}, [act("not_stated", path=path)])


@pytest.mark.parametrize(
    "change",
    [act("correct", path=PRICE, value="$560"), act("select_line", line_index=0)],
)
def test_an_acknowledgement_does_not_outlive_the_numbers_it_was_about(change):
    accept = act("acknowledge", code="totals_disagree")
    assert apply_reviews({PRICE: field(PRICE)}, [accept, change]).acknowledged == set()
    assert apply_reviews({PRICE: field(PRICE)}, [change, accept]).acknowledged == {
        "totals_disagree"
    }
