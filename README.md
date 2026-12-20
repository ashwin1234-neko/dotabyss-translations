# dotabyss-translations

English translation pack, pipeline tools, Translation Memory, and `NovelTextSize` dialogue layout plugins for *Dot Abyss* (`ドットアビス`).

> **Maintenance Notice:** This repository is not expected to be actively maintained. Future game updates may introduce untranslated strings or require manual updates.

## Repository Contents

- `translations/` — Exported `dotabyss-x-mod` format (`names`, `static`, `ui_texts`, `novels` [1,568 files], `manifest`)
- `tm/en_tm.json` — Canonical Japanese-to-English Translation Memory (`87,182` entries)
- `tm/glossary_en.json` — Locked character names, RPG abbreviations, and terms of address
- `en_tools/` — Incremental sync, QA, and export scripts (`export_ztztfdsf.py`, `export_pc_abyssmod.py`, `qa_en.py`, etc.)
- `src/NovelTextSize/` — PC BepInEx IL2CPP plugin for proportional English dialogue spacing and wrapping
- `src/NovelTextSizeAndroid/` — Android MelonLoader/LemonLoader port of `NovelTextSize`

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

1. Use [**`ztztfdsf/dotabyss-x-mod`**](https://github.com/ztztfdsf/dotabyss-x-mod) (LemonLoader-based Android mod) and follow its APK patching workflow.
2. Point the mod's translation base URL to this repo's `translations/` directory with language set to `en`:
   ```text
   https://raw.githubusercontent.com/ashwin1234-neko/dotabyss-translations/main/translations
   ```
   *(Or bundle `translations/` locally when repacking.)*
3. *(Recommended)* Build `src/NovelTextSizeAndroid/` against your decoded APK interop tree:
   ```powershell
   dotnet build src/NovelTextSizeAndroid -c Release -p:GameTree="<apktool-decoded-apk>"
   ```
   and include the resulting `NovelTextSize.dll` in your LemonLoader mods folder for proportional English dialogue spacing on mobile.
