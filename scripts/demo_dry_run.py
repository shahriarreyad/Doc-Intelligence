#!/usr/bin/env python
"""Run the demo recording sequence against a running DocuMind API and record what actually happens.

Uploads every file in demo-assets/ in the recording order, waits for processing, then exercises
duplicate detection, cross-document comparison, correction + approval and search. The observed
results are written to demo-assets/verified_results.json; the demo guides quote these values.

Usage (API on localhost:8001, ideally the isolated demo database - see docs/DEMO_RECORDING_CHECKLIST.md):
    set DEMO_PASSWORD=<admin password>          (PowerShell: $env:DEMO_PASSWORD="...")
    python scripts/demo_dry_run.py [--api http://localhost:8001] [--email admin@documind.local]   # full rehearsal
    python scripts/demo_dry_run.py --seed       # on a fresh demo database: pre-load 4 files before recording
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "demo-assets"
ORDER = [
    "invoices/sample_invoice_digital.pdf",
    "invoices/sample_invoice_scanned.pdf",
    "receipts/sample_receipt.jpg",
    "receipts/sample_receipt.png",
    "receipts/sample_receipt.tiff",
    "invoices/sample_invoice_inconsistent.pdf",
    "spreadsheets/sample_invoice_ledger.xlsx",
    "spreadsheets/sample_financial_data.csv",
    "invoices/sample_invoice_duplicate.pdf",
    "spreadsheets/sample_invoice_ledger.xls",  # same records as the .xlsx: expected to be flagged as duplicates
]
# uploaded off camera before recording, so the dashboard and review queue already show activity
SEED = [
    "receipts/sample_receipt.png",
    "receipts/sample_receipt.tiff",
    "spreadsheets/sample_financial_data.csv",
    "invoices/sample_invoice_inconsistent.pdf",
]
FIELDS = ("document_type", "invoice_number", "invoice_date", "supplier_name", "customer_name", "currency",
          "subtotal", "tax", "total", "extraction_method", "validation_status", "review_status")


class Api:
    def __init__(self, base: str, email: str, password: str):
        if not base.startswith(("http://", "https://")):
            raise SystemExit("--api must be an http(s) URL")
        self.base = base.rstrip("/") + "/api/v1"
        tok = self.call("POST", "/auth/login", {"email": email, "password": password}, auth=False)["access_token"]
        self.headers = {"Authorization": f"Bearer {tok}"}

    def call(self, method: str, path: str, body: dict | None = None, auth: bool = True, raw: bytes | None = None,
             ctype: str = "application/json"):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        headers = {"content-type": ctype} if data is not None else {}
        if auth:
            headers.update(self.headers)
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)  # noqa: S310 - http(s) checked
        try:
            with urllib.request.urlopen(req, timeout=300) as r:  # noqa: S310
                out = r.read()
                return json.loads(out) if out else None
        except urllib.error.HTTPError as e:
            raise SystemExit(f"{method} {path} -> {e.code} {e.read().decode()[:300]}") from e

    def upload(self, path: Path) -> dict:
        b = uuid.uuid4().hex
        body = (f"--{b}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"{path.name}\"\r\n"
                f"Content-Type: application/octet-stream\r\n\r\n").encode() + path.read_bytes() + f"\r\n--{b}--\r\n".encode()
        return self.call("POST", "/documents/upload", raw=body, ctype=f"multipart/form-data; boundary={b}")["items"][0]

    def wait(self, doc_id: str, limit: float = 600) -> dict:
        t0 = time.time()
        while time.time() - t0 < limit:
            d = self.call("GET", f"/documents/{doc_id}")
            if d["status"] not in ("UPLOADED", "QUEUED", "PROCESSING"):
                d["_seconds"] = round(time.time() - t0, 1)
                return d
            time.sleep(2)
        return {"status": "TIMEOUT"}


def summarise(api: Api, doc_id: str) -> dict:
    res = api.call("GET", f"/documents/{doc_id}/result")
    doc = res["document"]
    out: dict = {"status": doc["status"], "document_class": None, "records": []}
    detail = api.call("GET", f"/documents/{doc_id}")
    out["document_class"] = ((detail.get("metadata") or {}).get("classification") or {}).get("label")
    out["page_count"] = doc.get("page_count")
    for inv in res["invoices"]:
        rec = {k: inv.get(k) for k in FIELDS}
        rec["line_items"] = len(inv.get("line_items") or [])
        rec["issues"] = sorted({(e["rule_id"], e["status"], e.get("field"), e.get("expected"), e.get("actual"))
                                for e in inv.get("validation_errors") or []}, key=str)
        rec["field_status"] = {k: v.get("status") for k, v in ((inv.get("quality") or {}).get("field_status") or {}).items()}
        rec["id"] = inv["id"]
        out["records"].append(rec)
    out["comparisons"] = [{"type": c["comparison_type"], "status": c["status"], "triggered_by": c["triggered_by"],
                           "other": c.get("target_filename") if c["source_document_id"] == doc_id else c.get("source_filename")}
                          for c in res["comparisons"]]
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default="http://localhost:8001")
    ap.add_argument("--email", default="admin@documind.local")
    ap.add_argument("--seed", action="store_true",
                    help="only upload the SEED files (run on a fresh demo database before recording), then stop")
    args = ap.parse_args()
    pw = os.environ.get("DEMO_PASSWORD")
    if not pw:
        sys.exit("set DEMO_PASSWORD to the admin password")
    api = Api(args.api, args.email, pw)
    results: dict = {"api": args.api, "run_at": time.strftime("%Y-%m-%d %H:%M:%S"), "documents": {}, "steps": {}}
    ids: dict[str, str] = {}
    if args.seed:
        for rel in SEED:
            item = api.upload(ASSETS / rel)
            done = api.wait(item["document_id"])
            print(f"seeded {Path(rel).name}: {done['status']}")
        return
    for rel in ORDER:
        item = api.upload(ASSETS / rel)
        name = Path(rel).name
        ids[name] = item["document_id"]
        done = api.wait(item["document_id"])
        results["documents"][name] = {"upload": {k: item.get(k) for k in ("accepted", "duplicate_of", "error")},
                                      "seconds": done.get("_seconds"), **summarise(api, item["document_id"])}
        r = results["documents"][name]
        first = r["records"][0] if r["records"] else {}
        print(f"{name:<34} {r['status']:<13} {done.get('_seconds')}s class={r['document_class']} "
              f"records={len(r['records'])} total={first.get('total')} issues={[i[0] for i in first.get('issues', [])]}")

    # cross-document comparisons (the API picks the matching ledger row automatically)
    for label, src, tgt in (("digital_vs_ledger_xlsx", "sample_invoice_digital.pdf", "sample_invoice_ledger.xlsx"),
                            ("scanned_vs_ledger_xlsx", "sample_invoice_scanned.pdf", "sample_invoice_ledger.xlsx"),
                            ("digital_vs_duplicate_pdf", "sample_invoice_digital.pdf", "sample_invoice_duplicate.pdf")):
        c = api.call("POST", "/verification/compare", {"source_document_id": ids[src], "target_document_id": ids[tgt]})
        results["steps"][label] = {"type": c["comparison_type"], "status": c["status"],
                                   "relationship": c.get("relationship_type"), "strategy": c.get("match_strategy"),
                                   "mismatches": [{k: x.get(k) for k in ("field", "source_value", "target_value", "status")}
                                                  for x in c["results"] if x.get("status") not in ("MATCH", "match")]}
        print(label, c["comparison_type"], c["status"], results["steps"][label]["mismatches"])

    # manual correction + approval on the inconsistent invoice (fix the total to subtotal + tax)
    exp = json.loads((ASSETS / "expected_values.json").read_text(encoding="utf-8"))
    correct_total = exp["invoices"]["sample_invoice_inconsistent.pdf"]["correct_total"]
    doc_id = ids["sample_invoice_inconsistent.pdf"]
    before = summarise(api, doc_id)["records"][0]
    api.call("PATCH", f"/documents/{doc_id}/corrections",
             {"fields": {"total": correct_total}, "reason": "Total corrected to subtotal + tax after checking the paper invoice"})
    after_fix = summarise(api, doc_id)["records"][0]
    api.call("PATCH", f"/documents/{doc_id}/corrections", {"action": "approve", "reason": "Verified against source"})
    after_approve = summarise(api, doc_id)
    results["steps"]["correction_and_approval"] = {
        "before": {k: before[k] for k in ("total", "validation_status", "review_status", "issues")},
        "after_correction": {k: after_fix[k] for k in ("total", "validation_status", "review_status", "issues")},
        "after_approval": {"status": after_approve["status"], "review_status": after_approve["records"][0]["review_status"]},
    }
    print("correction", results["steps"]["correction_and_approval"])

    for label, q in (("keyword_invoice_number", {"q": "HOS-2025-04817"}), ("keyword_supplier", {"q": "Summit Peak"}),
                     ("semantic_catering", {"q": "catering lunch for hospital staff", "mode": "semantic"}),
                     ("filter_min_total", {"min_total": "1500"})):
        r = api.call("GET", "/search?" + urllib.parse.urlencode(q))
        items = r.get("items") or r.get("results") or []
        results["steps"][f"search_{label}"] = {"query": q, "total": r.get("total"),
                                               "top": [i.get("filename") or i.get("original_filename") for i in items[:3]]}
        print("search", label, results["steps"][f"search_{label}"])

    results["steps"]["dashboard"] = api.call("GET", "/analytics/overview")
    (ASSETS / "verified_results.json").write_text(json.dumps(results, indent=1, default=str), encoding="utf-8")
    print("wrote demo-assets/verified_results.json")


if __name__ == "__main__":
    main()
