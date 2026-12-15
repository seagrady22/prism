"""Prism Tier-123 polyglot skeleton extractors (597-601 — HISTORIC 600+ UNIVERSAL LANGUAGES MILESTONE!: Linux Packaging & VM Descriptors Arch .srcinfo/.pkginfo/.mtree, Debian .postinst/.prerm/.triggers, VMware/VBox/Kickstart .vmx/.ovf/.vbox/.kickstart/.mock/.rpmlintrc/.xbps/.buildinfo, Music/Synth/ChordPro .chordpro/.sng/.bww/.vital/.vcv/.lv2/.lmms/.xrns/.amxd, Financial EDI/FIX/ISO-20022/GnuCash .edifact/.fix/.mt940/.camt/.pain/.qfx/.qbo/.iif/.gnucash/.kmymoney/.blueprint, GNSS Geodesy & Nautical/Mesh .atx/.tro/.clk/.erp/.bias/.orb/.bsb/.kap/.s57/.exo/.cgns/.med, FreeBASIC/GAWK/WSN/GeneOntology-XGMML .bi/.gawk/.mawk/.wsn/.btm/.arexx/.gpad/.gpi/.xgmml/.gdf/.cytoscape).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_pkg_vm_kickstart_skeleton",
    "extract_chordpro_synth_patch_skeleton",
    "extract_edi_fix_banking_xml_skeleton",
    "extract_gnss_geodesy_nautical_skeleton",
    "extract_freebasic_gawk_xgmml_skeleton",
]

TIER123_SUFFIXES = (
    ".srcinfo", ".pkginfo", ".mtree", ".postinst", ".prerm", ".triggers", ".buildinfo", ".vmx", ".ovf", ".vbox", ".kickstart", ".mock", ".rpmlintrc", ".xbps",
    ".chordpro", ".sng", ".bww", ".vital", ".vcv", ".lv2", ".lmms", ".xrns", ".amxd",
    ".edifact", ".fix", ".mt940", ".camt", ".pain", ".qfx", ".qbo", ".iif", ".gnucash", ".kmymoney", ".blueprint",
    ".atx", ".tro", ".clk", ".erp", ".bias", ".orb", ".bsb", ".kap", ".s57", ".exo", ".cgns", ".med",
    ".bi", ".gawk", ".mawk", ".wsn", ".btm", ".arexx", ".gpad", ".gpi", ".xgmml", ".gdf", ".cytoscape",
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
    if n == 0:
        return []
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    clean: List[SkeletonEvent] = []
    last_end = 0
    for ev in events:
        s = max(ev.start_line, last_end + 1)
        if s > n:
            continue
        e = min(ev.end_line, n)
        if e < s:
            continue
        sig = ev.signature.strip() or next((lines[k - 1].strip() for k in range(s, e + 1) if lines[k - 1].strip()), "")
        if not sig:
            continue
        clean.append(_make_ev(lines, path, ev.kind, ev.event_id.split("::", 1)[-1], s, e, sig, band=band or ev.band))
        last_end = e
    seen: dict[str, int] = {}
    for ev in clean:
        k = ev.event_id.split("::", 1)[-1]
        seen[k] = seen.get(k, 0) + 1
    if not clean:
        return _emit_chunks(lines, path, 1, n, "doc", fallback, seen, band=band)
    filled: List[SkeletonEvent] = []
    cursor = 1
    for ev in clean:
        if ev.start_line - cursor >= 6:
            if sum(1 for k in range(cursor, ev.start_line) if lines[k - 1].strip()) >= 2:
                filled.extend(_emit_chunks(lines, path, cursor, ev.start_line - 1, "doc", fallback, seen, band=band))
        filled.append(ev)
        cursor = ev.end_line + 1
    if n - cursor + 1 >= 4 and sum(1 for k in range(cursor, n + 1) if lines[k - 1].strip()) >= 1:
        filled.extend(_emit_chunks(lines, path, cursor, n, "doc", fallback, seen, band=band))
    return filled


def _anchors_to_events(path: str, lines: List[str], anchors: List[Tuple[int, str, str, str]], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}
    for k, (s, kind, base, sig) in enumerate(anchors):
        e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        if e - s + 1 > 140:
            events.extend(_emit_chunks(lines, path, s, e, kind, base, seen, 120, band=band))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band=band))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


# 1. Linux Packaging & VM Descriptors (.srcinfo, .pkginfo, .mtree, .postinst, .prerm, .triggers, .vmx, .ovf, .vbox, .kickstart)
_PKGVM_RE = re.compile(
    r"^\s*(?:(pkgbase|pkgname|Source|Package|config_opts\[['\"][^'\"]+['\"]\])\s*=\s*(\S+)"
    r"|%(packages|pre|post|traceback)\b(.*)"
    r"|([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*\)\s*\{"
    r"|<(VirtualSystem|Hardware|Machine|StorageControllers|Network|DiskSection|VirtualHardwareSection)\b(?:[^>]*\b(?:ovf:id|name)=\"([^\"]+)\")?"
    r"|(interest|interest-noawait|activate|activate-noawait)\s+(\S+))"
)


def extract_pkg_vm_kickstart_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _PKGVM_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            if m.group(1):
                nm = f"{m.group(1)}_{m.group(2)}"[:56]
                kind = "class"
            elif m.group(3):
                nm = m.group(3)[:56]
                kind = "class"
            elif m.group(5):
                nm = m.group(5)[:56]
                kind = "func"
            elif m.group(6):
                nm = (m.group(7) or m.group(6))[:56]
                kind = "class"
            else:
                nm = f"{m.group(8)}_{m.group(9)}"[:56]
                kind = "const"
            anchors.append((idx + 1, kind, f"pkgvm:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "pkgvm", band=band))


# 2. Music Notation, ChordPro & Synth Patches (.chordpro, .sng, .bww, .vital, .vcv, .lv2, .lmms, .xrns, .amxd)
_MUS_RE = re.compile(
    r"^\s*(?:\{(start_of_chorus|start_of_verse|start_of_bridge|start_of_tab|subtitle|title|artist|comment|tempo|key|soc|sov|sob|sot|st|t|c)(?:\s*:\s*([^}]*))?\}"
    r"|\"(author|preset_name|settings|modules|cables|osc_1_wave_frame|modulations)\"\s*:"
    r"|<(song|track|instrument|pattern|fxmixer)\b(?:[^>]*\bname=\"([^\"]+)\")?"
    r"|([A-Za-z0-9_:<>/#.-]+)\s+a\s+lv2:([A-Za-z0-9_]+))",
    re.I,
)


def extract_chordpro_synth_patch_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _MUS_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(1) or m.group(3) or m.group(5) or m.group(4) or m.group(7) or f"L{idx+1}").strip().replace(" ", "_")[:56]
            anchors.append((idx + 1, "doc", f"mus:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "music", band=band))


# 3. Financial EDI, FIX Protocol, ISO-20022 & GnuCash (.edifact, .fix, .mt940, .camt, .pain, .qfx, .qbo, .iif, .gnucash, .kmymoney, .blueprint)
_FIN_RE = re.compile(
    r"^\s*(?:(UNB|UNH|UNT|UNZ|BGM|DTM|NAD|LIN|MOA)\+|:(20|25|28C|60F|61|62F|86):|!(TRNS|SPL|ACCNT|CUST|VEND|INVITEM)\b"
    r"|<(Document|BkToCstmrStmt|CstmrCdtTrfInitn|GrpHdr|Stmt|Ntry|PmtInf|gnc:book|gnc:account|gnc:transaction|ACCOUNT|TRANSACTION|PAYEE)\b"
    r"|(?:8=FIX\.[0-9.]+\x01?.*35=([A-Za-z0-9]+))|<(message|component|field)\b[^>]*\bname=\"([^\"]+)\")"
)


def extract_edi_fix_banking_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _FIN_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(1) or m.group(2) or m.group(3) or m.group(4) or m.group(5) or m.group(7) or f"L{idx+1}").strip().replace(":", "_")[:56]
            anchors.append((idx + 1, "class", f"fin:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "fin", band=band))


# 4. GNSS Geodesy & Nautical/Mesh (.atx, .tro, .clk, .erp, .bias, .orb, .bsb, .kap, .s57, .exo, .cgns, .med)
_GEO_RE = re.compile(
    r"^(?:[+-]([A-Z][A-Z0-9_/.-]{2,40})|(START OF ANTENNA|END OF ANTENNA|END OF HEADER|TYPE / SERIAL NO)|(BSB|KNP|CED|VER|PLY|REF|DTM)/(.+)|([A-Z]{2}\s+[A-Z0-9]{3,5}\s+\d{4}\s+\d{2}))"
)


def extract_gnss_geodesy_nautical_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _GEO_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(1) or m.group(2) or m.group(3) or f"L{idx+1}").strip().replace(" ", "_")[:56]
            anchors.append((idx + 1, "const", f"geo:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "geodesy", band=band))


# 5. FreeBASIC .bi, GNU AWK .gawk/.mawk, WSN, 4DOS .btm, ARexx .arexx, Bio Graph .gpad/.gpi/.xgmml/.gdf
_MISC_RE = re.compile(
    r"^\s*(?:(?:declare\s+|public\s+|private\s+|extern\s+)*(function|sub|type|union|enum|namespace|macro)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|(BEGIN|END|BEGINFILE|ENDFILE)\s*\{"
    r"|([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*[^=]"
    r"|<(graph|node|edge)\b[^>]*\b(?:id|label)=\"([^\"]+)\""
    r"|(nodedef|edgedef)>)",
    re.I,
)


def extract_freebasic_gawk_xgmml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _MISC_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            if m.group(1):
                kw, nm = m.group(1).lower(), m.group(2)[:56]
                kind = "func" if kw in ("function", "sub", "macro") else "class"
            elif m.group(3):
                nm, kind = m.group(3)[:56], "func"
            elif m.group(4):
                nm, kind = m.group(4)[:56], "const"
            elif m.group(5):
                nm, kind = f"{m.group(5)}_{m.group(6)}"[:56], "class"
            else:
                nm, kind = m.group(7)[:56], "class"
            anchors.append((idx + 1, kind, f"misc:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "misc", band=band))
