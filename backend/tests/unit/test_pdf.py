import pymupdf
import pytest

from app.documents.pdf import UploadError, inspect_pdf, locate, render_page
from app.documents.storage import load, save


def make_pdf(*pages: str, **save_args) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        doc.new_page().insert_text((50, 60), text)
    return doc.tobytes(**save_args)


def image_only_pdf() -> bytes:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 10, 10), False)
    pixmap.clear_with(200)
    doc = pymupdf.open()
    doc.new_page().insert_image(pymupdf.Rect(0, 0, 100, 100), pixmap=pixmap)
    return doc.tobytes()


def test_returns_page_texts():
    pages = inspect_pdf(make_pdf("Unit price: $580", "Page two"))
    assert [p.strip() for p in pages] == ["Unit price: $580", "Page two"]


@pytest.mark.parametrize(
    "data,code",
    [
        (b"\x89PNG\r\n\x1a\n rest", "not_pdf"),
        (b"%PDF-1.7 junk", "corrupt"),
        (
            make_pdf("x", encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o"),
            "encrypted",
        ),
        (image_only_pdf(), "no_text"),
        (make_pdf(*["x"] * 21), "too_many_pages"),
        (b"%PDF-" + b"0" * (10 * 1024 * 1024), "too_large"),
    ],
)
def test_rejects(data, code):
    with pytest.raises(UploadError) as error:
        inspect_pdf(data)
    assert error.value.code == code
    assert error.value.message


def test_locate_returns_boxes_within_unit_square():
    boxes = locate(make_pdf("Unit price: $580.00"), 1, "price: $580.00")
    assert len(boxes) == 1
    x0, y0, x1, y1 = boxes[0]
    assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1


def test_locate_finds_quote_spanning_two_lines():
    assert len(locate(make_pdf("Total amount due\n$290,000.00"), 1, "due $290,000.00")) == 2


def test_locate_returns_nothing_when_absent():
    data = make_pdf("Unit price: $580.00")
    assert locate(data, 1, "$999") == []
    assert locate(data, 7, "Unit") == []


def test_render_page_is_png():
    assert render_page(make_pdf("x"), 1).startswith(b"\x89PNG")


def test_saved_name_ignores_user_filename(tmp_path):
    name = save(tmp_path / "files", b"%PDF-data")
    assert name.endswith(".pdf") and "/" not in name
    assert load(tmp_path / "files", name) == b"%PDF-data"
