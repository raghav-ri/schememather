"""PDF, HTML, and OCR text extractors for government scheme source documents."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from bs4 import BeautifulSoup
from pypdf import PdfReader

MIN_TEXT_CHARS_PER_PAGE = 30


@dataclass(slots=True)
class ExtractedPage:
    """Extracted and cleaned text from a single document page."""

    page_no: int
    text: str
    ocr_used: bool = False
    ocr_confidence: float | None = None


class OcrProvider(ABC):
    """Abstract OCR fallback interface for scanned PDF pages."""

    @abstractmethod
    def ocr_pdf_page(self, file_path: Path, page_index: int) -> tuple[str, float]:
        """Extract (text, confidence in [0, 1]) from a 0-based PDF page index."""


class TesseractOcrProvider(OcrProvider):
    """Optional pytesseract + pdf2image OCR provider."""

    def ocr_pdf_page(self, file_path: Path, page_index: int) -> tuple[str, float]:
        try:
            import pytesseract  # type: ignore[import-not-found]
            from pdf2image import convert_from_path  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("OCR libraries pytesseract/pdf2image are not installed") from exc

        images = convert_from_path(
            str(file_path),
            first_page=page_index + 1,
            last_page=page_index + 1,
        )
        if not images:
            return "", 0.0
        data = pytesseract.image_to_data(images[0], output_type=pytesseract.Output.DICT)
        words: list[str] = []
        confs: list[float] = []
        for word, conf in zip(data.get("text", []), data.get("conf", []), strict=False):
            cleaned = str(word).strip()
            if cleaned:
                words.append(cleaned)
            try:
                c_val = float(conf)
                if c_val >= 0:
                    confs.append(c_val / 100.0)
            except (TypeError, ValueError):
                continue
        avg_conf = sum(confs) / len(confs) if confs else 0.0
        return " ".join(words), round(avg_conf, 4)


def clean_text(raw: str) -> str:
    """Normalize whitespace and strip null/control bytes while preserving multilingual Unicode."""
    text = raw.replace("\x00", " ")
    text = re.sub(r"[\r\t\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r" {2,}", " ", text)
    return text.strip()


def extract_pdf_pages(
    file_path: Path,
    ocr_provider: OcrProvider | None = None,
) -> tuple[list[ExtractedPage], float | None]:
    """Extract text per PDF page, falling back to OCR when a page has sparse text."""
    reader = PdfReader(str(file_path))
    pages: list[ExtractedPage] = []
    ocr_confidences: list[float] = []

    for idx, page in enumerate(reader.pages):
        raw_text = page.extract_text() or ""
        cleaned = clean_text(raw_text)
        ocr_used = False
        page_conf: float | None = None

        if len(cleaned) < MIN_TEXT_CHARS_PER_PAGE and ocr_provider is not None:
            ocr_text, conf = ocr_provider.ocr_pdf_page(file_path, idx)
            ocr_cleaned = clean_text(ocr_text)
            if ocr_cleaned:
                cleaned = ocr_cleaned
            ocr_used = True
            page_conf = conf
            ocr_confidences.append(conf)
        elif len(cleaned) < MIN_TEXT_CHARS_PER_PAGE and ocr_provider is None:
            # Sparse text without available OCR indicates scanned PDF -> flag low OCR confidence
            ocr_confidences.append(0.0)

        if cleaned:
            pages.append(
                ExtractedPage(
                    page_no=idx + 1,
                    text=cleaned,
                    ocr_used=ocr_used,
                    ocr_confidence=page_conf,
                )
            )

    overall_ocr_conf = (
        round(sum(ocr_confidences) / len(ocr_confidences), 4) if ocr_confidences else None
    )
    return pages, overall_ocr_conf


def extract_html_text(html_content: str) -> list[ExtractedPage]:
    """Extract clean main text from an HTML page, stripping navigation and scripts."""
    soup = BeautifulSoup(html_content, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header"]):
        tag.decompose()
    raw = soup.get_text(separator="\n")
    cleaned = clean_text(raw)
    if not cleaned:
        return []
    return [ExtractedPage(page_no=1, text=cleaned, ocr_used=False, ocr_confidence=None)]
