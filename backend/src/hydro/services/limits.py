"""Per-user request limits and the daily token alert threshold (YC 10.6)."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict

MINUTE = 60
DAY = 86_400


class LimitDecision(BaseModel):
    model_config = ConfigDict(frozen=True)

    allowed: bool
    message: str = ""


def minute_key(tenant_id: str, user_id: str, now: datetime) -> str:
    return f"rl:m:{tenant_id}:{user_id}:{now:%Y%m%d%H%M}"


def day_key(tenant_id: str, user_id: str, now: datetime) -> str:
    return f"rl:d:{tenant_id}:{user_id}:{now:%Y%m%d}"


def token_key(tenant_id: str, now: datetime) -> str:
    return f"tok:{tenant_id}:{now:%Y%m%d}"


def alert_key(tenant_id: str, now: datetime) -> str:
    return f"tok-alert:{tenant_id}:{now:%Y%m%d}"


def decide(per_minute: int, per_day: int, minute_count: int, day_count: int) -> LimitDecision:
    if minute_count > per_minute:
        return LimitDecision(
            allowed=False, message="Bạn hỏi quá nhanh, vui lòng thử lại sau một phút."
        )
    if day_count > per_day:
        return LimitDecision(
            allowed=False,
            message="Bạn đã dùng hết lượt hỏi hôm nay, vui lòng thử lại vào ngày mai.",
        )
    return LimitDecision(allowed=True)
