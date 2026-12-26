import pymupdf

from app.domain.verification import Box, normalize

MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 20

pymupdf.TOOLS.mupdf_display_errors(False)


class UploadError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def inspect_pdf(data: bytes) -> list[str]:
    """Return the text of each page, or raise UploadError saying why the file is unusable."""
    if len(data) > MAX_BYTES:
        raise UploadError("too_large", "The file is larger than 10 MB")
    if not data.startswith(b"%PDF-"):
        raise UploadError("not_pdf", "The file is not a PDF")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                raise UploadError("encrypted", "The PDF is password protected")
            if doc.page_count == 0:
                raise UploadError("corrupt", "The PDF is damaged and cannot be read")
            if doc.page_count > MAX_PAGES:
                raise UploadError("too_many_pages", f"The PDF has more than {MAX_PAGES} pages")
            pages = [page.get_text() for page in doc]
    except UploadError:
        raise
    except Exception as error:
        raise UploadError("corrupt", "The PDF is damaged and cannot be read") from error
    if not any(page.strip() for page in pages):
        raise UploadError("no_text", "The PDF has no text layer (scanned files are not supported)")
    return pages


def locate(data: bytes, page: int, quote: str) -> list[Box]:
    """Highlight boxes (fractions of the page) for the words covering `quote`, one per line."""
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if not 1 <= page <= doc.page_count:
            return []
        sheet = doc[page - 1]
        words = sheet.get_text("words")
        width, height = sheet.rect.width, sheet.rect.height

    text, spans = "", []
    for word in words:
        piece = normalize(word[4])
        if not piece:
            continue
        start = len(text) + (1 if text else 0)
        text = f"{text} {piece}" if text else piece
        spans.append((start, len(text), word))

    needle = normalize(quote)
    at = text.find(needle) if needle else -1
    if at < 0:
        return []
    lines: dict[tuple[int, int], list] = {}
    for start, end, word in spans:
        if end > at and start < at + len(needle):
            lines.setdefault((word[5], word[6]), []).append(word)

    def clamp(value: float) -> float:
        return round(min(max(value, 0.0), 1.0), 5)

    return [
        (
            clamp(min(w[0] for w in line) / width),
            clamp(min(w[1] for w in line) / height),
            clamp(max(w[2] for w in line) / width),
            clamp(max(w[3] for w in line) / height),
        )
        for line in lines.values()
    ]


def render_page(data: bytes, page: int) -> bytes:
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        return doc[page - 1].get_pixmap(dpi=110).tobytes("png")
