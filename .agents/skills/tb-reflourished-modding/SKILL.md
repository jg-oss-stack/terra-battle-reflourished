---
name: tb-reflourished-modding
description: >-
  Repo-exclusive engineering playbook and safety rules for Terra Battle: Reflourished
  (reTB + Unity 5.5.7 data.unity3d + ENCA banners + OTA packs). Activate whenever
  adding/editing Reforged companions, skills, unit stat buffs, Arena/Tower/Eidolon drops,
  custom ENCA banners, or building/publishing TerraBattle-Reflourished.apk releases.
---

# Terra Battle: Reflourished — Modding & Patching Playbook

Strict rules proven on-device for **Terra Battle 1 (v5.5.7)** + **reTB** + **Reflourished AIO APK**.

---

## 1. Adding New Companions (`BuddyDatabase` & `SkillData` in `data.unity3d`)

Script: `reflourished-aio/patch_unity_databases.py` (auto-injected by `reflourished-aio/merge_aio_apk.py`).

### Golden Zero-Freeze Rules
1. **Strict ID Contiguity (`idx == ID - 1`):**
   - Original `BuddyDatabase` (`path_id = 13474` in `resources.assets`) holds strictly contiguous IDs `1..497`.
   - New companions MUST start at `498` with zero gaps (`498, 499, 500, ...`) and contiguous `SortID` (`506+`).
   - Use `kind = 2` (Rare) matching verified Z companions.
2. **Never Shrink `BuddyDatabase` & Never Reuse a Retired `buddyID`:**
   - Unity reads local `_savedata` on the very first loading screen *before* connecting to `reTB`. If a save contains a retired ID beyond `BuddyDatabase.Length`, Unity freezes/ANRs at boot.
   - **Never recycle/reassign a previously shipped or tested `buddyID` to a different companion** — Unity/client cache can render recycled IDs blank (no image, no skill) even inside the Trading Post!
   - **Rule:** Always retire old IDs as harmless `LEGACY_TOMBSTONE_IDS` inside Unity's `BuddyDatabase` ONLY (omitted from `reTB/tb_server/data/buddydb_full.json` so `_scrub_invalid_buddies()` removes them on login), and always allocate **brand-new untouched IDs** (`max_id + 1`, serialized in strictly ascending contiguous order so `idx == ID - 1`).
3. **Stats Boosts Are Always Safe — Use Native Stock Superior Skills (`<= 3841`)!**
   - Boosting `ATK/DEF/SATK/SDEF` (`min` and `max`) by `+25%` (`ceil(v * 1.25)`) and reusing the source companion's `ImageID` (same art) works 100% cleanly on every new `BuddyDatabase` ID (`498+`, `516+`, etc.).
   - **CRITICAL `SkillData` RESTRICTION (PROVEN ON-DEVICE):**
     - Only **1** appended custom skill (`3842`, `Exasword X` on `498`) works reliably; appending additional custom `SkillData` entries (`3843+`) causes `UIBuddyDetail` to open **completely blank (no skill, no image)** and freeze on equip!
     - **Golden Rule:** For all new Reforged companions, **point `skillID` to an existing superior stock skill inside `1..3841`** (stock `SkillData` already contains 3,841 skills including `Cross (All)`, `All`, `Area (1)/(2)`, high-power boss/Λ skills like `3435 Teraspear Cross (All) pow=4.0`, `3575 Petabow Area (1) pow=3.5`, `3810 Holy All pow=6.0`, `2374 Axion V All pow=3.0`, `1159 Ninja Footwork`).
     - Switching `516`, `517`, and `518` from appended `3843..3845` to stock `3435`, `3575`, and `1159` immediately fixed all 3 (image, skill, and equip all worked cleanly).
4. **Clean ASCII Names & Descriptions:**
   - Avoid NGUI BBCode brackets `[...]` in descriptions (use `(...)` instead) and stick to ASCII characters.
