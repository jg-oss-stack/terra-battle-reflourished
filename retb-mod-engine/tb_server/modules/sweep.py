#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Terra Battle Reflourished — Auto-Clear (Sweep) Engine.

Allows players to instantly re-clear (1x / 5x / 10x) any stage they have
already cleared, rolling real Summative Luck Treasure Chests, Overflow Animata
Cores & Coins, and Character Level/EXP progression, persisted straight to the
player's SQLite session.
"""

from __future__ import annotations

import logging
from collections import Counter
from typing import Any

from tb_server.handlers.userdata.buddy_helpers import new_buddy_entry
from tb_server.handlers.userdata.ltc_chests import (
    active_team_member_ids,
    ltc_code_label,
    luckresult_for,
    split_ltc_code,
    team_avg_luck,
    team_luck_overflow,
    team_sum_luck,
)
from tb_server.handlers.userdata.quest_consts import ANIMATA_CORE_ITEM_ID
from tb_server.handlers.userdata.session_context import active_session
from tb_server.handlers.userdata.state import save_session, session_scope
from tb_server.handlers.userdata.state_economy import grant_items
from tb_server.handlers.userdata.state_stamina import chapter_from_progress_code
from tb_server.modules.names import chr_name
from tb_server.modules.reflourished import mod_manager
from tb_server.modules.storage import storage

logger = logging.getLogger(__name__)

SPECIAL_CHAPTER_NAMES: dict[int, str] = {
    1000: "Hunting Zone",
    1001: "Pudding Time",
    1002: "Tin Parade",
    1003: "Coin Creeps",
    1004: "Puppet Show",
    1200: "Dragon Road",
    1201: "Machine Road",
    2003: "The Last Story (Collab)",
    2004: "Jade Dragon",
    2005: "Mobius FF (Collab)",
    2006: "Lucia",
    2008: "Captive Golem",
    2014: "Revenge",
    2015: "FFXV Gladiolus (Collab)",
    2017: "Mechachura",
    2018: "Sarah TB2 (Collab)",
    3000: "Metal Zone",
    3200: "Blade Falcon",
    3201: "Bone Killer",
    3202: "Ethereal",
    3300: "Kino World",
    7000: "Orbling Cavern",
    7010: "Cryptid Forest",
    8008: "Little Noah (Collab)",
    8018: "8-Bit Rush",
    9010: "Tower of Temptation",
    9100: "Melting Pot: Lizardfolk",
    9101: "Melting Pot: Beastfolk",
    9102: "Melting Pot: Human",
}


def _resolve_active_userid() -> str:
    """Find the most recently played userid in the local SQLite database."""
    users = [storage.get_user(uid) for uid in storage.list_users()]
    valid = [u for u in users if u is not None]
    if not valid:
        return "default"
    latest = max(valid, key=lambda u: float(u.last_login or 0.0))
    return latest.userid


def _stage_label(ch: int, sec: int) -> str:
    if ch in SPECIAL_CHAPTER_NAMES:
        return f"{SPECIAL_CHAPTER_NAMES[ch]} ({ch}-{sec})"
    if 1 <= ch <= 42:
        return f"Story Ch. {ch}-{sec}"
    if 8000 <= ch <= 8017:
        return f"Strikes Back ({ch}-{sec})"
    return f"Stage {ch}-{sec}"


def list_sweepable_stages() -> dict[str, Any]:
    """Return cleared/unlocked stages and current party/currency info."""
    userid = _resolve_active_userid()
    with session_scope(userid):
        sess = active_session()
        seen: set[tuple[int, int]] = set()
        stages: list[dict[str, Any]] = []

        # 1. Explicitly cleared stages from questClearDate (newest first)
        cleared_pairs: list[tuple[float, int, int]] = []
        for raw_key, ts in (sess.questClearDate or {}).items():
            parts = str(raw_key).split("-")
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                cleared_pairs.append((float(ts or 0), int(parts[0]), int(parts[1])))
        cleared_pairs.sort(key=lambda x: x[0], reverse=True)
        for _ts, ch, sec in cleared_pairs:
            if (ch, sec) not in seen and sec >= 1:
                seen.add((ch, sec))
                stages.append({"chapter": ch, "section": sec, "label": _stage_label(ch, sec)})

        # 2. Fallback: unlocked story chapters from progressCode
        max_ch = chapter_from_progress_code(int(sess.progressCode or 0))
        for ch in range(min(max_ch, 42), 0, -1):
            if (ch, 1) not in seen:
                seen.add((ch, 1))
                stages.append({"chapter": ch, "section": 1, "label": _stage_label(ch, 1)})
            if len(stages) >= 40:
                break

        items = sess.itemList or []
        cores = int(items[ANIMATA_CORE_ITEM_ID - 1]) if len(items) >= ANIMATA_CORE_ITEM_ID else 0
        team_ids = [cid for cid in active_team_member_ids() if cid]
        return {
            "userid": userid,
            "coins": int(sess.valuables.coins),
            "energy": int(sess.valuables.energy) + int(sess.valuables.freeEnergy),
            "animata_cores": cores,
            "sum_luck": team_sum_luck(),
            "overflow_luck": team_luck_overflow(),
            "team": [chr_name(cid) for cid in team_ids],
            "stages": stages[:40],
        }


def run_sweep(chapter: int, section: int, count: int = 1) -> dict[str, Any]:
    """Execute ``count`` (1..10) instant auto-clears of ``chapter-section``."""
    runs = max(1, min(10, int(count)))
    userid = _resolve_active_userid()

    with session_scope(userid):
        sess = active_session()
        eff_luck = team_avg_luck()
        overflow = team_luck_overflow()
        exp_mult = mod_manager.qol_enemy_exp_multiplier()

        total_coins = 0
        total_cores = 0
        drop_counts: Counter[str] = Counter()
        item_grants: Counter[int] = Counter()
        level_ups: list[str] = []

        # Base clear coins per run
        base_coins = max(250, min(2500, chapter * 100)) if chapter <= 42 else 1200

        for _ in range(runs):
            total_coins += base_coins

            # 1. Roll real Summative Luck Treasure Chests
            codes = luckresult_for(chapter, section, eff_luck)
            for code in codes:
                parsed = split_ltc_code(code)
                if parsed is None:
                    continue
                prefix, val = parsed
                label = ltc_code_label(code) or code
                if prefix == "I":
                    item_grants[val] += 1
                    drop_counts[label] += 1
                elif prefix == "L":
                    item_grants[ANIMATA_CORE_ITEM_ID] += val
                    total_cores += val
                elif prefix == "C":
                    total_coins += val
                elif prefix == "O":
                    sess.buddyInfo.append(new_buddy_entry(val))
                    drop_counts[f"Companion: {label}"] += 1
                elif prefix == "M":
                    drop_counts[f"Unit drop: {label}"] += 1

            # 2. Summative Luck Overflow Bonus
            if overflow > 0:
                ov_cores = max(5, (overflow // 25) * 10)
                ov_coins = max(250, (overflow // 25) * 500)
                item_grants[ANIMATA_CORE_ITEM_ID] += ov_cores
                total_cores += ov_cores
                total_coins += ov_coins

        # Apply coins & items
        sess.valuables.coins = int(sess.valuables.coins) + total_coins
        if item_grants:
            grant_items(dict(item_grants))

        # 3. Grant Party Level / EXP progress cleanly to active team members
        team_ids = set(cid for cid in active_team_member_ids() if cid)
        # Level delta per sweep scaled by stage difficulty & Reflourished EXP multiplier
        lv_per_run = min(3.0, 0.35 * exp_mult) if chapter in (3000, 1200, 1201) else min(1.5, 0.15 * exp_mult)
        total_lv_gain = lv_per_run * runs
        for entry in sess.chrdata or []:
            if int(entry.id) not in team_ids:
                continue
            levels = list(entry.jobLevels or [1.0, 0.0, 0.0])
            # Pick highest unlocked job slot
            slot_idx = max(
                (i for i, v in enumerate(levels) if float(v) > 0),
                default=0,
            )
            old_lv = float(levels[slot_idx])
            if old_lv < 90.0:
                new_lv = min(90.0, round(old_lv + total_lv_gain, 2))
                levels[slot_idx] = new_lv
                entry.jobLevels = levels
                if int(new_lv) > int(old_lv):
                    level_ups.append(f"{chr_name(int(entry.id))}: Lv.{int(old_lv)} -> Lv.{int(new_lv)}")

        save_session()
        logger.info(
            "[SWEEP] %d-%d x%d -> +%d coins, +%d cores, %d drops, %d level-ups",
            chapter, section, runs, total_coins, total_cores, sum(drop_counts.values()), len(level_ups),
        )

        return {
            "stage": _stage_label(chapter, section),
            "runs": runs,
            "coins_gained": total_coins,
            "animata_cores_gained": total_cores,
            "drops": [f"{name} x{qty}" for name, qty in drop_counts.most_common(25)],
            "level_ups": level_ups,
            "new_coins": int(sess.valuables.coins),
            "note": "Re-enter Tavern/Party or World Map to refresh displayed totals.",
        }
