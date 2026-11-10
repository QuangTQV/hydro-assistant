"""Read-only connector to the attendance system: only computed results (days, counts), never
biometric templates (YC 5.5.3 d). Queries are configured per plant."""

import calendar
from datetime import date

from pydantic import ValidationError
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from hydro.config import Settings
from hydro.models.hr import LeaveBalance, TimesheetSummary


class AttendanceUnavailable(RuntimeError):
    """The attendance connector is not configured, unreachable or returned bad data."""


class SqlAttendance:
    def __init__(self, settings: Settings, engine: Engine | None = None) -> None:
        if engine is None:
            if settings.attendance_database_url is None:
                raise AttendanceUnavailable("Attendance connector is not configured")
            engine = create_engine(
                settings.attendance_database_url.get_secret_value(), pool_pre_ping=True
            )
        self._engine = engine
        self._leave_sql = settings.attendance_leave_sql
        self._timesheet_sql = settings.attendance_timesheet_sql

    def _one(self, sql: str, params: dict[str, object]) -> dict[str, object] | None:
        if not sql:
            raise AttendanceUnavailable("Attendance query is not configured")
        try:
            with self._engine.connect() as connection:
                if connection.dialect.name == "postgresql":
                    connection.execute(text("SET TRANSACTION READ ONLY"))
                row = connection.execute(text(sql), params).mappings().first()
                connection.rollback()
        except SQLAlchemyError as exc:
            raise AttendanceUnavailable("Attendance query failed") from exc
        return dict(row) if row else None

    def leave_balance(self, employee_id: str, year: int) -> LeaveBalance | None:
        row = self._one(self._leave_sql, {"employee_id": employee_id, "year": year})
        if row is None:
            return None
        try:
            return LeaveBalance.model_validate({**row, "year": year})
        except ValidationError as exc:
            raise AttendanceUnavailable("Leave balance row has unexpected columns") from exc

    def timesheet(self, employee_id: str, month: date) -> TimesheetSummary | None:
        last = month.replace(day=calendar.monthrange(month.year, month.month)[1])
        row = self._one(
            self._timesheet_sql,
            {"employee_id": employee_id, "month_start": month, "month_end": last},
        )
        if row is None:
            return None
        try:
            return TimesheetSummary.model_validate({**row, "month": month})
        except ValidationError as exc:
            raise AttendanceUnavailable("Timesheet row has unexpected columns") from exc
