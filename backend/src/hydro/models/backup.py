"""Backup manifests (YC 6.4 item 8, 10.5)."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class BackupFile(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    sha256: str
    size_bytes: int


class BackupManifest(BaseModel):
    model_config = ConfigDict(frozen=True)

    created_at: datetime
    database_revision: str
    collection: str
    files: tuple[BackupFile, ...]
    row_counts: dict[str, int]
