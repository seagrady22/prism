"""Prism Tier-189 zero-dependency skeleton extractors (#927-#931 -> 931 Universal Languages, Prism v23.6):
1. Asterisk Extension Language (AEL) & SIP Telecom Dialplans (.ael/.ael2/.dialplan/.kamailio/.opensips, #927)
2. Clarion 4GL & Template Language (.clw/.tpw/.txa/.txd/.tpl4gl, #928)
3. TorqueScript, Warcraft vJass & Geant4 Macro DSLs (.tscript/.vj/.dmf/.g4mac, #929)
4. Murex Typed Shell & RawTherapee/Darktable Photo Profiles (.mx/.murex/.pp3/.rtprofile/.dtpreset, #930)
5. ParaView State XML, OpenVMS DCL & CBMC/MiniZinc Output Specs (.pvsm/.vms/.scptd/.cbmc/.ozn, #931)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "ASTERISK_AEL_TELECOM_SUFFIXES",
    "CLARION_4GL_TEMPLATE_SUFFIXES",
    "TORQUE_VJASS_GEANT4_SUFFIXES",
    "MUREX_RAWTHERAPEE_SUFFIXES",
    "PARAVIEW_VMS_CBMC_SUFFIXES",
    "extract_asterisk_ael_telecom_skeleton",
    "extract_clarion_4gl_template_skeleton",
    "extract_torque_vjass_geant4_skeleton",
    "extract_murex_rawtherapee_skeleton",
    "extract_paraview_vms_cbmc_skeleton",
]

ASTERISK_AEL_TELECOM_SUFFIXES: frozenset[str] = frozenset({
    ".ael", ".ael2", ".dialplan", ".kamailio", ".opensips",
})

CLARION_4GL_TEMPLATE_SUFFIXES: frozenset[str] = frozenset({
    ".clw", ".tpw", ".txa", ".txd", ".tpl4gl",
})

TORQUE_VJASS_GEANT4_SUFFIXES: frozenset[str] = frozenset({
    ".tscript", ".vj", ".dmf", ".g4mac",
})

MUREX_RAWTHERAPEE_SUFFIXES: frozenset[str] = frozenset({
    ".mx", ".murex", ".pp3", ".rtprofile", ".dtpreset",
})

PARAVIEW_VMS_CBMC_SUFFIXES: frozenset[str] = frozenset({
    ".pvsm", ".vms", ".scptd", ".cbmc", ".ozn",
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
# 1. Asterisk Extension Language (AEL) & SIP Telecom Dialplans (#927)
# ---------------------------------------------------------------------------
_AEL_DECL_RX = re.compile(
    r"^\s*(?:abstract\s+)?(context|macro|globals|includes|switches|eswitches|ignorepat|catch|hint)\b(?:\s+([A-Za-z0-9_.*-]+))?"
)
_AEL_EXTEN_RX = re.compile(r"^\s*([_0-9A-Za-z*#XZN.!+-]+)\s*=>")
_SIP_ROUTE_RX = re.compile(
    r"^\s*(request_route|reply_route|branch_route|failure_route|onreply_route|onsend_route|event_route|route|loadmodule|modparam)\b(?:\s*\[([^\]]+)\])?"
)


def extract_asterisk_ael_telecom_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "ael"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", "#", ";")):
            continue
        if ext in (".kamailio", ".opensips"):
            m = _SIP_ROUTE_RX.match(ln)
            if m:
                kw = m.group(1)
                nm = m.group(2) or kw
                if kw not in ("loadmodule", "modparam") or not anchors or (idx - anchors[-1][0]) >= 6:
                    kind = "imports" if kw == "loadmodule" else ("config" if kw == "modparam" else "function")
                    anchors.append((idx, kind, f"{kw}_{_slug(nm)}", s))
            continue
        m_a = _AEL_DECL_RX.match(ln)
        if m_a:
            kw = m_a.group(1)
            nm = m_a.group(2) or kw
            kind = "class" if kw in ("context", "globals") else ("function" if kw in ("macro", "catch") else "config")
            anchors.append((idx, kind, f"{kw}_{_slug(nm)}", s))
            continue
        m_e = _AEL_EXTEN_RX.match(ln)
        if m_e:
            anchors.append((idx, "function", f"exten_{_slug(m_e.group(1))}", s))
    return _emit_anchored(lines, path, pfx, band or "NET", anchors)


# ---------------------------------------------------------------------------
# 2. Clarion 4GL & Template Language (.clw/.tpw/.txa/.txd/.tpl4gl, #928)
# ---------------------------------------------------------------------------
_CLW_DECL_RX = re.compile(
    r"^([A-Za-z_][A-Za-z0-9_:.]*)\s+(PROCEDURE|FUNCTION|CLASS|INTERFACE|QUEUE|GROUP|FILE|RECORD|WINDOW|REPORT|ROUTINE)\b",
    re.IGNORECASE,
)
_CLW_TOP_RX = re.compile(r"^\s*(PROGRAM|MEMBER|MAP|MODULE|CODE|DATA|INCLUDE|PRAGMA)\b(?:\s*\(?['\"]?([^'\"\)\s,]+))?", re.IGNORECASE)
_TPW_DIR_RX = re.compile(r"^\s*#(TEMPLATE|APPLICATION|PROCEDURE|EXTENSION|CONTROL|CODE|GROUP|UTILITY|SHEET|TAB|BOXED|AT|INCLUDE)\b\s*\(?['\"]?([^'\",\)]+)?", re.IGNORECASE)
_TXA_SEC_RX = re.compile(r"^\s*\[([A-Z0-9_]+)\]")


def extract_clarion_4gl_template_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "clw"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("!"):
            continue
        if ext in (".txa", ".txd"):
            m = _TXA_SEC_RX.match(ln)
            if m:
                anchors.append((idx, "class", f"sec_{_slug(m.group(1))}", s))
            continue
        if ext in (".tpw", ".tpl4gl"):
            m = _TPW_DIR_RX.match(ln)
            if m:
                kw = m.group(1).upper()
                nm = m.group(2) or kw.lower()
                if kw in ("TEMPLATE", "APPLICATION", "PROCEDURE", "EXTENSION", "CONTROL", "CODE", "GROUP", "UTILITY", "AT"):
                    kind = "class" if kw in ("TEMPLATE", "APPLICATION", "EXTENSION") else "function"
                    anchors.append((idx, kind, f"{kw.lower()}_{_slug(nm)}", s))
            continue
        m_d = _CLW_DECL_RX.match(ln)
        if m_d:
            nm, kw = m_d.group(1), m_d.group(2).upper()
            kind = "class" if kw in ("CLASS", "INTERFACE", "FILE", "WINDOW", "REPORT") else ("type" if kw in ("QUEUE", "GROUP", "RECORD") else "function")
            anchors.append((idx, kind, f"{kw.lower()}_{_slug(nm)}", s))
            continue
        m_t = _CLW_TOP_RX.match(ln)
        if m_t:
            kw = m_t.group(1).upper()
            nm = m_t.group(2) or kw.lower()
            if kw in ("PROGRAM", "MEMBER", "MAP", "MODULE"):
                anchors.append((idx, "class" if kw in ("PROGRAM", "MEMBER") else "block", f"{kw.lower()}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "APP", anchors)


# ---------------------------------------------------------------------------
# 3. TorqueScript, Warcraft vJass & Geant4 Macro DSLs (#929)
# ---------------------------------------------------------------------------
_TORQUE_DECL_RX = re.compile(
    r"^\s*(function|datablock|singleton|new|package)\s+([A-Za-z_][A-Za-z0-9_:]*(?:\s*\(\s*[A-Za-z0-9_:$]+\s*\))?)"
)
_VJASS_DECL_RX = re.compile(
    r"^\s*(?:(?:public|private|static|constant|stub|hook)\s+)*(library|scope|struct|interface|module|function|method|globals|keyword)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_G4MAC_CMD_RX = re.compile(r"^\s*/([A-Za-z0-9_]+)(?:/([A-Za-z0-9_]+))?")


def extract_torque_vjass_geant4_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "tscript"
    anchors: list[tuple[int, str, str, str]] = []
    last_g4_ns = ""
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", "#")):
            continue
        if ext == ".g4mac":
            m = _G4MAC_CMD_RX.match(ln)
            if m:
                ns = m.group(1)
                sub = m.group(2) or ns
                if ns != last_g4_ns or sub in ("beamOn", "initialize", "execute"):
                    last_g4_ns = ns
                    anchors.append((idx, "function" if sub in ("beamOn", "initialize") else "config", f"{_slug(ns)}_{_slug(sub)}", s))
            continue
        if ext == ".vj":
            m = _VJASS_DECL_RX.match(ln)
            if m:
                kw, nm = m.group(1), m.group(2)
                kind = "class" if kw in ("library", "scope", "struct", "interface", "module") else ("function" if kw in ("function", "method") else "block")
                anchors.append((idx, kind, f"{kw}_{_slug(nm)}", s))
            continue
        m_tq = _TORQUE_DECL_RX.match(ln)
        if m_tq:
            kw, nm = m_tq.group(1), m_tq.group(2)
            kind = "function" if kw == "function" else "class"
            anchors.append((idx, kind, f"{kw}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "GAME", anchors)


# ---------------------------------------------------------------------------
# 4. Murex Typed Shell & RawTherapee/Darktable Photo Profiles (#930)
# ---------------------------------------------------------------------------
_MUREX_DECL_RX = re.compile(
    r"^\s*(function|private|autocomplete|event|method|test|config|alias|global|export|source)\s+([A-Za-z0-9_.:/-]+)"
)
_PP3_SEC_RX = re.compile(r"^\s*\[\s*([^\]]+?)\s*\]")


def extract_murex_rawtherapee_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "mx"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", ";")):
            continue
        if ext in (".pp3", ".rtprofile", ".dtpreset"):
            m = _PP3_SEC_RX.match(ln)
            if m:
                anchors.append((idx, "config", f"sec_{_slug(m.group(1))}", s))
            continue
        m_mx = _MUREX_DECL_RX.match(ln)
        if m_mx:
            kw, nm = m_mx.group(1), m_mx.group(2)
            if kw in ("function", "private", "event", "method", "test", "autocomplete"):
                kind = "test" if kw == "test" else ("function" if kw in ("function", "private", "method") else "config")
                anchors.append((idx, kind, f"{kw}_{_slug(nm)}", s))
            elif not anchors or (idx - anchors[-1][0]) >= 6:
                anchors.append((idx, "imports" if kw == "source" else "config", f"{kw}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "SHELL", anchors)


# ---------------------------------------------------------------------------
# 5. ParaView State XML, OpenVMS DCL & CBMC/MiniZinc Output Specs (#931)
# ---------------------------------------------------------------------------
_PVSM_TAG_RX = re.compile(r"^\s*<(ServerManagerState|ProxyCollection|Proxy|GlobalProperties|Layout|CustomProxyDefinitions)\b([^>]*)>")
_PVSM_ATTR_RX = re.compile(r'\b(?:name|type|group|id)="([^"]+)"')
_VMS_DECL_RX = re.compile(r"^\$\s*(?:([A-Za-z_][A-Za-z0-9_$]*):\s*(?:SUBROUTINE)?|(SUBROUTINE|ENDSUBROUTINE|ON\s+\w+))\b", re.IGNORECASE)
_OZN_DECL_RX = re.compile(r"^\s*(output|annotation|function|predicate|test|var|array|enum)\b\s*([A-Za-z0-9_.:()]+)?")


def extract_paraview_vms_cbmc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "pvsm"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("$!", "<!--", "%", "#")):
            continue
        if ext == ".pvsm":
            m = _PVSM_TAG_RX.match(ln)
            if m:
                tag, attrs = m.group(1), m.group(2)
                am = _PVSM_ATTR_RX.search(attrs)
                nm = am.group(1) if am else tag
                kind = "class" if tag in ("ServerManagerState", "ProxyCollection", "Proxy") else "config"
                anchors.append((idx, kind, f"{tag.lower()}_{_slug(nm)}", s))
            continue
        if ext == ".vms":
            m = _VMS_DECL_RX.match(ln)
            if m:
                lbl = m.group(1) or m.group(2)
                anchors.append((idx, "function", f"lbl_{_slug(lbl)}", s))
            continue
        m_oz = _OZN_DECL_RX.match(ln)
        if m_oz:
            kw = m_oz.group(1)
            nm = m_oz.group(2) or kw
            anchors.append((idx, "function" if kw in ("function", "predicate", "output") else "type", f"{kw}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "DATA", anchors)
