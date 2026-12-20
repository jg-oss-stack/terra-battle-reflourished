#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Terra Battle Reflourished — Over-The-Air (OTA) Mod Updater.

Checks a remote ``manifest.json`` (e.g. GitHub Releases / GitHub Raw / R2),
downloads any new or updated mod pack ``.zip`` files, verifies SHA-256 digests,
and atomically extracts them into the external ``mods/`` directory.

Offline-first design:
* Short network timeouts so players without internet never wait.
* Atomic folder replacement so an interrupted download never corrupts mods.
* Supports overriding the manifest URL via ``<mods_dir>/ota_config.json``
  (``{"manifest_url": "https://...", "enabled": true}``).
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger("tb.reflourished.ota")

# Default manifest URL — replace with your own GitHub Raw / Releases URL
# (or override per-device in mods/ota_config.json).
DEFAULT_MANIFEST_URL = ""

CONNECT_TIMEOUT_S = 3.5
DOWNLOAD_TIMEOUT_S = 25.0
MAX_PACK_BYTES = 150 * 1024 * 1024  # 150 MB safety cap per mod zip


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def get_ota_config(mods_dir: Path, fallback_url: str = DEFAULT_MANIFEST_URL) -> dict[str, Any]:
    """Read ``ota_config.json`` from ``mods_dir`` (creating a template if absent)."""
    cfg_path = mods_dir / "ota_config.json"
    cfg = _read_json(cfg_path)
    if not cfg_path.exists():
        template = {
            "enabled": True,
            "manifest_url": fallback_url,
            "_note": "Pon aqui la URL directa a tu manifest.json (GitHub Raw / Releases / Cloudflare R2).",
        }
        try:
            _write_json(cfg_path, template)
        except OSError:
            pass
        cfg = template
    url = str(cfg.get("manifest_url") or fallback_url or "").strip()
    enabled = bool(cfg.get("enabled", True))
    return {"enabled": enabled, "manifest_url": url, "config_path": str(cfg_path)}


def set_ota_config(mods_dir: Path, *, manifest_url: str | None = None, enabled: bool | None = None) -> dict[str, Any]:
    """Update ``ota_config.json`` in ``mods_dir``."""
    cfg_path = mods_dir / "ota_config.json"
    cfg = _read_json(cfg_path)
    if manifest_url is not None:
        cfg["manifest_url"] = manifest_url.strip()
    if enabled is not None:
        cfg["enabled"] = bool(enabled)
    _write_json(cfg_path, cfg)
    return get_ota_config(mods_dir)


def _fetch_bytes(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "TerraBattle-Reflourished-OTA/1.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _download_to_file(url: str, dest: Path, timeout: float) -> str:
    """Download ``url`` to ``dest`` and return its lowercase SHA-256 hex digest."""
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "TerraBattle-Reflourished-OTA/1.0"},
    )
    hasher = hashlib.sha256()
    total = 0
    with urllib.request.urlopen(req, timeout=timeout) as resp, dest.open("wb") as out:
        while True:
            chunk = resp.read(1024 * 64)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_PACK_BYTES:
                raise ValueError(f"Pack exceeds safety limit ({MAX_PACK_BYTES} bytes)")
            hasher.update(chunk)
            out.write(chunk)
    return hasher.hexdigest()


def _safe_extract_mod_zip(zip_path: Path, target_dir: Path) -> None:
    """Extract a mod zip safely into ``target_dir``, handling top-level folder wrapping."""
    with zipfile.ZipFile(zip_path, "r") as zf:
        members = [m for m in zf.infolist() if not m.is_dir()]
        if not members:
            raise ValueError("Mod ZIP is empty")

        # Detect if every file lives under a single top-level directory containing mod.json
        top_dirs = {m.filename.replace("\\", "/").split("/")[0] for m in members}
        strip_top = ""
        if len(top_dirs) == 1:
            candidate = next(iter(top_dirs))
            if any(m.filename.replace("\\", "/") == f"{candidate}/mod.json" for m in members):
                strip_top = candidate + "/"

        target_dir.mkdir(parents=True, exist_ok=True)
        resolved_root = target_dir.resolve()
        for info in members:
            raw_name = info.filename.replace("\\", "/").lstrip("/")
            if strip_top and raw_name.startswith(strip_top):
                raw_name = raw_name[len(strip_top):]
            if not raw_name or ".." in raw_name.split("/"):
                continue
            out_path = (resolved_root / raw_name).resolve()
            if not str(out_path).startswith(str(resolved_root)):
                continue
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, out_path.open("wb") as dst:
                shutil.copyfileobj(src, dst)

    if not (target_dir / "mod.json").is_file():
        raise ValueError("Extracted mod ZIP does not contain mod.json")


