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


def test_vietnamese_chapter_and_article_headings_skip_the_contents_page() -> None:
    from hydro.models.documents import PageText
    from hydro.services.sections import legal_headings

    pages = [
        PageText(number=1, text="MỤC LỤC\nĐiều 1. Phạm vi ........ 2\nĐiều 2. Đối tượng ....... 2"),
        PageText(number=2, text="Chương I\nQUY ĐỊNH CHUNG\nĐiều 1. Phạm vi điều chỉnh\nNội dung"),
        PageText(number=3, text="Điều 2. Đối tượng áp dụng\ntheo Điều 1. nêu trên"),
        PageText(number=4, text="Chương II. VẬN HÀNH\nĐiều 3. Khởi động tổ máy\n..."),
    ]
    headings = legal_headings(pages)
    assert [(h.level, h.page, h.title) for h in headings] == [
        (0, 2, "Chương I QUY ĐỊNH CHUNG"),
        (1, 2, "Điều 1. Phạm vi điều chỉnh"),
        (1, 3, "Điều 2. Đối tượng áp dụng"),
        (0, 4, "Chương II VẬN HÀNH"),
        (1, 4, "Điều 3. Khởi động tổ máy"),
    ]
    sections = sections_from_bookmarks(headings, 4)
    assert section_path_for_page(sections, 3) == (
        "Chương I QUY ĐỊNH CHUNG",
        "Điều 2. Đối tượng áp dụng",
    )


def test_too_few_articles_are_not_trusted() -> None:
    from hydro.models.documents import PageText
    from hydro.services.sections import legal_headings

    assert legal_headings([PageText(number=1, text="Điều 5. Một dòng trích dẫn")]) == []
