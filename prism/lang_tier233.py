"""Prism Tier-233 zero-dependency skeleton extractors (#1147-#1151 -> 1,151 Universal Languages, Prism v28.0):
1. Rhythm-Game Chart & Stepfile Specs (.tja/.dwi/.pms, #1147)
2. HomeBank, Peppol/ZUGFeRD & BAI Financial Specs (.xhb/.peppol/.bai/.cii/.zugferd, #1148)
3. Linux Blacklist, AutoFS & Boot Specs (.blacklist/.autofs/.boot/.mtab, #1149)
4. DNS Zone & Routing Daemon Config Specs (.dns/.bind9/.pdns/.ripd/.isisd, #1150)
5. SOAP Envelope & Physics Input Specs (.soap/.wannier90/.qespresso/.yambo/.phonopy/.cfour, #1151)
"""
from __future__ import annotations

import os
import re

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_cont as _anchors_to_events,
    append_anchor_stride as _append_anchor,
    chunk_fallback_line as _chunk_fallback,
    make_ev as _make_ev,
    mk as _mk,
    slug as _slug,
)

__all__ = [
    "RHYTHM_CHART_STEP_SUFFIXES",
    "FINANCE_XHB_PEPPOL_SUFFIXES",
    "LINUX_AUTOFS_BOOT_SUFFIXES",
    "DNS_ROUTE_DAEMON_SUFFIXES",
    "SOAP_PHYSICS_INPUT_SUFFIXES",
    "extract_rhythm_chart_step_skeleton",
    "extract_finance_xhb_peppol_skeleton",
    "extract_linux_autofs_boot_skeleton",
    "extract_dns_route_daemon_skeleton",
    "extract_soap_physics_input_skeleton",
]

RHYTHM_CHART_STEP_SUFFIXES: frozenset[str] = frozenset({
    ".tja", ".dwi", ".pms",
})

FINANCE_XHB_PEPPOL_SUFFIXES: frozenset[str] = frozenset({
    ".xhb", ".peppol", ".bai", ".cii", ".zugferd",
})

LINUX_AUTOFS_BOOT_SUFFIXES: frozenset[str] = frozenset({
    ".blacklist", ".autofs", ".boot", ".mtab",
})

DNS_ROUTE_DAEMON_SUFFIXES: frozenset[str] = frozenset({
    ".dns", ".bind9", ".pdns", ".ripd", ".isisd",
})

SOAP_PHYSICS_INPUT_SUFFIXES: frozenset[str] = frozenset({
    ".soap", ".wannier90", ".qespresso", ".yambo", ".phonopy", ".cfour",
})


_RHYTHM_RX = re.compile(
    r"^(?:(TITLE|SUBTITLE|BPM|WAVE|OFFSET|COURSE|LEVEL|BALLOON|SCOREINIT|SCOREDIFF|STYLE)\s*:\s*(.*)|"
    r"#(START|END|BRANCHSTART|BRANCHEND|GOGOSTART|GOGOEND|MEASURE|BPMCHANGE|SCROLL|TITLE|ARTIST|BPM|SINGLE|DOUBLE|PLAYER|GENRE|PLAYLEVEL|WAV[0-9A-Za-z]{2})\b\s*[: ]?(.*))"
)