5. **Server Registration & Drop Wiring:**
   - Register active Reforged buddies in `reTB/tb_server/data/buddydb_full.json` (excluding tombstones).
   - Add them to `BUDDY_TRUTH_IDS` and `REFORGED_BUDDY_IDS` in `reTB/tb_server/handlers/userdata/buddy_consts.py` (`REFORGED_BUDDY_WEIGHT = 0.35` for rare chase odds in Companions of Truth).
   - Place them ONLY in hardest-difficulty `Luck100` chests in `mods-workspace/05_reflourished_arena/mod.json`.

---

## 2. Buffing Character Stats (`patchData.zip` vs `ChrDatabase`)

- **`patchData.zip` (`units_patch.chrdata`):** ONLY safely patches `chrID`s that **already exist** in base `reTB/tb_server/data/patchData.zip` (`patchRawData.json`).
- **NEVER emit partial `chrdata` objects** (missing `LV`, `skills`, `ImageID`, `Gender`, `Species`, etc.) for v4/v5 characters (like TB2 units) that aren't in base `patchRawData.json` — `ChrDatabase.ApplyPatch` will freeze/crash on the first loading screen!
- To buff v4/v5 units not in `patchRawData.json`, patch their `HPmin..SDEFmax` directly inside `ChrDatabase` (`path_id = 12688`) in `data.unity3d`.

---

## 3. Tiered Stage Drops (`ltc_overrides`)

- **Never use flat `*-*` wildcards on multi-floor modes** — early floors must never drop endgame Z-gear or Z-Dragons.
- Always split by exact stage keys (`<chapter>-<section-1>`) preserving all original unique drops:
  - **Melting Pot (`9100–9102`):** 15 floors → Early (`0..4`), Mid (`5..9`), Endgame (`10..14`).
  - **Towers of Temptation (`9010–9013`):** 3 floors → Floor 1 (`-0`), Floor 2 (`-1`), Floor 3 (`-2`).
  - **Multi-Tier Eidolons (`4100, 4101, 4102, 4104, 4105, 4107, 4108, 4109`):** I (`-0`), II (`-1`), III (`-2`). Single-stage Super Bosses (`4103, 4106, 4110, 4111`) use `-0`.
  - **Captive Golem (`2008`):** 4 stages (`-0` through `-3`).

---

## 4. Custom Arena / Event Banners (`ENCA` AssetBundles)

- Exact dimensions: **`610×140` RGBA32** (`TextureFormat = 4`, `mips = 1`) with the native rounded-corner alpha mask copied from stock `sp9100.png`.
- Repack into the original `ENCA`-encrypted Unity AssetBundle using `project-liminal-gate`'s `_load_decode_tables`, `decrypt_enca`, `_encrypt_enca`, and `UnityPy`, then round-trip verify.
- Place in `<mod>/assets/gdresources/data_u2017/android/Banner/<md5><logical_name>.bin`.
- `aio_boot.py` automatically clears `UnityCache` whenever OTA updates land so updated banners appear without manually clearing Android app cache.

---

## 5. Verification, Build & Publishing Checklist

1. **Round-trip verify** `patched_data.unity3d` (`SkillData` 0-byte remainder, `BuddyDatabase` 720-byte `typeName` footer).
2. **Run full-lifespan FastAPI check** (`with TestClient(create_app(), raise_server_exceptions=True)`) testing `/health`, `GameData`, LTC pools, and `patchData.zip` rebuilds.
3. **Build & sign APK** with the persistent keystore (`reflourished-aio/reflourished.keystore`, SHA-256 `96e5e726...`):
   ```powershell
   & "D:\Terra Battle server\build_aio_apk.ps1" -OtaManifestUrl "https://github.com/jg-oss-stack/terra-battle-reflourished/releases/latest/download/manifest.json"
   ```
4. **GitHub mirror (`tb-reflourished-src`, AGPL-3.0 source-only):**
   - Never commit/push Mistwalker APKs, `gdresources`, `.keystore`, or local QA/dev stash mods (`97_*`, `98_*`, `99_*`).
   - Always regenerate `retb-mod-engine/retb-hooks.patch` via `git diff -- tb_server/` inside `reTB/`.
