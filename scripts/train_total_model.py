#!/usr/bin/env python
"""Train and evaluate the receipt-total ranker (backend/app/ml/total_ranker.py).

Stages, run in this order:

  build   OCR every prepared sample with the real pipeline (cached), generate candidates and
          features with the SAME code the API uses, and label each candidate by comparing its
          value with the dataset's ground-truth total. Also records what the current rules
          predict, as the baseline. Ground truth is used only for labels and scoring.
  train   Uses the training splits only (SROIE train + CORD train):
          - 5-fold GroupKFold cross-validation (grouped by document, so candidates from one
            receipt never sit in both train and validation) to choose the model and its
            hyperparameters by document-level top-1 accuracy;
          - isotonic calibration fitted on the out-of-fold top scores;
          - CORD validation as an extra development check;
          - the final model is exported to backend/app/ml/models/total_ranker.json, and the
            pure-Python scorer is checked against scikit-learn on every training candidate.
  test    Run ONCE after training is frozen: held-out SROIE test and CORD test, model vs rules,
          with paired bootstrap confidence intervals, an exact McNemar test and calibration.
          Writes reports/total_model_evaluation.json and .md.

Usage:
  pip install -r scripts/requirements-train.txt
  python scripts/download_datasets.py --datasets sroie cord --splits train validation test --prepare 1000
  python scripts/train_total_model.py build --workers 8
  python scripts/train_total_model.py train
  python scripts/train_total_model.py test
"""
from __future__ import annotations

import argparse
import json
import math
import os
import pickle
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("LLM_PROVIDER", "heuristic")
os.environ.setdefault("LOG_LEVEL", "WARNING")
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["TOTAL_MODEL_ENABLED"] = "false"  # the baseline must be the rules, not a previous model
os.environ.setdefault("OMP_THREAD_LIMIT", "1")  # one Tesseract thread per worker process
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

from app.extraction.normalization import to_decimal  # noqa: E402
from app.ml.total_ranker import (  # noqa: E402
    DEFAULT_MODEL,
    FEATURE_NAMES,
    TotalRanker,
    ambiguous_alternatives,
    candidate_features,
)

WORK = ROOT / "data" / "evaluation" / "total_ranker"
TRAIN_SPLITS = [("sroie", "train"), ("cord", "train")]
DEV_SPLITS = [("cord", "validation")]
TEST_SPLITS = [("sroie", "test"), ("cord", "test")]
TOL = Decimal("0.005")


# --------------------------------------------------------------------------- build
def receipt_lines(pages: list[tuple[int, str]]) -> list[tuple[int, str]]:
    out = []
    for page_no, text in pages:
        for raw in (text or "").splitlines():
            line = raw.strip()
            if line:
                out.append((page_no, line))
    return out


def _build_one(gt_path: str) -> dict[str, Any]:
    from error_analysis import ocr_cached  # same OCR cache as the error analysis

    from app.extraction.invoice_extractor import InvoiceExtractor
    from app.processors.classifier import classify

    gt = json.loads(Path(gt_path).read_text(encoding="utf-8"))
    processed = ocr_cached(ROOT / gt["image"], True)
    cls = classify(processed)
    outcome = InvoiceExtractor().extract(processed, cls)
    inv = outcome.invoices[0]
    lines = receipt_lines([(p.page_number, p.text) for p in processed.pages])
    cands, X = candidate_features(lines)
    truth = to_decimal(gt.get("fields", {}).get("total")) if gt.get("fields", {}).get("total") not in (None, "") else None
    y = [int(truth is not None and abs(c.value - truth) <= TOL) for c in cands]
    return {
        "id": gt["id"], "truth": str(truth) if truth is not None else None,
        "rules_total": str(inv.total) if inv.total is not None else None,
        "rules_conf": (inv.field_confidence or {}).get("total"),
        "doc_class": cls.label, "method": outcome.method,
        "cands": [(str(c.value), c.line_index, c.token, c.line[:120]) for c in cands], "X": X, "y": y,
    }


