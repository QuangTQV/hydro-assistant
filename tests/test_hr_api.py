"""Tickets and attendance against a real database."""

import secrets
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from hydro.adapters.attendance import AttendanceUnavailable, SqlAttendance
from hydro.adapters.audit_log import events_between
from hydro.adapters.counters import MemoryCounters
from hydro.adapters.database import Database
from hydro.api.app import create_app
from hydro.api.auth import current_user
from hydro.api.deps import (
    get_attendance,
    get_classifier,
    get_counters,
    get_database,
    get_expander,
    get_hr_catalog,
    get_retriever,
    get_writer,
)
from hydro.config import Settings
from hydro.models.auth import User
from hydro.models.hr import HrIntent, LeaveBalance
from tests.test_hr import CATALOG


def _client(database: Database, holder: dict[str, User]) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_database] = lambda: database
    app.dependency_overrides[get_hr_catalog] = lambda: CATALOG
    app.dependency_overrides[current_user] = lambda: holder["user"]
    app.dependency_overrides[get_counters] = MemoryCounters
    return TestClient(app)


def test_ticket_lifecycle_with_access_control(database: Database) -> None:
    tenant = f"nm-{secrets.token_hex(4)}"
    holder = {"user": User(id="nv1", tenant_id=tenant, name="NV", roles=frozenset())}
    client = _client(database, holder)
    created = client.post(
        "/api/tickets", json={"category": "nghi_phep", "title": "Nghỉ phép 12–13/11"}
    )
    assert created.status_code == 201
    ticket_id = created.json()["id"]
    assert created.json()["department"] == "tchc"

    holder["user"] = User(id="nv2", tenant_id=tenant, name="Khác", roles=frozenset())
    assert client.get(f"/api/tickets/{ticket_id}").status_code == 404
    assert client.get("/api/tickets").json() == []

    holder["user"] = User(id="hr1", tenant_id=tenant, name="TCHC", roles=frozenset({"can_bo_tchc"}))
    assert [t["id"] for t in client.get("/api/tickets").json()] == [ticket_id]
    moved = client.post(f"/api/tickets/{ticket_id}/status", json={"status": "in_progress"})
    assert moved.json()["assignee_id"] == "hr1"
    done = client.post(
        f"/api/tickets/{ticket_id}/status", json={"status": "resolved", "note": "Đã duyệt"}
    )
    assert done.json()["status"] == "resolved"

    holder["user"] = User(id="nv1", tenant_id=tenant, name="NV", roles=frozenset())
    detail = client.get(f"/api/tickets/{ticket_id}").json()
    assert [e["kind"] for e in detail["events"]] == [
        "created",
        "status:in_progress",
        "status:resolved",
    ]
    assert (
        client.post(f"/api/tickets/{ticket_id}/status", json={"status": "cancelled"}).status_code
        == 409
    )


def test_unknown_category_falls_back_to_counselling(database: Database) -> None:
    holder = {"user": User(id="nv1", tenant_id="nm-cat", name="NV", roles=frozenset())}
    response = _client(database, holder).post(
        "/api/tickets", json={"category": "khong_co", "title": "Hỏi chế độ"}
    )
    assert response.json()["category"] == "tu_van"


def test_sql_attendance_reads_only_aggregates(database_url: str) -> None:
    admin = create_engine(database_url)
    with admin.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE IF NOT EXISTS leave_summary (employee_id text, year int, "
                "entitled numeric, used numeric, updated date)"
            )
        )
        connection.execute(
            text("INSERT INTO leave_summary VALUES ('NV001', 2026, 14, 3.5, '2026-11-09')")
        )
    settings = Settings.model_validate(
        {
            "attendance_database_url": database_url,
            "attendance_leave_sql": (
                "SELECT entitled AS entitled_days, used AS used_days, entitled - used AS "
                "remaining_days, updated AS as_of FROM leave_summary "
                "WHERE employee_id = :employee_id AND year = :year"
            ),
        }
    )
    source = SqlAttendance(settings)
    balance = source.leave_balance("NV001", 2026)
    assert balance is not None
    assert balance.remaining_days == Decimal("10.5")
    assert balance.as_of == date(2026, 11, 9)
    assert source.leave_balance("NV404", 2026) is None
    write = Settings.model_validate(
        {
            "attendance_database_url": database_url,
            "attendance_leave_sql": "DELETE FROM leave_summary RETURNING 1 AS x",
        }
    )
    with pytest.raises(AttendanceUnavailable):
        SqlAttendance(write).leave_balance("NV001", 2026)
    admin.dispose()


def test_feedback_only_for_own_answers(database: Database) -> None:
    from datetime import UTC, datetime

    from hydro.adapters.audit_log import record_event
    from hydro.models.audit import AuditEvent

    tenant = f"nm-{secrets.token_hex(4)}"
    answer_id = secrets.token_hex(16)
    with database.tenant(tenant) as connection:
        record_event(
            connection,
            AuditEvent(
                tenant_id=tenant,
                actor_id="nv1",
                action="knowledge.ask",
                resource="knowledge",
                at=datetime.now(UTC),
                details={"answer_id": answer_id, "status": "answered"},
            ),
        )
    holder = {"user": User(id="nv2", tenant_id=tenant, name="B", roles=frozenset())}
    client = _client(database, holder)
    body = {"answer_id": answer_id, "correct": True}
    assert client.post("/api/feedback", json=body).status_code == 404
    holder["user"] = User(id="nv1", tenant_id=tenant, name="A", roles=frozenset())
    assert client.post("/api/feedback", json=body).status_code == 204


def test_hr_ask_records_answer_id_and_self_service_flag(database: Database) -> None:
    class Classifier:
        def classify(self, question: str, catalog: object) -> HrIntent:
            return HrIntent(intent="leave_balance", category="nghi_phep", title="Phép")

    class Attendance:
        def leave_balance(self, employee_id: str, year: int) -> LeaveBalance:
            return LeaveBalance(
                year=year,
                entitled_days=Decimal(12),
                used_days=Decimal(2),
                remaining_days=Decimal(10),
                as_of=date(2026, 11, 9),
            )

        def timesheet(self, employee_id: str, month: date) -> None:
            return None

    tenant = f"nm-{secrets.token_hex(4)}"
    holder = {
        "user": User(id="nv1", tenant_id=tenant, name="NV", roles=frozenset(), employee_id="NV001")
    }
    client = _client(database, holder)
    app = client.app
    assert isinstance(app, FastAPI)
    app.dependency_overrides[get_classifier] = Classifier
    app.dependency_overrides[get_attendance] = Attendance
    # The policy branch is not used here; no model provider is configured in CI.
    app.dependency_overrides[get_retriever] = object
    app.dependency_overrides[get_writer] = object
    app.dependency_overrides[get_expander] = lambda: None
    answer = client.post("/api/hr/ask", json={"question": "Tôi còn mấy ngày phép?"}).json()
    assert answer["kind"] == "personal" and len(answer["answer_id"]) == 32
    with database.tenant(tenant) as connection:
        [event] = events_between(
            connection, datetime.now(UTC) - timedelta(minutes=5), datetime.now(UTC)
        )
    assert event.details["resolved"] is True
    assert event.details["answer_id"] == answer["answer_id"]
    assert (
        client.post(
            "/api/feedback", json={"answer_id": answer["answer_id"], "correct": True}
        ).status_code
        == 204
    )
