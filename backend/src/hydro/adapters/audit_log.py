"""Append-only audit log in PostgreSQL with a per-tenant hash chain."""

import json
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Connection, RowMapping, text

from hydro.models.audit import AuditEvent, AuditRecord
from hydro.models.kpi import KpiEvent
from hydro.services.audit import append_event


def record_event(connection: Connection, event: AuditEvent) -> AuditRecord:
    """Append within the caller's transaction, so the event commits with the action it records."""
    connection.execute(text("SELECT pg_advisory_xact_lock(hashtext(:t))"), {"t": event.tenant_id})
    row = (
        connection.execute(
            text(
                "SELECT tenant_id, actor_id, action, resource, at, details, previous_hash, hash "
                "FROM audit_events WHERE tenant_id = :t ORDER BY seq DESC LIMIT 1"
            ),
            {"t": event.tenant_id},
        )
        .mappings()
        .first()
    )
    previous = _record(row) if row else None
    record = append_event(previous, event)
    connection.execute(
        text(
            "INSERT INTO audit_events "
            "(tenant_id, actor_id, action, resource, at, details, previous_hash, hash) "
            "VALUES (:tenant_id, :actor_id, :action, :resource, :at, CAST(:details AS jsonb), "
            ":previous_hash, :hash)"
        ),
        {
            **event.model_dump(exclude={"details"}),
            "details": json.dumps(event.details, ensure_ascii=False),
            "previous_hash": record.previous_hash,
            "hash": record.hash,
        },
    )
    return record


def tenant_records(connection: Connection, tenant_id: str) -> Sequence[AuditRecord]:
    rows = connection.execute(
        text(
            "SELECT tenant_id, actor_id, action, resource, at, details, previous_hash, hash "
            "FROM audit_events WHERE tenant_id = :t ORDER BY seq"
        ),
        {"t": tenant_id},
    ).mappings()
    return [_record(row) for row in rows]


def _record(row: RowMapping) -> AuditRecord:
    data = dict(row)
    event = AuditEvent.model_validate(
        {key: data[key] for key in ("tenant_id", "actor_id", "action", "resource", "at", "details")}
    )
    return AuditRecord(event=event, previous_hash=data["previous_hash"], hash=data["hash"])


def events_between(connection: Connection, start: datetime, end: datetime) -> list[KpiEvent]:
    rows = connection.execute(
        text(
            "SELECT action, actor_id, at, details FROM audit_events "
            "WHERE at >= :start AND at < :end ORDER BY seq"
        ),
        {"start": start, "end": end},
    ).mappings()
    return [KpiEvent.model_validate(dict(row)) for row in rows]


def answer_owner(connection: Connection, answer_id: str) -> str | None:
    """The user who received the answer with this id, if any."""
    return connection.execute(
        text(
            "SELECT actor_id FROM audit_events WHERE action IN ('knowledge.ask', 'hr.ask') "
            "AND details->>'answer_id' = :id LIMIT 1"
        ),
        {"id": answer_id},
    ).scalar_one_or_none()
