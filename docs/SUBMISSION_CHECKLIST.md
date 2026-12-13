# Submission checklist

| # | Deliverable | Status | Location |
|---|---|---|---|
| 1 | Source code: backend, frontend, scripts | Done | `backend/`, `frontend/`, `scripts/` |
| 2 | README with setup and usage | Done | [README.md](../README.md) |
| 3 | Architecture documentation with diagram | Done | [ARCHITECTURE.md](ARCHITECTURE.md) |
| 4 | Database schema and relationships | Done | [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) |
| 5 | Testing report | Done (reused results; see its gaps section) | [TESTING_REPORT.md](TESTING_REPORT.md) |
| 6 | Evaluation report: accuracy and performance | Done | [EVALUATION_REPORT.md](EVALUATION_REPORT.md), [MODEL_CARD.md](MODEL_CARD.md) |
| 7 | AI usage disclosure | Done | [AI_DISCLOSURE.md](AI_DISCLOSURE.md) |
| 8 | Sample data and expected outcomes | Done | [`demo-assets/`](../demo-assets), [SAMPLE_DATA_GUIDE.md](SAMPLE_DATA_GUIDE.md) |
| 9 | Demo video (5–7 min) | **Script ready, video not recorded yet** | [DEMO_RECORDING_GUIDE.md](DEMO_RECORDING_GUIDE.md), [DEMO_RECORDING_CHECKLIST.md](DEMO_RECORDING_CHECKLIST.md) |

Extras:
- Live deployment on the Render free plan, documented in [RENDER_DEPLOYMENT.md](RENDER_DEPLOYMENT.md)
- [API guide](API_GUIDE.md)
- [Dataset sources](DATASET_SOURCES.md)
- [Feature inventory](DEMO_FEATURE_INVENTORY.md)

## Stated limitations

- **No real LLM was used.** Without an API key, extraction is rule-based (labelled `heuristic-rules`), plus the trained receipt-total model. The LLM and hybrid modes are tested only with a mock.
- **Search is lexical, not semantic.** "Semantic" search uses local hashing embeddings unless an embedding API is configured.
- **Receipts:** line items are not extracted from two-line layouts.
- **Bank statements** are classified, but their transactions are not extracted.
- **Free hosting** sleeps after 15 idle minutes and runs on 0.1 CPU.
