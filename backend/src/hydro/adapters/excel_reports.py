"""Parse the standardized daily operations workbook. Any invalid cell rejects the whole file and
is reported with its sheet!cell, so wrong figures never reach the dashboard silently.

Sheets (header row 1):
- SoLieu:  Ngày | Mã chỉ tiêu | Giá trị
- KeHoach: Tháng | Mã chỉ tiêu | Giá trị          (Tháng: any date in the month)
- SuaChua: Mã | Hạng mục | Tổ máy/Thiết bị | Hạn hoàn thành | % hoàn thành | Ghi chú
"""

import io
from collections.abc import Iterator
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from hydro.models.operations import (
    MetricValue,
    ParsedReport,
    PlanValue,
    Provenance,
    RepairTask,
)

type Cell = str | int | float | datetime | date | None


class ReportInvalid(ValueError):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems[:20]))
        self.problems = problems


def _rows(sheet: Worksheet) -> Iterator[tuple[int, tuple[Cell, ...]]]:
    for index, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        if any(cell not in (None, "") for cell in row):
            yield index, tuple(row)  # pyright: ignore[reportReturnType]


def _date(value: Cell) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        for pattern in ("%d/%m/%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(value.strip(), pattern).date()
            except ValueError:
                continue
    return None


def _decimal(value: Cell) -> Decimal | None:
    if isinstance(value, bool) or value is None or isinstance(value, (date, datetime)):
        return None
    try:
        if isinstance(value, str):
            # Vietnamese format "1.234,5" or plain "1234.5".
            text = value.strip().replace(" ", "")
            if "," in text:
                text = text.replace(".", "").replace(",", ".")
            return Decimal(text)
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _code(value: Cell) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip().upper()
    return None


def parse_report(
    data: bytes, filename: str, sha256: str, known_metrics: set[str], report_day: date
) -> ParsedReport:
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except (OSError, ValueError, KeyError) as exc:
        raise ReportInvalid(["Tệp không phải Excel (.xlsx) hợp lệ"]) from exc
    problems: list[str] = []
    values: list[MetricValue] = []
    plans: list[PlanValue] = []
    repairs: list[RepairTask] = []

    def source(sheet: str, cell: str) -> Provenance:
        return Provenance(
            source_file=filename, source_sha256=sha256, source_location=f"{sheet}!{cell}"
        )

    if "SoLieu" not in workbook.sheetnames:
        problems.append("Thiếu sheet SoLieu")
    else:
        for row, cells in _rows(workbook["SoLieu"]):
            day, code, number = (list(cells) + [None, None, None])[:3]
            parsed_day, parsed_code, parsed_value = _date(day), _code(code), _decimal(number)
            if parsed_day is None:
                problems.append(f"SoLieu!A{row}: ngày không hợp lệ")
            if parsed_code is None or parsed_code not in known_metrics:
                problems.append(f"SoLieu!B{row}: mã chỉ tiêu không có trong danh mục")
            if parsed_value is None:
                problems.append(f"SoLieu!C{row}: giá trị không phải số")
            if parsed_day and parsed_code in known_metrics and parsed_value is not None:
                values.append(
                    MetricValue(
                        metric=parsed_code or "",
                        period=parsed_day,
                        value=parsed_value,
                        provenance=source("SoLieu", f"C{row}"),
                    )
                )
    if "KeHoach" in workbook.sheetnames:
        for row, cells in _rows(workbook["KeHoach"]):
            month, code, number = (list(cells) + [None, None, None])[:3]
            parsed_month, parsed_code, parsed_value = _date(month), _code(code), _decimal(number)
            if parsed_month is None or parsed_code is None or parsed_value is None:
                problems.append(f"KeHoach!A{row}:C{row}: dòng kế hoạch không hợp lệ")
                continue
            plans.append(
                PlanValue(
                    metric=parsed_code,
                    month=parsed_month.replace(day=1),
                    value=parsed_value,
                    provenance=source("KeHoach", f"C{row}"),
                )
            )
    if "SuaChua" in workbook.sheetnames:
        for row, cells in _rows(workbook["SuaChua"]):
            task_id, title, unit, due, percent, note = (list(cells) + [None] * 6)[:6]
            parsed_due, parsed_percent = _date(due), _decimal(percent)
            if not task_id or not title or parsed_due is None or parsed_percent is None:
                problems.append(f"SuaChua!A{row}:E{row}: dòng sửa chữa không hợp lệ")
                continue
            if not Decimal(0) <= parsed_percent <= Decimal(100):
                problems.append(f"SuaChua!E{row}: % hoàn thành phải từ 0 đến 100")
                continue
            repairs.append(
                RepairTask(
                    id=str(task_id).strip(),
                    title=str(title).strip(),
                    unit=str(unit or "").strip(),
                    due_date=parsed_due,
                    percent_done=parsed_percent,
                    note=str(note or "").strip(),
                    report_day=report_day,
                    provenance=source("SuaChua", f"A{row}"),
                )
            )
    keys = [(v.metric, v.period) for v in values]
    if len(keys) != len(set(keys)):
        problems.append("SoLieu: một chỉ tiêu xuất hiện hai lần trong cùng một ngày")
    if problems:
        raise ReportInvalid(problems)
    return ParsedReport(values=tuple(values), plans=tuple(plans), repairs=tuple(repairs))


def report_template() -> bytes:
    """An empty standardized workbook with headers and one example row per sheet."""
    workbook = Workbook()
    sheet = workbook.active
    if sheet is None:
        raise RuntimeError("Workbook has no sheet")
    sheet.title = "SoLieu"
    sheet.append(["Ngày", "Mã chỉ tiêu", "Giá trị"])
    sheet.append(["09/11/2026", "SAN_LUONG", 2183.0])
    plans = workbook.create_sheet("KeHoach")
    plans.append(["Tháng", "Mã chỉ tiêu", "Giá trị"])
    plans.append(["01/11/2026", "KH_SAN_LUONG", 72000])
    repairs = workbook.create_sheet("SuaChua")
    repairs.append(
        ["Mã", "Hạng mục", "Tổ máy/Thiết bị", "Hạn hoàn thành", "% hoàn thành", "Ghi chú"]
    )
    repairs.append(["SC-01", "Sửa chữa định kỳ tổ máy H2", "H2", "20/11/2026", 40, ""])
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
