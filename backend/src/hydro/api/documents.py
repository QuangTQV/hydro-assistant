"""Document library routes: upload, approve, withdraw, list and view cited pages."""

import hashlib
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict

from hydro.adapters.audit_log import record_event
from hydro.adapters.document_store import (
    add_version,
    get_document,
    get_version,
    list_documents,
    set_document_status,
    set_version_status,
    withdraw_versions,
)
from hydro.adapters.file_store import FileStore
from hydro.adapters.pdf import PdfUnreadable, read_pdf, render_page_png
from hydro.adapters.vector_index import ChunkIndex
from hydro.api.deps import (
    CurrentUser,
    DatabaseDep,
    Enqueue,
    SettingsDep,
    get_chunk_index,
    get_enqueue,
    get_file_store,
    require_role,
)
from hydro.models.audit import AuditEvent
from hydro.models.auth import User
from hydro.models.documents import Classification, DocumentRecord, VersionRecord
from hydro.services.documents import (
    LifecycleError,
    can_read,
    check_approval,
    check_upload,
    check_withdrawal,
)
from hydro.services.knowledge import user_scope

router = APIRouter(prefix="/api/documents", tags=["documents"])
FileStoreDep = Annotated[FileStore, Depends(get_file_store)]


class DocumentView(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    title: str
    group: str
    status: str
    current_version: int


def _event(user: User, action: str, resource: str, **details: str | int) -> AuditEvent:
    return AuditEvent(
        tenant_id=user.tenant_id,
        actor_id=user.id,
        action=action,
        resource=resource,
        at=datetime.now(UTC),
        details=dict(details),
    )


def _view(document: DocumentRecord) -> DocumentView:
    return DocumentView(
        id=document.id,
        title=document.title,
        group=document.group,
        status=document.status,
        current_version=document.current_version,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def upload(
    user: CurrentUser,
    settings: SettingsDep,
    db: DatabaseDep,
    files: FileStoreDep,
    file: Annotated[UploadFile, File()],
    document_id: Annotated[str, Form(pattern=r"^[A-Za-z0-9._-]{1,120}$")],
    title: Annotated[str, Form(min_length=1, max_length=300)],
    group: Annotated[str, Form(min_length=1, max_length=60)],
    classification: Annotated[Classification, Form()],
) -> VersionRecord:
    require_role(user, settings.document_admin_role)
    try:
        check_upload(classification)
    except LifecycleError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    data = await file.read(settings.upload_max_bytes + 1)
    if len(data) > settings.upload_max_bytes:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Tệp quá lớn")
    try:
        read_pdf(data)
    except PdfUnreadable as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Tệp không phải PDF hợp lệ"
        ) from exc
    sha256 = hashlib.sha256(data).hexdigest()
    files.put(user.tenant_id, sha256, data)
    with db.tenant(user.tenant_id) as connection:
        version = add_version(
            connection,
            user.tenant_id,
            document_id,
            title,
            group,
            classification,
            sha256,
            file.filename or "document.pdf",
            len(data),
            user.id,
        )
        record_event(
            connection,
            _event(
                user,
                "document.uploaded",
                f"document:{document_id}:v{version.version}",
                sha256=sha256,
                size_bytes=len(data),
            ),
        )
    return version


@router.post("/{document_id}/versions/{version}/approve")
def approve(
    document_id: str,
    version: int,
    user: CurrentUser,
    settings: SettingsDep,
    db: DatabaseDep,
    enqueue: Annotated[Enqueue, Depends(get_enqueue)],
) -> VersionRecord:
    require_role(user, settings.document_approver_role)
    with db.tenant(user.tenant_id) as connection:
        record = get_version(connection, document_id, version)
        if record is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy phiên bản tài liệu")
        try:
            check_approval(record, user, settings.separate_approver)
        except LifecycleError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
        set_version_status(connection, document_id, version, "approved", approved_by=user.id)
        record_event(
            connection, _event(user, "document.approved", f"document:{document_id}:v{version}")
        )
    enqueue(user.tenant_id, document_id, version)
    with db.tenant(user.tenant_id) as connection:
        approved = get_version(connection, document_id, version)
    if approved is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy phiên bản tài liệu")
    return approved


@router.post("/{document_id}/withdraw")
def withdraw(
    document_id: str,
    user: CurrentUser,
    settings: SettingsDep,
    db: DatabaseDep,
    index: Annotated[ChunkIndex, Depends(get_chunk_index)],
) -> DocumentView:
    require_role(user, settings.document_admin_role)
    with db.tenant(user.tenant_id) as connection:
        document = get_document(connection, document_id)
        if document is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy tài liệu")
        try:
            check_withdrawal(document)
        except LifecycleError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
        # Remove from search first: a withdrawn document must never be cited again.
        index.delete_document(user.tenant_id, document_id)
        withdraw_versions(connection, document_id)
        set_document_status(connection, document_id, "withdrawn")
        record_event(connection, _event(user, "document.withdrawn", f"document:{document_id}"))
        updated = get_document(connection, document_id)
    if updated is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy tài liệu")
    return _view(updated)


@router.get("")
def documents(user: CurrentUser, settings: SettingsDep, db: DatabaseDep) -> list[DocumentView]:
    with db.tenant(user.tenant_id) as connection:
        records = list_documents(connection)
    if settings.document_admin_role in user.roles:
        return [_view(d) for d in records]
    scope = user_scope(user, settings.role_groups)
    return [_view(d) for d in records if can_read(d, scope)]


@router.get("/{document_id}/pages/{page}.png")
def page_image(
    document_id: str,
    page: int,
    user: CurrentUser,
    settings: SettingsDep,
    db: DatabaseDep,
    files: FileStoreDep,
) -> Response:
    with db.tenant(user.tenant_id) as connection:
        document = get_document(connection, document_id)
        record = (
            get_version(connection, document_id, document.current_version) if document else None
        )
    scope = user_scope(user, settings.role_groups)
    if document is None or record is None or not can_read(document, scope):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy trang tài liệu")
    try:
        image = render_page_png(files.get(user.tenant_id, record.sha256), page)
    except PdfUnreadable as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy trang tài liệu") from exc
    return Response(content=image, media_type="image/png", headers={"Cache-Control": "private"})
