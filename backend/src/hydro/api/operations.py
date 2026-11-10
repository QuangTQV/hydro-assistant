"""Operations dashboard routes (Giải pháp 02): report upload, briefing, series, exports."""

import hashlib
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from pydantic import BaseModel, ConfigDict

from hydro.adapters.audit_log import record_event
from hydro.adapters.excel_reports import ReportInvalid, parse_report
from hydro.adapters.exports import ExportUnavailable, briefing_pdf, briefing_xlsx
from hydro.adapters.file_store import FileStore
from hydro.adapters.metric_catalog import load_catalog
from hydro.adapters.operations_store import (
    metric_plans,
    metric_values,
    repair_tasks,
    save_report,
    stored_briefing,
)
from hydro.api.deps import (
    CurrentUser,
    DatabaseDep,
    ScannerDep,
    SettingsDep,
    audit_read,
    get_file_store,
    guard_upload,
    require_role,
)
from hydro.config import Settings
from hydro.models.audit import AuditEvent
from hydro.models.auth import User
from hydro.models.operations import Briefing, MetricCatalog, MetricValue
from hydro.services.briefing import build_briefing, month_start, visible_briefing
from hydro.workers.briefing import PLANT_TIMEZONE

router = APIRouter(prefix="/api/operations", tags=["operations"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ReportLoaded(BaseModel):
    model_config = ConfigDict(frozen=True)

    values: int
    plans: int
    repairs: int
    replaced_values: int
    sha256: str


def _catalog(settings: Settings) -> MetricCatalog:
    return load_catalog(settings.metric_catalog_path)


def _default_day(day: date | None) -> date:
    return day or datetime.now(PLANT_TIMEZONE).date() - timedelta(days=1)


def _visible_codes(catalog: MetricCatalog, user: User) -> set[str]:
    return {m.code for m in catalog.metrics if user.roles & set(m.visible_to)}


@router.post("/reports", status_code=status.HTTP_201_CREATED)
async def upload_report(
    user: CurrentUser,
    settings: SettingsDep,
    db: DatabaseDep,
    files: Annotated[FileStore, Depends(get_file_store)],
    scanner: ScannerDep,
    file: Annotated[UploadFile, File()],
    report_day: Annotated[date, Form()],
) -> ReportLoaded:
    require_role(user, settings.operations_input_role)
    data = await file.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Tệp quá lớn")
    guard_upload(settings, scanner, db, user, file.filename or "bao-cao.xlsx", data)
    sha256 = hashlib.sha256(data).hexdigest()
    catalog = _catalog(settings)
    known = {m.code for m in catalog.metrics}
    known |= {c for m in catalog.metrics for c in (m.plan_code, m.contract_code) if c}
    try:
        parsed = parse_report(data, file.filename or "bao-cao.xlsx", sha256, known, report_day)
    except ReportInvalid as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {"message": "Tệp có lỗi", "problems": exc.problems},
        ) from exc
    files.put(user.tenant_id, sha256, data)
    with db.tenant(user.tenant_id) as connection:
        replaced = save_report(
            connection, user.tenant_id, user.id, parsed.values, parsed.plans, parsed.repairs
        )
        record_event(
            connection,
            AuditEvent(
                tenant_id=user.tenant_id,
                actor_id=user.id,
                action="operations.report_loaded",
                resource=f"report:{sha256}",
                at=datetime.now(UTC),
                details={
                    "filename": file.filename or "",
                    "values": len(parsed.values),
                    "replaced_values": replaced,
                    "report_day": report_day.isoformat(),
                },
            ),
        )
    return ReportLoaded(
        values=len(parsed.values),
        plans=len(parsed.plans),
        repairs=len(parsed.repairs),
        replaced_values=replaced,
        sha256=sha256,
    )


def _briefing(settings: Settings, db: DatabaseDep, user: User, day: date) -> Briefing:
    catalog = _catalog(settings)
    if not _visible_codes(catalog, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bạn không có quyền xem bảng điều hành")
    with db.tenant(user.tenant_id) as connection:
        values = metric_values(connection, month_start(day), day)
        plans = metric_plans(connection, month_start(day))
        repairs = repair_tasks(connection)
        stored = stored_briefing(connection, day)
    live = build_briefing(catalog, day, values, plans, repairs, datetime.now(UTC))
    if stored is not None:
        live = live.model_copy(
            update={
                "commentary": stored[0].commentary,
                "commentary_note": stored[0].commentary_note,
            }
        )
    shown = visible_briefing(live, catalog, user.roles)
    audit_read(
        db,
        user,
        "operations.briefing_viewed",
        f"briefing:{day.isoformat()}",
        metrics=len(shown.cards),
    )
    return shown


@router.get("/briefing")
def briefing(
    user: CurrentUser,
    settings: SettingsDep,
    db: DatabaseDep,
    day: Annotated[date | None, Query()] = None,
) -> Briefing:
    return _briefing(settings, db, user, _default_day(day))


@router.get("/briefing/export.xlsx")
def export_xlsx(
    user: CurrentUser,
    settings: SettingsDep,
    db: DatabaseDep,
    day: Annotated[date | None, Query()] = None,
) -> Response:
    content = briefing_xlsx(_briefing(settings, db, user, _default_day(day)))
    return Response(content=content, media_type=XLSX)


@router.get("/briefing/export.pdf")
def export_pdf(
    user: CurrentUser,
    settings: SettingsDep,
    db: DatabaseDep,
    day: Annotated[date | None, Query()] = None,
) -> Response:
    current = _briefing(settings, db, user, _default_day(day))
    try:
        content = briefing_pdf(current, settings.pdf_font_path)
    except ExportUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return Response(content=content, media_type="application/pdf")


@router.get("/metrics/{code}")
def series(
    code: str,
    user: CurrentUser,
    settings: SettingsDep,
    db: DatabaseDep,
    start: Annotated[date, Query()],
    end: Annotated[date, Query()],
) -> list[MetricValue]:
    if code not in _visible_codes(_catalog(settings), user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy chỉ tiêu")
    if end < start or (end - start).days > 400:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Khoảng thời gian không hợp lệ")
    with db.tenant(user.tenant_id) as connection:
        values = [v for v in metric_values(connection, start, end) if v.metric == code]
    audit_read(
        db,
        user,
        "operations.series_viewed",
        f"metric:{code}",
        start=start.isoformat(),
        end=end.isoformat(),
    )
    return values


@router.get("/sources/{sha256}")
def source_file(
    sha256: str,
    user: CurrentUser,
    settings: SettingsDep,
    db: DatabaseDep,
    files: Annotated[FileStore, Depends(get_file_store)],
) -> Response:
    """The original report file behind a figure (traceability, YC 6.5.2 item 7)."""
    if not _visible_codes(_catalog(settings), user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bạn không có quyền xem tệp nguồn")
    try:
        content = files.get(user.tenant_id, sha256)
    except (OSError, ValueError) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy tệp nguồn") from exc
    audit_read(db, user, "operations.source_downloaded", f"report:{sha256}")
    return Response(content=content, media_type=XLSX)
