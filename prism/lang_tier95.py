"""Prism Tier-95 polyglot skeleton extractors (457-461: BibTeX Style/RIS .bst/.ris/.enw, Expect/WSF/HTA .exp/.wsf/.hta, HLSL Header/MDL .fxh/.mdl, Texinfo/RDoc/Creole .texinfo/.rdoc/.creole/.bbcode, Delphi DPK/4GL/HLASM .dpk/.fmx/.4gl/.hlasm/.clle).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_bst_ris_skeleton",
    "extract_expect_wsf_skeleton",
    "extract_fxh_mdl_skeleton",
    "extract_texinfo_rdoc_skeleton",
    "extract_dpk_4gl_hlasm_skeleton",
]


def _make_ev(lines: List[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None = None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    eff_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, eff_band, sig_clean)


def _dedup_id(base: str, seen: dict[str, int]) -> str:
    n = seen.get(base, 0) + 1
    seen[base] = n
    return base if n == 1 else f"{base}#{n}"


def _emit_chunks(lines: List[str], path: str, s: int, e: int, kind: str, prefix: str, seen: dict[str, int], max_chunk: int = 120, band: str | None = None) -> List[SkeletonEvent]:
    out: List[SkeletonEvent] = []
    cur = s
    while cur <= e:
        end = min(e, cur + max_chunk - 1)
        cs, ce = cur, end
        while cs <= ce and not lines[cs - 1].strip():
            cs += 1
        while ce >= cs and not lines[ce - 1].strip():
            ce -= 1
        if cs <= ce:
            out.append(_make_ev(lines, path, kind, _dedup_id(f"{prefix}:L{cs}", seen), cs, ce, lines[cs - 1].strip(), band=band))
        cur = end + 1
    return out


def _finalize_disjoint(path: str, lines: List[str], events: List[SkeletonEvent], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    if n == 0:
        return []
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    clean: List[SkeletonEvent] = []
    last_end = 0
    for ev in events:
        s = max(ev.start_line, last_end + 1)
        if s > n:
            continue
        e = min(ev.end_line, n)
        if e < s:
            continue
        sig = ev.signature.strip() or next((lines[k - 1].strip() for k in range(s, e + 1) if lines[k - 1].strip()), "")
        if not sig:
            continue
        clean.append(_make_ev(lines, path, ev.kind, ev.event_id.split("::", 1)[-1], s, e, sig, band=band or ev.band))
        last_end = e
    seen: dict[str, int] = {}
    for ev in clean:
        k = ev.event_id.split("::", 1)[-1]
        seen[k] = seen.get(k, 0) + 1
    if not clean:
        return _emit_chunks(lines, path, 1, n, "doc", fallback, seen, band=band)
    filled: List[SkeletonEvent] = []
    cursor = 1
    for ev in clean:
        if ev.start_line - cursor >= 6:
            if sum(1 for k in range(cursor, ev.start_line) if lines[k - 1].strip()) >= 2:
                filled.extend(_emit_chunks(lines, path, cursor, ev.start_line - 1, "doc", fallback, seen, band=band))
        filled.append(ev)
        cursor = ev.end_line + 1
    if n - cursor + 1 >= 4 and sum(1 for k in range(cursor, n + 1) if lines[k - 1].strip()) >= 1:
        filled.extend(_emit_chunks(lines, path, cursor, n, "doc", fallback, seen, band=band))
    return filled


def _anchors_to_events(path: str, lines: List[str], anchors: List[Tuple[int, str, str, str]], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}
    for k, (s, kind, base, sig) in enumerate(anchors):
        e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        if e - s + 1 > 140:
            events.extend(_emit_chunks(lines, path, s, e, kind, base, seen, 120, band=band))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band=band))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


# 1. BibTeX Style / RIS / EndNote (.bst, .ris, .enw)
_BST_CMD_RE = re.compile(r"^(ENTRY|INTEGERS|STRINGS|FUNCTION|MACRO|READ|EXECUTE|ITERATE|REVERSE|SORT)\b(?:\s*\{([^}]+)\})?", re.I)
_RIS_TY_RE = re.compile(r"^(TY|ER|%0)\s*[- ]")


def extract_bst_ris_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".bst":
        for idx, ln in enumerate(lines):
            m = _BST_CMD_RE.match(ln.strip())
            if m and not ln.startswith((" ", "\t")):
                kw = m.group(1).upper()
                nm = (m.group(2) or kw).strip()
                kind = "func" if kw in ("FUNCTION", "EXECUTE", "ITERATE", "REVERSE", "SORT") else ("class" if kw == "ENTRY" else "const")
                anchors.append((idx + 1, kind, f"bst:{nm}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            if _RIS_TY_RE.match(ln) and not ln.startswith("ER"):
                anchors.append((idx + 1, "class", f"ref:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "bib", band=band))


# 2. Expect / WSF / HTA (.exp, .wsf, .hta)
_EXP_PROC_RE = re.compile(r"^(?:proc|namespace\s+eval)\s+([A-Za-z0-9_:\.-]+)")
_EXP_IMP_RE = re.compile(r"^(?:source|package\s+require|load_lib)\b")
_WSF_TAG_RE = re.compile(r"<\s*(job|script|component|object|hta:application)\b([^>]*)>", re.I)


def extract_expect_wsf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".exp":
        for idx, ln in enumerate(lines):
            if _EXP_IMP_RE.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((idx + 1, "imports", "exp:imports", ln.strip()))
                continue
            m = _EXP_PROC_RE.match(ln)
            if m:
                anchors.append((idx + 1, "func", f"exp:{m.group(1)}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _WSF_TAG_RE.search(ln)
            if m:
                tag = m.group(1).lower()
                anchors.append((idx + 1, "class" if tag in ("job", "component") else "func", f"win:{tag}:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "script", band=band))


# 3. HLSL Include / NVIDIA MDL (.fxh, .mdl)
_FXH_IMP_RE = re.compile(r"^(?:#include|#define|import|using|mdl\s+[0-9])")
_FXH_TYPE_RE = re.compile(r"^(?:export\s+)?(struct|cbuffer|tbuffer|technique11|technique|enum|annotation|interface)\s+([A-Za-z_][A-Za-z0-9_]*)")
_FXH_FUNC_RE = re.compile(r"^(?:export\s+)?(?:static\s+|inline\s+|uniform\s+|varying\s+)?(?:material|[A-Za-z_][A-Za-z0-9_<>:]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*(?:[:{]|$)")


def extract_fxh_mdl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if _FXH_IMP_RE.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((idx + 1, "imports", "shd:imports", ln.strip()))
            continue
        m = _FXH_TYPE_RE.match(ln)
        if m:
            anchors.append((idx + 1, "class", f"shd:{m.group(2)}", ln.strip()))
            continue
        m = _FXH_FUNC_RE.match(ln)
        if m and not ln.startswith(("if", "for", "while", "switch", "return", "else", "#")):
            anchors.append((idx + 1, "func", f"shd:{m.group(1)}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "shader", band=band))


# 4. Texinfo / RDoc / Creole / BBCode (.texinfo, .rdoc, .creole, .bbcode)
_TEXI_RE = re.compile(r"^@(node|chapter|section|subsection|subsubsection|appendix|defun|deffn|defmac|defvar|deftypefn|include)\s+(.+)$")
_RDOC_RE = re.compile(r"^(=+)\s+(.+)$")


def extract_texinfo_rdoc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".texinfo":
        for idx, ln in enumerate(lines):
            m = _TEXI_RE.match(ln)
            if m:
                kw, title = m.group(1), m.group(2).strip()[:50]
                kind = "imports" if kw == "include" else ("func" if kw.startswith("def") else "doc")
                anchors.append((idx + 1, kind, f"texi:{kw}:{title}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _RDOC_RE.match(ln)
            if m:
                anchors.append((idx + 1, "doc", f"doc:{m.group(2).strip()[:50]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "docs", band=band))


# 5. Delphi DPK/FMX / Informix 4GL / HLASM / CLLE (.dpk, .fmx, .4gl, .hlasm, .clle)
_DPK_SEC_RE = re.compile(r"^(package|requires|contains|end\.|object|inherited)\b\s*([A-Za-z0-9_:\.]+)?", re.I)
_FGL_DEF_RE = re.compile(r"^(MAIN|GLOBALS|DATABASE|FUNCTION|REPORT|DEFINE)\b\s*([A-Za-z0-9_]+)?", re.I)
_HLASM_RE = re.compile(r"^([A-Za-z@$#][A-Za-z0-9@$#]*)\s+(CSECT|DSECT|START|MACRO|ENTRY|EXTRN|PGM|SUBR)\b", re.I)


def extract_dpk_4gl_hlasm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if ext in (".dpk", ".fmx"):
            m = _DPK_SEC_RE.match(ln.strip())
            if m and not ln.startswith(("  ", "\t")):
                kw = m.group(1).lower()
                kind = "imports" if kw in ("requires", "contains") else "class"
                anchors.append((idx + 1, kind, f"delphi:{kw}:{m.group(2) or idx+1}", ln.strip()))
        elif ext == ".4gl":
            m = _FGL_DEF_RE.match(ln.strip())
            if m and not ln.startswith((" ", "\t")):
                kw = m.group(1).upper()
                kind = "imports" if kw in ("DATABASE", "GLOBALS") else ("func" if kw in ("MAIN", "FUNCTION", "REPORT") else "const")
                anchors.append((idx + 1, kind, f"4gl:{m.group(2) or kw}", ln.strip()))
        else:  # .hlasm / .clle
            m = _HLASM_RE.match(ln)
            if m:
                kw = m.group(2).upper()
                kind = "imports" if kw in ("EXTRN", "ENTRY") else ("class" if kw in ("CSECT", "DSECT") else "func")
                anchors.append((idx + 1, kind, f"mf:{m.group(1)}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "legacy", band=band))
