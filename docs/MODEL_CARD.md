# Model card: receipt-total ranker

| | |
|---|---|
| Model | `tr-20261212` (total ranker): gradient-boosted decision trees (400 trees, depth 4) with isotonic calibration |
| Task | Choose the payable **total** of a receipt from the amounts printed on it |
| Code | Inference: `backend/app/ml/total_ranker.py`. Training and evaluation: `scripts/train_total_model.py` |
| Artifact | `backend/app/ml/models/total_ranker.json` (391 KB, no ML library needed at runtime) |
| Raw results | `reports/total_model_evaluation.json` |

## Why this model

The total is the most important field on a receipt, and it is where the rules failed most. Before this model, SROIE total accuracy was 71% on 100 test receipts. Most of the remaining errors were *selection* errors: OCR had read the correct amount, but the rules picked another one, such as the cash tendered, a subtotal, a GST line or a rounding line.

Picking the right number from a set of candidates is a ranking problem that a learned model handles better than hand-set weights. It can weigh dozens of weak signals together: label, position, repetition, arithmetic and size.

## How it works

1. **Candidates.** Every amount printed on the receipt is a candidate, using the same amount patterns as the rules. The model only ranks printed values, so whatever it outputs is grounded in the document. It cannot invent a number.
2. **Features.** Each candidate gets 57 numeric features (`FEATURE_NAMES`):
   - label strength on its line and the lines around it (TOTAL / SUBTOTAL / TAX / CASH / CHANGE / ROUNDING / QTY);
   - position on the page and within the line;
   - its size relative to the other amounts;
   - arithmetic checks: subtotal + tax, cash − change, the sum of item rows, the sum of two other amounts;
   - repetition, and rounding to 0.05.

   The API and the training script call the same function, so features cannot differ between training and serving.
