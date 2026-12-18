"""Prism Tier-128 polyglot skeleton extractors (622-626: Software Supply-Chain SBOM/SARIF/Policy .spdx/.sarif/.cdx/.cyclonedx/.vex/.csaf/.slsa/.intoto/.falco/.semgrep/.gitleaks, JTAG/Boundary-Scan & RF Signal Integrity IEEE-BSDL/SVF/IBIS-AMI/Touchstone .bsdl/.svf/.ami/.s3p/.touchstone/.citi/.mdif/.mcs, Browser Proxy-PAC/UserCSS/Adblock/WebArchive .pac/.wpad/.usercss/.abp/.ublock/.adblock/.har/.warc/.mhtml/.mht/.vcs, TetGen/Triangle FEM Mesh & Encapsulated PostScript .node/.ele/.face/.edge/.neigh/.smf/.ply2/.tri/.tet/.eps, Educational Assessment/MediaWiki/Groff Moodle-GIFT/QTI/TiddlyWiki .gift/.aiken/.qti/.tiddly/.mw/.groff/.nroff).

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
    "extract_spdx_sarif_sbom_sec_skeleton",
    "extract_bsdl_svf_rf_jtag_skeleton",
    "extract_pac_usercss_warc_web_skeleton",
    "extract_tetgen_mesh_eps_geo_skeleton",
    "extract_gift_mediawiki_groff_edu_skeleton",
]

TIER128_SUFFIXES = (
    ".spdx", ".sarif", ".cdx", ".cyclonedx", ".vex", ".csaf", ".slsa", ".intoto", ".falco", ".semgrep", ".gitleaks",
    ".bsdl", ".svf", ".ami", ".s3p", ".touchstone", ".citi", ".mdif", ".mcs",
    ".pac", ".wpad", ".usercss", ".abp", ".ublock", ".adblock", ".har", ".warc", ".mhtml", ".mht", ".vcs",
    ".node", ".ele", ".face", ".edge", ".neigh", ".smf", ".ply2", ".tri", ".tet", ".eps",
    ".gift", ".aiken", ".qti", ".tiddly", ".mw", ".groff", ".nroff",
)


# 1. Supply-Chain SBOM, SARIF & Security Policy (.spdx, .sarif, .cdx, .cyclonedx, .vex, .csaf, .slsa, .falco, .semgrep)
_SBOM_RE = re.compile(
    r"^\s*(?:(SPDXVersion|DocumentName|PackageName|FileName|LicenseID|Relationship):\s*(.+)"
    r"|\"(runs|tool|rules|results|components|vulnerabilities|dependencies|predicateType)\"\s*:"
    r"|-\s*(rule|macro|list|id):\s*(.+))"
)


def extract_spdx_sarif_sbom_sec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _SBOM_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(3) or m.group(5) or m.group(1) or f"L{idx+1}").strip().replace(" ", "_")[:56]
            anchors.append((idx + 1, "class", f"sbom:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "sbom", band=band))


# 2. JTAG Boundary-Scan & RF Signal Integrity (.bsdl, .svf, .ami, .s3p, .touchstone, .citi, .mdif, .mcs)
_JTAG_RE = re.compile(
    r"^\s*(?:(entity|package|attribute|constant|port|generic)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|(FREQUENCY|TRST|ENDIR|ENDDR|STATE|SIR|SDR|RUNTEST|HDR|HIR|TDR|TIR)\b\s*(\S*)"
    r"|\((Reserved_Parameters|Model_Specific|Algorithmic_Model)\b"
    r"|(CITIFILE|NAME|VAR|DATA|BEGIN|VAR_LIST_BEGIN)\b\s*(\S*)"
    r"|#\s*(HZ|KHZ|MHZ|GHZ)\s+([SZYHG])\b)",
    re.I,
)


def extract_bsdl_svf_rf_jtag_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _JTAG_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(3) or m.group(5) or m.group(7) or m.group(6) or m.group(8) or f"L{idx+1}").strip()[:56]
            anchors.append((idx + 1, "class", f"jtag:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "jtagrf", band=band))


# 3. Browser Proxy-PAC, UserCSS, Adblock & Web Archive (.pac, .wpad, .usercss, .abp, .ublock, .adblock, .har, .warc, .mhtml, .vcs)
_WPAC_RE = re.compile(
    r"^\s*(?:function\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\("
    r"|@(?:name|namespace|version|preprocessor|-moz-document)\s+(.+)"
    r"|(WARC/1\.[01]|WARC-Type:\s*\S+|BEGIN:(?:VCALENDAR|VEVENT|VTODO))"
    r"|!\s*(Title|Version|Homepage|Section):\s*(.+)"
    r"|\"(log|entries|pages|creator)\"\s*:)"
)


def extract_pac_usercss_warc_web_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _WPAC_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            if m.group(1):
                nm, kind = m.group(1)[:56], "func"
            else:
                nm = (m.group(2) or m.group(3) or m.group(5) or m.group(6) or f"L{idx+1}").strip().replace(" ", "_")[:56]
                kind = "class"
            anchors.append((idx + 1, kind, f"web:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "webpac", band=band))


# 4. TetGen / Triangle FEM Mesh & Encapsulated PostScript (.node, .ele, .face, .edge, .neigh, .smf, .ply2, .tri, .tet, .eps)
_MESH_RE = re.compile(
    r"^(?:%%(BoundingBox|Title|Creator|EndComments|BeginProlog|EndProlog|BeginSetup|EndSetup|Page|Trailer|EOF)\b(.*)|/([A-Za-z0-9_.-]+)\s*\{|(#\s*Generated by\s+\S+))"
)


def extract_tetgen_mesh_eps_geo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _MESH_RE.match(ln)
        if m and len(anchors) < 110 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(1) or m.group(3) or f"L{idx+1}").strip()[:56]
            anchors.append((idx + 1, "func" if m.group(3) else "const", f"mesh:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "meshgeo", band=band))


# 5. Educational Assessment, MediaWiki & Groff (.gift, .aiken, .qti, .tiddly, .mw, .groff, .nroff)
_EDU_RE = re.compile(
    r"^\s*(?:::([^:]{1,56})::|\$CATEGORY:\s*(.+)|={2,5}\s*([^=]+?)\s*={2,5}\s*$|\.(SH|SS|TH|de|PP|NH)\s+(.+)|<(assessmentItem|assessmentTest|itemBody|responseDeclaration)\b(?:[^>]*\bidentifier=\"([^\"]+)\")?)"
)


def extract_gift_mediawiki_groff_edu_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _EDU_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(1) or m.group(2) or m.group(3) or m.group(5) or m.group(7) or m.group(6) or f"L{idx+1}").strip().replace(" ", "_")[:56]
            anchors.append((idx + 1, "doc", f"edu:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "edudoc", band=band))
