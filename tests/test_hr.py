from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from hydro.models.auth import User
from hydro.models.hr import HrCatalog, HrIntent, LeaveBalance, Ticket, TimesheetSummary
from hydro.models.knowledge import Answer
from hydro.services.citations import no_information
from hydro.services.hr import (
    TicketError,
    answer_hr_question,
    can_view,
    check_transition,
    is_overdue,
)

CATALOG = HrCatalog.model_validate(
    {
        "departments": [{"code": "tchc", "name": "Phòng TCHC", "handler_role": "can_bo_tchc"}],
        "categories": [
            {"code": "nghi_phep", "name": "Nghỉ phép", "department": "tchc", "sla_days": 2},
            {"code": "tu_van", "name": "Tư vấn", "department": "tchc", "sla_days": 2},
        ],
    }
)
TODAY = date(2026, 11, 10)


class Classifier:
    def __init__(self, intent: str, category: str = "nghi_phep") -> None:
        self.intent = intent
        self.category = category
        self.seen: list[str] = []

    def classify(self, question: str, catalog: HrCatalog) -> HrIntent:
        self.seen.append(question)
        return HrIntent.model_validate(
            {"intent": self.intent, "category": self.category, "title": "Đăng ký nghỉ phép"}
        )


class Attendance:
    def __init__(self) -> None:
        self.asked: list[str] = []

    def leave_balance(self, employee_id: str, year: int) -> LeaveBalance | None:
        self.asked.append(employee_id)
        return LeaveBalance(
            year=year,
            entitled_days=Decimal(14),
            used_days=Decimal("5.5"),
            remaining_days=Decimal("8.5"),
            as_of=TODAY,
        )

    def timesheet(self, employee_id: str, month: date) -> TimesheetSummary | None:
        self.asked.append(employee_id)
        return None


def _user(employee: str | None = "NV001", *roles: str) -> User:
    return User(id="u1", tenant_id="t", name="A", roles=frozenset(roles), employee_id=employee)


def _policy(question: str, user: User) -> Answer:
    return no_information()


def test_leave_balance_uses_the_token_employee_id_not_the_question() -> None:
    attendance = Attendance()
    answer = answer_hr_question(
        "Nhân viên NV999 còn bao nhiêu phép?",
        _user("NV001"),
        CATALOG,
        Classifier("leave_balance"),
        attendance,
        _policy,
        TODAY,
    )
    assert attendance.asked == ["NV001"]
    assert answer.kind == "personal"
    assert answer.message.startswith("Năm 2026, bạn có 14 ngày phép, đã dùng 5,5 ngày, còn lại 8,5")


def test_question_is_masked_before_classification() -> None:
    classifier = Classifier("policy")
    answer_hr_question(
        "Gọi 0912345678 hỏi nội quy", _user(), CATALOG, classifier, Attendance(), _policy, TODAY
    )
    assert "0912345678" not in classifier.seen[0]


def test_missing_employee_code_and_missing_record() -> None:
    no_code = answer_hr_question(
        "Tôi còn phép?",
        _user(None),
        CATALOG,
        Classifier("leave_balance"),
        Attendance(),
        _policy,
        TODAY,
    )
    assert "chưa được gắn mã nhân viên" in no_code.message
    no_record = answer_hr_question(
        "Công tháng này?", _user(), CATALOG, Classifier("timesheet"), Attendance(), _policy, TODAY
    )
    assert no_record.message == "Chưa có số liệu chấm công cho bạn trong kỳ này."


def test_sensitive_questions_are_handed_to_hr_staff() -> None:
    answer = answer_hr_question(
        "Tôi bị kỷ luật oan",
        _user(),
        CATALOG,
        Classifier("sensitive"),
        Attendance(),
        _policy,
        TODAY,
    )
    assert answer.kind == "handoff"
    assert answer.suggestion is not None and answer.suggestion.category == "tu_van"


def test_requests_become_a_ticket_suggestion_with_known_category() -> None:
    answer = answer_hr_question(
        "Tôi muốn nghỉ phép 2 ngày",
        _user(),
        CATALOG,
        Classifier("request", "khong_ton_tai"),
        Attendance(),
        _policy,
        TODAY,
    )
    assert answer.kind == "ticket_suggestion"
    assert answer.suggestion is not None and answer.suggestion.category == "tu_van"


def _ticket(status: str = "open", requester: str = "u1") -> Ticket:
    now = datetime(2026, 11, 10, tzinfo=UTC)
    return Ticket.model_validate(
        {
            "id": "PYC-1",
            "requester_id": requester,
            "category": "nghi_phep",
            "department": "tchc",
            "title": "t",
            "description": "",
            "status": status,
            "assignee_id": None,
            "due_at": now + timedelta(days=2),
            "created_at": now,
        }
    )


def test_ticket_visibility_and_transitions() -> None:
    requester = User(id="u1", tenant_id="t", name="A", roles=frozenset())
    other = User(id="u2", tenant_id="t", name="B", roles=frozenset())
    staff = User(id="hr", tenant_id="t", name="C", roles=frozenset({"can_bo_tchc"}))
    ticket = _ticket()
    assert can_view(ticket, requester, CATALOG) and can_view(ticket, staff, CATALOG)
    assert not can_view(ticket, other, CATALOG)
    with pytest.raises(TicketError):
        check_transition(ticket, "resolved", requester, CATALOG)  # requester cannot resolve
    check_transition(ticket, "in_progress", staff, CATALOG)
    check_transition(ticket, "cancelled", requester, CATALOG)
    with pytest.raises(TicketError):
        check_transition(ticket, "cancelled", staff, CATALOG)
    with pytest.raises(TicketError):
        check_transition(_ticket("in_progress"), "cancelled", requester, CATALOG)
    with pytest.raises(TicketError):
        check_transition(_ticket("resolved"), "in_progress", staff, CATALOG)


def test_overdue_only_for_open_work() -> None:
    later = datetime(2026, 11, 20, tzinfo=UTC)
    assert is_overdue(_ticket("open"), later)
    assert not is_overdue(_ticket("resolved"), later)
