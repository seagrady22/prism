"""Skeleton extractors for Tier-57 universal OSS languages (stdlib only):
GNU Gettext PO (`.po`, `.pot`), Mozilla Project Fluent (`.ftl`),
INI / CFG Configuration (`.ini`, `.cfg`), Apple Plist / Xcode PBXProj (`.plist`, `.pbxproj`),
and Nginx Configuration (`.nginx`).

Expands Prism v10.4 (5,000-Repo Milestone!) to 271 universal languages (100% Python stdlib, zero external deps).

Every extractor enforces the strict Prism `SkeletonEvent` contract:
  - 1-based inclusive `(start_line, end_line)`, strictly ordered & disjoint (`next.start_line > prev.end_line`)
  - Leading comments / docstrings attached to their declaration
  - Non-empty clipped `signature`
  - Container declarations emit a header span (`start..line before first member`) with
    `container_end_line` on the container's closing line so nested members remain disjoint.
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_gettext_po_skeleton",
    "extract_fluent_ftl_skeleton",
    "extract_ini_cfg_skeleton",
    "extract_plist_pbxproj_skeleton",
    "extract_nginx_skeleton",
]


def _fallback_doc_event(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    for ln in lines:
        s = ln.strip()
        if s:
            return (_mk(lines, path, 0, n - 1, kind, unique("file_doc", 1), band, _sig_from_line(s)),)
    return ()


def _attach_prefix_doc(lines: Sequence[str], idx: int, floor: int, prefixes: tuple[str, ...]) -> int:
    cur = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            k -= 1
            continue
        if any(s.startswith(p) for p in prefixes):
            cur = k
            k -= 1
            continue
        break
    return cur


# =============================================================================
# 1. GNU Gettext PO / POT (.po, .pot)
# =============================================================================

_PO_ENTRY_RX = re.compile(r'^\s*(?:msgctxt|msgid)\s+"')
_PO_CONT_RX = re.compile(r'^\s*(?:msgid|msgid_plural|msgstr(?:\[\d+\])?|"|#\|)')


def extract_gettext_po_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """GNU Gettext (`.po`, `.pot`): header block plus chunked translation entries (capped <=120 lines)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    # Parse individual PO entries, then coalesce small adjacent entries into <=100-line sections
    raw_entries: list[tuple[int, int, str, str]] = []
    while i < n:
        s = lines[i].strip()
        if not s or s.startswith("#"):
            i += 1
            continue
        if _PO_ENTRY_RX.match(lines[i]):
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = i
            j = i + 1
            while j < n:
                js = lines[j].strip()
                if not js:
                    break
                if js.startswith("msgctxt "):
                    break
                if js.startswith("msgid ") and lines[i].strip().startswith("msgid "):
                    break
                if _PO_CONT_RX.match(lines[j]):
                    en = j
                    j += 1
                    continue
                break
            is_hdr = lines[i].strip() == 'msgid ""' and not raw_entries
            lbl = "po_header" if is_hdr else f"msg_L{i+1}"
            raw_entries.append((st, en, lbl, _sig_from_line(lines[i])))
            floor = en + 1
            i = en + 1
            continue
        i += 1

    if not raw_entries:
        return _fallback_doc_event(lines, path, b, unique)

    idx = 0
    while idx < len(raw_entries):
        st, en, lbl, sig = raw_entries[idx]
        if lbl == "po_header":
            events.append(_mk(lines, path, st, en, "imports", unique("po_header", st + 1), b, sig))
            idx += 1
            continue
        grp_st, grp_en = st, en
        cnt = 1
        j = idx + 1
        while j < len(raw_entries) and (raw_entries[j][1] - grp_st) <= 95 and cnt < 18:
            grp_en = raw_entries[j][1]
            cnt += 1
            j += 1
        sym = unique(f"po_msgs_{st+1}" if cnt > 1 else lbl, grp_st + 1)
        events.append(_mk(lines, path, grp_st, grp_en, "const", sym, b, sig))
        idx = j

    # Capture trailing obsolete `#~` entries if substantial
    if events and events[-1].end_line < n:
        rem_st = events[-1].end_line
        first_nonblank = -1
        for k in range(rem_st, n):
            if lines[k].strip():
                first_nonblank = k
                break
        if first_nonblank != -1 and (n - first_nonblank) >= 3:
            cur = first_nonblank
            while cur < n:
                chunk_en = min(n - 1, cur + 119)
                sig_k = cur
                while sig_k <= chunk_en and not lines[sig_k].strip():
                    sig_k += 1
                if sig_k <= chunk_en:
                    events.append(
                        _mk(lines, path, cur, chunk_en, "doc", unique("po_obsolete", cur + 1), b, _sig_from_line(lines[sig_k]))
                    )
                cur = chunk_en + 1

    return tuple(events)


