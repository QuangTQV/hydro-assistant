"""Document ingestion workflow: read, mask if required, chunk, embed and index one approved PDF."""

import hashlib
import logging

from pydantic import BaseModel, ConfigDict

from hydro.adapters.embeddings import Embedder
from hydro.adapters.pdf import read_pdf
from hydro.adapters.vector_index import ChunkIndex
from hydro.config import Settings
from hydro.models.documents import Classification, DocumentMeta, PageText
from hydro.services.chunking import page_chunks, pages_without_text
from hydro.services.pii import mask_personal_data
from hydro.services.sections import sections_from_bookmarks

logger = logging.getLogger(__name__)


class IngestReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    document_id: str
    version: int
    page_count: int
    section_count: int
    chunk_count: int
    pages_needing_ocr: tuple[int, ...]
    masked_items: int


def file_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ingest_pdf(
    data: bytes,
    meta: DocumentMeta,
    settings: Settings,
    embedder: Embedder,
    index: ChunkIndex,
) -> IngestReport:
    if file_sha256(data) != meta.sha256:
        raise ValueError(f"Content hash of {meta.id} does not match its metadata")
    content = read_pdf(data)
    pages = list(content.pages)
    masked_items = 0
    if meta.classification is Classification.REDACT_FIRST:
        masked_pages: list[PageText] = []
        for page in pages:
            masked = mask_personal_data(page.text)
            masked_items += sum(masked.counts.values())
            masked_pages.append(PageText(number=page.number, text=masked.text))
        pages = masked_pages
    sections = sections_from_bookmarks(content.bookmarks, len(pages))
    chunks = page_chunks(
        meta, pages, sections, settings.chunk_max_chars, settings.chunk_overlap_chars
    )
    vectors = embedder.embed([chunk.indexed_text for chunk in chunks])
    index.ensure_collection()
    # A new version replaces the old one entirely.
    index.delete_document(meta.tenant_id, meta.id)
    index.upsert(chunks, vectors)
    missing = tuple(pages_without_text(pages))
    report = IngestReport(
        document_id=meta.id,
        version=meta.version,
        page_count=len(pages),
        section_count=len(sections),
        chunk_count=len(chunks),
        pages_needing_ocr=missing,
        masked_items=masked_items,
    )
    logger.info(
        "document indexed",
        extra={
            "document_id": meta.id,
            "version": meta.version,
            "chunks": report.chunk_count,
            "pages_needing_ocr": len(missing),
        },
    )
    return report
