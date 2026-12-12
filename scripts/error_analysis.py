#!/usr/bin/env python
"""Per-sample error analysis for the public receipt datasets.

For every sample it runs the real pipeline (OCR + classification + extraction),
then - only afterwards - compares against the labels and assigns a failure
category to each field:

  correct           value matches the label
  missing           nothing extracted although the label has a value
  wrong_selection   the true value is present in the OCR text but another value was chosen
  ocr_miss          the true value does not appear anywhere in the OCR text (OCR / reading error)
  not_labelled      the dataset has no label for this field

OCR output is cached under data/evaluation/cache/ (keyed by image hash and OCR
settings) so extractor changes can be iterated quickly on the development
split. The official evaluation (scripts/evaluate.py) never uses this cache.

Usage:
    python scripts/error_analysis.py --dataset sroie --split train --limit 100   # development split
    python scripts/error_analysis.py --dataset cord --split validation
    python scripts/error_analysis.py --dataset sroie --split test --out reports/error_analysis_sroie_test.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pickle
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("LLM_PROVIDER", "heuristic")
os.environ.setdefault("LOG_LEVEL", "WARNING")
os.environ["DATABASE_URL"] = "sqlite://"
sys.path.insert(0, str(ROOT / "backend"))

from rapidfuzz import fuzz  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.extraction.invoice_extractor import InvoiceExtractor  # noqa: E402
from app.extraction.normalization import parse_date, to_decimal  # noqa: E402
from app.processors.document_router import classify_document, process_document  # noqa: E402

CACHE = ROOT / "data" / "evaluation" / "cache"
AMOUNT = re.compile(r"\d{1,3}(?:[.,' ]\d{3})+(?:[.,]\d{1,2})?|\d+[.,]\d{1,2}|\d+")


def ocr_cached(path: Path, use_cache: bool):
    s = get_settings()
    key = hashlib.sha256(path.read_bytes() + f"{s.ocr_dpi}|{s.tesseract_lang}|{s.ocr_primary_engine}|v4".encode()).hexdigest()[:24]
    f = CACHE / f"{key}.pkl"
    if use_cache and f.exists():
        return pickle.loads(f.read_bytes())  # noqa: S301 - local cache written by this script
    processed = process_document(path.read_bytes(), "image")
    if use_cache:
        CACHE.mkdir(parents=True, exist_ok=True)
        f.write_bytes(pickle.dumps(processed))
    return processed


def amounts_in(text: str) -> set:
    out = set()
    for tok in AMOUNT.findall(text or ""):
        d = to_decimal(tok)
        if d is not None:
            out.add(d.normalize())
    return out


def norm_name(s: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def categorize_money(truth: Any, pred: Any, ocr_amounts: set) -> str:
    t = to_decimal(truth) if truth not in (None, "") else None
    if t is None:
        return "not_labelled"
    p = to_decimal(pred) if pred is not None else None
    if p is not None and abs(p - t) <= 0.005:
        return "correct"
    present = t.normalize() in ocr_amounts
    if p is None:
        return "missing" if present else "ocr_miss"
    return "wrong_selection" if present else "ocr_miss"


def analyse(dataset: str, split: str, limit: int, use_cache: bool) -> dict[str, Any]:
    gt_dir = ROOT / "data" / "ground_truth" / dataset / split
    files = sorted(gt_dir.glob("*.json"))[: limit or None]
    if not files:
        sys.exit(f"no prepared samples in {gt_dir}")
    extractor = InvoiceExtractor()
    samples = []
    for gf in files:
        gt = json.loads(gf.read_text(encoding="utf-8"))
        processed = ocr_cached(ROOT / gt["image"], use_cache)
        outcome = extractor.extract(processed)
        inv = outcome.invoices[0]
        text = processed.full_text
        ocr_amounts = amounts_in(text)
        f = gt.get("fields", {})
        rec: dict[str, Any] = {"id": gt["id"], "doc_class": classify_document(processed),
                               "method": outcome.method, "fields": {}}
        for name in ("total", "subtotal", "tax"):
            if name in f or dataset == "cord":
                rec["fields"][name] = {"truth": f.get(name), "pred": str(getattr(inv, name)) if getattr(inv, name) is not None else None,
                                       "category": categorize_money(f.get(name), getattr(inv, name), ocr_amounts),
                                       "evidence": (inv.field_evidence.get(name) or {}).get("text")}
        if dataset == "sroie":
            t_date = parse_date(f.get("invoice_date")).value if f.get("invoice_date") else None
            p_date = inv.invoice_date
            if t_date is None:
                cat = "not_labelled"
            elif p_date == t_date:
                cat = "correct"
            else:
                present = any(parse_date(m).value == t_date for m in re.findall(r"\d{1,4}[/.\-]\d{1,2}[/.\-]\d{2,4}", text))
                cat = ("missing" if p_date is None else "wrong_selection") if present else "ocr_miss"
            rec["fields"]["invoice_date"] = {"truth": f.get("invoice_date"), "pred": str(p_date) if p_date else None, "category": cat}
            t_sup, p_sup = f.get("supplier_name"), inv.supplier_name
            if not t_sup:
                cat = "not_labelled"
            elif norm_name(t_sup) == norm_name(p_sup):
                cat = "correct"
            else:
                best = max((fuzz.ratio(t_sup.upper(), line.upper()) for line in text.splitlines() if line.strip()), default=0)
                cat = ("missing" if not p_sup else "wrong_selection") if best >= 85 else "ocr_miss"
            rec["fields"]["supplier_name"] = {"truth": t_sup, "pred": p_sup, "category": cat}
        if dataset == "cord":
            truth_lines = gt.get("line_items", [])
            matched = 0
            remaining = list(inv.line_items)
            for g in truth_lines:
                for i, p in enumerate(remaining):
                    ga, pa = to_decimal(g.get("amount")), p.amount
                    if ga is not None and pa is not None and abs(ga - pa) <= 0.005 and \
                            fuzz.token_set_ratio(g.get("description") or "", p.description or "") >= 70:
                        matched += 1
                        remaining.pop(i)
                        break
            present = sum(1 for g in truth_lines if to_decimal(g.get("amount")) is not None
                          and to_decimal(g.get("amount")).normalize() in ocr_amounts)
            rec["line_items"] = {"truth": len(truth_lines), "pred": len(inv.line_items), "matched": matched,
                                 "truth_amount_in_ocr": present}
        rec["ocr_excerpt"] = "\n".join(text.splitlines()[:40])[:1500]
        samples.append(rec)
    summary: dict[str, Any] = {}
    for name in sorted({k for s in samples for k in s["fields"]}):
        summary[name] = dict(Counter(s["fields"][name]["category"] for s in samples if name in s["fields"]))
    if dataset == "cord":
        t = sum(s["line_items"]["truth"] for s in samples)
        p = sum(s["line_items"]["pred"] for s in samples)
        m = sum(s["line_items"]["matched"] for s in samples)
        summary["line_items"] = {"truth": t, "pred": p, "matched": m,
                                 "truth_amount_in_ocr": sum(s["line_items"]["truth_amount_in_ocr"] for s in samples),
                                 "precision": round(m / p, 4) if p else None, "recall": round(m / t, 4) if t else None}
    summary["doc_class"] = dict(Counter(s["doc_class"] for s in samples))
    return {"dataset": dataset, "split": split, "samples": len(samples), "summary": summary, "per_sample": samples}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", required=True, choices=["sroie", "cord"])
    ap.add_argument("--split", required=True)
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--show", type=int, default=0, help="print N failing samples per field")
    args = ap.parse_args()
    res = analyse(args.dataset, args.split, args.limit, not args.no_cache)
    print(json.dumps(res["summary"], indent=1))
    if args.show:
        for name in res["summary"]:
            if name in ("doc_class", "line_items"):
                continue
            bad = [s for s in res["per_sample"] if s["fields"].get(name, {}).get("category") not in ("correct", "not_labelled", None)]
            for s in bad[: args.show]:
                fld = s["fields"][name]
                print(f"--- {name} {s['id']} {fld['category']} truth={fld['truth']!r} pred={fld['pred']!r} ev={fld.get('evidence')!r}")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(res, indent=1, default=str, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