# =============================================================================
# 2. Mozilla Project Fluent (.ftl)
# =============================================================================

_FTL_SEC_RX = re.compile(r"^\s*#{2,3}\s+(.+)$")
_FTL_MSG_RX = re.compile(r"^(-?[A-Za-z][A-Za-z0-9_-]*)\s*=")


def extract_fluent_ftl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Mozilla Project Fluent (`.ftl`): `##`/`###` group headers and col-0 `message =` / `-term =` definitions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    raw_msgs: list[tuple[int, int, str, str, str]] = []
    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s:
            i += 1
            continue
        ms = _FTL_SEC_RX.match(ln)
        if ms and not raw_msgs:
            # Let section headers attach to next message, or emit standalone if standalone banner
            pass
        mm = _FTL_MSG_RX.match(ln)
        if mm:
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = i
            j = i + 1
            while j < n:
                nl = lines[j]
                if not nl.strip():
                    # Look ahead for indented continuation (e.g. `.attr =` or variant branch)
                    k = j + 1
                    while k < n and not lines[k].strip():
                        k += 1
                    if k < n and lines[k][0] in (" ", "\t"):
                        j = k
                        continue
                    break
                if nl[0] in (" ", "\t"):
                    en = j
                    j += 1
                    continue
                break
            mid = mm.group(1)
            kind = "const" if mid.startswith("-") else "func"
            raw_msgs.append((st, en, kind, mid.lstrip("-"), _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue
        i += 1

    if not raw_msgs:
        return _fallback_doc_event(lines, path, b, unique)

    # Coalesce short single-line messages into <=90-line groups when file has >30 messages
    if len(raw_msgs) <= 30:
        for st, en, kind, mid, sig in raw_msgs:
            events.append(_mk(lines, path, st, en, kind, unique(mid, st + 1), b, sig))
    else:
        idx = 0
        while idx < len(raw_msgs):
            st, en, kind, mid, sig = raw_msgs[idx]
            if (en - st) >= 6:
                events.append(_mk(lines, path, st, en, kind, unique(mid, st + 1), b, sig))
                idx += 1
                continue
            grp_en = en
            j = idx + 1
            while j < len(raw_msgs) and (raw_msgs[j][1] - st) <= 85 and (raw_msgs[j][1] - raw_msgs[j][0]) < 6:
                grp_en = raw_msgs[j][1]
                j += 1
            events.append(_mk(lines, path, st, grp_en, kind, unique(mid, st + 1), b, sig))
            idx = j

    return tuple(events)


# =============================================================================
# 3. INI / CFG Configuration (.ini, .cfg)
# =============================================================================

_INI_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]\s*(?:[#;].*)?$")


def extract_ini_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """INI / CFG (`.ini`, `.cfg`): `[section]` blocks plus any pre-section global key-value preamble."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str]] = []
    for i, ln in enumerate(lines):
        m = _INI_SEC_RX.match(ln)
        if m:
            anchors.append((i, m.group(1).strip(), _sig_from_line(ln)))

    if not anchors:
        # Flat key=value config without [section] headers: chunk into <=120-line blocks
        events: list[SkeletonEvent] = []
        cur = 0
        while cur < n:
            first_c = -1
            for k in range(cur, n):
                s = lines[k].strip()
                if s and not s.startswith(("#", ";")):
                    first_c = k
                    break
            if first_c == -1:
                break
            en = min(n - 1, cur + 119)
            events.append(_mk(lines, path, cur, en, "const", unique(f"cfg_block_{cur+1}", cur + 1), b, _sig_from_line(lines[first_c])))
            cur = en + 1
        return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)

    events = []
    floor = 0
    # Optional preamble before first [section] (chunked <=140L to avoid GIANT_CONST on large preambles)
    first_st = _attach_prefix_doc(lines, anchors[0][0], 0, ("#", ";"))
    if first_st > 0:
        for k in range(0, first_st):
            s = lines[k].strip()
            if s and not s.startswith(("#", ";")):
                cur = 0
                part = 1
                while cur < first_st:
                    cen = min(first_st - 1, cur + 139)
                    sig_k = next((j for j in range(cur, cen + 1) if lines[j].strip()), cur)
                    lbl = "global_defaults" if part == 1 else f"global_defaults_p{part}"
                    events.append(_mk(lines, path, cur, cen, "const", unique(lbl, cur + 1), b, _sig_from_line(lines[sig_k])))
                    cur = cen + 1
                    part += 1
                floor = first_st
                break

    for ai, (idx, sec_name, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#", ";"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#", ";")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        clean_name = re.sub(r"[^A-Za-z0-9_.:-]+", "_", sec_name).strip("_") or "section"
        # Split giant >200-line INI sections cleanly to avoid GIANT_CONST
        if (en - st) > 200:
            cur = st
            part = 1
            while cur <= en:
                cen = min(en, cur + 139)
                csig = sig if cur == st else _sig_from_line(next((lines[k] for k in range(cur, cen + 1) if lines[k].strip()), sig))
                events.append(_mk(lines, path, cur, cen, "class", unique(f"{clean_name[:40]}_p{part}", cur + 1), b, csig))
                cur = cen + 1
                part += 1
        else:
            events.append(_mk(lines, path, st, en, "class", unique(clean_name[:48], st + 1), b, sig))
        floor = en + 1

    return tuple(events)


# =============================================================================
# 4. Apple Property List / Xcode PBXProj (.plist, .pbxproj)
# =============================================================================

_PBX_BEGIN_RX = re.compile(r"^\s*/\*\s*Begin\s+([A-Za-z0-9_]+)\s+section\s*\*/")
_PBX_END_RX = re.compile(r"^\s*/\*\s*End\s+([A-Za-z0-9_]+)\s+section\s*\*/")
_PLIST_KEY_RX = re.compile(r"^\s*<key>([^<]+)</key>")


def extract_plist_pbxproj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Apple Property List (`.plist`) XML top-level `<key>` entries and Xcode `.pbxproj` `/* Begin PBX... section */` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []

    # Mode A: Xcode OpenStep `.pbxproj` (`/* Begin PBX... section */`)
    if path.lower().endswith(".pbxproj") or any(_PBX_BEGIN_RX.match(ln) for ln in lines[:120]):
        i = 0
        # Capture header before first section
        first_sec = next((k for k, ln in enumerate(lines) if _PBX_BEGIN_RX.match(ln)), -1)
        if first_sec > 0:
            sig_k = next((k for k in range(first_sec) if lines[k].strip()), 0)
            events.append(_mk(lines, path, 0, first_sec - 1, "imports", unique("pbxproj_header", 1), b, _sig_from_line(lines[sig_k])))
            i = first_sec
        while i < n:
            mb = _PBX_BEGIN_RX.match(lines[i])
            if mb:
                sec = mb.group(1)
                en = i
                j = i + 1
                while j < n:
                    if _PBX_END_RX.match(lines[j]):
                        en = j
                        break
                    j += 1
                else:
                    en = n - 1
                # Split giant PBX sections into <=140-line chunks
                if (en - i) > 200:
                    cur = i
                    part = 1
                    while cur <= en:
                        cen = min(en, cur + 139)
                        csig = _sig_from_line(lines[i]) if cur == i else _sig_from_line(next((lines[k] for k in range(cur, cen + 1) if lines[k].strip()), lines[i]))
                        events.append(_mk(lines, path, cur, cen, "class", unique(f"{sec}_p{part}", cur + 1), b, csig))
                        cur = cen + 1
                        part += 1
                else:
                    events.append(_mk(lines, path, i, en, "class", unique(sec, i + 1), b, _sig_from_line(lines[i])))
                i = en + 1
                continue
            i += 1
        # Trailing rootObject footer
        if events and events[-1].end_line < n:
            rem_st = events[-1].end_line
            sig_k = next((k for k in range(rem_st, n) if lines[k].strip()), -1)
            if sig_k != -1:
                events.append(_mk(lines, path, rem_st, n - 1, "const", unique("pbxproj_root", rem_st + 1), b, _sig_from_line(lines[sig_k])))
        return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)

    # Mode B: XML `.plist` — find top-level `<dict>` depth-1 `<key>` entries
    dict_depth = 0
    key_anchors: list[tuple[int, str]] = []
    for i, ln in enumerate(lines):
        if dict_depth == 1:
            mk = _PLIST_KEY_RX.match(ln)
            if mk:
                key_anchors.append((i, mk.group(1).strip()))
        # Track `<dict>` / `</dict>` nesting (ignoring self-closing `<dict/>`)
        opens = len(re.findall(r"<dict\b(?![^>]*/\s*>)", ln))
        closes = len(re.findall(r"</dict>", ln))
        dict_depth = max(0, dict_depth + opens - closes)

    if not key_anchors:
        return _fallback_doc_event(lines, path, b, unique)

    if key_anchors[0][0] > 0:
        sig_k = next((k for k in range(key_anchors[0][0]) if lines[k].strip()), 0)
        events.append(_mk(lines, path, 0, key_anchors[0][0] - 1, "imports", unique("plist_header", 1), b, _sig_from_line(lines[sig_k])))

    for ki, (idx, kname) in enumerate(key_anchors):
        nxt = key_anchors[ki + 1][0] if ki + 1 < len(key_anchors) else n
        en = nxt - 1
        while en > idx and not lines[en].strip():
            en -= 1
        cname = re.sub(r"[^A-Za-z0-9_.-]+", "_", kname).strip("_") or "key"
        if (en - idx) > 180:
            cur = idx
            part = 1
            while cur <= en:
                cen = min(en, cur + 139)
                csig = _sig_from_line(lines[idx] if cur == idx else next((lines[k] for k in range(cur, cen + 1) if lines[k].strip()), lines[idx]))
                events.append(_mk(lines, path, cur, cen, "const", unique(f"{cname[:40]}_p{part}", cur + 1), b, csig))
                cur = cen + 1
                part += 1
        else:
            events.append(_mk(lines, path, idx, en, "const", unique(cname[:48], idx + 1), b, _sig_from_line(lines[idx])))

    return tuple(events)


# =============================================================================
# 5. Nginx Configuration (.nginx)
# =============================================================================

_NGX_BLOCK_RX = re.compile(
    r"^\s*(events|http|stream|mail|server|upstream|location|map|geo|split_clients|types|limit_except|if)\b([^{;#]*)\{"
)
_NGX_INC_RX = re.compile(r"^\s*include\s+")
_NGX_DIR_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\b")


def _mask_nginx(lines: Sequence[str]) -> list[str]:
    out: list[str] = []
    for line in lines:
        res: list[str] = []
        i = 0
        m = len(line)
        in_s = ""
        while i < m:
            ch = line[i]
            if in_s:
                if ch == "\\" and i + 1 < m:
                    res.append("  ")
                    i += 2
                    continue
                if ch == in_s:
                    in_s = ""
                res.append(" ")
                i += 1
                continue
            if ch == "#":
                res.append(" " * (m - i))
                break
            if ch in ('"', "'"):
                in_s = ch
                res.append(" ")
                i += 1
                continue
            res.append(ch)
            i += 1
        out.append("".join(res))
    return out


def _ngx_brace_end(masked: Sequence[str], start: int, limit: int) -> int:
    depth = 0
    seen = False
    for k in range(start, limit):
        for ch in masked[k]:
            if ch == "{":
                depth += 1
                seen = True
            elif ch == "}":
                depth -= 1
                if seen and depth <= 0:
                    return k
    return limit - 1


def extract_nginx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Nginx Configuration (`.nginx`): `events`/`http`/`stream`/`server`/`upstream`/`location`/`map` blocks and directives."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_nginx(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def _emit_container_or_block(st: int, open_i: int, en: int, kw: str, arg: str, prefix: str = "") -> None:
        clean_arg = re.sub(r"[^A-Za-z0-9_./:-]+", "_", arg.strip()).strip("_")[:32]
        sym_base = f"{kw}_{clean_arg}" if clean_arg else kw
        full_sym = f"{prefix}.{sym_base}" if prefix else sym_base
        # Split nested `server`, `upstream`, `location`, `map` inside `http`/`stream`/`server`
        children: list[tuple[int, int, str, str, str]] = []
        if kw in ("http", "stream", "server") and en > open_i + 1:
            cfloor = open_i + 1
            cj = open_i + 1
            while cj < en:
                cm = _NGX_BLOCK_RX.match(masked[cj])
                if cm and cm.group(1) in ("server", "upstream", "location", "map", "geo", "limit_except"):
                    cst = _attach_prefix_doc(lines, cj, cfloor, ("#",))
                    cen = min(en - 1, _ngx_brace_end(masked, cj, en))
                    carg = re.sub(r"[^A-Za-z0-9_./:-]+", "_", cm.group(2).strip()).strip("_")[:28]
                    cname = f"{cm.group(1)}_{carg}" if carg else cm.group(1)
                    children.append((cst, cen, "method", cname, _sig_from_line(lines[cj])))
                    cfloor = cen + 1
                    cj = cen + 1
                    continue
                cj += 1
        if children:
            hdr_en = max(open_i, children[0][0] - 1)
            events.append(
                _mk(lines, path, st, hdr_en, "class", unique(full_sym, open_i + 1), b, _sig_from_line(lines[open_i]), container_end_line=en + 1)
            )
            for cst, cen, ckind, cname, csig in children:
                events.append(_mk(lines, path, cst, cen, ckind, unique(f"{full_sym}.{cname}", cst + 1), b, csig))
        else:
            kind = "class" if kw in ("http", "stream", "server", "upstream") else "func"
            events.append(_mk(lines, path, st, en, kind, unique(full_sym, open_i + 1), b, _sig_from_line(lines[open_i])))

    while i < n:
        ln = masked[i]
        s = ln.strip()
        if not s:
            i += 1
            continue

        mb = _NGX_BLOCK_RX.match(ln)
        if mb:
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = _ngx_brace_end(masked, i, n)
            _emit_container_or_block(st, i, en, mb.group(1), mb.group(2))
            floor = en + 1
            i = en + 1
            continue

        if _NGX_INC_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = i
            j = i + 1
            while j < n and (not masked[j].strip() or _NGX_INC_RX.match(masked[j])):
                if _NGX_INC_RX.match(masked[j]):
                    en = j
                j += 1
            events.append(_mk(lines, path, st, en, "imports", unique("ngx_includes", st + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = en + 1
            continue

        # Coalesce contiguous top-level scalar directives (`worker_processes`, `pid`, `error_log`, ...)
        md = _NGX_DIR_RX.match(ln)
        if md:
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = i
            j = i + 1
            while j < n and (en - st) < 80:
                js = masked[j].strip()
                if not js:
                    j += 1
                    continue
                if _NGX_BLOCK_RX.match(masked[j]) or _NGX_INC_RX.match(masked[j]):
                    break
                if "{" in masked[j]:
                    break
                en = j
                j += 1
            events.append(_mk(lines, path, st, en, "const", unique(md.group(1), st + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = en + 1
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)
