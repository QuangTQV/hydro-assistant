"""Briefing exports: Excel with a source sheet, and PDF with a Vietnamese TrueType font."""

import io
import textwrap
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from hydro.models.operations import Briefing
from hydro.services.briefing import briefing_text, format_number, sources_of


class ExportUnavailable(RuntimeError):
    """The export needs configuration that is missing (e.g. the PDF font)."""


def _shown(value: Decimal | None, decimals: int) -> str:
    return format_number(value, decimals) if value is not None else ""


def briefing_xlsx(briefing: Briefing) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    if sheet is None:
        raise ExportUnavailable("Workbook has no sheet")
    sheet.title = "BanTin"
    sheet.append([f"Bản tin điều hành {briefing.plant_name}", f"{briefing.day:%d/%m/%Y}"])
    sheet.append(["Chỉ tiêu", "Đơn vị", "Trong ngày", "Lũy kế tháng", "Kế hoạch tháng", "% KH"])
    for card in briefing.cards:
        sheet.append(
            [
                card.name,
                card.unit,
                _shown(card.day_value, card.decimals),
                _shown(card.month_to_date, card.decimals),
                _shown(card.plan_month, card.decimals),
                _shown(card.plan_percent, 1),
            ]
        )
    sheet.append([])
    sheet.append(["Cần chú ý"])
    for anomaly in briefing.anomalies:
        sheet.append([anomaly.message])
    sources = workbook.create_sheet("NguonSoLieu")
    sources.append(["Tệp nguồn", "SHA-256", "Vị trí"])
    for source in sources_of(briefing):
        sources.append([source.source_file, source.source_sha256, source.source_location])
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def briefing_pdf(briefing: Briefing, font_path: Path | None) -> bytes:
    if font_path is None or not font_path.exists():
        raise ExportUnavailable("Chưa cấu hình phông chữ tiếng Việt cho PDF (HYDRO_PDF_FONT_PATH)")
    font = "HydroVietnamese"
    if font not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(font, str(font_path)))
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    y = height - 20 * mm
    for line in briefing_text(briefing).splitlines():
        for part in textwrap.wrap(line, 95, break_long_words=False) or [""]:
            if y < 20 * mm:
                page.showPage()
                y = height - 20 * mm
            page.setFont(font, 10)
            page.drawString(18 * mm, y, part)
            y -= 5.5 * mm
    page.showPage()
    page.save()
    return buffer.getvalue()