def build(args: argparse.Namespace) -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    for dataset, split in TRAIN_SPLITS + DEV_SPLITS + TEST_SPLITS:
        files = sorted((ROOT / "data" / "ground_truth" / dataset / split).glob("*.json"))
        if not files:
            print(f"{dataset}/{split}: no prepared samples, skipped")
            continue
        t0 = time.time()
        with ProcessPoolExecutor(max_workers=args.workers) as ex:
            docs = list(ex.map(_build_one, [str(f) for f in files], chunksize=4))
        (WORK / f"{dataset}_{split}.pkl").write_bytes(pickle.dumps(docs))
        lab = [d for d in docs if d["truth"] is not None]
        print(f"{dataset}/{split}: {len(docs)} docs ({len(lab)} labelled), "
              f"{sum(len(d['y']) for d in docs)} candidates, truth among candidates in "
              f"{sum(1 for d in lab if any(d['y']))}/{len(lab)}, {time.time() - t0:.0f}s")


def load(splits: list[tuple[str, str]]) -> list[dict[str, Any]]:
    docs = []
    for dataset, split in splits:
        f = WORK / f"{dataset}_{split}.pkl"
        if not f.exists():
            sys.exit(f"missing {f}; run the build stage first")
        for d in pickle.loads(f.read_bytes()):  # noqa: S301 - local file written by the build stage
            d["dataset"], d["split"] = dataset, split
            docs.append(d)
    return docs


# --------------------------------------------------------------------------- metrics
def same(a: str | None, b: str | None) -> bool:
    if a is None or b is None:
        return False
    da, db = to_decimal(a), to_decimal(b)
    return da is not None and db is not None and abs(da - db) <= TOL


def top_choice(doc: dict[str, Any], scores: list[float]) -> tuple[str | None, float]:
    if not scores:
        return None, 0.0
    k = max(range(len(scores)), key=lambda i: scores[i])
    return doc["cands"][k][0], scores[k]


def doc_accuracy(docs: list[dict[str, Any]], scores_per_doc: list[list[float]]) -> float:
    lab = [(d, s) for d, s in zip(docs, scores_per_doc, strict=True) if d["truth"] is not None]
    return sum(same(top_choice(d, s)[0], d["truth"]) for d, s in lab) / max(len(lab), 1)


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value from the discordant pair counts."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def paired_bootstrap(a: list[int], b: list[int], reps: int = 10000, seed: int = 7) -> tuple[float, float]:
    rng = random.Random(seed)
    n = len(a)
    diffs = []
    for _ in range(reps):
        idx = [rng.randrange(n) for _ in range(n)]
        diffs.append(sum(b[i] - a[i] for i in idx) / n)
    diffs.sort()
    return diffs[int(0.025 * reps)], diffs[int(0.975 * reps)]


def wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    z, p = 1.96, k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def ece(conf: list[float], correct: list[int], bins: int = 10) -> float:
    total, err = len(conf), 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        idx = [i for i, c in enumerate(conf) if lo <= c < hi or (b == bins - 1 and c == 1.0)]
        if idx:
            err += len(idx) / total * abs(sum(conf[i] for i in idx) / len(idx) - sum(correct[i] for i in idx) / len(idx))
    return err


# --------------------------------------------------------------------------- train
def _matrix(docs: list[dict[str, Any]]):
    import numpy as np

    X, y, groups = [], [], []
    for g, d in enumerate(docs):
        X.extend(d["X"])
        y.extend(d["y"])
        groups.extend([g] * len(d["y"]))
    return np.asarray(X, dtype=float), np.asarray(y, dtype=int), np.asarray(groups)


def _split_scores(docs: list[dict[str, Any]], flat: Any) -> list[list[float]]:
    out, k = [], 0
    for d in docs:
        out.append([float(v) for v in flat[k:k + len(d["y"])]])
        k += len(d["y"])
    return out


def _make(kind: str, params: dict[str, Any]):
    from sklearn.ensemble import GradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    if kind == "logreg":
        return make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced", **params))
    return GradientBoostingClassifier(random_state=0, **params)


def _oof(kind: str, params: dict[str, Any], docs: list[dict[str, Any]], folds: int = 5):
    import numpy as np
    from sklearn.model_selection import GroupKFold

    X, y, groups = _matrix(docs)
    oof = np.zeros(len(y))
    for tr, va in GroupKFold(n_splits=folds).split(X, y, groups):
        m = _make(kind, params).fit(X[tr], y[tr])
        oof[va] = m.predict_proba(X[va])[:, 1]
    return _split_scores(docs, oof)


