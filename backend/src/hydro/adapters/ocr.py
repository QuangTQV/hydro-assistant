"""OCR of pages without a text layer, using a locally installed Tesseract (vie+eng).

Runs inside the deployment: scanned pages are not sent to any external service.
"""

import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pypdfium2 as pdfium

from hydro.config import Settings
from hydro.models.documents import PageText


class OcrUnavailable(RuntimeError):
    """The OCR engine is not installed or failed on a page."""


class TesseractOcr:
    def __init__(self, settings: Settings) -> None:
        command = shutil.which(settings.ocr_command)
        if command is None:
            raise OcrUnavailable(f"OCR command not found: {settings.ocr_command}")
        self._command = command
        self._languages = settings.ocr_languages
        self._dpi = settings.ocr_dpi
        self._segmentation = str(settings.ocr_page_segmentation)
        self._workers = settings.ocr_workers
        self._timeout = settings.ocr_timeout_seconds

    def read_pages(self, pdf: bytes, page_numbers: Sequence[int]) -> list[PageText]:
        if not page_numbers:
            return []
        with tempfile.TemporaryDirectory() as work:
            images = self._render(pdf, page_numbers, Path(work))
            with ThreadPoolExecutor(max_workers=self._workers) as pool:
                texts = list(pool.map(self._recognize, images))
        return [
            PageText(number=number, text=text, source="ocr")
            for number, text in zip(page_numbers, texts, strict=True)
        ]

    def _render(self, pdf: bytes, page_numbers: Sequence[int], work: Path) -> list[Path]:
        document = pdfium.PdfDocument(pdf)
        try:
            paths: list[Path] = []
            for number in page_numbers:
                page = document[number - 1]
                # pypdfium2 annotates scale as int but renders fractional scales correctly.
                scale: float = self._dpi / 72
                bitmap = page.render(scale=scale, grayscale=True)  # pyright: ignore[reportArgumentType]
                path = work / f"page-{number}.png"
                bitmap.to_pil().save(path)
                bitmap.close()
                page.close()
                paths.append(path)
            return paths
        finally:
            document.close()

    def _recognize(self, image: Path) -> str:
        try:
            result = subprocess.run(
                [
                    self._command,
                    str(image),
                    "stdout",
                    "-l",
                    self._languages,
                    "--psm",
                    self._segmentation,
                ],
                capture_output=True,
                text=True,
                timeout=self._timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise OcrUnavailable(f"OCR timed out on {image.name}") from exc
        if result.returncode != 0:
            tail = (result.stderr.strip().splitlines() or [""])[-1][:200]
            raise OcrUnavailable(f"OCR failed on {image.name}: {tail}")
        return result.stdout
