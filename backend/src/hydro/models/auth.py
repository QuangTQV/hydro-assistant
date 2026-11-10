"""Authenticated user identity, taken only from a verified token."""

from pydantic import BaseModel, ConfigDict


class User(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    tenant_id: str
    name: str
    roles: frozenset[str]
    # Employee code from the identity provider; personal HR data is looked up only by this.
    employee_id: str | None = None
