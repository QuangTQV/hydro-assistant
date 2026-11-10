"""Builders for operations tests: a catalog and a standardized report workbook."""

import io
from collections.abc import Sequence
from datetime import date

from openpyxl import Workbook

from hydro.models.operations import MetricCatalog

CATALOG = MetricCatalog.model_validate(
    {
        "plant_name": "Thủy điện Thử",
        "plan_deviation_alert_percent": 10,
        "metrics": [
            {
                "code": "SAN_LUONG",
                "name": "Sản lượng điện",
                "unit": "MWh",
                "aggregation": "sum",
                "plan_code": "KH_SAN_LUONG",
                "contract_code": "QC_SAN_LUONG",
                "decimals": 1,
                "visible_to": ["lanh_dao", "truc_ca"],
            },
            {
                "code": "MUC_NUOC_HO",
                "name": "Mực nước hồ",
                "unit": "m",
                "aggregation": "last",
                "min_value": 200,
                "max_value": 245,
                "decimals": 2,
                "visible_to": ["lanh_dao", "truc_ca"],
            },
            {
                "code": "DOANH_THU",
                "name": "Doanh thu",
                "unit": "triệu đồng",
                "aggregation": "sum",
                "decimals": 0,
                "visible_to": ["lanh_dao"],
            },
        ],
    }
)


type Rows = Sequence[Sequence[object]]


def report_workbook(rows: Rows, plans: Rows = (), repairs: Rows = ()) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "SoLieu"
    sheet.append(["Ngày", "Mã chỉ tiêu", "Giá trị"])
    for row in rows:
        sheet.append(list(row))
    plan_sheet = workbook.create_sheet("KeHoach")
    plan_sheet.append(["Tháng", "Mã chỉ tiêu", "Giá trị"])
    for row in plans:
        plan_sheet.append(list(row))
    repair_sheet = workbook.create_sheet("SuaChua")
    repair_sheet.append(["Mã", "Hạng mục", "Tổ máy", "Hạn", "%", "Ghi chú"])
    for row in repairs:
        repair_sheet.append(list(row))
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


DAY = date(2026, 11, 10)
