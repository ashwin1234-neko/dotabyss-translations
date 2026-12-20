#!/usr/bin/env python3
"""QA validator for EN translations (en_tm.json and/or exported translations/ tree).

Checks:
  1. Runtime format placeholders ({0}, {1}, ...) match identically between JP and EN.
  2. Rich-text tags (<color=...>, </color>, <br>, <b>, etc.) match identically.
  3. Line-ending style parity (\\r\\n vs \\n).
  4. Stray Japanese kana / CJK characters left in EN output (warnings or errors).
  5. Single-char JP keys never appear in __global__ (would break 1-char-per-TMP dialogue layout).
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from config import (
    OUT_ZTZTFDSF,
    TM_FILE,
    extract_placeholders,
    extract_tags,
    has_cjk_or_kana,
    load_json,
    load_tm,
)

RE_CAMEL = re.compile(r"[a-z][A-Z]")
RE_CAMEL_ALLOW = re.compile(r"(?:iOS|macOS|WiFi|YouTube|PlayStore|McDonald|DMM|HP|Lv|GR|SSR|SR|EX|PvP|PvE|Id|dMM|AppStore|GooglePlay|GitHub|AoE|DoT|HoT|Debuff|ReApply|CoOp|PvE)")


def check_pair(jp: str, en: str) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []
    if not en.strip():
        issues.append(("EMPTY", "translation is empty"))
        return issues
    p_jp, p_en = extract_placeholders(jp), extract_placeholders(en)
    if p_jp != p_en:
        issues.append(("PLACEHOLDER", f"jp={p_jp} en={p_en}"))
    t_jp, t_en = extract_tags(jp), extract_tags(en)
    if t_jp != t_en:
        issues.append(("TAG", f"jp={t_jp} en={t_en}"))
    if ("\r\n" in jp) != ("\r\n" in en) and ("\n" in jp or "\n" in en):
        issues.append(("NEWLINE", "CRLF/LF mismatch"))
    if has_cjk_or_kana(en):
        issues.append(("CJK_LEAK", "EN value still contains kana/CJK"))
    # Soft warnings: CamelCase crammed words & extreme length-ratio (catches batch-shifted items)
    cleaned_en = re.sub(r"</?[A-Za-z][^>]*>", " ", en)
    cleaned_en = cleaned_en.replace("\\n", " ").replace("\\r", " ")
    if RE_CAMEL.search(cleaned_en) and not RE_CAMEL_ALLOW.search(cleaned_en):
        issues.append(("CAMELCASE", "possible missing space between words"))
    if "<" not in jp and "\n" not in jp and len(jp) <= 6 and len(cleaned_en) >= 24:
        issues.append(("RATIO", f"short jp ({len(jp)}) -> long en ({len(cleaned_en)})"))
    return issues


def check_tm(tm_path: Path, max_print: int = 20) -> tuple[int, int]:
    tm = load_tm(tm_path)
    errors = warnings = shown = 0
    for jp, entry in tm.items():
        en = entry.get("en", "")
        if not en:
            continue
        for kind, msg in check_pair(jp, en):
            if kind in ("EMPTY", "PLACEHOLDER", "TAG"):
                errors += 1
            else:
                warnings += 1
            if shown < max_print:
                print(f"  [{kind}] {msg} | jp={jp!r} -> en={en!r}")
                shown += 1
    print(f"TM check ({tm_path.name}): {len(tm)} entries, {errors} errors, {warnings} warnings")
    return errors, warnings


def check_export(root: Path, lang: str = "en", max_print: int = 20) -> tuple[int, int]:
    errors = warnings = shown = 0
    ui_path = root / "ui_texts" / f"{lang}.json"
    if ui_path.exists():
        ui = load_json(ui_path)
        g = ui.get("__global__", {})
        if isinstance(g, dict):
            bad_single = [k for k in g if len(k) == 1 and len(g[k]) > 1]
            if bad_single:
                errors += len(bad_single)
                print(f"  [SINGLE_CHAR_GLOBAL] {len(bad_single)} single-char keys expanded in __global__: {bad_single[:10]}")
        for p, bucket in ui.items():
            if not isinstance(bucket, dict):
                continue
            for jp, en in bucket.items():
                if not isinstance(en, str):
                    continue
                for kind, msg in check_pair(jp, en):
                    if kind in ("EMPTY", "PLACEHOLDER", "TAG"):
                        errors += 1
                    else:
                        warnings += 1
                    if shown < max_print:
                        print(f"  [{kind}] {p}: {msg} | jp={jp!r} -> en={en!r}")
                        shown += 1
    print(f"Export check ({root}): {errors} errors, {warnings} warnings")
    return errors, warnings


def main() -> int:
    ap = argparse.ArgumentParser(description="QA validator for dotabyss-en")
    ap.add_argument("--tm", type=Path, default=TM_FILE)
    ap.add_argument("--export", type=Path, default=None, help=f"Optional exported translations dir (e.g. {OUT_ZTZTFDSF})")
    ap.add_argument("--lang", default="en")
    args = ap.parse_args()

    errors = 0
    if args.tm.exists():
        e, _ = check_tm(args.tm)
        errors += e
    else:
        print(f"TM file not found (skipped): {args.tm}")

    if args.export is not None:
        if args.export.exists():
            e, _ = check_export(args.export, args.lang)
            errors += e
        else:
            print(f"Export dir not found (skipped): {args.export}")

    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
