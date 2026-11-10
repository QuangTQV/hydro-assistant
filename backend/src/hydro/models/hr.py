"""HR assistant and request ticket contracts (Giải pháp 03)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from hydro.models.knowledge import Answer

type TicketStatus = Literal["open", "in_progress", "resolved", "rejected", "cancelled"]


class Department(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    name: str
    handler_role: str


class TicketCategory(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str = Field(pattern=r"^[a-z_]+$")
    name: str
    department: str
    sla_days: int = Field(ge=1, le=60)


class HrCatalog(BaseModel):
    model_config = ConfigDict(frozen=True)

    departments: tuple[Department, ...]
    categories: tuple[TicketCategory, ...]


class LeaveBalance(BaseModel):
    model_config = ConfigDict(frozen=True)

    year: int
    entitled_days: Decimal
    used_days: Decimal
    remaining_days: Decimal
    as_of: date


class TimesheetSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    month: date
    work_days: Decimal
    leave_days: Decimal
    late_count: int
    as_of: date


class HrIntent(BaseModel):
    """Model classification of an HR question; it never sees personal records."""

    model_config = ConfigDict(extra="forbid")

    intent: Literal["leave_balance", "timesheet", "policy", "request", "sensitive"]
    category: str
    title: str


class TicketSuggestion(BaseModel):
    model_config = ConfigDict(frozen=True)

    category: str
    category_name: str
    department_name: str
    title: str


class HrAnswer(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: Literal["personal", "policy", "ticket_suggestion", "handoff"]
    message: str
    knowledge: Answer | None = None
    suggestion: TicketSuggestion | None = None
    answer_id: str = ""

    @property
    def resolved(self) -> bool:
        """Handled by the assistant without HR staff (KPI: HR questions self-served)."""
        if self.kind == "personal":
            return True
        return (
            self.kind == "policy"
            and self.knowledge is not None
            and (self.knowledge.status == "answered")
        )


class Ticket(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    requester_id: str
    category: str
    department: str
    title: str
    description: str
    status: TicketStatus
    assignee_id: str | None
    due_at: datetime
    created_at: datetime


class TicketEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    actor_id: str
    kind: str
    note: str
    at: datetime
