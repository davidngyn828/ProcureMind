import pytest

from app.domain.verification import FieldStatus, normalize, verify_extraction
from tests.unit.builders import NOTHING, extraction, line, src

PAGES = ["Acme Ltd\nUnit price: $580.00\nMemory 16\u00a0GB"]


def price_field(source):
    fields = verify_extraction(extraction(line_items=[line(unit_price=source)]), PAGES)
    return next(f for f in fields if f.path == "line_items[0].unit_price")


def test_verified():
    field = price_field(src("$580.00", "Unit price: $580.00"))
    assert (field.status, field.value) == (FieldStatus.verified, "580.00")


@pytest.mark.parametrize(
    "source,status",
    [
        (src("$500.00", "Unit price: $500.00"), "unverified"),  # quote not on the page
        (src("$58.00", "Unit price: $580.00"), "unverified"),  # value cut short
        (src("$580.00", "Unit price: $580.00", page=2), "unverified"),
        (src("$580.00", "Unit price: $580.00", alternatives=["$590"]), "ambiguous"),
        (src("Unit price", "Unit price"), "unparseable"),
        (NOTHING, "not_found"),
    ],
)
def test_statuses(source, status):
    assert price_field(source).status == status


@pytest.mark.parametrize(
    "page,quote",
    [
        ("Memory  16\nGB", "Memory 16 GB"),
        ("Back o\ufb03ce copy", "office copy"),
        ("Vendor\u2019s price \u2013 net", "vendor's price - net"),
    ],
)
def test_layout_and_punctuation_differences_still_match(page, quote):
    assert normalize(quote) in normalize(page)


def test_paths_and_canonical_values():
    ext = extraction(
        vendor_name=src("Acme Ltd"),
        line_items=[line(ram=src("16 GB", "Memory 16 GB"))],
    )
    values = {f.path: f.value for f in verify_extraction(ext, PAGES)}
    assert values["vendor_name"] == "Acme Ltd"
    assert values["line_items[0].ram"] == "16"
    assert values["stated_total"] is None
