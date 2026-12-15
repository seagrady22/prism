"""Prism Tier-191 zero-dependency skeleton extractors (#937-#941 -> 941 Universal Languages, Prism v23.8):
1. RetroArch Multi-Pass Shader Presets & Remap/Cheat Specs (.slangp/.glslp/.cgp/.remap/.cht, #937)
2. GZDoom ZMAPINFO & OpenToonz Animation Scene XML (.zmapinfo/.tnz, #938)
3. MIT Drake Model Directives, NASA GMAT & OpenRocket Aerospace (.dmd/.gmat/.ork/.fgfs, #939)
4. NCAR WRF WPS Namelists & LANL NJOY Nuclear Data Decks (.wps/.njoy, #940)
5. Debian Lintian Checks & Firejail Linux Sandbox Profiles (.lintian/.firejail, #941)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "RETROARCH_SHADER_PRESET_SUFFIXES",
    "GZDOOM_OPENTOONZ_SUFFIXES",
    "DRAKE_GMAT_AEROSPACE_SUFFIXES",
    "WRF_WPS_NJOY_SUFFIXES",
    "LINTIAN_FIREJAIL_SUFFIXES",
    "extract_retroarch_shader_preset_skeleton",
    "extract_gzdoom_opentoonz_skeleton",
    "extract_drake_gmat_aerospace_skeleton",
    "extract_wrf_wps_njoy_skeleton",
    "extract_lintian_firejail_skeleton",
]

RETROARCH_SHADER_PRESET_SUFFIXES: frozenset[str] = frozenset({
    ".slangp", ".glslp", ".cgp", ".remap", ".cht",
})

GZDOOM_OPENTOONZ_SUFFIXES: frozenset[str] = frozenset({
    ".zmapinfo", ".tnz",
})

DRAKE_GMAT_AEROSPACE_SUFFIXES: frozenset[str] = frozenset({
    ".dmd", ".gmat", ".ork", ".fgfs",
})

WRF_WPS_NJOY_SUFFIXES: frozenset[str] = frozenset({
    ".wps", ".njoy",
})

LINTIAN_FIREJAIL_SUFFIXES: frozenset[str] = frozenset({
    ".lintian", ".firejail",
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
# 1. RetroArch Multi-Pass Shader Presets & Remap/Cheat Specs (#937)
# ---------------------------------------------------------------------------
_RA_REF_RX = re.compile(r'^\s*#reference\s+"?([^"\s]+)"?')
_RA_PASS_RX = re.compile(r"^\s*(shaders|shader\d+|textures|parameters|cheat\d+_desc|input_player\d+_[a-z0-9_]+)\s*=\s*(.+)$")


def extract_retroarch_shader_preset_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "slangp"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s:
            continue
        m_ref = _RA_REF_RX.match(ln)
        if m_ref:
            anchors.append((idx, "imports", f"ref_{_slug(os.path.basename(m_ref.group(1)))}", s))
            continue
        if s.startswith(("#", "//", ";")):
            continue
        m = _RA_PASS_RX.match(ln)
        if m:
            key, val = m.group(1), m.group(2).strip().strip('"')
            if key.startswith("shader") and key != "shaders":
                anchors.append((idx, "function", f"{key}_{_slug(os.path.basename(val))}", s))
            elif key in ("shaders", "textures", "parameters"):
                anchors.append((idx, "config", key, s))
            elif key.startswith("cheat") and (not anchors or (idx - anchors[-1][0]) >= 4):
                anchors.append((idx, "config", f"{key.split('_')[0]}_{_slug(val)}", s))
            elif not anchors or (idx - anchors[-1][0]) >= 6:
                anchors.append((idx, "config", _slug(key), s))
    return _emit_anchored(lines, path, pfx, band or "GPU", anchors)


# ---------------------------------------------------------------------------
# 2. GZDoom ZMAPINFO & OpenToonz Animation Scene XML (#938)
# ---------------------------------------------------------------------------
_ZMAP_BLK_RX = re.compile(
    r"^\s*(map|defaultmap|adddefaultmap|clearepisodes|episode|cluster|clusterdef|gameinfo|skill|clearskills|doomednums|spawnnums|automap|intermission|damage)\b(?:\s+([A-Za-z0-9_\"'.-]+))?",
    re.IGNORECASE,
)
_TNZ_TAG_RX = re.compile(r"^\s*<(tnz|generator|properties|cameras|camera|levels|level|xsheet|columns|pegbars|fxnodes|output)\b")


def extract_gzdoom_opentoonz_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "zmapinfo"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", "<!--")):
            continue
        if ext == ".tnz":
            m = _TNZ_TAG_RX.match(ln)
            if m:
                tag = m.group(1)
                if tag in ("tnz", "properties", "cameras", "levels", "xsheet", "fxnodes", "output") or not anchors or (idx - anchors[-1][0]) >= 8:
                    anchors.append((idx, "class" if tag in ("tnz", "xsheet", "levels") else "config", f"{tag}_L{idx}", s))
            continue
        m_z = _ZMAP_BLK_RX.match(ln)
        if m_z:
            kw = m_z.group(1).lower()
            nm = m_z.group(2) or kw
            anchors.append((idx, "class" if kw in ("map", "episode", "gameinfo", "skill") else "config", f"{kw}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "GAME", anchors)


# ---------------------------------------------------------------------------
# 3. MIT Drake Model Directives, NASA GMAT & OpenRocket Aerospace (#939)
# ---------------------------------------------------------------------------
_DMD_KEY_RX = re.compile(r"^\s*-\s*(add_model|add_weld|add_frame|add_directives|add_collision_filter_group)\s*:")
_GMAT_DECL_RX = re.compile(
    r"^\s*(Create|BeginMissionSequence|Propagate|Maneuver|Target|Optimize|BeginScript|EndScript|Report|Toggle|While|For|If)\b(?:\s+([A-Za-z0-9_]+)(?:\s+([A-Za-z0-9_]+))?)?"
)
_ORK_TAG_RX = re.compile(r"^\s*<(openrocket|rocket|stage|nosecone|bodytube|transition|trapezoidfinset|ellipticalfinset|freeformfinset|innercomponent|parachute|simulation)\b")


def extract_drake_gmat_aerospace_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "dmd"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", "%", "<!--")):
            continue
        if ext == ".dmd":
            m = _DMD_KEY_RX.match(ln)
            if m:
                anchors.append((idx, "config", f"{m.group(1)}_L{idx}", s))
            continue
        if ext == ".ork":
            m = _ORK_TAG_RX.match(ln)
            if m:
                tag = m.group(1)
                anchors.append((idx, "class" if tag in ("openrocket", "rocket", "stage", "simulation") else "config", f"{tag}_L{idx}", s))
            continue
        m_g = _GMAT_DECL_RX.match(ln)
        if m_g:
            kw = m_g.group(1)
            nm = m_g.group(3) or m_g.group(2) or kw
            kind = "class" if kw in ("Create", "BeginMissionSequence") else "function"
            anchors.append((idx, kind, f"{kw.lower()}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "CONTROL", anchors)


# ---------------------------------------------------------------------------
# 4. NCAR WRF WPS Namelists & LANL NJOY Nuclear Data Decks (#940)
# ---------------------------------------------------------------------------
_WPS_NL_RX = re.compile(r"^\s*&([A-Za-z_][A-Za-z0-9_]*)\b")
_NJOY_MOD_RX = re.compile(
    r"^\s*(moder|reconr|broadr|unresr|heatr|thermr|groupr|gaminr|errorr|covr|moded|dtfr|ccccr|matxsr|resxsr|acer|powr|wimsr|plotr|viewr|mixr|purr|leapr|gaspr|stop)\b",
    re.IGNORECASE,
)


def extract_wrf_wps_njoy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "wps"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("!", "#", "--")):
            continue
        m_w = _WPS_NL_RX.match(ln)
        if m_w:
            anchors.append((idx, "config", f"namelist_{_slug(m_w.group(1))}", s))
            continue
        if ext == ".njoy":
            m_n = _NJOY_MOD_RX.match(ln)
            if m_n:
                mod = m_n.group(1).lower()
                anchors.append((idx, "function", f"mod_{mod}", s))
    return _emit_anchored(lines, path, pfx, band or "COMPUTE", anchors)


# ---------------------------------------------------------------------------
# 5. Debian Lintian Checks & Firejail Linux Sandbox Profiles (#941)
# ---------------------------------------------------------------------------
_FJ_DIR_RX = re.compile(
    r"^\s*(include|noblacklist|blacklist|whitelist|nowhitelist|read-only|private-bin|private-etc|private-dev|private-tmp|private|caps\.drop|seccomp|net|protocol|memory-deny-write-execute|dbus-user|dbus-system)\b(.*)$"
)
_LINT_HDR_RX = re.compile(r"^\s*(Tag|Check|Severity|Certainty|Profile|Extends|Enable-Tags|Disable-Tags)\s*:\s*(.+)$")


def extract_lintian_firejail_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "firejail"
    anchors: list[tuple[int, str, str, str]] = []
    last_fj_kw = ""
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if ext == ".lintian":
            m = _LINT_HDR_RX.match(ln)
            if m:
                kw, val = m.group(1), m.group(2)
                if kw in ("Tag", "Check", "Profile"):
                    anchors.append((idx, "class", f"{kw.lower()}_{_slug(val)}", s))
            continue
        m_f = _FJ_DIR_RX.match(ln)
        if m_f:
            kw, rest = m_f.group(1), m_f.group(2).strip()
            if kw != last_fj_kw or kw == "include" or (anchors and idx - anchors[-1][0] >= 10):
                last_fj_kw = kw
                tok = _slug(rest.split()[0]) if rest else kw
                anchors.append((idx, "imports" if kw == "include" else "config", f"{_slug(kw)}_{tok}", s))
    return _emit_anchored(lines, path, pfx, band or "SECURITY", anchors)
