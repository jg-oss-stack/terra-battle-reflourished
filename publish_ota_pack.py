#!/usr/bin/env python3
"""Package a Reflourished mod folder into an OTA .zip + manifest.json entry.

Usage:
  py -3.13 publish_ota_pack.py <mod_folder> --base-url https://github.com/TU_USER/TU_REPO/releases/download/v1.0
"""

from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(1024 * 256), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser(description="Build an OTA mod .zip and update manifest.json")
    ap.add_argument("mod_dir", type=Path, help="Folder containing mod.json (and optional assets/)")
    ap.add_argument(
        "--base-url",
        required=True,
        help="Public base URL where the .zip will be hosted (e.g. GitHub Releases download URL)",
    )
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "ota-release",
        help="Output folder for .zip and manifest.json (default: ./ota-release)",
    )
    ap.add_argument("--apk-version", default="", help="Latest APK version string (e.g. 1.1.2)")
    ap.add_argument("--apk-url", default="", help="Download URL for the latest APK (e.g. Google Drive folder)")
    args = ap.parse_args()

    mod_dir = args.mod_dir.resolve()
    manifest_file = mod_dir / "mod.json"
    if not manifest_file.is_file():
        raise SystemExit(f"ERROR: {manifest_file} not found")

    meta = json.loads(manifest_file.read_text(encoding="utf-8"))
    mod_id = str(meta.get("id") or mod_dir.name)
    version = str(meta.get("version") or "1.0.0")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    zip_name = f"{mod_id}-v{version}.zip"
    zip_path = args.out_dir / zip_name

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(mod_dir.rglob("*")):
            if f.is_file():
                zf.write(f, f.relative_to(mod_dir).as_posix())

    digest = sha256_file(zip_path)
    pack_url = args.base_url.rstrip("/") + "/" + zip_name

    out_manifest = args.out_dir / "manifest.json"
    if out_manifest.is_file():
        doc = json.loads(out_manifest.read_text(encoding="utf-8"))
    else:
        doc = {"schema": 1, "packs": [], "remove": []}

    packs = [p for p in doc.get("packs", []) if p.get("id") != mod_id]
    packs.append({
        "id": mod_id,
        "version": version,
        "url": pack_url,
        "sha256": digest,
        "name": meta.get("name", mod_id),
        "description": meta.get("description", ""),
    })
    doc["packs"] = packs
    if args.apk_version:
        doc["latest_apk_version"] = args.apk_version.strip()
    if args.apk_url:
        doc["apk_download_url"] = args.apk_url.strip()
    out_manifest.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"OK: {zip_path} ({zip_path.stat().st_size} bytes)")
    print(f"SHA-256: {digest}")
    print(f"Updated: {out_manifest}")
    print("Sube ambos archivos (el .zip y manifest.json) a tu GitHub Release / Cloudflare R2.")


if __name__ == "__main__":
    main()
