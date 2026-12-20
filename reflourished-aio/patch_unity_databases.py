#!/usr/bin/env python3
"""Patch Terra Battle 5.5.7 data.unity3d with Reflourished Reforged SS/Z Companions.

Appends:
  - 16 new Reforged skills (IDs 3842..3857) into SkillData (path_id 12700)
  - 16 new Reforged SS/Z companions (IDs 500..515) into BuddyDatabase (path_id 13474)
    using the exact same ImageID (art), +25% stats, and superior power/range skills.

Also updates reTB/tb_server/data/buddydb_full.json so the server knows their rarity,
names, EXP curves, and coin values.
"""

from __future__ import annotations

import json
import math
import struct
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, r"d:\Terra Battle server\project-liminal-gate")
from liminal_gate.pact_banner_importer import _load_decode_tables
import UnityPy

APK_PATH = Path(r"d:\Terra Battle server\terra-battle-5-5-7-reTB-64bit-webview-full.apk")
OUT_UNITY3D = Path(r"d:\Terra Battle server\reflourished-aio\patched_data.unity3d")
BUDDYDB_JSON = Path(r"d:\Terra Battle server\reTB\tb_server\data\buddydb_full.json")

# (new_buddy_id, src_buddy_id, new_skill_id, skill_name, range_label, new_range, new_sx, new_sy, new_power, new_spower)
# Strictly contiguous 498..518 right after original 1..497:
#   498       = Grand Ragnarok Reforged -> sk=3842 Exasword X (verified working on-device)
#   499..515  = retired legacy tombstones (Unity BuddyDatabase ONLY, auto-scrubbed by reTB)
#   516..518  = brand-new untouched IDs using 100% native stock superior skills (zero SkillData > 3842!):
#               516 Grand Rune Reforged       -> stock 3435 (Teraspear, Cross (All), pow 4.0)
#               517 Holy Bow of Genji Reforged -> stock 3575 (Petabow, Area (1), pow 3.5)
#               518 Star Master Reforged       -> stock 1159 (Ninja Footwork)
REFORGED_SPECS = [
    (498, 303, 3842, "Exasword X",     "Pincer Area (2)", 3, 2, 2, 4.5,  None),
    (516, 304, 3435, "Teraspear",      "Cross (All)",     2, 5, 7, 4.0,  None),
    (517, 305, 3575, "Petabow",        "Area (1)",        1, 1, 1, 3.5,  None),
    (518, 307, 1159, "Ninja Footwork", "Self",            1, 0, 0, None, None),
]
LEGACY_TOMBSTONE_IDS = list(range(499, 516))

LANGS = ("en", "ja", "fr", "de", "es", "zh_tw")


def enc_str(text: str, fwd: bytes) -> bytes:
    raw = text.encode("utf-8")
    cipher = bytes(fwd[b] for b in reversed(raw))
    pad = (-len(cipher)) & 3
    return struct.pack("<i", len(cipher)) + cipher + (b"\x00" * pad)


def dec_str(buf: bytes, off: int, inv: bytes) -> tuple[str, int]:
    n = struct.unpack_from("<i", buf, off)[0]
    off += 4
    data = buf[off : off + n]
    off += (n + 3) & ~3
    plain = bytes(inv[b] for b in reversed(data)).decode("utf-8", "replace")
    return plain, off


def read_loc(buf: bytes, off: int, inv: bytes) -> tuple[dict[str, str], int]:
    out: dict[str, str] = {}
    for lang in LANGS:
        out[lang], off = dec_str(buf, off, inv)
    return out, off


def write_loc(loc: dict[str, str], fwd: bytes) -> bytes:
    return b"".join(enc_str(loc.get(lang, ""), fwd) for lang in LANGS)


def read_plain_str(buf: bytes, off: int) -> tuple[str, int]:
    n = struct.unpack_from("<i", buf, off)[0]
    off += 4
    s = buf[off : off + n].decode("utf-8", "replace")
    off += (n + 3) & ~3
    return s, off


def write_plain_str(s: str) -> bytes:
    raw = s.encode("utf-8")
    pad = (-len(raw)) & 3
    return struct.pack("<i", len(raw)) + raw + (b"\x00" * pad)


def boost25(val: int) -> int:
    if val <= 0:
        return val
    return int(math.ceil(val * 1.25))


