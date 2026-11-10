"""Section tree of a document from its PDF bookmarks.

Only bookmarks are trusted here: a wrong section path misleads retrieval more than a missing one.
Pages without a trustworthy section keep only the document title (see chunking).
"""

from collections.abc import Sequence

from hydro.models.documents import Bookmark, Section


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
