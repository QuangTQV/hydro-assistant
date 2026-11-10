"""Run an acceptance question set through the real assistants and score it."""

import time
from collections.abc import Callable, Sequence

from pydantic import TypeAdapter

from hydro.adapters.attendance import AttendanceUnavailable
from hydro.adapters.embeddings import EmbeddingError
from hydro.adapters.llm import LlmError, StructuredChat
from hydro.adapters.usage import metered, usage_details
from hydro.config import Settings
from hydro.models.auth import User
from hydro.models.evaluation import EvalQuestion, EvalResult, JudgeVerdict
from hydro.models.hr import HrAnswer
from hydro.models.knowledge import Answer
from hydro.services.evaluation import (
    JUDGE_INSTRUCTIONS,
    cited_pages,
    handling_correct,
    hr_judge_text,
    judge_message,
    source_hit,
)
from hydro.services.knowledge import AnswerWriter, QueryExpander, Retriever, answer_question

QUESTIONS = TypeAdapter(list[EvalQuestion])
type HrAssistant = Callable[[str, User], HrAnswer]


def load_questions(data: bytes) -> list[EvalQuestion]:
    questions = QUESTIONS.validate_json(data)
    ids = [q.id for q in questions]
    if len(ids) != len(set(ids)):
        raise ValueError("Question ids must be unique")
    missing = [q.id for q in questions if q.assistant == "hr" and q.expected_kind is None]
    if missing:
        raise ValueError(f"HR questions need expected_kind: {missing}")
    return questions


def evaluate(
    questions: Sequence[EvalQuestion],
    settings: Settings,
    retriever: Retriever,
    writer: AnswerWriter,
    expander: QueryExpander | None,
    judge: StructuredChat | None,
    page_tolerance: int,
    hr_assistant: HrAssistant | None = None,
) -> list[EvalResult]:
    results: list[EvalResult] = []
    for question in questions:
        user = User(
            id="evaluator",
            tenant_id=settings.tenant_id,
            name="eval",
            roles=frozenset(question.roles),
            employee_id=question.employee_id,
        )
        started = time.perf_counter()
        hr_answer: HrAnswer | None = None
        with metered() as calls:
            try:
                if question.assistant == "hr":
                    if hr_assistant is None:
                        raise ValueError("HR questions need the HR assistant")
                    hr_answer = hr_assistant(question.question, user)
                    answer: Answer = hr_judge_text(hr_answer)
                else:
                    answer = answer_question(
                        question.question,
                        user,
                        settings.role_groups,
                        retriever,
                        writer,
                        settings.retrieval_limit,
                        expander,
                        settings.mask_answer_output,
                    )
            except (EmbeddingError, LlmError, AttendanceUnavailable) as exc:
                results.append(_error(question, exc, started, usage_details(calls)))
                continue
            latency = round((time.perf_counter() - started) * 1000)
            score: int | None = None
            if judge is not None and question.reference_answer:
                verdict = judge.complete(
                    "evaluation.judge",
                    JUDGE_INSTRUCTIONS,
                    judge_message(question, answer),
                    JudgeVerdict,
                )
                score = verdict.score
        cited = cited_pages(answer)
        usage = usage_details(calls)
        results.append(
            EvalResult(
                id=question.id,
                status=answer.status,
                cited=cited,
                source_hit=source_hit(question, cited, page_tolerance)
                if question.expected
                else None,
                refusal_correct=(
                    answer.status == "no_information"
                    if not question.expected and question.assistant == "knowledge"
                    else None
                ),
                judge_score=score,
                hr_kind=hr_answer.kind if hr_answer else None,
                handling_correct=handling_correct(question, hr_answer) if hr_answer else None,
                latency_ms=latency,
                model_calls=usage["model_calls"],
                prompt_tokens=usage["prompt_tokens"],
                completion_tokens=usage["completion_tokens"],
            )
        )
    return results


def _error(
    question: EvalQuestion, exc: Exception, started: float, usage: dict[str, int]
) -> EvalResult:
    return EvalResult(
        id=question.id,
        status="error",
        cited=(),
        source_hit=False if question.expected else None,
        refusal_correct=False
        if not question.expected and question.assistant == "knowledge"
        else None,
        judge_score=None,
        handling_correct=False if question.assistant == "hr" else None,
        latency_ms=round((time.perf_counter() - started) * 1000),
        model_calls=usage["model_calls"],
        prompt_tokens=usage["prompt_tokens"],
        completion_tokens=usage["completion_tokens"],
        error=f"{type(exc).__name__}: {exc}"[:300],
    )
