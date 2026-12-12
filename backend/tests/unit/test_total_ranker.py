"""Trained receipt-total ranker: features, pure-Python inference, calibration and pipeline integration."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.core.config import get_settings
from app.extraction.receipt import ReceiptExtractor
from app.ml import total_ranker
from app.ml.total_ranker import DEFAULT_MODEL, FEATURE_NAMES, TotalRanker, candidate_features, load_ranker

RECEIPT = """KEDAI MAKAN SRI ANGGERIK SDN BHD
NASI LEMAK 1 x 6.00 6.00
TEH TARIK 1 x 3.00 3.00
SUBTOTAL 9.00
GST 6% 0.54
TOTAL (RM) 9.54
ROUNDING ADJ 0.01
ROUNDED TOTAL 9.55
CASH 20.00
CHANGE 10.45
"""


def _lines(text: str) -> list[tuple[int, str]]:
    return [(1, ln.strip()) for ln in text.splitlines() if ln.strip()]


def _stump(feature: str, threshold: float, left: float, right: float) -> dict:
    """One decision stump: x[feature] <= threshold -> left value, else right value."""
    return {"f": [FEATURE_NAMES.index(feature), -2, -2], "t": [threshold, -2.0, -2.0],
            "l": [1, -1, -1], "r": [2, -1, -1], "v": [0.0, left, right]}


def _spec(**extra) -> dict:
    return {"name": "test", "version": "total-ranker-test", "feature_names": list(FEATURE_NAMES), "init": -2.0,
            "learning_rate": 1.0, "trees": [_stump("total_w", 0.5, -1.0, 2.0), _stump("after_last_rounding", 0.5, 0.0, 1.5)],
            **extra}


def test_every_printed_amount_is_a_candidate_with_a_full_feature_vector():
    cands, feats = candidate_features(_lines(RECEIPT))
    values = {c.value for c in cands}
    assert {Decimal("9.54"), Decimal("9.55"), Decimal("20.00"), Decimal("10.45"), Decimal("6.00")} <= values
    assert Decimal("6") not in {c.value for c in cands if c.token.endswith("%")}  # percentages are not amounts
    assert all(len(f) == len(FEATURE_NAMES) for f in feats)
    cash = next(f for c, f in zip(cands, feats, strict=True) if c.value == Decimal("20.00"))
    assert cash[FEATURE_NAMES.index("payment_line")] == 1.0
    rounded = next(f for c, f in zip(cands, feats, strict=True) if c.value == Decimal("9.55"))
    assert rounded[FEATURE_NAMES.index("eq_payment_minus_change")] == 1.0
    assert rounded[FEATURE_NAMES.index("after_last_rounding")] == 1.0


def test_empty_document_has_no_candidates():
    assert candidate_features([]) == ([], [])
    assert candidate_features([(1, "THANK YOU")]) == ([], [])


def test_pure_python_tree_scoring_and_ranking():
    ranker = TotalRanker(_spec())
    ranked = ranker.rank(_lines(RECEIPT))
    best, score = ranked[0]
    assert best.value == Decimal("9.55")  # labelled total line after the rounding line
    assert score == pytest.approx(1 / (1 + 2.718281828459045 ** -1.5), rel=1e-6)
    assert len({c.value for c, _ in ranked}) == len(ranked)  # one entry per distinct value


def test_isotonic_calibration_is_piecewise_linear_and_clipped():
    ranker = TotalRanker(_spec(calibration={"x": [0.2, 0.6, 0.9], "y": [0.1, 0.5, 0.95]}))
    assert ranker.calibrate(0.0) == 0.1
    assert ranker.calibrate(1.0) == 0.95
    assert ranker.calibrate(0.4) == pytest.approx(0.3)


def test_model_with_a_different_feature_set_is_rejected():
    spec = _spec()
    spec["feature_names"] = spec["feature_names"][:-1]
    with pytest.raises(ValueError):
        TotalRanker(spec)


def test_receipt_extractor_uses_the_model_and_reports_its_version(monkeypatch):
    monkeypatch.setattr(total_ranker, "load_ranker", lambda path=None: TotalRanker(_spec()))
    monkeypatch.setattr(get_settings(), "total_model_enabled", True)
    raw, version = ReceiptExtractor().extract_with_model([(1, RECEIPT)])
    assert version == "total-ranker-test"
    assert Decimal(raw.total.value) == Decimal("9.55")
    assert raw.total.evidence == "ROUNDED TOTAL 9.55"
    assert 0.05 <= raw.total.confidence <= 0.95


def test_disabled_model_falls_back_to_rules(monkeypatch):
    monkeypatch.setattr(total_ranker, "load_ranker", lambda path=None: TotalRanker(_spec()))
    monkeypatch.setattr(get_settings(), "total_model_enabled", False)
    raw, version = ReceiptExtractor().extract_with_model([(1, RECEIPT)])
    assert version is None
    assert raw.total.value is not None


@pytest.mark.skipif(not DEFAULT_MODEL.exists(), reason="trained model not present")
def test_shipped_model_loads_and_scores():
    load_ranker.cache_clear()
    ranker = load_ranker()
    assert ranker is not None and ranker.trees
    best, score = ranker.rank(_lines(RECEIPT))[0]
    assert 0.0 <= score <= 1.0
    assert best.value in {Decimal("9.54"), Decimal("9.55")}


def test_model_total_needs_calibrated_confidence_of_0_9_to_auto_accept():
    from app.services.field_status import compute_field_status
    from app.validation.engine import InvoiceView

    def status(conf: float, model: bool) -> str:
        ev = {"total": {"page": 1, **({"model": "total-ranker-test"} if model else {})}}
        view = InvoiceView(total=Decimal("9.55"), field_confidence={"total": conf}, field_evidence=ev,
                           ungrounded_fields=[], ambiguous_fields=[], human_verified_fields=[])
        return compute_field_status(view, [], {"conflicts": {}})["total"]["status"]

    assert status(0.7, model=False) == "AUTO_ACCEPTED"  # rule scores keep the existing 0.5 cut-off
    assert status(0.7, model=True) == "NEEDS_REVIEW"     # a 70% calibrated probability is not enough
    assert status(0.92, model=True) == "AUTO_ACCEPTED"


def test_version_strings_fit_their_database_columns():
    # extraction_version is VARCHAR(40) and extraction_method VARCHAR(80); SQLite would not catch an overflow
    from app.extraction.invoice_extractor import EXTRACTION_VERSION
    from app.extraction.receipt import RECEIPT_VERSION
    from app.models import Document, Invoice

    ranker = load_ranker()
    model_version = ranker.version if ranker else "tr-20991231"
    version = f"{EXTRACTION_VERSION}+{RECEIPT_VERSION}+{model_version}"
    assert len(version) <= Invoice.__table__.c.extraction_version.type.length
    assert len(version) <= Document.__table__.c.extraction_version.type.length
    hybrid_method = "hybrid:receipt-rules+total-model+llm:openai_compatible"
    assert len(hybrid_method) <= Invoice.__table__.c.extraction_method.type.length
