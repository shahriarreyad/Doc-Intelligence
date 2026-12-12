#!/usr/bin/env python
"""Compare OCR preprocessing / page-segmentation variants on a DEVELOPMENT split.

Metrics per variant (no extraction involved):
  word_recall      order-independent share of label words found in the OCR text (SROIE: has transcriptions)
  total_in_ocr     share of samples whose labelled total amount appears in the OCR text
  items_in_ocr     share of CORD line-item amounts that appear in the OCR text
  mean_conf        mean Tesseract word confidence
  sec_per_image    OCR time

Usage:
    python scripts/ocr_experiment.py --dataset sroie --split train --limit 50
    python scripts/ocr_experiment.py --dataset cord --split validation --limit 50
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["DATABASE_URL"] = "sqlite://"
os.environ.setdefault("LOG_LEVEL", "WARNING")
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import cv2  # noqa: E402
from error_analysis import amounts_in  # noqa: E402
from PIL import Image  # noqa: E402

from app.extraction.normalization import to_decimal  # noqa: E402
from app.processors import ocr as O  # noqa: E402
from app.processors.image_processor import auto_orient as fix_orientation  # noqa: E402


def variant(name: str, img: Image.Image) -> tuple[str, float | None]:
    if name == "current":
        r = O.ocr_image(img)
        return r.text, r.confidence
    if name == "gray_psm6":
        g, _ = O.preprocess(img, binarize=False)
        t, c, _, _ = O._run_tesseract(g, psm=6)
        return t, c
    if name == "binar_psm4":
        g, _ = O.preprocess(img)
        t, c, _, _ = O._run_tesseract(g, psm=4)
        return t, c
    if name == "upscale2400":
        g = O.pil_to_gray(img)
        h, w = g.shape[:2]
        if max(h, w) < 2400:
            s = 2400 / max(h, w)
            g = cv2.resize(g, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
        g = cv2.adaptiveThreshold(cv2.fastNlMeansDenoising(g, h=7), 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15)
        t, c, _, _ = O._run_tesseract(g, psm=6)
        return t, c
    raise ValueError(name)


def words(s: str) -> Counter:
    return Counter(re.findall(r"[A-Za-z0-9]+", (s or "").upper()))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--split", required=True)
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--variants", default="current,gray_psm6,binar_psm4,upscale2400")
    args = ap.parse_args()
    files = sorted((ROOT / "data" / "ground_truth" / args.dataset / args.split).glob("*.json"))[: args.limit]
    out = {}
    for v in args.variants.split(","):
        rec, tot, items, items_n, confs, secs, totals_n = [0, 0], 0, 0, 0, [], 0.0, 0
        for gf in files:
            gt = json.loads(gf.read_text(encoding="utf-8"))
            img, _ = fix_orientation(Image.open(ROOT / gt["image"]))
            t0 = time.perf_counter()
            text, conf = variant(v, img)
            secs += time.perf_counter() - t0
            if conf is not None:
                confs.append(conf)
            if gt.get("ocr_text"):
                a, b = words(gt["ocr_text"]), words(text)
                rec = [rec[0] + sum((a & b).values()), rec[1] + sum(a.values())]
            amts = amounts_in(text)
            t = to_decimal(gt.get("fields", {}).get("total"))
            if t is not None:
                totals_n += 1
                tot += t.normalize() in amts
            for li in gt.get("line_items", []):
                d = to_decimal(li.get("amount"))
                if d is not None:
                    items_n += 1
                    items += d.normalize() in amts
        out[v] = {"word_recall": round(rec[0] / rec[1], 4) if rec[1] else None,
                  "total_in_ocr": round(tot / totals_n, 4) if totals_n else None,
                  "items_in_ocr": round(items / items_n, 4) if items_n else None,
                  "mean_conf": round(sum(confs) / len(confs), 2) if confs else None,
                  "sec_per_image": round(secs / len(files), 2)}
        print(v, out[v], flush=True)
    print(json.dumps({"dataset": args.dataset, "split": args.split, "samples": len(files), "variants": out}))


if __name__ == "__main__":
    main()
