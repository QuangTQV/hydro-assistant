"""Section tree of a document from its PDF bookmarks.

Only reliable sources are used: PDF bookmarks, or Vietnamese "Chương/Điều" headings. A wrong
section path misleads retrieval more than a missing one, so other pages keep only the title.
"""

import re
from collections.abc import Sequence

from hydro.models.documents import Bookmark, PageText, Section


def sections_from_bookmarks(bookmarks: Sequence[Bookmark], page_count: int) -> list[Section]:
    usable = [b for b in bookmarks if 1 <= b.page <= page_count and b.title.strip()]
    sections: list[Section] = []
    stack: list[tuple[int, str]] = []
    for index, bookmark in enumerate(usable):
        while stack and stack[-1][0] >= bookmark.level:
            stack.pop()
        title = bookmark.title.strip()
        stack.append((bookmark.level, title))
        end_page = page_count
        for later in usable[index + 1 :]:
            if later.level <= bookmark.level:
                end_page = max(bookmark.page, later.page - 1)
                break
        sections.append(
            Section(
                title=title,
                level=bookmark.level,
                start_page=bookmark.page,
                end_page=end_page,
                path=tuple(name for _, name in stack),
            )
        )
    return sections


def section_path_for_page(sections: Sequence[Section], page: int) -> tuple[str, ...]:
    """Path of the deepest section covering the page; the latest-starting one wins ties."""
    covering = [s for s in sections if s.start_page <= page <= s.end_page]
    if not covering:
        return ()
    best = max(covering, key=lambda s: (len(s.path), s.start_page))
    return best.path


# Vietnamese administrative documents (quy chế, quy trình, nội quy) number their structure as
# "Chương I" / "Điều 12." at the start of a line. These headings are reliable enough to build
# sections when the PDF has no bookmarks; table-of-contents lines (dot leaders) are ignored.
_CHAPTER = re.compile(r"^\s*chương\s+([ivxlc]+|\d+)\b[.:]?\s*(.*)$", re.IGNORECASE)
_ARTICLE = re.compile(r"^\s*điều\s+(\d+)\s*[.:]\s*(.*)$", re.IGNORECASE)
_TOC_LINE = re.compile(r"(\.{4,}|…{2,}|\s{2,})\s*[ivxlc\d]+\s*$", re.IGNORECASE)
_ROMAN = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
MIN_ARTICLES = 3


def _number(token: str) -> int:
    if token.isdigit():
        return int(token)
    total = 0
    values = [_ROMAN[ch] for ch in token.lower()]
    for index, value in enumerate(values):
        total += -value if index + 1 < len(values) and value < values[index + 1] else value
    return total


def _chapter_title(label: str, rest: str, following: str) -> str:
    """Chapter titles often sit on the next line in capitals: "Chương I" / "QUY ĐỊNH CHUNG"."""
    if rest.strip():
        return f"{label} {rest.strip()}"
    candidate = following.strip()
    if candidate and candidate.upper() == candidate and len(candidate) <= 120:
        return f"{label} {candidate}"
    return label


def legal_headings(pages: Sequence[PageText]) -> list[Bookmark]:
    """Chapter and article headings in reading order with strictly increasing numbers."""
    found: list[Bookmark] = []
    last_chapter = 0
    last_article = 0
    for page in pages:
        lines = page.text.splitlines()
        for index, line in enumerate(lines):
            if _TOC_LINE.search(line):
                continue
            following = lines[index + 1] if index + 1 < len(lines) else ""
            chapter = _CHAPTER.match(line)
            if chapter:
                number = _number(chapter.group(1))
                if number > last_chapter:
                    last_chapter = number
                    label = f"Chương {chapter.group(1).upper()}"
                    title = _chapter_title(label, chapter.group(2), following)
                    found.append(Bookmark(title=title, level=0, page=page.number))
                continue
            article = _ARTICLE.match(line)
            if article and article.group(2).strip():
                number = int(article.group(1))
                if number > last_article:
                    last_article = number
                    title = f"Điều {number}. {article.group(2).strip()}"
                    found.append(Bookmark(title=title, level=1, page=page.number))
    if sum(1 for b in found if b.level == 1) < MIN_ARTICLES:
        return []
    if not any(b.level == 0 for b in found):
        return [b.model_copy(update={"level": 0}) for b in found]
    return found
