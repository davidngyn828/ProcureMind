from app.domain.numbers import unknown_numbers

FACTS = '{"landed_total": "285200.00", "ram_gb": 16, "model": "Latitude 5450"}'


def test_accepts_the_same_number_written_differently():
    assert unknown_numbers(["It costs $285,200.00, or 285,200."], FACTS) == []
    assert unknown_numbers(["The Latitude 5450 has 16GB."], FACTS) == []


def test_reports_numbers_that_are_not_in_the_facts():
    assert unknown_numbers(["Saves 800 overall", "about 29% cheaper"], FACTS) == ["800", "29"]


def test_does_not_accept_part_of_a_known_number():
    assert unknown_numbers(["Only 2852 more"], FACTS) == ["2852"]


def test_digits_inside_document_ids_are_not_facts():
    facts = '{"quotes": [{"document_id": "7a1c4e2b-0000-4000-8000-00000000012f", "rank": 1}]}'
    assert unknown_numbers(["Saves 7 percent, 4 days sooner"], facts) == ["7", "4"]


def test_field_paths_are_not_facts():
    facts = '{"price_path": "line_items[0].price_tiers[3].unit_price"}'
    assert unknown_numbers(["3 vendors"], facts) == ["3"]