def export_gbdt(model: Any, X: Any, meta: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    trees = []
    for est in model.estimators_[:, 0]:
        t = est.tree_
        trees.append({"f": [int(v) for v in t.feature], "t": [float(v) for v in t.threshold],
                      "l": [int(v) for v in t.children_left], "r": [int(v) for v in t.children_right],
                      "v": [float(v) for v in t.value[:, 0, 0]]})
    lr = float(model.learning_rate)
    tree_sum = np.zeros(len(X))
    for est in model.estimators_[:, 0]:
        tree_sum += est.predict(X)
    init = float(np.median(model.decision_function(X) - lr * tree_sum))
    return {"name": "receipt-total-ranker", "feature_names": list(FEATURE_NAMES), "type": "gbdt",
            "init": init, "learning_rate": lr, "trees": trees, **meta}


def train(args: argparse.Namespace) -> None:
    import numpy as np
    from sklearn.isotonic import IsotonicRegression

    docs = load(TRAIN_SPLITS)
    dev = load(DEV_SPLITS)
    lab = [d for d in docs if d["truth"] is not None]
    print(f"training docs: {len(docs)} ({len(lab)} labelled); candidates: {sum(len(d['y']) for d in docs)}; "
          f"truth among candidates (oracle): {sum(1 for d in lab if any(d['y'])) / len(lab):.3f}")
    rules_cv = sum(same(d["rules_total"], d["truth"]) for d in lab) / len(lab)
    print(f"rules on the training splits (reference only): {rules_cv:.3f}")

    grid: list[tuple[str, dict[str, Any]]] = [("logreg", {"C": c}) for c in (0.1, 1.0)]
    for n_est in (200, 400):
        for depth in (3, 4):
            for lr in (0.05, 0.1):
                grid.append(("gbdt", {"n_estimators": n_est, "max_depth": depth, "learning_rate": lr,
                                      "subsample": 0.8, "min_samples_leaf": 20}))
    results = []
    for kind, params in grid:
        t0 = time.time()
        acc = doc_accuracy(docs, _oof(kind, params, docs))
        results.append({"kind": kind, "params": params, "cv_doc_accuracy": round(acc, 4)})
        print(f"  {kind:<6} {params} -> CV doc accuracy {acc:.4f} ({time.time() - t0:.0f}s)")
    gbdt = [r for r in results if r["kind"] == "gbdt"]
    best = max(gbdt, key=lambda r: r["cv_doc_accuracy"])
    best_lr = max((r for r in results if r["kind"] == "logreg"), key=lambda r: r["cv_doc_accuracy"])
    print(f"selected: {best}")

    # calibration on out-of-fold top scores: P(top candidate is the true total | its score)
    oof = _oof("gbdt", best["params"], docs)
    tops, correct = [], []
    for d, s in zip(docs, oof, strict=True):
        if d["truth"] is None or not s:
            continue
        v, p = top_choice(d, s)
        tops.append(p)
        correct.append(int(same(v, d["truth"])))
    iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip").fit(tops, correct)
    xs = [float(v) for v in iso.X_thresholds_]
    ys = [float(v) for v in iso.y_thresholds_]
    # the calibrated ECE is only measurable on data the isotonic map was not fitted on: see the test stage
    print(f"out-of-fold ECE of the raw top score: {ece(tops, correct):.3f} (calibration is evaluated on the test splits)")

    X, y, _ = _matrix(docs)
    final = _make("gbdt", best["params"]).fit(X, y)
    importances = sorted(zip(FEATURE_NAMES, final.feature_importances_, strict=True), key=lambda t: -t[1])
    meta = {
        "version": f"tr-{datetime.now(UTC):%Y%m%d}",  # short: stored inside extraction_version (VARCHAR 40)
        "trained_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "training_data": {"splits": [f"{a}/{b}" for a, b in TRAIN_SPLITS], "documents": len(docs),
                          "labelled_documents": len(lab), "candidates": int(len(y)), "positives": int(y.sum()),
                          "licences": "SROIE (ICDAR 2019) and CORD v2, both CC BY 4.0"},
        "params": best["params"],
        "selection": {"cv": "5-fold GroupKFold by document", "cv_doc_accuracy": best["cv_doc_accuracy"],
                      "logreg_cv_doc_accuracy": best_lr["cv_doc_accuracy"], "grid": results},
        "calibration": {"method": "isotonic on out-of-fold top scores", "x": xs, "y": ys,
                        "ece_oof_raw_score": round(ece(tops, correct), 4)},
        "feature_importance": [{"feature": f, "importance": round(float(v), 4)} for f, v in importances],
    }
    spec = export_gbdt(final, X, meta)

    # the exported JSON model must score exactly like scikit-learn
    ranker = TotalRanker(spec)
    ours = np.array([ranker.score(list(row)) for row in X])
    theirs = final.predict_proba(X)[:, 1]
    gap = float(np.max(np.abs(ours - theirs)))
    print(f"pure-Python vs scikit-learn max |diff| over {len(X)} candidates: {gap:.2e}")
    if gap > 1e-6:
        sys.exit("exported model does not match scikit-learn; not saved")

    # development check (CORD validation): never used for fitting or selection
    dev_lab = [d for d in dev if d["truth"] is not None]
    dev_scores = [[ranker.score(x) for x in d["X"]] for d in dev]
    dev_acc = doc_accuracy(dev, dev_scores)
    dev_rules = sum(same(d["rules_total"], d["truth"]) for d in dev_lab) / max(len(dev_lab), 1)
    spec["development_check"] = {"split": "cord/validation", "documents": len(dev_lab),
                                 "model_accuracy": round(dev_acc, 4), "rules_accuracy": round(dev_rules, 4)}
    print(f"CORD validation: model {dev_acc:.3f} vs rules {dev_rules:.3f} ({len(dev_lab)} labelled docs)")

    DEFAULT_MODEL.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_MODEL.write_text(json.dumps(spec, separators=(",", ":")), encoding="utf-8")
    print(f"saved {DEFAULT_MODEL.relative_to(ROOT)} ({DEFAULT_MODEL.stat().st_size / 1024:.0f} KB)")
    print("top features:", ", ".join(f"{f} {v:.3f}" for f, v in importances[:12]))


