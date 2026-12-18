"""Prism Tier-113 polyglot skeleton extractors (547-551 — 550+ UNIVERSAL LANGUAGES!: Systems Biology SBML/CellML/OBO .sbml/.cellml/.sedml/.obo/.gaf/.mzml/.cdxml, PBRT/Radiance/USD Raytracing .pbrt/.rad/.mi/.usd, Signal-Integrity IBIS/Ragel/Cartfile .ibis/.spf/.ragel/.cartfile, VPN/Tunnel/SysNet .ovpn/.wg/.ipsec/.hosts/.resolv/.fstab, Linux Security AppArmor/Rsyslog/Logrotate .apparmor/.aa/.sudoers/.crontab/.logrotate/.rsyslog/.audit).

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
    "extract_sbml_obo_sysbio_skeleton",
    "extract_pbrt_radiance_scene_skeleton",
    "extract_ibis_ragel_cartfile_skeleton",
    "extract_vpn_wg_netops_skeleton",
    "extract_apparmor_rsyslog_sec_skeleton",
]

TIER113_SUFFIXES = (
    ".sbml", ".cellml", ".sedml", ".obo", ".gaf", ".mzml", ".cdxml",
    ".pbrt", ".rad", ".mi", ".usd",
    ".ibis", ".spf", ".ragel", ".cartfile",
    ".ovpn", ".wg", ".ipsec", ".hosts", ".resolv", ".fstab",
    ".apparmor", ".aa", ".sudoers", ".crontab", ".logrotate", ".rsyslog", ".audit",
)


# 1. Systems Biology SBML / CellML / OBO (.sbml, .cellml, .sedml, .obo, .gaf, .mzml, .cdxml)
_SYSBIO_RE = re.compile(
    r"^\s*(?:\[(Term|Typedef|Instance)\]|<(sbml|model|listOfCompartments|listOfSpecies|listOfParameters|listOfReactions|reaction|component|connection|sedML|mzML|spectrumList)\b)"
)


def extract_sbml_obo_sysbio_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _SYSBIO_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 3):
            nm = (m.group(1) or m.group(2))[:24]
            anchors.append((idx + 1, "class", f"sbio:{nm}:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "sysbio", band=band))


# 2. PBRT / Radiance / Mental Ray / USD Raytracing (.pbrt, .rad, .mi, .usd)
_PBRT_RE = re.compile(
    r"^\s*(?:(Include|Import)\s+\"([^\"]+)\"|(Film|Sampler|Integrator|Camera|WorldBegin|WorldEnd|AttributeBegin|ObjectBegin|MakeNamedMaterial|MakeNamedMedium|Texture|LightSource|Shape|def|over|class)\s+([A-Za-z0-9_.\"-]+)?|(?:void|\S+)\s+(plastic|metal|glass|light|mirror|trans|polygon|sphere|cylinder|ring|cone|mesh|glow|illum)\s+(\S+))"
)


def extract_pbrt_radiance_scene_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _PBRT_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2 or m.group(1)):
            if m.group(1):
                anchors.append((idx + 1, "imports", f"ray:{m.group(2)[:24]}", ln.strip()))
            elif m.group(3):
                nm = (m.group(4) or m.group(3)).strip('"')[:26]
                anchors.append((idx + 1, "class", f"ray:{m.group(3)}:{nm}", ln.strip()))
            else:
                anchors.append((idx + 1, "class", f"rad:{m.group(5)}:{m.group(6)[:20]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "rayscene", band=band))


# 3. Signal-Integrity IBIS / Ragel / Cartfile (.ibis, .spf, .ragel, .cartfile)
_IBIS_RE = re.compile(
    r"^\s*(?:\[([A-Za-z0-9_ ]+)\]|%%\s*\{|machine\s+([A-Za-z_]\w*)|action\s+([A-Za-z_]\w*)|([A-Za-z_]\w*)\s*:?=|(github|git|binary)\s+\"([^\"]+)\")"
)


def extract_ibis_ragel_cartfile_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _IBIS_RE.match(ln)
        if m and len(anchors) < 120:
            nm = next((g for g in m.groups() if g), f"L{idx+1}").strip()[:26]
            kind = "imports" if m.group(5) else ("func" if m.group(3) or m.group(4) else "class")
            anchors.append((idx + 1, kind, f"hw:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "hwspec", band=band))


# 4. VPN / WireGuard / Tunnel / NetOps (.ovpn, .wg, .ipsec, .hosts, .resolv, .fstab)
_VPN_RE = re.compile(
    r"^\s*(?:\[(Interface|Peer)\]|<(ca|cert|key|tls-auth|tls-crypt)>|(conn|config|ca)\s+(\S+)|(remote|proto|dev|cipher|auth|server|nameserver)\s+(\S+))"
)


def extract_vpn_wg_netops_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _VPN_RE.match(ln)
        if m and len(anchors) < 100 and (not anchors or idx + 1 - anchors[-1][0] >= 2 or m.group(1) or m.group(2) or m.group(3)):
            nm = (m.group(1) or m.group(2) or m.group(4) or m.group(5) or f"L{idx+1}")[:24]
            anchors.append((idx + 1, "class", f"vpn:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "netops", band=band))


# 5. Linux Security AppArmor / Rsyslog / Logrotate / Audit (.apparmor, .aa, .sudoers, .crontab, .logrotate, .rsyslog, .audit)
_AA_RE = re.compile(
    r"^\s*(?:(#include|include)\s+(\S+)|(profile|hat)\s+(\S+)|(/\S+)\s+(?:flags=\([^)]*\)\s*)?\{|(module|input|ruleset|action)\s*\(|(User_Alias|Host_Alias|Cmnd_Alias|Defaults)\b|(-a|-w)\s+(\S+))"
)


def extract_apparmor_rsyslog_sec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _AA_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                inc_nm = m.group(2).strip('<>"')[:22]
                anchors.append((idx + 1, "imports", f"aa:{inc_nm}", ln.strip()))
            else:
                nm = (m.group(4) or m.group(5) or m.group(6) or m.group(7) or m.group(9) or f"L{idx+1}")[:26]
                anchors.append((idx + 1, "class", f"sec:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "linuxsec", band=band))
