from hydro.models.documents import Bookmark
from hydro.services.sections import section_path_for_page, sections_from_bookmarks


def test_sections_nest_by_level_and_end_before_the_next_sibling() -> None:
    bookmarks = [
        Bookmark(title="1. Tổng quan", level=0, page=1),
        Bookmark(title="2. Vận hành", level=0, page=3),
        Bookmark(title="2.1 Khởi động", level=1, page=3),
        Bookmark(title="2.2 Dừng máy", level=1, page=5),
        Bookmark(title="3. Sự cố", level=0, page=7),
    ]
    sections = sections_from_bookmarks(bookmarks, page_count=9)
    by_title = {s.title: s for s in sections}
    assert (by_title["1. Tổng quan"].start_page, by_title["1. Tổng quan"].end_page) == (1, 2)
    assert by_title["2.2 Dừng máy"].path == ("2. Vận hành", "2.2 Dừng máy")
    assert by_title["2.2 Dừng máy"].end_page == 6
    assert by_title["3. Sự cố"].end_page == 9
    assert section_path_for_page(sections, 4) == ("2. Vận hành", "2.1 Khởi động")
    assert section_path_for_page(sections, 8) == ("3. Sự cố",)


def test_bookmarks_outside_the_document_are_ignored() -> None:
    sections = sections_from_bookmarks([Bookmark(title="Phụ lục", level=0, page=40)], 10)
    assert sections == []
    assert section_path_for_page(sections, 3) == ()
