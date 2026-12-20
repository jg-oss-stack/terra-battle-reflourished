#!/usr/bin/env python3
"""Merge Terra Battle 5.5.7 64-bit client APK + Reflourished Chaquopy Host APK
into a SINGLE installable Android APK (TerraBattle-Reflourished.apk).
"""

from __future__ import annotations

import struct
import sys
import zipfile
from pathlib import Path

SOURCE_ACTIVITY = "com.unity3d.player.UnityPlayerActivity"
HOST_ACTIVITY = "com.tbreflourished.app.ReflourishedAct"
assert len(SOURCE_ACTIVITY) == len(HOST_ACTIVITY) == 38

SIGNATURE_SUFFIXES = (".EC", ".RSA", ".DSA", ".SF")
IGNORED_HOST_FILES = frozenset({
    "AndroidManifest.xml",
    "resources.arsc",
    "META-INF/MANIFEST.MF",
    "META-INF/com/android/build/gradle/app-metadata.properties",
})


def _is_signature(name: str) -> bool:
    upper = name.upper()
    return upper == "META-INF/MANIFEST.MF" or (
        upper.startswith("META-INF/") and upper.endswith(SIGNATURE_SUFFIXES)
    )


def _axml_strings(data: bytes) -> list[str]:
    """Decode the AXML string pool (UTF-8 or UTF-16LE)."""
    if len(data) < 16 or struct.unpack_from("<H", data, 0)[0] != 0x0003:
        raise ValueError("Invalid binary AndroidManifest.xml header")
    pos = struct.unpack_from("<H", data, 2)[0]
    while pos + 8 <= len(data):
        chunk_type, header_size, chunk_size = struct.unpack_from("<HHI", data, pos)
        if chunk_type == 0x0001:  # RES_STRING_POOL_TYPE
            str_count, _, flags, strings_start, _ = struct.unpack_from("<IIIII", data, pos + 8)
            is_utf8 = bool(flags & (1 << 8))
            offsets = struct.unpack_from(f"<{str_count}I", data, pos + header_size)
            pool_base = pos + strings_start
            result: list[str] = []
            for off in offsets:
                cur = pool_base + off
                if is_utf8:
                    # skip utf16 length
                    b = data[cur]
                    cur += 2 if (b & 0x80) else 1
                    b = data[cur]
                    if b & 0x80:
                        byte_len = ((b & 0x7F) << 8) | data[cur + 1]
                        cur += 2
                    else:
                        byte_len = b
                        cur += 1
                    result.append(data[cur : cur + byte_len].decode("utf-8", errors="replace"))
                else:
                    u16_len = struct.unpack_from("<H", data, cur)[0]
                    cur += 2
                    if u16_len & 0x8000:
                        u16_len = ((u16_len & 0x7FFF) << 16) | struct.unpack_from("<H", data, cur)[0]
                        cur += 2
                    result.append(data[cur : cur + u16_len * 2].decode("utf-16le", errors="replace"))
            return result
        if chunk_size <= 0:
            break
        pos += chunk_size
    raise ValueError("String pool not found in AndroidManifest.xml")


def _find_min_sdk_offsets(data: bytes, strings: list[str]) -> list[int]:
    """Locate value offsets for typed integer android:minSdkVersion attributes."""
    offsets: list[int] = []
    pos = struct.unpack_from("<H", data, 2)[0]
    while pos + 8 <= len(data):
        chunk_type, header_size, chunk_size = struct.unpack_from("<HHI", data, pos)
        if chunk_type == 0x0102:  # RES_XML_START_ELEMENT_TYPE
            attr_start, attr_size, attr_count = struct.unpack_from("<HHH", data, pos + header_size + 8)
            base = pos + header_size + attr_start
            for i in range(attr_count):
                a_off = base + i * attr_size
                _ns, name_idx, _raw, _tv_size, _zero, data_type, data_val = struct.unpack_from(
                    "<IIIHBBI", data, a_off
                )
                if 0 <= name_idx < len(strings) and strings[name_idx] == "minSdkVersion":
                    if data_type in (0x10, 0x11):  # TYPE_INT_DEC / TYPE_INT_HEX
                        offsets.append(a_off + 16)
        if chunk_size <= 0:
            break
        pos += chunk_size
    return offsets


