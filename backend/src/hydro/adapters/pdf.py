"""PDF text layer and bookmarks. Scanned pages come back empty and are routed to OCR."""

import io

import pypdfium2 as pdfium
from pydantic import BaseModel, ConfigDict

from hydro.models.documents import Bookmark, PageText


class PdfContent(BaseModel):
    model_config = ConfigDict(frozen=True)

    pages: tuple[PageText, ...]
    bookmarks: tuple[Bookmark, ...]


class PdfUnreadable(ValueError):
    """The bytes are not a readable PDF."""


def read_pdf(data: bytes) -> PdfContent:
    try:
        document = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        raise PdfUnreadable("File is not a readable PDF") from exc
    try:
        pages: list[PageText] = []
        for index in range(len(document)):
            page = document[index]
            text_page = page.get_textpage()
            text = text_page.get_text_range().replace("\r\n", "\n").replace("\r", "\n")
            pages.append(PageText(number=index + 1, text=text))
            text_page.close()
            page.close()
        bookmarks: list[Bookmark] = []
        for item in document.get_toc():
            title = item.get_title().strip()
            destination = item.get_dest()
            page_index = destination.get_index() if destination is not None else None
            if title and page_index is not None:
                bookmarks.append(Bookmark(title=title, level=item.level, page=page_index + 1))
    finally:
        document.close()
    return PdfContent(pages=tuple(pages), bookmarks=tuple(bookmarks))


def render_page_png(data: bytes, page_number: int, dpi: int = 110) -> bytes:
    """One page as PNG, for showing the cited page next to an answer."""
    document = pdfium.PdfDocument(data)
    try:
        if not 1 <= page_number <= len(document):
            raise PdfUnreadable(f"Page {page_number} does not exist")
        page = document[page_number - 1]
        # pypdfium2 annotates scale as int but renders fractional scales correctly.
        scale: float = dpi / 72
        bitmap = page.render(scale=scale)  # pyright: ignore[reportArgumentType]
        buffer = io.BytesIO()
        bitmap.to_pil().save(buffer, format="PNG", optimize=True)
        bitmap.close()
        page.close()
        return buffer.getvalue()
    finally:
        document.close()
