"""Run an acceptance question set through the real knowledge flow and score it."""

import time
from collections.abc import Sequence

from pydantic import TypeAdapter

from hydro.adapters.embeddings import EmbeddingError
from hydro.adapters.llm import LlmError, StructuredChat
from hydro.adapters.usage import metered, usage_details
from hydro.config import Settings
from hydro.models.auth import User
from hydro.models.evaluation import EvalQuestion, EvalResult, JudgeVerdict
from hydro.services.evaluation import JUDGE_INSTRUCTIONS, cited_pages, judge_message, source_hit
from hydro.services.knowledge import AnswerWriter, QueryExpander, Retriever, answer_question

QUESTIONS = TypeAdapter(list[EvalQuestion])


def load_questions(data: bytes) -> list[EvalQuestion]:
    questions = QUESTIONS.validate_json(data)
    ids = [q.id for q in questions]
    if len(ids) != len(set(ids)):
        raise ValueError("Question ids must be unique")
    return questions


def evaluate(
    questions: Sequence[EvalQuestion],
    settings: Settings,
    retriever: Retriever,
    writer: AnswerWriter,
    expander: QueryExpander | None,
    judge: StructuredChat | None,
    page_tolerance: int,
) -> list[EvalResult]:
    results: list[EvalResult] = []
    for question in questions:
        user = User(
            id="evaluator",
            tenant_id=settings.tenant_id,
            name="eval",
            roles=frozenset(question.roles),
        )
        started = time.perf_counter()
        with metered() as calls:
            try:
                answer = answer_question(
                    question.question,
                    user,
                    settings.role_groups,
                    retriever,
                    writer,
                    settings.retrieval_limit,
                    expander,
                )
            except (EmbeddingError, LlmError) as exc:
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
                refusal_correct=answer.status == "no_information"
                if not question.expected
                else None,
                judge_score=score,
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
        refusal_correct=False if not question.expected else None,
        judge_score=None,
        latency_ms=round((time.perf_counter() - started) * 1000),
        model_calls=usage["model_calls"],
        prompt_tokens=usage["prompt_tokens"],
        completion_tokens=usage["completion_tokens"],
        error=f"{type(exc).__name__}: {exc}"[:300],
    )
