"""All-in-One embedded reTB + Reflourished server entrypoint for Android."""

from __future__ import annotations

import asyncio
import gc
import logging
import os
import shutil
import tarfile
import threading
import zipfile
from pathlib import Path

log = logging.getLogger("tb.reflourished.aio")

_started = False
_lock = threading.Lock()
_import_percent = 0
_ota_status = ""
_last_server_error = ""
_latest_apk_version = ""
_apk_download_url = ""
_UNITY_CACHE_EPOCH = "v1.1.9"


def _wipe_unity_cache(data_dir: str, ext_dir: str) -> None:
    """Delete Unity AssetBundle cache directories so updated ENCA banners load cleanly."""
    candidates = [
        Path(data_dir).parent / "cache" / "UnityCache",
        Path(data_dir) / "UnityCache",
    ]
    if ext_dir:
        candidates.append(Path(ext_dir).parent / "cache" / "UnityCache")
        candidates.append(Path(ext_dir) / "UnityCache")
    for cache_dir in candidates:
        if cache_dir.is_dir():
            shutil.rmtree(cache_dir, ignore_errors=True)


def _clear_unity_cache_once(base: str, data_dir: str, ext_dir: str) -> None:
    """Clear stale UnityCache once per APK epoch so new banners (e.g. Melting Pot) appear immediately."""
    marker = Path(base) / "unity_cache_epoch.txt"
    try:
        if marker.is_file() and marker.read_text(encoding="utf-8").strip() == _UNITY_CACHE_EPOCH:
            return
        _wipe_unity_cache(data_dir, ext_dir)
        marker.write_text(_UNITY_CACHE_EPOCH, encoding="utf-8")
    except Exception as exc:
        log.warning("UnityCache one-time clean skipped: %s", exc)


def trim_memory() -> None:
    """Reclaim temporary Python objects under Android memory pressure."""
    try:
        gc.collect()
    except Exception:
        pass


def get_import_percent() -> int:
    return _import_percent


def get_ota_status() -> str:
    return _ota_status


def get_last_error() -> str:
    return _last_server_error


def get_latest_apk_version() -> str:
    return _latest_apk_version


def get_apk_download_url() -> str:
    return _apk_download_url


def _configure_env(data_dir: str, ext_dir: str, gdresources_dir: str = "") -> tuple[str, str]:
    """Configure RETB_* env vars BEFORE any tb_server import."""
    base = os.path.join(data_dir, "retb")
    os.makedirs(os.path.join(base, "logs"), exist_ok=True)
    resolved_gd = _resolve_gdresources_root(gdresources_dir or os.path.join(base, "gdresources"))
    os.makedirs(resolved_gd, exist_ok=True)

    mods_dir = os.path.join(ext_dir or base, "mods")
    try:
        os.makedirs(mods_dir, exist_ok=True)
    except OSError:
        mods_dir = os.path.join(base, "mods")
        os.makedirs(mods_dir, exist_ok=True)

    os.environ["RETB_DB_PATH"] = os.path.join(base, "retb.db")
    os.environ["RETB_GDRESOURCES_PATH"] = resolved_gd
    os.environ["RETB_MODS_PATH"] = mods_dir
    os.environ.setdefault("RETB_THREADPOOL_SIZE", "4")
    _clear_unity_cache_once(base, data_dir, ext_dir)
    os.chdir(base)
    return base, mods_dir


def run_ota_check(data_dir: str, ext_dir: str, default_manifest_url: str = "", gdresources_dir: str = "") -> str:
    """Check remote OTA manifest and download any new/updated mod packs."""
    global _ota_status
    _base, mods_dir = _configure_env(data_dir, ext_dir, gdresources_dir)

    try:
        from tb_server.modules.ota_updater import check_and_apply_ota

        def _cb(msg: str) -> None:
            global _ota_status
            _ota_status = msg

        res = check_and_apply_ota(
            Path(mods_dir),
            manifest_url=default_manifest_url.strip() or None,
            on_status=_cb,
        )
        global _latest_apk_version, _apk_download_url
        _latest_apk_version = str(res.get("latest_apk_version") or "").strip()
        _apk_download_url = str(res.get("apk_download_url") or "").strip()
        updated = res.get("updated") or []
        if updated:
            _ota_status = f"Actualizado: {', '.join(updated)}"
            # Clear stale Unity AssetBundle cache so updated OTA banners load immediately
            _wipe_unity_cache(data_dir, ext_dir)
        else:
            _ota_status = ""
        return str(res.get("status", "ok"))
    except Exception as exc:
        log.warning("OTA boot check skipped: %s", exc)
        _ota_status = ""
        return "error"


