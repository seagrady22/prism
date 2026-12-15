"""Skeleton extractors for Tier-66 universal OSS languages (stdlib only):
Q / kdb+ Vector Database Language (`.q`, `.k`),
APL / Dyalog Array Language (`.apl`, `.dyalog`),
IBM Mainframe JCL (`.jcl`),
IBM ILE RPG / RPGLE (`.rpgle`, `.rpg`),
and Qt Style Sheets (`.qss`).

Expands Prism v11.3 to 316 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_q_kdb_skeleton",
    "extract_apl_skeleton",
    "extract_jcl_skeleton",
    "extract_rpgle_skeleton",
    "extract_qss_skeleton",
]


def _emit_chunked(
    events: list[SkeletonEvent],
    lines: Sequence[str],
    path: str,
    st: int,
    en: int,
    kind: str,
    base_lbl: str,
    band: str,
    sig: str,
    unique,
) -> None:
    if en - st + 1 <= 180:
        events.append(_mk(lines, path, st, en, kind, unique(base_lbl, st + 1), band, sig))
        return
    cur, part = st, 1
    while cur <= en:
        ce = min(en, cur + 139)
        csig = sig if part == 1 else _sig_from_line(lines[cur].strip() or base_lbl)
        events.append(_mk(lines, path, cur, ce, kind, unique(f"{base_lbl}_p{part}", cur + 1), band, csig))
        cur = ce + 1
        part += 1


def _fallback_doc_event(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    events: list[SkeletonEvent] = []
    if n:
        sig = next((ln.strip() for ln in lines if ln.strip()), "")
        if sig:
            _emit_chunked(events, lines, path, 0, n - 1, kind, "file_doc", band, _sig_from_line(sig), unique)
    return tuple(events)


def _attach_prefix_doc(lines: Sequence[str], idx: int, floor: int, prefixes: tuple[str, ...]) -> int:
    st = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            break
        if any(s.startswith(p) for p in prefixes):
            st = k
            k -= 1
            continue
        break
    return st


# =============================================================================
# 1. Q / kdb+ Vector Database Language (.q, .k)
# =============================================================================

_Q_CMD_RX = re.compile(r"^\\(l|d|p|c|e|P|S|t|w|v)\b\s*([^\s]*)")
_Q_FN_RX = re.compile(r"^([A-Za-z_.][A-Za-z0-9_.]*)\s*:\s*\{")
_Q_VAR_RX = re.compile(r"^([A-Za-z_.][A-Za-z0-9_.]*)\s*:(?!:)")


def extract_q_kdb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Q / kdb+ (`.q`, `.k`): `\\l` loads, `\\d` namespaces, `name:{...}` lambdas, and top-level bindings."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if not ln or ln[0].isspace() or ln.startswith("/"):
            continue
        mc = _Q_CMD_RX.match(ln)
        if mc:
            kw, arg = mc.group(1), mc.group(2)
            kind = "imports" if kw == "l" else ("class" if kw == "d" else "const")
            anchors.append((i, kind, f"\\{kw}:{arg[:28]}" if arg else f"\\{kw}", _sig_from_line(ln)))
            continue
        mf = _Q_FN_RX.match(ln)
        if mf:
            anchors.append((i, "func", mf.group(1)[:40], _sig_from_line(ln)))
            continue
        mv = _Q_VAR_RX.match(ln)
        if mv:
            anchors.append((i, "const", mv.group(1)[:40], _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("/",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("/",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 2. APL / Dyalog Array Language (.apl, .dyalog)
# =============================================================================

_APL_NS_RX = re.compile(r"^\s*:(Namespace|Class|Interface|Section)\s+([A-Za-z_\u0394\u235d][A-Za-z0-9_.\u0394]*)")
_APL_TRAD_RX = re.compile(r"^\s*∇\s*(?:[A-Za-z_][A-Za-z0-9_]*\s*←\s*)?(?:[A-Za-z_][A-Za-z0-9_]*\s+)?([A-Za-z_\u0394][A-Za-z0-9_\u0394]*)")
_APL_DFN_RX = re.compile(r"^\s*([A-Za-z_\u0394][A-Za-z0-9_\u0394]*)\s*←\s*\{")
_APL_ASSIGN_RX = re.compile(r"^\s*([A-Za-z_\u0394][A-Za-z0-9_\u0394]*)\s*←")


def extract_apl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """APL / Dyalog (`.apl`, `.dyalog`): `:Namespace`/`:Class`, tradfns `∇...∇`, dfns `f←{...}`, and assignments."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith("⍝"):
            continue
        mn = _APL_NS_RX.match(ln)
        if mn:
            anchors.append((i, "class", f"{mn.group(1)}:{mn.group(2)[:32]}", _sig_from_line(ln)))
            continue
        mt = _APL_TRAD_RX.match(ln)
        if mt and not ln.strip() == "∇":
            anchors.append((i, "func", f"tradfn:{mt.group(1)[:32]}", _sig_from_line(ln)))
            continue
        md = _APL_DFN_RX.match(ln)
        if md:
            anchors.append((i, "func", f"dfn:{md.group(1)[:32]}", _sig_from_line(ln)))
            continue
        if not ln[0].isspace():
            ma = _APL_ASSIGN_RX.match(ln)
            if ma:
                anchors.append((i, "const", ma.group(1)[:36], _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("⍝",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("⍝",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 3. IBM Mainframe JCL (.jcl)
# =============================================================================

_JCL_CARD_RX = re.compile(r"^//([A-Za-z0-9@#$_.]+)\s+(JOB|EXEC|PROC|PEND|JCLLIB|INCLUDE|SET)\b")


def extract_jcl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """IBM Mainframe JCL (`.jcl`): `//NAME JOB`, `//STEP EXEC`, `//NAME PROC`, `// JCLLIB`/`INCLUDE`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if ln.startswith("//*"):
            continue
        m = _JCL_CARD_RX.match(ln)
        if m:
            nm, op = m.group(1), m.group(2)
            kind = "imports" if op in ("JCLLIB", "INCLUDE") else ("class" if op in ("JOB", "PROC") else ("func" if op == "EXEC" else "const"))
            anchors.append((i, kind, f"{op}:{nm[:32]}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("//*",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("//*",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 4. IBM ILE RPG / RPGLE (.rpgle, .rpg)
# =============================================================================

_RPG_IMP_RX = re.compile(r"^\s*(?:/copy|/include|ctl-opt|dcl-f)\b", re.I)
_RPG_PROC_RX = re.compile(r"^\s*(dcl-proc|dcl-pr|dcl-pi|dcl-ds|begsr)\s+([A-Za-z0-9_@#$]+)", re.I)


def extract_rpgle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """IBM ILE RPG / RPGLE (`.rpgle`, `.rpg`): `ctl-opt`/`/copy`/`dcl-f`, `dcl-proc`/`dcl-pr`/`dcl-ds`/`begsr`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith("//") or s.startswith("*"):
            continue
        if _RPG_IMP_RX.match(ln):
            anchors.append((i, "imports", s.split()[0].lower(), _sig_from_line(ln)))
            continue
        mp = _RPG_PROC_RX.match(ln)
        if mp:
            kw, nm = mp.group(1).lower(), mp.group(2)
            kind = "class" if kw == "dcl-ds" else "func"
            anchors.append((i, kind, f"{kw}:{nm[:32]}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("//", "*"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("//", "*")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 5. Qt Style Sheets (.qss)
# =============================================================================

_QSS_RULE_RX = re.compile(r"^([^\s/*#][^{/*]*)\{")


def extract_qss_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Qt Style Sheets (`.qss`): widget selector rules `QWidget#id:hover { ... }` chunked cleanly."""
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
        if not s or s.startswith("/*") or s.startswith("*"):
            i += 1
            continue
        m = _QSS_RULE_RX.match(ln)
        if not m:
            i += 1
            continue
        st = _attach_prefix_doc(lines, i, floor, ("/*", "*"))
        depth, seen, en = 0, False, i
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
        sel = re.sub(r"[^A-Za-z0-9_.:#-]+", "_", m.group(1).strip()).strip("_")[:40] or "rule"
        _emit_chunked(events, lines, path, st, en, "const", f"qss:{sel}", b, _sig_from_line(ln), unique)
        floor = en + 1
        i = en + 1
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)
