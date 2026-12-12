"""Learned ranker that picks the payable total of a receipt from the amounts printed on it.

How it works
------------
1. **Candidates.** Every monetary amount printed on the document is a candidate
   (``1,234.50``, ``60.000``, ``RM 9.00``, plain ``17500``). The model can only
   choose a value that is printed, so its output is grounded by construction.
2. **Features.** Each candidate gets ~50 numeric features. They cover:
   - the label on its line and on the lines around it (TOTAL / SUBTOTAL / TAX / CASH / CHANGE / ROUNDING ...),
   - its position on the page and in the line,
   - its size relative to the other amounts,
   - arithmetic consistency (subtotal + tax, cash - change, the sum of item rows, the sum of two other amounts),
   - how often it repeats.
3. **Model.** A gradient-boosted tree classifier scores P(candidate is the
   total). The document's total is the best-scoring candidate. The training code
   is ``scripts/train_total_model.py``; the model is exported to JSON and
   evaluated here in pure Python, so the API needs no ML library at runtime.
4. **Confidence.** The best candidate's score is mapped through an isotonic
   calibration fitted on out-of-fold predictions. The result estimates
   P(the chosen total is correct) and is the confidence the field-status logic
   sees.

The same ``candidate_features`` function is used for training and for serving,
so the two cannot drift apart.
"""
from __future__ import annotations

import json
import math
import re
from array import array
from bisect import bisect_right
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.extraction.normalization import to_decimal
from app.extraction.receipt import (
    AMOUNT,
    CHANGE_LABEL,
    DISCOUNT_LABEL,
    NON_ITEM,
    PAYMENT_LABEL,
    PERCENT,
    PLAIN_INT,
    SERVICE_LABEL,
    SUBTOTAL_LABEL,
    TAX_EXCLUDE,
    TAX_LABEL,
    TOTAL_EXCLUDE,
    TOTAL_LABELS,
)

MODEL_DIR = Path(__file__).resolve().parent / "models"
DEFAULT_MODEL = MODEL_DIR / "total_ranker.json"

ROUNDING = re.compile(r"round", re.I)
QTY = re.compile(r"\bqty\b|\bquantity\b|\bitems?\b|\bpcs\b", re.I)
CURRENCY = re.compile(r"\b(rm|rp|idr|myr|sgd|usd)\b|\$", re.I)
GROUPED = re.compile(r"\d{1,3}(?:[.,]\d{3})+")
TWO_DEC = re.compile(r"\d[.,]\d{2}$")
ALPHA_WORD = re.compile(r"[A-Za-z]{2,}")
TOL = Decimal("0.05")
MAX_CANDIDATES = 400  # a receipt has far fewer; bounds the O(k^2) pair feature on pathological input

FEATURE_NAMES: tuple[str, ...] = (
    "line_rel", "lines_from_bottom", "lines_from_top", "n_lines_log",
    "n_amounts_line", "is_last_amount_line", "is_first_amount_line", "tok_pos_rel", "tail_after",
    "log_value", "has_cents", "two_decimals", "thousands_sep", "plain_int", "currency_on_token", "is_round_005",
    "value_rank_rel", "is_max", "value_over_max", "same_value_count", "same_value_on_total_lines",
    "total_w", "label_before_token", "excl_line", "subtotal_line", "tax_line", "discount_line", "service_line",
    "payment_line", "change_line", "rounding_line", "qty_line", "alpha_words_line", "percent_line", "numeric_only_line",
    "prev_total_w", "prev_subtotal", "prev_tax", "prev_payment", "prev_change", "prev_excl",
    "next_payment", "next_change", "next_rounding", "next_total_w",
    "after_last_rounding", "on_last_total_line", "after_last_total_line", "before_first_payment", "doc_has_total_label",
    "eq_payment", "eq_payment_minus_change", "eq_subtotal_plus_tax", "eq_subtotal", "eq_item_sum", "ratio_item_sum",
    "eq_sum_two_amounts",
)


@dataclass
class TotalCandidate:
    value: Decimal
    token: str
    line_index: int
    start: int
    page: int | None
    line: str


@dataclass
class _LineInfo:
    total_w: float
    total_end: int
    excl: bool
    subtotal: bool
    tax: bool
    discount: bool
    service: bool
    payment: bool
    change: bool
    rounding: bool
    qty: bool
    alpha: int
    percent: bool
    values: list[Decimal]


