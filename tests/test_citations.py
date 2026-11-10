from hydro.models.knowledge import AnswerDraft, DraftCitation, DraftPoint
from hydro.services.citations import verified_answer
from tests.factories import chunk

CONTEXT = [chunk("Khi nhiệt độ bạc hướng vượt 70 °C, giảm tải tổ máy và kiểm tra nước làm mát.")]


def _draft(quote: str, chunk_id: str = "QT-VH-01:v1:p1:0") -> AnswerDraft:
    return AnswerDraft(
        no_information=False,
        points=[
            DraftPoint(
                text="Giảm tải và kiểm tra nước làm mát.",
                citations=[DraftCitation(chunk_id=chunk_id, quote=quote)],
            )
        ],
    )


def test_verified_quote_keeps_point_with_document_and_page() -> None:
    answer = verified_answer(_draft("giảm tải tổ máy và kiểm tra nước làm mát"), CONTEXT)
    assert answer.status == "answered"
    citation = answer.points[0].citations[0]
    assert (citation.document_id, citation.page) == ("QT-VH-01", 1)
    assert answer.ai_generated


def test_invented_quote_turns_into_no_information() -> None:
    answer = verified_answer(_draft("dừng khẩn cấp tổ máy ngay lập tức"), CONTEXT)
    assert answer.status == "no_information"
    assert answer.points == ()


def test_citation_to_a_chunk_outside_the_context_is_rejected() -> None:
    answer = verified_answer(_draft("giảm tải tổ máy", chunk_id="KHAC:v1:p9:0"), CONTEXT)
    assert answer.status == "no_information"


def test_too_short_quote_is_rejected() -> None:
    assert verified_answer(_draft("70 °C"), CONTEXT).status == "no_information"


def test_model_no_information_is_respected() -> None:
    draft = AnswerDraft(no_information=True, points=[])
    assert verified_answer(draft, CONTEXT).status == "no_information"
