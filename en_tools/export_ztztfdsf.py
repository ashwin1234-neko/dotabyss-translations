#!/usr/bin/env python3
"""Export tm/en_tm.json into ztztfdsf/dotabyss-x-mod's exact translations/ layout.

Produces:
  <out>/names/<lang>.json
  <out>/static/<lang>.json
  <out>/ui_texts/<lang>.json       (with single-char guard on __global__)
  <out>/novels/<id>/<lang>.json
  <out>/manifest/<lang>.json       (exact StringTableHash.ComputeEntries MD5)

By default omits untranslated entries so the game cleanly displays JP instead of blank strings.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from config import (
    DEFAULT_UPSTREAM,
    OUT_ZTZTFDSF,
    TM_FILE,
    dump_json,
    load_json,
    load_tm,
    md5_entries,
    md5_flat_dict,
    style_novel_line,
)


def main() -> int:
    ap = argparse.ArgumentParser(description="Export EN Translation Memory to ztztfdsf layout")
    ap.add_argument("--upstream", type=Path, default=DEFAULT_UPSTREAM)
    ap.add_argument("--tm", type=Path, default=TM_FILE)
    ap.add_argument("--out", type=Path, default=OUT_ZTZTFDSF)
    ap.add_argument("--lang", default="en")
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

    # 1) names
    src_names = load_json(tr / "names" / "zh_Hans.json")
    out_names = {k: lookup[k] for k in src_names if k in lookup}
    dump_json(out_names, args.out / "names" / f"{lang}.json")

    # 2) static (table -> field -> jp -> en)
    src_static = load_json(tr / "static" / "zh_Hans.json")
    out_static: dict[str, dict[str, dict[str, str]]] = {}
    static_entries = 0
    for tbl, fields in src_static.items():
        tbl_out: dict[str, dict[str, str]] = {}
        for fld, kv in fields.items():
            fld_out = {k: lookup[k] for k in kv if k in lookup}
            if fld_out:
                tbl_out[fld] = fld_out
                static_entries += len(fld_out)
        if tbl_out:
            out_static[tbl] = tbl_out
    dump_json(out_static, args.out / "static" / f"{lang}.json")

    # 3) ui_texts (path -> jp -> en, guarding __global__ against 1-char expansions)
    src_ui = load_json(tr / "ui_texts" / "zh_Hans.json")
    out_ui: dict[str, dict[str, str]] = {}
    ui_entries = 0
    skipped_single = 0
    for path, kv in src_ui.items():
        bucket: dict[str, str] = {}
        for k in kv:
            if k not in lookup:
                continue
            val = lookup[k]
            if path == "__global__" and len(k) == 1 and len(val) > 1:
                skipped_single += 1
                continue
            bucket[k] = val
        if bucket:
            out_ui[path] = bucket
            ui_entries += len(bucket)
    dump_json(out_ui, args.out / "ui_texts" / f"{lang}.json")

    # 4) novels
    (args.out / "novels").mkdir(parents=True, exist_ok=True)
    novel_hashes: dict[str, str] = {}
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
            dump_json(out_n, args.out / "novels" / nid / f"{lang}.json")
            novel_hashes[nid] = md5_flat_dict(out_n)
            novel_lines += len(out_n)

    # 5) manifest (exact ztztfdsf/tools/build_manifest.py algorithm)
    h_names = md5_flat_dict(out_names)
    h_ui = md5_entries(
        (p + "\u0001" + jp, out_ui[p][jp])
        for p in sorted(out_ui)
        for jp in sorted(out_ui[p])
    )
    h_static = md5_entries(
        (t + "\u0001" + f + "\u0001" + k, out_static[t][f][k])
        for t in sorted(out_static)
        for f in sorted(out_static[t])
        for k in sorted(out_static[t][f])
    )
    man = {
        "names": h_names,
        "static": h_static,
        "ui_texts": h_ui,
        "novels": novel_hashes,
        "replacements": {},  # omit ZH button PNGs unless EN replacements are added
    }
    man["hash"] = hashlib.md5(
        json.dumps(man, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    dump_json(man, args.out / "manifest" / f"{lang}.json")

    print(f"Exported ztztfdsf layout -> {args.out}")
    print(f"  names    : {len(out_names):>6,} / {len(src_names):,}")
    print(f"  static   : {static_entries:>6,} entries across {len(out_static)} tables")
    print(f"  ui_texts : {ui_entries:>6,} entries across {len(out_ui)} paths (guarded {skipped_single} 1-char __global__ keys)")
    print(f"  novels   : {len(novel_hashes):>6,} files ({novel_lines:,} lines)")
    print(f"  manifest : {man['hash']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
