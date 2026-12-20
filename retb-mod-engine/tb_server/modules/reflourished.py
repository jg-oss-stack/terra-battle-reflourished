#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Terra Battle Reflourished — Modular Content & Balance Mod Engine.

Loads self-contained mod packs (``mod.json`` + optional ``assets/`` overlays)
from two locations in priority order:

1. Bundled Reflourished packs: ``tb_server/data/reflourished/<pack>/``
2. External user mods: ``RETB_MODS_PATH/<pack>/`` (e.g. Android external files
   ``Android/data/com.terrabattle.reflourished.host/files/mods/`` or local PC
   folder), allowing players to drop new events, units, balance patches, and
   custom art without rebuilding the APK.

Every hook is additive and safe: when no mods are enabled, reTB behaves
identically to stock.
"""

from __future__ import annotations

import copy
import io
import json
import logging
import os
import threading
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tb_server.config import DATA_PATH, settings
from tb_server.modules.safe_path import safe_join

logger = logging.getLogger(__name__)

BUNDLED_MODS_DIR = DATA_PATH / "reflourished"


def get_external_mods_dir() -> Path | None:
    """Return the external writable mods directory if configured or derivable."""
    env_dir = os.environ.get("RETB_MODS_PATH", "").strip()
    if env_dir:
        return Path(env_dir)
    # Default next to the SQLite database (writable on both Android and PC).
    try:
        db_parent = Path(settings.db_path).resolve().parent
        return db_parent / "mods"
    except Exception:
        return None


def _state_file_path() -> Path | None:
    """Path to ``mods_state.json`` storing user ON/OFF toggles."""
    try:
        return Path(settings.db_path).resolve().parent / "mods_state.json"
    except Exception:
        return None


@dataclass
class ModPack:
    """One discovered Reflourished mod pack."""

    mod_id: str
    name: str
    version: str
    author: str
    description: str
    path: Path
    source: str  # "bundled" or "external"
    enabled: bool = True
    priority: int = 100
    raw: dict[str, Any] = field(default_factory=dict)

    def summary(self) -> dict[str, Any]:
        """Return a JSON-serializable summary for the Mod Manager UI."""
        units_patch = self.raw.get("units_patch") or {}
        return {
            "id": self.mod_id,
            "name": self.name,
            "version": self.version,
            "author": self.author,
            "description": self.description,
            "source": self.source,
            "enabled": self.enabled,
            "priority": self.priority,
            "counts": {
                "chrInfos": len(units_patch.get("chrInfos") or []),
                "chrdata": len(units_patch.get("chrdata") or []),
                "skills": len(self.raw.get("skills_patch") or []),
                "enemies": len(self.raw.get("enemies_patch") or []),
                "buddies": len(self.raw.get("buddies_patch") or []),
                "holiday_events": len(self.raw.get("holiday_events") or []),
                "pact_groups": len((self.raw.get("pact_events") or {}).get("groups") or []),
                "exchange_offers": len((self.raw.get("exchange_overrides") or {}).get("permanent") or []),
                "event_flags": len(self.raw.get("event_flags") or {}),
                "news": len(self.raw.get("news") or []),
            },
        }


class ReflourishedModManager:
    """Singleton registry that discovers, merges, and serves Reflourished mods."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._loaded = False
        self._mods: list[ModPack] = []
        self._cached_patch_zip: bytes | None = None
        self._cached_base_len: int = -1

    def _read_toggle_state(self) -> dict[str, bool]:
        path = _state_file_path()
        if path is None or not path.is_file():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {str(k): bool(v) for k, v in data.items()}
        except Exception as exc:
            logger.warning("Reflourished: could not read %s: %s", path, exc)
        return {}

    def _write_toggle_state(self, state: dict[str, bool]) -> None:
        path = _state_file_path()
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception as exc:
            logger.warning("Reflourished: could not write %s: %s", path, exc)

    def ensure_external_dir(self) -> Path | None:
        """Create the external mods folder (with a README) if writable."""
        ext = get_external_mods_dir()
        if ext is None:
            return None
        try:
            ext.mkdir(parents=True, exist_ok=True)
            readme = ext / "README.txt"
            if not readme.exists():
                readme.write_text(
                    "Terra Battle Reflourished - External Mods Folder\n"
                    "================================================\n"
                    "Drop any mod folder containing a mod.json here.\n"
                    "Optional subfolders inside a mod:\n"
                    "  assets/gdresources/<path>  -> overrides /gdresources/<path>\n"
                    "  assets/banners/<name>.png  -> overrides /public_data/banners/<name>.png\n"
                    "Manage mods live at: http://127.0.0.1:8080/reflourished\n",
                    encoding="utf-8",
                )
        except Exception as exc:
            logger.debug("Reflourished: external mods dir not writable (%s): %s", ext, exc)
        return ext

    def load(self) -> list[ModPack]:
        """Scan bundled and external mod directories and populate the registry."""
        with self._lock:
            toggles = self._read_toggle_state()
            discovered: dict[str, ModPack] = {}

            roots: list[tuple[str, Path]] = []
            if BUNDLED_MODS_DIR.is_dir():
                roots.append(("bundled", BUNDLED_MODS_DIR))
            ext = self.ensure_external_dir()
            if ext is not None and ext.is_dir():
                roots.append(("external", ext))

            for source, root in roots:
                for entry in sorted(root.iterdir()):
                    if not entry.is_dir():
                        continue
                    manifest = entry / "mod.json"
                    if not manifest.is_file():
                        continue
                    try:
                        raw = json.loads(manifest.read_text(encoding="utf-8"))
                        if not isinstance(raw, dict):
                            continue
                    except Exception as exc:
                        logger.warning("Reflourished: skipping invalid %s: %s", manifest, exc)
                        continue
                    mod_id = str(raw.get("id") or entry.name)
                    default_enabled = bool(raw.get("enabled", True))
                    enabled = toggles.get(mod_id, default_enabled)
                    pack = ModPack(
                        mod_id=mod_id,
                        name=str(raw.get("name") or mod_id),
                        version=str(raw.get("version") or "1.0.0"),
                        author=str(raw.get("author") or "Reflourished"),
                        description=str(raw.get("description") or ""),
                        path=entry,
                        source=source,
                        enabled=enabled,
                        priority=int(raw.get("priority", 100 if source == "bundled" else 200)),
                        raw=raw,
                    )
                    # External mod with same id overrides bundled mod unless
                    # the bundled mod is strictly newer (e.g. fresh APK install
                    # over an older cached OTA copy).
                    prev = discovered.get(mod_id)
                    if prev is not None and source == "external" and prev.source == "bundled":
                        def _vtuple(v: str) -> tuple[int, ...]:
                            return tuple(int(p) if p.isdigit() else 0 for p in v.split("."))
                        if _vtuple(pack.version) < _vtuple(prev.version):
                            logger.info(
                                "Reflourished: keeping newer bundled %s@%s over external@%s",
                                mod_id, prev.version, pack.version,
                            )
                            continue
                    discovered[mod_id] = pack

            self._mods = sorted(discovered.values(), key=lambda m: (m.priority, m.mod_id))
            self._cached_patch_zip = None
            self._loaded = True
            active_names = [f"{m.mod_id}@{m.version}" for m in self._mods if m.enabled]
            logger.info(
                "Reflourished: loaded %d mod(s) (%d active: %s)",
                len(self._mods),
                len(active_names),
                ", ".join(active_names) or "none",
            )
            return list(self._mods)

    def _ensure_loaded(self) -> None:
        if not self._loaded:
            self.load()

    def all_mods(self) -> list[ModPack]:
        """Return all discovered mods (enabled and disabled)."""
        with self._lock:
            self._ensure_loaded()
            return list(self._mods)

    def active_mods(self) -> list[ModPack]:
        """Return enabled mods in priority order."""
        with self._lock:
            self._ensure_loaded()
            return [m for m in self._mods if m.enabled]

    def set_enabled(self, mod_id: str, enabled: bool) -> bool:
        """Toggle a mod ON or OFF and persist the choice."""
        with self._lock:
            self._ensure_loaded()
            found = False
            for mod in self._mods:
                if mod.mod_id == mod_id:
                    mod.enabled = bool(enabled)
                    found = True
                    break
            if not found:
                return False
            toggles = self._read_toggle_state()
            toggles[mod_id] = bool(enabled)
            self._write_toggle_state(toggles)
            self._cached_patch_zip = None
            return True

    def invalidate_cache(self) -> None:
        """Drop the cached rebuilt patchData.zip."""
        with self._lock:
            self._cached_patch_zip = None

    # ------------------------------------------------------------------
    # 1. patchData.zip dynamic patching (units, skills, enemies, buddies)
    # ------------------------------------------------------------------
    def get_patchdata_zip(self, base_zip_bytes: bytes) -> bytes:
        """Return ``patchData.zip`` with all active mod patches applied."""
        with self._lock:
            self._ensure_loaded()
            active = [m for m in self._mods if m.enabled]
            if not active:
                return base_zip_bytes
            if self._cached_patch_zip is not None and self._cached_base_len == len(base_zip_bytes):
                return self._cached_patch_zip

            has_patch = any(
                m.raw.get("units_patch")
                or m.raw.get("skills_patch")
                or m.raw.get("enemies_patch")
                or m.raw.get("buddies_patch")
                or (m.raw.get("qol") or {}).get("enemy_exp_multiplier")
                for m in active
            )
            if not has_patch:
                self._cached_patch_zip = base_zip_bytes
                self._cached_base_len = len(base_zip_bytes)
                return base_zip_bytes

            try:
                rebuilt = self._rebuild_patch_zip(base_zip_bytes, active)
                self._cached_patch_zip = rebuilt
                self._cached_base_len = len(base_zip_bytes)
                return rebuilt
            except Exception as exc:
                logger.exception("Reflourished: patchData.zip rebuild failed, serving stock: %s", exc)
                return base_zip_bytes

    def _rebuild_patch_zip(self, base_zip_bytes: bytes, active: list[ModPack]) -> bytes:
        with zipfile.ZipFile(io.BytesIO(base_zip_bytes), "r") as zin:
            if "patchRawData.json" not in zin.namelist():
                return base_zip_bytes
            data = json.loads(zin.read("patchRawData.json").decode("utf-8"))

        chr_db = data.setdefault("chrDatabase", {})
        chr_infos: list[dict[str, Any]] = chr_db.setdefault("chrInfos", [])
        chr_data: list[dict[str, Any]] = chr_db.setdefault("chrdata", [])
        skill_types: list[Any] = data.setdefault("skillData", {}).setdefault("types", [])
        enemy_list: list[Any] = data.setdefault("enemyData", {}).setdefault("data", [])
        buddies_list: list[Any] = data.setdefault("buddyData", {}).setdefault("buddies", [])

        chr_info_idx = {
            item["chrID"]: idx
            for idx, item in enumerate(chr_infos)
            if isinstance(item, dict) and "chrID" in item
        }
        chr_data_idx = {
            item["chrID"]: idx
            for idx, item in enumerate(chr_data)
            if isinstance(item, dict) and "chrID" in item
        }
        enemy_idx = {
            item["chrID"]: idx
            for idx, item in enumerate(enemy_list)
            if isinstance(item, dict) and "chrID" in item
        }

        patched_counts = {"chrInfos": 0, "chrdata": 0, "skills": 0, "enemies": 0, "buddies": 0}

        for mod in active:
            units_patch = mod.raw.get("units_patch") or {}

            # Patch or add chrInfos (by chrID, optional clone_from)
            for entry in units_patch.get("chrInfos") or []:
                if not isinstance(entry, dict) or "chrID" not in entry:
                    continue
                cid = int(entry["chrID"])
                patch_fields = {k: v for k, v in entry.items() if k != "clone_from"}
                if cid in chr_info_idx:
                    chr_infos[chr_info_idx[cid]].update(patch_fields)
                else:
                    clone_from = entry.get("clone_from")
                    base = copy.deepcopy(chr_infos[chr_info_idx[int(clone_from)]]) if clone_from in chr_info_idx else {}
                    base.update(patch_fields)
                    chr_info_idx[cid] = len(chr_infos)
                    chr_infos.append(base)
                patched_counts["chrInfos"] += 1

            # Patch or add chrdata (job/unit stats by chrID, optional clone_from)
            for entry in units_patch.get("chrdata") or []:
                if not isinstance(entry, dict) or "chrID" not in entry:
                    continue
                cid = int(entry["chrID"])
                patch_fields = {k: v for k, v in entry.items() if k != "clone_from"}
                if cid in chr_data_idx:
                    chr_data[chr_data_idx[cid]].update(patch_fields)
                else:
                    clone_from = entry.get("clone_from")
                    base = copy.deepcopy(chr_data[chr_data_idx[int(clone_from)]]) if clone_from in chr_data_idx else {}
                    base.update(patch_fields)
                    chr_data_idx[cid] = len(chr_data)
                    chr_data.append(base)
                patched_counts["chrdata"] += 1

            # Patch or extend skillData.types (indexed by skill ID)
            for entry in mod.raw.get("skills_patch") or []:
                if not isinstance(entry, dict) or "id" not in entry:
                    continue
                sid = int(entry["id"])
                if sid < 0:
                    continue
                while len(skill_types) <= sid:
                    skill_types.append(None)
                patch_fields = {k: v for k, v in entry.items() if k not in ("id", "clone_from")}
                if isinstance(skill_types[sid], dict):
                    skill_types[sid].update(patch_fields)
                else:
                    clone_from = entry.get("clone_from")
                    base = (
                        copy.deepcopy(skill_types[int(clone_from)])
                        if isinstance(clone_from, int)
                        and 0 <= clone_from < len(skill_types)
                        and isinstance(skill_types[clone_from], dict)
                        else {}
                    )
                    base.update(patch_fields)
                    skill_types[sid] = base
                patched_counts["skills"] += 1

            # Patch or add enemyData.data (by chrID)
            for entry in mod.raw.get("enemies_patch") or []:
                if not isinstance(entry, dict) or "chrID" not in entry:
                    continue
                eid = int(entry["chrID"])
                patch_fields = {k: v for k, v in entry.items() if k != "clone_from"}
                if eid in enemy_idx:
                    enemy_list[enemy_idx[eid]].update(patch_fields)
                else:
                    clone_from = entry.get("clone_from")
                    base = copy.deepcopy(enemy_list[enemy_idx[int(clone_from)]]) if clone_from in enemy_idx else {}
                    base.update(patch_fields)
                    enemy_idx[eid] = len(enemy_list)
                    enemy_list.append(base)
                patched_counts["enemies"] += 1

            # Append or patch buddies
            for entry in mod.raw.get("buddies_patch") or []:
                if isinstance(entry, dict):
                    buddies_list.append(copy.deepcopy(entry))
                    patched_counts["buddies"] += 1

        # Global enemy EXP multiplier (fast character leveling in every battle & Metal Zone)
        exp_mult = self.qol_enemy_exp_multiplier()
        if exp_mult > 1.0:
            boosted = 0
            for enemy in enemy_list:
                if isinstance(enemy, dict) and isinstance(enemy.get("EXP"), (int, float)) and enemy["EXP"] > 0:
                    enemy["EXP"] = int(round(enemy["EXP"] * exp_mult))
                    boosted += 1
            patched_counts["enemies_exp_boosted"] = boosted

        out_buf = io.BytesIO()
        payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        with zipfile.ZipFile(out_buf, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            zout.writestr("patchRawData.json", payload)
        rebuilt = out_buf.getvalue()
        logger.info(
            "Reflourished: rebuilt patchData.zip (%d bytes) — patches: %s",
            len(rebuilt),
            patched_counts,
        )
        return rebuilt

    # ------------------------------------------------------------------
    # 2. Server GameData overrides (gacha, events, trading post, jobs)
    # ------------------------------------------------------------------
    def apply_to_game_data_dicts(self, raw_files: dict[str, Any]) -> None:
        """Mutate raw JSON dicts loaded by ``GameData.load_from_disk`` in place."""
        active = self.active_mods()
        if not active:
            return

        gacha = raw_files.get("gacha_pools.json")
        holiday = raw_files.get("holiday_events.json")
        pact = raw_files.get("pact_events.json")
        exchange = raw_files.get("exchange_catalog.json")
        chr_to_jobs = raw_files.get("chr_to_jobs.json")
        addjob = raw_files.get("addjob_costs.json")
        rebirth = raw_files.get("rebirth_map.json")

        for mod in active:
            # --- Gacha overrides (banner rates, pool additions, custom event) ---
            g_ov = mod.raw.get("gacha_overrides") or {}
            if isinstance(gacha, dict) and isinstance(g_ov, dict):
                banners = gacha.get("banners") or {}
                for bname, bpatch in (g_ov.get("banners") or {}).items():
                    if bname not in banners or not isinstance(bpatch, dict):
                        continue
                    if isinstance(bpatch.get("rates"), dict):
                        banners[bname]["rates"] = copy.deepcopy(bpatch["rates"])
                        # Keep pact_events holiday partial rate overrides normalized to 1.0
                        if isinstance(pact, dict) and bname in (pact.get("banners") or []):
                            for hol in pact.get("holidays") or []:
                                h_rates = hol.get("rates") if isinstance(hol, dict) else None
                                if not isinstance(h_rates, dict) or not h_rates:
                                    continue
                                merged = {**banners[bname]["rates"], **h_rates}
                                diff = sum(merged.values()) - 1.0
                                if abs(diff) > 1e-6:
                                    rem_key = "5+4" if "5+4" in h_rates else next(iter(h_rates))
                                    h_rates[rem_key] = round(max(0.0, float(h_rates[rem_key]) - diff), 6)
                    if isinstance(bpatch.get("add_to_pool"), dict):
                        pool = banners[bname].setdefault("pool", {})
                        for rarity, cids in bpatch["add_to_pool"].items():
                            rkey = str(rarity)
                            bucket = pool.setdefault(rkey, [])
                            for cid in cids:
                                if int(cid) not in bucket:
                                    bucket.append(int(cid))
                    if isinstance(bpatch.get("featured"), dict):
                        banners[bname]["featured"] = copy.deepcopy(bpatch["featured"])
                    if isinstance(bpatch.get("guarantee"), dict):
                        banners[bname]["guarantee"] = copy.deepcopy(bpatch["guarantee"])
                if isinstance(g_ov.get("event"), dict):
                    gacha["event"] = copy.deepcopy(g_ov["event"])

            # --- Holiday / Trading Post Events ---
            h_events = mod.raw.get("holiday_events") or []
            if isinstance(holiday, dict) and isinstance(h_events, list) and h_events:
                existing = holiday.setdefault("events", [])
                by_key = {e.get("key"): idx for idx, e in enumerate(existing) if isinstance(e, dict)}
                # Track occupied (month, day) pairs to prevent Pydantic overlap crash
                occupied: set[tuple[int, int]] = set()
                for ex in existing:
                    if not isinstance(ex, dict):
                        continue
                    rec = ex.get("recurring")
                    if isinstance(rec, dict):
                        m, d, days = int(rec.get("month", 1)), int(rec.get("day", 1)), int(rec.get("days", 1))
                        for off in range(days):
                            occupied.add((m, d + off))
                for ev in h_events:
                    if not isinstance(ev, dict) or not ev.get("key"):
                        continue
                    ev_copy = copy.deepcopy(ev)
                    rec = ev_copy.get("recurring")
                    if isinstance(rec, dict):
                        m, d, days = int(rec.get("month", 1)), int(rec.get("day", 1)), max(1, int(rec.get("days", 1)))
                        needed = {(m, d + off) for off in range(days)}
                        if ev_copy["key"] not in by_key and (needed & occupied):
                            # Shift to a guaranteed free slot in months 2..11 (days 1..25)
                            placed = False
                            for fm in range(2, 12):
                                for fd in range(1, 26):
                                    cand = {(fm, fd + off) for off in range(days)}
                                    if not (cand & occupied):
                                        ev_copy["recurring"] = {"month": fm, "day": fd, "days": days}
                                        needed = cand
                                        placed = True
                                        break
                                if placed:
                                    break
                        occupied |= needed
                    if ev_copy["key"] in by_key:
                        existing[by_key[ev_copy["key"]]] = ev_copy
                    else:
                        by_key[ev_copy["key"]] = len(existing)
                        existing.append(ev_copy)
                if mod.raw.get("force_holiday_event"):
                    holiday["_force_event"] = str(mod.raw["force_holiday_event"])

            # --- Pact Rotation Events ---
            p_ov = mod.raw.get("pact_events") or {}
            if isinstance(pact, dict) and isinstance(p_ov, dict):
                rot = pact.get("rotation")
                if isinstance(rot, dict) and isinstance(p_ov.get("groups"), list):
                    groups = rot.setdefault("groups", [])
                    for grp in p_ov["groups"]:
                        if isinstance(grp, dict) and grp.get("ids"):
                            groups.insert(0, copy.deepcopy(grp))
                if p_ov.get("force_event"):
                    pact["_force_event"] = str(p_ov["force_event"])

            # --- Trading Post Exchange Catalog ---
            ex_ov = mod.raw.get("exchange_overrides") or {}
            if isinstance(exchange, dict) and isinstance(ex_ov, dict):
                if isinstance(ex_ov.get("permanent"), list):
                    perm = exchange.setdefault("permanent", [])
                    for item in ex_ov["permanent"]:
                        if isinstance(item, dict):
                            perm.append(copy.deepcopy(item))

            # --- Character job maps / addjob / rebirth for custom units ---
            if isinstance(chr_to_jobs, dict) and isinstance(mod.raw.get("chr_to_jobs"), dict):
                for k, v in mod.raw["chr_to_jobs"].items():
                    chr_to_jobs[str(k)] = copy.deepcopy(v)
            if isinstance(addjob, dict) and isinstance(mod.raw.get("addjob_costs"), dict):
                for k, v in mod.raw["addjob_costs"].items():
                    addjob[str(k)] = copy.deepcopy(v)
            if isinstance(rebirth, dict) and isinstance(mod.raw.get("rebirth_map"), dict):
                for k, v in mod.raw["rebirth_map"].items():
                    rebirth[str(k)] = copy.deepcopy(v)

        # Apply Trading Post price scaling once across all sets & holiday events
        price_scale = self.qol_trading_post_price_scale()
        max_core = self.qol_trading_post_max_core_cost()
        if price_scale < 1.0 or max_core > 0:
            def _discount_entries(entries: list[Any]) -> None:
                for entry in entries:
                    if not isinstance(entry, dict):
                        continue
                    cost_items = entry.get("items")
                    if not isinstance(cost_items, list):
                        continue
                    for pair in cost_items:
                        if isinstance(pair, list) and len(pair) == 2 and int(pair[0]) == 181:
                            amt = int(pair[1])
                            if amt >= 300:
                                new_amt = max(1, int(round(amt * price_scale)))
                                if max_core > 0:
                                    new_amt = min(new_amt, max_core)
                                pair[1] = new_amt

            if isinstance(exchange, dict):
                for s in exchange.get("sets") or []:
                    if isinstance(s, list):
                        _discount_entries(s)
            if isinstance(holiday, dict):
                for ev in holiday.get("events") or []:
                    if isinstance(ev, dict) and isinstance(ev.get("entries"), list):
                        _discount_entries(ev["entries"])

        # --- Stage Luck Treasure Chest (LTC) Overrides ---
        ltc = raw_files.get("ltc_pools_by_stage.json")
        if isinstance(ltc, dict):
            for mod in active:
                ltc_ov = mod.raw.get("ltc_overrides")
                if not isinstance(ltc_ov, dict):
                    continue
                for stage_key, stage_data in ltc_ov.items():
                    if not isinstance(stage_data, dict):
                        continue
                    if stage_key.endswith("-*"):
                        prefix = stage_key[:-1]
                        matched = set(k for k in ltc.keys() if k.startswith(prefix))
                        matched |= {f"{prefix}{sec}" for sec in range(0, 15)}
                        for mk in matched:
                            ltc[mk] = copy.deepcopy(stage_data)
                    else:
                        ltc[str(stage_key)] = copy.deepcopy(stage_data)

    # ------------------------------------------------------------------
    # 3. Custom Event Flags & In-Game News
    # ------------------------------------------------------------------
    def extra_event_flags(self) -> dict[str, dict[str, Any]]:
        """Return merged custom ``eventFlags`` entries from active mods."""
        out: dict[str, dict[str, Any]] = {}
        for mod in self.active_mods():
            ef = mod.raw.get("event_flags") or {}
            if not isinstance(ef, dict):
                continue
            for key, val in ef.items():
                if isinstance(val, dict) and "name" in val:
                    out[str(key)] = copy.deepcopy(val)
                else:
                    out[str(key)] = {"name": str(key), "value": val}
        return out

    def extra_news_entries(self) -> list[dict[str, Any]]:
        """Return custom in-game News entries from active mods (newest first)."""
        entries: list[dict[str, Any]] = []
        for mod in self.active_mods():
            for item in mod.raw.get("news") or []:
                if isinstance(item, dict) and item.get("title"):
                    entries.append(copy.deepcopy(item))
        return entries

    # ------------------------------------------------------------------
    # 4. Asset & Banner Overlays (custom art without touching base pack)
    # ------------------------------------------------------------------
    def resolve_asset_override(self, asset_path: str) -> Path | None:
        """Check active mods (highest priority first) for a ``gdresources`` file."""
        for mod in reversed(self.active_mods()):
            root = mod.path / "assets" / "gdresources"
            if not root.is_dir():
                continue
            candidate = safe_join(root, asset_path)
            if candidate is not None and candidate.is_file():
                return candidate
        return None

    def resolve_banner_override(self, requested: str, stem: str) -> Path | None:
        """Check active mods (highest priority first) for a custom Pact banner PNG."""
        for mod in reversed(self.active_mods()):
            root = mod.path / "assets" / "banners"
            if not root.is_dir():
                continue
            for name in dict.fromkeys((requested, stem)):
                candidate = safe_join(root, f"{name}.png")
                if candidate is not None and candidate.is_file():
                    return candidate
        return None


    # ------------------------------------------------------------------
    # 5. QoL flags & server_settings overrides (Collabs, EXP, Hide Ads)
    # ------------------------------------------------------------------
    def _qol_value(self, key: str, default: Any) -> Any:
        val = default
        for mod in self.active_mods():
            qol = mod.raw.get("qol")
            if isinstance(qol, dict) and key in qol:
                val = qol[key]
        return val

    def qol_hide_ad_buttons(self) -> bool:
        """Whether rewarded-video 'Watch Video' buttons should be hidden."""
        return bool(self._qol_value("hide_ad_buttons", False))

    def qol_enemy_exp_multiplier(self) -> float:
        """Multiplier applied to every enemy's EXP in patchData.zip."""
        try:
            return max(1.0, float(self._qol_value("enemy_exp_multiplier", 1.0)))
        except (TypeError, ValueError):
            return 1.0

    def qol_buddy_exp_multiplier(self) -> float:
        """Multiplier applied when strengthening companions (buddies)."""
        try:
            return max(1.0, float(self._qol_value("buddy_exp_multiplier", 1.0)))
        except (TypeError, ValueError):
            return 1.0

    def qol_summative_luck_cap(self) -> int:
        """Summative team Luck cap (e.g. 50 = 100% chest scale; 0 = stock average)."""
        try:
            return max(0, int(self._qol_value("summative_luck_cap", 0)))
        except (TypeError, ValueError):
            return 0

    def qol_trading_post_daily_rotation(self) -> bool:
        """Rotate Trading Post sets & stock every 24h instead of weekly."""
        return bool(self._qol_value("trading_post_daily_rotation", False))

    def qol_trading_post_rotation_seconds(self) -> int:
        """Custom Trading Post rotation interval in seconds (0 = use daily/weekly default)."""
        try:
            secs = int(self._qol_value("trading_post_rotation_seconds", 0))
            if secs > 0:
                return max(60, secs)
        except (TypeError, ValueError):
            pass
        return 86400 if self.qol_trading_post_daily_rotation() else 0

    def qol_trading_post_price_scale(self) -> float:
        """Multiplier for expensive (>=300 Animata Core) Trading Post items."""
        try:
            return max(0.05, min(1.0, float(self._qol_value("trading_post_price_scale", 1.0))))
        except (TypeError, ValueError):
            return 1.0

    def qol_trading_post_max_core_cost(self) -> int:
        """Hard cap for Animata Core costs in the Trading Post (0 = no cap)."""
        try:
            return max(0, int(self._qol_value("trading_post_max_core_cost", 0)))
        except (TypeError, ValueError):
            return 0

    def qol_free_stamina_refill(self) -> bool:
        """Whether Shop -> Restore Stamina is completely free (0 Energy)."""
        return bool(self._qol_value("free_stamina_refill", False))

    def qol_free_energy_per_refill(self) -> int:
        """Free Energy granted when tapping Restore Stamina / Buy Energy (0 = none)."""
        try:
            return max(0, int(self._qol_value("free_energy_per_refill", 0)))
        except (TypeError, ValueError):
            return 0

    def qol_daily_compensation_energy(self) -> int:
        """Override Daily Compensation inbox gift Energy (0 = stock default)."""
        try:
            return max(0, int(self._qol_value("daily_compensation_energy", 0)))
        except (TypeError, ValueError):
            return 0

    def qol_shared_job_levels(self) -> bool:
        """Keep all unlocked jobs synced to the character's highest level (never reset to Lv.1)."""
        return bool(self._qol_value("shared_job_levels", False))

    def qol_min_character_level(self) -> int:
        """Minimum level floor for all characters (e.g. 25 = companions unlocked from start)."""
        try:
            return max(0, min(90, int(self._qol_value("min_character_level", 0))))
        except (TypeError, ValueError):
            return 0

    def qol_sb_gain_multiplier(self) -> int:
        """Multiplier for in-battle Skill Boost gains (e.g. 10 turns +0.1% into +1.0%)."""
        try:
            return max(1, int(self._qol_value("sb_gain_multiplier", 1)))
        except (TypeError, ValueError):
            return 1

    def qol_luck_gain_multiplier(self) -> int:
        """Multiplier for battle-end Luck gains (e.g. 10 turns +0.1 into +1.0)."""
        try:
            return max(1, int(self._qol_value("luck_gain_multiplier", 1)))
        except (TypeError, ValueError):
            return 1

    def qol_luck_gain_chance(self) -> float:
        """Override battle-end Luck trigger chance per fight (0.0 = stock stamina curve)."""
        try:
            return max(0.0, min(1.0, float(self._qol_value("luck_gain_chance", 0.0))))
        except (TypeError, ValueError):
            return 0.0

    def qol_sb_battle_end_chance(self) -> float:
        """Server-side battle-end Skill Boost chance per active team member (e.g. 0.25 = 25%)."""
        try:
            return max(0.0, min(1.0, float(self._qol_value("sb_battle_end_chance", 0.0))))
        except (TypeError, ValueError):
            return 0.0

    def has_ltc_override(self, stage_key: str) -> bool:
        """Return True if any active mod overrides LTC pools for ``stage_key``."""
        for mod in self.active_mods():
            ltc_ov = mod.raw.get("ltc_overrides")
            if not isinstance(ltc_ov, dict):
                continue
            if stage_key in ltc_ov:
                return True
            ch = stage_key.split("-", 1)[0]
            if f"{ch}-*" in ltc_ov:
                return True
        return False

    def qol_sb_battle_end_amount(self) -> int:
        """Skill Boost granted on battle-end proc in tenths of a percent (10 = +1.0%)."""
        try:
            return max(0, int(self._qol_value("sb_battle_end_amount", 10)))
        except (TypeError, ValueError):
            return 10

    def apply_server_settings(self) -> None:
        """Apply safe boolean/config toggles (e.g. collabs, retired events) to settings."""
        allowed = {
            "enable_licensed_collabs",
            "enable_retired_events",
            "strikes_back_tiers",
            "force_lucky_orbling",
        }
        applied: dict[str, Any] = {}
        for mod in self.active_mods():
            ss = mod.raw.get("server_settings")
            if not isinstance(ss, dict):
                continue
            for key, val in ss.items():
                if key in allowed and hasattr(settings, key):
                    setattr(settings, key, bool(val))
                    applied[key] = bool(val)
        if applied:
            logger.info("Reflourished: applied server_settings %s", applied)


mod_manager = ReflourishedModManager()
