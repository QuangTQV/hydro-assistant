"""Shared FastAPI dependencies: configured adapters, created once per process."""

from collections.abc import Callable
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, HTTPException, status
from qdrant_client import QdrantClient

from hydro.adapters.attendance import SqlAttendance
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
from hydro.adapters.vector_index import ChunkIndex, HybridRetriever
from hydro.api.auth import current_user
from hydro.config import Settings, get_settings
from hydro.models.auth import User
from hydro.models.hr import HrCatalog
from hydro.services.hr import AttendanceSource, IntentClassifier
from hydro.services.knowledge import AnswerWriter, QueryExpander, Retriever
from hydro.workers.celery_app import celery_app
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


def require_role(user: User, role: str) -> None:
    if role not in user.roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bạn không có quyền thực hiện thao tác này")


CurrentUser = Annotated[User, Depends(current_user)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
DatabaseDep = Annotated[Database, Depends(get_database)]
