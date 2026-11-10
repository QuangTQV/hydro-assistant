"""Request limits, daily token alerts and upload scanning shared by the API and the Zalo worker."""

import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Protocol

from hydro.adapters.audit_log import record_event
from hydro.adapters.counters import CounterStore, CounterUnavailable
from hydro.adapters.database import Database
from hydro.adapters.delivery import EmailSender
from hydro.adapters.malware import ScannerUnavailable, ScanResult
from hydro.config import Settings
from hydro.models.audit import AuditEvent
from hydro.models.knowledge import ModelUsage
from hydro.services.limits import (
    DAY,
    MINUTE,
    LimitDecision,
    alert_key,
    day_key,
    decide,
    minute_key,
    token_key,
)

logger = logging.getLogger(__name__)


class Scanner(Protocol):
    def scan(self, data: bytes) -> ScanResult: ...


class UploadRejected(ValueError):
    """The uploaded file contains malware."""


def check_rate_limit(
    settings: Settings, counters: CounterStore, tenant_id: str, user_id: str
) -> LimitDecision:
    now = datetime.now(UTC)
    try:
        per_minute = counters.add(minute_key(tenant_id, user_id, now), 1, MINUTE)
        per_day = counters.add(day_key(tenant_id, user_id, now), 1, DAY)
    except CounterUnavailable:
        # Availability over strictness: the daily token alert still bounds cost.
        logger.warning("rate limit store unavailable; request allowed")
        return LimitDecision(allowed=True)
    return decide(settings.rate_limit_per_minute, settings.rate_limit_per_day, per_minute, per_day)


def account_tokens(
    settings: Settings,
    counters: CounterStore,
    db: Database,
    tenant_id: str,
    calls: Sequence[ModelUsage],
) -> None:
    """Add this request's tokens to today's tenant total; alert once when over the threshold."""
    tokens = sum(call.prompt_tokens + call.completion_tokens for call in calls)
    if not tokens:
        return
    now = datetime.now(UTC)
    try:
        total = counters.add(token_key(tenant_id, now), tokens, DAY)
        if total < settings.daily_token_alert or not counters.first_time(
            alert_key(tenant_id, now), DAY
        ):
            return
    except CounterUnavailable:
        logger.warning("token counter unavailable")
        return
    logger.warning("daily token threshold exceeded", extra={"tenant": tenant_id, "tokens": total})
    with db.tenant(tenant_id) as connection:
        record_event(
            connection,
            AuditEvent(
                tenant_id=tenant_id,
                actor_id="system",
                action="cost.threshold_exceeded",
                resource="llm",
                at=now,
                details={"tokens_today": total, "threshold": settings.daily_token_alert},
            ),
        )
    if settings.alert_email_recipients:
        alert = settings.model_copy(
            update={"briefing_email_recipients": settings.alert_email_recipients}
        )
        text = (
            f"Lượng token dùng hôm nay của đơn vị {tenant_id} đã đạt {total:,} "
            f"(ngưỡng {settings.daily_token_alert:,}). Vui lòng kiểm tra mức sử dụng."
        )
        EmailSender(alert).send("[Cảnh báo] Vượt ngưỡng chi phí AI", text, text)


def scan_upload(
    settings: Settings,
    scanner: Scanner | None,
    db: Database,
    tenant_id: str,
    actor_id: str,
    filename: str,
    data: bytes,
) -> None:
    """Refuse infected files; refuse all uploads while a required scanner is unavailable."""
    try:
        if scanner is None:
            raise ScannerUnavailable("Malware scanner is not configured")
        result = scanner.scan(data)
    except ScannerUnavailable:
        if settings.malware_scan_required:
            raise
        logger.warning("upload accepted without malware scan", extra={"upload_name": filename})
        return
    if not result.clean:
        with db.tenant(tenant_id) as connection:
            record_event(
                connection,
                AuditEvent(
                    tenant_id=tenant_id,
                    actor_id=actor_id,
                    action="upload.malware_detected",
                    resource=f"file:{filename}",
                    at=datetime.now(UTC),
                    details={"signature": result.signature[:120]},
                ),
            )
        raise UploadRejected(result.signature)
