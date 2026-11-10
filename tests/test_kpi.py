from datetime import UTC, date, datetime

from hydro.models.audit import AuditValue
from hydro.models.kpi import KpiEvent
from hydro.services.kpi import kpi_report

NOW = datetime(2026, 11, 10, 12, tzinfo=UTC)


def _event(action: str, actor: str, day: int, **details: AuditValue) -> KpiEvent:
    return KpiEvent(
        action=action,
        actor_id=actor,
        at=datetime(2026, 11, day, 9, tzinfo=UTC),
        details=dict(details),
    )


def test_kpis_from_audit_events() -> None:
    events = [
        _event(
            "knowledge.ask",
            "a",
            9,
            status="answered",
            latency_ms=4000,
            model_calls=3,
            prompt_tokens=1000,
            completion_tokens=100,
        ),
        _event("knowledge.ask", "b", 10, status="no_information", latency_ms=9000),
        _event("knowledge.ask", "a", 1, status="answered", latency_ms=2000),
        _event("answer.feedback", "a", 10, correct=True),
        _event("answer.feedback", "b", 10, correct=False),
        _event("hr.ask", "c", 10, kind="personal", resolved=True),
        _event("hr.ask", "d", 10, kind="handoff", resolved=False),
        _event("ticket.created", "d", 10),
        _event("briefing.delivered", "system", 10, sent=3),
    ]
    report = kpi_report(events, date(2026, 11, 4), date(2026, 11, 10), NOW, licensed_accounts=100)
    assert (report.lookups, report.answered_lookups) == (2, 1)
    assert (report.median_latency_ms, report.p95_latency_ms) == (4000, 9000)
    assert (report.feedback_total, report.feedback_correct) == (2, 1)
    assert report.weekly_active_users == 4  # a, b, c, d; system excluded; 1 Nov is too old
    assert report.weekly_active_percent == 4.0
    assert (report.hr_questions, report.hr_self_served) == (2, 1)
    assert (report.tickets_created, report.briefings_sent) == (1, 3)
    assert report.model_calls == 3
    assert [d.lookups for d in report.daily] == [0, 0, 0, 0, 0, 1, 1]
