"""Conversion of uploads to PDF so every document has real pages to cite and display.

Office files go through LibreOffice (headless, local); images become one PDF page each and are
read by OCR during ingestion.
"""

import io
import shutil
import subprocess
import tempfile
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.cell.cell import Cell
from openpyxl.styles import Alignment
from openpyxl.worksheet.properties import PageSetupProperties
from PIL import Image, ImageSequence, UnidentifiedImageError

from hydro.config import Settings

OFFICE_SUFFIXES = frozenset({".docx", ".doc", ".xlsx", ".xls", ".odt", ".ods"})
IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".tif", ".tiff"})
PDF_SUFFIX = ".pdf"
SUPPORTED_SUFFIXES = OFFICE_SUFFIXES | IMAGE_SUFFIXES | {PDF_SUFFIX}


class ConversionFailed(ValueError):
    """The file type is not supported or the conversion did not produce a PDF."""


def suffix_of(filename: str) -> str:
    return Path(filename).suffix.lower()


def images_to_pdf(data: bytes) -> bytes:
    try:
        image = Image.open(io.BytesIO(data))
        pages = [frame.convert("RGB") for frame in ImageSequence.Iterator(image)]
    except (UnidentifiedImageError, OSError) as exc:
        raise ConversionFailed("Ảnh không đọc được") from exc
    if not pages:
        raise ConversionFailed("Ảnh không có trang nào")
    buffer = io.BytesIO()
    pages[0].save(buffer, "PDF", save_all=True, append_images=pages[1:], resolution=300)
    return buffer.getvalue()


MAX_COLUMN_WIDTH = 60


def printable_workbook(data: bytes) -> bytes:
    """Widen columns to their content and wrap every cell, so the PDF shows whole cell texts
    (LibreOffice prints only the part of a cell that fits its column)."""
    try:
        workbook = load_workbook(io.BytesIO(data))
    except (OSError, ValueError, KeyError) as exc:
        raise ConversionFailed("Tệp Excel không đọc được") from exc
    for sheet in workbook.worksheets:
        widths: dict[str, int] = {}
        for row in sheet.iter_rows():
            for cell in row:
                if cell.value is None or not isinstance(cell, Cell):
                    continue
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                longest = max(len(line) for line in str(cell.value).splitlines() or [""])
                widths[cell.column_letter] = max(widths.get(cell.column_letter, 0), longest)
        for letter, width in widths.items():
            sheet.column_dimensions[letter].width = min(MAX_COLUMN_WIDTH, width + 2)
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
        sheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def office_to_pdf(data: bytes, suffix: str, settings: Settings) -> bytes:
    command = shutil.which(settings.office_convert_command)
    if command is None:
        raise ConversionFailed("Chưa cài LibreOffice để chuyển tài liệu Office sang PDF")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        source = root / f"input{suffix}"
        source.write_bytes(data)
        try:
            result = subprocess.run(
                [
                    command,
                    f"-env:UserInstallation=file://{root / 'profile'}",
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(root / "out"),
                    str(source),
                ],
                capture_output=True,
                timeout=settings.office_convert_timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ConversionFailed("Chuyển tài liệu sang PDF quá thời gian") from exc
        output = root / "out" / "input.pdf"
        if result.returncode != 0 or not output.exists():
            raise ConversionFailed("Không chuyển được tài liệu sang PDF")
        return output.read_bytes()


def to_pdf(data: bytes, filename: str, settings: Settings) -> bytes:
    suffix = suffix_of(filename)
    if suffix == PDF_SUFFIX:
        return data
    if suffix in IMAGE_SUFFIXES:
        return images_to_pdf(data)
    if suffix == ".xlsx":
        return office_to_pdf(printable_workbook(data), suffix, settings)
    if suffix in OFFICE_SUFFIXES:
        return office_to_pdf(data, suffix, settings)
    raise ConversionFailed("Định dạng chưa hỗ trợ (PDF, DOCX, XLSX, ảnh)")
