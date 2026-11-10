import io
import shutil

import pytest
from PIL import Image

from hydro.adapters.conversion import ConversionFailed, to_pdf
from hydro.adapters.pdf import read_pdf
from hydro.config import Settings

SETTINGS = Settings()


def _tiff(pages: int) -> bytes:
    frames = [Image.new("RGB", (200, 100), (255, 255, 255)) for _ in range(pages)]
    buffer = io.BytesIO()
    frames[0].save(buffer, "TIFF", save_all=True, append_images=frames[1:])
    return buffer.getvalue()


def test_multi_page_scan_becomes_one_pdf_page_per_frame() -> None:
    pdf = to_pdf(_tiff(3), "ban-ve.tiff", SETTINGS)
    content = read_pdf(pdf)
    assert len(content.pages) == 3
    assert all(not page.text.strip() for page in content.pages)  # OCR happens at ingestion


def test_pdf_is_passed_through_and_unknown_types_are_refused() -> None:
    assert to_pdf(b"%PDF-1.4 ...", "a.PDF", SETTINGS) == b"%PDF-1.4 ..."
    with pytest.raises(ConversionFailed):
        to_pdf(b"x", "virus.exe", SETTINGS)
    with pytest.raises(ConversionFailed):
        to_pdf(b"not an image", "scan.png", SETTINGS)


def test_office_conversion_without_libreoffice_reports_clearly() -> None:
    settings = Settings.model_validate({"office_convert_command": "no-such-soffice"})
    with pytest.raises(ConversionFailed, match="LibreOffice"):
        to_pdf(b"PK", "quy-che.docx", settings)


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice is not installed")
def test_docx_converts_with_libreoffice() -> None:
    from docx import Document

    document = Document()
    document.add_heading("Điều 1. Phạm vi", level=1)
    document.add_paragraph("Quy chế áp dụng cho người lao động.")
    buffer = io.BytesIO()
    document.save(buffer)
    content = read_pdf(to_pdf(buffer.getvalue(), "quy-che.docx", SETTINGS))
    assert "Phạm vi" in content.pages[0].text


def test_workbook_is_made_printable_without_cut_cells() -> None:
    from openpyxl import Workbook, load_workbook

    from hydro.adapters.conversion import printable_workbook

    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(["Thiết bị", "Ngưỡng"])
    sheet.append(["Bạc hướng tổ máy H1 – cảnh báo nhiệt độ cao", "70 °C"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    fixed = load_workbook(io.BytesIO(printable_workbook(buffer.getvalue()))).active
    assert fixed is not None
    assert fixed.column_dimensions["A"].width >= 40
    assert fixed["A2"].alignment.wrap_text
    assert fixed.page_setup.fitToWidth == 1
