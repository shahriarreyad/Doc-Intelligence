"""PDF processing: digital text, scanned-page detection, OCR fallback, tables.

Pages are processed one at a time from an open PyMuPDF handle, so memory use
is bounded by a single rendered page regardless of document length. Every
page is isolated: an exception on page 517 records an error for that page and
processing continues.
"""
from __future__ import annotations

import io
import logging
from collections.abc import Callable, Iterator

import fitz  # PyMuPDF
from PIL import Image

from app.core.config import get_settings
from app.processors.base import PageResult, ProcessedDocument, ProcessingError
from app.processors.ocr import OcrUnavailableError, ocr_image

log = logging.getLogger(__name__)
logging.getLogger("pdfminer").setLevel(logging.ERROR)

PageCallback = Callable[[PageResult, int], None]  # (page, total_pages)


def open_pdf(data: bytes) -> fitz.Document:
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ProcessingError(f"Corrupted or unreadable PDF: {exc}") from exc
    if doc.needs_pass:
        doc.close()
        raise ProcessingError("PDF is password protected")
    if doc.page_count == 0:
        doc.close()
        raise ProcessingError("PDF has no pages")
    return doc


def page_needs_ocr(page: fitz.Page, text: str) -> bool:
    """A page is treated as scanned when it has (almost) no text layer but has image content."""
    s = get_settings()
    if len(text.strip()) >= s.scanned_page_min_chars:
        return False
    images = page.get_images(full=False)
    if images:
        return True
    # vector-only page with no text: still try OCR (outlined fonts)
    return len(page.get_drawings()) > 20


def render_page(page: fitz.Page, dpi: int) -> Image.Image:
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False)
    return Image.open(io.BytesIO(pix.tobytes("png")))


def extract_tables(data: bytes, max_pages: int) -> dict[int, list[list[list[str]]]]:
    """Best-effort table extraction with pdfplumber for the first ``max_pages`` pages."""
    import pdfplumber

    tables: dict[int, list[list[list[str]]]] = {}
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for i, page in enumerate(pdf.pages[:max_pages], start=1):
                try:
                    found = page.extract_tables()
                except Exception as exc:  # pdfminer edge cases
                    log.debug("table extraction failed on page %s: %s", i, exc)
                    continue
                cleaned = [[[(c or "").strip() for c in row] for row in t if row] for t in found if t]
                if cleaned:
                    tables[i] = cleaned
    except Exception as exc:
        log.info("pdfplumber could not open document: %s", exc)
    return tables


MAX_WORDS_PER_PAGE = 4000


def digital_words(page: fitz.Page) -> list[dict]:
    """Word boxes of a digital page, normalised to 0..1 of the page (same format as OCR words)."""
    w, h = page.rect.width or 1, page.rect.height or 1
    out = []
    for x0, y0, x1, y1, text, block, line, _ in page.get_text("words", sort=True)[:MAX_WORDS_PER_PAGE]:
        out.append({"t": text, "c": None, "b": [round(x0 / w, 4), round(y0 / h, 4), round(x1 / w, 4), round(y1 / h, 4)],
                    "l": block * 1000 + line})
    return out


def iter_pdf_pages(
    data: bytes,
    *,
    start_page: int = 1,
    force_ocr: bool = False,
    tables: dict[int, list[list[list[str]]]] | None = None,
) -> Iterator[tuple[PageResult, int]]:
    """Yield ``(PageResult, total_pages)`` one page at a time starting at ``start_page``."""
    s = get_settings()
    doc = open_pdf(data)
    try:
        total = min(doc.page_count, s.max_pages_per_document)
        for index in range(start_page - 1, total):
            number = index + 1
            try:
                page = doc.load_page(index)
                text = page.get_text("text", sort=True) or ""
                if force_ocr or page_needs_ocr(page, text):
                    image = render_page(page, s.ocr_dpi)
                    try:
                        ocr = ocr_image(image)
                        result = PageResult(
                            number,
                            ocr.text,
                            f"ocr:{ocr.engine}",
                            ocr_confidence=ocr.confidence,
                            metadata={"preprocessing": ocr.preprocessing, "digital_chars": len(text.strip())},
                        )
                        if number <= s.evidence_word_pages:
                            result.metadata["words"] = [w.as_dict() for w in ocr.words[:MAX_WORDS_PER_PAGE]]
                        if not ocr.text:
                            result.error = "OCR produced no text"
                    except OcrUnavailableError as exc:
                        result = PageResult(number, text.strip(), "digital", error=f"OCR unavailable: {exc}")
                    finally:
                        image.close()
                else:
                    result = PageResult(number, text.strip(), "digital")
                    if number <= s.evidence_word_pages:
                        result.metadata["words"] = digital_words(page)
                if tables and number in tables:
                    result.tables = tables[number]
            except Exception as exc:  # isolate page failures
                log.warning("page %s failed: %s", number, exc)
                result = PageResult(number, "", "none", error=f"{type(exc).__name__}: {exc}")
            yield result, total
    finally:
        doc.close()


def process_pdf(
    data: bytes, *, on_page: PageCallback | None = None, start_page: int = 1, force_ocr: bool = False
) -> ProcessedDocument:
    s = get_settings()
    doc = open_pdf(data)
    page_count = doc.page_count
    metadata = {k: v for k, v in (doc.metadata or {}).items() if v}
    doc.close()

    tables = extract_tables(data, s.pdf_table_extraction_max_pages)
    pages: list[PageResult] = []
    warnings: list[str] = []
    if page_count > s.max_pages_per_document:
        warnings.append(f"Only the first {s.max_pages_per_document} of {page_count} pages were processed")
    for page, total in iter_pdf_pages(data, start_page=start_page, force_ocr=force_ocr, tables=tables):
        pages.append(page)
        if on_page:
            on_page(page, total)
    ocr_pages = sum(1 for p in pages if p.source.startswith("ocr"))
    failed = [p.page_number for p in pages if p.error]
    if failed:
        warnings.append(f"{len(failed)} page(s) had errors: {failed[:20]}")
    return ProcessedDocument(
        file_type="pdf",
        page_count=page_count,
        pages=pages,
        is_scanned=ocr_pages > 0 and ocr_pages >= len(pages) / 2,
        warnings=warnings,
        metadata={"pdf_metadata": metadata, "ocr_pages": ocr_pages, "tables_found": sum(len(t) for t in tables.values())},
    )
