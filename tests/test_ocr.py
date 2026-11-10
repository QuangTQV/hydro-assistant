import shutil

import pytest

from hydro.adapters.ocr import TesseractOcr
from hydro.config import Settings
from tests.factories import minimal_pdf


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")
def test_rendered_page_is_recognized() -> None:
    ocr = TesseractOcr(Settings.model_validate({"ocr_languages": "eng", "ocr_workers": 1}))
    [page] = ocr.read_pages(minimal_pdf(["Turbine guide bearing"], [("1", 1)]), [1])
    assert page.source == "ocr"
    assert "bearing" in page.text.lower()
