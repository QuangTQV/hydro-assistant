from collections.abc import Sequence

import pytest

from hydro.models.documents import Chunk
from hydro.models.knowledge import (
    AnswerDraft,
    DraftCitation,
    DraftPoint,
    RetrievedChunk,
    SearchScope,
)
from hydro.services.knowledge import answer_question, context_message, user_scope
from tests.factories import chunk, user

ROLE_GROUPS = {"truc_ca": ["van_hanh"], "hanh_chinh": ["hanh_chinh"]}
TEXT = "Khi nhiệt độ bạc hướng vượt 70 °C, giảm tải tổ máy và kiểm tra nước làm mát."


class FakeRetriever:
    def __init__(self, hits: list[Chunk]) -> None:
        self.hits = hits
        self.queries: list[tuple[str, SearchScope]] = []

    def search(self, query: str, scope: SearchScope, limit: int) -> list[RetrievedChunk]:
        self.queries.append((query, scope))
        return [RetrievedChunk(chunk=c, score=1.0) for c in self.hits[:limit]]


class FakeWriter:
    def __init__(self) -> None:
        self.calls = 0

    def draft(self, question: str, context: Sequence[Chunk]) -> AnswerDraft:
        self.calls += 1
        return AnswerDraft(
            no_information=False,
            points=[
                DraftPoint(
                    text="Giảm tải tổ máy.",
                    citations=[DraftCitation(chunk_id=context[0].id, quote="giảm tải tổ máy")],
                )
            ],
        )


def test_scope_is_the_union_of_role_groups() -> None:
    scope = user_scope(user("truc_ca", "hanh_chinh"), ROLE_GROUPS)
    assert scope.groups == frozenset({"van_hanh", "hanh_chinh"})


def test_answer_flow_masks_question_and_searches_in_scope() -> None:
    retriever = FakeRetriever([chunk(TEXT)])
    answer = answer_question(
        "Bạc hướng quá nhiệt, gọi 0912345678?",
        user("truc_ca"),
        ROLE_GROUPS,
        retriever,
        FakeWriter(),
        8,
    )
    assert answer.status == "answered"
    query, scope = retriever.queries[0]
    assert "0912345678" not in query
    assert scope.groups == frozenset({"van_hanh"})


def test_user_without_document_groups_gets_no_information_without_model_call() -> None:
    writer = FakeWriter()
    answer = answer_question("Bạc hướng?", user("khach"), ROLE_GROUPS, FakeRetriever([]), writer, 8)
    assert answer.status == "no_information"
    assert writer.calls == 0


def test_out_of_scope_hit_is_a_hard_error() -> None:
    retriever = FakeRetriever([chunk(TEXT, group="hanh_chinh")])
    with pytest.raises(PermissionError):
        answer_question("Bạc hướng?", user("truc_ca"), ROLE_GROUPS, retriever, FakeWriter(), 8)


def test_context_message_marks_documents_as_untrusted_blocks() -> None:
    message = context_message("Câu hỏi?", [chunk(TEXT)])
    assert message.startswith('<tai_lieu chunk_id="QT-VH-01:v1:p1:0" trang="1">')
    assert message.endswith("Câu hỏi: Câu hỏi?")
