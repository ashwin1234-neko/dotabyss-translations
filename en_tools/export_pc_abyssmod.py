#!/usr/bin/env python3
"""Export tm/en_tm.json into PC AbyssMod v1.2.0's flat m_* layout (s88037zz format).

Produces:
  <out>/names/<lang>.json
  <out>/ui_texts/<lang>.json
  <out>/legacy/add-on/ui_misc/<lang>.json
  <out>/m_*/<lang>.json                (flattened from ztztfdsf static/ tables)
  <out>/novels/<id>/<lang>.json
  <out>/manifest/<lang>.json           (exact s88037zz rebuild_manifest.py formula)

Writes to dist_pc/translations/ by default. Pass --deploy to copy **/en.json into
dotabyss_cl/BepInEx/plugins/AbyssMod/cache/translations/ (never touches zh_Hant.json).
"""
from __future__ import annotations

import argparse
import collections
import shutil
from pathlib import Path

from config import (
    DEFAULT_PC_CACHE,
    DEFAULT_UPSTREAM,
    OUT_PC,
    TM_FILE,
    dump_json,
    list_pc_m_tables,
    load_json,
    load_tm,
    md5_flat_dict,
    style_novel_line,
)


def main() -> int:
    ap = argparse.ArgumentParser(description="Export EN Translation Memory to PC AbyssMod v1.2.0 layout")
    ap.add_argument("--upstream", type=Path, default=DEFAULT_UPSTREAM)
    ap.add_argument("--pc-cache", type=Path, default=DEFAULT_PC_CACHE)
    ap.add_argument("--tm", type=Path, default=TM_FILE)
    ap.add_argument("--out", type=Path, default=OUT_PC)
    ap.add_argument("--lang", default="en")
    ap.add_argument("--deploy", action="store_true", help="Copy exported <lang>.json files into PC AbyssMod cache")
    ap.add_argument("--include-flagged", action="store_true", help="Include entries marked needs_review")
    ap.add_argument("--novel-size", default="", help="Wrap novel lines in <size=VALUE> (e.g. 82%% or 28)")
    ap.add_argument("--novel-cspace", default="", help="Wrap novel lines in <cspace=VALUE> (e.g. -0.04em)")
    ap.add_argument("--novel-line-height", default="", help="Wrap novel lines in <line-height=VALUE> (e.g. 85%%)")
    ap.add_argument("--novel-wrap", type=int, default=0, help="Insert <br> in novel segments longer than N visible chars")
    ap.add_argument("--novel-max-lines", type=int, default=0, help="Rebalance each novel line into at most N lines (uses --novel-wrap as target width)")
    ap.add_argument("--novel-space", default="", help="Replace spaces in novel lines with <space=VALUE> (e.g. 0.2em)")
    args = ap.parse_args()

    tr = args.upstream / "translations"
    tm = load_tm(args.tm)
    lookup = {
        k: v["en"]
        for k, v in tm.items()
        if isinstance(v, dict) and v.get("en") and (args.include_flagged or not v.get("issues"))
    }
    lang = args.lang

    pc_tables = set(list_pc_m_tables(args.pc_cache))
    manifest: dict = {"novels": {}, "add_on": {}, "other": {}}

    # 1) names
    src_names = load_json(tr / "names" / "zh_Hans.json")
    out_names = {k: lookup[k] for k in src_names if k in lookup}
    if out_names:
        dump_json(out_names, args.out / "names" / f"{lang}.json", indent=None)
        manifest["names"] = md5_flat_dict(out_names)

    # 2) m_* flat tables (flatten ztztfdsf static/{table}/{field}/{jp})
    src_static = load_json(tr / "static" / "zh_Hans.json")
    m_count = m_entries = 0
    for tbl in sorted(src_static.keys()):
        if not tbl.startswith("m_"):
            continue
        # Emit tables known to PC AbyssMod (or all m_* if pc_cache isn't present)
        if pc_tables and tbl not in pc_tables:
            continue
        flat: dict[str, str] = {}
        for _fld, kv in src_static[tbl].items():
            if not isinstance(kv, dict):
                continue
            for k in kv:
                if k in lookup and k not in flat:
                    flat[k] = lookup[k]
        if flat:
            dump_json(flat, args.out / tbl / f"{lang}.json", indent=None)
            manifest[tbl] = md5_flat_dict(flat)
            m_count += 1
            m_entries += len(flat)

    # 3) ui_texts + legacy/add-on/ui_misc (flatten path buckets; prefer non-__global__ majority, skip 1-char __global__)
    src_ui = load_json(tr / "ui_texts" / "zh_Hans.json")
    ui_flat: dict[str, str] = {}
    for path, kv in src_ui.items():
        if not isinstance(kv, dict) or path == "__global__":
            continue
        for k in kv:
            if k in lookup and k not in ui_flat:
                ui_flat[k] = lookup[k]
    global_kv = src_ui.get("__global__", {})
    if isinstance(global_kv, dict):
        for k in global_kv:
            if k not in lookup or k in ui_flat:
                continue
            if len(k) == 1 and len(lookup[k]) > 1:
                continue
            ui_flat[k] = lookup[k]
    if ui_flat:
        dump_json(ui_flat, args.out / "ui_texts" / f"{lang}.json", indent=None)
        manifest["ui_texts"] = md5_flat_dict(ui_flat)
        # Mirror fallback ui_misc where AbyssMod v1.2.0 checks legacy/add-on/ui_misc
        dump_json(ui_flat, args.out / "legacy" / "add-on" / "ui_misc" / f"{lang}.json", indent=None)
        dump_json(ui_flat, args.out / "add-on" / "ui_misc" / f"{lang}.json", indent=None)
        manifest["add_on"]["ui_misc"] = md5_flat_dict(ui_flat)

    # 4) novels
    novel_lines = 0
    for nf in sorted((tr / "novels").glob("*/zh_Hans.json")):
        nid = nf.parent.name
        src_n = load_json(nf)
        out_n = {
            k: style_novel_line(
                lookup[k],
                size=args.novel_size,
                cspace=args.novel_cspace,
                line_height=args.novel_line_height,
                wrap=args.novel_wrap,
                max_lines=args.novel_max_lines,
                space_em=args.novel_space,
            )
            for k in src_n
            if k in lookup
        }
        if out_n:
            dump_json(out_n, args.out / "novels" / nid / f"{lang}.json", indent=None)
            manifest["novels"][nid] = md5_flat_dict(out_n)
            novel_lines += len(out_n)

    # 5) manifest (exact s88037zz rebuild_manifest.py formula: top-level flat strings only for meta hash)
    top_for_meta = {
        k: v for k, v in manifest.items()
        if k not in ("hash", "novels", "add_on", "other") and isinstance(v, str)
    }
    manifest["hash"] = md5_flat_dict(top_for_meta)
    dump_json(manifest, args.out / "manifest" / f"{lang}.json", indent=2)

    print(f"Exported PC AbyssMod v1.2.0 layout -> {args.out}")
    print(f"  names    : {len(out_names):>6,}")
    print(f"  m_*      : {m_entries:>6,} entries across {m_count} tables")
    print(f"  ui_texts : {len(ui_flat):>6,} entries (+ add-on/legacy ui_misc)")
    print(f"  novels   : {len(manifest['novels']):>6,} files ({novel_lines:,} lines)")
    print(f"  manifest : {manifest['hash']}")

    if args.deploy:
        if not args.pc_cache.is_dir():
            raise SystemExit(f"PC cache dir not found: {args.pc_cache}")
        copied = 0
        for src in args.out.rglob(f"{lang}.json"):
            rel = src.relative_to(args.out)
            dst = args.pc_cache / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied += 1
        print(f"Deployed {copied} {lang}.json files -> {args.pc_cache} (zh_Hant.json untouched)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