def main() -> None:
    fwd, inv = _load_decode_tables(APK_PATH)
    with zipfile.ZipFile(APK_PATH) as z:
        raw_unity3d = z.read("assets/bin/Data/data.unity3d")

    env = UnityPy.load(raw_unity3d)
    skill_obj = next(o for o in env.objects if o.assets_file.name == "resources.assets" and o.path_id == 12700)
    buddy_obj = next(o for o in env.objects if o.assets_file.name == "resources.assets" and o.path_id == 13474)
    chr_obj = next(o for o in env.objects if o.assets_file.name == "resources.assets" and o.path_id == 12688)

    # 1. Parse all existing SkillData records (1-based ID = idx + 1)
    sb = skill_obj.get_raw_data()
    s_header = sb[:32]
    s_count = struct.unpack_from("<i", sb, 32)[0]
    assert s_count == 3841, f"Unexpected SkillData count {s_count}"
    soff = 36
    parsed_skills: dict[int, tuple[tuple[int, ...], dict[str, str], dict[str, str], dict[str, str], list]] = {}
    for idx in range(s_count):
        hdr = struct.unpack_from("<9i", sb, soff); soff += 36
        sname, soff = read_loc(sb, soff, inv)
        sdesc, soff = read_loc(sb, soff, inv)
        srng, soff = read_loc(sb, soff, inv)
        tail = list(struct.unpack_from("<8i2f4i", sb, soff)); soff += 56
        parsed_skills[idx + 1] = (hdr, sname, sdesc, srng, tail)
    assert soff == len(sb), f"SkillData parse mismatch: {soff} != {len(sb)}"

    # 2. Parse all existing BuddyDatabase records
    bb = buddy_obj.get_raw_data()
    b_header = bb[:32]
    b_count = struct.unpack_from("<i", bb, 32)[0]
    assert b_count == 497, f"Unexpected BuddyDatabase count {b_count}"
    boff = 36
    parsed_buddies: dict[int, dict] = {}
    for _ in range(b_count):
        bname, boff = read_loc(bb, boff, inv)
        bdesc, boff = read_loc(bb, boff, inv)
        sort_ja, boff = read_plain_str(bb, boff)
        vals = list(struct.unpack_from("<24i2f3i", bb, boff)); boff += 29 * 4
        ilen = struct.unpack_from("<i", bb, boff)[0]; boff += 4
        items = list(struct.unpack_from(f"<{ilen}i", bb, boff)); boff += ilen * 4
        tail = list(struct.unpack_from("<5iI", bb, boff)); boff += 6 * 4
        parsed_buddies[vals[0]] = {
            "name": bname, "desc": bdesc, "sort_ja": sort_ja,
            "vals": vals, "items": items, "tail": tail,
        }
    b_footer = bb[boff:]  # typeName array (720 bytes)
    assert len(b_footer) == 720, f"Unexpected BuddyDatabase footer len {len(b_footer)}"

    # 3. Build updated SkillData (supporting both in-place overwrite <= 3841 and append > 3841)
    #    & appended BuddyDatabase binary chunks
    new_buddy_bytes = bytearray()
    new_buddydb_entries = []
    rarity_map = {2: "D", 3: "C", 4: "B", 5: "A", 6: "S", 7: "SS", 8: "Z"}

    # Track next appended skill ID and assemble buddy records keyed by ID so they
    # are serialized in strictly ascending contiguous order (498..518, idx == ID - 1)!
    appended_skills: dict[int, tuple] = {}
    in_place_skills: dict[int, tuple] = {}
    buddy_chunks_by_id: dict[int, bytes] = {}

    for (new_bid, src_bid, target_sid, sk_name, rng_lbl, new_rng, new_sx, new_sy, new_pow, new_spow) in REFORGED_SPECS:
        src_b = parsed_buddies[src_bid]
        src_sid = src_b["vals"][26]
        src_hdr, src_sname, src_sdesc, src_srng, src_stail = parsed_skills[src_sid]

        if target_sid > s_count:
            sk_loc_name = {lang: sk_name for lang in LANGS}
            sk_loc_rng = {lang: rng_lbl for lang in LANGS}
            sk_loc_desc = {
                lang: (f"{src_sdesc.get('en', '')} (Reforged Superior Tier)").strip()
                for lang in LANGS
            }
            stail = list(src_stail)
            stail[2] = new_rng
            stail[5] = new_sx
            stail[6] = new_sy
            if new_pow is not None:
                stail[8] = float(new_pow)
            if new_spow is not None:
                stail[9] = float(new_spow)
            appended_skills[target_sid] = (src_hdr, sk_loc_name, sk_loc_desc, sk_loc_rng, stail)

        # Build Reforged buddy record (same art ImageID, +25% stats, target_sid)
        orig_en = src_b["name"]["en"]
        ref_en = f"{orig_en} Reforged"
        ref_ja = f"{src_b['name'].get('ja') or orig_en}・改"
        b_loc_name = {
            "en": ref_en,
            "ja": ref_ja,
            "fr": ref_en,
            "de": ref_en,
            "es": ref_en,
            "zh_tw": ref_ja,
        }
        b_loc_desc = {
            lang: f"Reforged relic of {orig_en}. +25% stats and superior {sk_name} ({rng_lbl})!"
            for lang in LANGS
        }
        bvals = list(src_b["vals"])
        bvals[0] = new_bid
        bvals[1] = 506 + (new_bid - 498)  # Contiguous SortID right after max original 505
        bvals[7] = 2                      # Match verified working Z Reforged kind=2 (Rare)
        for si in (11, 12, 13, 14, 16, 17, 18, 19):
            bvals[si] = boost25(bvals[si])
        bvals[26] = target_sid  # skillID
        bvals[27] = 0           # evolveID
        bvals[28] = 0           # coinsToEvolve

        btail = list(src_b["tail"])
        btail[0] = 1  # DropLevel = 1

        chunk = bytearray()
        chunk += write_loc(b_loc_name, fwd)
        chunk += write_loc(b_loc_desc, fwd)
        chunk += write_plain_str(src_b["sort_ja"])
        chunk += struct.pack("<24i2f3i", *bvals)
        chunk += struct.pack("<i", 3) + struct.pack("<3i", 0, 0, 0)
        chunk += struct.pack("<5iI", *btail)
        buddy_chunks_by_id[new_bid] = bytes(chunk)

        new_buddydb_entries.append({
            "buddy_id": new_bid,
            "name": b_loc_name,
            "rarity": rarity_map.get(bvals[4], "Z"),
            "max_level": bvals[9],
            "exp_max": bvals[21],
            "base_exp": bvals[22],
            "base_coin": bvals[23],
            "exp_coeff": float(bvals[25]),
            "evolve_id": 0,
            "coins_to_evolve": 0,
            "items": [0, 0, 0],
            "same_bonus_bias": btail[1],
        })
        print(f"  + Buddy {new_bid} [{rarity_map.get(bvals[4])}] {ref_en:28s} img={bvals[10]:3d} max={bvals[16:21]} -> sk={target_sid} {sk_name} ({rng_lbl})")

    # Safe legacy tombstones (499..515) in Unity BuddyDatabase ONLY (cloned from Star Master 307)
    tomb_src = parsed_buddies[307]
    for tid in LEGACY_TOMBSTONE_IDS:
        t_loc_name = {lang: f"Legacy Relic #{tid}" for lang in LANGS}
        t_loc_desc = {lang: "Retired test companion (auto-removed on login)." for lang in LANGS}
        tvals = list(tomb_src["vals"])
        tvals[0] = tid
        tvals[1] = 506 + (tid - 498)
        tvals[7] = 2
        tvals[26] = 1159  # stock Ninja Footwork
        tvals[27] = 0
        tvals[28] = 0
        ttail = list(tomb_src["tail"])
        ttail[0] = 1
        chunk = bytearray()
        chunk += write_loc(t_loc_name, fwd)
        chunk += write_loc(t_loc_desc, fwd)
        chunk += write_plain_str(tomb_src["sort_ja"])
        chunk += struct.pack("<24i2f3i", *tvals)
        chunk += struct.pack("<i", 3) + struct.pack("<3i", 0, 0, 0)
        chunk += struct.pack("<5iI", *ttail)
        buddy_chunks_by_id[tid] = bytes(chunk)

    # Emit in strictly ascending contiguous ID order (498..518) so idx == ID - 1!
    max_bid = max(buddy_chunks_by_id.keys())
    for bid in range(498, max_bid + 1):
        assert bid in buddy_chunks_by_id, f"Gap in BuddyDatabase at ID {bid}!"
        new_buddy_bytes += buddy_chunks_by_id[bid]

    # Serialize full SkillData (1..max_sid) cleanly
    max_sid = max([s_count] + list(appended_skills.keys()))
    all_skill_bytes = bytearray()
    for sid in range(1, max_sid + 1):
        if sid in in_place_skills:
            hdr, nm, ds, rn, tl = in_place_skills[sid]
        elif sid in appended_skills:
            hdr, nm, ds, rn, tl = appended_skills[sid]
        elif sid in parsed_skills:
            hdr, nm, ds, rn, tl = parsed_skills[sid]
        else:
            # Fill any gap (e.g. 3843, 3844) with a safe copy of skill 1
            hdr, nm, ds, rn, tl = parsed_skills[1]
        all_skill_bytes += struct.pack("<9i", *hdr)
        all_skill_bytes += write_loc(nm, fwd)
        all_skill_bytes += write_loc(ds, fwd)
        all_skill_bytes += write_loc(rn, fwd)
        all_skill_bytes += struct.pack("<8i2f4i", *tl)

    # 4. Write patched raw blobs back into UnityPy and save data.unity3d
    total_new_buddies = len(REFORGED_SPECS) + len(LEGACY_TOMBSTONE_IDS)
    new_s_blob = s_header + struct.pack("<i", max_sid) + bytes(all_skill_bytes)
    new_b_blob = b_header + struct.pack("<i", b_count + total_new_buddies) + bb[36:boff] + bytes(new_buddy_bytes) + b_footer

    skill_obj.set_raw_data(new_s_blob)
    buddy_obj.set_raw_data(new_b_blob)

    # 4b. Patch Sarah Job 1 (5163, parent 1288) skills in ChrDatabase (path_id 12688):
    #     1054 (Megasword) -> 2536 (Terasword Cross (2), pow 3.0, 30%)
    #     199  (HP +10%)   -> 1655 (Control Time +4 Sec)
    cb = bytearray(chr_obj.get_raw_data())
    s_idx = cb.find(struct.pack("<2i", 5163, 1288), 260000)
    assert s_idx != -1, "Could not locate Sarah J1 (5163) in ChrDatabase"
    s_mn = struct.unpack_from("<5i", cb, s_idx + 40)
    s_p2 = cb.find(struct.pack("<5i", *s_mn), s_idx + 64, s_idx + 4000)
    assert s_p2 != -1, "Could not locate Sarah J1 HPmin/HPmax block"
    sk_count = struct.unpack_from("<i", cb, s_p2 + 88)[0]
    sk_cur = list(struct.unpack_from("<4i", cb, s_p2 + 92))
    assert sk_count == 4 and sk_cur == [1054, 1055, 199, 3732], f"Unexpected Sarah J1 skills: {sk_cur}"
    new_sarah_skills = [2536, 1055, 1655, 3732]
    struct.pack_into("<4i", cb, s_p2 + 92, *new_sarah_skills)
    chr_obj.set_raw_data(bytes(cb))
    print(f"  * Patched Sarah J1 (5163) skills: {sk_cur} -> {new_sarah_skills} (Terasword Cross (2) + Control Time +4 Sec)")

    writable = [f for f in env.files.values() if hasattr(f, "save")]
    assert len(writable) == 1, f"Expected 1 writable bundle, got {len(writable)}"
    OUT_UNITY3D.parent.mkdir(parents=True, exist_ok=True)
    OUT_UNITY3D.write_bytes(writable[0].save(packer="original"))
    print(f"Saved patched data.unity3d -> {OUT_UNITY3D} ({OUT_UNITY3D.stat().st_size:,} B)")

    # 5. Round-trip verify patched data.unity3d!
    rt_env = UnityPy.load(OUT_UNITY3D.read_bytes())
    rt_sb = next(o for o in rt_env.objects if o.assets_file.name == "resources.assets" and o.path_id == 12700).get_raw_data()
    rt_bb = next(o for o in rt_env.objects if o.assets_file.name == "resources.assets" and o.path_id == 13474).get_raw_data()
    rt_sc = struct.unpack_from("<i", rt_sb, 32)[0]
    rt_bc = struct.unpack_from("<i", rt_bb, 32)[0]
    assert rt_sc == max_sid, f"RT SkillData count mismatch: {rt_sc}"
    assert rt_bc == 497 + total_new_buddies, f"RT BuddyDatabase count mismatch: {rt_bc}"
    # Walk every record to verify 0-byte alignment
    o = 36
    for _ in range(rt_sc):
        o += 36
        _, o = read_loc(rt_sb, o, inv)
        _, o = read_loc(rt_sb, o, inv)
        _, o = read_loc(rt_sb, o, inv)
        o += 56
    assert o == len(rt_sb), f"RT SkillData end mismatch: {o} != {len(rt_sb)}"

    o = 36
    last_name = ""
    for _ in range(rt_bc):
        bn, o = read_loc(rt_bb, o, inv)
        _, o = read_loc(rt_bb, o, inv)
        _, o = read_plain_str(rt_bb, o)
        o += 29 * 4
        il = struct.unpack_from("<i", rt_bb, o)[0]; o += 4 + il * 4
        o += 6 * 4
        last_name = bn["en"]
    assert len(rt_bb) - o == 720, f"RT BuddyDatabase footer mismatch: {len(rt_bb) - o}"
    print(f"ROUND-TRIP VERIFIED! SkillData={rt_sc}, BuddyDatabase={rt_bc} (last={last_name!r})")

    # 6. Update reTB/tb_server/data/buddydb_full.json
    bdb = json.loads(BUDDYDB_JSON.read_text(encoding="utf-8"))
    bdb["data"] = [e for e in bdb["data"] if e["buddy_id"] < 498]
    bdb["data"].extend(new_buddydb_entries)
    BUDDYDB_JSON.write_text(json.dumps(bdb, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Updated {BUDDYDB_JSON} -> {len(bdb['data'])} total buddies")


if __name__ == "__main__":
    main()
