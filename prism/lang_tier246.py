"""Prism Tier-246 zero-dependency skeleton extractors (#1212-#1216 -> 1,216 Universal Languages, Prism v29.3):
1. Minecraft Denizen dScript, MythicMobs, KubeJS & WoW WTF (.dscript/.mythic/.kubejs/.wtf, #1212)
2. ISO 10303 STEP Part-21 AP203/AP214/AP242 & CadQuery/SCAD2 (.step21/.ap203/.ap214/.ap242/.cadquery/.scad2, #1213)
3. NASA NAIF SPICE Leapseconds Kernel & IGS Bias-SINEX (.lsk/.bsx, #1214)
4. EU XRechnung/Factur-X E-Invoicing, HL7v2 & SWIFT MT942 (.xrechnung/.facturx/.hl7v2/.mt942/.ynab, #1215)
5. MITRE CAPEC/CWE/CybOX Threat Intel & TUF/Notary Metadata (.capec/.cwe/.cybox/.mitre/.tuf/.notary, #1216)
"""
from __future__ import annotations

import os
import re

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_part as _anchors_to_events,
    append_anchor_dedup as _append_anchor,
    chunk_fallback_line as _chunk_fallback,
    make_ev as _make_ev,
    mk as _mk,
    slug as _slug,
)

__all__ = [
    "DENIZEN_MYTHIC_WTF_SUFFIXES",
    "STEP_AP_CADQUERY_SUFFIXES",
    "SPICE_LSK_BSX_SUFFIXES",
    "XRECHNUNG_HL7V2_MT942_SUFFIXES",
    "MITRE_CAPEC_TUF_SUFFIXES",
    "extract_denizen_mythic_wtf_skeleton",
    "extract_step_ap_cadquery_skeleton",
    "extract_spice_lsk_bsx_skeleton",
    "extract_xrechnung_hl7v2_mt942_skeleton",
    "extract_mitre_capec_tuf_skeleton",
]

DENIZEN_MYTHIC_WTF_SUFFIXES: frozenset[str] = frozenset({
    ".dscript", ".mythic", ".kubejs", ".wtf",
})

STEP_AP_CADQUERY_SUFFIXES: frozenset[str] = frozenset({
    ".step21", ".ap203", ".ap214", ".ap242", ".cadquery", ".scad2",
})

SPICE_LSK_BSX_SUFFIXES: frozenset[str] = frozenset({
    ".lsk", ".bsx",
})

XRECHNUNG_HL7V2_MT942_SUFFIXES: frozenset[str] = frozenset({
    ".xrechnung", ".facturx", ".hl7v2", ".mt942", ".ynab",
})

MITRE_CAPEC_TUF_SUFFIXES: frozenset[str] = frozenset({
    ".capec", ".cwe", ".cybox", ".mitre", ".tuf", ".notary",
})


_DENIZEN_RX = re.compile(
    r"^(?:"
    r"([A-Za-z_][A-Za-z0-9_.-]{1,50}):\s*$"
    r"|\s*(type|events|script|actions|interact scripts|Skills|Drops|Equipment|Options)\s*:\s*(.{0,60})"
    r"|\s*(SET)\s+([A-Za-z0-9_]+)\s+\"([^\"]{0,50})\""
    r"|\s*(ServerEvents|StartupEvents|ClientEvents)\.[A-Za-z0-9_]+\s*\("
    r")",
    re.I,
)


def extract_denizen_mythic_wtf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("#", "//")):
            continue
        m = _DENIZEN_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "class", _slug(m.group(1), f"scr_{idx}")
        elif m.group(2):
            k = m.group(2).lower()
            kind = "func" if k in ("script", "events", "skills") else "section"
            nm = _slug(f"{k}_{m.group(3)[:24]}", k)
        elif m.group(4):
            kind, nm = "const", _slug(m.group(5), f"cvar_{idx}")
        else:
            kind, nm = "func", _slug(f"{m.group(7)}_{idx}", f"kjs_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "dscr", anchors, band)


_STEP_AP_RX = re.compile(
    r"^\s*(?:"
    r"(ISO-10303-21|HEADER|DATA|ENDSEC|END-ISO-10303-21)\s*;"
    r"|(#\d+)\s*=\s*([A-Z][A-Z0-9_]{2,45})\s*\("
    r"|(FILE_DESCRIPTION|FILE_NAME|FILE_SCHEMA)\s*\("
    r"|(def|class|module|function)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r")",
    re.I,
)