def check_and_apply_ota(
    mods_dir: Path,
    *,
    manifest_url: str | None = None,
    on_status: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Check remote ``manifest.json`` and install/update any newer mod packs.

    Never raises on network errors; returns a structured summary dict.
    """
    mods_dir.mkdir(parents=True, exist_ok=True)
    cfg = get_ota_config(mods_dir, fallback_url=manifest_url or DEFAULT_MANIFEST_URL)
    url = (manifest_url or cfg["manifest_url"] or "").strip()

    result: dict[str, Any] = {
        "status": "skipped",
        "manifest_url": url,
        "updated": [],
        "removed": [],
        "up_to_date": [],
        "errors": [],
        "latest_apk_version": "",
        "apk_download_url": "",
    }

    if not cfg["enabled"] or not url:
        result["status"] = "disabled" if not cfg["enabled"] else "unconfigured"
        return result

    if on_status:
        on_status("Buscando actualizaciones OTA…")

    try:
        raw = _fetch_bytes(url, timeout=CONNECT_TIMEOUT_S)
        manifest = json.loads(raw.decode("utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError("manifest.json must be a JSON object")
    except Exception as exc:
        logger.info("OTA check skipped (offline/unreachable): %s", exc)
        result["status"] = "offline"
        result["errors"].append(str(exc))
        return result

    state_path = mods_dir / "ota_installed.json"
    installed: dict[str, dict[str, Any]] = _read_json(state_path)
    result["latest_apk_version"] = str(manifest.get("latest_apk_version") or "").strip()
    result["apk_download_url"] = str(manifest.get("apk_download_url") or "").strip()
    packs = manifest.get("packs") or []
    if not isinstance(packs, list):
        packs = []

    for pack in packs:
        if not isinstance(pack, dict):
            continue
        pack_id = str(pack.get("id") or "").strip()
        version = str(pack.get("version") or "1.0.0").strip()
        pack_url = str(pack.get("url") or "").strip()
        expected_sha = str(pack.get("sha256") or "").strip().lower()
        if not pack_id or not pack_url or "/" in pack_id or "\\" in pack_id or ".." in pack_id:
            continue

        target_dir = mods_dir / pack_id
        prev = installed.get(pack_id) or {}
        same_ver = prev.get("version") == version
        same_sha = (not expected_sha) or (prev.get("sha256") == expected_sha)
        if same_ver and same_sha and (target_dir / "mod.json").is_file():
            result["up_to_date"].append(f"{pack_id}@{version}")
            continue

        if on_status:
            on_status(f"Descargando {pack_id} v{version}…")

        tmp_root = Path(tempfile.mkdtemp(prefix="ota_", dir=str(mods_dir)))
        try:
            zip_file = tmp_root / f"{pack_id}.zip"
            actual_sha = _download_to_file(pack_url, zip_file, timeout=DOWNLOAD_TIMEOUT_S)
            if expected_sha and actual_sha != expected_sha:
                raise ValueError(f"SHA-256 mismatch for {pack_id}: got {actual_sha}, expected {expected_sha}")

            staged_dir = tmp_root / "extracted"
            _safe_extract_mod_zip(zip_file, staged_dir)

            # Atomic swap
            backup_dir = tmp_root / "backup"
            if target_dir.exists():
                target_dir.rename(backup_dir)
            staged_dir.rename(target_dir)

            installed[pack_id] = {"version": version, "sha256": actual_sha, "url": pack_url}
            _write_json(state_path, installed)
            result["updated"].append(f"{pack_id}@{version}")
            logger.info("OTA updated %s -> v%s", pack_id, version)
        except Exception as exc:
            logger.warning("OTA failed for %s: %s", pack_id, exc)
            result["errors"].append(f"{pack_id}: {exc}")
        finally:
            shutil.rmtree(tmp_root, ignore_errors=True)

    # Optional removals declared by manifest ("remove": ["old_event_id"])
    for rem_id in manifest.get("remove") or []:
        rem_id = str(rem_id).strip()
        if not rem_id or "/" in rem_id or "\\" in rem_id or ".." in rem_id:
            continue
        rem_dir = mods_dir / rem_id
        if rem_dir.is_dir():
            shutil.rmtree(rem_dir, ignore_errors=True)
            installed.pop(rem_id, None)
            _write_json(state_path, installed)
            result["removed"].append(rem_id)

    result["status"] = "updated" if (result["updated"] or result["removed"]) else "up_to_date"
    return result
