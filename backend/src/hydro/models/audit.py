"""Append-only audit trail entries with a hash chain for tamper evidence."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

type AuditValue = str | int | float | bool


class AuditEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    tenant_id: str
    actor_id: str
    action: str = Field(min_length=1)
    resource: str
    at: datetime
    details: dict[str, AuditValue] = Field(default_factory=dict)


class AuditRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    event: AuditEvent
    previous_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    hash: str = Field(pattern=r"^[0-9a-f]{64}$")
