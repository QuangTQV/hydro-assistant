"""Hash chain over audit events: changing or removing any record breaks every later hash."""

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC

from hydro.models.audit import AuditEvent, AuditRecord

GENESIS_HASH = "0" * 64


def event_hash(previous_hash: str, event: AuditEvent) -> str:
    # UTC with microseconds, so the hash survives a round trip through the database.
    data = event.model_dump(mode="json")
    data["at"] = event.at.astimezone(UTC).isoformat(timespec="microseconds")
    canonical = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(f"{previous_hash}\n{canonical}".encode()).hexdigest()


def append_event(previous: AuditRecord | None, event: AuditEvent) -> AuditRecord:
    previous_hash = previous.hash if previous else GENESIS_HASH
    return AuditRecord(
        event=event, previous_hash=previous_hash, hash=event_hash(previous_hash, event)
    )


def first_broken_record(records: Sequence[AuditRecord]) -> int | None:
    """Index of the first record whose link or hash does not verify, or None if intact."""
    expected_previous = GENESIS_HASH
    for index, record in enumerate(records):
        if record.previous_hash != expected_previous:
            return index
        if record.hash != event_hash(record.previous_hash, record.event):
            return index
        expected_previous = record.hash
    return None
