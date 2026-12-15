"""Prism Tier-217 zero-dependency skeleton extractors (#1067-#1071 -> 1,071 Universal Languages, Prism v26.4):
1. Noir ZK, Reach & EVM LLL Smart-Contract Langs (.noir/.reach/.lll, #1067)
2. Probabilistic Programming DSLs (.webppl/.church/.anglican/.hakaru/.dice/.psi, #1068)
3. CafeOBJ Algebraic Spec & Mozart/Oz Constraint Lang (.cafeobj/.mozart, #1069)
4. Linux Kernel Module Symvers & AMPL/OSR Solver Specs (.symvers/.nl/.osr, #1070)
5. Full-Name Alt Source Extensions (.pascal/.modula/.smalltalk/.ocaml/.crystal/.vlang/.spitbol, #1071)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "NOIR_REACH_LLL_SUFFIXES",
    "PPL_PROBABILISTIC_SUFFIXES",
    "CAFEOBJ_MOZART_SUFFIXES",
    "SYMVERS_AMPL_NL_SUFFIXES",
    "FULLNAME_ALT_SRC_SUFFIXES",
    "extract_noir_reach_lll_skeleton",
    "extract_ppl_probabilistic_skeleton",
    "extract_cafeobj_mozart_skeleton",
    "extract_symvers_ampl_nl_skeleton",
    "extract_fullname_alt_src_skeleton",
]

NOIR_REACH_LLL_SUFFIXES: frozenset[str] = frozenset({
    ".noir", ".reach", ".lll",
})

PPL_PROBABILISTIC_SUFFIXES: frozenset[str] = frozenset({
    ".webppl", ".church", ".anglican", ".hakaru", ".dice", ".psi",
})

CAFEOBJ_MOZART_SUFFIXES: frozenset[str] = frozenset({
    ".cafeobj", ".mozart",
})

SYMVERS_AMPL_NL_SUFFIXES: frozenset[str] = frozenset({
    ".symvers", ".nl", ".osr",
})

FULLNAME_ALT_SRC_SUFFIXES: frozenset[str] = frozenset({
    ".pascal", ".modula", ".smalltalk", ".ocaml", ".crystal", ".vlang", ".spitbol",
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


_NOIR_RX = re.compile(
    r"^\s*(?:(?:pub\s+)?(?:unconstrained\s+)?(fn|struct|trait|impl|mod)\s+([A-Za-z_]\w*)|"
    r"(?:export\s+)?const\s+([A-Za-z_]\w*)\s*=\s*Reach\.App|"
    r"\(\s*(def|seq|returnlll)\s+([A-Za-z0-9_-]+))"
)
_PPL_RX = re.compile(
    r"^\s*(?:(?:var|const|function|def|fun)\s+([A-Za-z_]\w*)\s*(?:=\s*function|\()|"
    r"\(\s*(define|defquery|defm|defn)\s+\(?([A-Za-z0-9_!?-]+)|"
    r"([A-Za-z_]\w*)\s*::\s*.+|"
    r"def\s+([A-Za-z_]\w*)\s*\()"
)
_CAFE_RX = re.compile(
    r"^\s*(?:(mod[!*]?|module|open|functor|class|proc|fun)\s+([A-Za-z0-9_.-]+)|"
    r"(op|bop|pred|eq|ceq|trans)\s+([^:=]+))"
)
_SYM_RX = re.compile(
    r"^\s*(?:0x[0-9a-fA-F]+\s+([A-Za-z_]\w+)\s+([^\s]+)|"
    r"([gCOFVrxbSkJ])\s*(\d+.*)|"
    r"<(optimization|variables|objectives|constraints)\b)"
)
_ALT_RX = re.compile(
    r"^\s*(?:(?:pub\s+)?(program|unit|module|class|struct|interface|enum|procedure|function|def|fn|let\s+rec|let|val)\s+([A-Za-z_]\w*)|"
    r"([A-Za-z_]\w*)\s+subclass:\s*#([A-Za-z_]\w*)|"
    r"([A-Za-z_]\w*)\s+([A-Za-z_]\w*)\s*=)",
    re.I,
)


def extract_noir_reach_lll_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "noir"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _NOIR_RX.match(ln)
        if m:
            if m.group(1):
                kind = "class" if m.group(1) in ("struct", "trait", "impl", "mod") else "func"
                anchors.append((i, kind, f"{m.group(1)}_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "class", f"app_{_slug(m.group(3))}", ln))
            else:
                anchors.append((i, "func", f"{m.group(4)}_{_slug(m.group(5))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_ppl_probabilistic_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "webppl"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _PPL_RX.match(ln)
        if m:
            nm = m.group(1) or m.group(3) or m.group(4) or m.group(5) or f"model_L{i}"
            anchors.append((i, "func", f"ppl_{_slug(nm)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_cafeobj_mozart_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cafeobj"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _CAFE_RX.match(ln)
        if m:
            if m.group(1):
                kw = m.group(1).rstrip("!*")
                kind = "class" if kw in ("mod", "module", "functor", "class") else "func"
                anchors.append((i, kind, f"{kw}_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "func", f"{m.group(3)}_{_slug(m.group(4)[:24])}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_symvers_ampl_nl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "symvers"
    anchors: list[tuple[int, str, str, str]] = []
    seen_mod: set[str] = set()
    for i, ln in enumerate(lines, 1):
        m = _SYM_RX.match(ln)
        if m:
            if m.group(1):
                mod = m.group(2)
                if mod not in seen_mod or len(anchors) < 40:
                    seen_mod.add(mod)
                    anchors.append((i, "const", f"sym_{_slug(m.group(1))}", ln))
            elif m.group(3):
                anchors.append((i, "block", f"nl_{m.group(3)}_L{i}", ln))
            else:
                anchors.append((i, "block", f"osr_{m.group(4)}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_fullname_alt_src_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "pascal"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _ALT_RX.match(ln)
        if m:
            if m.group(1):
                kw = m.group(1).lower().replace(" ", "_")
                kind = "class" if kw in ("program", "unit", "module", "class", "struct", "interface", "enum") else "func"
                anchors.append((i, kind, f"{kw}_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "class", f"cls_{_slug(m.group(4))}", ln))
            else:
                anchors.append((i, "const", f"def_{_slug(m.group(5))}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
