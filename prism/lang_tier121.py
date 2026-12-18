"""Prism Tier-121 polyglot skeleton extractors (587-591: Game-Modding ZScript/Papyrus/UnrealScript/Dehacked .zs/.zscript/.psc/.uc/.uci/.mapinfo/.sndinfo/.animdefs/.modeldef/.deh/.bex/.rvmat/.bikb/.rbxmx/.rbxlx, Hardware-Register/VLSI SystemRDL/IP-XACT/SKILL++/Magic .rdl/.sysrdl/.ipxact/.spirit/.xci/.bd/.mag/.ocn/.ils/.evcd, Industrial PLC/SCADA Rockwell-L5X/IEC-61499/TwinCAT .l5x/.l5k/.fbt/.fboot/.gvl/.dut/.plcopen/.stx/.dcf/.knxprod/.twincat, Hydrology & Bio-Grid MODFLOW/SWMM/Galaxy/SGE .nam/.dis/.sfr/.wel/.rch/.upw/.tcf/.tgc/.tbc/.swmm/.ga/.gxformat2/.sge/.bsub/.qsub/.jdl/.rsl, Kernel-Trace & Auth-Policy BPFTrace/OpenLDAP-Schema/PAM/Kerberos/nftables .bpftrace/.schema/.pam/.krb5/.kdc/.nftables/.pfconf/.ip6tables/.ebtables/.seccomp/.fw/.pib).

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
    "extract_zscript_papyrus_unreal_mod_skeleton",
    "extract_systemrdl_ipxact_vlsi_skeleton",
    "extract_plc_l5x_iec61499_scada_skeleton",
    "extract_modflow_galaxy_grid_skeleton",
    "extract_bpftrace_ldap_authpolicy_skeleton",
]

TIER121_SUFFIXES = (
    ".zs", ".zscript", ".psc", ".uc", ".uci", ".mapinfo", ".sndinfo", ".animdefs", ".modeldef", ".deh", ".bex", ".rvmat", ".bikb", ".rbxmx", ".rbxlx",
    ".rdl", ".sysrdl", ".ipxact", ".spirit", ".xci", ".bd", ".mag", ".ocn", ".ils", ".evcd",
    ".l5x", ".l5k", ".fbt", ".fboot", ".gvl", ".dut", ".plcopen", ".stx", ".dcf", ".knxprod", ".twincat",
    ".nam", ".dis", ".sfr", ".wel", ".rch", ".upw", ".tcf", ".tgc", ".tbc", ".swmm", ".ga", ".gxformat2", ".sge", ".bsub", ".qsub", ".jdl", ".rsl",
    ".bpftrace", ".schema", ".pam", ".krb5", ".kdc", ".nftables", ".pfconf", ".ip6tables", ".ebtables", ".seccomp", ".fw", ".pib",
)


# 1. Game-Modding Scripts: Doom ZScript, Bethesda Papyrus, UnrealScript, Dehacked, RVMat, Roblox XML
_GMOD_RE = re.compile(
    r"^\s*(?:(?:extend\s+|abstract\s+|native\s+|play\s+|ui\s+|clearscope\s+|virtual\s+|override\s+|static\s+|simulated\s+|exec\s+)*"
    r"(class|struct|enum|ScriptName|State|Auto\s+State|Event|Function|defaultproperties|map|episode|clusterdef|Thing|Frame|Weapon|Ammo)\s+([A-Za-z_][A-Za-z0-9_.\"-]*)"
    r"|<Item\s+class=\"([A-Za-z0-9_]+)\")",
    re.I,
)


def extract_zscript_papyrus_unreal_mod_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _GMOD_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            kw = (m.group(1) or "Item").lower()
            nm = (m.group(2) or m.group(3) or f"L{idx+1}").strip('"')[:56]
            kind = "func" if kw in ("event", "function") else "class"
            anchors.append((idx + 1, kind, f"gmod:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "gamemod", band=band))


# 2. Hardware Registers & VLSI: SystemRDL, IP-XACT, Vivado XCI/BD, Magic VLSI, Cadence SKILL++
_RDL_RE = re.compile(
    r"^\s*(?:(addrmap|regfile|reg|field|mem|signal|enum|property|constraint|struct)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|(?:procedure|defun|defmethod|defclass)\s*\(\s*([A-Za-z_][A-Za-z0-9_?!-]*)"
    r"|<<\s*([a-zA-Z0-9_]+)\s*>>"
    r"|<spirit:(component|memoryMap|addressBlock|register|field)|<ipxact:(component|memoryMap|addressBlock|register|field))"
)


def extract_systemrdl_ipxact_vlsi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _RDL_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(3) or m.group(4) or m.group(5) or m.group(6) or f"L{idx+1}")[:56]
            kind = "func" if m.group(3) else "class"
            anchors.append((idx + 1, kind, f"rdl:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "vlsi", band=band))


# 3. Industrial PLC & SCADA: Rockwell L5X/L5K, IEC-61499 FBT, TwinCAT GVL/DUT, PLCopen
_PLC_RE = re.compile(
    r"^\s*(?:<(Controller|DataType|AddOnInstructionDefinition|Program|Routine|FBType|BasicFB|CompositeFB|ServiceInterfaceFB|System|Device|POU|GVL|DUT)\b[^>]*\bName=\"([^\"]+)\""
    r"|(PROGRAM|ROUTINE|DATATYPE|ADD_ON_INSTRUCTION_DEFINITION|FUNCTION_BLOCK|FUNCTION|TYPE|VAR_GLOBAL|CONFIGURATION)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|\[([A-Za-z0-9_.\s-]+)\]\s*$)",
    re.I,
)


def extract_plc_l5x_iec61499_scada_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _PLC_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            kw = (m.group(1) or m.group(3) or "").lower()
            nm = (m.group(2) or m.group(4) or m.group(5) or f"L{idx+1}").strip().replace(" ", "_")[:56]
            kind = "func" if kw in ("routine", "function", "function_block") else "class"
            anchors.append((idx + 1, kind, f"plc:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "plcscada", band=band))


# 4. Hydrology (MODFLOW/SWMM/TUFLOW) & Bio/Grid Workflows (Galaxy .ga, SGE/LSF/PBS/JDL)
_HYDRO_RE = re.compile(
    r"^\s*(?:BEGIN\s+([A-Za-z0-9_.-]+)|\[([A-Z][A-Z0-9_ ]{1,30})\]\s*$|#(BSUB|\$|PBS)\s+(-\S+)|\"(name|steps|inputs|outputs|tool_id)\"\s*:\s*\"([^\"]{1,48})\"|(LIST|DIS|BAS6|LPF|OC|PCG|WEL|RCH|SFR|NWT|UPW|GWF6|IMS6)\s+(\S+))",
    re.I,
)


def extract_modflow_galaxy_grid_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _HYDRO_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(1) or m.group(2) or m.group(4) or m.group(6) or m.group(7) or f"L{idx+1}").strip().replace(" ", "_")[:56]
            anchors.append((idx + 1, "class", f"hydro:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "hydrogrid", band=band))


# 5. Kernel Trace & Auth Policy: BPFTrace, OpenLDAP .schema, PAM, Kerberos, nftables, Seccomp
_AUTH_RE = re.compile(
    r"^\s*(?:(BEGIN|END)(?=\s*\{)|(?:(kprobe|kretprobe|uprobe|uretprobe|tracepoint|rawtracepoint|profile|interval|software|hardware|fentry|fexit):([^\s{,]+))"
    r"|(attributetype|objectclass|objectidentifier)\s+\(?([A-Za-z0-9_.:-]+)"
    r"|\[([a-z_][a-z0-9_.-]*)\]\s*$"
    r"|(table|chain|set|map)\s+(?:inet\s+|ip\s+|ip6\s+|arp\s+|bridge\s+|netdev\s+)?([A-Za-z0-9_-]+)"
    r"|(auth|account|password|session)\s+(required|requisite|sufficient|optional|include|substack)\s+(\S+))",
    re.I,
)


def extract_bpftrace_ldap_authpolicy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _AUTH_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                nm = m.group(1)[:56]
                kind = "func"
            elif m.group(2):
                nm = f"{m.group(2)}:{m.group(3)}"[:56]
                kind = "func"
            elif m.group(4):
                nm = m.group(5)[:56]
                kind = "class"
            elif m.group(6):
                nm = m.group(6)[:56]
                kind = "class"
            elif m.group(7):
                nm = m.group(8)[:56]
                kind = "class"
            else:
                nm = f"{m.group(9)}_{m.group(11)}"[:56]
                kind = "const"
            anchors.append((idx + 1, kind, f"sec:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "authpol", band=band))
