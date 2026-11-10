from collections.abc import Sequence

import pytest

from hydro.config import Settings
from hydro.models.auth import User
from hydro.models.documents import Chunk
from hydro.models.evaluation import EvalQuestion
from hydro.models.hr import HrAnswer, TicketSuggestion
from hydro.models.knowledge import AnswerDraft, RetrievedChunk, SearchScope
from hydro.services.evaluation import handling_correct, summarize
from hydro.workers.evaluate import evaluate, load_questions


def _question(**values: object) -> EvalQuestion:
    base: dict[str, object] = {
        "id": "H1",
        "question": "?",
        "roles": ["nhan_vien"],
        "assistant": "hr",
    }
    base.update(values)
    return EvalQuestion.model_validate(base)


def _suggestion(category: str) -> TicketSuggestion:
    return TicketSuggestion(category=category, category_name="c", department_name="TCHC", title="t")


def test_handling_requires_route_and_category() -> None:
    ticket = HrAnswer(kind="ticket_suggestion", message="m", suggestion=_suggestion("nghi_phep"))
    assert handling_correct(
        _question(expected_kind="ticket_suggestion", expected_category="nghi_phep"), ticket
    )
    assert not handling_correct(
        _question(expected_kind="ticket_suggestion", expected_category="cham_cong"), ticket
    )
    assert not handling_correct(_question(expected_kind="handoff"), ticket)
    personal = HrAnswer(kind="personal", message="Còn 8 ngày")
    assert handling_correct(_question(expected_kind="personal"), personal)


class Unused:
    """Knowledge retriever and writer are not used by HR questions."""

    def search(
        self, queries: Sequence[str], scope: SearchScope, limit: int
    ) -> list[RetrievedChunk]:
        raise AssertionError("not used")

    def draft(self, question: str, context: Sequence[Chunk]) -> AnswerDraft:
        raise AssertionError("not used")


def test_hr_questions_run_through_the_hr_assistant_with_the_employee_code() -> None:
    seen: list[User] = []

    def assistant(question: str, user: User) -> HrAnswer:
        seen.append(user)
        return HrAnswer(kind="personal", message="Còn 8 ngày phép")

    questions = [
        _question(expected_kind="personal", employee_id="NV001"),
        _question(id="H2", expected_kind="handoff"),
    ]
    results = evaluate(questions, Settings(), Unused(), Unused(), None, None, 1, assistant)
    assert seen[0].employee_id == "NV001"
    assert [r.handling_correct for r in results] == [True, False]
    summary = summarize(results)
    assert (summary.hr_questions, summary.hr_handling_correct) == (2, 1)


def test_hr_questions_need_an_expected_route() -> None:
    data = b'[{"id": "H", "question": "?", "roles": ["a"], "assistant": "hr"}]'
    with pytest.raises(ValueError, match="expected_kind"):
        load_questions(data)