def _tokens(line: str) -> list[tuple[int, str]]:
    """Amount tokens with the position of their first digit; plain integers only where no amount overlaps."""
    out: list[tuple[int, str]] = []
    spans: list[tuple[int, int]] = []
    for m in AMOUNT.finditer(line):
        digit = next((i for i in range(m.start(), m.end()) if line[i].isdigit()), m.start())
        out.append((digit, m.group(0).strip()))
        spans.append((m.start(), m.end()))
    for m in PLAIN_INT.finditer(line):
        if not any(a <= m.start() < b for a, b in spans):
            out.append((m.start(), m.group(0)))
    out.sort()
    # s is the position of the first digit, so a following "%" marks a percentage, not an amount
    return [(s, t) for s, t in out if not PERCENT.match(line[s:s + len(t) + 2])]


def _token_value(tok: str) -> Decimal | None:
    v = to_decimal(tok)
    if v is None or v <= 0 or v > Decimal("1e9"):
        return None
    return v


def _line_info(line: str) -> _LineInfo:
    total_w, total_end = 0.0, -1
    excl = bool(TOTAL_EXCLUDE.search(line))
    if not excl:
        for pattern, weight in TOTAL_LABELS:
            m = pattern.search(line)
            if m:
                total_w, total_end = weight, m.end()
                break
    values = [v for _, t in _tokens(line) if (v := _token_value(t)) is not None]
    return _LineInfo(
        total_w=total_w, total_end=total_end, excl=excl,
        subtotal=bool(SUBTOTAL_LABEL.search(line)),
        tax=bool(TAX_LABEL.search(line)) and not TAX_EXCLUDE.search(line),
        discount=bool(DISCOUNT_LABEL.search(line)), service=bool(SERVICE_LABEL.search(line)),
        payment=bool(PAYMENT_LABEL.search(line)) and not re.search(r"total", line, re.I),
        change=bool(CHANGE_LABEL.search(line)), rounding=bool(ROUNDING.search(line)) and total_w == 0,  # "ROUNDED TOTAL" is a total
        qty=bool(QTY.search(line)), alpha=len(ALPHA_WORD.findall(line)), percent="%" in line, values=values,
    )