def _resolve_gdresources_root(gd_dir: str) -> str:
    """If the user extracted a nested gdresources/gdresources/data_u2017, normalize it."""
    p = Path(gd_dir)
    if (p / "data_u2017").is_dir():
        return str(p)
    if (p / "gdresources" / "data_u2017").is_dir():
        return str(p / "gdresources")
    return str(p)


def start_server(data_dir: str, ext_dir: str, gdresources_dir: str) -> str:
    """Start reTB + Reflourished on 127.0.0.1:8080 inside the game process."""
    global _started
    with _lock:
        if _started:
            return "already running"
        _started = True

    _configure_env(data_dir, ext_dir, gdresources_dir)

    t = threading.Thread(target=_serve, name="reflourished-server", daemon=True)
    t.start()
    return "started"


def _serve() -> None:
    global _last_server_error, _started
    _last_server_error = ""
    try:
        import uvicorn
        from tb_server.app import create_app

        app = create_app()
        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=8080,
            log_level="warning",
            access_log=False,
            limit_concurrency=16,
            loop="asyncio",
        )
        server = uvicorn.Server(config)
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(server.serve())
        finally:
            loop.close()
    except Exception as exc:
        _last_server_error = f"{type(exc).__name__}: {exc}"
        _started = False
        log.exception("Reflourished embedded server crashed")


def _strip_prefix(name: str) -> str | None:
    """Strip any leading folder before data_u2017 / data / icons."""
    norm = name.replace("\\", "/").lstrip("/")
    if not norm or norm.endswith("/") or ".." in norm.split("/"):
        return None
    parts = norm.split("/")
    for anchor in ("data_u2017", "data", "icons"):
        if anchor in parts:
            idx = parts.index(anchor)
            return "/".join(parts[idx:])
    return None


def import_archive_fd(fd: int, dest_dir: str) -> str:
    """Unpack a user-picked gdresources.zip or gdresources.tar from a detached FD.

    Returns empty string on success, or an error message on failure.
    """
    global _import_percent
    _import_percent = 1
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)

    try:
        with os.fdopen(fd, "rb") as raw_fp:
            magic = raw_fp.read(4)
            raw_fp.seek(0)
            if magic[:2] == b"PK":
                return _extract_zip(raw_fp, dest)
            return _extract_tar(raw_fp, dest)
    except Exception as exc:
        log.exception("import_archive_fd failed")
        return str(exc)


def _extract_zip(fp, dest: Path) -> str:
    global _import_percent
    with zipfile.ZipFile(fp, "r") as zf:
        members = zf.infolist()
        total = max(1, len(members))
        extracted = 0
        for idx, info in enumerate(members, 1):
            rel = _strip_prefix(info.filename)
            if rel:
                target = dest / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, target.open("wb") as out:
                    shutil.copyfileobj(src, out, length=1024 * 256)
                extracted += 1
            if idx % 200 == 0 or idx == total:
                _import_percent = max(1, int(idx * 100 / total))
    if not (dest / "data_u2017").is_dir():
        return "El archivo ZIP no contiene la carpeta data_u2017."
    _import_percent = 100
    return ""


def _extract_tar(fp, dest: Path) -> str:
    global _import_percent
    fp.seek(0, os.SEEK_END)
    total_bytes = max(1, fp.tell())
    fp.seek(0)
    with tarfile.open(fileobj=fp, mode="r:*") as tf:
        count = 0
        for member in tf:
            if not member.isfile():
                continue
            rel = _strip_prefix(member.name)
            if not rel:
                continue
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tf.extractfile(member)
            if src is not None:
                with src, target.open("wb") as out:
                    shutil.copyfileobj(src, out, length=1024 * 256)
            count += 1
            if count % 200 == 0:
                _import_percent = max(1, min(99, int(fp.tell() * 100 / total_bytes)))
    if not (dest / "data_u2017").is_dir():
        return "El archivo TAR no contiene la carpeta data_u2017."
    _import_percent = 100
    return ""
