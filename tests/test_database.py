"""PostgreSQL guarantees: tenant isolation by RLS and an append-only, verifiable audit log."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from hydro.adapters.audit_log import record_event, tenant_records
from hydro.adapters.database import Database
from hydro.adapters.document_store import add_version, get_document, list_documents
from hydro.models.audit import AuditEvent
from hydro.models.documents import Classification
from hydro.services.audit import first_broken_record

SHA = "b" * 64


def _add(db: Database, tenant: str, document_id: str) -> None:
    with db.tenant(tenant) as connection:
        add_version(
            connection,
            tenant,
            document_id,
            "Quy trình",
            "van_hanh",
            Classification.ALLOWED,
            SHA,
            "qt.pdf",
            10,
            "u1",
        )


def test_tenants_cannot_see_each_others_documents(database: Database) -> None:
    _add(database, "nm-a", "QT-1")
    with database.tenant("nm-b") as connection:
        assert get_document(connection, "QT-1") is None
        assert list_documents(connection) == []
    with database.tenant("nm-a") as connection:
        assert get_document(connection, "QT-1") is not None


def test_rows_for_another_tenant_cannot_be_written(database: Database) -> None:
    with pytest.raises(DBAPIError), database.tenant("nm-a") as connection:
        connection.execute(
            text(
                "INSERT INTO documents (tenant_id, id, title, doc_group, classification, "
                "status, current_version, created_by) "
                "VALUES ('nm-b', 'X', 't', 'g', 'allowed', 'pending', 0, 'u')"
            )
        )


def test_versions_are_numbered_per_document(database: Database) -> None:
    _add(database, "nm-v", "QT-2")
    with database.tenant("nm-v") as connection:
        second = add_version(
            connection,
            "nm-v",
            "QT-2",
            "Quy trình",
            "van_hanh",
            Classification.ALLOWED,
            "c" * 64,
            "qt2.pdf",
            12,
            "u1",
        )
    assert second.version == 2
    assert second.status == "pending"


def _event(tenant: str, action: str) -> AuditEvent:
    return AuditEvent(
        tenant_id=tenant,
        actor_id="u1",
        action=action,
        resource="knowledge",
        at=datetime.now(UTC),
        details={"points": 1, "status": "answered"},
    )


def test_audit_chain_survives_the_database_round_trip(database: Database) -> None:
    with database.tenant("nm-audit") as connection:
        for action in ("login", "knowledge.ask", "document.uploaded"):
            record_event(connection, _event("nm-audit", action))
    with database.tenant("nm-audit") as connection:
        records = tenant_records(connection, "nm-audit")
    assert len(records) == 3
    assert first_broken_record(records) is None


def test_audit_events_cannot_be_changed_or_deleted(database: Database) -> None:
    with database.tenant("nm-imm") as connection:
        record_event(connection, _event("nm-imm", "login"))
    with pytest.raises(DBAPIError), database.tenant("nm-imm") as connection:
        connection.execute(text("UPDATE audit_events SET action = 'x'"))
    with pytest.raises(DBAPIError), database.tenant("nm-imm") as connection:
        connection.execute(text("DELETE FROM audit_events"))
