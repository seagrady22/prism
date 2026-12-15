"""Prism Tier-258 zero-dependency skeleton extractors (#1272-#1276 -> 1,276 Universal Languages, Prism v30.5 · 25,100 OSS REPOS):
1. Population Genetics IMPUTE2, BEAGLE & PLINK Genotypes (.beagle/.impute/.phased/.lgen/.sample, #1272)
2. Formal Verification: SRI Sally, MCMT, Larch/C, Electrum & OBJ3 (.sally/.mcmt/.larch/.lcl/.electrum/.obj3/.ab, #1273)
3. NLP OntoNotes/CoNLL-2012, CCGbank Auto/Parg & ARPAbet (.conll12/.ontonotes/.auto/.parg/.arpabet/.cex, #1274)
4. Debian Packaging & R Environment RC Configs (.quiltrc/.lintianrc/.sbuildrc/.pbuilderrc/.devscripts/.dput/.renviron, #1275)
5. MetricsQL/NRQL Observability Queries & VAX/SPC700 Assembly (.metricql/.nrql/.vax/.spc700/.cigar/.hgvs, #1276)
"""
from __future__ import annotations

import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton import SkeletonEvent, infer_se_band

__all__ = [
    "IMPUTE_BEAGLE_GENO_SUFFIXES",
    "SALLY_MCMT_FORMAL_SUFFIXES",
    "CONLL12_CCG_NLP_SUFFIXES",
    "DEBIAN_RENV_RC_SUFFIXES",
    "METRICSQL_VAX_ASM_SUFFIXES",
    "extract_impute_beagle_geno_skeleton",
    "extract_sally_mcmt_formal_skeleton",
    "extract_conll12_ccg_nlp_skeleton",
    "extract_debian_renv_rc_skeleton",
    "extract_metricsql_vax_asm_skeleton",
]

IMPUTE_BEAGLE_GENO_SUFFIXES: frozenset[str] = frozenset({
    ".beagle", ".impute", ".phased", ".lgen", ".sample",
})

SALLY_MCMT_FORMAL_SUFFIXES: frozenset[str] = frozenset({
    ".sally", ".mcmt", ".larch", ".lcl", ".electrum", ".obj3", ".ab",
})

CONLL12_CCG_NLP_SUFFIXES: frozenset[str] = frozenset({
    ".conll12", ".ontonotes", ".auto", ".parg", ".arpabet", ".cex",
})

DEBIAN_RENV_RC_SUFFIXES: frozenset[str] = frozenset({
    ".quiltrc", ".lintianrc", ".sbuildrc", ".pbuilderrc", ".devscripts", ".dput", ".renviron",
})

