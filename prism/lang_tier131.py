"""Prism Tier-131 polyglot skeleton extractors (637-641: Dyalog APL Link Source .aplf/.apln/.aplc/.apli/.aplo/.apla, Historic Systems Languages Algol68/BCPL/BLISS/Modula-2/CLU/Sather/Mesa/SETL .a68/.bcpl/.bli/.b32/.r32/.m2/.sather/.clu/.mesa/.setl, idTech4/OGRE3D Materials/Compositors/Overlays & Arma-SQM .mtr/.sndshd/.compositor/.overlay/.fontdef/.sqm/.pu/.program, Modern/Graph/CEP Query DSLs Gel/CypherL/PartiQL/YQL/SQL++/Esper-EPL .gel/.cypherl/.partiql/.yql/.sqlpp/.uql/.oql/.epl, Telecom SDP/Sieve-SIV & Linux Net-Daemon Controls radvd/hostapd/swanctl/vtysh/chrony/keepalived .sdp/.siv/.radvd/.hostapd/.swanctl/.vtysh/.chrony/.keepalived).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    build_from_anchors as _build_from_anchors,
    clean_ident as _clean_ident,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_compact as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_dyalog_apl_link_skeleton",
    "extract_algol68_bcpl_bliss_sys_skeleton",
    "extract_idtech_ogre_material_game_skeleton",
    "extract_gel_partiql_yql_epl_query_skeleton",
    "extract_sdp_siv_netdaemon_ctl_skeleton",
]

TIER131_SUFFIXES = (
    ".aplf", ".apln", ".aplc", ".apli", ".aplo", ".apla",
    ".a68", ".bcpl", ".bli", ".b32", ".r32", ".m2", ".sather", ".clu", ".mesa", ".setl",
    ".mtr", ".sndshd", ".compositor", ".overlay", ".fontdef", ".sqm", ".pu", ".program",
    ".gel", ".cypherl", ".partiql", ".yql", ".sqlpp", ".uql", ".oql", ".epl",
    ".sdp", ".siv", ".radvd", ".hostapd", ".swanctl", ".vtysh", ".chrony", ".keepalived",
)


# 637: Dyalog APL Link Source (.aplf/.apln/.aplc/.apli/.aplo/.apla)
_APL_RE = re.compile(
    r"^\s*(?:"
    r":(?:Namespace|Class|Interface|Property|Section|Access)\s+([A-Za-z_∆⍙][A-Za-z0-9_∆⍙]*)"
    r"|∇\s*(?:[A-Za-z_∆⍙][A-Za-z0-9_∆⍙]*\s*←\s*)?(?:\{[A-Za-z_∆⍙][A-Za-z0-9_∆⍙]*\}\s*)?([A-Za-z_∆⍙][A-Za-z0-9_∆⍙]*)"
    r"|([A-Za-z_∆⍙][A-Za-z0-9_∆⍙]*)\s*←\s*\{"
    r")"
)


def extract_dyalog_apl_link_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith("⍝"):
            continue
        m = _APL_RE.match(ln)
        if m:
            raw = m.group(1) or m.group(2) or m.group(3) or f"L{idx}"
            kind = "class" if st.startswith(":") else "function"
            anchors.append((idx, kind, f"apl:{_clean_ident(raw)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "dyalog_apl", band=band))


# 638: Historic Systems Languages: Algol68, BCPL, BLISS, Modula-2, CLU, Sather, Mesa, SETL (.a68/.bcpl/.bli/.b32/.r32/.m2/.sather/.clu/.mesa/.setl)
_HIST_SYS_RE = re.compile(
    r"^\s*(?:"
    r"(?:PROC|OP|MODE)\s+([A-Za-z_][A-Za-z0-9_ ]{0,40}?)\s*="
    r"|(?:LET|AND)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
    r"|(?:GLOBAL\s+|FORWARD\s+)?(?:ROUTINE|MACRO|MODULE|STRUCTURE)\s+([A-Za-z_$][A-Za-z0-9_$]*)"
    r"|(?:DEFINITION\s+MODULE|IMPLEMENTATION\s+MODULE|MODULE|PROCEDURE|PROGRAM|CLASS|CLUSTER|ITER)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r")",
    re.IGNORECASE,
)


def extract_algol68_bcpl_bliss_sys_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", "!", "//", "--", "(*", "/*")):
            continue
        m = _HIST_SYS_RE.match(ln)
        if m:
            raw = m.group(1) or m.group(2) or m.group(3) or m.group(4) or f"L{idx}"
            kind = "class" if any(k in st.upper() for k in ("MODULE", "MODE", "CLASS", "CLUSTER", "STRUCTURE")) else "function"
            anchors.append((idx, kind, f"sys:{_clean_ident(raw)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "hist_sys", band=band))


# 639: id Tech 4 / OGRE 3D Materials, Compositors, Overlays & Arma SQM (.mtr/.sndshd/.compositor/.overlay/.fontdef/.sqm/.pu/.program)
_GAME_MAT_RE = re.compile(
    r"^\s*(?:"
    r"(?:material|compositor|overlay|container|element|fontdef|vertex_program|fragment_program|geometry_program|system|technique|pass|table|class)\s+[\"']?([A-Za-z0-9_/:.-]+)"
    r"|([A-Za-z0-9_/-]+(?:/[A-Za-z0-9_.-]+)+)\s*(?:\{\s*$|$)"
    r")",
    re.IGNORECASE,
)


def extract_idtech_ogre_material_game_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("//", "/*", "#")):
            continue
        m = _GAME_MAT_RE.match(ln)
        if m:
            raw = m.group(1) or m.group(2) or f"L{idx}"
            if m.group(2) and (" " in st or st.endswith(";")):
                continue
            anchors.append((idx, "class", f"mat:{_clean_ident(raw)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "game_mat", band=band))


# 640: Modern/Graph/CEP Query DSLs (.gel/.cypherl/.partiql/.yql/.sqlpp/.uql/.oql/.epl)
_QUERY_DSL_RE = re.compile(
    r"^\s*(?:"
    r"(?:module|type|abstract\s+type|scalar\s+type|function|constraint|index|alias)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|(?:CREATE\s+(?:SCHEMA|WINDOW|TABLE|VIEW|INDEX|CONTEXT|EXPRESSION|FUNCTION)|@Name\s*\(|SELECT|MATCH|DEFINE\s+ACTION|DEFINE\s+SUBQUERY)\s*[\(\"']?([A-Za-z0-9_$.-]*)"
    r")",
    re.IGNORECASE,
)


def extract_gel_partiql_yql_epl_query_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", "--", "//", "/*")):
            continue
        m = _QUERY_DSL_RE.match(ln)
        if m:
            raw = m.group(1) or m.group(2) or f"L{idx}"
            kind = "class" if st.lower().startswith(("module", "type", "abstract", "scalar", "create")) else "function"
            anchors.append((idx, kind, f"qry:{_clean_ident(raw)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "query_dsl", band=band))


# 641: Telecom SDP, Sieve-SIV & Linux Net-Daemon Controls (.sdp/.siv/.radvd/.hostapd/.swanctl/.vtysh/.chrony/.keepalived)
_NET_CTL_RE = re.compile(
    r"^\s*(?:"
    r"(?:v|o|s|c|m)=([^\n]+)"
    r"|(?:interface|prefix|route|vrrp_instance|vrrp_script|virtual_server|connections|secrets|authorities|pools|router|address-family|route-map|ip\s+prefix-list)\s+([A-Za-z0-9_.:/-]+)"
    r"|(?:require|if|elsif|else|keep|fileinto|redirect|reject|discard)\b([^\n;{]*)"
    r"|(ssid|interface|driver|hw_mode|channel|wpa|server|pool|allow|driftfile)\s*[= ]\s*(\S+)"
    r")",
    re.IGNORECASE,
)


def extract_sdp_siv_netdaemon_ctl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", "!", "//", "/*")):
            continue
        m = _NET_CTL_RE.match(ln)
        if m:
            if m.group(1):
                label, kind = f"sdp:{st[0]}_{_clean_ident(m.group(1).split()[0])}", "const"
            elif m.group(2):
                label, kind = f"net:{_clean_ident(m.group(2))}", "class"
            elif m.group(3) is not None and not m.group(4):
                label, kind = f"siv:{_clean_ident(st.split()[0])}", "function"
            else:
                label, kind = f"ctl:{_clean_ident(m.group(4) or f'L{idx}')}", "const"
            anchors.append((idx, kind, label, st))
    return tuple(_build_from_anchors(lines, path, anchors, "net_ctl", band=band))
