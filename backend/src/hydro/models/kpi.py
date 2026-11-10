"""Usage KPI contracts computed from the audit trail (YC 3.2.4)."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict

from hydro.models.audit import AuditValue


class KpiEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    action: str
    actor_id: str
    at: datetime
    details: dict[str, AuditValue]


class DailyCount(BaseModel):
    model_config = ConfigDict(frozen=True)

    day: date
    lookups: int
    hr_questions: int


class KpiReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    start: date
    end: date
    lookups: int
    answered_lookups: int
    median_latency_ms: int
    p95_latency_ms: int
    feedback_total: int
    feedback_correct: int
    weekly_active_users: int
    licensed_accounts: int
    weekly_active_percent: float
    hr_questions: int
    hr_self_served: int
    tickets_created: int
    briefings_sent: int
    model_calls: int
    prompt_tokens: int
    completion_tokens: int
    daily: tuple[DailyCount, ...]
