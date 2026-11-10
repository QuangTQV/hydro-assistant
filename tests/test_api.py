from collections.abc import Iterator, Sequence
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from hydro.adapters.counters import MemoryCounters
from hydro.api.app import create_app
from hydro.api.auth import current_user
from hydro.api.deps import get_counters, get_database, get_expander, get_retriever, get_writer
from hydro.config import Settings, get_settings
from hydro.models.documents import Chunk
from hydro.models.knowledge import AnswerDraft, RetrievedChunk, SearchScope
from tests.factories import chunk, user


class _Retriever:
    def search(
        self, queries: Sequence[str], scope: SearchScope, limit: int
    ) -> list[RetrievedChunk]:
        return [RetrievedChunk(chunk=chunk("Nội dung không liên quan đến câu hỏi."), score=1.0)]


class _Database:
    """Audit writes go nowhere in this API-only test."""

    @contextmanager
    def tenant(self, tenant_id: str) -> Iterator[object]:
        yield object()


class _Writer:
    def draft(self, question: str, context: Sequence[Chunk]) -> AnswerDraft:
        return AnswerDraft(no_information=True, points=[])


def _client(authenticated: bool) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(role_groups={"truc_ca": ["van_hanh"]})
    app.dependency_overrides[get_retriever] = _Retriever
    app.dependency_overrides[get_writer] = _Writer
    app.dependency_overrides[get_expander] = lambda: None
    app.dependency_overrides[get_database] = _Database
    app.dependency_overrides[get_counters] = MemoryCounters
    if authenticated:
        app.dependency_overrides[current_user] = lambda: user("truc_ca")
    return TestClient(app)


def test_health() -> None:
    assert _client(False).get("/health").json() == {"status": "ok"}


def test_ask_requires_login() -> None:
    assert _client(False).post("/api/knowledge/ask", json={"question": "?"}).status_code == 401


def test_ask_returns_no_information_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("hydro.api.knowledge.record_event", lambda connection, event: None)
    response = _client(True).post("/api/knowledge/ask", json={"question": "Bạc hướng?"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "no_information"
    assert body["message"].startswith("Không có thông tin")


def test_dev_auth_is_refused_outside_development() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings.model_validate({"auth_mode": "dev", "environment": "production"})


def test_dev_auth_reads_user_and_roles_from_headers() -> None:
    from hydro.api.auth import current_user

    settings = Settings.model_validate({"auth_mode": "dev", "environment": "development"})
    found = current_user(None, settings, "op1", "truc_ca, ky_thuat")
    assert found.id == "op1"
    assert found.roles == frozenset({"truc_ca", "ky_thuat"})


def test_tokens_without_otp_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import HTTPException

    from hydro.api import auth

    class Key:
        key = "k"

    class Jwks:
        def get_signing_key_from_jwt(self, token: str) -> Key:
            return Key()

    monkeypatch.setattr(auth, "_jwks", lambda issuer: Jwks())
    claims = {"sub": "u1", "realm_access": {"roles": ["truc_ca"]}, "amr": []}
    monkeypatch.setattr(auth.jwt, "decode", lambda *args, **kwargs: claims)
    with pytest.raises(HTTPException) as error:
        auth.verify_token("t", Settings())
    assert "mfa_required" in str(error.value.detail)
    claims["amr"] = ["otp"]
    assert auth.verify_token("t", Settings()).roles == frozenset({"truc_ca"})
