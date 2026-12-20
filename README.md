# dotabyss-translations

Complete English translation pack, pipeline tools, Translation Memory, and dialogue/UI layout plugins for *Dot Abyss* (`ドットアビス`) on both PC and Android.

> **Maintenance Notice:** This repository is not expected to be actively maintained. Future game updates may introduce untranslated strings or require manual updates.
>
> **Tip:** The easiest way to set this up (or update it for a newer game version) is to download an AI IDE like **Antigravity** or **Claude Code**, point it at this repo plus the upstream mod repo, and let it build and deploy everything for you.

## Repository Contents

- `translations/` — Exported `dotabyss-x-mod` format (`names`, `static`, `ui_texts`, `novels` [1,568 files / 68,871 lines], `manifest`)
- `tm/en_tm.json` — Canonical Japanese-to-English Translation Memory (`87,182` entries)
- `tm/glossary_en.json` — Locked character names, RPG abbreviations, and terms of address
- `en_tools/` — Incremental sync, QA, and export scripts (`export_ztztfdsf.py`, `export_pc_abyssmod.py`, `qa_en.py`, etc.)
- `src/NovelTextSize/` — PC BepInEx IL2CPP plugin for proportional English dialogue spacing and wrapping
- `src/NovelTextSizeAndroid/` — Android MelonLoader/LemonLoader port of `NovelTextSize` (`net10.0`)
- `src/UIDumpModEn/` — English build of `UIDumpMod` (loads `ui_texts/en.json`, translates Confirm/Yes/No fallbacks, `(Clone)` popups, Emblem tags, and Abyss event options)
- `android/repack_en_apk.py` — Script to repack a `dotabyss-x-mod` APK with EN translations and both Android DLLs

## PC Setup (`s88037zz/AbyssMod`)

1. Install **BepInEx IL2CPP** and [**`s88037zz/AbyssMod`**](https://github.com/s88037zz/AbyssMod) into your PC game folder.
2. Export the PC `AbyssMod` flat layout (`m_*` tables + `ui_texts` + `novels` + `manifest`):
   ```powershell
   py -3 en_tools/export_pc_abyssmod.py --include-flagged
   ```
   Copy `dist_pc/translations/*` into:
   ```text
   <GameDir>\BepInEx\plugins\AbyssMod\cache\translations\
   ```
3. In `<GameDir>\BepInEx\config\AbyssMod.cfg`, set:
   ```ini
   CDN =
   Language = en
   ```
4. *(Recommended)* Build `src/NovelTextSize/` (passing `-p:GameDir="<GameDir>"`) and place `NovelTextSize.dll` in `<GameDir>\BepInEx\plugins\NovelTextSize\` so dialogue uses proportional English spacing and word-wrapping instead of the default fixed 36px Japanese grid.

## Android / Mobile Setup (`ztztfdsf/dotabyss-x-mod`)

1. Download the matching pre-patched APK from [**`ztztfdsf/dotabyss-x-mod`**](https://github.com/ztztfdsf/dotabyss-x-mod) releases (Android 7.1+, `arm64-v8a`).
2. Extract `assets/LemonLoader/runtime/loader/` and `assets/LemonLoader/runtime/interop/` from the APK into a local folder (e.g. `gametree/`).
3. Build both Android mods against that extracted interop tree (requires **.NET 10 SDK**):
   ```powershell
   dotnet build src/NovelTextSizeAndroid -c Release -p:GameTree="<path-to-gametree>"
   dotnet build src/UIDumpModEn -c Release -p:GameTree="<path-to-gametree>"
   ```
   > **Important:** Do **not** skip building `UIDumpModEn` — the upstream `UIDumpMod.dll` hardcodes `ui_texts/zh_Hans.json` and contains Chinese fallback strings for Abyss event options.
4. Repack the APK (adds `NovelTextSize.dll` to `assets/LemonLoader/payload.json`, replaces `UIDumpMod.dll` with the EN build, swaps in `translations/`, and points `AbyssMod.cfg` to `en`):
   ```powershell
   py -3 android/repack_en_apk.py <source-mod.apk> <output-unsigned.apk> `
       --novel-dll src/NovelTextSizeAndroid/bin/Release/net10.0/NovelTextSize.dll `
       --uidump-dll src/UIDumpModEn/bin/Release/net10.0/UIDumpMod.dll
   ```
5. Generate your own keystore (`keytool`) and zipalign + sign the APK (e.g. with **uber-apk-signer** / **Temurin JDK 17**).
6. If upgrading from a build that didn't include `NovelTextSize.dll` in `payload.json`, **uninstall first** and do a clean install so LemonLoader doesn't reuse a stale `.lemonloader-deployment-state`.
7. Login WebView User-Agent alignment is preserved byte-for-byte from `dotabyss-x-mod`. As with any modified client, use third-party APKs at your own discretion.

### Translation Base URL (CDN)

```text
https://raw.githubusercontent.com/ashwin1234-neko/dotabyss-translations/refs/heads/main/translations
```
