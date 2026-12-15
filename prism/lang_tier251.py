"""Prism Tier-251 zero-dependency skeleton extractors (#1237-#1241 -> 1,241 Universal Languages, Prism v29.8 · 24,400 OSS REPOS):
1. Radio Astronomy Pulsar Timing TEMPO2/PINT TOA & Ephemeris (.tim/.toa/.eph, #1237)
2. Subsurface Reservoir Eclipse GRDECL & Hydrology HEC/MODFLOW (.grdecl/.modflow/.hms/.ras/.tough/.pqo, #1238)
3. PCSX2 PS2 Patch DSL & BizHawk RAM Watch Tables (.pnach/.wch, #1239)
4. VisualSFM/COLMAP 3D Photogrammetry & Georeferencing (.nvm/.colmap/.bpw, #1240)
5. StarDict Dictionary Metadata, SIMATIC AWP & Meteorology (.ifo/.awp/.met, #1241)
"""
from __future__ import annotations

import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "PULSAR_TIM_TOA_EPH_SUFFIXES",
    "RESERVOIR_GRDECL_HYDRO_SUFFIXES",
    "PCSX2_PNACH_WATCH_SUFFIXES",
    "VISUALSFM_NVM_COLMAP_SUFFIXES",
    "STARDICT_IFO_AWP_MET_SUFFIXES",
    "extract_pulsar_tim_toa_eph_skeleton",
    "extract_reservoir_grdecl_hydro_skeleton",
    "extract_pcsx2_pnach_watch_skeleton",
    "extract_visualsfm_nvm_colmap_skeleton",
    "extract_stardict_ifo_awp_met_skeleton",
]

PULSAR_TIM_TOA_EPH_SUFFIXES: frozenset[str] = frozenset({
    ".tim", ".toa", ".eph",
})

RESERVOIR_GRDECL_HYDRO_SUFFIXES: frozenset[str] = frozenset({
    ".grdecl", ".modflow", ".hms", ".ras", ".tough", ".pqo",
})

PCSX2_PNACH_WATCH_SUFFIXES: frozenset[str] = frozenset({
    ".pnach", ".wch",
})

VISUALSFM_NVM_COLMAP_SUFFIXES: frozenset[str] = frozenset({
    ".nvm", ".colmap", ".bpw",
})

STARDICT_IFO_AWP_MET_SUFFIXES: frozenset[str] = frozenset({
    ".ifo", ".awp", ".met",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, prefix: str, band: str | None, chunk: int = 120) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    out: list[SkeletonEvent] = []
    cur = 1
    while cur <= n:
        end = min(n, cur + chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, "block", f"{prefix}:chunk_L{cur}", cur, end, sig, band))
        cur = end + 1
    return tuple(out)


