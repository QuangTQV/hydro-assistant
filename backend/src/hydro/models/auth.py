"""Authenticated user identity, taken only from a verified token."""

from pydantic import BaseModel, ConfigDict


class User(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    tenant_id: str
    name: str
    roles: frozenset[str]
