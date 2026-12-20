#!/usr/bin/env python3
"""Pluggable batch translator scaffold (Phase 0 stub — no API calls run unless configured).

Reads tm/delta_queue.jsonl, batches untranslated JP strings by tier, sends them to any
OpenAI-compatible endpoint (Ollama, LM Studio, vLLM, OpenRouter, OpenAI, etc.) using
tm/glossary_en.json + optional zh_ref context, validates tags/placeholders, and checkpoints
results straight into tm/en_tm.json.

Usage:
  py -3 en_tools/translate_delta.py --dry-run
  py -3 en_tools/translate_delta.py --tiers names --limit 50 \\
      --endpoint http://127.0.0.1:11434/v1/chat/completions --model qwen2.5:7b
"""
from __future__ import annotations

import argparse
import json
import os
import re
import urllib.request
from pathlib import Path

from config import (
    DELTA_FILE,
    GLOSSARY_FILE,
    RE_NUM_TOKEN,
    RE_PLACEHOLDER,
    RE_TAG,
    TM_FILE,
    is_placeholder_junk,
    load_json,
    load_tm,
    save_tm,
)
from qa_en import check_pair

RE_BRACKET = re.compile(r"【([^】]+)】")
RE_PROTECTED_TOKEN = re.compile(f"(?:{RE_TAG.pattern}|{RE_PLACEHOLDER.pattern})", re.IGNORECASE)


def mask_protected(s: str) -> tuple[str, list[tuple[str, str]]]:
    """Replace Unity rich-text tags, <user>, and {0}/{1} placeholders with [[0]], [[1]], ..."""
    mapping: list[tuple[str, str]] = []

    def repl(m: re.Match[str]) -> str:
        tok = f"[[{len(mapping)}]]"
        mapping.append((tok, m.group(0)))
        return tok

    return RE_PROTECTED_TOKEN.sub(repl, s), mapping


def unmask_protected(s: str, mapping: list[tuple[str, str]]) -> str:
    """Restore [[0]], [[1]], ... (and fallback <X0> / X0 if model drops brackets) to originals."""
    out = s
    for idx, (tok, orig) in enumerate(mapping):
        out = out.replace(tok, orig)
        out = out.replace(f"<X{idx}>", orig)
    return out


def match_newline_style(jp: str, en: str) -> str:
    """Normalize EN line endings to match JP (CRLF vs LF)."""
    if "\r\n" in jp:
        return en.replace("\r\n", "\n").replace("\n", "\r\n")
    return en.replace("\r\n", "\n")


def extract_num_slots(s: str) -> list[str]:
    """Extract literal numeric tokens inside 【...】 in order (e.g. ['{5%}', '10'])."""
    slots: list[str] = []
    for bm in RE_BRACKET.finditer(s):
        slots.extend(RE_NUM_TOKEN.findall(bm.group(1)))
    return slots


def mask_num_slots(s: str) -> tuple[str, list[str]]:
    """Replace numeric tokens inside 【...】 with sequential <N0>, <N1>, ... placeholders."""
    slots: list[str] = []

    def bracket_repl(bm: re.Match[str]) -> str:
        def num_repl(nm: re.Match[str]) -> str:
            idx = len(slots)
            slots.append(nm.group(0))
            return f"<N{idx}>"

        return "【" + RE_NUM_TOKEN.sub(num_repl, bm.group(1)) + "】"

    return RE_BRACKET.sub(bracket_repl, s), slots


def unmask_num_slots(s: str, slots: list[str]) -> str | None:
    """Restore <N0>, <N1>, ... placeholders with exact original numeric tokens."""
    out = s
    for idx, val in enumerate(slots):
        tok = f"<N{idx}>"
        if tok not in out:
            return None
        out = out.replace(tok, val)
    return out