def _anchors_to_events(
    lines: list[str],
    path: str,
    prefix: str,
    anchors: list[tuple[int, str, str, str]],
    band: str | None,
    *,
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    if not anchors:
        return _chunk_fallback(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    seen: dict[str, int] = {}
    if anchors[0][0] > 1:
        hsig = next((lines[k - 1].strip() for k in range(1, anchors[0][0]) if lines[k - 1].strip()), f"{prefix} header")
        out.append(_make_ev(lines, path, "block", f"{prefix}:header", 1, anchors[0][0] - 1, hsig, band))
    for idx, (s, kind, name, sig) in enumerate(anchors):
        e = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        if e < s:
            continue
        cur = s
        part = 1
        while cur <= e:
            seg_end = min(e, cur + max_span - 1)
            base_nm = name if part == 1 else f"{name}_p{part}"
            cnt = seen.get(base_nm, 0) + 1
            seen[base_nm] = cnt
            uniq = base_nm if cnt == 1 else f"{base_nm}_{cnt}"
            seg_sig = sig if part == 1 else f"{sig} (part {part})"
            out.append(_make_ev(lines, path, kind, f"{prefix}:{uniq}", cur, seg_end, seg_sig, band))
            cur = seg_end + 1
            part += 1
    return tuple(out)


def _append_anchor(
    anchors: list[tuple[int, str, str, str]],
    line_no: int,
    kind: str,
    name: str,
    sig: str,
    *,
    cap: int = 45,
) -> None:
    if anchors and anchors[-1][0] == line_no:
        return
    if len(anchors) >= cap and (line_no - anchors[-1][0]) < 120:
        return
    anchors.append((line_no, kind, name, sig))


_PULSAR_RX = re.compile(
    r"^\s*(?:"
    r"(FORMAT|MODE|INCLUDE|JUMP|TIME|PHASE|EFAC|EQUAD|EMIN|EMAX|SKIP|NOSKIP|INFO|PSR[JB]?|RAJ|DECJ|F0|F1|PEPOCH|DM|BINARY|PB|A1|T0|ECC|OM|EPHEM|CLK|UNITS)\b(.*)"
    r"|([A-Za-z0-9_./+-]{3,40})\s+(\d{3,5}(?:\.\d+)?)\s+(\d{5}\.\d+)\s+(\d+(?:\.\d+)?)"
    r")",
)


def extract_pulsar_tim_toa_eph_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("C ", "c ", "#")):
            continue
        m = _PULSAR_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1)
            kind = "imports" if kw == "INCLUDE" else ("const" if kw in {"FORMAT", "MODE", "EPHEM", "CLK", "UNITS"} else "section")
            nm = _slug(f"{kw.lower()}_{(m.group(2) or '').strip()[:20] or idx}", f"tm_{idx}")
        else:
            kind, nm = "section", _slug(f"toa_{m.group(4)}_{idx}", f"toa_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "psr", anchors, band)


_GRDECL_RX = re.compile(
    r"^\s*(?:"
    r"(SPECGRID|DIMENS|MAPAXES|MAPUNITS|GRIDUNIT|COORD|ZCORN|ACTNUM|PORO|PERMX|PERMY|PERMZ|NTG|SATNUM|PVTNUM|EQLNUM|FIPNUM|MULTX|MULTY|MULTZ|PINCH|FAULTS|INCLUDE|ECHO|NOECHO|END)\b"
    r"|(Project|Basin|Meteorology|Control|Subbasin|Reach|Junction|Sink|Reservoir|Diversion|Source|End)\s*:\s*(.*)"
    r"|(ROCKS|MULTI|SELEC|PARAM|RPCAP|TIMES|ELEME|CONNE|GENER|INCON|ENDCY|BEGIN|END)\b"
    r")",
    re.I,
)


def extract_reservoir_grdecl_hydro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("--", "#", "!")):
            continue
        m = _GRDECL_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).upper()
            kind = "imports" if kw == "INCLUDE" else "class"
            nm = _slug(f"{kw.lower()}_{idx}", f"gr_{idx}")
        elif m.group(2):
            kw = m.group(2)
            val = (m.group(3) or "").strip()[:24]
            kind = "class" if kw.lower() in {"project", "basin", "subbasin", "reach", "reservoir"} else "section"
            nm = _slug(f"{kw.lower()}_{val}" if val else f"{kw.lower()}_{idx}", f"hm_{idx}")
        else:
            kind, nm = "section", _slug(f"{m.group(4).lower()}_{idx}", f"tg_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "geo", anchors, band)


_PNACH_RX = re.compile(
    r"^\s*(?:"
    r"\[([^\]]{1,72})\]\s*$"
    r"|(gametitle|comment|author|description|gsaspectratio)\s*=\s*(.{0,60})"
    r"|(patch)\s*=\s*(\d+,[A-Z]+,[0-9a-fA-F]+,[A-Za-z0-9_]+,[0-9a-fA-F]+)"
    r"|(SystemID|Domain)\s+([A-Za-z0-9_ -]+)"
    r"|([0-9A-Fa-f]{4,8})\t([bdwfh])\t([ushxf])\t"
    r")",
    re.I,
)


def extract_pcsx2_pnach_watch_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("//", "#")):
            continue
        m = _PNACH_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "class", _slug(m.group(1), f"sec_{idx}")
        elif m.group(2):
            kind, nm = "const", _slug(f"{m.group(2).lower()}_{m.group(3)[:24]}", f"meta_{idx}")
        elif m.group(4):
            kind, nm = "section", _slug(f"patch_{m.group(5).split(',')[2]}", f"pt_{idx}")
        elif m.group(6):
            kind, nm = "const", _slug(f"{m.group(6).lower()}_{m.group(7)}", f"wc_{idx}")
        else:
            kind, nm = "const", _slug(f"addr_{m.group(8)}", f"w_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "pch", anchors, band)


_NVM_RX = re.compile(
    r"^\s*(?:"
    r"(NVM_V\d+|FixedK|MODEL|CAMERAS|IMAGES|POINTS3D)\b(.*)"
    r"|([A-Za-z0-9_./-]+\.(?:jpg|jpeg|png|tif|tiff|bmp))\s+([-+0-9.eE]+)"
    r"|(\d+)\s*$"
    r")",
    re.I,
)


def extract_visualsfm_nvm_colmap_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        m = _NVM_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "class", _slug(f"{m.group(1).lower()}_{idx}", f"nv_{idx}")
        elif m.group(3):
            kind, nm = "section", _slug(f"cam_{m.group(3).rsplit('/', 1)[-1]}", f"cm_{idx}")
        else:
            kind, nm = "const", _slug(f"count_{m.group(5)}_{idx}", f"cnt_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "sfm", anchors, band)


_IFO_AWP_RX = re.compile(
    r"^\s*(?:"
    r"(StarDict's dict ifo file|\[weather\.met\.weather\])"
    r"|(version|wordcount|synwordcount|idxfilesize|bookname|author|email|website|description|date|sametypesequence|dicttype|latitude|longitude|tav|amp)\s*=\s*(.{0,60})"
    r"|<!--\s*AWP_(In_Variable|Out_Variable|Enum_Def|Enum_Ref|Start_Fragment|Import_Fragment)\s+([^>]{1,60})-->"
    r")",
    re.I,
)


def extract_stardict_ifo_awp_met_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("!", "#")):
            continue
        m = _IFO_AWP_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "class", _slug(f"hdr_{idx}", f"hd_{idx}")
        elif m.group(2):
            kind, nm = "const", _slug(f"{m.group(2).lower()}_{m.group(3)[:20]}", f"kv_{idx}")
        else:
            kind, nm = "section", _slug(f"awp_{m.group(4).lower()}_{idx}", f"awp_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "ifo", anchors, band)
