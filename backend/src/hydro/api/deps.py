"""Shared FastAPI dependencies: configured adapters, created once per process."""

from collections.abc import Callable
from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, HTTPException, status
from qdrant_client import QdrantClient
from sqlalchemy.exc import SQLAlchemyError

from hydro.adapters.attendance import SqlAttendance
from hydro.adapters.audit_log import record_event
from hydro.adapters.counters import CounterStore, RedisCounters
from hydro.adapters.database import Database
from hydro.adapters.embeddings import Embedder
from hydro.adapters.file_store import FileStore
from hydro.adapters.hr_catalog import load_hr_catalog
from hydro.adapters.llm import (
    GatewayAnswerWriter,
    GatewayIntentClassifier,
    GatewayQueryExpander,
    GatewayReranker,
    StructuredChat,
)
from hydro.adapters.malware import ClamdScanner, ScannerUnavailable
from hydro.adapters.vector_index import ChunkIndex, HybridRetriever
from hydro.api.auth import current_user
from hydro.config import Settings, get_settings
from hydro.models.audit import AuditEvent, AuditValue
from hydro.models.auth import User
from hydro.models.hr import HrCatalog
from hydro.services.hr import AttendanceSource, IntentClassifier
from hydro.services.knowledge import AnswerWriter, QueryExpander, Retriever
from hydro.workers.celery_app import celery_app
from hydro.workers.controls import Scanner, UploadRejected, check_rate_limit, scan_upload
from hydro.workers.tasks import run_ingestion
from hydro.workers.zalo import run_zalo_message

type Enqueue = Callable[[str, str, int], None]
type ZaloDispatch = Callable[[str, str, str], None]


@lru_cache
def get_database() -> Database:
    return Database(get_settings())


@lru_cache
def get_file_store() -> FileStore:
    return FileStore(get_settings().storage_root)


@lru_cache
def get_chunk_index() -> ChunkIndex:
    settings = get_settings()
    client = QdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None,
    )
    return ChunkIndex(client, settings.qdrant_collection, settings.embedding_dimension)


@lru_cache
def get_retriever() -> Retriever:
    settings = get_settings()
    reranker = GatewayReranker(get_chat()) if settings.rerank else None
    return HybridRetriever(Embedder(settings), get_chunk_index(), settings, reranker)


@lru_cache
def get_chat() -> StructuredChat:
    return StructuredChat(get_settings())


def get_writer() -> AnswerWriter:
    return GatewayAnswerWriter(get_chat())


def get_expander() -> QueryExpander | None:
    return GatewayQueryExpander(get_chat()) if get_settings().query_expansion else None


def get_hr_catalog() -> HrCatalog:
    return load_hr_catalog(get_settings().hr_catalog_path)


def get_classifier() -> IntentClassifier:
    return GatewayIntentClassifier(get_chat())


@lru_cache
def get_attendance() -> AttendanceSource | None:
    settings = get_settings()
    return SqlAttendance(settings) if settings.attendance_database_url is not None else None


def get_enqueue() -> Enqueue:
    def enqueue(tenant_id: str, document_id: str, version: int) -> None:
        if get_settings().tasks_inline:
            run_ingestion(tenant_id, document_id, version)
        else:
            celery_app.send_task("hydro.ingest_version", args=[tenant_id, document_id, version])

    return enqueue


def get_zalo_dispatch() -> ZaloDispatch:
    def dispatch(tenant_id: str, external_id: str, text: str) -> None:
        settings = get_settings()
        if settings.tasks_inline:
            run_zalo_message(settings, get_database(), tenant_id, external_id, text)
        else:
            celery_app.send_task("hydro.zalo_message", args=[tenant_id, external_id, text[:2000]])

    return dispatch


@lru_cache
def get_counters() -> CounterStore:
    return RedisCounters(get_settings().redis_url)


@lru_cache
def get_scanner() -> Scanner | None:
    settings = get_settings()
    return ClamdScanner(settings) if settings.clamav_host else None


def audit_read(db: Database, user: User, action: str, resource: str, **details: AuditValue) -> None:
    """Record a data read (YC 3.2.5: every data query is logged); no audit, no data."""
    try:
        with db.tenant(user.tenant_id) as connection:
            record_event(
                connection,
                AuditEvent(
                    tenant_id=user.tenant_id,
                    actor_id=user.id,
                    action=action,
                    resource=resource,
                    at=datetime.now(UTC),
                    details=dict(details),
                ),
            )
    except SQLAlchemyError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Không ghi được nhật ký, vui lòng thử lại"
        ) from exc


def enforce_rate_limit(settings: Settings, counters: CounterStore, user: User) -> None:
    decision = check_rate_limit(settings, counters, user.tenant_id, user.id)
    if not decision.allowed:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, decision.message)


def guard_upload(
    settings: Settings,
    scanner: Scanner | None,
    db: Database,
    user: User,
    filename: str,
    data: bytes,
) -> None:
    try:
        scan_upload(settings, scanner, db, user.tenant_id, user.id, filename, data)
    except UploadRejected as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Tệp bị từ chối: phát hiện mã độc"
        ) from exc
    except ScannerUnavailable as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Dịch vụ quét mã độc chưa sẵn sàng"
        ) from exc


def require_role(user: User, role: str) -> None:
    if role not in user.roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bạn không có quyền thực hiện thao tác này")


CurrentUser = Annotated[User, Depends(current_user)]
CountersDep = Annotated[CounterStore, Depends(get_counters)]
ScannerDep = Annotated[Scanner | None, Depends(get_scanner)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
DatabaseDep = Annotated[Database, Depends(get_database)]