def propagate_template_hit(
    masked_jp: str,
    masked_en: str,
    siblings: list[dict],
    tm: dict,
    *,
    tier_fallback: str,
) -> tuple[int, int]:
    """Apply a translated masked template across all sibling keys sharing the same pattern."""
    saved = flagged = 0
    for rec in siblings:
        jp = rec["jp"]
        if jp in tm and tm[jp].get("en"):
            continue
        _, slots = mask_num_slots(jp)
        filled = unmask_num_slots(masked_en, slots)
        if filled is None:
            flagged += 1
            continue
        issues = check_pair(jp, filled)
        hard_fail = any(k in ("EMPTY", "PLACEHOLDER", "TAG") for k, _ in issues)
        tm[jp] = {
            "en": filled,
            "status": "needs_review" if hard_fail or issues else "mt",
            "tier": rec.get("tier", tier_fallback),
            "issues": [f"{k}: {m}" for k, m in issues] if issues else [],
        }
        if issues:
            flagged += 1
        saved += 1
    return saved, flagged

BASE_SYSTEM_PROMPT = (
    "You are translating a Japanese dark-fantasy RPG (Dot Abyss / ドットアビス) into natural English.\n"
    "Rules:\n"
    "- Japanese (jp) is the source of truth. If zh_ref is given, use it only as context/disambiguation.\n"
    "- Keep ALL placeholders ({0}, {1}, <N0>, <N1>, [[0]], [[1]], <user>, ...), rich-text tags, "
    "and exact newline style unchanged.\n"
    "- Output ENGLISH ONLY (Latin alphabet). NEVER output Chinese (Simplified or Traditional) or Japanese kana/kanji.\n"
    "- Always keep normal spaces between English words (never CamelCase like CatastropheDetails).\n"
    "- Follow the provided glossary strictly for character names and recurring terms.\n"
    "- Return STRICT JSON object mapping each input id string to its English translation.\n"
    'Example: {"0":{"jp":"99話"},"1":{"jp":"[[0]]設定[[1]]"}} -> {"0":"99 Eps","1":"[[0]]Settings[[1]]"}'
)

BREVITY_PROMPTS = {
    "normal": (
        "\n- Keep UI labels concise so they fit game buttons."
    ),
    "high": (
        "\n- STRICT BREVITY (text must fit compact JP/CN UI boxes):\n"
        "  * Use the shortest clear, natural English phrasing possible.\n"
        "  * Drop filler words and unnecessary articles ('the', 'a', 'an', 'your', 'please').\n"
        "  * Prefer standard RPG abbreviations where appropriate (ATK, DEF, HP, CRIT, DMG, CD, Lv., Max, Pt, Sec/s).\n"
        "  * Never paraphrase or expand short labels into full sentences.\n"
        "  * For dialogue (if any), keep lines punchy and tight without losing meaning or tone."
    ),
}

TIER_HINTS = {
    "names": "\n- Current tier: NAMES/TITLES. Return only the concise translated name/title (no commentary or quotes).",
    "ui_paths": "\n- Current tier: UI LABELS/BUTTONS. Aim for 1-3 short words that fit narrow buttons/tabs.",
    "ui_global": "\n- Current tier: UI LABELS/MESSAGES. Keep buttons/labels terse; keep popups crisp and compact.",
    "static": "\n- Current tier: SKILL/ITEM TOOLTIPS. Use telegraphic RPG style (e.g. 'Every 30s: Grant self Passion Seal [<N0>]', 'HP >=50%: DEF +[<N0>]').",
    "pc_dump": "\n- Current tier: UI/TOOLTIP TEXT. Keep compact and punchy.",
    "novels": "\n- Current tier: STORY DIALOGUE. Natural, concise spoken English; preserve character voice.",
}


def build_system_prompt(brevity: str, tier: str) -> str:
    return BASE_SYSTEM_PROMPT + BREVITY_PROMPTS.get(brevity, "") + TIER_HINTS.get(tier, "")


def call_openai_compat(
    endpoint: str,
    api_key: str,
    model: str,
    messages: list[dict],
    timeout: int,
    temperature: float = 0.2,
    max_tokens: int = 1200,
) -> str:
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    return body["choices"][0]["message"]["content"]


