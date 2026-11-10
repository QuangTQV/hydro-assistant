"""Daily briefing workflow: compute from stored figures, optional checked AI commentary, store,
deliver once per day, and audit every step."""

import html
import logging
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from hydro.adapters.audit_log import record_event
from hydro.adapters.counters import RedisCounters
from hydro.adapters.database import Database
from hydro.adapters.delivery import EmailSender, ZaloSender
from hydro.adapters.llm import LlmError, StructuredChat
from hydro.adapters.metric_catalog import load_catalog
from hydro.adapters.operations_store import (
    add_deliveries,
    metric_plans,
    metric_values,
    repair_tasks,
    save_briefing,
    stored_briefing,
)
from hydro.adapters.usage import metered, usage_details
from hydro.config import Settings
from hydro.models.audit import AuditEvent
from hydro.models.operations import Briefing, Commentary, Delivery
from hydro.services.briefing import (
    COMMENTARY_INSTRUCTIONS,
    briefing_text,
    build_briefing,
    month_start,
    with_commentary,
)
from hydro.workers.controls import account_tokens

logger = logging.getLogger(__name__)
PLANT_TIMEZONE = ZoneInfo("Asia/Ho_Chi_Minh")


def report_day(now: datetime) -> date:
    """The morning briefing reports the previous plant-local day."""
    return now.astimezone(PLANT_TIMEZONE).date() - timedelta(days=1)


def compute_briefing(
    settings: Settings, db: Database, tenant_id: str, day: date, chat: StructuredChat | None
) -> Briefing:
    catalog = load_catalog(settings.metric_catalog_path)
    with db.tenant(tenant_id) as connection:
        values = metric_values(connection, month_start(day), day)
        plans = metric_plans(connection, month_start(day))
        repairs = repair_tasks(connection)
    briefing = build_briefing(catalog, day, values, plans, repairs, datetime.now(UTC))
    if chat is None:
        return briefing
    try:
        comment = chat.complete(
            "briefing.commentary",
            COMMENTARY_INSTRUCTIONS,
            briefing.model_dump_json(exclude={"generated_at"}),
            Commentary,
        )
    except LlmError:
        logger.warning("briefing commentary unavailable", extra={"day": day.isoformat()})
        return briefing.model_copy(update={"commentary_note": "Chưa có nhận xét AI hôm nay."})
    return with_commentary(briefing, comment.text)


def briefing_html(briefing: Briefing) -> str:
    body = "<br>".join(html.escape(line) for line in briefing_text(briefing).splitlines())
    return f'<div style="font-family:Arial,sans-serif;font-size:14px">{body}</div>'


def run_daily_briefing(
    settings: Settings, db: Database, tenant_id: str, now: datetime, force: bool = False
) -> list[Delivery]:
    day = report_day(now)
    with db.tenant(tenant_id) as connection:
        existing = stored_briefing(connection, day)
    if existing is not None and any(d.ok for d in existing[1]) and not force:
        logger.info("briefing already delivered", extra={"day": day.isoformat()})
        return []
    chat = StructuredChat(settings) if settings.briefing_commentary else None
    with metered() as calls:
        briefing = compute_briefing(settings, db, tenant_id, day, chat)
    account_tokens(settings, RedisCounters(settings.redis_url), db, tenant_id, calls)
    text = briefing_text(briefing)
    subject = f"Bản tin điều hành ngày {day:%d/%m/%Y}"
    deliveries = EmailSender(settings).send(subject, text, briefing_html(briefing))
    deliveries += ZaloSender(settings).send(text)
    with db.tenant(tenant_id) as connection:
        save_briefing(connection, tenant_id, briefing)
        add_deliveries(connection, day, deliveries)
        record_event(
            connection,
            AuditEvent(
                tenant_id=tenant_id,
                actor_id="system",
                action="briefing.delivered",
                resource=f"briefing:{day.isoformat()}",
                at=datetime.now(UTC),
                details={
                    "sent": sum(1 for d in deliveries if d.ok),
                    "failed": sum(1 for d in deliveries if not d.ok),
                    "anomalies": len(briefing.anomalies),
                    "commentary": bool(briefing.commentary),
                    **usage_details(calls),
                },
            ),
        )
    return deliveries
