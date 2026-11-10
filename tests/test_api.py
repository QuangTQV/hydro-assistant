from collections.abc import Sequence

from fastapi.testclient import TestClient

from hydro.api.app import create_app, get_retriever, get_writer
from hydro.api.auth import current_user
from hydro.config import Settings, get_settings
from hydro.models.documents import Chunk
from hydro.models.knowledge import AnswerDraft, RetrievedChunk, SearchScope
from tests.factories import chunk, user


class _Retriever:
    def search(self, query: str, scope: SearchScope, limit: int) -> list[RetrievedChunk]:
        return [RetrievedChunk(chunk=chunk("Nội dung không liên quan đến câu hỏi."), score=1.0)]


class _Writer:
    def draft(self, question: str, context: Sequence[Chunk]) -> AnswerDraft:
        return AnswerDraft(no_information=True, points=[])


def _client(authenticated: bool) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(role_groups={"truc_ca": ["van_hanh"]})
    app.dependency_overrides[get_retriever] = _Retriever
    app.dependency_overrides[get_writer] = _Writer
    if authenticated:
        app.dependency_overrides[current_user] = lambda: user("truc_ca")
    return TestClient(app)


def test_health() -> None:
    assert _client(False).get("/health").json() == {"status": "ok"}


def test_ask_requires_login() -> None:
    assert _client(False).post("/api/knowledge/ask", json={"question": "?"}).status_code == 401


def test_ask_returns_no_information_message() -> None:
    response = _client(True).post("/api/knowledge/ask", json={"question": "Bạc hướng?"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "no_information"
    assert body["message"].startswith("Không có thông tin")