def call_batch_resilient(
    endpoint: str,
    api_key: str,
    model: str,
    sys_prompt: str,
    glossary: dict[str, str],
    batch: list[tuple[str, list[dict]]],
    *,
    use_zh_ref: bool,
    use_templates: bool,
    timeout: int,
    temperature: float,
) -> dict[str, str]:
    """Translate a batch; on HTTP/JSON errors, retry then recursively split in half."""
    req_map = {}
    batch_tag_maps: list[list[tuple[str, str]]] = []
    for idx, (gkey, sibs) in enumerate(batch):
        masked_jp, tag_map = mask_protected(gkey)
        batch_tag_maps.append(tag_map)
        entry = {"jp": masked_jp}
        if use_zh_ref and sibs[0].get("zh_ref"):
            zh_val = sibs[0]["zh_ref"]
            if use_templates and gkey != sibs[0]["jp"]:
                zh_masked, zh_slots = mask_num_slots(zh_val)
                _, jp_slots = mask_num_slots(sibs[0]["jp"])
                if len(zh_slots) == len(jp_slots):
                    zh_val = zh_masked
            zh_tag_masked, zh_tag_map = mask_protected(zh_val)
            if len(zh_tag_map) == len(tag_map):
                zh_val = zh_tag_masked
            entry["zh_ref"] = zh_val
        req_map[str(idx)] = entry

    joined = "\n".join(gkey for gkey, _ in batch)
    relevant_glossary = {jp: en for jp, en in glossary.items() if jp in joined}
    user_payload = {"glossary": relevant_glossary, "items": req_map}
    messages = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
    ]

    last_err: Exception | None = None
    max_attempts = 2 if len(batch) == 1 else 1
    max_tokens = max(256, min(1500, int(len(batch) * 80 + sum(len(g) for g, _ in batch) * 1.5)))
    for _attempt in range(max_attempts):
        try:
            raw = call_openai_compat(
                endpoint, api_key, model, messages, timeout,
                temperature=temperature, max_tokens=max_tokens,
            )
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                out: dict[str, str] = {}
                for k, v in parsed.items():
                    if not isinstance(v, str):
                        continue
                    ks = str(k)
                    if ks.isdigit() and int(ks) < len(batch_tag_maps):
                        v = unmask_protected(v, batch_tag_maps[int(ks)])
                    out[ks] = v
                return out
        except Exception as exc:
            last_err = exc

    if len(batch) > 1:
        mid = len(batch) // 2
        left = call_batch_resilient(
            endpoint, api_key, model, sys_prompt, glossary, batch[:mid],
            use_zh_ref=use_zh_ref, use_templates=use_templates, timeout=timeout, temperature=temperature,
        )
        right = call_batch_resilient(
            endpoint, api_key, model, sys_prompt, glossary, batch[mid:],
            use_zh_ref=use_zh_ref, use_templates=use_templates, timeout=timeout, temperature=temperature,
        )
        merged = dict(left)
        for k, v in right.items():
            merged[str(int(k) + mid)] = v
        return merged

    print(f"  [SKIP] single item failed ({last_err}): {batch[0][0][:60]!r}")
    return {}


