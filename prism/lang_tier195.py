"""Prism Tier-195 zero-dependency skeleton extractors (#957-#961 -> 961 Universal Languages, Prism v24.2):
1. Altera/Intel AHDL Hardware Description & Quartus Waveforms (.tdf/.vwf/.bsf, #957)
2. Xilinx EDK Hardware Specs (.mhs), CoreGen IP (.xco) & PAO (.mhs/.xco/.pao, #958)
3. Calibre SVRF Silicon Verification Rules & Cadence Virtuoso DRF (.svrf/.drf, #959)
4. Unity InputActions & Blockdiag/Seqdiag Architecture Diagrams (.inputactions/.diag, #960)
5. Monit Process Supervisor (.monitrc), VS .vsprops & GIMP (.monitrc/.vsprops/.ggr/.vbr, #961)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "ALTERA_AHDL_QUARTUS_SUFFIXES",
    "XILINX_EDK_MHS_XCO_SUFFIXES",
    "CALIBRE_SVRF_CADENCE_DRF_SUFFIXES",
    "UNITY_INPUTACTIONS_BLOCKDIAG_SUFFIXES",
    "MONIT_VSPROPS_GIMP_SUFFIXES",
    "extract_altera_ahdl_quartus_skeleton",
    "extract_xilinx_edk_mhs_xco_skeleton",
    "extract_calibre_svrf_cadence_drf_skeleton",
    "extract_unity_inputactions_blockdiag_skeleton",
    "extract_monit_vsprops_gimp_skeleton",
]

ALTERA_AHDL_QUARTUS_SUFFIXES: frozenset[str] = frozenset({
    ".tdf", ".vwf", ".bsf",
})

XILINX_EDK_MHS_XCO_SUFFIXES: frozenset[str] = frozenset({
    ".mhs", ".xco", ".pao",
})

CALIBRE_SVRF_CADENCE_DRF_SUFFIXES: frozenset[str] = frozenset({
    ".svrf", ".drf",
})

UNITY_INPUTACTIONS_BLOCKDIAG_SUFFIXES: frozenset[str] = frozenset({
    ".inputactions", ".diag",
})

MONIT_VSPROPS_GIMP_SUFFIXES: frozenset[str] = frozenset({
    ".monitrc", ".vsprops", ".ggr", ".vbr",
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
# 1. Altera/Intel AHDL Hardware Description & Quartus Waveforms (#957)
# ---------------------------------------------------------------------------
_AHDL_DECL_RX = re.compile(
    r"^\s*(INCLUDE|FUNCTION|SUBDESIGN|PARAMETERS|CONSTANT|DEFINE|VARIABLE|BEGIN|ASSERT|DEFAULTS|TABLE)\b(?:\s+([A-Za-z_][A-Za-z0-9_.\"]*))?",
    re.IGNORECASE,
)
_VWF_BLK_RX = re.compile(r"^\s*(HEADER|SIGNAL|TRANSITION_LIST|DISPLAY_LINE|TIME_BAR|GRID|RADIX)\s*(?:\(\s*\"([^\"]+)\"\s*\))?")
_BSF_BLK_RX = re.compile(r'^\s*\((header|symbol|port|parameter|drawing|text)\b(?:\s+"([^"]+)")?')


def extract_altera_ahdl_quartus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "tdf"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("--", "%", "//", "#")):
            continue
        if ext == ".vwf":
            m = _VWF_BLK_RX.match(ln)
            if m and m.group(1) in ("HEADER", "SIGNAL", "TRANSITION_LIST", "DISPLAY_LINE"):
                nm = m.group(2) or m.group(1)
                anchors.append((idx, "class" if m.group(1) in ("HEADER", "SIGNAL") else "block", f"{m.group(1).lower()}_{_slug(nm)}", s))
            continue
        if ext == ".bsf":
            m = _BSF_BLK_RX.match(ln)
            if m and m.group(1) in ("symbol", "port", "parameter", "drawing"):
                nm = m.group(2) or f"L{idx}"
                anchors.append((idx, "class" if m.group(1) == "symbol" else "config", f"{m.group(1)}_{_slug(nm)}", s))
            continue
        m_a = _AHDL_DECL_RX.match(ln)
        if m_a:
            kw = m_a.group(1).upper()
            nm = m_a.group(2) or kw.lower()
            kind = "imports" if kw == "INCLUDE" else ("class" if kw == "SUBDESIGN" else ("function" if kw in ("FUNCTION", "BEGIN") else "config"))
            anchors.append((idx, kind, f"{kw.lower()}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "HARDWARE", anchors)


# ---------------------------------------------------------------------------
# 2. Xilinx EDK Hardware Specs (.mhs), CoreGen IP (.xco) & PAO (#958)
# ---------------------------------------------------------------------------
_MHS_BLK_RX = re.compile(r"^\s*(BEGIN)\s+([A-Za-z0-9_.-]+)", re.IGNORECASE)
_XCO_SEC_RX = re.compile(r"^\s*(BEGIN\s+[A-Za-z0-9_ ]+|SELECT\s+.+|CSET\s+[A-Za-z0-9_]+|SET\s+[A-Za-z0-9_]+|GENERATE)\b")
_PAO_LIB_RX = re.compile(r"^\s*(lib)\s+([A-Za-z0-9_.-]+)\s+([A-Za-z0-9_./-]+)")


def extract_xilinx_edk_mhs_xco_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "mhs"
    anchors: list[tuple[int, str, str, str]] = []
    last_lib = ""
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if ext == ".pao":
            m = _PAO_LIB_RX.match(ln)
            if m and (m.group(2) != last_lib or not anchors or (idx - anchors[-1][0]) >= 12):
                last_lib = m.group(2)
                anchors.append((idx, "imports", f"lib_{_slug(m.group(2))}_{_slug(m.group(3))}", s))
            continue
        if ext == ".xco":
            m = _XCO_SEC_RX.match(ln)
            if m:
                tok = m.group(1)
                if tok.startswith(("BEGIN", "SELECT", "GENERATE")) or not anchors or (idx - anchors[-1][0]) >= 8:
                    anchors.append((idx, "class" if tok.startswith(("BEGIN", "SELECT")) else "config", _slug(tok), s))
            continue
        m_m = _MHS_BLK_RX.match(ln)
        if m_m:
            anchors.append((idx, "class", f"ip_{_slug(m_m.group(2))}", s))
    return _emit_anchored(lines, path, pfx, band or "HARDWARE", anchors)


# ---------------------------------------------------------------------------
# 3. Calibre SVRF Silicon Verification Rules & Cadence Virtuoso DRF (#959)
# ---------------------------------------------------------------------------
_SVRF_DECL_RX = re.compile(
    r"^\s*(?:(LAYER(?:\s+MAP)?|VARIABLE|LAYOUT|DRC\s+RESULTS\s+DATABASE|DRC\s+SUMMARY\s+REPORT|LVS\s+\w+|CONNECT|DEVICE|INCLUDE)\b\s*([A-Za-z0-9_.\"-]+)?|([A-Za-z_][A-Za-z0-9_.-]*)\s*\{)"
)
_DRF_DECL_RX = re.compile(r"^\s*(drDefineDisplay|drDefineColor|drDefineStipple|drDefineLineStyle|drDefinePacket)\s*\(")


def extract_calibre_svrf_cadence_drf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "svrf"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", ";", "#")):
            continue
        if ext == ".drf":
            m = _DRF_DECL_RX.match(ln)
            if m:
                anchors.append((idx, "class", _slug(m.group(1)), s))
            continue
        m_s = _SVRF_DECL_RX.match(ln)
        if m_s:
            if m_s.group(3):
                anchors.append((idx, "function", f"rule_{_slug(m_s.group(3))}", s))
            else:
                kw = _slug(m_s.group(1))
                nm = _slug(m_s.group(2) or kw)
                if kw in ("INCLUDE", "DEVICE", "CONNECT") or not anchors or (idx - anchors[-1][0]) >= 6:
                    anchors.append((idx, "imports" if kw == "INCLUDE" else "config", f"{kw.lower()}_{nm}", s))
    return _emit_anchored(lines, path, pfx, band or "HARDWARE", anchors)


# ---------------------------------------------------------------------------
# 4. Unity InputActions & Blockdiag/Seqdiag Architecture Diagrams (#960)
# ---------------------------------------------------------------------------
_DIAG_BLK_RX = re.compile(r"^\s*(blockdiag|seqdiag|actdiag|nwdiag|rackdiag|packetdiag|diagram|group|lane|network)\b(?:\s+([A-Za-z0-9_\"'.-]+))?\s*\{")
_IA_KEY_RX = re.compile(r'^\s*"(name|maps|actions|bindings|controlSchemes)"\s*:\s*(?:"([^"]+)"|\[)')


def extract_unity_inputactions_blockdiag_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "inputactions"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", "#")):
            continue
        if ext == ".diag":
            m = _DIAG_BLK_RX.match(ln)
            if m:
                kw, nm = m.group(1), m.group(2) or m.group(1)
                anchors.append((idx, "class" if kw.endswith("diag") or kw == "diagram" else "block", f"{kw}_{_slug(nm)}", s))
            continue
        m_ia = _IA_KEY_RX.match(ln)
        if m_ia:
            key, val = m_ia.group(1), m_ia.group(2) or key
            if key in ("maps", "controlSchemes") or (key == "name" and (not anchors or (idx - anchors[-1][0]) >= 5)):
                anchors.append((idx, "class" if key in ("maps", "controlSchemes") else "config", f"{key}_{_slug(val)}", s))
    return _emit_anchored(lines, path, pfx, band or "UI", anchors)


# ---------------------------------------------------------------------------
# 5. Monit Process Supervisor (.monitrc), VS .vsprops & GIMP (#961)
# ---------------------------------------------------------------------------
_MONIT_RX = re.compile(
    r"^\s*(check\s+(?:process|file|fifo|filesystem|directory|host|system|program|network)|set\s+(?:daemon|logfile|pidfile|idfile|statefile|mailserver|alert|httpd|eventqueue)|include)\b(.*)$",
    re.IGNORECASE,
)
_VSPROPS_TAG_RX = re.compile(r"^\s*<(VisualStudioPropertySheet|Tool|UserMacro)\b([^>]*)>")
_VSPROPS_NM_RX = re.compile(r'\bName="([^"]+)"')


def extract_monit_vsprops_gimp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "monitrc"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", "<!--")):
            continue
        if ext == ".vsprops":
            m = _VSPROPS_TAG_RX.match(ln)
            if m:
                tag, attrs = m.group(1), m.group(2)
                am = _VSPROPS_NM_RX.search(attrs)
                nm = am.group(1) if am else tag
                anchors.append((idx, "class" if tag == "VisualStudioPropertySheet" else "config", f"{tag.lower()}_{_slug(nm)}", s))
            continue
        m_mo = _MONIT_RX.match(ln)
        if m_mo:
            kw, rest = m_mo.group(1).lower(), m_mo.group(2).strip()
            tok = _slug(rest.split()[0]) if rest else _slug(kw)
            kind = "imports" if kw == "include" else ("class" if kw.startswith("check") else "config")
            anchors.append((idx, kind, f"{_slug(kw)}_{tok}", s))
    return _emit_anchored(lines, path, pfx, band or "CONFIG", anchors)
