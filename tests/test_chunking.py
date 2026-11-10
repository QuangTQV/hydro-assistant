import pytest

from hydro.models.documents import Classification, PageText, Section
from hydro.services.chunking import (
    DocumentNotLoadable,
    page_chunks,
    pages_without_text,
    split_text,
)
from tests.factories import meta


def test_split_text_respects_limit_and_overlaps() -> None:
    text = " ".join(f"từ{i}" for i in range(400))
    parts = split_text(text, max_chars=300, overlap=50)
    assert all(len(part) <= 300 for part in parts)
    assert len(parts) > 1
    assert parts[0][-20:].split()[-1] in parts[1]


def test_chunks_are_page_bound_and_carry_section_path() -> None:
    sections = [Section(title="Sự cố", level=0, start_page=2, end_page=2, path=("Sự cố",))]
    pages = [PageText(number=1, text="Giới thiệu"), PageText(number=2, text="Xử lý quá nhiệt")]
    chunks = page_chunks(meta(), pages, sections, max_chars=500, overlap=50)
    assert [(c.page, c.section_path) for c in chunks] == [(1, ()), (2, ("Sự cố",))]
    assert chunks[1].indexed_text.startswith("Quy trình vận hành tổ máy › Sự cố\n")


@pytest.mark.parametrize(
    "overrides",
    [{"approved": False}, {"classification": Classification.FORBIDDEN}],
)
def test_unapproved_or_forbidden_documents_are_refused(overrides: dict[str, object]) -> None:
    with pytest.raises(DocumentNotLoadable):
        page_chunks(meta(**overrides), [PageText(number=1, text="x")], [], 500, 50)


def test_pages_without_text_are_reported_for_ocr() -> None:
    pages = [PageText(number=1, text="có chữ"), PageText(number=2, text="  \n")]
    assert pages_without_text(pages) == [2]
