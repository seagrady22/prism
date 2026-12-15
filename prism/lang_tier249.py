"""Prism Tier-249 zero-dependency skeleton extractors (#1227-#1231 -> 1,231 Universal Languages, Prism v29.6 · 24,200 OSS REPOS):
1. SyGuS-IF Synthesis, SMT-LIB, XCSP3 & ASP-Core-2 (.sy/.smtlib/.xcsp3/.lp4, #1227)
2. SystemRDL, CERN Cheby Register Maps & Xilinx Netlist (.systemrdl/.cheby/.airhdl/.xnf/.vlib, #1228)
3. Nuclear Transport PHITS/ENDF & APBS/Tinker Biophysics (.endf/.pendf/.phits/.openmc/.tinker/.apbs, #1229)
4. BioC Biomedical XML, PubTator & Clinical Vocabularies (.bioc/.pubtator/.snomed/.loinc/.pdbx/.cif2, #1230)
5. IGS GNSS Bias, IRR Routing Registry & MITRE MAEC/ATT&CK (.bia/.geoid/.irr/.openconfig/.maec/.attack, #1231)
"""
from __future__ import annotations

import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "SYGUS_SMTLIB_XCSP3_SUFFIXES",
    "SYSTEMRDL_CHEBY_XNF_SUFFIXES",
    "NUCLEAR_PHITS_APBS_SUFFIXES",
    "BIOC_PUBTATOR_CLINICAL_SUFFIXES",
    "GNSS_BIA_IRR_MAEC_SUFFIXES",
    "extract_sygus_smtlib_xcsp3_skeleton",
    "extract_systemrdl_cheby_xnf_skeleton",
    "extract_nuclear_phits_apbs_skeleton",
    "extract_bioc_pubtator_clinical_skeleton",
    "extract_gnss_bia_irr_maec_skeleton",
]

SYGUS_SMTLIB_XCSP3_SUFFIXES: frozenset[str] = frozenset({
    ".sy", ".smtlib", ".xcsp3", ".lp4",
})

SYSTEMRDL_CHEBY_XNF_SUFFIXES: frozenset[str] = frozenset({
    ".systemrdl", ".cheby", ".airhdl", ".xnf", ".vlib",
})

NUCLEAR_PHITS_APBS_SUFFIXES: frozenset[str] = frozenset({
    ".endf", ".pendf", ".phits", ".openmc", ".tinker", ".apbs",
})

BIOC_PUBTATOR_CLINICAL_SUFFIXES: frozenset[str] = frozenset({
    ".bioc", ".pubtator", ".snomed", ".loinc", ".pdbx", ".cif2",
})

