from datetime import UTC, datetime

from hydro.models.audit import AuditEvent, AuditRecord
from hydro.services.audit import append_event, first_broken_record


def _event(action: str) -> AuditEvent:
    return AuditEvent(
        tenant_id="default",
        actor_id="u1",
        action=action,
        resource="knowledge",
        at=datetime(2026, 11, 10, tzinfo=UTC),
        details={"points": 2},
    )


def _chain() -> list[AuditRecord]:
    records: list[AuditRecord] = []
    for action in ("login", "ask", "ask"):
        records.append(append_event(records[-1] if records else None, _event(action)))
    return records


def test_intact_chain_verifies() -> None:
    assert first_broken_record(_chain()) is None


def test_edited_record_breaks_the_chain() -> None:
    records = _chain()
    edited = records[1].model_copy(update={"event": _event("delete")})
    assert first_broken_record([records[0], edited, records[2]]) == 1


def test_removed_record_breaks_the_chain() -> None:
    records = _chain()
    assert first_broken_record([records[0], records[2]]) == 1
