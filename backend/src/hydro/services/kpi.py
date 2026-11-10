"""Usage KPIs from audit events: lookups, latency, feedback, weekly active users, HR self-service."""

import math
from collections.abc import Sequence
from datetime import date, datetime, timedelta

from hydro.models.kpi import DailyCount, KpiEvent, KpiReport

USER_ACTIONS = frozenset(
    {
        "knowledge.ask",
        "hr.ask",
        "answer.feedback",
        "ticket.created",
        "document.uploaded",
        "document.approved",
        "operations.report_loaded",
    }
)
SYSTEM_ACTOR = "system"


def _int(value: object) -> int:
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


def _percentile(values: Sequence[int], share: float) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


def kpi_report(
    events: Sequence[KpiEvent], start: date, end: date, now: datetime, licensed_accounts: int
) -> KpiReport:
    in_range = [e for e in events if start <= e.at.date() <= end]
    lookups = [e for e in in_range if e.action == "knowledge.ask"]
    hr = [e for e in in_range if e.action == "hr.ask"]
    feedback = [e for e in in_range if e.action == "answer.feedback"]
    latencies = [_int(e.details.get("latency_ms")) for e in lookups if "latency_ms" in e.details]
    week_start = now - timedelta(days=7)
    active = {
        e.actor_id
        for e in events
        if e.action in USER_ACTIONS and e.at >= week_start and e.actor_id != SYSTEM_ACTOR
    }
    days: list[DailyCount] = []
    day = start
    while day <= end:
        days.append(
            DailyCount(
                day=day,
                lookups=sum(1 for e in lookups if e.at.date() == day),
                hr_questions=sum(1 for e in hr if e.at.date() == day),
            )
        )
        day += timedelta(days=1)
    modelled = [e for e in in_range if "model_calls" in e.details]
    return KpiReport(
        start=start,
        end=end,
        lookups=len(lookups),
        answered_lookups=sum(1 for e in lookups if e.details.get("status") == "answered"),
        median_latency_ms=_percentile(latencies, 0.5),
        p95_latency_ms=_percentile(latencies, 0.95),
        feedback_total=len(feedback),
        feedback_correct=sum(1 for e in feedback if e.details.get("correct") is True),
        weekly_active_users=len(active),
        licensed_accounts=licensed_accounts,
        weekly_active_percent=round(100 * len(active) / licensed_accounts, 1),
        hr_questions=len(hr),
        hr_self_served=sum(1 for e in hr if e.details.get("resolved") is True),
        tickets_created=sum(1 for e in in_range if e.action == "ticket.created"),
        briefings_sent=sum(
            _int(e.details.get("sent")) for e in in_range if e.action == "briefing.delivered"
        ),
        model_calls=sum(_int(e.details.get("model_calls")) for e in modelled),
        prompt_tokens=sum(_int(e.details.get("prompt_tokens")) for e in modelled),
        completion_tokens=sum(_int(e.details.get("completion_tokens")) for e in modelled),
        daily=tuple(days),
    )