def extract_step_ap_cadquery_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("/*", "//", "# ")):
            continue
        m = _STEP_AP_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "section", _slug(m.group(1).lower(), f"sec_{idx}")
        elif m.group(2):
            kind, nm = "class", _slug(f"{m.group(3).lower()}_{m.group(2)[1:]}", f"ent_{idx}")
        elif m.group(4):
            kind, nm = "const", _slug(m.group(4).lower(), f"hdr_{idx}")
        else:
            kw = m.group(5).lower()
            kind = "class" if kw == "class" else "func"
            nm = _slug(m.group(6), f"cq_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "step", anchors, band)


_SPICE_LSK_RX = re.compile(
    r"^\s*(?:"
    r"(\\begindata|\\begintext)"
    r"|([A-Z0-9_/.-]{3,50})\s*=\s*(.{0,60})"
    r"|([+-](?:FILE/REFERENCE|FILE/COMMENT|BIAS/DESCRIPTION|BIAS/SOLUTION|INPUT/ACKNOWLEDGMENTS))\b"
    r"|(%=BIA\s+.{0,60}|%ENDBIA)"
    r")",
    re.I,
)


def extract_spice_lsk_bsx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("*"):
            continue
        m = _SPICE_LSK_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "section", _slug(m.group(1)[1:], f"sp_{idx}")
        elif m.group(2):
            kind, nm = "const", _slug(m.group(2), f"kv_{idx}")
        elif m.group(4):
            kind, nm = "section", _slug(m.group(4), f"bsx_{idx}")
        else:
            kind, nm = "const", _slug(f"bia_{idx}", f"bia_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "lsk", anchors, band)


_XRECH_RX = re.compile(
    r"^\s*(?:"
    r"<((?:rsm|ubl|ram|cac):(?:CrossIndustryInvoice|Invoice|CreditNote|SupplyChainTradeTransaction|ApplicableHeaderTradeAgreement|IncludedSupplyChainTradeLineItem|InvoiceLine|AccountingSupplierParty|AccountingCustomerParty|LegalMonetaryTotal))\b([^>]{0,80})>"
    r"|(MSH|EVN|PID|PV1|ORC|OBR|OBX|NTE|NK1|IN1|DG1|FT1|RXA|SCH)\|"
    r"|(:(?:20|25|28C|34F|13D|61|86|90D|90C):)(.{0,60})"
    r"|\"(budget|accounts|transactions|payees|categories|scheduled_transactions)\"\s*:"
    r")",
    re.I,
)


def extract_xrechnung_hl7v2_mt942_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st:
            continue
        m = _XRECH_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "section", _slug(f"{m.group(1)}_{idx}", f"xr_{idx}")
        elif m.group(3):
            kind, nm = "block", _slug(f"{m.group(3)}_{idx}", f"hl7_{idx}")
        elif m.group(4):
            kind, nm = "const", _slug(f"mt_{m.group(4).strip(':')}_{idx}", f"mt_{idx}")
        else:
            kind, nm = "section", _slug(m.group(6), f"yn_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "fin", anchors, band)


_MITRE_TUF_RX = re.compile(
    r"^\s*(?:"
    r"<(Attack_Pattern_Catalog|Attack_Pattern|Weakness_Catalog|Weakness|Category|View|cybox:Observables|cybox:Observable|cybox:Object)\b([^>]{0,90})>"
    r"|\"(_type|spec_version|version|expires|keys|roles|targets|delegations|signatures|signed)\"\s*:"
    r")",
    re.I,
)


def extract_mitre_capec_tuf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        m = _MITRE_TUF_RX.match(line)
        if not m:
            continue
        if m.group(1):
            tag = m.group(1)
            kind = "class" if tag in ("Attack_Pattern", "Weakness", "cybox:Observable") else "section"
            nm = _slug(f"{tag}_{idx}", tag)
        else:
            k = m.group(3).lower()
            kind = "const" if k in ("_type", "spec_version", "version", "expires") else "section"
            nm = _slug(f"{k}_{idx}", k)
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "sec", anchors, band)
