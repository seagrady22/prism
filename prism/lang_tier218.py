"""Prism Tier-218 zero-dependency skeleton extractors (#1072-#1076 -> 1,076 Universal Languages, Prism v26.5):
1. Econometrics & SEM Model Specs (.mplus/.limdep/.nlogit/.shazam, #1072)
2. Unix ed Scripts, Coarray Fortran & Boron/Io (.ed/.caf/.boron/.iol, #1073)
3. Babashka, TVM, PyMC & Turing DSL Specs (.babashka/.tvm/.pymc/.turing, #1074)
4. Dataflow & Functional Array Langs (.id/.singleassignment/.sepia, #1075)
5. ACPI AML Source, Verilog-VV & EFT Specs (.aml/.vv/.eft, #1076)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "MPLUS_LIMDEP_SEM_SUFFIXES",
    "ED_CAF_BORON_IOL_SUFFIXES",
    "BABASHKA_TVM_PYMC_SUFFIXES",
    "ID_SAC_SEPIA_SUFFIXES",
    "AML_VV_EFT_SUFFIXES",
    "extract_mplus_limdep_sem_skeleton",
    "extract_ed_caf_boron_iol_skeleton",
    "extract_babashka_tvm_pymc_skeleton",
    "extract_id_sac_sepia_skeleton",
    "extract_aml_vv_eft_skeleton",
]

MPLUS_LIMDEP_SEM_SUFFIXES: frozenset[str] = frozenset({
    ".mplus", ".limdep", ".nlogit", ".shazam",
})

ED_CAF_BORON_IOL_SUFFIXES: frozenset[str] = frozenset({
    ".ed", ".caf", ".boron", ".iol",
})

BABASHKA_TVM_PYMC_SUFFIXES: frozenset[str] = frozenset({
    ".babashka", ".tvm", ".pymc", ".turing",
})

ID_SAC_SEPIA_SUFFIXES: frozenset[str] = frozenset({
    ".id", ".singleassignment", ".sepia",
})

AML_VV_EFT_SUFFIXES: frozenset[str] = frozenset({
    ".aml", ".vv", ".eft",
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
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if not anchors:
        return _chunk_fallback(lines, path, prefix, band)
    dedup: list[tuple[int, str, str, str]] = []
    seen_ln: set[int] = set()
    for ln, kind, name, sig in sorted(anchors, key=lambda x: x[0]):
        if 1 <= ln <= n and ln not in seen_ln:
            seen_ln.add(ln)
            dedup.append((ln, kind, name, sig))
    if not dedup:
        return _chunk_fallback(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    used: set[str] = set()
    if dedup[0][0] > 1:
        end0 = dedup[0][0] - 1
        sig0 = next((lines[k - 1].strip() for k in range(1, end0 + 1) if lines[k - 1].strip()), f"{prefix} header")
        out.append(_make_ev(lines, path, "block", f"{prefix}:header_L1", 1, end0, sig0, band))
    for idx, (ln, kind, name, sig) in enumerate(dedup):
        nxt = dedup[idx + 1][0] - 1 if idx + 1 < len(dedup) else n
        end = max(ln, nxt)
        cur = ln
        part = 0
        while cur <= end:
            ce = min(end, cur + max_span - 1)
            base_id = f"{prefix}:{name}" if part == 0 else f"{prefix}:{name}_p{part + 1}"
            eid = base_id if base_id not in used else f"{base_id}_L{cur}"
            used.add(eid)
            s_txt = sig if part == 0 else f"{sig} (part {part + 1})"
            out.append(_make_ev(lines, path, kind, eid, cur, ce, s_txt, band))
            cur = ce + 1
            part += 1
    return tuple(out)


_SEM_RX = re.compile(
    r"^\s*(?:(TITLE|DATA|VARIABLE|DEFINE|ANALYSIS|MODEL|OUTPUT|SAVEDATA|PLOT|MONTECARLO)\s*:|"
    r"(PROBIT|LOGIT|REGRESS|NLOGIT|OLS|SAMPLE|CREATE|READ)\s*[;(])",
    re.I,
)
_ED_RX = re.compile(
    r"^\s*(?:(?:program|module|subroutine|function)\s+([A-Za-z_]\w*)|"
    r"([A-Za-z_]\w*)\s*:=\s*(?:Object\s+clone|method\b)|"
    r"([A-Za-z_]\w*):\s*func\s*\[|"
    r"(\d+(?:,\d+)?|\$|%)([acdgijmnpqrstw])(?:\s|/|$))",
    re.I,
)
_BB_RX = re.compile(
    r"^\s*(?:\(\s*(defn-?|defmacro|ns|defrecord|deftype)\s+([A-Za-z0-9_.*+-]+)|"
    r"@(?:T\.prim_func|R\.function|model)\b|"
    r"(?:def|function|class)\s+([A-Za-z_]\w*))"
)
_IDSAC_RX = re.compile(
    r"^\s*(?:(?:export\s+|inline\s+)?(def|function|module|class|type)\s+([A-Za-z_]\w*)|"
    r"([A-Za-z_]\w*)\s+[A-Za-z_]\w*\s*\([^)]*\)\s*\{)"
)
_AML_RX = re.compile(
    r"^\s*(?:(DefinitionBlock|Scope|Device|Method|OperationRegion|Field|Name)\s*\(\s*\"?([A-Za-z0-9_.\\-]+)|"
    r"(module|fn|struct|interface|enum)\s+([A-Za-z_]\w*)|"
    r"\[([A-Za-z0-9_./-]+)\])"
)


def extract_mplus_limdep_sem_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "mplus"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _SEM_RX.match(ln)
        if m:
            sec = (m.group(1) or m.group(2) or "sec").lower()
            anchors.append((i, "block", f"sem_{sec}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_ed_caf_boron_iol_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ed"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _ED_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "func", f"caf_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "func", f"io_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "func", f"boron_{_slug(m.group(3))}", ln))
            else:
                anchors.append((i, "block", f"ed_{m.group(5)}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_babashka_tvm_pymc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "babashka"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _BB_RX.match(ln)
        if m:
            if m.group(1):
                kind = "class" if m.group(1) in ("ns", "defrecord", "deftype") else "func"
                anchors.append((i, kind, f"{m.group(1)}_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "func", f"fn_{_slug(m.group(3))}", ln))
            else:
                anchors.append((i, "func", f"ann_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_id_sac_sepia_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "id"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _IDSAC_RX.match(ln)
        if m:
            if m.group(1):
                kind = "class" if m.group(1) in ("module", "class", "type") else "func"
                anchors.append((i, kind, f"{m.group(1)}_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "func", f"fn_{_slug(m.group(3))}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_aml_vv_eft_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "aml"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _AML_RX.match(ln)
        if m:
            if m.group(1):
                kind = "class" if m.group(1) in ("DefinitionBlock", "Scope", "Device") else "func"
                anchors.append((i, kind, f"{m.group(1).lower()}_{_slug(m.group(2))}", ln))
            elif m.group(3):
                kind = "class" if m.group(3) in ("module", "struct", "interface", "enum") else "func"
                anchors.append((i, kind, f"{m.group(3)}_{_slug(m.group(4))}", ln))
            else:
                anchors.append((i, "block", f"sec_{_slug(m.group(5))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
