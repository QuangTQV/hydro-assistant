"""Split approved document pages into page-bound chunks carrying document and section context."""

from collections.abc import Sequence

from hydro.models.documents import Chunk, Classification, DocumentMeta, PageText, Section
from hydro.services.sections import section_path_for_page


class DocumentNotLoadable(ValueError):
    """The document is not approved or is classified as not to be loaded."""


def split_text(text: str, max_chars: int, overlap: int) -> list[str]:
    """Windows of at most max_chars, cut at paragraph, line or word boundaries."""
    text = text.strip()
    if len(text) <= max_chars:
        return [text] if text else []
    parts: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + max_chars)
        if end < len(text):
            window = text[start:end]
            cut = max(window.rfind("\n\n"), window.rfind("\n"), window.rfind(" "))
            if cut > max_chars // 2:
                end = start + cut
        parts.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return [part for part in parts if part]


def page_chunks(
    meta: DocumentMeta,
    pages: Sequence[PageText],
    sections: Sequence[Section],
    max_chars: int,
    overlap: int,
) -> list[Chunk]:
    if not meta.approved:
        raise DocumentNotLoadable(f"Document {meta.id} is not approved for loading")
    if meta.classification is Classification.FORBIDDEN:
        raise DocumentNotLoadable(f"Document {meta.id} is classified as not to be loaded")
    chunks: list[Chunk] = []
    for page in pages:
        path = section_path_for_page(sections, page.number)
        for part, text in enumerate(split_text(page.text, max_chars, overlap)):
            chunks.append(
                Chunk(
                    id=f"{meta.id}:v{meta.version}:p{page.number}:{part}",
                    tenant_id=meta.tenant_id,
                    document_id=meta.id,
                    document_title=meta.title,
                    version=meta.version,
                    group=meta.group,
                    page=page.number,
                    part=part,
                    section_path=path,
                    text=text,
                )
            )
    return chunks


def pages_without_text(pages: Sequence[PageText]) -> list[int]:
    """Pages with no text layer; they need OCR and must be reported, not silently skipped."""
    return [page.number for page in pages if not page.text.strip()]