3. **Scoring.** Gradient-boosted trees estimate P(candidate is the total). The document's total is the highest-scoring candidate.
4. **Confidence.** The top score is mapped through an isotonic calibration fitted on out-of-fold predictions, so it estimates P(the chosen total is correct). Two deterministic guards then apply:
   - The confidence is capped at 0.45 when a different value is nearly as likely (score ≥ 75% of the winner's) or sits behind an equally strong total label. The field then goes to review, and a warning names the alternatives.
   - The confidence never exceeds 0.95.
5. **Use in the product.**
   - The model runs for documents classified as receipts.
   - Its total is marked `field_evidence.total.model` and the extraction method is `receipt-rules+total-model`.
   - A model total is `AUTO_ACCEPTED` only at calibrated confidence ≥ **0.9**, and only if grounding, OCR-confidence and validation checks also pass. Rule scores keep their 0.5 threshold.
   - `TOTAL_MODEL_ENABLED=false`, or a missing model file, falls back to the rules.

## Data

| Role | Data | Documents |
|---|---|---|
| Training | SROIE train (626) + CORD v2 train (800) | 1,426 (1,404 with a total label), 13,229 candidates, 1,948 positive |
| Model selection | 5-fold GroupKFold on the training data, grouped by document | – |
| Development check | CORD validation | 98 labelled |
| Test (held out) | SROIE test (all 361) and CORD test (first 100, 95 labelled) | 456 labelled |

- **Labels:** a candidate is positive when its value equals the dataset's total label (|difference| ≤ 0.005). No label was created or edited by hand.
- **OCR:** the input is Tesseract 5 output from the real pipeline, so training sees the same OCR noise as production.
- **Licences:** SROIE (ICDAR 2019) and CORD v2 are both CC BY 4.0. Images are not redistributed; the repository holds only the trained weights.

## Model selection

| Model | CV document accuracy (train) |
|---|---|
| Logistic regression, C = 1 (baseline) | 0.592 |
| Gradient boosting, 200 trees, depth 3, lr 0.05 | 0.611 |
| **Gradient boosting, 400 trees, depth 4, lr 0.1 (selected)** | **0.630** |
| Oracle: true total present among candidates | 0.704 |

Ten configurations were compared in total, all listed in the model JSON (`selection.grid`).

**Development check, CORD validation:**

| | Accuracy |
|---|---|
| Model | 0.490 |
| Rules | 0.449 |
| Oracle | 0.571 |

**Export check:** the pure-Python scorer matches scikit-learn to within 1.2e-15 on all 13,229 training candidates. Training refuses to save the model if they differ by more than 1e-6.

## Results on held-out test data

The test stage was run after training and selection were frozen. Two later changes affected confidence only:
- the ambiguity cap,
- reporting both ECE values (raw calibrated and served).

The chosen values, and so the accuracy, are unchanged by both.

| Test set | Rules | **Model** | Difference (paired bootstrap 95% CI) | Exact McNemar p | Oracle |
|---|---|---|---|---|---|
| SROIE test, all 361 | 68.7% | **78.4%** | **+9.7 pt** [+6.4, +13.3] | 7.9e-08 | 83.7% |
| SROIE test, the 261 never inspected during development | 67.8% | **76.3%** | **+8.4 pt** [+4.2, +12.6] | 1.1e-04 | – |
| CORD test, 95 labelled | 43.2% | **55.8%** | **+12.6 pt** [+6.3, +20.0] | 4.9e-04 | 57.9% |

**Who won the disagreements:**

| Test set | Model right, rules wrong | Rules right, model wrong |
|---|---|---|
| SROIE | 40 | 5 |
| CORD | 12 | 0 |

The model reaches 94% (SROIE) and 96% (CORD) of what OCR makes possible. The remaining errors are mostly cases where OCR misread the total, which no ranker can fix.

**Calibration and auto-accept:**

| Test set | ECE, calibrated score | ECE, served confidence | Auto-accepted at ≥ 0.9 | Precision of auto-accepted |
|---|---|---|---|---|
| SROIE | 0.073 | 0.111 | 47.9% | **98.3%** |
| CORD | 0.054 | 0.061 | 34.7% | **100%** |

The served ECE is higher than the raw one because the ambiguity cap deliberately under-states confidence on contested receipts.

**Examples of changed decisions (SROIE test):**

| Receipt | Rules chose | Model chose (= label) |
|---|---|---|
| 1 | 70.00 | 170.00 |
| 18 | 0.24 | 4.20 |
| 19 | 30.68 | 31.90 |
| 9, 12 | nothing | 278.80 |

On CORD, rules returned 0 or 730000 where the model chose 28000 and 230000.

**What the model learned** (largest impurity importances):

| Feature | Importance | Meaning |
|---|---|---|
| `same_value_on_total_lines` | 0.46 | The same amount appears on another total line |
| `same_value_count` | 0.07 | How often the amount repeats on the receipt |
| `is_round_005` | 0.07 | The amount is rounded to 0.05 (Malaysian cash rounding) |
| `eq_payment_minus_change` | 0.05 | Equals cash minus change |
| `eq_payment` | 0.04 | Equals the amount paid |

These are the signals a human bookkeeper uses.

## Limitations

- **Receipts only.** It is trained on Malaysian (SROIE) and Indonesian (CORD) receipts; invoices still use the invoice rules. Accuracy on other countries' layouts is unknown.
- **OCR-bound.** The total must appear in the OCR text: 16% of SROIE and 42% of CORD test receipts fail before the model sees them. Improving OCR, for example with PaddleOCR, is the next lever.
- **Label noise.** For example, sroie-train-00000 labels 9.00 while the receipt prints "Rounded Total 9.60".
- **Text only.** Word boxes, such as font size or bold totals, are not used yet, although the pipeline stores them.
- **Calibration domain.** The calibration was fitted on the training-data distribution. On a new domain, refit it, or treat confidence as uncalibrated until it is re-measured.

## Reproduce

```bash
pip install -r scripts/requirements-train.txt          # scikit-learn; training only, not needed by the API
python scripts/download_datasets.py --datasets sroie cord --splits train validation test --prepare 1000
python scripts/train_total_model.py build --workers 8  # OCR + features (about 30 minutes on 10 workers)
python scripts/train_total_model.py train              # about 6 minutes
python scripts/train_total_model.py test
```
