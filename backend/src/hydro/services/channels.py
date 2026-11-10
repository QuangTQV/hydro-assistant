"""Chat-channel rules: one-time link codes, commands and plain-text rendering of answers."""

import hashlib
import hmac
import re
import secrets
from enum import StrEnum

from hydro.models.hr import HrAnswer
from hydro.models.knowledge import Answer

LINK_PATTERN = re.compile(r"^\s*li[eê]n\s*k[eế]t\s+(\d{6})\s*$", re.IGNORECASE)
CREATE_TICKET_PATTERN = re.compile(r"^\s*t[aạ]o\s*phi[eế]u\s*$", re.IGNORECASE)
UNLINKED_MESSAGE = (
    "Tài khoản Zalo này chưa được liên kết. Vào trang web của trợ lý, mục 'Liên kết Zalo', lấy mã "
    "6 số rồi nhắn: LIENKET <mã>."
)
LINKED_MESSAGE = (
    "Đã liên kết tài khoản. Bạn có thể đặt câu hỏi về quy chế, phép, công hoặc yêu cầu."
)
BAD_CODE_MESSAGE = "Mã liên kết không đúng hoặc đã hết hạn. Vui lòng lấy mã mới trên trang web."
NO_SUGGESTION_MESSAGE = "Chưa có yêu cầu nào đang chờ tạo phiếu."
AI_NOTICE = "(Trợ lý AI – vui lòng kiểm tra nguồn trích dẫn.)"
MAX_REPLY_CHARS = 1900


class Command(StrEnum):
    LINK = "link"
    CREATE_TICKET = "create_ticket"
    QUESTION = "question"


def parse_command(text: str) -> tuple[Command, str]:
    link = LINK_PATTERN.match(text)
    if link:
        return Command.LINK, link.group(1)
    if CREATE_TICKET_PATTERN.match(text):
        return Command.CREATE_TICKET, ""
    return Command.QUESTION, text.strip()


def new_link_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def code_hash(tenant_id: str, code: str) -> str:
    return hashlib.sha256(f"{tenant_id}:{code}".encode()).hexdigest()


def zalo_signature_valid(
    body: bytes, app_id: str, timestamp: str, secret: str, signature: str
) -> bool:
    """Zalo OA webhook MAC: sha256(app_id + raw body + timestamp + OA secret key)."""
    if not secret or not signature:
        return False
    expected = hashlib.sha256(app_id.encode() + body + timestamp.encode() + secret.encode())
    given = signature.removeprefix("mac=")
    return hmac.compare_digest(expected.hexdigest(), given)


def _knowledge_text(answer: Answer) -> list[str]:
    lines: list[str] = []
    for point in answer.points:
        source = point.citations[0]
        lines.append(f"• {point.text} [{source.document_title}, tr. {source.page}]")
    return lines


def reply_text(answer: HrAnswer) -> str:
    lines = [answer.message] if answer.kind != "policy" else []
    if answer.knowledge is not None:
        if answer.knowledge.status == "answered":
            lines += _knowledge_text(answer.knowledge)
            lines.append(AI_NOTICE)
        else:
            lines.append(answer.knowledge.message)
    if answer.suggestion is not None:
        lines.append(
            f"Đề xuất phiếu: {answer.suggestion.title} ({answer.suggestion.department_name})."
        )
        lines.append("Nhắn TAO PHIEU để tạo phiếu.")
    text = "\n".join(lines)
    return text if len(text) <= MAX_REPLY_CHARS else text[: MAX_REPLY_CHARS - 1] + "…"
