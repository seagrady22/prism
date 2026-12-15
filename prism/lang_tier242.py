"""Prism Tier-242 zero-dependency skeleton extractors (#1192-#1196 -> 1,196 Universal Languages, Prism v28.9):
1. Velociraptor VQL & Forensics/Query DSLs (.vql/.jql/.zql/.nql/.luc/.cvss, #1192)
2. idTech4 / Doom 3 Decl & Classic Adventure Scripts (.decl/.scumm/.agi, #1193)
3. BeamNG JBeam Vehicle Physics & Aviation Flight Plans (.jbeam/.fac/.flt/.pln, #1194)
4. Knitout, FOLD Origami & Seamly2D Parametric Craft Pattern DSLs (.knitout/.fold/.val/.vit/.sm2d/.smis/.oripa, #1195)
5. Crossword, Sokoban & Board Game Notation DSLs (.xd/.ipuz/.jpz/.slc/.sok/.psn/.xgid, #1196)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "VQL_FORENSICS_QUERY_SUFFIXES",
    "IDTECH_DECL_ADVENTURE_SUFFIXES",
    "JBEAM_SIM_FLIGHT_SUFFIXES",
    "CRAFT_KNIT_PATTERN_SUFFIXES",
    "PUZZLE_BOARD_NOTATION_SUFFIXES",
    "extract_vql_forensics_query_skeleton",
    "extract_idtech_decl_adventure_skeleton",
    "extract_jbeam_sim_flight_skeleton",
    "extract_craft_knit_pattern_skeleton",
    "extract_puzzle_board_notation_skeleton",
]

VQL_FORENSICS_QUERY_SUFFIXES: frozenset[str] = frozenset({
    ".vql", ".jql", ".zql", ".nql", ".luc", ".cvss",
})

IDTECH_DECL_ADVENTURE_SUFFIXES: frozenset[str] = frozenset({
    ".decl", ".scumm", ".agi",
})

JBEAM_SIM_FLIGHT_SUFFIXES: frozenset[str] = frozenset({
    ".jbeam", ".fac", ".flt", ".pln",
})

CRAFT_KNIT_PATTERN_SUFFIXES: frozenset[str] = frozenset({
    ".knitout", ".fold", ".val", ".vit", ".sm2d", ".smis", ".oripa",
})

PUZZLE_BOARD_NOTATION_SUFFIXES: frozenset[str] = frozenset({
    ".xd", ".ipuz", ".jpz", ".slc", ".sok", ".psn", ".xgid",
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


_VQL_RX = re.compile(
    r"^\s*(?:"
    r"(LET|SELECT|EXPLAIN|CREATE|DEFINE|FUNCTION|PIPELINE|QUERY|MACRO)\b\s*([A-Za-z0-9_.*-]+)?"
    r"|(name|description|author|type|precondition|parameters|sources|export|impersonation)\s*:\s*(.{0,70})"
    r"|(CVSS:\d\.\d/[A-Za-z0-9:/._-]+)"
    r"|(FROM|WHERE|GROUP\s+BY|ORDER\s+BY)\b\s+([A-Za-z0-9_./()-]+)"
    r")",
    re.I,
)


def extract_vql_forensics_query_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("//", "--", "#")):
            continue
        m = _VQL_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).upper()
            kind = "func" if kw in ("FUNCTION", "MACRO", "PIPELINE") else "block"
            nm = _slug(f"{kw.lower()}_{m.group(2) or idx}", f"q{idx}")
        elif m.group(3):
            k = m.group(3).lower()
            kind = "const" if k in ("name", "author", "type") else "section"
            nm = _slug(f"{k}_{m.group(4)[:30]}", k)
        elif m.group(5):
            kind = "const"
            nm = _slug(m.group(5)[:32], f"cvss_{idx}")
        else:
            kind = "block"
            nm = _slug(f"{m.group(6).lower()}_{m.group(7)}", f"clause_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "vql", anchors, band)


_DECL_RX = re.compile(
    r"^\s*(?:"
    r"(entityDef|material|particle|sound|model|fx|articulatedFigure|table|skin|def|mapDef|weapon|projectile|export|gui|pda|email|video|audio|mtr)\s+([\"']?[\w./:-]+[\"']?)"
    r"|(room|script|object|verb|cutscene|actor|costume|class|local|define|include)\s+([A-Za-z_][\w.-]*)"
    r"|(#include|#define)\s+([<\"']?[\w./-]+)"
    r")",
    re.I,
)


def extract_idtech_decl_adventure_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("//", "/*")):
            continue
        m = _DECL_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).lower()
            kind = "class" if kw in ("entitydef", "material", "model", "mapdef", "articulatedfigure") else "section"
            nm = _slug(f"{kw}_{m.group(2)}", f"decl_{idx}")
        elif m.group(3):
            kw = m.group(3).lower()
            kind = "func" if kw in ("script", "verb", "cutscene") else "class"
            nm = _slug(f"{kw}_{m.group(4)}", f"adv_{idx}")
        else:
            kind = "imports" if m.group(5).lower() == "#include" else "const"
            nm = _slug(m.group(6), f"pp_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "decl", anchors, band)


_JBEAM_RX = re.compile(
    r"^\s*(?:"
    r"\"(information|slotType|slots|slots2|refNodes|cameraExternal|cameraChase|nodes|beams|triangles|quads|hydros|torsionbars|slidenodes|flexbodies|props|powertrain|mainEngine|transmission|differential|variables|controller|glowMap|sounds|triggers|camerasInternal)\"\s*:"
    r"|\"([A-Za-z_][A-Za-z0-9_.-]{1,60})\"\s*:\s*\{"
    r"|(FACADE|RING|ROOF|WALL|SHADER_ROOF|SHADER_WALL|TEXTURE|FLOOR|SEGMENT|MESH|\[[A-Za-z0-9_.\s-]{1,50}\])\b(.*)"
    r"|<(\s*(?:FlightPlan|SimBase\.Document|ATCWaypoint|DepartureID|DestinationID|FlightPlan\.FlightPlan)\b[^>]*)>"
    r")",
    re.I,
)


def extract_jbeam_sim_flight_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("//", "#", ";")):
            continue
        m = _JBEAM_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "section", _slug(m.group(1), f"sec_{idx}")
        elif m.group(2):
            kind, nm = "class", _slug(m.group(2), f"part_{idx}")
        elif m.group(3):
            kind, nm = "section", _slug(m.group(3), f"fac_{idx}")
        else:
            kind, nm = "block", _slug(m.group(5).split()[0], f"fp_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "jbeam", anchors, band)


_CRAFT_RX = re.compile(
    r"^\s*(?:"
    r"(;!knitout-\d+|;;[A-Za-z0-9_-]+:\s*.{0,70})"
    r"|(in|inhook|out|outhook|releasehook|rack|x-stitch-number|x-speed-number|x-roller-advance|x-presser-mode|pause)\b\s*([A-Za-z0-9_.+-]*)"
    r"|\"(file_spec|file_creator|file_title|file_classes|frame_title|frame_classes|vertices_coords|edges_vertices|edges_assignment|edges_foldAngle|faces_vertices|file_frames)\"\s*:"
    r"|<(pattern|draw|calculation|modeling|details|detail|measurements|body-measurements|m|point|line|spline|arc|operation|piece)\b([^>]{0,90})>"
    r")",
    re.I,
)


def extract_craft_knit_pattern_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("//", "#")):
            continue
        m = _CRAFT_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "const", _slug(m.group(1)[:36], f"kmeta_{idx}")
        elif m.group(2):
            kind, nm = "func", _slug(f"{m.group(2)}_{m.group(3) or idx}", f"knit_{idx}")
        elif m.group(4):
            kind, nm = "section", _slug(m.group(4), f"fold_{idx}")
        else:
            tag = m.group(5).lower()
            kind = "class" if tag in ("pattern", "draw", "piece", "detail") else "section"
            nm = _slug(f"{tag}_{idx}", tag)
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "craft", anchors, band)


_PUZZLE_RX = re.compile(
    r"^\s*(?:"
    r"(Title|Author|Editor|Copyright|Date|Rebus|Notes|Across|Down|Grid|Clues|Level|Collection|Event|Site|Round|Sente|Gote|Result|Black|White)\s*:\s*(.{0,70})"
    r"|;\s*(Level\s+\d+|Title:.*|Author:.*)"
    r"|\"(version|kind|title|author|dimensions|puzzle|solution|clues)\"\s*:"
    r"|<(crossword-compiler|rectangular-puzzle|metadata|crossword|grid|clues|LevelCollection|Level)\b([^>]{0,80})>"
    r"|(XGID=[A-Za-z0-9:-]+)"
    r")",
    re.I,
)


def extract_puzzle_board_notation_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("#", "//")):
            continue
        m = _PUZZLE_RX.match(line)
        if not m:
            continue
        if m.group(1):
            k = m.group(1).lower()
            kind = "const" if k in ("title", "author", "editor", "date", "event", "result") else "section"
            nm = _slug(f"{k}_{m.group(2)[:28]}", k)
        elif m.group(3):
            kind, nm = "section", _slug(m.group(3)[:36], f"lvl_{idx}")
        elif m.group(4):
            kind, nm = "section", _slug(m.group(4), f"ipuz_{idx}")
        elif m.group(5):
            kind, nm = "class", _slug(f"{m.group(5)}_{idx}", m.group(5))
        else:
            kind, nm = "const", _slug(m.group(7)[:32], f"xgid_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "puz", anchors, band)
