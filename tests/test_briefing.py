from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from hydro.adapters.excel_reports import ReportInvalid, parse_report
from hydro.models.operations import Briefing, MetricValue, ParsedReport, Provenance
from hydro.services.briefing import (
    briefing_text,
    build_briefing,
    format_number,
    reconcile,
    unsupported_numbers,
    visible_briefing,
    with_commentary,
)
from tests.operations_data import CATALOG, DAY, report_workbook

KNOWN = {"SAN_LUONG", "MUC_NUOC_HO", "DOANH_THU", "KH_SAN_LUONG", "QC_SAN_LUONG"}
SHA = "d" * 64


def _parsed() -> ParsedReport:
    rows = [(date(2026, 11, d), "SAN_LUONG", 1000 + d) for d in range(1, 11)]
    rows += [(DAY, "MUC_NUOC_HO", 246.5), ("09/11/2026", "MUC_NUOC_HO", "244,8")]
    plans = [(date(2026, 11, 1), "KH_SAN_LUONG", 60000), (date(2026, 11, 1), "QC_SAN_LUONG", 55000)]
    repairs = [
        ("SC-01", "Đại tu tổ máy H1", "H1", date(2026, 11, 5), 80, ""),
        ("SC-02", "Thay gioăng van", "Cửa nhận nước", date(2026, 12, 1), 30, ""),
    ]
    return parse_report(report_workbook(rows, plans, repairs), "bc.xlsx", SHA, KNOWN, DAY)


def _briefing() -> Briefing:
    parsed = _parsed()
    return build_briefing(
        CATALOG,
        DAY,
        parsed.values,
        parsed.plans,
        parsed.repairs,
        datetime(2026, 11, 11, tzinfo=UTC),
    )


def test_vietnamese_number_format() -> None:
    assert format_number(Decimal("12345.678"), 1) == "12.345,7"
    assert format_number(Decimal("0.05"), 1) == "0,1"


def test_report_values_keep_their_source_cell() -> None:
    parsed = _parsed()
    first = parsed.values[0]
    assert first.provenance.source_location == "SoLieu!C2"
    assert first.provenance.source_sha256 == SHA


def test_invalid_cells_reject_the_whole_file_with_locations() -> None:
    data = report_workbook([(DAY, "SAN_LUONG", "abc"), ("ngày sai", "KHONG_CO", 1)])
    with pytest.raises(ReportInvalid) as error:
        parse_report(data, "bc.xlsx", SHA, KNOWN, DAY)
    assert "SoLieu!C2: giá trị không phải số" in error.value.problems
    assert "SoLieu!A3: ngày không hợp lệ" in error.value.problems
    assert "SoLieu!B3: mã chỉ tiêu không có trong danh mục" in error.value.problems


def test_month_to_date_plan_progress_and_contract() -> None:
    card = next(c for c in _briefing().cards if c.code == "SAN_LUONG")
    assert card.day_value == Decimal(1010)
    assert card.month_to_date == Decimal(10055)
    assert card.plan_percent == Decimal("16.8")
    assert card.expected_percent == Decimal("33.3")
    assert card.contract_month == Decimal(55000)
    assert len(card.sources) == 12  # ten daily cells + plan + contract


def test_anomaly_rules() -> None:
    kinds = {(a.kind, a.subject) for a in _briefing().anomalies}
    assert ("threshold", "MUC_NUOC_HO") in kinds
    assert ("plan_deviation", "SAN_LUONG") in kinds
    assert ("missing", "DOANH_THU") in kinds
    assert ("repair_overdue", "SC-01") in kinds
    assert ("repair_overdue", "SC-02") not in kinds


def test_visibility_hides_revenue_from_operators() -> None:
    shown = visible_briefing(_briefing(), CATALOG, frozenset({"truc_ca"}))
    assert {c.code for c in shown.cards} == {"SAN_LUONG", "MUC_NUOC_HO"}
    assert all(a.subject != "DOANH_THU" for a in shown.anomalies)


def test_commentary_with_an_invented_number_is_dropped() -> None:
    briefing = _briefing()
    good = with_commentary(briefing, "Sản lượng lũy kế 10.055,0 MWh, đạt 16,8% kế hoạch tháng.")
    assert good.commentary and "AI" in good.commentary_note
    assert unsupported_numbers("Tổ máy H1 đạt 99,9% công suất", briefing) == ["99,9"]
    # Same value written without trailing decimals is accepted; another value is not.
    assert unsupported_numbers("lũy kế 10.055 MWh", briefing) == []
    assert unsupported_numbers("lũy kế 10.056 MWh", briefing) == ["10.056"]
    bad = with_commentary(briefing, "Sản lượng đạt 99,9% kế hoạch.")
    assert bad.commentary == "" and "bị loại" in bad.commentary_note


def test_briefing_text_lists_figures_anomalies_and_repairs() -> None:
    text = briefing_text(_briefing())
    assert "NGÀY 10/11/2026" in text
    assert "Sản lượng điện: 1.010,0 MWh; lũy kế tháng 10.055,0 MWh (16,8% kế hoạch tháng)" in text
    assert "Thay gioăng van (Cửa nhận nước): 30%, hạn 01/12/2026" in text


def test_reconciliation_flags_deviation_of_one_percent_or_more() -> None:
    source = Provenance(source_file="f", source_sha256=SHA, source_location="A1")
    system = [MetricValue(metric="SAN_LUONG", period=DAY, value=Decimal(1010), provenance=source)]
    manual = [
        MetricValue(metric="SAN_LUONG", period=DAY, value=Decimal(1000), provenance=source),
        MetricValue(
            metric="SAN_LUONG", period=date(2026, 11, 9), value=Decimal(5), provenance=source
        ),
    ]
    rows = reconcile(system, manual, Decimal(1))
    assert rows[0]["ok"] == "False"  # 9 Nov: missing in the system
    assert rows[0]["system"] == ""
    assert rows[1]["deviation_percent"] == "1.000"
    assert rows[1]["ok"] == "False"
