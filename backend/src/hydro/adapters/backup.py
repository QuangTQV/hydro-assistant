"""Backup, verified restore and restore drills for PostgreSQL, Qdrant and the file store.

Every artifact is listed in manifest.json with its SHA-256; restore refuses a backup whose files
do not match. Commands never print connection strings or credentials.
"""

import hashlib
import json
import secrets
import subprocess
import tarfile
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import httpx
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.engine import URL

from hydro.adapters.database import Database
from hydro.adapters.file_store import FileStore
from hydro.config import Settings
from hydro.models.backup import BackupFile, BackupManifest

DATABASE_FILE = "database.dump"
VECTORS_FILE = "vectors.snapshot"
STORAGE_FILE = "storage.tar.gz"
MANIFEST_FILE = "manifest.json"
COUNTED_TABLES = (
    "documents",
    "document_versions",
    "audit_events",
    "tickets",
    "ticket_events",
    "metric_values",
    "metric_plans",
    "repair_tasks",
    "briefings",
    "channel_links",
)


class BackupError(RuntimeError):
    """A backup or restore step failed or the backup is not intact."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def libpq_url(url: URL) -> str:
    """postgresql://... for pg_dump/pg_restore (without the SQLAlchemy driver suffix)."""
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


def _run(command: Sequence[str], step: str) -> None:
    try:
        result = subprocess.run(list(command), capture_output=True, text=True, check=False)
    except FileNotFoundError as exc:
        raise BackupError(f"{step}: command not found: {command[0]}") from exc
    if result.returncode != 0:
        # Error text can echo the connection string; keep only its last line, without URLs.
        tail = (result.stderr.strip().splitlines() or [""])[-1]
        safe = " ".join(word for word in tail.split() if "://" not in word)[:300]
        raise BackupError(f"{step} failed: {safe}")


def row_counts(url: URL) -> dict[str, int]:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            return {
                table: int(connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one())
                for table in COUNTED_TABLES
            }
    finally:
        engine.dispose()


def _revision(url: URL) -> str:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            return str(
                connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            )
    finally:
        engine.dispose()


def _qdrant(settings: Settings) -> httpx.Client:
    headers = (
        {"api-key": settings.qdrant_api_key.get_secret_value()} if settings.qdrant_api_key else {}
    )
    return httpx.Client(base_url=settings.qdrant_url, headers=headers, timeout=600)


def backup(settings: Settings, target: Path) -> BackupManifest:
    target.mkdir(parents=True, exist_ok=False)
    url = make_url(settings.database_url.get_secret_value())
    counts = row_counts(url)
    _run(
        [
            settings.pg_dump_command,
            "--format=custom",
            "--no-owner",
            f"--dbname={libpq_url(url)}",
            f"--file={target / DATABASE_FILE}",
        ],
        "pg_dump",
    )
    collection = settings.qdrant_collection
    with _qdrant(settings) as client:
        created = client.post(f"/collections/{collection}/snapshots")
        created.raise_for_status()
        name = created.json()["result"]["name"]
        with client.stream("GET", f"/collections/{collection}/snapshots/{name}") as response:
            response.raise_for_status()
            with (target / VECTORS_FILE).open("wb") as handle:
                for chunk in response.iter_bytes():
                    handle.write(chunk)
        client.delete(f"/collections/{collection}/snapshots/{name}")
    with tarfile.open(target / STORAGE_FILE, "w:gz") as archive:
        if settings.storage_root.exists():
            archive.add(settings.storage_root, arcname="storage")
    files = tuple(
        BackupFile(name=n, sha256=sha256_file(target / n), size_bytes=(target / n).stat().st_size)
        for n in (DATABASE_FILE, VECTORS_FILE, STORAGE_FILE)
    )
    manifest = BackupManifest(
        created_at=datetime.now(UTC),
        database_revision=_revision(url),
        collection=collection,
        files=files,
        row_counts=counts,
    )
    (target / MANIFEST_FILE).write_text(manifest.model_dump_json(indent=2))
    return manifest


def verify(source: Path) -> BackupManifest:
    try:
        manifest = BackupManifest.model_validate_json((source / MANIFEST_FILE).read_bytes())
    except (OSError, ValueError) as exc:
        raise BackupError("Backup has no valid manifest") from exc
    for item in manifest.files:
        path = source / item.name
        if not path.exists() or sha256_file(path) != item.sha256:
            raise BackupError(f"Backup file {item.name} is missing or modified")
    return manifest


