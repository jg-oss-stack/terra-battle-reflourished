# Terra Battle: Reflourished

An open-source, modular **PVZ2 Reflourished-style** expansion & offline preservation wrapper for **Terra Battle 1 (v5.5.7)**, built on top of **[reTB](https://codeberg.org/WkmKsk/reTB)** and inspired by **[Project Liminal Gate](https://github.com/anzensan/project-liminal-gate)**'s single-APK launcher approach.

> **Source-only repository (AGPL-3.0):** This repository contains **zero** Mistwalker assets, APKs, `gdresources`, or signing keys. You supply your own legally owned copy of Terra Battle 5.5.7 and `gdresources`.

---

## Features (v1.1)

- **Single All-in-One Offline Android APK (`arm64-v8a`)**:
  - `ReflourishedAct.java` boots the embedded `reTB` server locally on `127.0.0.1:8080` via Chaquopy before launching `UnityPlayer` — no separate host app or PC required.
  - Built-in first-run importer for `gdresources.zip` / `gdresources.tar` (or direct folder read from `Android/data/com.mistwalkercorp.guardians/files/gdresources/`).
  - Includes Android 16+ Unity 2017 `ServiceConnection` crash guard.
- **Crash-Free Static-Text News & Pact Lineup (`UniWebViewInterface.java`)**:
  - Replaces the gutted WebView stub with a fast native scrollable dialog so **What's New** and **Lineup** open instantly without hanging or triggering Android 15/16 Chromium WebView crashes.
- **Modular Mod Engine (`reflourished.py`) & OTA Updater (`ota_updater.py`)**:
  - Live `patchData.zip` patching (unit stats, skills, enemies, buddies).
  - Custom Trading Post events, Pact rates/pools, permanent shop offers, event flags, in-game News, and `/gdresources/*` + `/public_data/banners/*` asset overlays.
  - Drop mods into `Android/data/com.mistwalkercorp.guardians/files/mods/` without rebuilding the APK.
  - Optional SHA-256 verified Over-The-Air (OTA) mod updates via GitHub Releases (`publish_ota_pack.py`).
- **v1.1 QoL & Balance (`01_reflourished_core/mod.json`)**:
  - **All Collabs & Retired Events unlocked** in *Arena → Special Quests* (FFXV Gladiolus, Mobius FF, The Last Story, Little Noah, Sarah/TB2, Jade Dragon, Captive Golem, Strikes Back 3-tier picker).
  - **Summative Luck Rework + Overflow Rewards**: party Luck is summed (base cap 50 = 100% chest scale); excess Luck boosts Chest C/D up to 100% and grants bonus Animata Cores + Coins on every clear.
  - **5x Character & Companion EXP** + affordable unlimited Metal Tickets, EXP Boosts, and Metal Minions in the Trading Post.
  - **Daily Trading Post Rotation (24h)** + **75% discount** (800 Animata Core cap on top items).
  - **Ad-Free Tavern**: hides dead "Watch Video" buttons.

---

## Repository Layout

- `reflourished-aio/android-wrapper/` — Minimal Android launcher (`ReflourishedAct.java`), static-text `UniWebViewInterface.java`, and Chaquopy entrypoint (`aio_boot.py`).
- `reflourished-aio/merge_aio_apk.py` — Combines a user-supplied patched 64-bit Terra Battle 5.5.7 APK with the compiled Chaquopy host payload.
- `retb-mod-engine/` — New Reflourished modules (`reflourished.py`, `ota_updater.py`, `handlers/reflourished.py`, starter `mod.json` packs) plus `retb-hooks.patch` showing every single line modified against upstream `reTB`.
- `build_aio_apk.ps1` — Windows build script (Gradle + merger + `zipalign` + `apksigner`).
- `publish_ota_pack.py` — Packages any mod folder into a SHA-256 verified OTA `.zip` + `manifest.json`.
- `REFLOURISHED_GUIDE.md` — Detailed modding & usage guide (ES).

---

## Building from Source

### Prerequisites
- JDK 17 (e.g. Eclipse Temurin 17)
- Python 3.13 (for Chaquopy `arm64-v8a`)
- Android SDK (`platforms;android-35`, `build-tools;35.0.0`)
- Local clones of [reTB](https://codeberg.org/WkmKsk/reTB) and [reTBHost](https://codeberg.org/WkmKsk/reTBHost) (for its prebuilt Android `pydantic-core` wheel)
- Your own patched 64-bit Terra Battle 5.5.7 APK

### Steps
1. Apply `retb-mod-engine/retb-hooks.patch` to your `reTB` checkout and copy `retb-mod-engine/tb_server/*` into `reTB/tb_server/`.
2. Set your Android SDK path in `reflourished-aio/android-wrapper/local.properties`.
3. Run:
   ```powershell
   .\build_aio_apk.ps1
   # Optional: bake an OTA manifest URL
   .\build_aio_apk.ps1 -OtaManifestUrl "https://github.com/YOUR_USER/YOUR_REPO/releases/latest/download/manifest.json"
   ```

---

## Credits & License

- **[reTB](https://codeberg.org/WkmKsk/reTB)** & **[reTBHost](https://codeberg.org/WkmKsk/reTBHost)** by `WkmKsk` (core Terra Battle 5.5.7 server & Android Chaquopy packaging).
- **[Project Liminal Gate](https://github.com/anzensan/project-liminal-gate)** by `anzensan` (single-APK `Activity` replacement & Android 16+ `ServiceConnection` guard).
- Licensed under **AGPL-3.0** (see [LICENSE](LICENSE)).
