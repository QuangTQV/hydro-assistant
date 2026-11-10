"""Operations figures in PostgreSQL. Each stored number keeps its source file and cell."""

import json
from collections.abc import Sequence
from datetime import date

from sqlalchemy import Connection, RowMapping, text

from hydro.models.operations import (
    Briefing,
    Delivery,
    MetricValue,
    PlanValue,
    Provenance,
    RepairTask,
)


def _provenance(row: RowMapping) -> Provenance:
    return Provenance(
        source_file=row["source_file"],
        source_sha256=row["source_sha256"],
        source_location=row["source_location"],
    )


def save_report(
    connection: Connection,
    tenant_id: str,
    loaded_by: str,
    values: Sequence[MetricValue],
    plans: Sequence[PlanValue],
    repairs: Sequence[RepairTask],
) -> int:
    """Upsert all figures; returns how many existing values were replaced (for the audit log)."""
    replaced = 0
    for value in values:
        previous = connection.execute(
            text("SELECT value FROM metric_values WHERE metric = :m AND period = :p"),
            {"m": value.metric, "p": value.period},
        ).scalar_one_or_none()
        if previous is not None and previous != value.value:
            replaced += 1
        connection.execute(
            text(
                "INSERT INTO metric_values (tenant_id, metric, period, value, unit, source_file, "
                "source_sha256, source_location, loaded_by) VALUES (:t, :m, :p, :v, '', :f, :s, "
                ":l, :u) ON CONFLICT (tenant_id, metric, period) DO UPDATE SET value = EXCLUDED."
                "value, source_file = EXCLUDED.source_file, source_sha256 = EXCLUDED.source_sha256,"
                " source_location = EXCLUDED.source_location, loaded_by = EXCLUDED.loaded_by, "
                "loaded_at = now()"
            ),
            {
                "t": tenant_id,
                "m": value.metric,
                "p": value.period,
                "v": value.value,
                "f": value.provenance.source_file,
                "s": value.provenance.source_sha256,
                "l": value.provenance.source_location,
                "u": loaded_by,
            },
        )
    for plan in plans:
        connection.execute(
            text(
                "INSERT INTO metric_plans (tenant_id, metric, month, value, source_file, "
                "source_sha256, source_location, loaded_by) VALUES (:t, :m, :mo, :v, :f, :s, :l, "
                ":u) ON CONFLICT (tenant_id, metric, month) DO UPDATE SET value = EXCLUDED.value, "
                "source_file = EXCLUDED.source_file, source_sha256 = EXCLUDED.source_sha256, "
                "source_location = EXCLUDED.source_location, loaded_by = EXCLUDED.loaded_by, "
                "loaded_at = now()"
            ),
            {
                "t": tenant_id,
                "m": plan.metric,
                "mo": plan.month,
                "v": plan.value,
                "f": plan.provenance.source_file,
                "s": plan.provenance.source_sha256,
                "l": plan.provenance.source_location,
                "u": loaded_by,
            },
        )
    for task in repairs:
        connection.execute(
            text(
                "INSERT INTO repair_tasks (tenant_id, id, title, unit, due_date, percent_done, "
                "note, report_day, source_file, source_sha256, source_location) VALUES (:t, :i, "
                ":ti, :un, :d, :pc, :n, :rd, :f, :s, :l) ON CONFLICT (tenant_id, id) DO UPDATE "
                "SET title = EXCLUDED.title, unit = EXCLUDED.unit, due_date = EXCLUDED.due_date, "
                "percent_done = EXCLUDED.percent_done, note = EXCLUDED.note, report_day = "
                "EXCLUDED.report_day, source_file = EXCLUDED.source_file, source_sha256 = "
                "EXCLUDED.source_sha256, source_location = EXCLUDED.source_location, "
                "loaded_at = now()"
            ),
            {
                "t": tenant_id,
                "i": task.id,
                "ti": task.title,
                "un": task.unit,
                "d": task.due_date,
                "pc": task.percent_done,
                "n": task.note,
                "rd": task.report_day,
                "f": task.provenance.source_file,
                "s": task.provenance.source_sha256,
                "l": task.provenance.source_location,
            },
        )
    return replaced


def metric_values(connection: Connection, start: date, end: date) -> list[MetricValue]:
    rows = connection.execute(
        text(
            "SELECT metric, period, value, source_file, source_sha256, source_location "
            "FROM metric_values WHERE period BETWEEN :a AND :b ORDER BY metric, period"
        ),
        {"a": start, "b": end},
    ).mappings()
    return [
        MetricValue(
            metric=r["metric"], period=r["period"], value=r["value"], provenance=_provenance(r)
        )
        for r in rows
    ]


def metric_plans(connection: Connection, month: date) -> list[PlanValue]:
    rows = connection.execute(
        text(
            "SELECT metric, month, value, source_file, source_sha256, source_location "
            "FROM metric_plans WHERE month = :m"
        ),
        {"m": month},
    ).mappings()
    return [
        PlanValue(metric=r["metric"], month=r["month"], value=r["value"], provenance=_provenance(r))
        for r in rows
    ]


def repair_tasks(connection: Connection) -> list[RepairTask]:
    rows = connection.execute(
        text(
            "SELECT id, title, unit, due_date, percent_done, note, report_day, source_file, "
            "source_sha256, source_location FROM repair_tasks ORDER BY due_date"
        )
    ).mappings()
    return [
        RepairTask(
            id=r["id"],
            title=r["title"],
            unit=r["unit"],
            due_date=r["due_date"],
            percent_done=r["percent_done"],
            note=r["note"],
            report_day=r["report_day"],
            provenance=_provenance(r),
        )
        for r in rows
    ]


def save_briefing(connection: Connection, tenant_id: str, briefing: Briefing) -> None:
    connection.execute(
        text(
            "INSERT INTO briefings (tenant_id, day, content) VALUES (:t, :d, CAST(:c AS jsonb)) "
            "ON CONFLICT (tenant_id, day) DO UPDATE SET content = EXCLUDED.content, "
            "created_at = now()"
        ),
        {"t": tenant_id, "d": briefing.day, "c": briefing.model_dump_json()},
    )


def stored_briefing(connection: Connection, day: date) -> tuple[Briefing, list[Delivery]] | None:
    row = (
        connection.execute(
            text("SELECT content, deliveries FROM briefings WHERE day = :d"), {"d": day}
        )
        .mappings()
        .first()
    )
    if row is None:
        return None
    briefing = Briefing.model_validate(row["content"])
    deliveries = [Delivery.model_validate(item) for item in row["deliveries"]]
    return briefing, deliveries


def add_deliveries(connection: Connection, day: date, deliveries: Sequence[Delivery]) -> None:
    payload = json.dumps([d.model_dump(mode="json") for d in deliveries], ensure_ascii=False)
    connection.execute(
        text("UPDATE briefings SET deliveries = deliveries || CAST(:p AS jsonb) WHERE day = :d"),
        {"p": payload, "d": day},
    )
