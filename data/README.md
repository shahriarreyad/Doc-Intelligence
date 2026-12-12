# data/

Everything here except this README and `.gitkeep` files is **gitignored**. Datasets are never committed.

| Folder | Contents | Produced by |
|---|---|---|
| `raw/` | Original public dataset files (parquet) + `manifest.json` (source, license, revision, sha256, size, date) | `scripts/download_datasets.py` |
| `processed/<dataset>/<split>/` | Sample images extracted from the raw files (pipeline input) | `scripts/download_datasets.py --prepare N` |
| `ground_truth/<dataset>/<split>/` | Normalised labels for those samples | `scripts/download_datasets.py --prepare N` |
| `synthetic/<kind>/` | Synthetic documents (PDF, scans, images, XLSX/XLS, CSV, problematic, ledger, large) + `manifest.json` with expected findings | `scripts/generate_invoices.py` |
| `ground_truth/synthetic/` | Exact ground truth for every synthetic invoice | `scripts/generate_invoices.py` |
| `evaluation/` | Scratch space for evaluation runs | `scripts/evaluate.py --out data/evaluation` |

Ground truth is read **only** by `scripts/evaluate.py`, after the pipeline has produced its output. The application never reads anything under `data/`.

All synthetic documents use invented companies, people and addresses, and carry a "SYNTHETIC TEST DOCUMENT" footer. Do not place real customer documents here.