def extract_rhythm_chart_step_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "tja"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith("//"):
            continue
        m = _RHYTHM_RX.match(st)
        if m:
            if m.group(1):
                kw = m.group(1)
                val = (m.group(2) or "").strip()
                kind = "block" if kw == "COURSE" else "const"
                _append_anchor(anchors, i, kind, _slug(f"{kw.lower()}_{val[:24]}" if val else kw.lower(), f"L{i}"), st)
            elif m.group(3):
                kw = m.group(3)
                val = (m.group(4) or "").strip()
                kind = "block" if kw in ("START", "END", "SINGLE", "DOUBLE", "BRANCHSTART") else "const"
                _append_anchor(anchors, i, kind, _slug(f"{kw.lower()}_{val[:20]}" if val else kw.lower(), f"L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_FIN_RX = re.compile(
    r"^(?:<(?:[A-Za-z0-9_-]+:)?(homebank|properties|account|pay|cat|tag|fav|ope|Invoice|CreditNote|CrossIndustryInvoice|AccountingSupplierParty|AccountingCustomerParty|InvoiceLine|LegalMonetaryTotal|SupplyChainTradeTransaction)\b[^>]*(?:name\s*=\s*['\"]([^'\"]+)['\"])?|"
    r"(01|02|03|16|49|88|98|99),([^/]+))"
)


def extract_finance_xhb_peppol_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "xhb"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st:
            continue
        m = _FIN_RX.match(st)
        if m:
            if m.group(1):
                tag, nm = m.group(1), m.group(2) or f"L{i}"
                _append_anchor(anchors, i, "block", _slug(f"{tag}_{nm}", f"L{i}"), st)
            elif m.group(3):
                code = m.group(3)
                _append_anchor(anchors, i, "block" if code in ("01", "02", "03") else "const", f"bai_{code}_L{i}", st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_AUTOFS_RX = re.compile(
    r"^(?:(blacklist|install|remove|options|alias|softdep)\s+([A-Za-z0-9_.-]+)|"
    r"(/[A-Za-z0-9_./*-]+|\*)\s+(-[^\s]+|\S+)\s+(.*)|"
    r"(menuentry|set|linux|initrd|chainloader|timeout|default|title|kernel|root)\b\s*(.*))"
)


def extract_linux_autofs_boot_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "blacklist"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith("#"):
            continue
        m = _AUTOFS_RX.match(st)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "const", _slug(f"{m.group(1)}_{m.group(2)}", f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(m.group(3), f"mnt_L{i}"), st)
            elif m.group(6):
                kw = m.group(6)
                arg = (m.group(7) or "").split()[0] if (m.group(7) or "").split() else f"L{i}"
                _append_anchor(anchors, i, "block" if kw in ("menuentry", "title") else "const", _slug(f"{kw}_{arg}", f"L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_DNS_RX = re.compile(
    r"^(?:\$(ORIGIN|TTL|INCLUDE)\s+(\S+)|"
    r"(zone|options|acl|view|logging|key|controls|server|router|interface|access-list|route-map|prefix-list)\s+([^\s{;]+)|"
    r"([A-Za-z0-9_.@*-]+)\s+(?:\d+\s+)?(?:IN\s+)?(SOA|NS|A|AAAA|CNAME|MX|TXT|SRV|PTR|CAA|DNSKEY|DS|TLSA)\b|"
    r"([a-z][a-z0-9_-]+)\s*=\s*(.+))"
)


def extract_dns_route_daemon_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "dns"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith((";", "#", "//", "!")):
            continue
        m = _DNS_RX.match(st)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "const", _slug(f"{m.group(1).lower()}_{m.group(2)}", f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(3)}_{m.group(4)}", f"L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "const", _slug(f"{m.group(6).lower()}_{m.group(5)}", f"L{i}"), st)
            elif m.group(7):
                _append_anchor(anchors, i, "const", _slug(m.group(7), f"opt_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_SOAP_PHYS_RX = re.compile(
    r"^(?:<(?:[A-Za-z0-9_-]+:)?(Envelope|Header|Body|Fault|[A-Za-z][A-Za-z0-9_-]*(?:Request|Response))\b|"
    r"&(CONTROL|SYSTEM|ELECTRONS|IONS|CELL|INPUTPH|PLOT|DOS|BANDS|PROJWFC)\b|"
    r"(ATOMIC_SPECIES|ATOMIC_POSITIONS|K_POINTS|CELL_PARAMETERS|CONSTRAINTS|OCCUPATIONS)\b|"
    r"begin\s+([A-Za-z0-9_]+)|"
    r"\*(CFOUR|ACES2)\(|"
    r"([A-Za-z][A-Za-z0-9_.-]+)\s*[:=]\s*(.+))"
)


def extract_soap_physics_input_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "soap"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", "!")):
            continue
        m = _SOAP_PHYS_RX.match(st)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "block", _slug(m.group(1), f"soap_L{i}"), st)
            elif m.group(2):
                _append_anchor(anchors, i, "block", f"qe_{m.group(2).lower()}", st)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(m.group(3).lower(), f"card_L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "block", _slug(f"w90_{m.group(4)}", f"L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "block", f"cfour_{m.group(5).lower()}", st)
            elif m.group(6):
                _append_anchor(anchors, i, "const", _slug(m.group(6), f"kv_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)
