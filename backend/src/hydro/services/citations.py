"""Code-level citation check: every kept statement must quote text that is really on a cited page."""

from collections.abc import Sequence

from hydro.models.documents import Chunk
from hydro.models.knowledge import Answer, AnswerDraft, AnswerPoint, Citation
from hydro.services.text import contains_quote, normalize

NO_INFORMATION_MESSAGE = (
    "Không có thông tin trong các tài liệu bạn được phép truy cập để trả lời câu hỏi này."
)
ANSWERED_MESSAGE = (
    "Nội dung do AI tổng hợp từ tài liệu; vui lòng kiểm tra trích dẫn trước khi áp dụng."
)
MIN_QUOTE_CHARS = 8


def no_information() -> Answer:
    return Answer(status="no_information", message=NO_INFORMATION_MESSAGE, points=())


def verified_answer(draft: AnswerDraft, context: Sequence[Chunk]) -> Answer:
    """Keep only statements with at least one verified quote; otherwise answer "no information"."""
    if draft.no_information:
        return no_information()
    by_id = {chunk.id: chunk for chunk in context}
    points: list[AnswerPoint] = []
    for point in draft.points:
        if not point.text.strip():
            continue
        citations: list[Citation] = []
        for cited in point.citations:
            chunk = by_id.get(cited.chunk_id)
            if chunk is None or len(normalize(cited.quote)) < MIN_QUOTE_CHARS:
                continue
            if not contains_quote(chunk.text, cited.quote):
                continue
            citations.append(
                Citation(
                    document_id=chunk.document_id,
                    document_title=chunk.document_title,
                    version=chunk.version,
                    page=chunk.page,
                    section_path=chunk.section_path,
                    quote=cited.quote.strip(),
                )
            )
        if citations:
            points.append(AnswerPoint(text=point.text.strip(), citations=tuple(citations)))
    if not points:
        return no_information()
    return Answer(status="answered", message=ANSWERED_MESSAGE, points=tuple(points))
