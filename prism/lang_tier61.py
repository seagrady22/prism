"""Skeleton extractors for Tier-61 universal OSS languages (stdlib only):
Silicon ASIC LEF/DEF/SDF Physical Design (`.lef`, `.def`, `.sdf`),
HAProxy / Caddy Proxy Config (`.haproxy`, `.caddy`),
ASP.NET Blazor / Razor Components (`.razor`, `.cshtml`), XLIFF Localization XML (`.xliff`),
and Apache Avro Schema (`.avsc`).

Expands Prism v10.8 to 291 universal languages (100% Python stdlib, zero external deps).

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
    "extract_lef_def_sdf_skeleton",
    "extract_haproxy_caddy_skeleton",
    "extract_razor_skeleton",
    "extract_xliff_skeleton",
    "extract_avsc_skeleton",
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
# 1. Silicon ASIC Physical Design LEF / DEF / SDF (.lef, .def, .sdf)
# =============================================================================

_LEF_START_RX = re.compile(
    r"^\s*(LAYER|VIA|VIARULE|SITE|MACRO|UNITS|PROPERTYDEFINITIONS|SPACING|NONDEFAULTRULE)\s+([A-Za-z0-9_./:-]+)?"
)
_DEF_SEC_RX = re.compile(
    r"^\s*(COMPONENTS|PINS|SPECIALNETS|NETS|VIAS|REGIONS|GROUPS|BLOCKAGES|SLOTS|FILLS|SCANCHAINS|PROPERTYDEFINITIONS)\b"
)
_SDF_CELL_RX = re.compile(r"^\s*\(\s*(DELAYFILE|CELL|TIMINGCHECK|DELAY|IOPATH)\b")


def extract_lef_def_sdf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Silicon ASIC LEF/DEF/SDF (`.lef`, `.def`, `.sdf`): `MACRO`/`LAYER`/`SITE`, `COMPONENTS`/`NETS`, and SDF `(CELL ...)` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0

    def emit_chunked(st: int, en: int, kind: str, sym: str, sig: str) -> None:
        if (en - st) > 180:
            cur = st
            part = 1
            while cur <= en:
                cen = min(en, cur + 139)
                csig = sig if cur == st else _sig_from_line(next((lines[k] for k in range(cur, cen + 1) if lines[k].strip()), sig))
                events.append(_mk(lines, path, cur, cen, kind, unique(f"{sym[:38]}_p{part}", cur + 1), b, csig))
                cur = cen + 1
                part += 1
        else:
            events.append(_mk(lines, path, st, en, kind, unique(sym[:48], st + 1), b, sig))

    if path.lower().endswith(".sdf"):
        i = 0
        while i < n:
            m = _SDF_CELL_RX.match(lines[i])
            if m and m.group(1) == "CELL":
                st = _attach_prefix_doc(lines, i, floor, ("//", "/*"))
                depth = 0
                seen = False
                en = i
                for k in range(i, n):
                    for ch in lines[k]:
                        if ch == "(":
                            depth += 1
                            seen = True
                        elif ch == ")" and seen:
                            depth -= 1
                            if depth == 0:
                                en = k
                                break
                    if seen and depth == 0:
                        break
                else:
                    en = n - 1
                emit_chunked(st, en, "class", f"CELL_L{i+1}", _sig_from_line(lines[i]))
                floor = en + 1
                i = en + 1
                continue
            i += 1
        return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)

    i = 0
    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("#"):
            i += 1
            continue
        md = _DEF_SEC_RX.match(ln)
        if md:
            sec = md.group(1)
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            end_pat = re.compile(rf"^\s*END\s+{sec}\b")
            en = i
            j = i + 1
            while j < n:
                if end_pat.match(lines[j]):
                    en = j
                    break
                j += 1
            else:
                en = n - 1
            emit_chunked(st, en, "class", sec, _sig_from_line(ln))
            floor = en + 1
            i = en + 1
            continue
        ml = _LEF_START_RX.match(ln)
        if ml:
            kw, nm = ml.group(1), (ml.group(2) or "").rstrip(";")
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            end_rx = re.compile(rf"^\s*END\s+{re.escape(nm)}\b" if nm else rf"^\s*END\s+{kw}\b")
            en = i
            j = i + 1
            while j < n:
                if end_rx.match(lines[j]) or (lines[j].strip() == f"END {kw}"):
                    en = j
                    break
                j += 1
            else:
                en = min(n - 1, i + 120)
            sym = f"{kw}:{nm}" if nm else kw
            kind = "class" if kw in ("MACRO", "LAYER", "SITE") else "const"
            emit_chunked(st, en, kind, sym, _sig_from_line(ln))
            floor = en + 1
            i = en + 1
            continue
        i += 1

    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 2. HAProxy / Caddy Proxy Config (.haproxy, .caddy)
# =============================================================================

_HAP_SEC_RX = re.compile(r"^\s*(global|defaults|frontend|backend|listen|resolvers|peers|mailers|userlist|cache|ring|program)\b(?:\s+([A-Za-z0-9_.:/-]+))?")
_CADDY_TMPL_RX = re.compile(r"\{\{.*?\}\}")
_CADDY_BLK_RX = re.compile(r"^([^\s#].*?)\{\s*(?:#.*)?$")
_CADDY_MATCHER_RX = re.compile(r"^(@[A-Za-z0-9_.-]+)\b")


def extract_haproxy_caddy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """HAProxy / Caddy (`.haproxy`, `.caddy`): `global`/`frontend`/`backend`/`listen` sections or Caddy site/matcher blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0

    if path.lower().endswith(".caddy") or any(_CADDY_BLK_RX.match(_CADDY_TMPL_RX.sub("", ln)) for ln in lines[:40]):
        i = 0
        while i < n:
            clean_ln = _CADDY_TMPL_RX.sub("", lines[i])
            m = _CADDY_BLK_RX.match(clean_ln)
            if not m:
                mm = _CADDY_MATCHER_RX.match(clean_ln)
                if mm and "{" not in clean_ln:
                    st = _attach_prefix_doc(lines, i, floor, ("#",))
                    events.append(_mk(lines, path, st, i, "const", unique(f"matcher:{mm.group(1)}", st + 1), b, _sig_from_line(lines[i])))
                    floor = i + 1
                i += 1
                continue
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            depth = 0
            seen = False
            en = i
            for k in range(i, n):
                code = _CADDY_TMPL_RX.sub("", lines[k]).split("#", 1)[0]
                for ch in code:
                    if ch == "{":
                        depth += 1
                        seen = True
                    elif ch == "}" and seen:
                        depth -= 1
                        if depth == 0:
                            en = k
                            break
                if seen and depth == 0:
                    break
            else:
                en = n - 1
            site = re.sub(r"[^A-Za-z0-9_.:-]+", "_", m.group(1).strip()).strip("_")[:40] or "site"
            events.append(_mk(lines, path, st, en, "class", unique(site, st + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = en + 1
        return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)

    anchors = []
    for i, ln in enumerate(lines):
        if ln and not ln[0].isspace():
            m = _HAP_SEC_RX.match(ln)
            if m:
                lbl = f"{m.group(1)}_{m.group(2)}" if m.group(2) else m.group(1)
                anchors.append((i, lbl, _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    for ai, (idx, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        events.append(_mk(lines, path, st, en, "class", unique(lbl[:48], st + 1), b, sig))
        floor = en + 1
    return tuple(events)


# =============================================================================
# 3. ASP.NET Blazor / Razor Components (.razor, .cshtml)
# =============================================================================

_RAZOR_DIR_RX = re.compile(
    r"^\s*@(?:using|namespace|inject|inherits|implements|typeparam|layout|attribute|page|model|addTagHelper|removeTagHelper|tagHelperPrefix|preservewhitespace)\b"
)
_RAZOR_CODE_RX = re.compile(r"^\s*@(code|functions)\b")
_RAZOR_SEC_RX = re.compile(r"^\s*@section\s+([A-Za-z_][A-Za-z0-9_]*)")
_RAZOR_BRACE_RX = re.compile(r"^\s*@\{")


def _razor_brace_end(lines: Sequence[str], start: int) -> int:
    depth = 0
    seen = False
    n = len(lines)
    for k in range(start, n):
        ln = lines[k]
        j = 0
        L = len(ln)
        in_str: str | None = None
        while j < L:
            ch = ln[j]
            if in_str:
                if ch == "\\" and j + 1 < L:
                    j += 2
                    continue
                if ch == in_str:
                    in_str = None
                j += 1
                continue
            if ch == "/" and j + 1 < L and ln[j + 1] == "/":
                break
            if ch in ('"', "'"):
                in_str = ch
            elif ch == "{":
                depth += 1
                seen = True
            elif ch == "}" and seen:
                depth -= 1
                if depth == 0:
                    return k
            j += 1
    return n - 1


def extract_razor_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """ASP.NET Blazor/Razor (`.razor`, `.cshtml`): directives, `@code`/`@functions`/`@section`, and chunked markup."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def _emit_chunked(st: int, en: int, kind: str, base_lbl: str, sig: str) -> None:
        if en - st + 1 <= 180:
            events.append(_mk(lines, path, st, en, kind, unique(base_lbl, st + 1), b, sig))
            return
        cur = st
        part = 1
        while cur <= en:
            ce = min(en, cur + 139)
            csig = sig if part == 1 else _sig_from_line(lines[cur].strip() or base_lbl)
            events.append(_mk(lines, path, cur, ce, kind, unique(f"{base_lbl}_p{part}", cur + 1), b, csig))
            cur = ce + 1
            part += 1

    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("@*") or s.startswith("<!--"):
            i += 1
            continue
        if _RAZOR_DIR_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("@*", "<!--", "//"))
            en = i
            j = i + 1
            while j < n and (not lines[j].strip() or _RAZOR_DIR_RX.match(lines[j])):
                if _RAZOR_DIR_RX.match(lines[j]):
                    en = j
                j += 1
            _emit_chunked(st, en, "imports", "directives", _sig_from_line(ln))
            floor = en + 1
            i = en + 1
            continue
        m_code = _RAZOR_CODE_RX.match(ln)
        if m_code:
            st = _attach_prefix_doc(lines, i, floor, ("@*", "<!--", "//"))
            en = _razor_brace_end(lines, i)
            _emit_chunked(st, en, "class", f"@{m_code.group(1)}", _sig_from_line(ln))
            floor = en + 1
            i = en + 1
            continue
        m_sec = _RAZOR_SEC_RX.match(ln)
        if m_sec:
            st = _attach_prefix_doc(lines, i, floor, ("@*", "<!--", "//"))
            en = _razor_brace_end(lines, i)
            _emit_chunked(st, en, "func", f"section:{m_sec.group(1)}", _sig_from_line(ln))
            floor = en + 1
            i = en + 1
            continue
        if _RAZOR_BRACE_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("@*", "<!--", "//"))
            en = _razor_brace_end(lines, i)
            _emit_chunked(st, en, "func", "code_block", _sig_from_line(ln))
            floor = en + 1
            i = en + 1
            continue
        # Contiguous Razor template / HTML markup until next directive or @code/@functions/@section/@{
        st = _attach_prefix_doc(lines, i, floor, ("@*", "<!--"))
        j = i + 1
        while j < n:
            if (
                _RAZOR_DIR_RX.match(lines[j])
                or _RAZOR_CODE_RX.match(lines[j])
                or _RAZOR_SEC_RX.match(lines[j])
                or _RAZOR_BRACE_RX.match(lines[j])
            ):
                break
            j += 1
        en = j - 1
        while en > i and not lines[en].strip():
            en -= 1
        tag_m = re.match(r"^\s*<([A-Za-z][A-Za-z0-9_.:-]*)", ln)
        lbl = f"markup:{tag_m.group(1)}" if tag_m else "markup"
        _emit_chunked(st, en, "const", lbl, _sig_from_line(ln))
        floor = en + 1
        i = en + 1
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 4. XLIFF Localization XML (.xliff)
# =============================================================================

_XLF_FILE_RX = re.compile(r"^\s*<(file|group)\b([^>]*)")
_XLF_ID_RX = re.compile(r'\b(?:original|id)\s*=\s*"([^"]+)"')


def extract_xliff_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """XLIFF XML (`.xliff`): `<file>`/`<group>` blocks chunked cleanly."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0
    while i < n:
        m = _XLF_FILE_RX.match(lines[i])
        if not m:
            i += 1
            continue
        tag, attrs = m.group(1), m.group(2)
        st = _attach_prefix_doc(lines, i, floor, ("<!--",))
        close_tok = f"</{tag}>"
        en = i
        if "/>" not in lines[i] and close_tok not in lines[i]:
            j = i + 1
            while j < n:
                if close_tok in lines[j]:
                    en = j
                    break
                j += 1
            else:
                en = n - 1
        mid = _XLF_ID_RX.search(attrs)
        nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", mid.group(1)).strip("_")[:32] if mid else tag
        if (en - st) > 180:
            cur = st
            part = 1
            while cur <= en:
                cen = min(en, cur + 139)
                csig = _sig_from_line(lines[i] if cur == st else next((lines[k] for k in range(cur, cen + 1) if lines[k].strip()), lines[i]))
                events.append(_mk(lines, path, cur, cen, "class", unique(f"{tag}:{nm}_p{part}", cur + 1), b, csig))
                cur = cen + 1
                part += 1
        else:
            events.append(_mk(lines, path, st, en, "class", unique(f"{tag}:{nm}", st + 1), b, _sig_from_line(lines[i])))
        floor = en + 1
        i = en + 1
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 5. Apache Avro Schema (.avsc)
# =============================================================================

_AVSC_KEY_RX = re.compile(r'^\s*"(namespace|type|name|doc|fields|symbols|aliases|items|values)"\s*:')


def extract_avsc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Apache Avro Schema (`.avsc`): top-level schema metadata and `"fields"` / `"symbols"` blocks (chunked <=140L)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    # Find depth-1 JSON keys inside root `{ ... }`
    depth = 0
    anchors: list[tuple[int, str]] = []
    for i, ln in enumerate(lines):
        if depth == 1:
            mk = _AVSC_KEY_RX.match(ln)
            if mk:
                anchors.append((i, mk.group(1)))
        for ch in ln:
            if ch in "{[":
                depth += 1
            elif ch in "}]" and depth > 0:
                depth -= 1

    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="const")

    # Group contiguous scalar header keys (`namespace`, `type`, `name`, `doc`)
    ai = 0
    while ai < len(anchors):
        idx, key = anchors[ai]
        if key in ("namespace", "type", "name", "doc", "aliases"):
            j = ai
            while j + 1 < len(anchors) and anchors[j + 1][1] in ("namespace", "type", "name", "doc", "aliases"):
                j += 1
            nxt = anchors[j + 1][0] if j + 1 < len(anchors) else n
            en = nxt - 1
            while en > idx and not lines[en].strip():
                en -= 1
            st = 0 if not events else idx
            events.append(_mk(lines, path, st, en, "imports", unique("avro_header", st + 1), b, _sig_from_line(lines[idx])))
            ai = j + 1
            continue
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = nxt - 1
        while en > idx and not lines[en].strip():
            en -= 1
        st = 0 if not events else idx
        if (en - st) > 180:
            cur = st
            part = 1
            while cur <= en:
                cen = min(en, cur + 139)
                csig = _sig_from_line(lines[idx] if cur == st else next((lines[k] for k in range(cur, cen + 1) if lines[k].strip()), lines[idx]))
                events.append(_mk(lines, path, cur, cen, "class", unique(f"avro_{key}_p{part}", cur + 1), b, csig))
                cur = cen + 1
                part += 1
        else:
            events.append(_mk(lines, path, st, en, "class", unique(f"avro_{key}", st + 1), b, _sig_from_line(lines[idx])))
        ai += 1

    return tuple(events)
