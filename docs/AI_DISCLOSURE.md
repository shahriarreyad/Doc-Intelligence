# AI disclosure

## How this project was built

The code, tests, scripts and documentation in this repository were written with an AI coding assistant (Anthropic Claude, working as an agent in Claude Code). The assistant worked from a written specification. It wrote the code, ran the tests, generated the synthetic data, downloaded the public datasets and ran the evaluation on the local machine.

What this means for a reviewer:

- Every result in `docs/EVALUATION_REPORT.md` comes from running `scripts/evaluate.py` on this machine. The figures were not written by hand or estimated.
- Things that were **not** done are stated as such. In particular, the application is deployed on Render's free plan (see `docs/RENDER_DEPLOYMENT.md`), and no real LLM API was called during evaluation, because no API key was available.
- The heuristic extractor was adjusted during development. Most changes came from synthetic documents. Some generic rules were also added after inspecting a small number of public-dataset results: preferring a letterhead line with a legal-entity suffix (Ltd, GmbH, Sdn Bhd) as the supplier name, ignoring "total" inside running prose, and skipping address lines. This tuning is a form of leakage, so the public-dataset figures are slightly optimistic for the rule-based baseline.

## How AI is used at runtime

| Component | Uses AI? | Details |
|---|---|---|
| OCR | No (classical) | Tesseract 5 (LSTM engine). PaddleOCR is optional |
| Field extraction | **Optional** | With `LLM_PROVIDER=openai` / `openai_compatible`, an LLM extracts fields as strict JSON. By default (`heuristic`) deterministic rules extract them, and no AI is involved |
| Receipt total selection | **Yes: a trained model, run locally** | A gradient-boosted tree ranker (`app/ml/total_ranker.py`) trained on SROIE and CORD chooses the total among the amounts printed on a receipt. No data leaves the server. It cannot invent a value, its confidence is calibrated, and it auto-accepts only at ≥ 0.9. See [MODEL_CARD.md](MODEL_CARD.md) |
| Arithmetic and validation | **Never** | All financial checks use Python `Decimal` in the validation engine |
| Cross-document verification | Never | Deterministic comparison rules |
| Search embeddings | Optional | `EMBEDDING_PROVIDER=openai` uses OpenAI embeddings. The default `hashing` is a local, non-AI, lexical vector, and the API says so |
| Test provider | Test-only | `MockProvider` returns canned JSON in unit tests. It is never the default and is never used for evaluation |

`EXTRACTION_MODE=hybrid` runs both rules and the LLM. The rules' value is kept, and any disagreement is shown to the reviewer as `CONFLICTED`. `EXTRACTION_MODE=deterministic` guarantees that no LLM is called. Neither mode has been evaluated against a real model in this repository: only the mock provider was used in tests, and every reported metric is from deterministic rules.

Every extracted record stores `extraction_method` (`llm:openai`, `heuristic-rules`, `spreadsheet-rules`, `heuristic-rules(fallback)`), the model name, the prompt version and token usage. The UI shows the method on every document, and the Settings page shows whether a real LLM is configured.

## Safeguards around AI output

- AI output is a **proposal**. A value becomes a verified fact only when it passes validation and is grounded in the document text, or when a human verifies it in the review screen. That human action is audited.
- Values that are not found in the source text are flagged (`UNGROUNDED_VALUE`) and force review.
- Missing values stay empty. Currency is never inferred from `$` or `¥` alone, a tax rate is never invented, and ambiguous dates are flagged.
- Document content is treated as untrusted. It is delimited, injection-style instructions are ignored, and the output is validated against a strict schema. Invalid output is rejected and never stored silently.
- Large documents are never sent whole to an LLM. Only the selected relevant pages are sent, within a character budget.
- Data sent to an LLM provider is the selected document text only. Do not enable an external LLM for documents your policy forbids sending to third parties.

## Prompts given to the coding assistant

The developer drove the work with written task prompts, roughly in this order:
1. build the platform from the assessment specification (upload, OCR, extraction, validation, verification, review, search, dashboard);
2. a UI and ML improvement pass (evidence highlighting, field status, receipt rules);
3. train a receipt-total model on public data and report it honestly;
4. push to GitHub and deploy on Render's free plan;
5. prepare a demo recording kit;
6. finalise the submission package.

Every prompt carried the same constraints: do not fabricate metrics; do not claim untested features work; never hardcode or commit secrets; use only fictional sample data.

The runtime prompt for LLM extraction is versioned in the backend: each record stores its prompt version.

## Human involvement

The developer (Rahat Shahriar Reyad):
- set the requirements and priorities;
- reviewed the outputs and asked for corrections;
- supplied the Render API key and accounts outside the repository;
- made the decisions about hosting, the scope of the demo and what to submit.

## Limitations of the AI-assisted work

- **Possible missed bugs.** The code was AI-written. Tests and manual checks cover the main flows, not every path.
- **Rule tuning leaked into the evaluation.** Some extraction rules were tuned after inspecting public-dataset results, as noted above.
- **No real LLM or embedding API was evaluated.** Both were tested only with a mock or local hashing embeddings.
