"""Repack a dotabyss-x-mod Android APK with English translations, NovelTextSize, and English UIDumpMod.

Usage:
    py -3 android/repack_en_apk.py <source-mod.apk> <output-unsigned.apk> \
        --translations translations \
        --novel-dll src/NovelTextSizeAndroid/bin/Release/net10.0/NovelTextSize.dll \
        --uidump-dll src/UIDumpModEn/bin/Release/net10.0/UIDumpMod.dll \
        --cdn "https://raw.githubusercontent.com/ashwin1234-neko/dotabyss-translations/refs/heads/main/translations"
"""
import argparse
import json
import pathlib
import re
import zipfile

CFG_PATH = "assets/LemonLoader/deployment/UserData/AbyssMod.cfg"
PAYLOAD_PATH = "assets/LemonLoader/payload.json"
UIDUMP_PATH = "assets/LemonLoader/deployment/Mods/UIDumpMod/UIDumpMod.dll"
NOVEL_PATH = "assets/LemonLoader/deployment/Mods/NovelTextSize/NovelTextSize.dll"
TRANS_PREFIX = "assets/LemonLoader/deployment/UserData/AbyssMod/translations/"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src_apk", type=pathlib.Path)
    ap.add_argument("out_apk", type=pathlib.Path)
    ap.add_argument("--translations", type=pathlib.Path, default=pathlib.Path("translations"))
    ap.add_argument("--novel-dll", type=pathlib.Path, default=None, help="Optional standalone NovelTextSize.dll (omit when folded into UIDumpModEn)")
    ap.add_argument("--uidump-dll", type=pathlib.Path, required=True)
    ap.add_argument("--cdn", default="https://raw.githubusercontent.com/ashwin1234-neko/dotabyss-translations/refs/heads/main/translations")
    ap.add_argument("--prefer-local", action="store_true", default=True)
    args = ap.parse_args()

    args.out_apk.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.src_apk, "r") as zin, zipfile.ZipFile(args.out_apk, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            name = info.filename
            if name.startswith("META-INF/") and name.endswith((".SF", ".RSA", ".DSA", ".MF")):
                continue
            if name.startswith(TRANS_PREFIX):
                continue
            if name == UIDUMP_PATH:
                zout.write(args.uidump_dll, UIDUMP_PATH, compress_type=zipfile.ZIP_DEFLATED)
                print("Replaced UIDumpMod.dll with EN build")
                continue
            if name == PAYLOAD_PATH and args.novel_dll is not None:
                pj = json.loads(zin.read(info).decode("utf-8"))
                df = pj.setdefault("deploymentFiles", [])
                if not any(d.get("path") == "Mods/NovelTextSize/NovelTextSize.dll" for d in df):
                    df.append({"path": "Mods/NovelTextSize/NovelTextSize.dll", "policy": "refresh"})
                zout.writestr(info, (json.dumps(pj, indent=2) + "\n").encode("utf-8"))
                print("Patched payload.json")
                continue
            if name == CFG_PATH:
                cfg = zin.read(info).decode("utf-8")
                cfg = re.sub(r'CDN\s*=\s*".*?"', f'CDN = "{args.cdn}"', cfg)
                cfg = re.sub(r'Language\s*=\s*".*?"', 'Language = "en"', cfg)
                cfg = re.sub(r"PreferLocalFiles\s*=\s*\w+", f"PreferLocalFiles = {'true' if args.prefer_local else 'false'}", cfg)
                zout.writestr(info, cfg.encode("utf-8"))
                print("Patched AbyssMod.cfg")
                continue
            zout.writestr(info, zin.read(info), compress_type=info.compress_type)

        added = 0
        for f in sorted(args.translations.rglob("*.json")):
            rel = f.relative_to(args.translations).as_posix()
            zout.write(f, TRANS_PREFIX + rel, compress_type=zipfile.ZIP_DEFLATED)
            added += 1
        print(f"Added {added} EN translation JSON files")

        if args.novel_dll is not None:
            zout.write(args.novel_dll, NOVEL_PATH, compress_type=zipfile.ZIP_DEFLATED)
            print("Added NovelTextSize.dll")

    print(f"Wrote unsigned APK: {args.out_apk} ({args.out_apk.stat().st_size / 1024 / 1024:.1f} MB)")


if __name__ == "__main__":
    main()