GNSS_BIA_IRR_MAEC_SUFFIXES: frozenset[str] = frozenset({
    ".bia", ".geoid", ".irr", ".openconfig", ".maec", ".attack",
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


_SYGUS_RX = re.compile(
    r"^\s*(?:"
    r"\(\s*(set-logic|synth-fun|synth-inv|define-fun|define-fun-rec|declare-var|declare-fun|declare-const|declare-datatype|constraint|inv-constraint|assume|assert|check-synth|check-sat)\b\s*([A-Za-z0-9_!+-]*)"
    r"|<(instance|variables|var|array|constraints|intension|extension|allDifferent|sum|objectives|minimize|maximize)\b([^>]{0,80})>"
    r"|(#const|#show|#minimize|#maximize|#program)\s+([A-Za-z0-9_/.]+)"
    r"|([a-z][A-Za-z0-9_]*)\s*(?:\([^)]*\))?\s*:-"
    r")",
)


def extract_sygus_smtlib_xcsp3_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(";") or st.startswith("%"):
            continue
        m = _SYGUS_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1)
            arg = m.group(2) or str(idx)
            kind = "func" if kw in {"synth-fun", "synth-inv", "define-fun", "define-fun-rec", "declare-fun"} else "section"
            nm = _slug(f"{kw}_{arg}", f"sy_{idx}")
        elif m.group(3):
            kind, nm = "section", _slug(f"{m.group(3)}_{idx}", f"xc_{idx}")
        elif m.group(5):
            kind, nm = "const", _slug(f"{m.group(5).lstrip('#')}_{m.group(6)}", f"asp_{idx}")
        else:
            kind, nm = "func", _slug(f"rule_{m.group(7)}_{idx}", f"rl_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "syg", anchors, band)


_RDL_RX = re.compile(
    r"^\s*(?:"
    r"(addrmap|regfile|reg|field|mem|signal|enum|property|constraint|struct)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|-\s*(reg|block|submap|memory|repeat|field)\s*:\s*$"
    r"|(memory-map|children|x-gena|x-hdl)\s*:"
    r"|(LCANET|PROG|PART|SYM|PIN|SIG|EXT|PWR|EOF),?\s*([A-Za-z0-9_./-]*)"
    r"|(module|primitive|macromodule)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r")",
    re.I,
)


def extract_systemrdl_cheby_xnf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("//", "#", "/*")):
            continue
        m = _RDL_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).lower()
            kind = "class" if kw in {"addrmap", "regfile", "reg", "mem", "enum", "struct"} else "section"
            nm = _slug(f"{kw}_{m.group(2)}", f"rdl_{idx}")
        elif m.group(3):
            kind, nm = "class", _slug(f"{m.group(3).lower()}_{idx}", f"ch_{idx}")
        elif m.group(4):
            kind, nm = "section", _slug(m.group(4).lower(), f"ch_{idx}")
        elif m.group(5):
            kind, nm = "section", _slug(f"{m.group(5).lower()}_{m.group(6) or idx}", f"xnf_{idx}")
        else:
            kind, nm = "class", _slug(m.group(8), f"vl_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "rdl", anchors, band)


_NUCLEAR_RX = re.compile(
    r"^\s*(?:"
    r"\[\s*(Title|Parameters|Source|Material|Mat Name Color|Surface|Cell|Transform|Importance|Weight Window|T-[A-Za-z0-9_-]+|End)\s*\]"
    r"|(read|elec|print|mg-auto|mg-manual|mg-para|fe-manual|end)\b(.*)"
    r"|<(geometry|materials|settings|tallies|plots|cell|surface|material|tally|universe)\b([^>]{0,80})>"
    r"|(atom|bond|angle|torsion|vdw|charge|multipole|polarize|parameters)\s+([A-Za-z0-9_.-]+)"
    r")",
    re.I,
)


def extract_nuclear_phits_apbs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("#", "$", "!")):
            continue
        m = _NUCLEAR_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "section", _slug(m.group(1).lower(), f"ph_{idx}")
        elif m.group(2):
            kw = m.group(2).lower()
            kind = "class" if kw in {"elec", "read"} else "section"
            nm = _slug(f"{kw}_{idx}", f"ap_{idx}")
        elif m.group(4):
            kind, nm = "class", _slug(f"{m.group(4)}_{idx}", f"mc_{idx}")
        else:
            kind, nm = "const", _slug(f"{m.group(6).lower()}_{m.group(7)[:20]}", f"tk_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "nuc", anchors, band)


_BIOC_RX = re.compile(
    r"^\s*(?:"
    r"<(collection|document|passage|sentence|annotation|relation|infon|location|text)\b([^>]{0,80})>"
    r"|(\d{5,10})\|([ta])\|(.{1,60})"
    r"|(data_[A-Za-z0-9_.-]+|loop_|_[a-z][a-z0-9_]*\.[A-Za-z0-9_]+)"
    r")",
    re.I,
)


def extract_bioc_pubtator_clinical_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        m = _BIOC_RX.match(line)
        if not m:
            continue
        if m.group(1):
            tag = m.group(1).lower()
            kind = "class" if tag in {"collection", "document", "passage"} else "section"
            nm = _slug(f"{tag}_{idx}", f"bc_{idx}")
        elif m.group(3):
            kind, nm = "class", _slug(f"pmid_{m.group(3)}_{m.group(4)}", f"pt_{idx}")
        else:
            tok = m.group(6)
            kind = "class" if tok.lower().startswith("data_") else "section"
            nm = _slug(tok[:36], f"cif_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "bioc", anchors, band)


_GNSS_IRR_RX = re.compile(
    r"^\s*(?:"
    r"(\+[A-Z][A-Z0-9/_ -]{2,36})"
    r"|([a-z][a-z0-9-]{2,20})\s*:\s*([^\n]{1,60})"
    r"|\"(type|id|name|objects|spec_version|malware_family|behaviors|techniques|tactics|openconfig-[a-z0-9-]+)\"\s*:\s*([^,\n]{0,50})"
    r")",
)


def extract_gnss_bia_irr_maec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("*", "#", "%")):
            continue
        m = _GNSS_IRR_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "section", _slug(m.group(1).lstrip("+").lower(), f"bia_{idx}")
        elif m.group(2):
            k = m.group(2).lower()
            if k not in {
                "aut-num", "as-name", "route", "route6", "as-set", "route-set", "inetnum", "inet6num",
                "mntner", "person", "role", "organisation", "import", "export", "descr", "origin", "members",
            }:
                continue
            kind = "class" if k in {"aut-num", "route", "route6", "as-set", "route-set", "mntner"} else "section"
            nm = _slug(f"{k}_{m.group(3)[:24]}", f"irr_{idx}")
        else:
            k = m.group(4)
            v = (m.group(5) or "").strip(' "\'{[,')[:24]
            kind = "class" if k in {"type", "name", "malware_family"} else "section"
            nm = _slug(f"{k}_{v}" if v else f"{k}_{idx}", f"sec_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "irr", anchors, band)
