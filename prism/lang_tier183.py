"""Prism Tier-183 zero-dependency skeleton extractors (#897-#901 -> 901 UNIVERSAL LANGUAGES, Prism v23.0!!):
1. GUIDO Music Notation & Chiptune/MML Tracker DSLs (.gmn/.guido/.mck/.mucom/.amk/.ald/.famistudio/.dnm/.furnace, #897)
2. ASTRON LOFAR / CASA Radio Astronomy & NAIF SPICE Spacecraft Kernels (.parset/.skymodel/.bbs/.lsm/.crtf/.sclk/.nnw/.kepler/.aips/.gildas/.greg/.clic/.miriad/.parseltongue, #898)
3. MODFLOW-6 Groundwater Hydrology & SWAN Wave Modeling (.mfsim/.tdis/.npf/.ic/.chd/.riv/.ghb/.rcha/.evta/.ims/.oc/.swn/.pcg/.nwt, #899)
4. Enterprise Telecom / IBM i / SAP CDS-X & FreeRADIUS Dictionaries (.raddict/.asddlsx/.asfc/.auradoc/.bnddir/.pnlgrp/.mnucmd/.cim/.lwc, #900)
5. Esoteric Turing-Complete Classics & KUKA/Mitsubishi Robotics Config (.ws/.snusp/.arnoldc/.cow/.ski/.iota/.jot/.kfd/.melfa/.mb4/.mb5/.pg, #901)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "GUIDO_MML_TRACKER_SUFFIXES",
    "LOFAR_SPICE_RADIO_ASTRO_SUFFIXES",
    "MODFLOW_SWAN_HYDRO_SUFFIXES",
    "TELECOM_RADIUS_ENTERPRISE_SUFFIXES",
    "ESOTERIC_ROBOTICS_SUFFIXES",
    "extract_guido_mml_tracker_skeleton",
    "extract_lofar_spice_radio_astro_skeleton",
    "extract_modflow_swan_hydro_skeleton",
    "extract_telecom_radius_enterprise_skeleton",
    "extract_esoteric_robotics_skeleton",
]

GUIDO_MML_TRACKER_SUFFIXES: frozenset[str] = frozenset({
    ".gmn", ".guido", ".mck", ".mucom", ".amk", ".ald", ".famistudio", ".dnm", ".furnace",
})

LOFAR_SPICE_RADIO_ASTRO_SUFFIXES: frozenset[str] = frozenset({
    ".parset", ".skymodel", ".bbs", ".lsm", ".crtf", ".sclk", ".nnw",
    ".kepler", ".aips", ".gildas", ".greg", ".clic", ".miriad", ".parseltongue",
})

MODFLOW_SWAN_HYDRO_SUFFIXES: frozenset[str] = frozenset({
    ".mfsim", ".tdis", ".npf", ".ic", ".chd", ".riv", ".ghb",
    ".rcha", ".evta", ".ims", ".oc", ".swn", ".pcg", ".nwt",
})

TELECOM_RADIUS_ENTERPRISE_SUFFIXES: frozenset[str] = frozenset({
    ".raddict", ".asddlsx", ".asfc", ".auradoc", ".bnddir", ".pnlgrp", ".mnucmd", ".cim", ".lwc",
})

ESOTERIC_ROBOTICS_SUFFIXES: frozenset[str] = frozenset({
    ".ws", ".snusp", ".arnoldc", ".cow", ".ski", ".iota", ".jot",
    ".kfd", ".melfa", ".mb4", ".mb5", ".pg",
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
# 1. GUIDO Music Notation & Chiptune/MML Tracker DSLs (.gmn/.mck/.amk/.famistudio) (#897)
# ---------------------------------------------------------------------------
_GMN_VOICE_RX = re.compile(r"^\s*(?:,?\s*\[\s*(?:\\title|\\composer|\\staff|\\clef|\\meter|\\tempo)?|\\(title|composer|pageFormat|systemFormat|tempo)\b)")
_MML_DIR_RX = re.compile(r"^\s*(#[A-Z0-9_-]+|@[A-Z0-9_-]+\s*=|#[a-z]+\b|[A-H0-9]+\s+[a-glrto<>\[\]@v])")
_FAMISTUDIO_RX = re.compile(r'^\s*(Project|Instrument|Song|Channel|Pattern|DPCMSample)\s+Name="([^"]+)"')


def extract_guido_mml_tracker_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "gmn"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    if ext in {"gmn", "guido"}:
        voice_idx = 0
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("%"):
                continue
            if s.startswith("[") or s.startswith(",[") or s.startswith(", ["):
                voice_idx += 1
                anchors.append((idx, "block", f"voice_{voice_idx}", line))
            elif _GMN_VOICE_RX.match(line) and not anchors:
                anchors.append((idx, "const", f"meta_L{idx}", line))
        return _emit_anchored(lines, path, ext, b, anchors)
    if ext == "famistudio":
        for idx, line in enumerate(lines, 1):
            m = _FAMISTUDIO_RX.match(line)
            if m:
                kw, nm = m.group(1), _slug(m.group(2), f"{m.group(1)}_{idx}")
                anchors.append((idx, "class" if kw in {"Project", "Song", "Instrument"} else "block", nm, line))
        return _emit_anchored(lines, path, ext, b, anchors)
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(";"):
            continue
        m = _MML_DIR_RX.match(line)
        if m:
            tok = m.group(1).split()[0]
            if tok.startswith("#") or tok.startswith("@"):
                anchors.append((idx, "const", _slug(tok, f"dir_{idx}"), line))
            elif len(anchors) < 80:
                anchors.append((idx, "block", f"ch_{_slug(tok, str(idx))}_L{idx}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 2. ASTRON LOFAR / CASA Radio Astronomy & NAIF SPICE Spacecraft Kernels (#898)
# ---------------------------------------------------------------------------
_PARSET_KEY_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_.-]*)\s*=")
_SKYMODEL_HDR_RX = re.compile(r"^\s*(?:FORMAT\s*=|format\s*=|#\s*\(Name|([A-Za-z0-9_+.-]+),\s*(POINT|GAUSSIAN|SHAPELET))")
_SPICE_SEC_RX = re.compile(r"^\s*(\\begindata|\\begintext|SCLK_KERNEL_ID|SCLK01_[A-Z_]+)\b")
_CRTF_RX = re.compile(r"^\s*(#CRTF|global|ann|box|circle|ellipse|poly|line|symbol|text)\b")


def extract_lofar_spice_radio_astro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "parset"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    if ext == "parset":
        seen_grp: set[str] = set()
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            m = _PARSET_KEY_RX.match(line)
            if m:
                grp = m.group(1).split(".")[0]
                if grp not in seen_grp:
                    seen_grp.add(grp)
                    anchors.append((idx, "class", _slug(grp, f"grp_{idx}"), line))
        return _emit_anchored(lines, path, ext, b, anchors)
    if ext in {"skymodel", "bbs", "lsm"}:
        for idx, line in enumerate(lines, 1):
            m = _SKYMODEL_HDR_RX.match(line)
            if m:
                nm = _slug(m.group(1) or "format", f"src_{idx}")
                if len(anchors) < 80:
                    anchors.append((idx, "const" if not m.group(1) else "block", nm, line))
        return _emit_anchored(lines, path, ext, b, anchors)
    if ext == "sclk":
        for idx, line in enumerate(lines, 1):
            m = _SPICE_SEC_RX.match(line)
            if m:
                anchors.append((idx, "block", _slug(m.group(1), f"sec_{idx}"), line))
        return _emit_anchored(lines, path, ext, b, anchors)
    for idx, line in enumerate(lines, 1):
        if _CRTF_RX.match(line) and len(anchors) < 80:
            anchors.append((idx, "block", f"region_L{idx}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 3. MODFLOW-6 Groundwater Hydrology & SWAN Wave Modeling (.mfsim/.tdis/.swn) (#899)
# ---------------------------------------------------------------------------
_MF6_BEGIN_RX = re.compile(r"^\s*BEGIN\s+([A-Z0-9_]+)(?:\s+([A-Za-z0-9_.-]+))?", re.I)
_SWAN_CMD_RX = re.compile(
    r"^\s*(PROJECT|SET|MODE|COORDINATES|CGRID|INPGRID|READINP|WIND|BOUN|INIT|GEN3|BREAKING|FRICTION|"
    r"QUAD|TRIAD|NUM|POINTS|CURVE|TABLE|BLOCK|SPEC|COMPUTE|STOP)\b",
    re.I,
)


def extract_modflow_swan_hydro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "mfsim"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    if ext == "swn":
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("$"):
                continue
            m = _SWAN_CMD_RX.match(line)
            if m:
                kw = m.group(1).upper()
                anchors.append((idx, "func" if kw in {"COMPUTE", "STOP"} else "block", _slug(f"{kw}_L{idx}"), line))
        return _emit_anchored(lines, path, ext, b, anchors)
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m = _MF6_BEGIN_RX.match(line)
        if m:
            blk = m.group(1).upper()
            sub = m.group(2) or ""
            nm = _slug(f"{blk}_{sub}" if sub else blk, f"blk_{idx}")
            anchors.append((idx, "class" if blk in {"OPTIONS", "DIMENSIONS", "TIMING", "MODELS", "EXCHANGES", "SOLUTIONGROUP"} else "block", nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 4. Enterprise Telecom / IBM i / SAP CDS-X & FreeRADIUS Dictionaries (#900)
# ---------------------------------------------------------------------------
_RAD_RX = re.compile(r"^\s*(\$INCLUDE|VENDOR|BEGIN-VENDOR|ATTRIBUTE|VALUE|END-VENDOR)\s+([^\s]+)")
_CIM_RX = re.compile(r"^\s*(?:class|interface|instance\s+of|pragma\s+include|define\s+(?:view|entity|behavior))\s+([A-Za-z0-9_.:-]+)", re.I)
_IBMI_RX = re.compile(r"^\s*(STRPGMEXP|EXPORT\s+SYMBOL|ENDPGMEXP|:(?:PNLGRP|HELP|KEYL|PANEL|MENU))\b", re.I)


def extract_telecom_radius_enterprise_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "raddict"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    imp_seen = False
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("#", "//", "/*")):
            continue
        if ext == "raddict":
            mr = _RAD_RX.match(line)
            if mr:
                kw, arg = mr.group(1), _slug(mr.group(2), f"rad_{idx}")
                if kw == "$INCLUDE":
                    if not imp_seen:
                        anchors.append((idx, "imports", "includes", line))
                        imp_seen = True
                elif kw in {"VENDOR", "BEGIN-VENDOR"}:
                    anchors.append((idx, "class", f"vendor_{arg}", line))
                elif kw == "ATTRIBUTE" and len(anchors) < 100:
                    anchors.append((idx, "const", f"attr_{arg}", line))
            continue
        mc = _CIM_RX.match(line)
        if mc:
            anchors.append((idx, "class", _slug(mc.group(1), f"ent_{idx}"), line))
            continue
        mi = _IBMI_RX.match(line)
        if mi:
            anchors.append((idx, "block", _slug(mi.group(1), f"ibmi_{idx}"), line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 5. Esoteric Turing-Complete Classics & KUKA/Mitsubishi Robotics Config (#901)
# ---------------------------------------------------------------------------
_ARNOLD_RX = re.compile(
    r"^\s*(IT'S SHOWTIME|LISTEN TO ME VERY CAREFULLY|YOU HAVE BEEN TERMINATED|HASTA LA VISTA, BABY|"
    r"HEY CHRISTMAS TREE|BECAUSE I'M GOING TO SAY PLEASE|STICK AROUND)\b\s*([A-Za-z_][A-Za-z0-9_]*)?"
)
_KFD_MELFA_RX = re.compile(
    r"^\s*(?:(DEFTP|DECL|DEF|ENDTP|FOLD|SCRIPT|PARAM|PSTAT)\s+([A-Za-z_][A-Za-z0-9_]*)|"
    r"(\d+)\s+(Def|Mov|Mvs|HOpen|HClose|Dly|GoSub|End)\b|\*([A-Za-z_][A-Za-z0-9_]*))"
)
_SKI_DEF_RX = re.compile(r"^\s*(?:def\s+)?([A-Za-z_][A-Za-z0-9_']*)\s*(?:=|:=)")


def extract_esoteric_robotics_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "arnoldc"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    if ext == "arnoldc":
        for idx, line in enumerate(lines, 1):
            m = _ARNOLD_RX.match(line)
            if m:
                kw = m.group(1)
                nm = _slug(m.group(2) or kw.lower().replace("'", ""), f"arnold_{idx}")
                kind = "func" if kw in {"IT'S SHOWTIME", "LISTEN TO ME VERY CAREFULLY"} else "block"
                anchors.append((idx, kind, nm, line))
        return _emit_anchored(lines, path, ext, b, anchors)
    if ext in {"kfd", "melfa", "mb4", "mb5", "pg"}:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith((";", "'")):
                continue
            mk = _KFD_MELFA_RX.match(line)
            if mk:
                if mk.group(1):
                    kw, nm = mk.group(1), _slug(mk.group(2), f"{mk.group(1)}_{idx}")
                    anchors.append((idx, "class" if kw in {"DEFTP", "SCRIPT"} else "func", nm, line))
                elif mk.group(5):
                    anchors.append((idx, "func", f"lbl_{_slug(mk.group(5), str(idx))}", line))
                elif mk.group(3) and mk.group(4) == "Def":
                    anchors.append((idx, "const", f"def_L{mk.group(3)}", line))
        return _emit_anchored(lines, path, ext, b, anchors)
    if ext in {"ski", "iota", "jot"}:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith(("#", "--")):
                continue
            ms = _SKI_DEF_RX.match(line)
            if ms:
                anchors.append((idx, "func", _slug(ms.group(1), f"comb_{idx}"), line))
        return _emit_anchored(lines, path, ext, b, anchors)
    return _chunk_fallback(lines, path, ext, b)