# --------------------------------------------------------------------------- test
def served_confidence(ranker: TotalRanker, doc: dict[str, Any], scores: list[float]) -> float:
    """The confidence the API reports (same rules as TotalRanker.choose): calibrated, capped when ambiguous."""
    best: dict[str, tuple[float, list[float]]] = {}
    for (value, *_), s, x in zip(doc["cands"], scores, doc["X"], strict=True):
        key = str(to_decimal(value))
        if key not in best or s > best[key][0]:
            best[key] = (s, x)
    scored = sorted(best.values(), key=lambda t: t[0], reverse=True)
    conf = ranker.calibrate(scored[0][0])
    if ambiguous_alternatives(scored):
        conf = min(conf, 0.45)
    return min(conf, 0.95)


def evaluate_split(ranker: TotalRanker, docs: list[dict[str, Any]], threshold: float) -> dict[str, Any]:
    lab = [d for d in docs if d["truth"] is not None]
    rules_ok, model_ok, confs, raw_cal, oracle = [], [], [], [], 0
    examples = []
    for d in lab:
        scores = [ranker.score(x) for x in d["X"]]
        v, p = top_choice(d, scores)
        conf = served_confidence(ranker, d, scores) if v is not None else 0.0
        r, m = int(same(d["rules_total"], d["truth"])), int(same(v, d["truth"]))
        rules_ok.append(r)
        model_ok.append(m)
        confs.append(conf)
        raw_cal.append(ranker.calibrate(p) if v is not None else 0.0)
        oracle += int(any(d["y"]))
        if r != m and len(examples) < 12:
            examples.append({"id": d["id"], "truth": d["truth"], "rules": d["rules_total"], "model": v,
                             "model_confidence": round(conf, 3), "winner": "model" if m else "rules"})
    n = len(lab)
    b = sum(1 for r, m in zip(rules_ok, model_ok, strict=True) if r and not m)  # rules right, model wrong
    c = sum(1 for r, m in zip(rules_ok, model_ok, strict=True) if m and not r)  # model right, rules wrong
    lo, hi = paired_bootstrap(rules_ok, model_ok)
    acc_idx = [i for i, cf in enumerate(confs) if cf >= threshold]
    return {
        "labelled_documents": n,
        "oracle_truth_among_candidates": round(oracle / n, 4),
        "rules_accuracy": round(sum(rules_ok) / n, 4), "rules_ci95": [round(x, 4) for x in wilson(sum(rules_ok), n)],
        "model_accuracy": round(sum(model_ok) / n, 4), "model_ci95": [round(x, 4) for x in wilson(sum(model_ok), n)],
        "difference": round((sum(model_ok) - sum(rules_ok)) / n, 4),
        "difference_bootstrap_ci95": [round(lo, 4), round(hi, 4)],
        "discordant": {"model_right_rules_wrong": c, "rules_right_model_wrong": b},
        "mcnemar_exact_p": float(f"{mcnemar_exact(b, c):.3g}"),
        "calibration_ece_calibrated_score": round(ece(raw_cal, model_ok), 4),
        "calibration_ece_served": round(ece(confs, model_ok), 4),
        "served_note": "served confidence = calibrated score, capped at 0.45 when ambiguous and at 0.95 overall",
        "auto_accept": {"threshold": threshold, "coverage": round(len(acc_idx) / n, 4),
                        "precision": round(sum(model_ok[i] for i in acc_idx) / len(acc_idx), 4) if acc_idx else None},
        "first_100": {"rules_accuracy": round(sum(rules_ok[:100]) / min(n, 100), 4),
                      "model_accuracy": round(sum(model_ok[:100]) / min(n, 100), 4)},
        "disagreement_examples": examples,
    }


