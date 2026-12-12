"""Image documents (JPG, PNG, multi-frame TIFF) -> OCR text per frame."""
from __future__ import annotations

import io
import logging

from PIL import Image, ImageOps, ImageSequence, UnidentifiedImageError

from app.processors.base import PageResult, ProcessedDocument, ProcessingError
from app.processors.ocr import OcrUnavailableError, ocr_image

log = logging.getLogger(__name__)

MAX_PIXELS = 60_000_000  # guard against decompression bombs
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


def auto_orient(image: Image.Image) -> tuple[Image.Image, str | None]:
    """Apply EXIF orientation, then use Tesseract OSD to fix 90/180/270 rotations."""
    image = ImageOps.exif_transpose(image)
    try:
        import pytesseract

        from app.processors.ocr import _tesseract_cmd

        cmd = _tesseract_cmd()
        if not cmd:
            return image, None
        pytesseract.pytesseract.tesseract_cmd = cmd
        osd = pytesseract.image_to_osd(image.convert("L"), output_type=pytesseract.Output.DICT)
        angle = int(osd.get("rotate", 0))
        if angle and float(osd.get("orientation_conf", 0)) > 1.5:
            return image.rotate(-angle, expand=True), f"rotated {angle}deg (OSD)"
    except Exception as exc:  # OSD fails on sparse images; not fatal
        log.debug("OSD skipped: %s", exc)
    return image, None


def process_image(data: bytes) -> ProcessedDocument:
    try:
        img = Image.open(io.BytesIO(data))
        img.verify()  # detect truncated / corrupt files early
        img = Image.open(io.BytesIO(data))
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise ProcessingError(f"Corrupted or unreadable image: {exc}") from exc
    except Image.DecompressionBombError as exc:
        raise ProcessingError("Image is too large") from exc

    pages: list[PageResult] = []
    warnings: list[str] = []
    for i, frame in enumerate(ImageSequence.Iterator(img), start=1):
        try:
            frame = frame.convert("RGB")
            frame, rotation = auto_orient(frame)
            ocr = ocr_image(frame)
            meta = {"preprocessing": ocr.preprocessing, "size": list(frame.size),
                    "words": [w.as_dict() for w in ocr.words[:4000]]}
            if rotation:
                meta["orientation"] = rotation
            page = PageResult(i, ocr.text, f"ocr:{ocr.engine}", ocr_confidence=ocr.confidence, metadata=meta)
            if not ocr.text:
                page.error = "OCR produced no text"
        except OcrUnavailableError as exc:
            page = PageResult(i, "", "none", error=f"OCR unavailable: {exc}")
        except Exception as exc:
            log.warning("image frame %s failed: %s", i, exc)
            page = PageResult(i, "", "none", error=f"{type(exc).__name__}: {exc}")
        pages.append(page)
    if all(p.error for p in pages):
        warnings.append("No text could be extracted from the image")
    return ProcessedDocument(file_type="image", page_count=len(pages), pages=pages, is_scanned=True, warnings=warnings,
                             metadata={"format": img.format})
