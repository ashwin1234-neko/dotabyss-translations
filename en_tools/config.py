"""Shared paths, hashing, JSON I/O, and text helpers for the dotabyss-en pipeline."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Iterable

EN_ROOT = Path(__file__).resolve().parent.parent
DMM_ROOT = EN_ROOT.parent
DEFAULT_UPSTREAM = DMM_ROOT / "dotabyss-x-mod"
DEFAULT_PC_GAME = DMM_ROOT / "dotabyss_cl"
DEFAULT_PC_CACHE = DEFAULT_PC_GAME / "BepInEx" / "plugins" / "AbyssMod" / "cache" / "translations"
DEFAULT_PC_DUMP = DEFAULT_PC_GAME / "BepInEx" / "plugins" / "AbyssMod" / "dump"

TM_DIR = EN_ROOT / "tm"
TM_FILE = TM_DIR / "en_tm.json"
GLOSSARY_FILE = TM_DIR / "glossary_en.json"
INVENTORY_FILE = TM_DIR / "inventory.json"
DELTA_FILE = TM_DIR / "delta_queue.jsonl"

OUT_ZTZTFDSF = EN_ROOT / "translations"
OUT_PC = EN_ROOT / "dist_pc" / "translations"

# Matches ztztfdsf/tools/build_global_fallback.py junk markers
PLACEHOLDER_JUNK = (
    "一二三四五",
    "テキストテキスト",
    "あいうえお",
    "ダミー",
    "五六七八九十",
    "七八九十一二三四",
)

# Kana (excluding middle dot ・ U+30FB and prolonged sound mark ー U+30FC) + CJK Unified Ideographs
RE_KANA = re.compile(r"[\u3040-\u309F\u30A1-\u30FA\u30FD-\u30FE\u31F0-\u31FF\uFF66-\uFF9D]")
RE_CJK = re.compile(r"[\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF]")
RE_PLACEHOLDER = re.compile(r"\{\d+\}")
# Match real Unity/TMP rich-text tags and <user>, NOT character-variant brackets like <Brothel> or <Swimsuit>
RE_TAG = re.compile(r"</?(?:color|b|i|u|s|size|br|sprite|align|mark|sub|sup|nobr|line-height|space|voffset|indent|margin|pos|cspace|alpha|font|style|link|user)(?:=[^<>]*)?/?>", re.IGNORECASE)
# Matches bracketed/brace numeric values like 【{5%}】, 【{12.5%}】, 【{3}】, {0}
RE_NUM_TOKEN = re.compile(r"\{\d+(?:\.\d+)?[%％]?\}|\d+(?:\.\d+)?[%％]")
RE_IDLIKE = re.compile(r"^[A-Za-z0-9_\-./]{1,3}[\d\-./]*$")


def load_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return {} if default is None else default
    return json.loads(path.read_text(encoding="utf-8-sig"))


def dump_json(obj: Any, path: Path, *, indent: int | None = 1, sort_keys: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, indent=indent, sort_keys=sort_keys)
    path.write_text(text + ("\n" if indent is not None else ""), encoding="utf-8", newline="\n")


def md5_entries(pairs: Iterable[tuple[str, str]]) -> str:
    """Exact StringTableHash.ComputeEntries MD5 used by both ztztfdsf and s88037zz AbyssMod."""
    h = hashlib.md5()
    for k, v in pairs:
        for s in (k, v):
            if s:
                h.update(str(s).encode("utf-8"))
            h.update(b"\x00")
    return h.hexdigest()


def md5_flat_dict(d: dict[str, str]) -> str:
    return md5_entries((k, d[k]) for k in sorted(d))


def is_placeholder_junk(key: str) -> bool:
    if any(j in key for j in PLACEHOLDER_JUNK):
        return True
    # Repeated dummy text like "本文本文本文..." (long string with very few distinct characters)
    stripped = re.sub(r"\s+", "", key)
    if len(stripped) >= 24 and len(set(stripped)) <= 3:
        return True
    return False


def extract_placeholders(s: str) -> list[str]:
    return sorted(RE_PLACEHOLDER.findall(s))


def extract_tags(s: str) -> list[str]:
    return sorted(RE_TAG.findall(s))


def has_cjk_or_kana(s: str) -> bool:
    return bool(RE_KANA.search(s) or RE_CJK.search(s))


def needs_translation(key: str) -> bool:
    """Return True if a source key actually contains JP/CJK text worth translating."""
    if not key or not key.strip():
        return False
    if is_placeholder_junk(key):
        return False
    if IDLIKE_ONLY(key):
        return False
    return has_cjk_or_kana(key)


def IDLIKE_ONLY(key: str) -> bool:
    return bool(RE_IDLIKE.match(key.strip()))


def normalize_numeric_template(key: str) -> str:
    """Collapse numeric tokens into <#N> to measure deduplication/templating potential."""
    # Preserve {0}, {1} runtime format placeholders; only collapse literal numbers / {5%} / {10}
    def repl(m: re.Match[str]) -> str:
        tok = m.group(0)
        if tok.startswith("{") and tok.endswith("}") and tok[1:-1].isdigit():
            # Ambiguous single-digit {1} inside 【{1}】 vs format arg {0}: treat % or multi-digit or >= 1 inside 【】 carefully
            return "<#N>"
        if "%" in tok or "％" in tok:
            return "<#P>"
        return "<#N>"

    # Only normalize inside 【...】 or explicit % tokens to avoid falsely collapsing distinct prose
    s = re.sub(r"【([^】]+)】", lambda bm: "【" + RE_NUM_TOKEN.sub(repl, bm.group(1)) + "】", key)
    return s