def test(args: argparse.Namespace) -> None:
    spec = json.loads(DEFAULT_MODEL.read_text(encoding="utf-8"))
    ranker = TotalRanker(spec)
    out: dict[str, Any] = {"model_version": spec["version"], "evaluated_at": datetime.now(UTC).isoformat(timespec="seconds"),
                           "note": "held-out test splits; evaluated once after training and selection were frozen",
                           "metric": "document-level exact match of the total (|diff| <= 0.005) over labelled documents",
                           "auto_accept_threshold": args.threshold, "datasets": {}}
    for dataset, split in TEST_SPLITS:
        docs = load([(dataset, split)])
        out["datasets"][f"{dataset}/{split}"] = res = evaluate_split(ranker, docs, args.threshold)
        if dataset == "sroie":
            # the first 100 SROIE test receipts were inspected during the earlier rules error analysis;
            # the remaining ones never were, so they are reported separately as the cleanest estimate
            unseen = [d for d in docs if int(d["id"].rsplit("-", 1)[1]) >= 100]
            sub = evaluate_split(ranker, unseen, args.threshold)
            res["never_inspected_subset"] = {k: sub[k] for k in (
                "labelled_documents", "rules_accuracy", "model_accuracy", "difference", "difference_bootstrap_ci95",
                "discordant", "mcnemar_exact_p", "auto_accept")}
        print(f"{dataset}/{split}: rules {res['rules_accuracy']:.3f} -> model {res['model_accuracy']:.3f} "
              f"(diff {res['difference']:+.3f}, 95% CI {res['difference_bootstrap_ci95']}, McNemar p={res['mcnemar_exact_p']}); "
              f"oracle {res['oracle_truth_among_candidates']:.3f}; ECE calibrated {res['calibration_ece_calibrated_score']:.3f} / served {res['calibration_ece_served']:.3f}; "
              f"auto-accept@{args.threshold} cov {res['auto_accept']['coverage']} prec {res['auto_accept']['precision']}")
    (ROOT / "reports" / "total_model_evaluation.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print("wrote reports/total_model_evaluation.json")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="stage", required=True)
    b = sub.add_parser("build")
    b.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    sub.add_parser("train")
    t = sub.add_parser("test")
    t.add_argument("--threshold", type=float, default=0.9)
    args = ap.parse_args()
    {"build": build, "train": train, "test": test}[args.stage](args)


if __name__ == "__main__":
    main()