METRICSQL_VAX_ASM_SUFFIXES: frozenset[str] = frozenset({
    ".metricql", ".nrql", ".vax", ".spc700", ".cigar", ".hgvs",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(sig_clean)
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
    stride: int = 120,
) -> None:
    if len(anchors) >= cap and (not anchors or line_no - anchors[-1][0] < stride):
        return
    if anchors and anchors[-1][0] == line_no:
        return
    anchors.append((line_no, kind, name, sig))


# 1. Population Genetics IMPUTE2, BEAGLE & PLINK Genotypes (.beagle/.impute/.phased/.lgen/.sample)
_GENO_HDR_RX = re.compile(r"^(ID_1|marker|I\s+id|M\s+\S+|A\s+\S+|0\s+0\s+0)\b")
_GENO_ROW_RX = re.compile(r"^([A-Za-z0-9_.:-]+)\s+([A-Za-z0-9_.:-]+)\s+(\d+)")


def extract_impute_beagle_geno_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if _GENO_HDR_RX.match(s):
            _append_anchor(anchors, idx, "const", _slug(f"hdr_{s.split()[0]}_L{idx}"), s)
            continue
        rm = _GENO_ROW_RX.match(s)
        if rm and (not anchors or idx - anchors[-1][0] >= 25):
            _append_anchor(anchors, idx, "block", _slug(f"rec_{rm.group(1)}_{rm.group(2)}"), s)
    return _anchors_to_events(lines, path, "geno", anchors, band)


# 2. Formal Verification: SRI Sally, MCMT, Larch/C, Electrum & OBJ3 (.sally/.mcmt/.larch/.lcl/.electrum/.obj3/.ab)
_SALLY_RX = re.compile(r"^\s*\(\s*(define-state-type|define-transition-system|define-transition|query|assume|check)\s+([A-Za-z0-9_.-]+)")
_MCMT_RX = re.compile(r"^\s*:(smt|local|global|initial|unsafe|transition|eevar|comment|system_axiom)\b")
_FORMAL_DECL_RX = re.compile(r"^\s*(?:abstract\s+|var\s+)?(sig|fact|pred|fun|assert|check|run|module|obj|th|op|eq|sort|Theorem|Define|Specification|imports|exports|spec|trait)\s+([A-Za-z0-9_.:-]+)")


def extract_sally_mcmt_formal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        sm = _SALLY_RX.match(line)
        if sm:
            kw, nm = sm.group(1), sm.group(2)
            kind = "function" if kw in {"define-transition", "query"} else "class"
            _append_anchor(anchors, idx, kind, _slug(f"{kw}_{nm}"), line.strip())
            continue
        mm = _MCMT_RX.match(line)
        if mm:
            _append_anchor(anchors, idx, "section", _slug(f"mcmt_{mm.group(1)}_L{idx}"), line.strip())
            continue
        fm = _FORMAL_DECL_RX.match(line)
        if fm:
            kw, nm = fm.group(1), fm.group(2)
            kind = "function" if kw in {"pred", "fun", "op", "Theorem", "Define"} else ("class" if kw in {"sig", "module", "obj", "th", "trait"} else "block")
            _append_anchor(anchors, idx, kind, _slug(f"{kw.lower()}_{nm}"), line.strip())
    return _anchors_to_events(lines, path, "formal", anchors, band)


# 3. NLP OntoNotes/CoNLL-2012, CCGbank Auto/Parg & ARPAbet (.conll12/.ontonotes/.auto/.parg/.arpabet/.cex)
_CONLL_DOC_RX = re.compile(r"^#begin\s+document\s+\(([^)]+)\)|^ID=([A-Za-z0-9_.-]+)|^<s\s+id=\"([^\"]+)\">")
_CEX_HDR_RX = re.compile(r"^@(Begin|UTF8|Languages|Participants|ID|Media|G|Comment|End)\b(.*)")
_ARPABET_RX = re.compile(r"^([A-Za-z0-9_'().-]+)\s{1,4}([A-Z]{1,3}[0-2]?(?:\s+[A-Z]{1,3}[0-2]?)*)$")


def extract_conll12_ccg_nlp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        dm = _CONLL_DOC_RX.match(s)
        if dm:
            lbl = dm.group(1) or dm.group(2) or dm.group(3)
            _append_anchor(anchors, idx, "section", _slug(f"doc_{lbl}"), s)
            continue
        cm = _CEX_HDR_RX.match(s)
        if cm:
            _append_anchor(anchors, idx, "const", _slug(f"cex_{cm.group(1).lower()}"), s)
            continue
        am = _ARPABET_RX.match(s)
        if am and (not anchors or idx - anchors[-1][0] >= 30):
            _append_anchor(anchors, idx, "block", _slug(f"lex_{am.group(1)}"), s)
    return _anchors_to_events(lines, path, "nlp", anchors, band)


# 4. Debian Packaging & R Environment RC Configs (.quiltrc/.lintianrc/.sbuildrc/.pbuilderrc/.devscripts/.dput/.renviron)
_DEB_SEC_RX = re.compile(r"^\s*\[([A-Za-z0-9_.:/-]+)\]\s*$")
_DEB_KV_RX = re.compile(r"^\s*(?:export\s+)?(\$?[A-Za-z_][A-Za-z0-9_.-]{1,40})\s*[:=]\s*(.+)$")


def extract_debian_renv_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        sm = _DEB_SEC_RX.match(s)
        if sm:
            _append_anchor(anchors, idx, "section", _slug(f"sec_{sm.group(1)}"), s)
            continue
        km = _DEB_KV_RX.match(s)
        if km:
            _append_anchor(anchors, idx, "const", _slug(f"cfg_{km.group(1).lstrip('$')}"), s)
    return _anchors_to_events(lines, path, "debrc", anchors, band)


# 5. MetricsQL/NRQL Observability Queries & VAX/SPC700 Assembly (.metricql/.nrql/.vax/.spc700/.cigar/.hgvs)
_OBS_QL_RX = re.compile(r"^\s*(SELECT|FROM|WHERE|FACET|TIMESERIES|WITH|sum|avg|rate|increase|histogram_quantile|rollup)\b", re.IGNORECASE)
_ASM_LBL_RX = re.compile(r"^\s*(?:([A-Za-z_.$][A-Za-z0-9_.$]{1,48}):|\.(entry|globl|global|text|data|section|org|macro|proc)\s+([A-Za-z0-9_.$]+))")


def extract_metricsql_vax_asm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("#", ";", "//")):
            continue
        am = _ASM_LBL_RX.match(line)
        if am:
            if am.group(1):
                _append_anchor(anchors, idx, "function", _slug(f"lbl_{am.group(1)}"), s)
            else:
                _append_anchor(anchors, idx, "section", _slug(f"{am.group(2)}_{am.group(3)}"), s)
            continue
        qm = _OBS_QL_RX.match(s)
        if qm:
            _append_anchor(anchors, idx, "block", _slug(f"q_{qm.group(1).lower()}_L{idx}"), s)
    return _anchors_to_events(lines, path, "obs_asm", anchors, band)
