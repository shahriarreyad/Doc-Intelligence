import pytest

from app.core.errors import AppError
from app.core.security import create_access_token, decode_access_token, hash_password, verify_password
from app.search.embeddings import HashingEmbeddings, chunk_pages, cosine
from app.services.file_validation import safe_filename, validate_upload
from app.storage import LocalStorage, StorageError, make_storage_key


def test_safe_filename_strips_paths_and_specials():
    assert safe_filename("../../etc/passwd") == "passwd"
    assert safe_filename(r"C:\temp\in voice<>.pdf") == "in voice_.pdf"
    assert safe_filename("") == "upload"


@pytest.mark.parametrize("name,data,code", [
    ("a.exe", b"MZ", "unsupported_file_type"),
    ("a.pdf", b"", "empty_file"),
    ("a.pdf", b"\x89PNG\r\n\x1a\n....", "signature_mismatch"),
    ("a.png", b"%PDF-1.4", "signature_mismatch"),
    ("a.csv", b"col\x00\x00\x01binary", "signature_mismatch"),
])
def test_upload_validation_rejects(name, data, code):
    with pytest.raises(AppError) as exc:
        validate_upload(name, data)
    assert exc.value.code == code


def test_upload_validation_accepts_and_hashes():
    vf = validate_upload("Invoice 1.PDF", b"%PDF-1.7\n...")
    assert vf.file_type == "pdf" and vf.extension == "pdf" and len(vf.sha256) == 64


def test_file_size_limit(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "max_upload_mb", 0)
    with pytest.raises(AppError) as exc:
        validate_upload("a.pdf", b"%PDF-1.4 data")
    assert exc.value.code == "file_too_large"


def test_password_hash_and_token_roundtrip():
    h = hash_password("s3cret-pass")
    assert h != "s3cret-pass" and verify_password("s3cret-pass", h) and not verify_password("nope", h)
    tok = create_access_token("user-1")
    assert decode_access_token(tok)["sub"] == "user-1"
    assert decode_access_token(tok + "x") is None


def test_local_storage_roundtrip_and_traversal(tmp_path):
    st = LocalStorage(str(tmp_path))
    key = make_storage_key("pdf")
    assert key.endswith(".pdf") and len(key.split("/")[-1]) == 36
    st.put(key, b"data", "application/pdf")
    assert st.exists(key) and st.get(key) == b"data"
    st.delete(key)
    assert not st.exists(key)
    with pytest.raises(StorageError):
        st.get("../../outside.txt")
    with pytest.raises(StorageError):
        st.get("missing/key.pdf")


def test_hashing_embeddings_and_chunking():
    emb = HashingEmbeddings(64)
    a, b, c = emb.embed(["laptop purchase december", "december laptop purchase order", "catering lunch menu"])
    assert cosine(a, b) > cosine(a, c)
    chunks = chunk_pages([(1, "x" * 4000), (2, "y" * 100)], header="Doc", size=1500, overlap=200)
    assert chunks[0].page_number is None and {c.page_number for c in chunks[1:]} == {1, 2}
    assert all(len(c.content) <= 1500 + 10 for c in chunks)
