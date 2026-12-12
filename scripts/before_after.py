"""Build reports/before_after_metrics.json from two evaluation runs and the error-analysis files.

Inputs (all produced by scripts in this repository, never edited by hand):
  data/evaluation/evaluation_results_before.json   evaluate.py output at tag checkpoint/pre-ui-ml-pass
  reports/evaluation_results.json                  evaluate.py output after this pass
  data/evaluation/ea_<ds>_<split>_{before,after|v1}.json   error_analysis.py outputs

Datasets are kept separate; synthetic and public numbers are never combined.
Development splits (SROIE train, CORD validation) were used for tuning; the
test splits were run once after the rules were frozen.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "data" / "evaluation"


def load(p: Path) -> dict | None:
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def pick(d: dict | None, *keys: str):
    for k in keys:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def fields(d: dict | None) -> dict:
    return {k: {m: v.get(m) for m in ("accuracy", "precision", "recall", "f1")} for k, v in (d or {}).items()}


def main() -> None:
    before, after = load(EV / "evaluation_results_before.json"), load(ROOT / "reports" / "evaluation_results.json")
    if not before or not after:
        raise SystemExit("missing evaluation results")
    out: dict = {
        "description": "Before = commit bc1c5f9 (tag checkpoint/pre-ui-ml-pass); after = this pass. Deterministic extraction only "
                       "(LLM_PROVIDER=heuristic); no real-LLM evaluation was performed because no API key was configured.",
        "protocol": {"tuning_splits": ["sroie/train (100)", "cord/validation (100)"],
                     "held_out_test_splits": ["sroie/test (100)", "cord/test (100)", "fatura2/test (100)"],
                     "note": "test splits were evaluated after the rules were frozen; synthetic and public results are reported separately"},
        "public_test": {},
        "development": {},
        "synthetic": {},
        "large_document": {},
    }
    for ds in ("sroie", "cord", "fatura2"):
        b, a = before["public"].get(ds, {}), after["public"].get(ds, {})
        entry = {
            "samples": a.get("samples"),
            "failed": {"before": b.get("failed"), "after": a.get("failed")},
            "latency_mean_s": {"before": pick(b, "latency", "mean_s"), "after": pick(a, "latency", "mean_s")},
            "ocr_cer_mean": {"before": b.get("ocr_cer_mean"), "after": a.get("ocr_cer_mean")},
            "ocr_wer_mean": {"before": b.get("ocr_wer_mean"), "after": a.get("ocr_wer_mean")},
            "ocr_word_bag_f1": {"before": pick(b, "ocr_word_bag", "f1"), "after": pick(a, "ocr_word_bag", "f1")},
            "fields": {"before": fields(b.get("fields")), "after": fields(a.get("fields"))},
        }
        if ds == "cord":
            entry["line_items_amount_only"] = {"before": b.get("line_item_amounts"), "after": a.get("line_item_amounts")}
            entry["line_items_strict"] = {"before": {"matched": 0, "predicted": 0, "truth": pick(b, "line_item_amounts", "truth"),
                                                     "f1": 0.0, "note": "no rows were predicted before"},
                                          "after": a.get("line_items_strict")}
        if ds == "sroie":
            entry["supplier_fuzzy90_rate"] = {"before": b.get("supplier_fuzzy90_rate"), "after": a.get("supplier_fuzzy90_rate")}
        entry["document_class_after"] = a.get("document_class")
        entry["auto_accept_after"] = a.get("auto_accept")
        ea_b, ea_a = load(EV / f"ea_{ds}_test_before.json"), load(EV / f"ea_{ds}_test_after.json")
        if ea_b and ea_a:
            entry["error_categories"] = {"before": ea_b["summary"], "after": ea_a["summary"]}
        out["public_test"][ds] = entry
    for ds, split in (("sroie", "train"), ("cord", "validation")):
        b, a = load(EV / f"ea_{ds}_{split}_before.json"), load(EV / f"ea_{ds}_{split}_v1.json")
        if b and a:
            out["development"][f"{ds}/{split}"] = {"before": b["summary"], "after": a["summary"],
                                                    "note": "used for tuning; not an unbiased estimate"}
    so_b, so_a = before["synthetic"]["overall"], after["synthetic"]["overall"]
    out["synthetic"] = {
        "documents": so_a.get("documents"),
        "failed": {"before": so_b.get("failed"), "after": so_a.get("failed")},
        "document_core_accuracy": {"before": so_b.get("document_core_accuracy"), "after": so_a.get("document_core_accuracy")},
        "fields": {"before": fields(so_b.get("fields")), "after": fields(so_a.get("fields"))},
        "line_items": {"before": so_b.get("line_items"), "after": so_a.get("line_items")},
        "per_format_core_accuracy": {k: {"before": pick(before, "synthetic", "per_kind", k, "document_core_accuracy"),
                                         "after": pick(after, "synthetic", "per_kind", k, "document_core_accuracy")}
                                     for k in after["synthetic"]["per_kind"]},
        "per_format_line_items": {k: {"before": pick(before, "synthetic", "per_kind", k, "line_items"),
                                      "after": pick(after, "synthetic", "per_kind", k, "line_items")}
                                  for k in after["synthetic"]["per_kind"]},
        "issue_detection": {"before": before["synthetic_issues"]["overall"], "after": after["synthetic_issues"]["overall"]},
    }
    lb, la = before["large_document"], after["large_document"]
    out["large_document"] = {k: {"before": lb.get(k), "after": la.get(k)}
                             for k in ("status", "pages_processed", "wall_time_s", "peak_rss_mb", "extraction")}
    target = ROOT / "reports" / "before_after_metrics.json"
    target.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"wrote {target.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
