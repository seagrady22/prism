"""Prism Tier-140 polyglot skeleton extractors (682-686: UEFI TianoCore EDK2 Firmware & Linker .dec/.fdf/.vfr/.uni/.edk2/.ldscript/.xcl, Computer Algebra Systems GAP/Maple/Magma/PARI/Singular/Reduce .gi/.mpl/.magma/.pari/.reduce/.sing/.spyx/.nb, Cartography & GIS OverpassQL/CartoCSS/osm2pgsql .overpassql/.carto/.style/.qml2/.mxs, Array/Stack/Esoteric Uiua/LOLCODE/Forth-FRT/Befunge .uiua/.lol/.lci/.b93/.b98/.frt/.cat/.chef, Lazarus/Oberon/FreePascal .lpi/.oberon/.pas2/.ada2/.adb2/.ads2).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_uefi_edk2_firmware_vfr_skeleton",
    "extract_cas_gap_maple_singular_skeleton",
    "extract_gis_overpass_carto_style_skeleton",
    "extract_uiua_lolcode_forth_esolang_skeleton",
    "extract_lazarus_oberon_pascal_lpi_skeleton",
]

TIER140_SUFFIXES = (
    ".dec", ".fdf", ".vfr", ".uni", ".edk2", ".ldscript", ".xcl",
    ".gi", ".mpl", ".magma", ".pari", ".reduce", ".sing", ".spyx", ".nb",
    ".overpassql", ".carto", ".style", ".qml2", ".mxs",
    ".uiua", ".lol", ".lci", ".b93", ".b98", ".frt", ".cat", ".chef",
    ".lpi", ".oberon", ".pas2", ".ada2", ".adb2", ".ads2",
)


def _make_ev(lines: List[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None = None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    eff_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, eff_band, sig_clean)


def _dedup_id(base: str, seen: dict[str, int]) -> str:
    n = seen.get(base, 0) + 1
    seen[base] = n
    return base if n == 1 else f"{base}#{n}"


def _emit_chunks(lines: List[str], path: str, s: int, e: int, kind: str, prefix: str, seen: dict[str, int], max_chunk: int = 120, band: str | None = None) -> List[SkeletonEvent]:
    out: List[SkeletonEvent] = []
    cur = s
    while cur <= e:
        end = min(e, cur + max_chunk - 1)
        cs, ce = cur, end
        while cs <= ce and not lines[cs - 1].strip():
            cs += 1
        while ce >= cs and not lines[ce - 1].strip():
            ce -= 1
        if cs <= ce:
            out.append(_make_ev(lines, path, kind, _dedup_id(f"{prefix}:L{cs}", seen), cs, ce, lines[cs - 1].strip(), band=band))
        cur = end + 1
    return out


def _finalize_disjoint(path: str, lines: List[str], events: List[SkeletonEvent], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    if not n:
        return []
    seen: dict[str, int] = {}
    if not events:
        return _emit_chunks(lines, path, 1, n, "module", fallback, seen, band=band)
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    out: List[SkeletonEvent] = []
    prev_end = 0
    for ev in events:
        s = max(ev.start_line, prev_end + 1)
        e = min(ev.end_line, n)
        if s > e:
            continue
        if s > prev_end + 1:
            out.extend(_emit_chunks(lines, path, prev_end + 1, s - 1, "const", f"{fallback}_gap", seen))
        if s != ev.start_line or e != ev.end_line:
            ev = _make_ev(lines, path, ev.kind, ev.event_id, s, e, ev.signature)
        out.append(ev)
        prev_end = e
    if prev_end < n:
        out.extend(_emit_chunks(lines, path, prev_end + 1, n, "const", f"{fallback}_tail", seen))
    return out


def _clean_ident(raw: str, default: str = "item") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw.strip()).strip("_")
    return cleaned[:56] if cleaned else default


def _build_from_anchors(
    lines: List[str],
    path: str,
    anchors: List[Tuple[int, str, str, str]],
    fallback: str,
    max_chunk: int = 120,
    band: str | None = None,
) -> List[SkeletonEvent]:
    n = len(lines)
    if not anchors:
        return _finalize_disjoint(path, lines, [], fallback, band=band)
    seen: dict[str, int] = {}
    events: List[SkeletonEvent] = []
    for idx, (ln, kind, label, sig) in enumerate(anchors):
        end = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        while end > ln and not lines[end - 1].strip():
            end -= 1
        if end - ln + 1 <= max_chunk:
            events.append(_make_ev(lines, path, kind, _dedup_id(label, seen), ln, end, sig, band=band))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(label, seen), ln, ln + max_chunk - 1, sig, band=band))
            events.extend(_emit_chunks(lines, path, ln + max_chunk, end, "const", f"{label}_cont", seen, max_chunk, band=band))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


def _apply_band(events: List[SkeletonEvent], band: str | None) -> tuple[SkeletonEvent, ...]:
    if not band:
        return tuple(events)
    return tuple(ev for ev in events if ev.band == band)


# 682: UEFI TianoCore EDK2 Firmware & Linker (.dec/.fdf/.vfr/.uni/.edk2/.ldscript/.xcl)
_EDK2_RE = re.compile(
    r"^\s*(?:"
    r"\[([A-Za-z0-9_.*,-]+)\]\s*$"
    r"|(formset|form|efivarstore|varstore|namevaluevarstore|oneof|checkbox|numeric|string|goto)\b([^\n]*)"
    r"|#(langdef|string|include)\s+([^\s]+)"
    r"|(MEMORY|SECTIONS|ENTRY|PHDRS|OUTPUT_FORMAT|OUTPUT_ARCH)\b([^\n]*)"
    r"|(INF|FILE|APRIORI)\s+([^\s{]+)"
    r")",
    re.IGNORECASE,
)


def extract_uefi_edk2_firmware_vfr_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    last_str = -100
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("//") or st.startswith("/*") or (st.startswith("#") and not re.match(r"^#(?:langdef|string|include)\b", st, re.I)):
            continue
        m = _EDK2_RE.match(line)
        if not m:
            continue
        if m.group(1):
            anchors.append((idx, "class", f"edk2:{_clean_ident(m.group(1))}"[:56], st))
        elif m.group(2):
            kw = m.group(2).lower()
            rest = m.group(3) or ""
            nm_m = re.search(r"\b(?:name|formid)\s*=\s*([A-Za-z0-9_]+)", rest, re.I)
            nm = _clean_ident(nm_m.group(1) if nm_m else f"L{idx}")
            anchors.append((idx, "class" if kw in ("formset", "form", "efivarstore", "varstore") else "def", f"vfr:{kw}_{nm}"[:56], st))
        elif m.group(4):
            kw = m.group(4).lower()
            if kw == "string" and idx - last_str < 15:
                continue
            if kw == "string":
                last_str = idx
            kind = "import" if kw == "include" else "const"
            anchors.append((idx, kind, f"uni:{kw}_{_clean_ident(m.group(5))}"[:56], st))
        elif m.group(6):
            anchors.append((idx, "class", f"ld:{m.group(6).upper()}"[:56], st))
        elif m.group(8):
            if anchors and anchors[-1][2].startswith(f"fdf:{m.group(8).lower()}") and idx - anchors[-1][0] < 12:
                continue
            anchors.append((idx, "def", f"fdf:{m.group(8).lower()}_{_clean_ident(m.group(9))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "uefi_edk2"), band)


# 683: Computer Algebra Systems GAP/Maple/Magma/PARI/Singular (.gi/.mpl/.magma/.pari/.reduce/.sing/.spyx/.nb)
_CAS_RE = re.compile(
    r"^\s*(?:"
    r"(InstallMethod|InstallImmediateMethod|InstallTrueMethod|InstallGlobalFunction|InstallOtherMethod|InstallValue|BindGlobal|DeclareOperation|DeclareAttribute|DeclareProperty|DeclareCategory|DeclareRepresentation)\s*\(\s*([A-Za-z0-9_]+)"
    r"|([A-Za-z_][A-Za-z0-9_]*)\s*:=\s*(proc|module)\s*\("
    r"|(proc|procedure|function|intrinsic)\s+([A-Za-z_][A-Za-z0-9_']*)"
    r"|(LIB|read|load|with)\s*\(?[\"']?([^\"');\s]+)"
    r"|Cell\[\s*\"([^\"]{2,56})\"\s*,\s*\"(Title|Section|Subsection|Subsubsection)\""
    r")"
)


def extract_cas_gap_maple_singular_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("#") or st.startswith("//") or st.startswith("%"):
            continue
        m = _CAS_RE.match(line)
        if not m:
            continue
        if m.group(1):
            op = m.group(1)
            nm = _clean_ident(m.group(2))
            kind = "class" if op.startswith("Declare") else "def"
            anchors.append((idx, kind, f"gap:{nm}"[:56], st))
        elif m.group(3):
            anchors.append((idx, "class" if m.group(4) == "module" else "def", f"mpl:{_clean_ident(m.group(3))}"[:56], st))
        elif m.group(5):
            anchors.append((idx, "def", f"cas:{_clean_ident(m.group(6))}"[:56], st))
        elif m.group(7):
            anchors.append((idx, "import", f"inc:{_clean_ident(m.group(8))}"[:56], st))
        elif m.group(9):
            anchors.append((idx, "class", f"nb:{_clean_ident(m.group(9))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "cas_algebra"), band)


# 684: Cartography & GIS OverpassQL/CartoCSS/osm2pgsql (.overpassql/.carto/.style/.qml2/.mxs)
_GIS_RE = re.compile(
    r"^\s*(?:"
    r"(\[(?:out|timeout|bbox|date|maxsize)\s*:[^\]]+\])"
    r"|(node|way|rel|relation|nwr|area|out)\b([^\n;]*)"
    r"|(@[A-Za-z_][A-Za-z0-9_-]*)\s*:"
    r"|([#.][A-Za-z_][A-Za-z0-9_-]*)\s*(?:\[[^\]]*\])?\s*\{"
    r"|(node,way|node|way)\s+([A-Za-z0-9_:*.-]+)\s+(text|int4|real|linear|polygon)"
    r")"
)


def extract_gis_overpass_carto_style_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    last_style = -100
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("//") or st.startswith("# ") or st.startswith("/*"):
            continue
        m = _GIS_RE.match(line)
        if not m:
            continue
        if m.group(1):
            anchors.append((idx, "const", f"oql:hdr_L{idx}", st))
        elif m.group(2):
            if anchors and idx - anchors[-1][0] < 6 and m.group(2) != "out":
                continue
            anchors.append((idx, "def", f"oql:{m.group(2)}_L{idx}"[:56], st))
        elif m.group(4):
            if anchors and anchors[-1][2].startswith("carto:var_") and idx - anchors[-1][0] < 10:
                continue
            anchors.append((idx, "const", f"carto:var_{_clean_ident(m.group(4))}"[:56], st))
        elif m.group(5):
            anchors.append((idx, "class", f"carto:{_clean_ident(m.group(5))}"[:56], st))
        elif m.group(6):
            if idx - last_style >= 15:
                last_style = idx
                anchors.append((idx, "const", f"osm:{_clean_ident(m.group(7))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "gis_carto"), band)


# 685: Array/Stack/Esoteric Uiua/LOLCODE/Forth-FRT (.uiua/.lol/.lci/.b93/.b98/.frt/.cat/.chef)
_ESO_RE = re.compile(
    r"^\s*(?:"
    r"([A-Za-z_][A-Za-z0-9_!?]*)\s*←"
    r"|┌─╴([A-Za-z_][A-Za-z0-9_]*)"
    r"|~\s*\"([^\"]+)\""
    r"|(HAI|KTHXBYE|HOW IZ I|IF U SAY SO|I HAS A|CAN HAS)\s*([^\n]*)"
    r"|:\s+([^\s]+)"
    r"|(VARIABLE|CONSTANT|CREATE|VALUE|DEFER)\s+([^\s]+)"
    r")"
)


def extract_uiua_lolcode_forth_esolang_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("#") or st.startswith("\\ ") or st.startswith("BTW "):
            continue
        m = _ESO_RE.match(line)
        if not m:
            continue
        if m.group(1):
            anchors.append((idx, "def", f"uiua:{_clean_ident(m.group(1))}"[:56], st))
        elif m.group(2):
            anchors.append((idx, "class", f"uiua_mod:{_clean_ident(m.group(2))}"[:56], st))
        elif m.group(3):
            anchors.append((idx, "import", f"uiua_imp:{_clean_ident(m.group(3))}"[:56], st))
        elif m.group(4):
            kw = _clean_ident(m.group(4).lower())
            nm = _clean_ident((m.group(5) or "").split()[0], kw) if (m.group(5) or "").strip() else kw
            kind = "import" if "can_has" in kw else ("def" if "how_iz_i" in kw else "const")
            anchors.append((idx, kind, f"lol:{kw}_{nm}"[:56], st))
        elif m.group(6):
            anchors.append((idx, "def", f"frt:{_clean_ident(m.group(6))}"[:56], st))
        elif m.group(7):
            anchors.append((idx, "const", f"frt:{_clean_ident(m.group(8))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "stack_esolang"), band)


# 686: Lazarus/Oberon/FreePascal (.lpi/.oberon/.pas2/.ada2/.adb2/.ads2)
_LPI_XML_RE = re.compile(
    r"^\s*<(CONFIG|ProjectOptions|General|BuildModes|Item|RequiredPackages|Units|Unit\d*|CompilerOptions|SearchPaths|Linking|Debugging)\b([^>]*?)(?:/?>|$)",
    re.IGNORECASE,
)
_LPI_ATTR_RE = re.compile(r"""\b(?:Name|Value)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_OBERON_RE = re.compile(
    r"^\s*(?:"
    r"(MODULE|DEFINITION|PROGRAM|UNIT|PACKAGE(?:\s+BODY)?)\s+([A-Za-z_][A-Za-z0-9_.]*)"
    r"|(PROCEDURE|FUNCTION|TYPE|CONST|VAR|IMPORT)\s+([A-Za-z_][A-Za-z0-9_*]*)"
    r")",
    re.IGNORECASE,
)


def extract_lazarus_oberon_pascal_lpi_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("(*") or st.startswith("<!--") or st.startswith("//"):
            continue
        m = _LPI_XML_RE.match(line)
        if m:
            tag = m.group(1)
            am = _LPI_ATTR_RE.search(m.group(2) or "")
            ident = _clean_ident(am.group(1), tag) if am else tag
            kind = "class" if tag.lower() in ("config", "projectoptions", "buildmodes", "units", "compileroptions") else "def"
            anchors.append((idx, kind, f"lpi:{tag.lower()}_{ident}"[:56], st))
            continue
        m = _OBERON_RE.match(line)
        if m:
            if m.group(1):
                anchors.append((idx, "class", f"ob:{_clean_ident(m.group(2))}"[:56], st))
            else:
                kw = m.group(3).upper()
                kind = "import" if kw == "IMPORT" else ("def" if kw in ("PROCEDURE", "FUNCTION") else "const")
                anchors.append((idx, kind, f"ob:{_clean_ident(m.group(4))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "pascal_lpi"), band)


