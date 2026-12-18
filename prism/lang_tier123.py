"""Prism Tier-123 polyglot skeleton extractors (597-601 — HISTORIC 600+ UNIVERSAL LANGUAGES MILESTONE!: Linux Packaging & VM Descriptors Arch .srcinfo/.pkginfo/.mtree, Debian .postinst/.prerm/.triggers, VMware/VBox/Kickstart .vmx/.ovf/.vbox/.kickstart/.mock/.rpmlintrc/.xbps/.buildinfo, Music/Synth/ChordPro .chordpro/.sng/.bww/.vital/.vcv/.lv2/.lmms/.xrns/.amxd, Financial EDI/FIX/ISO-20022/GnuCash .edifact/.fix/.mt940/.camt/.pain/.qfx/.qbo/.iif/.gnucash/.kmymoney/.blueprint, GNSS Geodesy & Nautical/Mesh .atx/.tro/.clk/.erp/.bias/.orb/.bsb/.kap/.s57/.exo/.cgns/.med, FreeBASIC/GAWK/WSN/GeneOntology-XGMML .bi/.gawk/.mawk/.wsn/.btm/.arexx/.gpad/.gpi/.xgmml/.gdf/.cytoscape).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_filled as _anchors_to_events,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_filled as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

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
