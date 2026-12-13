# Testing report

This report only collects results from runs that actually happened. Nothing was re-run to write it. Sources:
- [reports/ui_ml_improvement_report.md](../reports/ui_ml_improvement_report.md), section 9
- [EVALUATION_REPORT.md](EVALUATION_REPORT.md)
- [MODEL_CARD.md](MODEL_CARD.md)
- the demo-kit dry run in `demo-assets/verified_results.json`

## How to run

```sh
cd backend
pytest -q                                   # SQLite, no network, no API keys
TEST_DATABASE_URL=postgresql+psycopg://documind:documind@localhost:5433/documind_test pytest -q
ruff check app tests ../scripts
cd ../frontend && npm run lint && npm run typecheck && npm test
E2E_EMAIL=admin@documind.local E2E_PASSWORD=... npx playwright test   # needs the running stack
```

CI (`.github/workflows/ci.yml`) runs:
- ruff
- pytest on SQLite
- pytest on PostgreSQL + pgvector
- `alembic upgrade head && alembic check`
- a synthetic evaluation smoke test
- frontend lint, typecheck and Vitest

## Results

| Check | Result | When |
|---|---|---|
| Backend pytest, SQLite | **160 passed, 2 skipped** (the skipped tests are PostgreSQL-only) | latest run, after the receipt SST fix |
| Backend pytest, SQLite | 149 passed, 2 skipped | UI/ML improvement pass |
| Backend pytest, PostgreSQL 16 + pgvector | 151 passed, 0 skipped | UI/ML improvement pass (not re-run since the newer tests were added) |
| Alembic `upgrade head` + `check` | No pending operations | UI/ML improvement pass |
| Ruff | All checks passed | latest run |
| Frontend ESLint / `tsc --noEmit` | Clean | UI/ML improvement pass |
| Vitest | 23 passed | UI/ML improvement pass |
| `next build` | Compiled successfully | UI/ML improvement pass |
| Playwright E2E (upload → process → inspect → correct → compare) | Passed | UI/ML improvement pass |
| Full evaluation (synthetic, SROIE, CORD, FATURA2, 1,000-page PDF) | 1,174 s, 0 failures | see [EVALUATION_REPORT.md](EVALUATION_REPORT.md) |
| Demo dry run: 10 sample files against the Docker stack | All processed; each outcome matched [SAMPLE_DATA_GUIDE.md](SAMPLE_DATA_GUIDE.md) | demo kit |
| Render free-plan deployment | healthz, readyz, CORS and login OK; PDF in 12 s, receipt in 56 s, both correct | see [RENDER_DEPLOYMENT.md](RENDER_DEPLOYMENT.md) |

## What the tests cover

**Backend:**
- normalisation and validation rules
- cross-document verification
- the processors: PDF, OCR, image rotation, Excel, CSV and corrupted files
- LLM extraction against a **mocked** transport: strict schema, invalid JSON, refusals, retries, injection and ungrounded values
- security, storage and the queue modes
- API scenarios: upload, duplicates, conflicts, PDF↔Excel, corrections, batch isolation, storage failure, pagination, rate limits and soft delete

**Frontend:** Vitest covers the components; Playwright covers the real end-to-end flow.

## Known gaps

- LLM extraction was never tested against a real provider. All tests use a mock.
- "Semantic" search is tested with local hashing embeddings, which measure lexical similarity. A real embedding API was not tested.
- No load or concurrency test beyond the 1,000-page PDF.