def load_tm(path: Path = TM_FILE) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    return load_json(path, {})


def save_tm(tm: dict[str, dict[str, Any]], path: Path = TM_FILE) -> None:
    dump_json(tm, path, indent=1, sort_keys=True)


def list_pc_m_tables(pc_cache: Path = DEFAULT_PC_CACHE) -> list[str]:
    if not pc_cache.exists():
        return []
    return sorted(p.name for p in pc_cache.iterdir() if p.is_dir() and p.name.startswith("m_"))


_RE_ANY_TAG = re.compile(r"<[^<>]*>")


def _visible_len(s: str) -> int:
    return len(_RE_ANY_TAG.sub("", s))


def wrap_long_segments(text: str, width: int) -> str:
    """Insert <br> at word boundaries in any <br>-separated segment whose visible length exceeds width."""
    if width <= 0 or not text:
        return text
    out_segs = []
    for seg in text.split("<br>"):
        while _visible_len(seg) > width:
            # find last space whose visible prefix length <= width (ignore spaces inside tags)
            best = -1
            depth = 0
            vis = 0
            for i, ch in enumerate(seg):
                if ch == "<":
                    depth += 1
                elif ch == ">":
                    depth = max(0, depth - 1)
                    continue
                if depth:
                    continue
                if ch == " " and vis <= width:
                    best = i
                vis += 1
            if best <= 0:
                break
            out_segs.append(seg[:best].rstrip())
            seg = seg[best + 1:].lstrip()
        out_segs.append(seg)
    return "<br>".join(out_segs)


def _split_words(text: str) -> list[str]:
    """Split on spaces that are outside rich-text tags."""
    words, buf, depth = [], [], 0
    for ch in text:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth = max(0, depth - 1)
        if ch == " " and depth == 0:
            if buf:
                words.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if buf:
        words.append("".join(buf))
    return words


def balance_lines(text: str, width: int, max_lines: int) -> str:
    """Re-flow a line into at most max_lines evenly balanced lines of ~width visible chars."""
    import math
    flat = text.replace("<br>", " ")
    words = _split_words(flat)
    if not words:
        return text
    total = sum(_visible_len(w) for w in words) + len(words) - 1
    n = max(1, min(max_lines, math.ceil(total / width)))
    target = math.ceil(total / n)
    lines, cur, cur_len = [], [], 0
    for w in words:
        wl = _visible_len(w)
        add = wl + (1 if cur else 0)
        if cur and cur_len + add > target and len(lines) < n - 1:
            lines.append(" ".join(cur))
            cur, cur_len = [w], wl
        else:
            cur.append(w)
            cur_len += add
    lines.append(" ".join(cur))
    return "<br>".join(lines)


def shrink_spaces(text: str, space_em: str) -> str:
    """Replace normal spaces (outside tags) with TMP <space=X> to narrow word gaps."""
    out, depth = [], 0
    for ch in text:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth = max(0, depth - 1)
        out.append(f"<space={space_em}>" if ch == " " and depth == 0 else ch)
    return "".join(out)


def style_novel_line(
    text: str,
    *,
    size: str = "",
    cspace: str = "",
    line_height: str = "",
    wrap: int = 0,
    max_lines: int = 0,
    space_em: str = "",
) -> str:
    """Optionally wrap/break a novel line with TMP rich-text tags at export time (leaves TM untouched)."""
    if not text:
        return text
    plain = "<size=" not in text.lower()
    if wrap and plain:
        text = balance_lines(text, wrap, max_lines) if max_lines else wrap_long_segments(text, wrap)
    if space_em and plain:
        text = shrink_spaces(text, space_em)
    if not size and not cspace and not line_height:
        return text
    # Leave explicit title banners / pre-sized lines untouched
    if "<size=" in text.lower():
        return text
    opens: list[str] = []
    closes: list[str] = []
    if line_height:
        opens.append(f"<line-height={line_height}>")
        closes.append("</line-height>")
    if cspace:
        opens.append(f"<cspace={cspace}>")
        closes.append("</cspace>")
    if size:
        opens.append(f"<size={size}>")
        closes.append("</size>")
    return "".join(opens) + text + "".join(reversed(closes))
