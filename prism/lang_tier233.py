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
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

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
        part = 0
        while cur <= e:
            ce = min(e, cur + max_span - 1)
            base_id = f"{prefix}:{name}" if part == 0 else f"{prefix}:{name}_L{cur}"
            cnt = seen.get(base_id, 0)
            seen[base_id] = cnt + 1
            eid = base_id if cnt == 0 else f"{base_id}_{cnt + 1}"
            psig = sig if part == 0 else f"{sig} (cont L{cur})"
            out.append(_make_ev(lines, path, kind, eid, cur, ce, psig, band))
            cur = ce + 1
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
    stride: int = 120,
) -> None:
    if len(anchors) >= cap and (line_no - anchors[-1][0]) < stride:
        return
    anchors.append((line_no, kind, name, sig))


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