def candidate_features(lines: list[tuple[int | None, str]]) -> tuple[list[TotalCandidate], list[list[float]]]:
    """Candidates and their feature vectors (ordered as FEATURE_NAMES) for one document."""
    n = len(lines)
    if n == 0:
        return [], []
    info = [_line_info(line) for _, line in lines]
    cands: list[TotalCandidate] = []
    for i, (page, line) in enumerate(lines):
        for start, tok in _tokens(line):
            v = _token_value(tok)
            if v is not None:
                cands.append(TotalCandidate(v, tok, i, start, page, line))
    cands = cands[:MAX_CANDIDATES]
    if not cands:
        return [], []

    distinct = sorted({c.value for c in cands}, reverse=True)
    vmax = distinct[0]
    rank = {v: k for k, v in enumerate(distinct)}
    count = {v: sum(1 for c in cands if c.value == v) for v in distinct}
    total_lines = [i for i, li in enumerate(info) if li.total_w > 0]
    last_total = total_lines[-1] if total_lines else -1
    last_round = max((i for i, li in enumerate(info) if li.rounding), default=-1)
    first_pay = min((i for i, li in enumerate(info) if li.payment), default=n)
    pay_vals = [v for li in info if li.payment for v in li.values]
    change_vals = [v for li in info if li.change for v in li.values]
    sub_vals = [v for li in info if li.subtotal for v in li.values]
    tax_vals = [v for li in info if li.tax and not li.subtotal for v in li.values]
    item_sum = sum((li.values[-1] for (_, ln), li in zip(lines, info, strict=True)
                    if li.values and li.alpha >= 1 and li.total_w == 0 and not NON_ITEM.search(ln)), Decimal(0))
    on_total = {v: sum(1 for i in total_lines if v in info[i].values) for v in distinct}
    small = distinct[:60]
    pair_sums = {a + b for x, a in enumerate(small) for b in small[x:]}

    def near(v: Decimal, pool: list[Decimal] | set[Decimal]) -> float:
        return 1.0 if any(abs(p - v) <= TOL for p in pool) else 0.0

    feats: list[list[float]] = []
    for c in cands:
        i, li, v, line = c.line_index, info[c.line_index], c.value, c.line
        toks_here = [s for s, t in _tokens(line) if _token_value(t) is not None]
        prev = info[i - 1] if i > 0 else None
        nxt = info[i + 1] if i + 1 < n else None
        prev_label_line = prev is not None and not prev.values
        others = pair_sums if count[v] > 1 else {s for s in pair_sums if s != v + v}
        f = {
            "line_rel": i / max(n - 1, 1),
            "lines_from_bottom": min(n - 1 - i, 30) / 30,
            "lines_from_top": min(i, 30) / 30,
            "n_lines_log": math.log1p(n),
            "n_amounts_line": float(min(len(toks_here), 6)),
            "is_last_amount_line": float(bool(toks_here) and c.start == toks_here[-1]),
            "is_first_amount_line": float(bool(toks_here) and c.start == toks_here[0]),
            "tok_pos_rel": c.start / max(len(line), 1),
            "tail_after": min(len(line) - c.start - len(c.token), 20) / 20,
            "log_value": math.log10(float(v) + 1),
            "has_cents": float(v != v.to_integral_value()),
            "two_decimals": float(bool(TWO_DEC.search(c.token))),
            "thousands_sep": float(bool(GROUPED.fullmatch(re.sub(r"[.,]\d{1,2}$", "", re.sub(r"^\D+", "", c.token))))),
            "plain_int": float(c.token.isdigit()),
            "currency_on_token": float(bool(CURRENCY.search(c.token)) or bool(CURRENCY.search(line[max(0, c.start - 4):c.start]))),
            "is_round_005": float((v * 20) == (v * 20).to_integral_value()),
            "value_rank_rel": rank[v] / max(len(distinct) - 1, 1),
            "is_max": float(v == vmax),
            "value_over_max": float(v / vmax),
            "same_value_count": float(min(count[v], 5)),
            "same_value_on_total_lines": float(min(on_total[v], 4)),
            "total_w": li.total_w,
            "label_before_token": float(li.total_w > 0 and li.total_end <= c.start),
            "excl_line": float(li.excl), "subtotal_line": float(li.subtotal), "tax_line": float(li.tax),
            "discount_line": float(li.discount), "service_line": float(li.service), "payment_line": float(li.payment),
            "change_line": float(li.change), "rounding_line": float(li.rounding), "qty_line": float(li.qty),
            "alpha_words_line": float(min(li.alpha, 8)), "percent_line": float(li.percent),
            "numeric_only_line": float(li.alpha == 0),
            "prev_total_w": prev.total_w if prev_label_line and prev else 0.0,
            "prev_subtotal": float(bool(prev_label_line and prev and prev.subtotal)),
            "prev_tax": float(bool(prev_label_line and prev and prev.tax)),
            "prev_payment": float(bool(prev_label_line and prev and prev.payment)),
            "prev_change": float(bool(prev_label_line and prev and prev.change)),
            "prev_excl": float(bool(prev_label_line and prev and prev.excl)),
            "next_payment": float(bool(nxt and nxt.payment)), "next_change": float(bool(nxt and nxt.change)),
            "next_rounding": float(bool(nxt and nxt.rounding)), "next_total_w": nxt.total_w if nxt else 0.0,
            "after_last_rounding": float(last_round >= 0 and i > last_round),
            "on_last_total_line": float(i == last_total),
            "after_last_total_line": float(last_total >= 0 and i > last_total),
            "before_first_payment": float(i < first_pay),
            "doc_has_total_label": float(last_total >= 0),
            "eq_payment": near(v, pay_vals),
            "eq_payment_minus_change": float(any(abs(p - ch - v) <= TOL for p in pay_vals for ch in change_vals if p > ch)),
            "eq_subtotal_plus_tax": float(any(abs(s + t - v) <= TOL for s in sub_vals for t in tax_vals)),
            "eq_subtotal": near(v, sub_vals),
            "eq_item_sum": float(item_sum > 0 and abs(item_sum - v) <= TOL),
            "ratio_item_sum": float(min(v / item_sum, Decimal(5))) if item_sum > 0 else 0.0,
            "eq_sum_two_amounts": near(v, others) if v in small else 0.0,
        }
        feats.append([f[name] for name in FEATURE_NAMES])
    return cands, feats


