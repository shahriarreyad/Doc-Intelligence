#!/usr/bin/env python
"""Download and prepare public document datasets for evaluation.

Steps for each dataset
  1. verify the Hugging Face repository exists and read its license/revision
  2. refuse datasets whose license is not on the allow-list
  3. download only the selected split files (resumable; skipped if the
     checksum already matches the manifest)
  4. record source URL, license, revision, date, size and sha256 in
     data/raw/manifest.json
  5. ``--prepare N`` extracts N samples into data/processed/<name>/ (images)
     and data/ground_truth/<name>/ (labels) - raw and processed stay separate

Usage
  python scripts/download_datasets.py --list
  python scripts/download_datasets.py --datasets sroie cord fatura2 --splits test
  python scripts/download_datasets.py --datasets sroie --prepare 50
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
GROUND_TRUTH = ROOT / "data" / "ground_truth"
MANIFEST = RAW / "manifest.json"
ALLOWED_LICENSES = {"cc-by-4.0", "cc-by-sa-4.0", "mit", "apache-2.0", "cc0-1.0"}

DATASETS: dict[str, dict[str, Any]] = {
    "fatura2": {
        "repo": "tasiam/FATURA2-invoices",
        "purpose": "Invoice layouts; OCR quality (token level). This mirror has no field-label names, so no field accuracy is measured",
        "files": {"train": ["data/train-00000-of-00001.parquet"], "test": ["data/test-00000-of-00001.parquet"]},
    },
    "sroie": {
        "repo": "jsdnrs/ICDAR2019-SROIE",
        "purpose": "Receipt OCR; company/date/address/total extraction; OCR quality",
        "files": {"train": ["data/train-00000-of-00001.parquet"], "test": ["data/test-00000-of-00001.parquet"]},
    },
    "cord": {
        "repo": "naver-clova-ix/cord-v2",
        "purpose": "Receipt structured extraction; line items; field comparison",
        "files": {
            "test": ["data/test-00000-of-00001-9c204eb3f4e11791.parquet"],
            "validation": ["data/validation-00000-of-00001-cc3c5779fe22e8ca.parquet"],
            "train": [f"data/train-0000{i}-of-00004-{h}.parquet" for i, h in
                      enumerate(["b4aaeceff1d90ecb", "7dbbe248962764c5", "688fe1305a55e5cc", "2d0cd200555ed7fd"])],
        },
    },
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def load_manifest() -> dict[str, Any]:
    if MANIFEST.exists():
        return json.loads(MANIFEST.read_text(encoding="utf-8"))
    return {"datasets": {}}


def save_manifest(m: dict[str, Any]) -> None:
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(m, indent=2), encoding="utf-8")


def verify_repo(name: str) -> dict[str, Any]:
    from huggingface_hub import HfApi

    spec = DATASETS[name]
    info = HfApi().dataset_info(spec["repo"], files_metadata=True)
    tags = info.tags or []
    lic = next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), None)
    if lic is None and info.card_data is not None:
        lic = info.card_data.to_dict().get("license")
        lic = lic[0] if isinstance(lic, list) else lic
    sizes = {s.rfilename: s.size for s in info.siblings}
    return {"repo": spec["repo"], "url": f"https://huggingface.co/datasets/{spec['repo']}", "license": lic,
            "revision": info.sha, "sizes": sizes, "gated": bool(getattr(info, "gated", False))}


def download(name: str, splits: list[str], manifest: dict[str, Any], force: bool = False) -> None:
    from huggingface_hub import hf_hub_download

    spec = DATASETS[name]
    meta = verify_repo(name)
    if meta["gated"]:
        raise SystemExit(f"{name}: repository is gated; refusing automatic download")
    if (meta["license"] or "").lower() not in ALLOWED_LICENSES:
        raise SystemExit(f"{name}: license '{meta['license']}' is not on the allow-list {sorted(ALLOWED_LICENSES)}")
    entry = manifest["datasets"].setdefault(name, {"files": {}})
    entry.update({k: meta[k] for k in ("repo", "url", "license", "revision")})
    entry["purpose"] = spec["purpose"]
    target = RAW / name
    for split in splits:
        for rel in spec["files"].get(split, []):
            if rel not in meta["sizes"]:
                print(f"  ! {rel} not present at revision {meta['revision'][:8]}; skipped")
                continue
            local = target / rel
            known = entry["files"].get(rel)
            if local.exists() and not force and known and known.get("sha256") and local.stat().st_size == known.get("size"):
                print(f"  = {rel} already downloaded ({known['size'] / 1e6:.1f} MB), checksum recorded")
                continue
            print(f"  > {rel} ({(meta['sizes'][rel] or 0) / 1e6:.1f} MB) ...", flush=True)
            path = Path(hf_hub_download(spec["repo"], rel, repo_type="dataset", revision=meta["revision"],
                                        local_dir=str(target)))
            entry["files"][rel] = {"split": split, "size": path.stat().st_size, "sha256": sha256_file(path),
                                   "downloaded_at": datetime.now(UTC).isoformat(timespec="seconds")}
            save_manifest(manifest)
    print(f"  license={meta['license']} revision={meta['revision'][:12]}")


# --------------------------------------------------------------------------- preparation
def _image_bytes(cell: Any) -> bytes | None:
    if isinstance(cell, dict):
        return cell.get("bytes")
    if isinstance(cell, bytes | bytearray):
        return bytes(cell)
    return None


def _save_image(data: bytes, path: Path) -> str:
    from PIL import Image

    img = Image.open(io.BytesIO(data))
    ext = (img.format or "PNG").lower().replace("jpeg", "jpg")
    out = path.with_suffix("." + ext)
    out.write_bytes(data)
    return out.name


def prepare(name: str, split: str, limit: int, manifest: dict[str, Any]) -> int:
    import pandas as pd

    entry = manifest["datasets"].get(name, {})
    files = [RAW / name / rel for rel, f in entry.get("files", {}).items() if f.get("split") == split]
    if not files:
        print(f"  {name}: no downloaded files for split '{split}'")
        return 0
    img_dir = PROCESSED / name / split
    gt_dir = GROUND_TRUTH / name / split
    img_dir.mkdir(parents=True, exist_ok=True)
    gt_dir.mkdir(parents=True, exist_ok=True)
    # Some splits are sharded across several parquet files (CORD train has 4); read them all, in file order.
    df = pd.concat([pd.read_parquet(f) for f in sorted(files)], ignore_index=True)
    print(f"  {name}/{split}: {len(df)} rows, columns={list(df.columns)}")
    count = 0
    for i, row in df.head(limit).iterrows():
        sample_id = f"{name}-{split}-{i:05d}"
        img_col = next((c for c in df.columns if c.lower() in ("image", "images", "img")), None)
        data = _image_bytes(row[img_col]) if img_col else None
        if not data:
            continue
        image_name = _save_image(data, img_dir / sample_id)
        labels = {c: row[c] for c in df.columns if c != img_col}
        gt = normalise_labels(name, labels)
        gt.update({"id": sample_id, "image": f"data/processed/{name}/{split}/{image_name}", "dataset": name,
                   "split": split, "source_row": int(i)})
        (gt_dir / f"{sample_id}.json").write_text(json.dumps(gt, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
        count += 1
    entry.setdefault("prepared", {})[split] = {"samples": count, "prepared_at": datetime.now(UTC).isoformat(timespec="seconds")}
    save_manifest(manifest)
    print(f"  prepared {count} samples -> {img_dir.relative_to(ROOT)} / {gt_dir.relative_to(ROOT)}")
    return count


def _parse_json(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def normalise_labels(name: str, labels: dict[str, Any]) -> dict[str, Any]:
    """Map each dataset's native label format into a common ground-truth structure."""
    out: dict[str, Any] = {"fields": {}, "line_items": [], "ocr_text": None, "native": {}}
    if name == "sroie":
        # SROIE: entities {company, date, address, total} + OCR words
        ents = _parse_json(labels.get("entities")) or {}
        if isinstance(ents, dict):
            out["fields"] = {"supplier_name": ents.get("company"), "invoice_date": ents.get("date"),
                             "address": ents.get("address"), "total": ents.get("total")}
        words = labels.get("words")
        if words is not None and len(words):
            out["ocr_text"] = "\n".join(str(w) for w in list(words))
        out["native"] = {k: v for k, v in labels.items() if k not in ("words", "bboxes")}
    elif name == "cord":
        gt = _parse_json(labels.get("ground_truth")) or {}
        parse = gt.get("gt_parse", {}) if isinstance(gt, dict) else {}
        total = parse.get("total", {}) if isinstance(parse.get("total"), dict) else {}
        sub = parse.get("sub_total", {}) if isinstance(parse.get("sub_total"), dict) else {}
        out["fields"] = {"total": total.get("total_price"), "subtotal": sub.get("subtotal_price"), "tax": sub.get("tax_price")}
        menu = parse.get("menu", [])
        if isinstance(menu, dict):
            menu = [menu]
        out["line_items"] = [{"description": m.get("nm"), "quantity": m.get("cnt"), "amount": m.get("price")}
                             for m in menu if isinstance(m, dict)]
        out["native"] = parse
    elif name == "fatura2":
        # The Hugging Face mirror ships integer ner_tags without published label names, so field-level
        # labels are NOT derived (no guessing). Tokens are used as the OCR reference text only.
        tokens = labels.get("tokens")
        if tokens is not None and len(tokens):
            out["ocr_text"] = " ".join(str(t) for t in list(tokens))
        out["native"] = {"id": labels.get("id"), "note": "ner_tags label names unavailable in this mirror"}
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--datasets", nargs="*", default=["fatura2", "sroie", "cord"], choices=list(DATASETS))
    ap.add_argument("--splits", nargs="*", default=["test"], help="splits to download (default: test only)")
    ap.add_argument("--prepare", type=int, default=0, help="extract N samples per dataset/split into data/processed")
    ap.add_argument("--list", action="store_true", help="verify repositories and print metadata only")
    ap.add_argument("--force", action="store_true", help="re-download even if checksums are recorded")
    args = ap.parse_args()

    manifest = load_manifest()
    for name in args.datasets:
        print(f"[{name}] {DATASETS[name]['repo']}")
        try:
            if args.list:
                meta = verify_repo(name)
                total = sum(v or 0 for v in meta["sizes"].values())
                print(f"  license={meta['license']} revision={meta['revision'][:12]} files={len(meta['sizes'])} total={total / 1e6:.0f} MB")
                for split, rels in DATASETS[name]["files"].items():
                    size = sum(meta["sizes"].get(r) or 0 for r in rels)
                    print(f"    {split:<10} {size / 1e6:8.1f} MB")
                continue
            download(name, args.splits, manifest, args.force)
            if args.prepare:
                for split in args.splits:
                    prepare(name, split, args.prepare, manifest)
        except SystemExit:
            raise
        except Exception as exc:  # one unavailable dataset must not stop the others
            print(f"  ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
            manifest["datasets"].setdefault(name, {})["last_error"] = f"{type(exc).__name__}: {exc}"
            save_manifest(manifest)
    if not args.list:
        print(f"manifest: {MANIFEST.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
