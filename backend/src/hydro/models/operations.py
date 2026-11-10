"""Operations dashboard and daily briefing contracts (Giải pháp 02)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class MetricDefinition(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str = Field(pattern=r"^[A-Z0-9_]+$")
    name: str
    unit: str
    aggregation: Literal["sum", "last", "avg"]
    plan_code: str | None = None
    contract_code: str | None = None
    min_value: Decimal | None = None
    max_value: Decimal | None = None
    decimals: int = Field(default=1, ge=0, le=4)
    visible_to: tuple[str, ...] = Field(min_length=1)


class MetricCatalog(BaseModel):
    model_config = ConfigDict(frozen=True)

    plant_name: str
    metrics: tuple[MetricDefinition, ...]
    plan_deviation_alert_percent: Decimal = Decimal(10)


class Provenance(BaseModel):
    """Where one number came from: file content hash and sheet!cell."""

    model_config = ConfigDict(frozen=True)

    source_file: str
    source_sha256: str
    source_location: str


class MetricValue(BaseModel):
    model_config = ConfigDict(frozen=True)

    metric: str
    period: date
    value: Decimal
    provenance: Provenance


class PlanValue(BaseModel):
    model_config = ConfigDict(frozen=True)

    metric: str
    month: date
    value: Decimal
    provenance: Provenance


class RepairTask(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    title: str
    unit: str
    due_date: date
    percent_done: Decimal = Field(ge=0, le=100)
    note: str = ""
    report_day: date
    provenance: Provenance


class ParsedReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    values: tuple[MetricValue, ...]
    plans: tuple[PlanValue, ...]
    repairs: tuple[RepairTask, ...]


class MetricCard(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    name: str
    unit: str
    aggregation: Literal["sum", "last", "avg"]
    decimals: int
    day_value: Decimal | None
    month_to_date: Decimal | None
    plan_month: Decimal | None
    plan_percent: Decimal | None
    expected_percent: Decimal | None
    contract_month: Decimal | None
    sources: tuple[Provenance, ...]


class Anomaly(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: Literal["missing", "threshold", "plan_deviation", "repair_overdue"]
    subject: str
    message: str


class Briefing(BaseModel):
    model_config = ConfigDict(frozen=True)

    plant_name: str
    day: date
    cards: tuple[MetricCard, ...]
    anomalies: tuple[Anomaly, ...]
    repairs: tuple[RepairTask, ...]
    commentary: str = ""
    commentary_note: str = ""
    generated_at: datetime


class Commentary(BaseModel):
    """Short AI commentary on an already computed briefing."""

    model_config = ConfigDict(extra="forbid")

    text: str


class Delivery(BaseModel):
    model_config = ConfigDict(frozen=True)

    channel: Literal["email", "zalo"]
    recipient: str
    ok: bool
    at: datetime
    error: str = ""
