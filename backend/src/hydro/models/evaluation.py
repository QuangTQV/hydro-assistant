"""Acceptance question sets and evaluation results (YC 7.2, 7.4)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ExpectedSource(BaseModel):
    model_config = ConfigDict(frozen=True)

    document_id: str
    pages: tuple[int, ...] = Field(min_length=1)


class EvalQuestion(BaseModel):
    """One acceptance question. `expected` empty means the right answer is "no information".

    HR questions (assistant="hr") also state how the assistant must handle them: a personal
    answer from attendance data, a policy answer, a ticket suggestion or a hand-off to HR staff.
    """

    model_config = ConfigDict(frozen=True)

    id: str
    question: str
    roles: tuple[str, ...] = Field(min_length=1)
    assistant: Literal["knowledge", "hr"] = "knowledge"
    employee_id: str | None = None
    expected_kind: Literal["personal", "policy", "ticket_suggestion", "handoff"] | None = None
    expected_category: str | None = None
    expected: tuple[ExpectedSource, ...] = ()
    reference_answer: str = ""


class JudgeVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: Literal[0, 1, 2]
    reason: str


class EvalResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    status: Literal["answered", "no_information", "error"]
    cited: tuple[tuple[str, int], ...]
    source_hit: bool | None
    refusal_correct: bool | None
    judge_score: int | None
    hr_kind: str | None = None
    handling_correct: bool | None = None
    latency_ms: int
    model_calls: int
    prompt_tokens: int
    completion_tokens: int
    error: str = ""


class EvalSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    questions: int
    answerable: int
    source_hits: int
    unanswerable: int
    correct_refusals: int
    judged: int
    judge_correct: int
    hr_questions: int = 0
    hr_handling_correct: int = 0
    errors: int
    with_citation: int
    answered: int
    p95_latency_ms: int
    model_calls: int
    prompt_tokens: int
    completion_tokens: int