def main() -> int:
    ap = argparse.ArgumentParser(description="Batch-translate delta_queue.jsonl into en_tm.json")
    ap.add_argument("--delta", type=Path, default=DELTA_FILE)
    ap.add_argument("--tm", type=Path, default=TM_FILE)
    ap.add_argument("--glossary", type=Path, default=GLOSSARY_FILE)
    ap.add_argument("--tiers", nargs="*", default=None, help="Filter tiers (names, ui_paths, ui_global, static, pc_dump, novels)")
    ap.add_argument("--batch-size", type=int, default=40)
    ap.add_argument("--limit", type=int, default=0, help="Max items to translate (0 = all)")
    ap.add_argument("--use-zh-ref", action="store_true", help="Include upstream zh_Hans hint alongside jp")
    ap.add_argument("--endpoint", default=os.environ.get("DOTABYSS_LLM_ENDPOINT", ""))
    ap.add_argument("--model", default=os.environ.get("DOTABYSS_LLM_MODEL", ""))
    ap.add_argument("--api-key", default=os.environ.get("DOTABYSS_LLM_API_KEY", ""))
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-templates", action="store_true", help="Disable bracketed numeric template deduplication")
    ap.add_argument(
        "--brevity",
        choices=["normal", "high"],
        default="high",
        help="high = strict compact RPG/UI phrasing to fit JP/CN text boxes (default)",
    )
    ap.add_argument("--temperature", type=float, default=None, help="Override sampling temperature (default: 0.1 high, 0.2 normal)")
    args = ap.parse_args()
    temperature = args.temperature if args.temperature is not None else (0.1 if args.brevity == "high" else 0.2)

    if not args.delta.exists():
        raise SystemExit(f"Delta queue not found: {args.delta} (run sync_diff.py first)")

    tm = load_tm(args.tm)
    glossary = load_json(args.glossary, {})
    items = []
    with args.delta.open(encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            if args.tiers and rec["tier"] not in args.tiers:
                continue
            jp = rec["jp"]
            if jp in tm and tm[jp].get("en"):
                continue
            if is_placeholder_junk(jp):
                continue
            items.append(rec)
            if args.limit and len(items) >= args.limit:
                break

    # Group items by masked 【num/%】 template (for non-novel tiers) to avoid translating duplicates
    use_templates = not args.no_templates
    groups: list[tuple[str, list[dict]]] = []
    if use_templates:
        by_key: dict[str, list[dict]] = {}
        order: list[str] = []
        for rec in items:
            if rec["tier"] != "novels":
                masked, slots = mask_num_slots(rec["jp"])
                gkey = masked if slots else rec["jp"]
            else:
                gkey = rec["jp"]
            if gkey not in by_key:
                by_key[gkey] = []
                order.append(gkey)
            by_key[gkey].append(rec)
        groups = [(gkey, by_key[gkey]) for gkey in order]
    else:
        groups = [(rec["jp"], [rec]) for rec in items]

    saved_by_tmpl = len(items) - len(groups)
    print(
        f"Queued items: {len(items):,} -> {len(groups):,} unique requests "
        f"(template reuse saves {saved_by_tmpl:,}, batch_size={args.batch_size}, glossary={len(glossary)} terms)"
    )
    if args.dry_run or not args.endpoint or not args.model:
        if not args.dry_run:
            print("No --endpoint/--model provided; exiting without making API calls.")
        else:
            print("[dry-run] No API calls made.")
        for gkey, sibs in groups[:5]:
            print(f"  sample [{sibs[0]['tier']}] x{len(sibs)}: {gkey!r}")
        return 0

    done = flagged = 0
    for i in range(0, len(groups), args.batch_size):
        batch = groups[i : i + args.batch_size]
        batch_tier = batch[0][1][0]["tier"]
        sys_prompt = build_system_prompt(args.brevity, batch_tier)
        parsed = call_batch_resilient(
            args.endpoint,
            args.api_key,
            args.model,
            sys_prompt,
            glossary,
            batch,
            use_zh_ref=args.use_zh_ref,
            use_templates=use_templates,
            timeout=args.timeout,
            temperature=temperature,
        )
        for idx, (gkey, sibs) in enumerate(batch):
            en = parsed.get(str(idx))
            if not isinstance(en, str) or not en.strip():
                flagged += len(sibs)
                continue
            en = match_newline_style(gkey, en)
            if use_templates and gkey != sibs[0]["jp"]:
                s_ok, s_flag = propagate_template_hit(
                    gkey, en, sibs, tm, tier_fallback=sibs[0]["tier"]
                )
                done += s_ok
                flagged += s_flag
            else:
                jp = sibs[0]["jp"]
                issues = check_pair(jp, en)
                hard_fail = any(k in ("EMPTY", "PLACEHOLDER", "TAG") for k, _ in issues)
                tm[jp] = {
                    "en": en,
                    "status": "needs_review" if hard_fail or issues else "mt",
                    "tier": sibs[0]["tier"],
                    "issues": [f"{k}: {m}" for k, m in issues] if issues else [],
                }
                if issues:
                    flagged += 1
                done += 1

        save_tm(tm, args.tm)
        print(f"  progress: {min(i + args.batch_size, len(groups))}/{len(groups)} requests (saved {done}, flagged {flagged})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
