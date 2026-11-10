"""Documents and their versions in PostgreSQL (tenant isolation by row-level security)."""

import json

from sqlalchemy import Connection, RowMapping, text

from hydro.models.documents import (
    Classification,
    DocumentRecord,
    DocumentStatus,
    VersionRecord,
    VersionStatus,
)

_DOCUMENT_COLUMNS = (
    'tenant_id, id, title, doc_group AS "group", classification, status, current_version, '
    "created_by"
)
_VERSION_COLUMNS = (
    "tenant_id, document_id, version, sha256, filename, size_bytes, status, uploaded_by, "
    "approved_by, error, original_sha256, original_filename"
)


def _document(row: RowMapping) -> DocumentRecord:
    return DocumentRecord.model_validate(dict(row))


def _version(row: RowMapping) -> VersionRecord:
    return VersionRecord.model_validate(dict(row))


def get_document(connection: Connection, document_id: str) -> DocumentRecord | None:
    row = (
        connection.execute(
            text(f"SELECT {_DOCUMENT_COLUMNS} FROM documents WHERE id = :id"),
            {"id": document_id},
        )
        .mappings()
        .first()
    )
    return _document(row) if row else None


def list_documents(connection: Connection) -> list[DocumentRecord]:
    rows = connection.execute(
        text(f"SELECT {_DOCUMENT_COLUMNS} FROM documents ORDER BY title"),
    ).mappings()
    return [_document(row) for row in rows]


def get_version(connection: Connection, document_id: str, version: int) -> VersionRecord | None:
    row = (
        connection.execute(
            text(
                f"SELECT {_VERSION_COLUMNS} FROM document_versions "
                "WHERE document_id = :id AND version = :version"
            ),
            {"id": document_id, "version": version},
        )
        .mappings()
        .first()
    )
    return _version(row) if row else None


def add_version(
    connection: Connection,
    tenant_id: str,
    document_id: str,
    title: str,
    group: str,
    classification: Classification,
    sha256: str,
    filename: str,
    size_bytes: int,
    uploaded_by: str,
    original_sha256: str | None = None,
    original_filename: str | None = None,
) -> VersionRecord:
    """Create the document if new, then a pending version numbered after the latest one."""
    connection.execute(
        text(
            "INSERT INTO documents "
            "(tenant_id, id, title, doc_group, classification, status, current_version, created_by) "
            "VALUES (:tenant, :id, :title, :group, :classification, 'pending', 0, :user) "
            "ON CONFLICT (tenant_id, id) DO UPDATE SET title = EXCLUDED.title, "
            "doc_group = EXCLUDED.doc_group, classification = EXCLUDED.classification"
        ),
        {
            "tenant": tenant_id,
            "id": document_id,
            "title": title,
            "group": group,
            "classification": classification.value,
            "user": uploaded_by,
        },
    )
    version = connection.execute(
        text("SELECT COALESCE(MAX(version), 0) + 1 FROM document_versions WHERE document_id = :id"),
        {"id": document_id},
    ).scalar_one()
    connection.execute(
        text(
            "INSERT INTO document_versions (tenant_id, document_id, version, sha256, filename, "
            "size_bytes, status, uploaded_by, original_sha256, original_filename) VALUES (:tenant, "
            ":id, :version, :sha, :filename, :size, 'pending', :user, :orig_sha, :orig_name)"
        ),
        {
            "tenant": tenant_id,
            "id": document_id,
            "version": version,
            "sha": sha256,
            "filename": filename,
            "size": size_bytes,
            "user": uploaded_by,
            "orig_sha": original_sha256 or sha256,
            "orig_name": original_filename or filename,
        },
    )
    created = get_version(connection, document_id, int(version))
    if created is None:
        raise RuntimeError("Inserted version is not visible in its own transaction")
    return created


def set_version_status(
    connection: Connection,
    document_id: str,
    version: int,
    status: VersionStatus,
    *,
    approved_by: str | None = None,
    report: dict[str, object] | None = None,
    error: str | None = None,
) -> None:
    connection.execute(
        text(
            "UPDATE document_versions SET status = :status, "
            "approved_by = COALESCE(:approved_by, approved_by), "
            "approved_at = CASE WHEN :approved_by IS NULL THEN approved_at ELSE now() END, "
            "report = COALESCE(CAST(:report AS jsonb), report), error = :error "
            "WHERE document_id = :id AND version = :version"
        ),
        {
            "status": status,
            "approved_by": approved_by,
            "report": json.dumps(report, ensure_ascii=False) if report is not None else None,
            "error": error,
            "id": document_id,
            "version": version,
        },
    )


def set_document_status(
    connection: Connection,
    document_id: str,
    status: DocumentStatus,
    current_version: int | None = None,
) -> None:
    connection.execute(
        text(
            "UPDATE documents SET status = :status, "
            "current_version = COALESCE(:version, current_version) WHERE id = :id"
        ),
        {"status": status, "version": current_version, "id": document_id},
    )


def withdraw_versions(connection: Connection, document_id: str) -> None:
    connection.execute(
        text(
            "UPDATE document_versions SET status = 'withdrawn' "
            "WHERE document_id = :id AND status IN ('approved', 'indexing', 'indexed', 'pending')"
        ),
        {"id": document_id},
    )