# --------------------------------------------------------------------------- model (pure-Python inference)
class TotalRanker:
    """A gradient-boosted tree ensemble plus isotonic calibration, loaded from JSON."""

    def __init__(self, spec: dict[str, Any]):
        if tuple(spec["feature_names"]) != FEATURE_NAMES:
            raise ValueError("model was trained with a different feature set; retrain it")
        self.spec = spec
        self.version: str = spec["version"]
        self.init: float = spec["init"]
        self.lr: float = spec["learning_rate"]
        self.trees: list[dict[str, list]] = spec["trees"]
        cal = spec.get("calibration") or {}
        self.cal_x: list[float] = cal.get("x", [])
        self.cal_y: list[float] = cal.get("y", [])

    def score(self, x: list[float]) -> float:
        # scikit-learn trees compare float32 features against their thresholds; do the same for identical splits
        x = array("f", x)
        raw = self.init
        for t in self.trees:
            node = 0
            left = t["l"]
            while left[node] != -1:
                node = left[node] if x[t["f"][node]] <= t["t"][node] else t["r"][node]
            raw += self.lr * t["v"][node]
        return 1.0 / (1.0 + math.exp(-raw))

    def calibrate(self, p: float) -> float:
        """P(the top candidate is the true total) from its raw score (piecewise-linear isotonic map)."""
        xs, ys = self.cal_x, self.cal_y
        if not xs:
            return p
        if p <= xs[0]:
            return ys[0]
        if p >= xs[-1]:
            return ys[-1]
        k = bisect_right(xs, p)
        x0, x1, y0, y1 = xs[k - 1], xs[k], ys[k - 1], ys[k]
        return y0 if x1 == x0 else y0 + (y1 - y0) * (p - x0) / (x1 - x0)

    def rank(self, lines: list[tuple[int | None, str]]) -> list[tuple[TotalCandidate, float]]:
        """Candidates sorted by score, one entry per distinct value (its best-scoring occurrence)."""
        return [(c, p) for c, p, _ in self._scored(lines)]

    def _scored(self, lines: list[tuple[int | None, str]]) -> list[tuple[TotalCandidate, float, list[float]]]:
        cands, feats = candidate_features(lines)
        best: dict[Decimal, tuple[TotalCandidate, float, list[float]]] = {}
        for c, x in zip(cands, feats, strict=True):
            p = self.score(x)
            if c.value not in best or p > best[c.value][1]:
                best[c.value] = (c, p, x)
        return sorted(best.values(), key=lambda t: t[1], reverse=True)

    def choose(self, lines: list[tuple[int | None, str]]) -> tuple[TotalCandidate, float, list[TotalCandidate]] | None:
        """Best candidate, its confidence, and the competing alternatives (non-empty = ambiguous).

        Confidence is the calibrated P(correct), capped at 0.45 when the choice is ambiguous
        (see ``ambiguous_alternatives``), so the field goes to review instead of being accepted.
        """
        scored = self._scored(lines)
        if not scored:
            return None
        alts = ambiguous_alternatives([(p, x) for _, p, x in scored])
        best, p, _ = scored[0]
        conf = self.calibrate(p)
        if alts:
            conf = min(conf, 0.45)
        return best, conf, [scored[i][0] for i in alts]


AMBIGUITY_RATIO = 0.75
_TOTAL_W = FEATURE_NAMES.index("total_w")
_LABEL_BEFORE = FEATURE_NAMES.index("label_before_token")


def ambiguous_alternatives(scored: list[tuple[float, list[float]]]) -> list[int]:
    """Indices of distinct-value candidates that compete with the winner (scored[0]); sorted by score.

    A competitor either scores at least AMBIGUITY_RATIO of the winner, or sits right after a
    total label as strong as the winner's own (two "TOTAL" lines with different amounts).
    """
    p0, x0 = scored[0]
    w0 = x0[_TOTAL_W] if x0[_LABEL_BEFORE] else 0.0
    out = []
    for i, (p, x) in enumerate(scored[1:], start=1):
        same_label = w0 > 0 and x[_LABEL_BEFORE] == 1.0 and x[_TOTAL_W] >= w0
        if p >= AMBIGUITY_RATIO * p0 or same_label:
            out.append(i)
    return out[:3]


@lru_cache(maxsize=4)
def load_ranker(path: str | None = None) -> TotalRanker | None:
    p = Path(path) if path else DEFAULT_MODEL
    if not p.exists():
        return None
    return TotalRanker(json.loads(p.read_text(encoding="utf-8")))
