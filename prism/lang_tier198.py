"""Prism Tier-198 zero-dependency skeleton extractors (#972-#976 -> 976 Universal Languages, Prism v24.5):
1. TPTP Automated Theorem Proving & Progress 4GL (.p, #972)
2. textX DSL Grammars & Spoofax Specs (.tx/.antlr/.spoofax, #973)
3. Ruby Capistrano Deployment DSL (.cap, #974)
4. X11 Session & Keybinding Profiles (.xsession/.xprofile/.xbindkeysrc/.xscreensaver, #975)
5. SNMP / SMIv2 Network Management Specs (.snmp/.mibs/.smiv2, #976)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "TPTP_PROGRESS_P_SUFFIXES",
    "TEXTX_SPOOFAX_DSL_SUFFIXES",
    "CAPISTRANO_CAP_SUFFIXES",
    "X11_SESSION_KEYBIND_SUFFIXES",
    "SNMP_SMIV2_MIB_SUFFIXES",
    "extract_tptp_progress_p_skeleton",
    "extract_textx_spoofax_dsl_skeleton",
    "extract_capistrano_cap_skeleton",
    "extract_x11_session_keybind_skeleton",
    "extract_snmp_smiv2_mib_skeleton",
]

TPTP_PROGRESS_P_SUFFIXES: frozenset[str] = frozenset({
    ".p",
})

TEXTX_SPOOFAX_DSL_SUFFIXES: frozenset[str] = frozenset({
    ".tx", ".antlr", ".spoofax",
})

CAPISTRANO_CAP_SUFFIXES: frozenset[str] = frozenset({
    ".cap",
})

X11_SESSION_KEYBIND_SUFFIXES: frozenset[str] = frozenset({
    ".xsession", ".xprofile", ".xbindkeysrc", ".xscreensaver",
})

SNMP_SMIV2_MIB_SUFFIXES: frozenset[str] = frozenset({
    ".snmp", ".mibs", ".smiv2",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, pfx: str, band: str | None, max_chunk: int = 160) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    evs: list[SkeletonEvent] = []
    cur, idx = 1, 1
    while cur <= n:
        end = min(n, cur + max_chunk - 1)
        sig = next((lines[k - 1] for k in range(cur, end + 1) if lines[k - 1].strip()), f"{pfx} part {idx}")
        evs.append(_make_ev(lines, path, "block", f"{pfx}:part_{idx}", cur, end, sig, band))
        cur, idx = end + 1, idx + 1
    return tuple(evs)


def _emit_anchored(
    lines: list[str],
    path: str,
    pfx: str,
    band: str | None,
    anchors: list[tuple[int, str, str, str]],
) -> tuple[SkeletonEvent, ...]:
    if not anchors:
        return _chunk_fallback(lines, path, pfx, band)
    n = len(lines)
    evs: list[SkeletonEvent] = []
    seen: dict[str, int] = {}

    def _uniq(base: str) -> str:
        c = seen.get(base, 0) + 1
        seen[base] = c
        return base if c == 1 else f"{base}_{c}"

    if anchors[0][0] > 1:
        end_h = anchors[0][0] - 1
        while end_h > 1 and not lines[end_h - 1].strip():
            end_h -= 1
        if any(lines[k - 1].strip() for k in range(1, end_h + 1)):
            sub, part = 1, 1
            while sub <= end_h:
                sub_e = min(end_h, sub + 240 - 1)
                sig = next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), f"{pfx} header")
                eid = _uniq(f"{pfx}:header" if part == 1 else f"{pfx}:header_p{part}")
                evs.append(_make_ev(lines, path, "imports" if part == 1 else "block", eid, sub, sub_e, sig, band))
                sub, part = sub_e + 1, part + 1

    for i, (start, kind, name, sig) in enumerate(anchors):
        end = (anchors[i + 1][0] - 1) if (i + 1 < len(anchors)) else n
        while end > start and not lines[end - 1].strip():
            end -= 1
        if end - start + 1 > 420:
            sub, part = start, 1
            while sub <= end:
                sub_e = min(end, sub + 240 - 1)
                eid = _uniq(f"{pfx}:{name}" if part == 1 else f"{pfx}:{name}_p{part}")
                ssig = sig if part == 1 else next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), sig)
                evs.append(_make_ev(lines, path, kind if part == 1 else "block", eid, sub, sub_e, ssig, band))
                sub, part = sub_e + 1, part + 1
        else:
            evs.append(_make_ev(lines, path, kind, _uniq(f"{pfx}:{name}"), start, end, sig, band))
    return tuple(evs)


# ---------------------------------------------------------------------------
# 1. TPTP Automated Theorem Proving & Progress 4GL (.p, #972)
# ---------------------------------------------------------------------------
_TPTP_FORM_RX = re.compile(r"^\s*(fof|cnf|tff|thf|tcf|tpi|include)\s*\(\s*['\"]?([A-Za-z0-9_./-]+)")
_ABL_DECL_RX = re.compile(r"^\s*(PROCEDURE|FUNCTION|CLASS|METHOD|CONSTRUCTOR|DESTRUCTOR|DEFINE\s+TEMP-TABLE|DEFINE\s+DATASET)\s+([A-Za-z0-9_-]+)", re.IGNORECASE)


def extract_tptp_progress_p_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("%", "/*", "//")):
            continue
        m_t = _TPTP_FORM_RX.match(ln)
        if m_t:
            kw, nm = m_t.group(1), m_t.group(2)
            kind = "imports" if kw == "include" else "function"
            anchors.append((idx, kind, f"{kw}_{_slug(nm)}", s))
            continue
        m_a = _ABL_DECL_RX.match(ln)
        if m_a:
            kw, nm = m_a.group(1).lower(), m_a.group(2)
            kind = "class" if kw in ("class", "define temp-table", "define dataset") else "function"
            anchors.append((idx, kind, f"{_slug(kw)}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, "p", band or "FORMAL", anchors)


# ---------------------------------------------------------------------------
# 2. textX DSL Grammars & Spoofax Specs (.tx/.antlr/.spoofax, #973)
# ---------------------------------------------------------------------------
_TX_RULE_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:")
_TX_IMP_RX = re.compile(r"^\s*(import|grammar|module|context-free\s+syntax|lexical\s+syntax)\b(.*)$")


def extract_textx_spoofax_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "tx"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", "#")):
            continue
        m_i = _TX_IMP_RX.match(ln)
        if m_i:
            kw, rest = m_i.group(1), m_i.group(2).strip()
            tok = _slug(rest.split()[0]) if rest else _slug(kw)
            anchors.append((idx, "imports" if kw == "import" else "class", f"{_slug(kw)}_{tok}", s))
            continue
        m_r = _TX_RULE_RX.match(ln)
        if m_r:
            anchors.append((idx, "function", f"rule_{_slug(m_r.group(1))}", s))
    return _emit_anchored(lines, path, pfx, band or "GRAMMAR", anchors)


# ---------------------------------------------------------------------------
# 3. Ruby Capistrano Deployment DSL (.cap, #974)
# ---------------------------------------------------------------------------
_CAP_DSL_RX = re.compile(r"^\s*(namespace|task|desc|before|after|set|role|server|def|class|module|load|require)\b(.*)$")


def extract_capistrano_cap_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        m = _CAP_DSL_RX.match(ln)
        if m:
            kw, rest = m.group(1), m.group(2).strip()
            major = kw in ("namespace", "task", "def", "class", "module")
            if major or not anchors or (idx - anchors[-1][0]) >= 6:
                tok = _slug(rest.split()[0].lstrip(":'\"")) if rest else kw
                kind = "class" if kw in ("namespace", "class", "module") else ("function" if kw in ("task", "def") else ("imports" if kw in ("load", "require") else "config"))
                anchors.append((idx, kind, f"{kw}_{tok}", s))
    return _emit_anchored(lines, path, "cap", band or "DEPLOY", anchors)


# ---------------------------------------------------------------------------
# 4. X11 Session & Keybinding Profiles (.xsession/.xprofile/.xbindkeysrc/.xscreensaver, #975)
# ---------------------------------------------------------------------------
_X11_FN_RX = re.compile(r"^\s*(?:function\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*\)\s*\{?")
_X11_CMD_RX = re.compile(r"^\s*(export|exec|xset|xrandr|xrdb|setxkbmap|xmodmap|programs:)\b(.*)$")
_XBIND_QUOT_RX = re.compile(r'^\s*"([^"]+)"\s*$')


def extract_x11_session_keybind_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "xsession"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", "!")):
            continue
        if ext == ".xbindkeysrc":
            m = _XBIND_QUOT_RX.match(ln)
            if m:
                anchors.append((idx, "config", f"bind_{_slug(m.group(1))}", s))
            continue
        m_f = _X11_FN_RX.match(ln)
        if m_f:
            anchors.append((idx, "function", f"fn_{_slug(m_f.group(1))}", s))
            continue
        m_c = _X11_CMD_RX.match(ln)
        if m_c and (m_c.group(1) in ("exec", "programs:") or not anchors or (idx - anchors[-1][0]) >= 8):
            anchors.append((idx, "config", f"{_slug(m_c.group(1))}_L{idx}", s))
    return _emit_anchored(lines, path, pfx, band or "CONFIG", anchors)


# ---------------------------------------------------------------------------
# 5. SNMP / SMIv2 Network Management Specs (.snmp/.mibs/.smiv2, #976)
# ---------------------------------------------------------------------------
_SNMP_DEF_RX = re.compile(
    r"^\s*([A-Za-z][A-Za-z0-9_-]*)\s+(DEFINITIONS\s*::=\s*BEGIN|MODULE-IDENTITY|OBJECT-TYPE|OBJECT-IDENTITY|NOTIFICATION-TYPE|MODULE-COMPLIANCE|OBJECT-GROUP|TEXTUAL-CONVENTION)\b"
)


def extract_snmp_smiv2_mib_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "snmp"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("--", "#")):
            continue
        m = _SNMP_DEF_RX.match(ln)
        if m:
            nm, kw = m.group(1), m.group(2)
            kind = "class" if "DEFINITIONS" in kw or kw == "MODULE-IDENTITY" else "config"
            anchors.append((idx, kind, f"{_slug(kw.split()[0].lower())}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "NET", anchors)
