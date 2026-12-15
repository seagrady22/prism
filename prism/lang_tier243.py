"""Prism HISTORIC Tier-243 zero-dependency skeleton extractors (#1197-#1201 -> CROSSING 1,200 UNIVERSAL LANGUAGES: 1,201!! Prism v29.0):
1. ALAN v3 Interactive Fiction Language (.alan/.a3c, #1197)
2. MARC21 Bibliographic Mnemonic, USLM Legislative & LegalRuleML/HBCI (.mrk/.uslm/.legalml/.hbci, #1198)
3. MMANA-GAL Antenna Geometry & OSLO Optical Lens Prescription DSL (.maa/.oslo, #1199)
4. LinuxPTP, D-Bus & Network Appliance Config DSLs (.ptp/.dbus/.routeros/.pfsense/.opnsense/.ddwrt, #1200)
5. Polyglot Linter & Workspace RC Manifests (.czrc/.ktlint/.detekt/.phpstan/.psalm/.pyright/.clippy/.zigmod, #1201)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "ALAN_IF_SUFFIXES",
    "MARC_USLM_LEGAL_SUFFIXES",
    "MMANA_OSLO_OPTICS_SUFFIXES",
    "PTP_DBUS_APPLIANCE_SUFFIXES",
    "WORKSPACE_LINTER_RC_SUFFIXES",
    "extract_alan_if_skeleton",
    "extract_marc_uslm_legal_skeleton",
    "extract_mmana_oslo_optics_skeleton",
    "extract_ptp_dbus_appliance_skeleton",
    "extract_workspace_linter_rc_skeleton",
]

ALAN_IF_SUFFIXES: frozenset[str] = frozenset({
    ".alan", ".a3c",
})

MARC_USLM_LEGAL_SUFFIXES: frozenset[str] = frozenset({
    ".mrk", ".uslm", ".legalml", ".hbci",
})

MMANA_OSLO_OPTICS_SUFFIXES: frozenset[str] = frozenset({
    ".maa", ".oslo",
})

PTP_DBUS_APPLIANCE_SUFFIXES: frozenset[str] = frozenset({
    ".ptp", ".dbus", ".routeros", ".pfsense", ".opnsense", ".ddwrt",
})

WORKSPACE_LINTER_RC_SUFFIXES: frozenset[str] = frozenset({
    ".czrc", ".ktlint", ".detekt", ".phpstan", ".psalm", ".pyright", ".clippy", ".zigmod",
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
        part = 1
        while cur <= e:
            seg_end = min(e, cur + max_span - 1)
            base_nm = name if part == 1 else f"{name}_p{part}"
            cnt = seen.get(base_nm, 0) + 1
            seen[base_nm] = cnt
            uniq = base_nm if cnt == 1 else f"{base_nm}_{cnt}"
            seg_sig = sig if part == 1 else f"{sig} (part {part})"
            out.append(_make_ev(lines, path, kind, f"{prefix}:{uniq}", cur, seg_end, seg_sig, band))
            cur = seg_end + 1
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
) -> None:
    if anchors and anchors[-1][0] == line_no:
        return
    if len(anchors) >= cap and (line_no - anchors[-1][0]) < 120:
        return
    anchors.append((line_no, kind, name, sig))


_ALAN_RX = re.compile(
    r"^\s*(?:"
    r"(IMPORT|OPTIONS|SYNONYMS|MESSAGE|SYNTAX)\b\s*(.{0,70})"
    r"|(EVERY|THE|ADD\s+TO\s+EVERY|VERB|EVENT|ACTOR|LOCATION|OBJECT|START\s+AT)\b\s*([A-Za-z0-9_.'-]+)?"
    r")",
    re.I,
)


def extract_alan_if_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("--"):
            continue
        m = _ALAN_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).upper()
            kind = "imports" if kw == "IMPORT" else "section"
            nm = _slug(f"{kw.lower()}_{m.group(2)[:30]}", kw.lower())
        else:
            kw = m.group(3).upper()
            kind = "func" if kw in ("VERB", "EVENT") else ("block" if kw.startswith("START") else "class")
            nm = _slug(f"{kw.lower()}_{m.group(4) or idx}", f"alan_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "alan", anchors, band)


_MARC_USLM_RX = re.compile(
    r"^\s*(?:"
    r"(=LDR|=001|=020|=100|=110|=245|=260|=264|=300|=650|=700|=856)\s+(.*)"
    r"|<(bill|act|resolution|law|title|subtitle|chapter|subchapter|part|section|subsection|lrml:LegalRuleML|lrml:Context|lrml:Statements|lrml:Rule)\b([^>]{0,90})>"
    r"|(HNHBK|HNSHK|HNVSK|HKIDN|HKVVB|HKSYN|HKKAZ|HKAZS|HNHBS):(\d+):(\d+)"
    r")",
    re.I,
)


def extract_marc_uslm_legal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("//", "#")):
            continue
        m = _MARC_USLM_RX.match(line)
        if not m:
            continue
        if m.group(1):
            tag = m.group(1).upper()
            kind = "const" if tag in ("=LDR", "=001", "=020") else "section"
            nm = _slug(f"marc_{tag[1:]}_{idx}", f"m{idx}")
        elif m.group(3):
            tag = m.group(3).lower()
            kind = "class" if tag in ("bill", "act", "title", "chapter", "lrml:legalruleml") else "section"
            nm = _slug(f"{tag}_{idx}", tag)
        else:
            kind, nm = "block", _slug(f"{m.group(5)}_{m.group(6)}", f"hbci_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "marc", anchors, band)


_MMANA_OSLO_RX = re.compile(
    r"^\s*(?:"
    r"(\*\*\*Wires\*\*\*|\*\*\*Source\*\*\*|\*\*\*Load\*\*\*|\*\*\*Segmentation\*\*\*|\*\*\*G/H/M/R/AzEl/X\*\*\*|\*\*\*Comment\*\*\*)"
    r"|(LEN\s+NEW|LEN|EBR|ANG|DES|UNI|WV|WW|SRF|TH|RD|GLA|AP|PK|CC|AD|AE|AF|END)\b\s*([\"A-Za-z0-9_.-]*)"
    r")",
    re.I,
)


def extract_mmana_oslo_optics_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("//", ";", "#")):
            continue
        m = _MMANA_OSLO_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "section", _slug(m.group(1), f"maa_{idx}")
        else:
            kw = m.group(2).upper()
            kind = "class" if kw.startswith("LEN") else ("section" if kw == "SRF" else "const")
            nm = _slug(f"{kw.lower()}_{m.group(3) or idx}", f"oslo_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "mmana", anchors, band)


_PTP_DBUS_RX = re.compile(
    r"^\s*(?:"
    r"(\[[A-Za-z0-9_.:/\s-]{1,60}\])"
    r"|(/interface|/ip|/ipv6|/routing|/system|/user|/tool|/queue|/radius|/certificate)\b\s*([A-Za-z0-9_.-]*)"
    r"|<(busconfig|policy|allow|deny|service|interface|method|signal|property|pfsense|opnsense|system|interfaces|filter|nat)\b([^>]{0,80})>"
    r"|(clockClass|priority1|priority2|domainNumber|network_transport|delay_mechanism|time_stamping)\s+(.{0,60})"
    r")",
    re.I,
)


def extract_ptp_dbus_appliance_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("#", ";")):
            continue
        m = _PTP_DBUS_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "section", _slug(m.group(1), f"sec_{idx}")
        elif m.group(2):
            kind, nm = "block", _slug(f"{m.group(2)}_{m.group(3) or idx}", f"ros_{idx}")
        elif m.group(4):
            tag = m.group(4).lower()
            kind = "func" if tag in ("method", "signal") else "section"
            nm = _slug(f"{tag}_{idx}", tag)
        else:
            kind, nm = "const", _slug(m.group(6), f"ptp_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "ptp", anchors, band)


_WORKSPACE_RC_RX = re.compile(
    r"^\s*(?:"
    r"(parameters|includes|services|rules|style|complexity|coroutines|exceptions|naming|performance|potential-bugs|dependencies|dev_dependencies|root_dependencies|id|name|license|min_zig_version|msrv|disallowed-methods|disallowed-types|cognitive-complexity-threshold)\s*[:=]\s*(.{0,70})"
    r"|\"(path|config|include|exclude|reportMissingImports|typeCheckingMode|pythonVersion|venvPath|executionEnvironments)\"\s*:"
    r"|<(psalm|projectFiles|issueHandlers|plugins|file|directory)\b([^>]{0,80})>"
    r"|(\[[A-Za-z0-9_.*:/-]{1,60}\])"
    r")",
    re.I,
)


def extract_workspace_linter_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("#", "//")):
            continue
        m = _WORKSPACE_RC_RX.match(line)
        if not m:
            continue
        if m.group(1):
            k = m.group(1).lower()
            kind = "const" if k in ("id", "name", "license", "msrv", "min_zig_version") else "section"
            nm = _slug(f"{k}_{m.group(2)[:24]}", k)
        elif m.group(3):
            kind, nm = "const", _slug(m.group(3), f"rc_{idx}")
        elif m.group(4):
            tag = m.group(4).lower()
            kind = "class" if tag == "psalm" else "section"
            nm = _slug(f"{tag}_{idx}", tag)
        else:
            kind, nm = "section", _slug(m.group(6), f"sec_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "wrc", anchors, band)
