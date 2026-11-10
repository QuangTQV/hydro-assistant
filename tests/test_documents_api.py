"""Document library API against a real database, with fake search index and task queue."""

import secrets
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hydro.adapters.counters import MemoryCounters
from hydro.adapters.database import Database
from hydro.adapters.file_store import FileStore
from hydro.adapters.malware import ScanResult
from hydro.api.app import create_app
from hydro.api.auth import current_user
from hydro.api.deps import (
    get_chunk_index,
    get_counters,
    get_database,
    get_enqueue,
    get_file_store,
    get_scanner,
)
from hydro.config import Settings, get_settings
from hydro.models.auth import User
from tests.factories import minimal_pdf


class FakeIndex:
    def __init__(self) -> None:
        self.deleted: list[tuple[str, str]] = []

    def delete_document(self, tenant_id: str, document_id: str) -> None:
        self.deleted.append((tenant_id, document_id))


class FakeScanner:
    def __init__(self) -> None:
        self.result = ScanResult(clean=True)

    def scan(self, data: bytes) -> ScanResult:
        return self.result


class Harness:
    def __init__(self, database: Database, storage: FileStore) -> None:
        # A fresh tenant per test: the session database is shared and audit rows are permanent.
        self.tenant = f"nm-{secrets.token_hex(4)}"
        self.user = User(id="admin", tenant_id=self.tenant, name="A", roles=frozenset())
        self.queued: list[tuple[str, str, int]] = []
        self.index = FakeIndex()
        self.scanner: FakeScanner | None = FakeScanner()
        app = create_app()
        settings = Settings.model_validate(
            {"role_groups": {"truc_ca": ["van_hanh"]}, "storage_root": "unused"}
        )
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_database] = lambda: database
        app.dependency_overrides[get_file_store] = lambda: storage
        app.dependency_overrides[get_chunk_index] = lambda: self.index
        app.dependency_overrides[get_enqueue] = lambda: self.enqueue
        app.dependency_overrides[current_user] = lambda: self.user
        app.dependency_overrides[get_scanner] = lambda: self.scanner
        app.dependency_overrides[get_counters] = MemoryCounters
        self.database = database
        self.client = TestClient(app)

    def enqueue(self, tenant_id: str, document_id: str, version: int) -> None:
        self.queued.append((tenant_id, document_id, version))

    def act_as(self, user_id: str, *roles: str) -> None:
        self.user = User(id=user_id, tenant_id=self.tenant, name=user_id, roles=frozenset(roles))

    def upload(self, document_id: str = "QT-VH-01") -> dict[str, object]:
        response = self.client.post(
            "/api/documents",
            data={
                "document_id": document_id,
                "title": "Quy trình vận hành",
                "group": "van_hanh",
                "classification": "allowed",
            },
            files={"file": ("qt.pdf", minimal_pdf(["Procedure"], [("1 General", 1)]))},
        )
        assert response.status_code == 201, response.text
        return response.json()


@pytest.fixture
def harness(database: Database, tmp_path: Path) -> Iterator[Harness]:
    yield Harness(database, FileStore(tmp_path))


def test_upload_requires_the_document_admin_role(harness: Harness) -> None:
    harness.act_as("u1", "truc_ca")
    response = harness.client.post(
        "/api/documents",
        data={"document_id": "X", "title": "t", "group": "van_hanh", "classification": "allowed"},
        files={"file": ("x.pdf", b"%PDF")},
    )
    assert response.status_code == 403


def test_forbidden_classification_is_refused(harness: Harness) -> None:
    harness.act_as("admin", "quan_tri_tai_lieu")
    response = harness.client.post(
        "/api/documents",
        data={"document_id": "M", "title": "t", "group": "g", "classification": "forbidden"},
        files={"file": ("x.pdf", minimal_pdf(["x"], [("a", 1)]))},
    )
    assert response.status_code == 422


def test_four_eyes_approval_then_queue(harness: Harness) -> None:
    harness.act_as("admin", "quan_tri_tai_lieu", "phe_duyet_tai_lieu")
    version = harness.upload()
    assert version["status"] == "pending"
    url = "/api/documents/QT-VH-01/versions/1/approve"
    assert harness.client.post(url).status_code == 409  # same person uploaded it
    harness.act_as("lead", "phe_duyet_tai_lieu")
    response = harness.client.post(url)
    assert response.status_code == 200
    assert response.json()["approved_by"] == "lead"
    assert harness.queued == [(harness.tenant, "QT-VH-01", 1)]
    assert harness.client.post(url).status_code == 409  # already approved


def test_readers_only_see_indexed_documents_of_their_groups(harness: Harness) -> None:
    harness.act_as("admin", "quan_tri_tai_lieu")
    harness.upload("QT-PENDING")
    assert [d["id"] for d in harness.client.get("/api/documents").json()] == ["QT-PENDING"]
    harness.act_as("op", "truc_ca")
    assert harness.client.get("/api/documents").json() == []
    assert harness.client.get("/api/documents/QT-PENDING/pages/1.png").status_code == 404


def test_withdraw_removes_the_document_from_search(harness: Harness) -> None:
    harness.act_as("admin", "quan_tri_tai_lieu")
    harness.upload("QT-OLD")
    response = harness.client.post("/api/documents/QT-OLD/withdraw")
    assert response.status_code == 200
    assert response.json()["status"] == "withdrawn"
    assert harness.index.deleted == [(harness.tenant, "QT-OLD")]
    assert harness.client.post("/api/documents/QT-OLD/withdraw").status_code == 409


def _upload_response(harness: Harness) -> int:
    response = harness.client.post(
        "/api/documents",
        data={
            "document_id": "QT-X",
            "title": "t",
            "group": "van_hanh",
            "classification": "allowed",
        },
        files={"file": ("x.pdf", minimal_pdf(["x"], [("a", 1)]))},
    )
    return response.status_code


def test_infected_upload_is_refused_and_audited(harness: Harness) -> None:
    from hydro.adapters.audit_log import tenant_records

    harness.act_as("admin", "quan_tri_tai_lieu")
    assert harness.scanner is not None
    harness.scanner.result = ScanResult(clean=False, signature="Eicar-Test-Signature")
    assert _upload_response(harness) == 422
    with harness.database.tenant(harness.tenant) as connection:
        actions = [r.event.action for r in tenant_records(connection, harness.tenant)]
    assert actions == ["upload.malware_detected"]


def test_uploads_wait_for_a_required_scanner(harness: Harness) -> None:
    harness.act_as("admin", "quan_tri_tai_lieu")
    harness.scanner = None
    assert _upload_response(harness) == 503


def test_document_reads_are_audited(harness: Harness) -> None:
    from hydro.adapters.audit_log import tenant_records

    harness.act_as("op", "truc_ca")
    harness.client.get("/api/documents")
    harness.client.get("/api/documents/NONE/pages/1.png")
    with harness.database.tenant(harness.tenant) as connection:
        actions = [r.event.action for r in tenant_records(connection, harness.tenant)]
    assert actions == ["document.list_viewed"]  # the 404 page view returns no data
