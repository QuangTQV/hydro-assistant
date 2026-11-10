"""Background tasks. Each task reloads its state from the database and records audit events."""

import logging
from datetime import UTC, datetime
from functools import lru_cache

from qdrant_client import QdrantClient

from hydro.adapters.audit_log import record_event
from hydro.adapters.database import Database
from hydro.adapters.document_store import (
    get_document,
    get_version,
    set_document_status,
    set_version_status,
)
from hydro.adapters.embeddings import Embedder
from hydro.adapters.file_store import FileStore
from hydro.adapters.ocr import TesseractOcr
from hydro.adapters.usage import metered, usage_details
from hydro.adapters.vector_index import ChunkIndex
from hydro.config import get_settings
from hydro.models.audit import AuditEvent
from hydro.models.documents import DocumentMeta
from hydro.workers.briefing import run_daily_briefing
from hydro.workers.celery_app import celery_app
from hydro.workers.ingest import ingest_pdf
from hydro.workers.zalo import run_zalo_message

logger = logging.getLogger(__name__)
SYSTEM_ACTOR = "system"


@lru_cache
def database() -> Database:
    return Database(get_settings())


@lru_cache
def chunk_index() -> ChunkIndex:
    settings = get_settings()
    client = QdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None,
    )
    return ChunkIndex(client, settings.qdrant_collection, settings.embedding_dimension)


def _event(tenant_id: str, action: str, resource: str, **details: str | int) -> AuditEvent:
    return AuditEvent(
        tenant_id=tenant_id,
        actor_id=SYSTEM_ACTOR,
        action=action,
        resource=resource,
        at=datetime.now(UTC),
        details=dict(details),
    )


def run_ingestion(tenant_id: str, document_id: str, version: int) -> None:
    settings = get_settings()
    db = database()
    resource = f"document:{document_id}:v{version}"
    with db.tenant(tenant_id) as connection:
        document = get_document(connection, document_id)
        record = get_version(connection, document_id, version)
        if document is None or record is None or record.status != "approved":
            logger.warning("ingestion skipped", extra={"resource": resource})
            return
        set_version_status(connection, document_id, version, "indexing")
        set_document_status(connection, document_id, "indexing")
    meta = DocumentMeta(
        id=document.id,
        tenant_id=tenant_id,
        title=document.title,
        group=document.group,
        classification=document.classification,
        version=version,
        sha256=record.sha256,
        approved=True,
    )
    try:
        data = FileStore(settings.storage_root).get(tenant_id, record.sha256)
        ocr = TesseractOcr(settings) if settings.ocr_enabled else None
        with metered() as calls:
            report = ingest_pdf(data, meta, settings, Embedder(settings), chunk_index(), ocr)
    except Exception as exc:
        # Recorded in the database and re-raised so the worker marks the task failed.
        message = f"{type(exc).__name__}: {exc}"[:500]
        with db.tenant(tenant_id) as connection:
            set_version_status(connection, document_id, version, "failed", error=message)
            set_document_status(connection, document_id, "failed")
            record_event(connection, _event(tenant_id, "document.index_failed", resource))
        raise
    with db.tenant(tenant_id) as connection:
        set_version_status(
            connection, document_id, version, "indexed", report=report.model_dump(mode="json")
        )
        set_document_status(connection, document_id, "indexed", current_version=version)
        record_event(
            connection,
            _event(
                tenant_id,
                "document.indexed",
                resource,
                chunks=report.chunk_count,
                ocr_pages=len(report.ocr_pages),
                unreadable_pages=len(report.unreadable_pages),
                **usage_details(calls),
            ),
        )


@celery_app.task(name="hydro.ingest_version")
def ingest_version(tenant_id: str, document_id: str, version: int) -> None:
    run_ingestion(tenant_id, document_id, version)


@celery_app.task(name="hydro.daily_briefing")
def daily_briefing(tenant_id: str) -> int:
    deliveries = run_daily_briefing(get_settings(), database(), tenant_id, datetime.now(UTC))
    return sum(1 for d in deliveries if d.ok)


@celery_app.task(name="hydro.zalo_message")
def zalo_message(tenant_id: str, external_id: str, text: str) -> None:
    run_zalo_message(get_settings(), database(), tenant_id, external_id, text)
