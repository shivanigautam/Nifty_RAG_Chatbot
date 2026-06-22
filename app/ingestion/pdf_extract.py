"""Download a PDF and extract text. Uses pdfplumber for native text; if a page
yields almost nothing (scanned/image PDF), it falls back to Tesseract OCR."""
import hashlib
import logging
import os

import pdfplumber

from app.config import settings
from app.scrapers.nse_session import nse

logger = logging.getLogger(__name__)

_MIN_CHARS_PER_PAGE = 30  # below this we assume the page is an image and OCR it


def download_pdf(url: str) -> str:
    """Save the PDF locally (reports are stored locally per the spec) and return its path."""
    os.makedirs(settings.pdf_dir, exist_ok=True)
    name = hashlib.sha1(url.encode()).hexdigest()[:16] + ".pdf"
    path = os.path.join(settings.pdf_dir, name)
    if not os.path.exists(path):
        with open(path, "wb") as fh:
            fh.write(nse.get_bytes(url))
    return path


def _ocr_page(page) -> str:
    """Rasterize a single pdfplumber page and OCR it. Imported lazily so the
    base pipeline runs even without Tesseract installed."""
    import pytesseract  # noqa: PLC0415

    image = page.to_image(resolution=200).original
    return pytesseract.image_to_string(image)


def extract_text(path: str) -> str:
    """Return all text from the PDF, OCR-ing any page that has little/no native text."""
    parts: list[str] = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages):
            text = page.extract_text() or ""
            if len(text.strip()) < _MIN_CHARS_PER_PAGE:
                try:
                    text = _ocr_page(page)
                    logger.info("OCR used on page %d of %s", i + 1, os.path.basename(path))
                except Exception as exc:  # noqa: BLE001
                    logger.warning("OCR unavailable/failed on page %d: %s", i + 1, exc)
            if text.strip():
                parts.append(text)
    full = "\n\n".join(parts)
    logger.info("Extracted %d chars from %s", len(full), os.path.basename(path))
    return full
