#!/usr/bin/env python3
"""Inventory & incremental diff tool.

Reads upstream ztztfdsf/dotabyss-x-mod translations (and optional local PC AbyssMod dump/),
deduplicates every Japanese source string across all tiers, measures numeric-template savings,
compares static m_* tables against dotabyss_cl's loaded m_* tables, and writes:
  - tm/inventory.json       (exact Phase 0 metrics)
  - tm/delta_queue.jsonl    (only JP keys missing from tm/en_tm.json, prioritized by tier)
"""
from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path
from typing import Any

from config import (
    DEFAULT_PC_CACHE,
    DEFAULT_PC_DUMP,
    DEFAULT_UPSTREAM,
    DELTA_FILE,
    INVENTORY_FILE,
    TM_FILE,
    dump_json,
    list_pc_m_tables,
    load_json,
    load_tm,
    needs_translation,
    normalize_numeric_template,
)


def main() -> int:
    ap = argparse.ArgumentParser(description="Inventory & diff upstream JP keys vs en_tm.json")
    ap.add_argument("--upstream", type=Path, default=DEFAULT_UPSTREAM)
    ap.add_argument("--pc-cache", type=Path, default=DEFAULT_PC_CACHE)
    ap.add_argument("--dump-dir", type=Path, default=DEFAULT_PC_DUMP)
    ap.add_argument("--tm", type=Path, default=TM_FILE)
    ap.add_argument("--out-inventory", type=Path, default=INVENTORY_FILE)
    ap.add_argument("--out-delta", type=Path, default=DELTA_FILE)
    ap.add_argument("--no-dump", action="store_true", help="Skip local PC dump/ folder")
    args = ap.parse_args()

    tr = args.upstream / "translations"
    if not tr.is_dir():
        raise SystemExit(f"Upstream translations folder not found: {tr}")

    tm = load_tm(args.tm)

    # Track tier membership + first-seen zh_Hans reference per unique JP key
    sources: dict[str, set[str]] = collections.defaultdict(set)
    zh_votes: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    raw_counts: dict[str, int] = collections.Counter()
    tier_unique: dict[str, set[str]] = collections.defaultdict(set)

    def record(tier: str, jp: str, zh: str | None = None) -> None:
        raw_counts[tier] += 1
        tier_unique[tier].add(jp)
        sources[jp].add(tier)
        if zh:
            zh_votes[jp][zh] += 1

    # 1) names
    names = load_json(tr / "names" / "zh_Hans.json")
    for k, v in names.items():
        if isinstance(v, str):
            record("names", k, v)

    # 2) static (nested: m_table -> field -> jp -> zh)
    static = load_json(tr / "static" / "zh_Hans.json")
    static_tables = sorted(static.keys())
    for tbl, fields in static.items():
        if not isinstance(fields, dict):
            continue
        for _fld, kv in fields.items():
            if not isinstance(kv, dict):
                continue
            for k, v in kv.items():
                if isinstance(v, str):
                    record("static", k, v)

    # 3) ui_texts (nested: path -> jp -> zh, incl. __global__)
    ui = load_json(tr / "ui_texts" / "zh_Hans.json")
    for path, kv in ui.items():
        if not isinstance(kv, dict):
            continue
        bucket = "ui_global" if path == "__global__" else "ui_paths"
        for k, v in kv.items():
            if isinstance(v, str):
                record(bucket, k, v)

    # 4) novels
    novels_root = tr / "novels"
    novel_files = sorted(novels_root.glob("*/zh_Hans.json")) if novels_root.is_dir() else []
    for nf in novel_files:
        data = load_json(nf)
        for k, v in data.items():
            if isinstance(v, str):
                record("novels", k, v)

    # 5) local PC AbyssMod dump/ (optional)
    dump_files: list[Path] = []
    if not args.no_dump and args.dump_dir.is_dir():
        dump_files = sorted(args.dump_dir.glob("*.json"))
        for df in dump_files:
            data = load_json(df)
            if isinstance(data, dict):
                for k in data:
                    if isinstance(k, str):
                        record("pc_dump", k, None)

    # Compare ztztfdsf static tables vs PC AbyssMod v1.2.0 loaded m_* tables
    pc_tables = list_pc_m_tables(args.pc_cache)
    set_up = set(static_tables)
    set_pc = set(pc_tables)

    # Classify unique keys
    all_unique = sorted(sources.keys())
    translatable = [k for k in all_unique if needs_translation(k)]
    skipped_non_jp = len(all_unique) - len(translatable)
    already_in_tm = [k for k in translatable if k in tm and tm[k].get("en")]
    missing = [k for k in translatable if k not in tm or not tm[k].get("en")]

    # Priority order: names -> ui_paths/ui_global -> static -> pc_dump -> novels
    tier_rank = {
        "names": 0,
        "ui_paths": 1,
        "ui_global": 2,
        "static": 3,
        "pc_dump": 4,
        "novels": 5,
    }

    def best_tier(k: str) -> str:
        return min(sources[k], key=lambda t: tier_rank.get(t, 99))

    missing_by_best_tier = collections.Counter(best_tier(k) for k in missing)
    total_by_best_tier = collections.Counter(best_tier(k) for k in translatable)

    # Measure total characters & numeric-template savings on translatable keys
    total_chars = sum(len(k) for k in translatable)
    missing_chars = sum(len(k) for k in missing)
    non_novel_missing = [k for k in missing if best_tier(k) != "novels"]
    novel_only_missing = [k for k in missing if best_tier(k) == "novels"]

    tmpl_groups: dict[str, int] = collections.Counter(normalize_numeric_template(k) for k in non_novel_missing)
    tmpl_saved = len(non_novel_missing) - len(tmpl_groups)

    # Also measure single-char JP keys (important for __global__ guard)
    single_char_keys = sum(1 for k in translatable if len(k) == 1)

    inventory: dict[str, Any] = {
        "upstream_dir": str(args.upstream),
        "raw_entries_by_tier": dict(sorted(raw_counts.items())),
        "raw_entries_total": sum(raw_counts.values()),
        "unique_keys_by_tier": {t: len(s) for t, s in sorted(tier_unique.items())},
        "unique_keys_total": len(all_unique),
        "translatable_unique_keys": len(translatable),
        "skipped_non_jp_or_junk": skipped_non_jp,
        "single_char_translatable_keys": single_char_keys,
        "already_translated_in_tm": len(already_in_tm),
        "missing_from_tm": len(missing),
        "translatable_by_primary_tier": dict(sorted(total_by_best_tier.items(), key=lambda kv: tier_rank.get(kv[0], 99))),
        "missing_by_primary_tier": dict(sorted(missing_by_best_tier.items(), key=lambda kv: tier_rank.get(kv[0], 99))),
        "novel_files": len(novel_files),
        "dump_files": len(dump_files),
        "translatable_jp_chars_total": total_chars,
        "missing_jp_chars_total": missing_chars,
        "non_novel_missing_keys": len(non_novel_missing),
        "non_novel_missing_jp_chars": sum(len(k) for k in non_novel_missing),
        "non_novel_unique_numeric_templates": len(tmpl_groups),
        "non_novel_template_dedup_savings": tmpl_saved,
        "novel_only_missing_keys": len(novel_only_missing),
        "novel_only_missing_jp_chars": sum(len(k) for k in novel_only_missing),
        "table_alignment": {
            "ztztfdsf_static_tables": len(static_tables),
            "pc_abyssmod_m_tables": len(pc_tables),
            "shared_tables": len(set_up & set_pc),
            "only_in_ztztfdsf": sorted(set_up - set_pc),
            "only_in_pc_abyssmod": sorted(set_pc - set_up),
        },
    }

    dump_json(inventory, args.out_inventory, indent=2, sort_keys=False)

    # Write delta queue in priority order (JSONL, easy to stream/batch)
    args.out_delta.parent.mkdir(parents=True, exist_ok=True)
    missing_sorted = sorted(missing, key=lambda k: (tier_rank.get(best_tier(k), 99), k))
    with args.out_delta.open("w", encoding="utf-8", newline="\n") as f:
        for k in missing_sorted:
            zh_ref = zh_votes[k].most_common(1)[0][0] if zh_votes[k] else ""
            rec = {
                "jp": k,
                "zh_ref": zh_ref,
                "tier": best_tier(k),
                "sources": sorted(sources[k]),
                "template": normalize_numeric_template(k) if best_tier(k) != "novels" else "",
            }
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print("=== Phase 0 Inventory ===")
    print(f"Raw entries across all files : {inventory['raw_entries_total']:,}")
    for t, c in sorted(raw_counts.items(), key=lambda kv: tier_rank.get(kv[0], 99)):
        print(f"  {t:<10} raw={c:>7,}   unique={len(tier_unique[t]):>7,}")
    print(f"Unique keys (all)            : {len(all_unique):,}")
    print(f"Translatable unique keys     : {len(translatable):,}  (skipped non-JP/junk: {skipped_non_jp:,})")
    print(f"Already in en_tm.json        : {len(already_in_tm):,}")
    print(f"Missing (queued in delta)    : {len(missing):,}")
    print("  By primary tier:")
    for t, c in inventory["missing_by_primary_tier"].items():
        print(f"    {t:<10} {c:>7,}")
    print(f"Non-novel missing            : {len(non_novel_missing):,} keys ({inventory['non_novel_missing_jp_chars']:,} JP chars)")
    print(f"  After 【num/%】 templating  : {len(tmpl_groups):,} templates (saves {tmpl_saved:,} keys)")
    print(f"Novel-only missing           : {len(novel_only_missing):,} keys ({inventory['novel_only_missing_jp_chars']:,} JP chars) across {len(novel_files)} files")
    print(f"Single-char JP keys guarded  : {single_char_keys:,}")
    print(f"Table alignment (m_*)        : {len(set_up & set_pc)} shared / {len(static_tables)} ztztfdsf / {len(pc_tables)} PC")
    if set_up - set_pc:
        print(f"  Only in ztztfdsf ({len(set_up - set_pc)}): {', '.join(sorted(set_up - set_pc)[:10])}{'...' if len(set_up - set_pc) > 10 else ''}")
    if set_pc - set_up:
        print(f"  Only in PC ({len(set_pc - set_up)}): {', '.join(sorted(set_pc - set_up))}")
    print(f"\nWrote {args.out_inventory}")
    print(f"Wrote {args.out_delta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
