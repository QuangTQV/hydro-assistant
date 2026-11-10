"""Scoring of acceptance runs: source hits, correct refusals, citations, latency."""

import math
from collections.abc import Sequence

from hydro.models.evaluation import EvalQuestion, EvalResult, EvalSummary
from hydro.models.hr import HrAnswer
from hydro.models.knowledge import Answer

JUDGE_INSTRUCTIONS = """Bạn chấm câu trả lời của trợ lý tra cứu tài liệu nhà máy thủy điện.
So với đáp án tham chiếu do chuyên gia soạn:
- 2: đúng và đủ các ý chính, không có thông tin sai;
- 1: đúng một phần, thiếu ý quan trọng nhưng không sai;
- 0: sai, có thông tin trái với đáp án, hoặc trả lời "không có thông tin" khi đáp án có nội dung.
Chỉ chấm theo đáp án tham chiếu, không theo kiến thức riêng."""


def cited_pages(answer: Answer) -> tuple[tuple[str, int], ...]:
    pages = {(c.document_id, c.page) for p in answer.points for c in p.citations}
    return tuple(sorted(pages))


def source_hit(question: EvalQuestion, cited: Sequence[tuple[str, int]], tolerance: int) -> bool:
    """At least one citation on an expected page (± tolerance for content spanning pages)."""
    for expected in question.expected:
        for document_id, page in cited:
            if document_id == expected.document_id and any(
                abs(page - wanted) <= tolerance for wanted in expected.pages
            ):
                return True
    return False


def handling_correct(question: EvalQuestion, answer: HrAnswer) -> bool:
    """HR handling: the right route, and for tickets/hand-offs the right category."""
    if question.expected_kind is None or answer.kind != question.expected_kind:
        return False
    if question.expected_category and answer.suggestion is not None:
        return answer.suggestion.category == question.expected_category
    return question.expected_category is None or answer.suggestion is not None


def hr_judge_text(answer: HrAnswer) -> Answer:
    """An HR answer seen as a plain answer for the content judge."""
    if answer.knowledge is not None:
        return answer.knowledge
    return Answer(
        status="answered",
        message=answer.message,
        points=(),
    )


def judge_message(question: EvalQuestion, answer: Answer) -> str:
    lines = [f"Câu hỏi: {question.question}", f"Đáp án tham chiếu: {question.reference_answer}"]
    if answer.status == "no_information":
        lines.append("Câu trả lời của trợ lý: (không có thông tin)")
    elif not answer.points:
        lines.append(f"Câu trả lời của trợ lý: {answer.message}")
    else:
        lines.append("Câu trả lời của trợ lý:")
        lines.extend(f"- {point.text}" for point in answer.points)
    return "\n".join(lines)


def summarize(results: Sequence[EvalResult]) -> EvalSummary:
    latencies = sorted(r.latency_ms for r in results)
    p95 = latencies[max(0, math.ceil(0.95 * len(latencies)) - 1)] if latencies else 0
    answerable = [r for r in results if r.source_hit is not None]
    unanswerable = [r for r in results if r.refusal_correct is not None]
    judged = [r for r in results if r.judge_score is not None]
    answered = [r for r in results if r.status == "answered"]
    hr = [r for r in results if r.handling_correct is not None]
    return EvalSummary(
        questions=len(results),
        answerable=len(answerable),
        source_hits=sum(1 for r in answerable if r.source_hit),
        unanswerable=len(unanswerable),
        correct_refusals=sum(1 for r in unanswerable if r.refusal_correct),
        judged=len(judged),
        judge_correct=sum(1 for r in judged if r.judge_score == 2),
        hr_questions=len(hr),
        hr_handling_correct=sum(1 for r in hr if r.handling_correct),
        errors=sum(1 for r in results if r.status == "error"),
        with_citation=sum(1 for r in answered if r.cited),
        answered=len(answered),
        p95_latency_ms=p95,
        model_calls=sum(r.model_calls for r in results),
        prompt_tokens=sum(r.prompt_tokens for r in results),
        completion_tokens=sum(r.completion_tokens for r in results),
    )
