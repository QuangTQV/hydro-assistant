import hashlib

from hydro.models.hr import HrAnswer, TicketSuggestion
from hydro.models.knowledge import Answer, AnswerPoint, Citation
from hydro.services.channels import Command, parse_command, reply_text, zalo_signature_valid


def test_commands_accept_with_or_without_diacritics() -> None:
    assert parse_command("LIENKET 123456") == (Command.LINK, "123456")
    assert parse_command("liên kết 654321") == (Command.LINK, "654321")
    assert parse_command("Tạo phiếu") == (Command.CREATE_TICKET, "")
    assert parse_command("TAO PHIEU") == (Command.CREATE_TICKET, "")
    assert parse_command("Lienket 12345")[0] is Command.QUESTION


def test_zalo_signature() -> None:
    body = b'{"event_name":"user_send_text"}'
    mac = hashlib.sha256(b"app" + body + b"169" + b"secret").hexdigest()
    assert zalo_signature_valid(body, "app", "169", "secret", f"mac={mac}")
    assert not zalo_signature_valid(body, "app", "169", "other", f"mac={mac}")
    assert not zalo_signature_valid(body, "app", "169", "", f"mac={mac}")


def test_reply_cites_document_and_page_and_offers_ticket() -> None:
    citation = Citation(
        document_id="QC",
        document_title="Quy chế lao động",
        version=1,
        page=12,
        section_path=(),
        quote="nghỉ phép năm 12 ngày",
    )
    knowledge = Answer(
        status="answered",
        message="m",
        points=(AnswerPoint(text="Phép năm là 12 ngày.", citations=(citation,)),),
    )
    text = reply_text(HrAnswer(kind="policy", message="m", knowledge=knowledge))
    assert "• Phép năm là 12 ngày. [Quy chế lao động, tr. 12]" in text
    suggestion = TicketSuggestion(
        category="nghi_phep",
        category_name="Nghỉ phép",
        department_name="Phòng TCHC",
        title="Đăng ký nghỉ phép",
    )
    offer = reply_text(
        HrAnswer(kind="ticket_suggestion", message="Cần TCHC xử lý.", suggestion=suggestion)
    )
    assert offer.endswith("Nhắn TAO PHIEU để tạo phiếu.")