def patch_manifest(raw: bytes) -> bytes:
    """Replace UnityPlayerActivity with ReflourishedAct and bump minSdk 16 -> 24."""
    old_u16 = SOURCE_ACTIVITY.encode("utf-16le")
    new_u16 = HOST_ACTIVITY.encode("utf-16le")
    old_u8 = SOURCE_ACTIVITY.encode("utf-8")
    new_u8 = HOST_ACTIVITY.encode("utf-8")

    count = raw.count(old_u16) + raw.count(old_u8)
    if count != 1:
        raise ValueError(f"Expected exactly 1 UnityPlayerActivity occurrence, found {count}")
    patched = raw.replace(old_u16, new_u16, 1) if old_u16 in raw else raw.replace(old_u8, new_u8, 1)

    strings = _axml_strings(patched)
    sdk_offsets = _find_min_sdk_offsets(patched, strings)
    if len(sdk_offsets) != 1:
        raise ValueError(f"Expected 1 minSdkVersion attribute, found {len(sdk_offsets)}")
    off = sdk_offsets[0]
    cur_val = struct.unpack_from("<I", patched, off)[0]
    if cur_val < 24:
        patched = patched[:off] + struct.pack("<I", 24) + patched[off + 4 :]
    print(f"Manifest patched: {SOURCE_ACTIVITY} -> {HOST_ACTIVITY}, minSdk {cur_val} -> {max(cur_val, 24)}")
    return patched


def merge_apks(client_apk: Path, host_apk: Path, out_unsigned_apk: Path) -> None:
    with zipfile.ZipFile(client_apk, "r") as z_client, zipfile.ZipFile(host_apk, "r") as z_host:
        host_dex_names = sorted(
            (n for n in z_host.namelist()
             if (n == "classes.dex" or (n.startswith("classes") and n.endswith(".dex") and "/" not in n))),
            key=lambda s: 1 if s == "classes.dex" else int(s[7:-4]),
        )
        client_dex_names = sorted(
            (n for n in z_client.namelist()
             if (n == "classes.dex" or (n.startswith("classes") and n.endswith(".dex") and "/" not in n))),
            key=lambda s: 1 if s == "classes.dex" else int(s[7:-4]),
        )
        written: set[str] = set()
        out_unsigned_apk.parent.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(out_unsigned_apk, "w") as z_out:
            # 1. Put host DEX files FIRST so our ReflourishedAct and static-text
            #    UniWebViewInterface take priority over the stubbed class in client DEX.
            next_dex_idx = 1
            for dex_name in host_dex_names:
                out_dex = "classes.dex" if next_dex_idx == 1 else f"classes{next_dex_idx}.dex"
                next_dex_idx += 1
                z_out.writestr(out_dex, z_host.read(dex_name), compress_type=zipfile.ZIP_DEFLATED)
                written.add(out_dex)
                print(f"Host DEX: {dex_name} -> {out_dex}")

            # 2. Append client DEX files right after host DEX files
            for dex_name in client_dex_names:
                out_dex = f"classes{next_dex_idx}.dex"
                next_dex_idx += 1
                z_out.writestr(out_dex, z_client.read(dex_name), compress_type=zipfile.ZIP_DEFLATED)
                written.add(out_dex)
                print(f"Client DEX: {dex_name} -> {out_dex}")

            # 3. Copy remaining client APK entries (patching AndroidManifest.xml, dropping old sigs & armeabi-v7a)
            for info in z_client.infolist():
                name = info.filename
                if _is_signature(name) or name in client_dex_names:
                    continue
                if name.startswith("lib/armeabi-v7a/"):
                    continue
                data = z_client.read(name)
                if name == "AndroidManifest.xml":
                    data = patch_manifest(data)
                elif name == "assets/bin/Data/data.unity3d":
                    patched_u3d = Path(__file__).resolve().parent / "patched_data.unity3d"
                    if patched_u3d.is_file():
                        data = patched_u3d.read_bytes()
                        print(f"Replaced {name} with Reflourished patched_data.unity3d ({len(data):,} B)")
                compress = zipfile.ZIP_STORED if (
                    name.endswith(".so") or name == "resources.arsc" or info.compress_type == zipfile.ZIP_STORED
                ) else zipfile.ZIP_DEFLATED
                z_out.writestr(name, data, compress_type=compress)
                written.add(name)

            # 4. Copy host arm64 libs & Chaquopy assets
            added_libs = 0
            added_assets = 0
            for info in z_host.infolist():
                name = info.filename
                if _is_signature(name) or name in IGNORED_HOST_FILES:
                    continue
                if name in host_dex_names:
                    continue
                if name.startswith("res/") or name.startswith("META-INF/"):
                    continue
                if name in written:
                    continue
                if name.startswith("lib/arm64-v8a/") or name.startswith("assets/"):
                    data = z_host.read(name)
                    compress = zipfile.ZIP_STORED if (
                        name.endswith(".so") or info.compress_type == zipfile.ZIP_STORED
                    ) else zipfile.ZIP_DEFLATED
                    z_out.writestr(name, data, compress_type=compress)
                    written.add(name)
                    if name.startswith("lib/"):
                        added_libs += 1
                    else:
                        added_assets += 1

    print(f"Merged unsigned APK written: {out_unsigned_apk} (+{added_libs} arm64 libs, +{added_assets} Chaquopy assets)")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print("Usage: merge_aio_apk.py <client_apk> <host_apk> <output_unsigned_apk>")
        sys.exit(2)
    merge_apks(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