def _restore_database(settings: Settings, source: Path, url: URL) -> None:
    _run(
        [
            settings.pg_restore_command,
            "--clean",
            "--if-exists",
            "--no-owner",
            f"--dbname={libpq_url(url)}",
            str(source / DATABASE_FILE),
        ],
        "pg_restore",
    )


def _restore_vectors(settings: Settings, source: Path, collection: str) -> None:
    with _qdrant(settings) as client, (source / VECTORS_FILE).open("rb") as handle:
        response = client.post(
            f"/collections/{collection}/snapshots/upload",
            params={"priority": "snapshot", "wait": "true"},
            files={"snapshot": (VECTORS_FILE, handle, "application/octet-stream")},
        )
        response.raise_for_status()


def _vector_count(settings: Settings, collection: str) -> int:
    with _qdrant(settings) as client:
        response = client.post(f"/collections/{collection}/points/count", json={"exact": True})
        response.raise_for_status()
        return int(response.json()["result"]["count"])


def restore(settings: Settings, source: Path) -> BackupManifest:
    """Restore everything in place (database, vectors, files) after verifying the backup."""
    manifest = verify(source)
    _restore_database(settings, source, make_url(settings.database_url.get_secret_value()))
    _restore_vectors(settings, source, manifest.collection)
    settings.storage_root.mkdir(parents=True, exist_ok=True)
    with tarfile.open(source / STORAGE_FILE, "r:gz") as archive:
        archive.extractall(settings.storage_root.parent, filter="data")
    return manifest


def restore_drill(settings: Settings, source: Path) -> dict[str, object]:
    """Restore into a scratch database and collection, compare counts, then drop both."""
    manifest = verify(source)
    admin_url = make_url(settings.database_url.get_secret_value())
    scratch = f"hydro_restore_{secrets.token_hex(4)}"
    collection = f"{manifest.collection}_restore_{secrets.token_hex(3)}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{scratch}"'))
        scratch_url = admin_url.set(database=scratch)
        _restore_database(settings, source, scratch_url)
        restored_counts = row_counts(scratch_url)
        _restore_vectors(settings, source, collection)
        vectors = _vector_count(settings, collection)
        with tarfile.open(source / STORAGE_FILE, "r:gz") as archive:
            stored_files = sum(1 for member in archive.getmembers() if member.isfile())
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{scratch}" WITH (FORCE)'))
        admin.dispose()
        with _qdrant(settings) as client:
            client.delete(f"/collections/{collection}")
    mismatched = {
        table: (manifest.row_counts.get(table), count)
        for table, count in restored_counts.items()
        if manifest.row_counts.get(table) != count
    }
    return {
        "backup_created_at": manifest.created_at.isoformat(),
        "tables_match": not mismatched,
        "mismatched": {k: list(v) for k, v in mismatched.items()},
        "row_counts": restored_counts,
        "vectors": vectors,
        "stored_files": stored_files,
    }


def export_tenant(settings: Settings, tenant_id: str, target: Path) -> dict[str, int]:
    """All rows of one tenant as JSON lines plus the original files they reference (one-time
    link codes are secrets and are not exported)."""
    target.mkdir(parents=True, exist_ok=False)
    counts: dict[str, int] = {}
    hashes: set[str] = set()
    with Database(settings).tenant(tenant_id) as connection:
        for table in COUNTED_TABLES:
            rows = [
                dict(row) for row in connection.execute(text(f"SELECT * FROM {table}")).mappings()
            ]
            with (target / f"{table}.jsonl").open("w", encoding="utf-8") as handle:
                for row in rows:
                    handle.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            counts[table] = len(rows)
            for row in rows:
                for key in ("sha256", "original_sha256", "source_sha256"):
                    value = row.get(key)
                    if isinstance(value, str) and len(value.strip()) == 64:
                        hashes.add(value.strip())
    store = FileStore(settings.storage_root)
    files = target / "files"
    files.mkdir()
    missing: list[str] = []
    for digest in sorted(hashes):
        try:
            (files / digest).write_bytes(store.get(tenant_id, digest))
        except FileNotFoundError:
            missing.append(digest)
    (target / "missing_files.json").write_text(json.dumps(missing))
    counts["files"] = len(hashes) - len(missing)
    counts["missing_files"] = len(missing)
    return counts
