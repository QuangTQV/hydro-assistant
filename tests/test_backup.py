import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import make_url

from hydro.adapters.backup import BackupError, libpq_url, sha256_file, verify
from hydro.models.backup import BackupFile, BackupManifest


def _backup(root: Path) -> Path:
    (root / "database.dump").write_bytes(b"dump")
    manifest = BackupManifest(
        created_at=datetime(2026, 11, 10, tzinfo=UTC),
        database_revision="0004",
        collection="c",
        files=(
            BackupFile(
                name="database.dump", sha256=sha256_file(root / "database.dump"), size_bytes=4
            ),
        ),
        row_counts={"documents": 1},
    )
    (root / "manifest.json").write_text(manifest.model_dump_json())
    return root


def test_intact_backup_verifies(tmp_path: Path) -> None:
    assert verify(_backup(tmp_path)).database_revision == "0004"


def test_modified_or_missing_files_are_refused(tmp_path: Path) -> None:
    root = _backup(tmp_path)
    (root / "database.dump").write_bytes(b"dumq")
    with pytest.raises(BackupError, match="modified"):
        verify(root)
    (root / "database.dump").unlink()
    with pytest.raises(BackupError):
        verify(root)


def test_manifest_is_required(tmp_path: Path) -> None:
    with pytest.raises(BackupError):
        verify(tmp_path)
    (tmp_path / "manifest.json").write_text(json.dumps({"x": 1}))
    with pytest.raises(BackupError):
        verify(tmp_path)


def test_libpq_url_drops_the_driver_suffix() -> None:
    url = make_url("postgresql+psycopg://u:p@h:5432/d")
    assert libpq_url(url) == "postgresql://u:p@h:5432/d"
