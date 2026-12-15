"""Prism Tier-245 zero-dependency skeleton extractors (#1207-#1211 -> 1,211 Universal Languages, Prism v29.2):
1. Sandia CUBIT/Aprepro FEM Mesh Scripting, Quantum ESPRESSO Projwfc & SMARTS (.aprepro/.cub/.projwfc/.smarts, #1207)
2. OpenSim Biomechanics XML & CHARMM Coordinates (.osimx/.cor, #1208)
3. JS/Polyglot Monorepo & Package Workspace Configs (.lerna/.nx/.turbo/.rush/.pnpm/.snowpack/.dub, #1209)
4. LAMMPS Trajectory Dump, EMBL-Extended & Genomics Dosage Formats (.dump/.emblx/.dosage, #1210)
5. Legacy JS Task Runners & Homebrew/Mamba Environment Specs (.gruntfile/.gulpfile/.jakefile/.brew/.mamba, #1211)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "CUBIT_APREPRO_SMARTS_SUFFIXES",
    "OPENSIM_CHARMM_BIO_SUFFIXES",
    "MONOREPO_WORKSPACE_CFG_SUFFIXES",
    "LAMMPS_DUMP_DOSAGE_SUFFIXES",
    "LEGACY_TASK_BREW_SPEC_SUFFIXES",
    "extract_cubit_aprepro_smarts_skeleton",
    "extract_opensim_charmm_bio_skeleton",
    "extract_monorepo_workspace_cfg_skeleton",
    "extract_lammps_dump_dosage_skeleton",
    "extract_legacy_task_brew_spec_skeleton",
]

CUBIT_APREPRO_SMARTS_SUFFIXES: frozenset[str] = frozenset({
    ".aprepro", ".cub", ".projwfc", ".smarts",
})

OPENSIM_CHARMM_BIO_SUFFIXES: frozenset[str] = frozenset({
    ".osimx", ".cor",
})

MONOREPO_WORKSPACE_CFG_SUFFIXES: frozenset[str] = frozenset({
    ".lerna", ".nx", ".turbo", ".rush", ".pnpm", ".snowpack", ".dub",
})

LAMMPS_DUMP_DOSAGE_SUFFIXES: frozenset[str] = frozenset({
    ".dump", ".emblx", ".dosage",
})

LEGACY_TASK_BREW_SPEC_SUFFIXES: frozenset[str] = frozenset({
    ".gruntfile", ".gulpfile", ".jakefile", ".brew", ".mamba",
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


_CUBIT_RX = re.compile(
    r"^\s*(?:"
    r"#\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*="
    r"|(create|mesh|block|sideset|nodeset|export|webcut|imprint|merge|volume|surface|curve)\s+([A-Za-z0-9_.-]+)"
    r"|(&PROJWFC|&CONTROL|&SYSTEM|&ELECTRONS|&IONS)\b"
    r"|([A-Za-z0-9_.-]+)\s*[:=]\s*(\[[^\]]+\].{0,50})"
    r")",
    re.I,
)


def extract_cubit_aprepro_smarts_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or (st.startswith("#") and not st.startswith("#{")):
            continue
        m = _CUBIT_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "const", _slug(m.group(1), f"var_{idx}")
        elif m.group(2):
            kind, nm = "func", _slug(f"{m.group(2).lower()}_{m.group(3)}", f"cmd_{idx}")
        elif m.group(4):
            kind, nm = "section", _slug(m.group(4)[1:].lower(), f"nml_{idx}")
        else:
            kind, nm = "const", _slug(m.group(5), f"sm_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "cub", anchors, band)


_OPENSIM_RX = re.compile(
    r"^\s*(?:"
    r"<(OpenSimDocument|Model|BodySet|JointSet|ForceSet|ControllerSet|ProbeSet|CoordinateSet|Body|Joint|Muscle|Marker|Controller)\b([^>]{0,90})>"
    r"|(\*\s+[A-Z0-9].{0,70})"
    r"|(\d+\s+EXT\b)"
    r")",
    re.I,
)


def extract_opensim_charmm_bio_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st:
            continue
        m = _OPENSIM_RX.match(line)
        if not m:
            continue
        if m.group(1):
            tag = m.group(1)
            kind = "class" if tag in ("OpenSimDocument", "Model", "Body", "Joint", "Muscle") else "section"
            nm = _slug(f"{tag}_{idx}", tag)
        elif m.group(3):
            kind, nm = "doc", _slug(m.group(3)[:30], f"hdr_{idx}")
        else:
            kind, nm = "const", _slug(m.group(4), f"nat_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "osim", anchors, band)


_MONOREPO_RX = re.compile(
    r"^\s*(?:"
    r"\"(packages|tasks|pipeline|projects|targets|namedInputs|workspaceLayout|version|name|dependencies|subPackages|configurations|mount|plugins)\"\s*:"
    r"|(packages|catalog|catalogs|onlyBuiltDependencies|overrides|name|description|authors|license|dependencies)\s*:"
    r")",
    re.I,
)


def extract_monorepo_workspace_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("#", "//")):
            continue
        m = _MONOREPO_RX.match(line)
        if not m:
            continue
        k = (m.group(1) or m.group(2) or "").lower()
        kind = "const" if k in ("version", "name", "license", "description") else "section"
        _append_anchor(anchors, idx, kind, _slug(f"{k}_{idx}", k), st)
    return _anchors_to_events(lines, path, "mono", anchors, band)


_LAMMPS_DUMP_RX = re.compile(
    r"^\s*(?:"
    r"(ITEM:\s*(?:TIMESTEP|NUMBER\s+OF\s+ATOMS|BOX\s+BOUNDS|ATOMS|ENTRIES|BONDS)\b.{0,60})"
    r"|(ID|AC|DE|KW|OS|OC|FH|FT|SQ)\s{2,}(.{0,70})"
    r"|(SNP|CHR|RSID|MARKER)\s+(?:A1|POS|REF|ALT)\b.{0,60}"
    r")",
    re.I,
)


def extract_lammps_dump_dosage_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        m = _LAMMPS_DUMP_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "section", _slug(m.group(1)[:36], f"item_{idx}")
        elif m.group(2):
            k = m.group(2).upper()
            kind = "const" if k in ("ID", "AC") else "section"
            nm = _slug(f"{k.lower()}_{m.group(3)[:24]}", f"em_{idx}")
        else:
            kind, nm = "section", _slug(f"dosage_hdr_{idx}", f"dos_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "dmp", anchors, band)


_LEGACY_TASK_RX = re.compile(
    r"^\s*(?:"
    r"(?:grunt\.registerTask|gulp\.task|task|desc|namespace|exports\.[A-Za-z0-9_$]+\s*=)\s*\(?\s*['\"]?([A-Za-z0-9_.:-]+)"
    r"|(tap|brew|cask|mas|whalebrew|vscode)\s+['\"]([^'\"]+)['\"]"
    r"|(name|channels|dependencies|prefix)\s*:\s*(.{0,60})"
    r"|(?:async\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\("
    r")",
    re.I,
)


def extract_legacy_task_brew_spec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("#", "//")):
            continue
        m = _LEGACY_TASK_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "func", _slug(m.group(1), f"task_{idx}")
        elif m.group(2):
            kind, nm = "const", _slug(f"{m.group(2)}_{m.group(3)}", f"brw_{idx}")
        elif m.group(4):
            k = m.group(4).lower()
            kind = "const" if k == "name" else "section"
            nm = _slug(f"{k}_{m.group(5)[:24]}", k)
        else:
            kind, nm = "func", _slug(m.group(6), f"fn_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "tsk", anchors, band)
