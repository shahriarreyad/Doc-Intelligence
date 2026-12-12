"""OCR abstraction with image preprocessing and engine fallback.

Engines
-------
* ``tesseract`` (default, lightweight; needs the tesseract binary)
* ``paddle``    (optional; only used when ``paddleocr`` is importable)

The pipeline never silently drops low-confidence output: the text and the
mean word confidence are both returned so callers can flag the page.
"""
from __future__ import annotations

import logging
import os
import shutil
from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image

from app.core.config import get_settings

log = logging.getLogger(__name__)


@dataclass
class OcrResult:
    text: str
    confidence: float | None  # mean word confidence 0-100
    engine: str
    word_count: int
    preprocessing: list[str]


class OcrUnavailableError(RuntimeError):
    pass


# --------------------------------------------------------------------------- preprocessing
def pil_to_gray(image: Image.Image) -> np.ndarray:
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    arr = np.array(image)
    if arr.ndim == 3:
        arr = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    return arr


def estimate_skew(gray: np.ndarray) -> float:
    """Estimate text skew angle in degrees using the min-area rectangle of ink pixels."""
    inverted = cv2.bitwise_not(gray)
    _, thresh = cv2.threshold(inverted, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    coords = np.column_stack(np.where(thresh > 0))
    if coords.shape[0] < 50:
        return 0.0
    angle = cv2.minAreaRect(coords.astype(np.float32))[-1]
    # OpenCV >= 4.5 returns angles in (0, 90]
    if angle > 45:
        angle = angle - 90
    return float(-angle) if abs(angle) < 45 else 0.0


def rotate(gray: np.ndarray, angle: float) -> np.ndarray:
    h, w = gray.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(gray, matrix, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def preprocess(image: Image.Image, *, deskew: bool = True, binarize: bool = True) -> tuple[np.ndarray, list[str]]:
    """Grayscale -> upscale small images -> denoise -> contrast -> deskew -> adaptive threshold."""
    steps: list[str] = ["grayscale"]
    gray = pil_to_gray(image)
    h, w = gray.shape[:2]
    if max(h, w) < 1200:
        scale = 1600 / max(h, w)
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        steps.append(f"upscale x{scale:.2f}")
    if gray.size <= 2_500_000:
        gray = cv2.fastNlMeansDenoising(gray, h=7)
        steps.append("denoise-nlmeans")
    else:  # large page renders: a median blur is ~50x cheaper
        gray = cv2.medianBlur(gray, 3)
        steps.append("denoise-median")
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    gray = clahe.apply(gray)
    steps.append("clahe-contrast")
    if deskew:
        angle = estimate_skew(gray)
        if 0.3 < abs(angle) < 15:
            gray = rotate(gray, angle)
            steps.append(f"deskew {angle:.2f}deg")
    if binarize:
        gray = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15)
        steps.append("adaptive-threshold")
    return gray, steps


def normalize_ocr_text(text: str) -> str:
    lines = [" ".join(line.split()) for line in text.replace("\r", "").split("\n")]
    out: list[str] = []
    for line in lines:
        if line or (out and out[-1]):
            out.append(line)
    return "\n".join(out).strip()


# --------------------------------------------------------------------------- engines
@lru_cache
def _tesseract_cmd() -> str | None:
    s = get_settings()
    candidates = [s.tesseract_cmd, shutil.which("tesseract"), r"C:\Program Files\Tesseract-OCR\tesseract.exe"]
    for c in candidates:
        if c and (os.path.isfile(c) or shutil.which(c)):
            return c
    return None


def tesseract_available() -> bool:
    return _tesseract_cmd() is not None


def paddle_available() -> bool:
    try:
        import importlib.util

        return importlib.util.find_spec("paddleocr") is not None
    except Exception:
        return False


def _run_tesseract(img: np.ndarray, psm: int = 6) -> tuple[str, float | None, int]:
    import pytesseract

    cmd = _tesseract_cmd()
    if not cmd:
        raise OcrUnavailableError("tesseract binary not found (set TESSERACT_CMD)")
    pytesseract.pytesseract.tesseract_cmd = cmd
    lang = get_settings().tesseract_lang
    config = f"--oem 1 --psm {psm}"
    data = pytesseract.image_to_data(img, lang=lang, config=config, output_type=pytesseract.Output.DICT)
    confs = [float(c) for c, t in zip(data["conf"], data["text"], strict=False) if str(t).strip() and float(c) >= 0]
    # rebuild text keeping line structure
    lines: dict[tuple[int, int, int], list[str]] = {}
    for i, word in enumerate(data["text"]):
        if not str(word).strip():
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append(str(word))
    text = "\n".join(" ".join(ws) for _, ws in sorted(lines.items()))
    mean_conf = round(sum(confs) / len(confs), 2) if confs else None
    return text, mean_conf, len(confs)


def _run_paddle(img: np.ndarray) -> tuple[str, float | None, int]:  # pragma: no cover - optional dependency
    try:
        from paddleocr import PaddleOCR
    except ImportError as exc:
        raise OcrUnavailableError("paddleocr is not installed") from exc
    engine = _paddle_engine(PaddleOCR)
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    result = engine.ocr(img, cls=True) or []
    lines, confs = [], []
    for page in result:
        for item in page or []:
            text, conf = item[1]
            lines.append(text)
            confs.append(conf * 100)
    return "\n".join(lines), (round(sum(confs) / len(confs), 2) if confs else None), len(lines)


@lru_cache
def _paddle_engine(cls):  # pragma: no cover - optional dependency
    return cls(use_angle_cls=True, lang="en", show_log=False)


def ocr_image(image: Image.Image, engine: str | None = None) -> OcrResult:
    """Run OCR with the configured primary engine and fall back on failure or empty output."""
    s = get_settings()
    chain = [engine or s.ocr_primary_engine] + [e for e in s.ocr_fallback_list if e != (engine or s.ocr_primary_engine)]
    processed, steps = preprocess(image)
    errors: list[str] = []
    best: OcrResult | None = None
    for name in chain:
        try:
            if name == "tesseract":
                text, conf, words = _run_tesseract(processed)
                # Binarisation can hurt clean digital renders: retry on the plain grayscale image
                if conf is not None and conf < s.ocr_min_confidence:
                    gray, gsteps = preprocess(image, binarize=False)
                    t2, c2, w2 = _run_tesseract(gray)
                    if c2 is not None and c2 > conf:
                        text, conf, words, steps = t2, c2, w2, gsteps
            elif name == "paddle":
                if not paddle_available():
                    raise OcrUnavailableError("paddleocr is not installed")
                text, conf, words = _run_paddle(processed)
            else:
                raise OcrUnavailableError(f"unknown OCR engine '{name}'")
        except OcrUnavailableError as exc:
            errors.append(f"{name}: {exc}")
            continue
        except Exception as exc:  # engine crashed on this image
            log.warning("OCR engine %s failed: %s", name, exc)
            errors.append(f"{name}: {type(exc).__name__}: {exc}")
            continue
        result = OcrResult(normalize_ocr_text(text), conf, name, words, steps)
        if best is None or (result.confidence or 0) > (best.confidence or 0):
            best = result
        if result.text and (conf or 0) >= s.ocr_min_confidence:
            return result
    if best is not None:
        return best
    raise OcrUnavailableError("; ".join(errors) or "no OCR engine available")
