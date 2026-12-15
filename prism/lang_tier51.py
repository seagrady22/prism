"""Skeleton extractors for Tier-51 universal OSS languages (stdlib only):
AppleScript (`.applescript`), FIRRTL Chisel Hardware IR (`.fir`),
NuSMV Symbolic Model Checking (`.smv`), SystemTap Kernel Tracing (`.stap`, `.stp`),
and Clingo / Answer Set Programming (`.lp`).

Expands Prism v9.8 to 241 universal languages (100% Python stdlib, zero external deps).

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
from prism.lang_tier9 import _mask_c_like_lines
from prism.lang_tier12 import _find_open_brace_or_semi, _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_applescript_skeleton",
    "extract_firrtl_skeleton",
    "extract_nusmv_skeleton",
    "extract_systemtap_skeleton",
    "extract_clingo_skeleton",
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
    in_blk = False
    while k >= floor:
        s = lines[k].strip()
        if in_blk:
            cur = k
            if "/*" in s:
                in_blk = False
            k -= 1
            continue
        if not s:
            k -= 1
            continue
        if any(s.startswith(p) for p in prefixes):
            cur = k
            k -= 1
            continue
        if "/*" in prefixes and s.endswith("*/"):
            cur = k
            if "/*" not in s:
                in_blk = True
            k -= 1
            continue
        break
    return cur


# =============================================================================
# 1. AppleScript (.applescript)
# =============================================================================

_AS_USE_RX = re.compile(r"^\s*(?:use|property|global)\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)
_AS_ON_RX = re.compile(r"^\s*(?:on|to)\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)
_AS_SCRIPT_RX = re.compile(r"^\s*script\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)
_AS_END_RX = re.compile(r"^\s*end(?:\s+([A-Za-z_][A-Za-z0-9_]*))?\b", re.I)
_AS_TELL_RX = re.compile(r"^\s*tell\s+(.+)", re.I)


def extract_applescript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """AppleScript (`.applescript`): `use`/`property`/`global`, `script ... end script`, `on`/`to` handlers, top-level `tell` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def _find_block_end(start: int, close_word: str) -> int:
        depth = 1
        k = start + 1
        while k < n:
            s = lines[k].strip()
            if not s or s.startswith("--") or s.startswith("#"):
                k += 1
                continue
            low = s.lower()
            if re.match(r"^(?:on|to|script|tell|if\b.*\bthen\s*$|repeat|try|considering|ignoring|using terms)\b", low):
                if not (low.startswith("tell ") and " to " in low):
                    depth += 1
            elif re.match(r"^end(?:\s|$)", low):
                depth -= 1
                if depth <= 0 or (close_word and re.match(rf"^end\s+{re.escape(close_word)}\b", low)):
                    return k
            k += 1
        return n - 1

    while i < n:
        raw = lines[i]
        s = raw.strip()
        if not s or s.startswith("--") or s.startswith("#") or s.startswith("(*"):
            i += 1
            continue

        # 1. script Name ... end script
        ms = _AS_SCRIPT_RX.match(s)
        if ms and not raw[0].isspace():
            st = _attach_prefix_doc(lines, i, floor, ("--", "#"))
            en = _find_block_end(i, "script")
            events.append(_mk(lines, path, st, en, "class", unique(ms.group(1), st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        # 2. on/to handler ... end handler
        mo = _AS_ON_RX.match(s)
        if mo and not raw[0].isspace():
            hname = mo.group(1)
            st = _attach_prefix_doc(lines, i, floor, ("--", "#"))
            en = _find_block_end(i, hname.lower())
            events.append(_mk(lines, path, st, en, "func", unique(hname, st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        # 3. use / property / global directives (coalesce consecutive)
        mu = _AS_USE_RX.match(s)
        if mu and not raw[0].isspace():
            st = _attach_prefix_doc(lines, i, floor, ("--", "#"))
            kw = s.split()[0].lower()
            if kw == "use":
                j = i + 1
                while j < n and (not lines[j].strip() or lines[j].lstrip().lower().startswith("use ")):
                    j += 1
                en = j - 1
                while en > i and not lines[en].strip():
                    en -= 1
                events.append(_mk(lines, path, st, en, "imports", unique("uses", st + 1), b, _sig_from_line(raw)))
            else:
                en = i
                events.append(_mk(lines, path, st, en, "const", unique(mu.group(1), st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        # 4. Top-level tell / repeat / try / if blocks (multi-line only)
        mt = _AS_TELL_RX.match(s)
        if mt and not raw[0].isspace() and " to " not in s.lower():
            st = _attach_prefix_doc(lines, i, floor, ("--", "#"))
            en = _find_block_end(i, "tell")
            events.append(_mk(lines, path, st, en, "func", unique(f"tell_L{i+1}", st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        # 5. Top-level `set var to ...` (coalescing consecutive top-level assignments & multi-line strings)
        mset = re.match(r"^set\s+([A-Za-z_][A-Za-z0-9_]*)\s+to\b", raw, re.I)
        if mset:
            st = _attach_prefix_doc(lines, i, floor, ("--", "#"))
            # Track multi-line double-quoted strings across lines
            def _end_str(start_k: int) -> int:
                in_q = False
                k = start_k
                while k < n:
                    ln_k = lines[k]
                    j_c = 0
                    while j_c < len(ln_k):
                        if ln_k[j_c] == "\\" and in_q:
                            j_c += 2
                            continue
                        if ln_k[j_c] == '"':
                            in_q = not in_q
                        j_c += 1
                    if not in_q:
                        return k
                    k += 1
                return n - 1
            en = _end_str(i)
            j = en + 1
            while j < n:
                js = lines[j].strip()
                if not js or js.startswith("--") or js.startswith("#"):
                    j += 1
                    continue
                if re.match(r"^set\s+[A-Za-z_][A-Za-z0-9_]*\s+to\b", lines[j], re.I):
                    en = _end_str(j)
                    j = en + 1
                    continue
                break
            events.append(_mk(lines, path, st, en, "const", unique(mset.group(1), st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 2. FIRRTL Chisel Hardware IR (.fir)
# =============================================================================

_FIR_CIRC_RX = re.compile(r"^\s*(circuit|FIRRTL\s+version)\s+([A-Za-z0-9_.-]+)")
_FIR_MOD_RX = re.compile(r"^([ \t]*)(module|extmodule|intmodule)\s+([A-Za-z_][A-Za-z0-9_$]*)\s*:")
_FIR_MEM_RX = re.compile(r"^([ \t]+)(input|output|inst|reg|regreset|wire|mem|cmem|smem|node)\s+([A-Za-z_][A-Za-z0-9_$]*)")


def extract_firrtl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """FIRRTL (`.fir`): `circuit`, `module`/`extmodule`/`intmodule` containers, and grouped port/instance/body sections."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)

    mods: list[tuple[int, int, str, str]] = []  # (idx, indent, kw, name)
    circ_idx = -1
    for i, ln in enumerate(lines):
        if circ_idx < 0 and _FIR_CIRC_RX.match(ln):
            circ_idx = i
        mm = _FIR_MOD_RX.match(ln)
        if mm:
            mods.append((i, len(mm.group(1).expandtabs(2)), mm.group(2), mm.group(3)))

    if not mods:
        return _fallback_doc_event(lines, path, b, unique)

    events: list[SkeletonEvent] = []
    if mods[0][0] > 0:
        en = mods[0][0] - 1
        while en > 0 and not lines[en].strip():
            en -= 1
        events.append(_mk(lines, path, 0, en, "imports", unique("circuit_header", 1), b, _sig_from_line(lines[max(0, circ_idx)])))

    for mi, (m_idx, _ind, kw, name) in enumerate(mods):
        next_m = mods[mi + 1][0] if mi + 1 < len(mods) else n
        en = next_m - 1
        while en > m_idx and not lines[en].strip():
            en -= 1
        # Keep each module as a clean class/module unit (FIRRTL files can have 100s of ports/nodes per module)
        # If very long (>120 lines), split ports header vs logic body cleanly!
        if en - m_idx > 120:
            last_port = m_idx
            for k in range(m_idx + 1, en + 1):
                s = lines[k].lstrip()
                if s.startswith(("input ", "output ")):
                    last_port = k
                elif s and not s.startswith(";"):
                    break
            if last_port > m_idx and last_port < en:
                body_st = last_port + 1
                while body_st <= en and not lines[body_st].strip():
                    body_st += 1
                if body_st <= en:
                    cname = unique(name, m_idx + 1)
                    events.append(_mk(lines, path, m_idx, last_port, "class", cname, b, _sig_from_line(lines[m_idx]), container_end_line=en + 1))
                    events.append(_mk(lines, path, body_st, en, "func", unique(f"{cname}.body", body_st + 1), b, _sig_from_line(lines[body_st])))
                    continue
        events.append(_mk(lines, path, m_idx, en, "class", unique(name, m_idx + 1), b, _sig_from_line(lines[m_idx])))

    return tuple(events)


# =============================================================================
# 3. NuSMV Symbolic Model Checking (.smv)
# =============================================================================

_SMV_MOD_RX = re.compile(r"^\s*MODULE\s+([A-Za-z_][A-Za-z0-9_$-]*)")
_SMV_SEC_RX = re.compile(
    r"^\s*(VAR|IVAR|FROZENVAR|DEFINE|CONSTANTS|INIT|INVAR|TRANS|ASSIGN|FAIRNESS|JUSTICE|COMPASSION|SPEC|CTLSPEC|LTLSPEC|INVARSPEC|COMPUTE|PSLSPEC|MIRROR|ISA)\b"
)


def extract_nusmv_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """NuSMV (`.smv`): `MODULE` containers with `VAR`/`DEFINE`/`ASSIGN`/`TRANS`/`INIT`/`CTLSPEC`/`LTLSPEC` sections."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)

    mods: list[tuple[int, str]] = []
    for i, ln in enumerate(lines):
        code = ln.split("--", 1)[0]
        mm = _SMV_MOD_RX.match(code)
        if mm:
            mods.append((i, mm.group(1)))

    if not mods:
        return _fallback_doc_event(lines, path, b, unique)

    events: list[SkeletonEvent] = []
    floor = 0
    for mi, (m_idx, mname) in enumerate(mods):
        st = _attach_prefix_doc(lines, m_idx, floor, ("--", "#"))
        next_m = mods[mi + 1][0] if mi + 1 < len(mods) else n
        if next_m < n:
            nxt_st = _attach_prefix_doc(lines, next_m, m_idx + 1, ("--", "#"))
            en = max(m_idx, nxt_st - 1)
        else:
            en = n - 1
        while en > m_idx and not lines[en].strip():
            en -= 1

        # Find NuSMV sections inside module
        secs: list[tuple[int, str]] = []
        for k in range(m_idx + 1, en + 1):
            code = lines[k].split("--", 1)[0]
            ms = _SMV_SEC_RX.match(code)
            if ms:
                secs.append((k, ms.group(1)))

        if secs:
            first_st = _attach_prefix_doc(lines, secs[0][0], m_idx + 1, ("--",))
            hdr_end = max(m_idx, first_st - 1)
            cname = unique(mname, st + 1)
            events.append(_mk(lines, path, st, hdr_end, "class", cname, b, _sig_from_line(lines[m_idx]), container_end_line=en + 1))
            s_floor = hdr_end + 1
            for si, (s_idx, skw) in enumerate(secs):
                if s_idx < s_floor:
                    continue
                s_st = _attach_prefix_doc(lines, s_idx, s_floor, ("--",))
                if si + 1 < len(secs):
                    nxt_s = _attach_prefix_doc(lines, secs[si + 1][0], s_idx + 1, ("--",))
                    s_en = max(s_idx, nxt_s - 1)
                else:
                    s_en = en
                while s_en > s_idx and not lines[s_en].strip():
                    s_en -= 1
                skind = "func" if skw in ("ASSIGN", "TRANS", "INIT", "DEFINE") else "const"
                events.append(_mk(lines, path, s_st, s_en, skind, unique(f"{cname}.{skw}", s_st + 1), b, _sig_from_line(lines[s_idx])))
                s_floor = s_en + 1
        else:
            events.append(_mk(lines, path, st, en, "class", unique(mname, st + 1), b, _sig_from_line(lines[m_idx])))
        floor = en + 1

    return tuple(events)


# =============================================================================
# 4. SystemTap Kernel Tracing (.stap, .stp)
# =============================================================================

_STAP_FN_RX = re.compile(r"^\s*(?:private\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$]*)")
_STAP_PROBE_RX = re.compile(r"^\s*(?:private\s+)?probe\s+(.+)")
_STAP_GLOB_RX = re.compile(r"^\s*(?:private\s+)?global\s+([A-Za-z_$][A-Za-z0-9_$]*)")


def extract_systemtap_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """SystemTap (`.stap`, `.stp`): `global` declarations, `function` helpers, `probe ... { ... }` and embedded `%{ ... %}` C."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_c_like_lines(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        raw = lines[i]
        ms = masked[i].strip()
        if not ms or ms.startswith("#"):
            i += 1
            continue

        # Embedded guru-mode C `%{ ... %}`
        if raw.lstrip().startswith("%{"):
            st = _attach_prefix_doc(lines, i, floor, ("//", "#", "/*"))
            j = i
            while j < n and "%}" not in lines[j]:
                j += 1
            en = min(j, n - 1)
            events.append(_mk(lines, path, st, en, "func", unique(f"embedded_c_L{i+1}", st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = floor
            continue

        mf = _STAP_FN_RX.match(ms)
        if mf:
            st = _attach_prefix_doc(lines, i, floor, ("//", "#", "/*"))
            ol, cl, has_b = _find_open_brace_or_semi(masked, i, n)
            en = cl if has_b and ol >= i else i
            events.append(_mk(lines, path, st, en, "func", unique(mf.group(1), st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        mp = _STAP_PROBE_RX.match(ms)
        if mp:
            st = _attach_prefix_doc(lines, i, floor, ("//", "#", "/*"))
            ol, cl, has_b = _find_open_brace_or_semi(masked, i, n)
            en = cl if has_b and ol >= i else i
            head = re.split(r"[\s{=]", mp.group(1).strip(), maxsplit=1)[0].strip(",")
            nm = re.sub(r"[^A-Za-z0-9_.:-]+", "_", head)[:44] or f"probe_L{i+1}"
            events.append(_mk(lines, path, st, en, "func", unique(f"probe:{nm}", st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        mg = _STAP_GLOB_RX.match(ms)
        if mg:
            st = _attach_prefix_doc(lines, i, floor, ("//", "#", "/*"))
            events.append(_mk(lines, path, st, i, "const", unique(mg.group(1), st + 1), b, _sig_from_line(raw)))
            floor = i + 1
            i = floor
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 5. Clingo / Answer Set Programming (.lp)
# =============================================================================

_ASP_DIR_RX = re.compile(r"^\s*#(include|const|program|show|minimize|maximize|defined|external|edge|heuristic|project|preference|optimize|script)\b\s*([A-Za-z0-9_/:.()-]*)")
_ASP_RULE_RX = re.compile(r"^\s*(?::-|(?:\d*\s*\{)?\s*-?([a-z_][A-Za-z0-9_]*))")


def extract_clingo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Clingo / ASP (`.lp`): `#include`/`#const`/`#program`/`#show`/`#minimize` directives and predicate/constraint rules."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def _strip_pct(ln: str) -> str:
        idx = ln.find("%")
        return ln[:idx] if idx >= 0 else ln

    def _find_dot_end(start: int) -> int:
        k = start
        while k < n:
            code = _strip_pct(lines[k]).rstrip()
            if code.endswith("."):
                return k
            k += 1
        return n - 1

    while i < n:
        code = _strip_pct(lines[i]).strip()
        if not code:
            i += 1
            continue

        md = _ASP_DIR_RX.match(code)
        if md:
            kw, arg = md.group(1), md.group(2)
            st = _attach_prefix_doc(lines, i, floor, ("%",))
            en = _find_dot_end(i)
            if kw in ("include", "const", "show", "defined"):
                # Coalesce consecutive same-kind directives
                j = en + 1
                while j < n:
                    jc = _strip_pct(lines[j]).strip()
                    if not jc:
                        j += 1
                        continue
                    jm = _ASP_DIR_RX.match(jc)
                    if jm and jm.group(1) in ("include", "const", "show", "defined"):
                        en = _find_dot_end(j)
                        j = en + 1
                        continue
                    break
                events.append(_mk(lines, path, st, en, "imports" if kw == "include" else "const", unique(f"#{kw}", st + 1), b, _sig_from_line(lines[i])))
            else:
                nm = f"#{kw}:{arg}" if arg else f"#{kw}_L{i+1}"
                events.append(_mk(lines, path, st, en, "func", unique(nm, st + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        mr = _ASP_RULE_RX.match(code)
        if mr:
            pred = mr.group(1) or f"constraint_L{i+1}"
            st = _attach_prefix_doc(lines, i, floor, ("%",))
            en = _find_dot_end(i)
            # Group consecutive rules defining the same predicate to avoid tiny 1-line spam!
            if mr.group(1):
                j = en + 1
                while j < n:
                    jc = _strip_pct(lines[j]).strip()
                    if not jc:
                        j += 1
                        continue
                    jr = _ASP_RULE_RX.match(jc)
                    if jr and jr.group(1) == pred:
                        en = _find_dot_end(j)
                        j = en + 1
                        continue
                    break
            events.append(_mk(lines, path, st, en, "func", unique(pred, st + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)
