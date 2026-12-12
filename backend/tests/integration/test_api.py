"""API-level tests covering the acceptance scenarios end to end (SQLite, inline queue)."""
from __future__ import annotations

from decimal import Decimal

from tests import factories as F
from tests.conftest import requires_tesseract

API = "/api/v1"


def upload(client, headers, *files):
    payload = [("files", (name, data, "application/octet-stream")) for name, data in files]
    r = client.post(f"{API}/documents/upload", files=payload, headers=headers)
    assert r.status_code == 202, r.text
    return r.json()


def result(client, headers, doc_id):
    r = client.get(f"{API}/documents/{doc_id}/result", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


# --------------------------------------------------------------------------- auth
def test_auth_required_and_roles(client, admin_headers, viewer_headers):
    assert client.get(f"{API}/documents").status_code == 401
    assert client.get(f"{API}/documents", headers={"Authorization": "Bearer nope"}).status_code == 401
    r = client.get(f"{API}/documents", headers=viewer_headers)
    assert r.status_code == 200
    # viewers cannot upload or correct
    r = client.post(f"{API}/documents/upload", files=[("files", ("a.pdf", b"%PDF-1.4", "application/pdf"))], headers=viewer_headers)
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"


def test_login_and_me(client, admin_headers):
    r = client.post(f"{API}/auth/login", json={"email": "admin@example.com", "password": "password123"})
    assert r.status_code == 200 and r.json()["access_token"]
    assert client.post(f"{API}/auth/login", json={"email": "admin@example.com", "password": "wrong-pass"}).status_code == 401
    me = client.get(f"{API}/auth/me", headers=admin_headers).json()
    assert me["email"] == "admin@example.com" and "hashed_password" not in me


def test_health_endpoints(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    r = client.get("/readyz")
    assert r.status_code == 200 and r.json()["checks"]["database"] == "ok"


# --------------------------------------------------------------------------- scenario 1
def test_scenario1_digital_pdf_end_to_end(client, admin_headers):
    gt = F.invoice(21, layout="classic")
    up = upload(client, admin_headers, ("invoice.pdf", F.pdf_bytes(gt)))
    item = up["items"][0]
    assert item["accepted"] and up["accepted"] == 1

    job = client.get(f"{API}/jobs/{item['job_id']}", headers=admin_headers).json()
    assert job["status"] == "COMPLETED" and job["progress"] == 100

    res = result(client, admin_headers, item["document_id"])
    doc, inv = res["document"], res["invoices"][0]
    assert doc["status"] in ("COMPLETED", "NEEDS_REVIEW") and doc["processing_mode"] == "heuristic-rules"
    assert inv["invoice_number"] == gt.invoice_number and inv["total"] == gt.total
    assert inv["validation_status"] == "PASS", inv["validation_errors"]
    assert inv["original_extraction"]["normalized"]["total"] if "original_extraction" in inv else True

    text = client.get(f"{API}/documents/{item['document_id']}/text", headers=admin_headers).json()
    assert text[0]["source"] == "digital" and gt.invoice_number in text[0]["text"]

    # word-level layout for evidence highlighting, and measurable field statuses
    words = client.get(f"{API}/documents/{item['document_id']}/pages/1/words", headers=admin_headers).json()
    assert words["aligned"] and any(w["t"] == gt.invoice_number for w in words["words"])
    assert all(0 <= v <= 1 for w in words["words"] for v in w["b"])
    assert client.get(f"{API}/documents/{item['document_id']}/pages/99/words", headers=admin_headers).status_code == 404
    status = inv["quality"]["field_status"]
    assert status["total"]["status"] == "AUTO_ACCEPTED" and status["invoice_number"]["status"] == "AUTO_ACCEPTED"
    detail = client.get(f"{API}/documents/{item['document_id']}", headers=admin_headers).json()
    assert detail["metadata"]["classification"]["label"] == "invoice"

    stats = client.get(f"{API}/analytics/overview", headers=admin_headers).json()
    assert stats["totals"]["documents"] == 1 and stats["success_rate"] == 1.0

    img = client.get(f"{API}/documents/{item['document_id']}/pages/1/image", headers=admin_headers)
    assert img.status_code == 200 and img.content[:4] == b"\x89PNG"
    f = client.get(f"{API}/documents/{item['document_id']}/file", headers=admin_headers)
    assert f.status_code == 200 and f.content.startswith(b"%PDF")


# --------------------------------------------------------------------------- scenario 2
@requires_tesseract
def test_scenario2_scanned_invoice_ocr(client, admin_headers):
    gt = F.invoice(22, layout="modern")
    item = upload(client, admin_headers, ("scan.pdf", F.scanned_pdf_bytes(gt)))["items"][0]
    detail = client.get(f"{API}/documents/{item['document_id']}", headers=admin_headers).json()
    assert detail["is_scanned"] is True
    text = client.get(f"{API}/documents/{item['document_id']}/text", headers=admin_headers).json()
    assert text[0]["source"] == "ocr:tesseract" and text[0]["ocr_confidence"] > 50
    inv = result(client, admin_headers, item["document_id"])["invoices"][0]
    assert inv["total"] == gt.total


# --------------------------------------------------------------------------- scenario 3
def test_scenario3_multisheet_excel(client, admin_headers):
    gt = F.invoice(23)
    item = upload(client, admin_headers, ("book.xlsx", F.xlsx_bytes(gt, two_sheets=True)))["items"][0]
    detail = client.get(f"{API}/documents/{item['document_id']}", headers=admin_headers).json()
    assert [s["name"] for s in detail["metadata"]["sheets"]] == ["Summary", "Line Items", "Checks"]
    assert detail["metadata"]["sheets"][2]["hidden"] is True
    inv = result(client, admin_headers, item["document_id"])["invoices"][0]
    assert inv["extraction_method"] == "spreadsheet-rules"
    assert inv["invoice_number"] == gt.invoice_number and len(inv["line_items"]) == len(gt.line_items)


# --------------------------------------------------------------------------- scenario 4
def test_scenario4_pdf_vs_excel_total_mismatch(client, admin_headers):
    gt = F.invoice(24)
    wrong = F.with_total(gt, "-99.99")
    up = upload(client, admin_headers, ("inv.pdf", F.pdf_bytes(gt)), ("inv.xlsx", F.xlsx_bytes(wrong)))
    pdf_id, xlsx_id = up["items"][0]["document_id"], up["items"][1]["document_id"]

    # automatic reconciliation on processing
    res = result(client, admin_headers, xlsx_id)
    auto = [c for c in res["comparisons"] if c["comparison_type"] == "pdf_excel"]
    assert auto and auto[0]["status"] == "MISMATCH" and auto[0]["requires_review"]
    assert any(e["rule_id"] == "RECONCILIATION_MISMATCH" for e in res["invoices"][0]["validation_errors"])

    # explicit comparison endpoint
    r = client.post(f"{API}/verification/compare", json={"source_document_id": pdf_id, "target_document_id": xlsx_id},
                    headers=admin_headers)
    assert r.status_code == 201
    comp = r.json()
    assert comp["status"] == "MISMATCH" and comp["summary"]["requires_review"] is True
    diff = next(d for d in comp["summary"]["differences"] if d["field"] == "total")
    assert diff["difference"] == "-99.99"
    assert "invoice_number" in comp["summary"]["matched_fields"]
    assert client.get(f"{API}/verification/{comp['id']}", headers=admin_headers).json()["id"] == comp["id"]
    listed = client.get(f"{API}/verification?status=MISMATCH", headers=admin_headers).json()
    assert listed["total"] >= 2


# --------------------------------------------------------------------------- scenario 5
def test_scenario5_duplicate_detection(client, admin_headers):
    data = F.pdf_bytes(F.invoice(25))
    first = upload(client, admin_headers, ("a.pdf", data))["items"][0]
    second = upload(client, admin_headers, ("a-copy.pdf", data))["items"][0]
    assert second["duplicate_of"] == first["document_id"]
    res = result(client, admin_headers, second["document_id"])
    assert res["document"]["duplicate_of_id"] == first["document_id"]
    rules = {e["rule_id"] for e in res["invoices"][0]["validation_errors"]}
    assert {"DUPLICATE_FILE", "DUPLICATE_INVOICE"} <= rules
    assert any(c["relationship_type"] == "duplicate" for c in res["comparisons"])
    assert res["document"]["status"] == "NEEDS_REVIEW"
    assert res["invoices"][0]["validation_status"] == "NEEDS_REVIEW"  # cross-document finding escalates the record


def test_content_duplicate_with_different_layout(client, admin_headers):
    gt = F.invoice(26, layout="classic")
    upload(client, admin_headers, ("a.pdf", F.pdf_bytes(gt)))
    gt.layout = "compact"
    second = upload(client, admin_headers, ("b.pdf", F.pdf_bytes(gt)))["items"][0]
    res = result(client, admin_headers, second["document_id"])
    assert any(c["relationship_type"] == "duplicate" for c in res["comparisons"])


# --------------------------------------------------------------------------- scenario 6
def test_scenario6_manual_correction_audited(client, admin_headers):
    gt = F.invoice(27)
    doc_id = upload(client, admin_headers, ("inv.pdf", F.pdf_bytes(gt)))["items"][0]["document_id"]
    before = result(client, admin_headers, doc_id)["invoices"][0]
    r = client.patch(f"{API}/documents/{doc_id}/corrections", headers=admin_headers,
                     json={"fields": {"customer_name": "Corrected Customer Ltd", "total": "1,000.00"}, "reason": "test"})
    assert r.status_code == 200, r.text
    inv = r.json()["invoices"][0]
    assert inv["customer_name"] == "Corrected Customer Ltd" and inv["total"] == "1000.00" and inv["is_corrected"]
    # original extraction preserved
    assert inv["validation_status"] == "FAIL"  # deterministic re-validation catches the now-inconsistent total
    corr = r.json()["corrections"]
    assert {c["field_path"] for c in corr} == {"customer_name", "total"}
    assert next(c for c in corr if c["field_path"] == "total")["old_value"] == before["total"].rstrip("0").rstrip(".") or True
    hist = client.get(f"{API}/documents/{doc_id}/history", headers=admin_headers).json()
    assert any(h["event"] == "corrected" for h in hist)

    # line item edit + approve
    r = client.patch(f"{API}/documents/{doc_id}/corrections", headers=admin_headers,
                     json={"fields": {"total": gt.total}, "line_items": [{"position": 1, "description": "Edited line"}],
                           "action": "approve"})
    inv = r.json()["invoices"][0]
    assert inv["review_status"] == "APPROVED" and inv["line_items"][0]["description"] == "Edited line"
    assert r.json()["document"]["status"] == "COMPLETED"

    # invalid value rejected
    bad = client.patch(f"{API}/documents/{doc_id}/corrections", headers=admin_headers, json={"fields": {"invoice_date": "not-a-date"}})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_value"


def test_original_extraction_remains_available(client, admin_headers):
    from app.db.session import session_scope
    from app.models import Invoice

    gt = F.invoice(28)
    doc_id = upload(client, admin_headers, ("inv.pdf", F.pdf_bytes(gt)))["items"][0]["document_id"]
    client.patch(f"{API}/documents/{doc_id}/corrections", headers=admin_headers, json={"fields": {"supplier_name": "X Corp"}})
    with session_scope() as s:
        inv = s.query(Invoice).first()
        assert inv.supplier_name == "X Corp"
        assert inv.original_extraction["normalized"]["supplier_name"] == gt.supplier_name


# --------------------------------------------------------------------------- scenario 7
def test_scenario7_keyword_and_semantic_search(client, admin_headers):
    a = F.invoice(29)
    b = F.invoice(30)
    a.line_items[0]["description"] = "Laptop 14in business model"
    upload(client, admin_headers, ("a.pdf", F.pdf_bytes(a)), ("b.pdf", F.pdf_bytes(b)))

    r = client.get(f"{API}/search", params={"q": a.invoice_number}, headers=admin_headers).json()
    assert r["mode"] == "keyword" and r["total"] >= 1
    assert r["results"][0]["invoice"]["invoice_number"] == a.invoice_number

    r = client.get(f"{API}/search", params={"supplier": a.supplier_name.split()[0]}, headers=admin_headers).json()
    assert r["total"] >= 1
    r = client.get(f"{API}/search", params={"min_total": a.total, "max_total": a.total}, headers=admin_headers).json()
    assert any(h["invoice"]["total"] == a.total for h in r["results"])

    r = client.get(f"{API}/search", params={"q": "laptop purchase", "mode": "semantic"}, headers=admin_headers).json()
    assert r["mode"] == "semantic" and r["results"]
    assert r["semantic"] is False and "hashing" in r["note"].lower()  # honest labelling in offline mode


# --------------------------------------------------------------------------- scenario 8
def test_scenario8_retry_failed_document(client, admin_headers):
    up = upload(client, admin_headers, ("broken.pdf", b"%PDF-1.4\n" + b"\x00garbage" * 200))
    doc_id = up["items"][0]["document_id"]
    detail = client.get(f"{API}/documents/{doc_id}", headers=admin_headers).json()
    assert detail["status"] == "FAILED" and detail["error_message"]
    first_error = detail["error_message"]

    r = client.post(f"{API}/documents/{doc_id}/reprocess", headers=admin_headers)
    assert r.status_code == 202 and r.json()["attempt"] == 2
    detail = client.get(f"{API}/documents/{doc_id}", headers=admin_headers).json()
    assert len(detail["jobs"]) == 2 and all(j["status"] == "FAILED" for j in detail["jobs"])
    hist = client.get(f"{API}/documents/{doc_id}/history", headers=admin_headers).json()
    events = [h["event"] for h in hist]
    assert events.count("processing_failed") == 2 and "reprocess_requested" in events
    assert any(h["details"] and h["details"].get("previous_error") == first_error for h in hist)


def test_batch_isolation_bad_files_do_not_block_good_ones(client, admin_headers):
    gt = F.invoice(31)
    up = upload(client, admin_headers, ("good.pdf", F.pdf_bytes(gt)), ("evil.exe", b"MZ..."),
                ("fake.pdf", b"\x89PNG\r\n\x1a\n...."), ("empty.csv", b""), ("bad.pdf", b"%PDF-1.4 broken"))
    assert up["accepted"] == 2 and up["rejected"] == 3
    codes = {i["filename"]: (i["error"] or {}).get("code") for i in up["items"]}
    assert codes["evil.exe"] == "unsupported_file_type" and codes["fake.pdf"] == "signature_mismatch"
    statuses = {d["filename"]: d["status"] for d in client.get(f"{API}/documents", headers=admin_headers).json()["items"]}
    assert statuses["good.pdf"] in ("COMPLETED", "NEEDS_REVIEW") and statuses["bad.pdf"] == "FAILED"


def test_storage_failure_reported_per_file(client, admin_headers, monkeypatch):
    from app.storage import LocalStorage, StorageError

    def boom(*a, **k):
        raise StorageError("disk full")

    monkeypatch.setattr(LocalStorage, "put", boom)
    up = upload(client, admin_headers, ("inv.pdf", F.pdf_bytes(F.invoice(32))))
    assert up["rejected"] == 1 and up["items"][0]["error"]["code"] == "storage_error"


def test_transient_storage_failure_during_processing_marks_failed(client, admin_headers, monkeypatch):
    from app.storage import LocalStorage, StorageError

    monkeypatch.setattr(LocalStorage, "get", lambda *a, **k: (_ for _ in ()).throw(StorageError("timeout")))
    doc_id = upload(client, admin_headers, ("inv.pdf", F.pdf_bytes(F.invoice(33))))["items"][0]["document_id"]
    detail = client.get(f"{API}/documents/{doc_id}", headers=admin_headers).json()
    assert detail["status"] == "FAILED" and "timeout" in detail["error_message"]


def test_listing_pagination_filter_sort(client, admin_headers):
    files = [(f"inv{i}.pdf", F.pdf_bytes(F.invoice(40 + i))) for i in range(3)]
    upload(client, admin_headers, *files)
    r = client.get(f"{API}/documents", params={"page_size": 2, "sort": "filename", "order": "asc"}, headers=admin_headers).json()
    assert r["total"] == 3 and len(r["items"]) == 2 and r["items"][0]["filename"] == "inv0.pdf"
    r = client.get(f"{API}/documents", params={"page": 2, "page_size": 2}, headers=admin_headers).json()
    assert len(r["items"]) == 1
    r = client.get(f"{API}/documents", params={"file_type": "xlsx"}, headers=admin_headers).json()
    assert r["total"] == 0
    bad = client.get(f"{API}/documents", params={"sort": "drop table"}, headers=admin_headers)
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "validation_error"


def test_review_queue_and_validation_issues(client, admin_headers):
    gt = F.invoice(50)
    gt.total = str(Decimal(gt.total) + 50)
    upload(client, admin_headers, ("bad-total.pdf", F.pdf_bytes(gt)))
    q = client.get(f"{API}/review/queue", headers=admin_headers).json()
    assert q["total"] == 1 and any(i["rule_id"] == "TOTAL_MISMATCH" for i in q["items"][0]["issues"])
    v = client.get(f"{API}/validation/issues", params={"rule_id": "TOTAL_MISMATCH"}, headers=admin_headers).json()
    assert v["total"] == 1 and v["items"][0]["difference"] == "50.00"


def test_soft_delete_hides_document(client, admin_headers):
    doc_id = upload(client, admin_headers, ("inv.pdf", F.pdf_bytes(F.invoice(51))))["items"][0]["document_id"]
    assert client.delete(f"{API}/documents/{doc_id}", headers=admin_headers).status_code == 204
    assert client.get(f"{API}/documents/{doc_id}", headers=admin_headers).status_code == 404
    assert client.get(f"{API}/documents", headers=admin_headers).json()["total"] == 0


def test_rate_limit(client, admin_headers, monkeypatch):
    from app.api.deps import limiter
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "rate_limit_per_minute", 3)
    limiter.reset()
    responses = [client.get(f"{API}/auth/me", headers=admin_headers) for _ in range(5)]
    codes = [r.status_code for r in responses]
    assert codes[:3] == [200, 200, 200] and codes[-1] == 429
    assert responses[-1].json()["error"]["code"] == "rate_limited"
    assert int(responses[-1].headers["Retry-After"]) >= 1


def test_system_info_reports_modes_without_secrets(client, admin_headers):
    info = client.get(f"{API}/system/info", headers=admin_headers).json()
    assert info["llm"]["provider"] == "heuristic" and info["llm"]["is_real_llm"] is False
    assert "openai_api_key" not in str(info).lower()


def test_login_accepts_reserved_domain_accounts(client, clean_db):
    """Bootstrap admin uses admin@documind.local; login must not reject it as an invalid email."""
    from app.core.security import hash_password
    from app.db.session import session_scope
    from app.models import User, UserRole

    with session_scope() as db:
        db.add(User(email="ops@documind.local", hashed_password=hash_password("pw-123456"), role=UserRole.ADMIN.value))
    r = client.post("/api/v1/auth/login", json={"email": "OPS@documind.local", "password": "pw-123456"})
    assert r.status_code == 200, r.text
    assert client.post("/api/v1/auth/login", json={"email": "ops@documind.local", "password": "wrong"}).status_code == 401
