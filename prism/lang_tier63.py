"""Skeleton extractors for Tier-63 universal OSS languages (stdlib only — HISTORIC 300-LANGUAGE MILESTONE!):
Terraform Variable Definitions (`.tfvars`), Apple Localizable Strings (`.strings`),
Visual Studio Native Project XML (`.vcxproj`, `.fsproj`, `.vbproj`),
PlantUML Include Diagrams (`.iuml` — #300!), and Yacc/Lex/BNF Grammars (`.yacc`, `.lex`, `.bnf` — #301!).

Expands Prism v11.0 to 301 universal languages (100% Python stdlib, zero external deps).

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
    "extract_tfvars_skeleton",
    "extract_apple_strings_skeleton",
    "extract_vs_proj_skeleton",
    "extract_plantuml_iuml_skeleton",
    "extract_yacc_bnf_skeleton",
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
# 1. Terraform Variable Definitions (.tfvars)
# =============================================================================

_TFV_ASSIGN_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*=")


def extract_tfvars_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Terraform Variable Definitions (`.tfvars`): top-level HCL `name = value` / map / list assignments."""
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
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith(("#", "//", "/*", "*")):
            i += 1
            continue
        m = _TFV_ASSIGN_RX.match(ln)
        if m:
            st = _attach_prefix_doc(lines, i, floor, ("#", "//"))
            depth = 0
            seen = False
            en = i
            for k in range(i, n):
                code = lines[k].split("#", 1)[0].split("//", 1)[0]
                in_s = False
                for j, ch in enumerate(code):
                    if ch == '"' and (j == 0 or code[j - 1] != "\\"):
                        in_s = not in_s
                    elif not in_s:
                        if ch in "{[(":
                            depth += 1
                            seen = True
                        elif ch in "}])" and depth > 0:
                            depth -= 1
                en = k
                if depth == 0:
                    break
            kind = "class" if seen and (en > i) else "const"
            if (en - st) > 180:
                cur = st
                part = 1
                while cur <= en:
                    cen = min(en, cur + 139)
                    csig = _sig_from_line(ln if cur == st else next((lines[k] for k in range(cur, cen + 1) if lines[k].strip()), ln))
                    events.append(_mk(lines, path, cur, cen, kind, unique(f"{m.group(1)}_p{part}", cur + 1), b, csig))
                    cur = cen + 1
                    part += 1
            else:
                events.append(_mk(lines, path, st, en, kind, unique(m.group(1), st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue
        i += 1

    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 2. Apple Localizable Strings (.strings)
# =============================================================================

_STR_PAIR_RX = re.compile(r'^\s*"((?:[^"\\]|\\.)+)"\s*=')


def extract_apple_strings_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Apple Localizable Strings (`.strings`): chunked `\"key\" = \"val\";` localization blocks with `/* ... */` docs."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    raw_items: list[tuple[int, int, str, str]] = []
    floor = 0
    i = 0

    while i < n:
        m = _STR_PAIR_RX.match(lines[i])
        if not m:
            i += 1
            continue
        # Attach leading /* ... */ or // comment
        st = i
        k = i - 1
        in_blk = False
        while k >= floor:
            ks = lines[k].strip()
            if not ks:
                k -= 1
                continue
            if in_blk:
                st = k
                if "/*" in ks:
                    in_blk = False
                k -= 1
                continue
            if ks.startswith("//"):
                st = k
                k -= 1
                continue
            if ks.endswith("*/"):
                st = k
                if "/*" not in ks:
                    in_blk = True
                k -= 1
                continue
            break
        en = i
        while en < n and ";" not in lines[en]:
            en += 1
        en = min(en, n - 1)
        key = re.sub(r"[^A-Za-z0-9_.-]+", "_", m.group(1)).strip("_")[:36] or f"str_{i+1}"
        raw_items.append((st, en, key, _sig_from_line(lines[i])))
        floor = en + 1
        i = en + 1

    if not raw_items:
        return _fallback_doc_event(lines, path, b, unique)

    events: list[SkeletonEvent] = []
    idx = 0
    while idx < len(raw_items):
        st, en, key, sig = raw_items[idx]
        grp_en = en
        cnt = 1
        j = idx + 1
        while j < len(raw_items) and (raw_items[j][1] - st) <= 95 and cnt < 25:
            grp_en = raw_items[j][1]
            cnt += 1
            j += 1
        events.append(_mk(lines, path, st, grp_en, "const", unique(key if cnt == 1 else f"strings_{st+1}", st + 1), b, sig))
        idx = j

    return tuple(events)


# =============================================================================
# 3. Visual Studio Native Project XML (.vcxproj, .fsproj, .vbproj)
# =============================================================================

_VSP_TAG_RX = re.compile(
    r"^\s*<(PropertyGroup|ItemGroup|ItemDefinitionGroup|Target|Import|ImportGroup|UsingTask|ProjectExtensions)\b([^>]*)"
)
_VSP_LBL_RX = re.compile(r'\b(?:Label|Name|Project|Condition)\s*=\s*"([^"]+)"')


def extract_vs_proj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Visual Studio Native/F#/VB Project (`.vcxproj`, `.fsproj`, `.vbproj`): labeled `<ItemGroup>`, `<PropertyGroup>`, `<ItemDefinitionGroup>`, `<Target>`, `<Import>`."""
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
        ln = lines[i]
        m = _VSP_TAG_RX.match(ln)
        if not m:
            i += 1
            continue
        tag, attrs = m.group(1), m.group(2)
        st = _attach_prefix_doc(lines, i, floor, ("<!--",))
        close_tok = f"</{tag}>"
        if "/>" in ln[m.start():] or close_tok in ln:
            en = i
        else:
            en = i
            j = i + 1
            while j < n:
                if close_tok in lines[j]:
                    en = j
                    break
                j += 1
            else:
                en = n - 1
        if tag == "Import" and en == i:
            j = i + 1
            while j < n and (not lines[j].strip() or (_VSP_TAG_RX.match(lines[j]) and _VSP_TAG_RX.match(lines[j]).group(1) == "Import" and "/>" in lines[j])):
                if lines[j].strip():
                    en = j
                j += 1
            events.append(_mk(lines, path, st, en, "imports", unique("Imports", st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue
        ml = _VSP_LBL_RX.search(attrs)
        lbl = re.sub(r"[^A-Za-z0-9_.-]+", "_", ml.group(1)).strip("_")[:30] if ml else ""
        sym = f"{tag}:{lbl}" if lbl else tag
        kind = "func" if tag in ("Target", "UsingTask") else "class"
        if (en - st) > 180:
            cur = st
            part = 1
            while cur <= en:
                cen = min(en, cur + 139)
                csig = _sig_from_line(ln if cur == st else next((lines[k] for k in range(cur, cen + 1) if lines[k].strip()), ln))
                events.append(_mk(lines, path, cur, cen, kind, unique(f"{sym}_p{part}", cur + 1), b, csig))
                cur = cen + 1
                part += 1
        else:
            events.append(_mk(lines, path, st, en, kind, unique(sym, st + 1), b, _sig_from_line(ln)))
        floor = en + 1
        i = en + 1

    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 4. PlantUML Include Diagrams (.iuml — #300!)
# =============================================================================

_IUML_INC_RX = re.compile(r"^\s*!(?:include|include_once|import|theme)\b")
_IUML_PROC_RX = re.compile(r"^\s*!(?:unquoted\s+)?(procedure|function)\s+\$?([A-Za-z_][A-Za-z0-9_]*)")
_IUML_ENDP_RX = re.compile(r"^\s*!(?:endprocedure|endfunction)\b")
_IUML_DEF_RX = re.compile(r"^\s*!(?:define|global\s+)?\$?([A-Za-z_][A-Za-z0-9_]*)\s*=")
_IUML_BLK_RX = re.compile(
    r"^\s*(?:abstract\s+)?(class|interface|enum|struct|state|object|entity|package|namespace|node|component|rectangle|skinparam|style)\s+([^{]+?)(?:\s*\{|\s*$)"
)


def extract_plantuml_iuml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """PlantUML Include (`.iuml` — #300!): `!include`, `!procedure`/`!function`, Allman/K&R `class`/`enum`/`skinparam` blocks, and diagram bodies."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def _is_allman_or_braced_blk(idx: int) -> re.Match | None:
        m = _IUML_BLK_RX.match(lines[idx])
        if not m:
            return None
        if "{" in lines[idx]:
            return m
        k = idx + 1
        while k < n and not lines[k].strip():
            k += 1
        if k < n and lines[k].strip().startswith("{"):
            return m
        return None

    def _is_anchor(idx: int) -> bool:
        ln = lines[idx]
        return bool(_IUML_INC_RX.match(ln) or _IUML_PROC_RX.match(ln) or _IUML_DEF_RX.match(ln) or _is_allman_or_braced_blk(idx))

    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("'"):
            i += 1
            continue
        if _IUML_INC_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("'",))
            en = i
            j = i + 1
            while j < n and (not lines[j].strip() or _IUML_INC_RX.match(lines[j])):
                if _IUML_INC_RX.match(lines[j]):
                    en = j
                j += 1
            events.append(_mk(lines, path, st, en, "imports", unique("iuml_includes", st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue
        mp = _IUML_PROC_RX.match(ln)
        if mp:
            st = _attach_prefix_doc(lines, i, floor, ("'",))
            en = i
            j = i + 1
            while j < n:
                if _IUML_ENDP_RX.match(lines[j]):
                    en = j
                    break
                j += 1
            else:
                en = n - 1
            events.append(_mk(lines, path, st, en, "func", unique(mp.group(2), st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue
        mb = _is_allman_or_braced_blk(i)
        if mb:
            st = _attach_prefix_doc(lines, i, floor, ("'",))
            depth = 0
            seen = False
            en = i
            for k in range(i, n):
                for ch in lines[k]:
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
            nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", mb.group(2).strip()).strip("_")[:36] or mb.group(1)
            events.append(_mk(lines, path, st, en, "class", unique(f"{mb.group(1)}:{nm}", st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue
        md = _IUML_DEF_RX.match(ln)
        if md:
            st = _attach_prefix_doc(lines, i, floor, ("'",))
            en = i
            j = i + 1
            while j < n and (en - st) < 80 and (not lines[j].strip() or _IUML_DEF_RX.match(lines[j])):
                if _IUML_DEF_RX.match(lines[j]):
                    en = j
                j += 1
            events.append(_mk(lines, path, st, en, "const", unique(md.group(1), st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue
        # Contiguous PlantUML diagram declarations / relationships (chunked <= 140L)
        st = _attach_prefix_doc(lines, i, floor, ("'",))
        j = i + 1
        while j < n and not _is_anchor(j):
            j += 1
        en = _attach_prefix_doc(lines, j, i + 1, ("'",)) - 1 if j < n else n - 1
        while en > i and not lines[en].strip():
            en -= 1
        if (en - st) > 180:
            cur, part = st, 1
            while cur <= en:
                cen = min(en, cur + 139)
                csig = _sig_from_line(ln if cur == st else next((lines[k] for k in range(cur, cen + 1) if lines[k].strip()), ln))
                events.append(_mk(lines, path, cur, cen, "const", unique(f"diagram_body_p{part}", cur + 1), b, csig))
                cur, part = cen + 1, part + 1
        else:
            events.append(_mk(lines, path, st, en, "const", unique("diagram_body", st + 1), b, _sig_from_line(ln)))
        floor = en + 1
        i = en + 1

    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 5. Yacc / Lex / BNF Grammars (.yacc, .lex, .bnf — #301!)
# =============================================================================

_YACC_RULE_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_.-]*)\s*:(?!:|=)")
_BNF_RULE_RX = re.compile(
    r"^\s*(?:(?:private|meta|external|fake|left|inner|upper)\s+)*(?:<([^>]+)>|([A-Za-z_][A-Za-z0-9_.-]*))\s*::="
)


def extract_yacc_bnf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Yacc / Lex / BNF (`.yacc`, `.lex`, `.bnf` — #301!): `%{ ... %}` prologue, `%%` sections, and grammar productions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0

    # BNF grammar mode (`<rule> ::= ...` or `rule ::= ...`, including Grammar-Kit)
    if path.lower().endswith(".bnf") or any(_BNF_RULE_RX.match(ln) for ln in lines[:60]):
        anchors = [
            (i, (m.group(1) or m.group(2)).strip())
            for i, ln in enumerate(lines)
            if (m := _BNF_RULE_RX.match(ln))
        ]
        if not anchors:
            return _fallback_doc_event(lines, path, b, unique)
        if anchors[0][0] > 0:
            pre_en = _attach_prefix_doc(lines, anchors[0][0], 0, (";", "#", "//")) - 1
            while pre_en >= 0 and not lines[pre_en].strip():
                pre_en -= 1
            if pre_en >= 0:
                psig = next((lines[k].strip() for k in range(pre_en + 1) if lines[k].strip()), lines[0])
                events.append(_mk(lines, path, 0, pre_en, "imports", unique("bnf_header", 1), b, _sig_from_line(psig)))
                floor = pre_en + 1
        for ai, (idx, rname) in enumerate(anchors):
            st = _attach_prefix_doc(lines, idx, floor, (";", "#", "//"))
            nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
            en = _attach_prefix_doc(lines, nxt, idx + 1, (";", "#", "//")) - 1 if nxt < n else n - 1
            while en > idx and not lines[en].strip():
                en -= 1
            clean = re.sub(r"[^A-Za-z0-9_.-]+", "_", rname).strip("_")[:42] or f"rule_{idx+1}"
            events.append(_mk(lines, path, st, en, "func", unique(clean, st + 1), b, _sig_from_line(lines[idx])))
            floor = en + 1
        return tuple(events)

    # Yacc / Lex mode (`%{ ... %}`, `%%` sections, grammar productions)
    seps = [i for i, ln in enumerate(lines) if ln.strip() == "%%"]
    sec1_end = seps[0] if seps else n
    if sec1_end > 0:
        sig_k = next((k for k in range(sec1_end) if lines[k].strip()), -1)
        if sig_k != -1:
            events.append(_mk(lines, path, 0, sec1_end - 1, "imports", unique("declarations", 1), b, _sig_from_line(lines[sig_k])))
            floor = sec1_end

    if seps:
        r_start = seps[0] + 1
        r_end = seps[1] if len(seps) > 1 else n
        i = r_start
        floor = r_start
        while i < r_end:
            mr = _YACC_RULE_RX.match(lines[i])
            if mr:
                st = _attach_prefix_doc(lines, i, floor, ("/*", "//"))
                en = i
                j = i + 1
                while j < r_end:
                    if _YACC_RULE_RX.match(lines[j]):
                        break
                    en = j
                    if lines[j].strip() == ";":
                        break
                    j += 1
                while en > i and not lines[en].strip():
                    en -= 1
                events.append(_mk(lines, path, st, en, "func", unique(mr.group(1), st + 1), b, _sig_from_line(lines[i])))
                floor = en + 1
                i = en + 1
                continue
            i += 1
        # If Lex rules (no `rule :`), capture section 2 chunked
        if len(events) <= 1 and r_start < r_end:
            cur = r_start
            while cur < r_end:
                cen = min(r_end - 1, cur + 119)
                sig_k = next((k for k in range(cur, cen + 1) if lines[k].strip()), -1)
                if sig_k != -1:
                    events.append(_mk(lines, path, cur, cen, "func", unique(f"rules_{cur+1}", cur + 1), b, _sig_from_line(lines[sig_k])))
                cur = cen + 1
        if len(seps) > 1 and seps[1] + 1 < n:
            cur = seps[1] + 1
            sig_k = next((k for k in range(cur, n) if lines[k].strip()), -1)
            if sig_k != -1:
                events.append(_mk(lines, path, cur, n - 1, "func", unique("epilogue_code", cur + 1), b, _sig_from_line(lines[sig_k])))

    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)
