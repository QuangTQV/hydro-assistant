import pytest

from hydro.adapters.pdf import PdfUnreadable, read_pdf
from tests.factories import minimal_pdf


def test_reads_page_text_and_bookmarks() -> None:
    data = minimal_pdf(
        ["Operating procedure", "Fault handling"], [("1 General", 1), ("2 Faults", 2)]
    )
    content = read_pdf(data)
    assert [p.number for p in content.pages] == [1, 2]
    assert "Fault handling" in content.pages[1].text
    assert [(b.title, b.page) for b in content.bookmarks] == [("1 General", 1), ("2 Faults", 2)]


def test_non_pdf_bytes_are_rejected() -> None:
    with pytest.raises(PdfUnreadable):
        read_pdf(b"not a pdf")
