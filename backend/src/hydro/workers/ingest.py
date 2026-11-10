"""Document ingestion workflow: read, OCR, mask if required, chunk, embed and index one PDF."""

import hashlib
import logging
from collections.abc import Sequence
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

from hydro.adapters.embeddings import Embedder
from hydro.adapters.pdf import read_pdf
from hydro.adapters.vector_index import ChunkIndex
from hydro.config import Settings
from hydro.models.documents import Classification, DocumentMeta, PageText
from hydro.services.chunking import page_chunks, pages_without_text
from hydro.services.pii import mask_personal_data
from hydro.services.sections import legal_headings, sections_from_bookmarks

logger = logging.getLogger(__name__)


class PageReader(Protocol):
    def read_pages(self, pdf: bytes, page_numbers: Sequence[int]) -> list[PageText]: ...


class IngestReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    document_id: str
    version: int
    page_count: int
    section_source: Literal["bookmarks", "legal_headings", "none"]
    section_count: int
    chunk_count: int
    ocr_pages: tuple[int, ...]
    unreadable_pages: tuple[int, ...]
    masked_items: int


def file_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _with_ocr(pdf: bytes, pages: list[PageText], ocr: PageReader | None) -> list[PageText]:
    missing = pages_without_text(pages)
    if not missing or ocr is None:
        return pages
    recognized = {page.number: page for page in ocr.read_pages(pdf, missing)}
    return [recognized.get(page.number, page) for page in pages]


def _masked(pages: Sequence[PageText]) -> tuple[list[PageText], int]:
    result: list[PageText] = []
    total = 0
    for page in pages:
        masked = mask_personal_data(page.text)
        total += sum(masked.counts.values())
        result.append(page.model_copy(update={"text": masked.text}))
    return result, total


def ingest_pdf(
    data: bytes,
    meta: DocumentMeta,
    settings: Settings,
    embedder: Embedder,
    index: ChunkIndex,
    ocr: PageReader | None,
) -> IngestReport:
    if file_sha256(data) != meta.sha256:
        raise ValueError(f"Content hash of {meta.id} does not match its metadata")
    content = read_pdf(data)
    pages = _with_ocr(data, list(content.pages), ocr)
    masked_items = 0
    if meta.classification is Classification.REDACT_FIRST:
        pages, masked_items = _masked(pages)
    if content.bookmarks:
        source: Literal["bookmarks", "legal_headings", "none"] = "bookmarks"
        headings = list(content.bookmarks)
    else:
        headings = legal_headings(pages)
        source = "legal_headings" if headings else "none"
    sections = sections_from_bookmarks(headings, len(pages))
    chunks = page_chunks(
        meta, pages, sections, settings.chunk_max_chars, settings.chunk_overlap_chars
    )
    vectors = embedder.embed([chunk.indexed_text for chunk in chunks])
    index.ensure_collection()
    # A new version replaces the old one entirely.
    index.delete_document(meta.tenant_id, meta.id)
    index.upsert(chunks, vectors)
    report = IngestReport(
        document_id=meta.id,
        version=meta.version,
        page_count=len(pages),
        section_source=source,
        section_count=len(sections),
        chunk_count=len(chunks),
        ocr_pages=tuple(page.number for page in pages if page.source == "ocr"),
        unreadable_pages=tuple(pages_without_text(pages)),
        masked_items=masked_items,
    )
    logger.info(
        "document indexed",
        extra={
            "document_id": meta.id,
            "version": meta.version,
            "chunks": report.chunk_count,
            "ocr_pages": len(report.ocr_pages),
            "unreadable_pages": len(report.unreadable_pages),
        },
    )
    return report
