"""Usage KPI and answer feedback routes."""

from datetime import UTC, datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from hydro.adapters.audit_log import answer_owner, events_between, record_event
from hydro.api.deps import CurrentUser, DatabaseDep, SettingsDep, audit_read
from hydro.models.audit import AuditEvent
from hydro.models.kpi import KpiReport
from hydro.services.kpi import kpi_report

router = APIRouter(tags=["kpi"])


class Feedback(BaseModel):
    answer_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    correct: bool
    note: str = Field(default="", max_length=1000)


@router.post("/api/feedback", status_code=status.HTTP_204_NO_CONTENT)
def feedback(request: Feedback, user: CurrentUser, db: DatabaseDep) -> None:
    with db.tenant(user.tenant_id) as connection:
        if answer_owner(connection, request.answer_id) != user.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy câu trả lời")
        record_event(
            connection,
            AuditEvent(
                tenant_id=user.tenant_id,
                actor_id=user.id,
                action="answer.feedback",
                resource=f"answer:{request.answer_id}",
                at=datetime.now(UTC),
                # The note may hold free text; only its length is kept in the audit trail.
                details={"correct": request.correct, "note_chars": len(request.note)},
            ),
        )


@router.get("/api/kpi")
def kpi(
    user: CurrentUser,
    settings: SettingsDep,
    db: DatabaseDep,
    days: Annotated[int, Query(ge=1, le=366)] = 30,
) -> KpiReport:
    if not user.roles & set(settings.kpi_roles):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bạn không có quyền xem KPI")
    now = datetime.now(UTC)
    end = now.date()
    start = end - timedelta(days=days - 1)
    since = min(datetime.combine(start, time.min, UTC), now - timedelta(days=7))
    with db.tenant(user.tenant_id) as connection:
        events = events_between(connection, since, now + timedelta(seconds=1))
    report = kpi_report(events, start, end, now, settings.licensed_accounts)
    audit_read(db, user, "kpi.viewed", "kpi", days=days)
    return report
