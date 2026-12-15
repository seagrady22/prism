"""Skeleton extractors for Tier-82 universal OSS languages (stdlib only):
Common Lisp ASDF System Definitions (`.asd`),
Ada GNAT Project Files (`.gpr`),
Bioinformatics Genomic Annotations (`.gff`, `.gff3`, `.gtf`),
Chess PGN & Go SGF Game Records (`.pgn`, `.sgf`),
and Quarto / R Markdown Computational Notebooks (`.qmd`, `.rmd`).

Expands Prism v12.9 to 396 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_asdf_skeleton",
    "extract_gnat_gpr_skeleton",
    "extract_gff_gtf_skeleton",
    "extract_pgn_sgf_skeleton",
    "extract_quarto_rmd_skeleton",
]


def _emit_chunked(
    events: list[SkeletonEvent],
    lines: Sequence[str],
    path: str,
    st: int,
    en: int,
    kind: str,
    base_lbl: str,
    band: str,
    sig: str,
    unique,
) -> None:
    if en - st + 1 <= 180:
        events.append(_mk(lines, path, st, en, kind, unique(base_lbl, st + 1), band, sig))
        return
    cur, part = st, 1
    while cur <= en:
        ce = min(en, cur + 139)
        csig = sig if part == 1 else _sig_from_line(lines[cur].strip() or base_lbl)
        events.append(_mk(lines, path, cur, ce, kind, unique(f"{base_lbl}_p{part}", cur + 1), band, csig))
        cur = ce + 1
        part += 1


def _fallback_doc_event(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    events: list[SkeletonEvent] = []
    if n:
        sig = next((ln.strip() for ln in lines if ln.strip()), "")
        if sig:
            _emit_chunked(events, lines, path, 0, n - 1, kind, "file_doc", band, _sig_from_line(sig), unique)
    return tuple(events)


def _attach_prefix_doc(lines: Sequence[str], idx: int, floor: int, prefixes: tuple[str, ...]) -> int:
    st = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            break
        if any(s.startswith(p) for p in prefixes):
            st = k
            k -= 1
            continue
        break
    return st


# =============================================================================
# 1. Common Lisp ASDF System Definitions (.asd)
# =============================================================================

_ASD_FORM_RX = re.compile(
    r'^\s*\((?:[A-Za-z0-9_.-]+:)?(defsystem|defpackage|in-package|defmethod|defun|defclass|defvar|defparameter)\s+[\'":#]*([^\s()"]+)',
    re.I,
)
_ASD_KEY_RX = re.compile(r"^\s*:(depends-on|defsystem-depends-on|components|in-order-to|perform)\b", re.I)


def extract_asdf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Common Lisp ASDF (`.asd`): `defpackage`/`in-package`, `defsystem`, `:depends-on`, `:components`, `defmethod`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith(";"):
            continue
        mf = _ASD_FORM_RX.match(ln)
        if mf:
            kw = mf.group(1).lower()
            nm = mf.group(2).strip('"')[:26]
            if kw in ("defpackage", "in-package"):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", f"pkg:{nm}", _sig_from_line(ln)))
            elif kw == "defsystem":
                anchors.append((i, "class", f"defsystem:{nm}", _sig_from_line(ln)))
            elif kw in ("defun", "defmethod"):
                anchors.append((i, "func", f"{kw}:{nm}", _sig_from_line(ln)))
            else:
                anchors.append((i, "const", f"{kw}:{nm}", _sig_from_line(ln)))
            continue
        mk = _ASD_KEY_RX.match(ln)
        if mk:
            k = mk.group(1).lower()
            anchors.append((i, "imports" if "depends" in k else "class", f"asdf:{k}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "asd_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, (";",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, (";",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 2. Ada GNAT Project Files (.gpr)
# =============================================================================

_GPR_IMP_RX = re.compile(r"^\s*(?:limited\s+)?with\s+", re.I)
_GPR_DECL_RX = re.compile(
    r"^\s*(?:(?:abstract|standard|library|aggregate(?:\s+library)?|configuration)\s+)*(project|package|type)\s+([A-Za-z_][A-Za-z0-9_.]*)",
    re.I,
)


def extract_gnat_gpr_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Ada GNAT Project (`.gpr`): `with` imports, `project`, `package Compiler/Binder/Linker`, and `type` declarations."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith("--"):
            continue
        if _GPR_IMP_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "gpr_with", _sig_from_line(ln)))
            continue
        md = _GPR_DECL_RX.match(ln)
        if md:
            kw, nm = md.group(1).lower(), md.group(2)[:26]
            kind = "const" if kw == "type" else ("func" if kw == "package" else "class")
            anchors.append((i, kind, f"{kw}:{nm}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "gpr_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("--",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("--",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 3. Bioinformatics Genomic Annotations (.gff, .gff3, .gtf)
# =============================================================================

_GFF_META_RX = re.compile(r"^##\s*(gff-version|sequence-region|species|genome-build|FASTA)\b")
_GFF_FEAT_RX = re.compile(r"^([^\t#]+)\t[^\t]+\t(gene|region|chromosome|contig|mRNA|transcript|pseudogene|lnc_RNA)\t", re.I)


def extract_gff_gtf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Genomic Annotations (`.gff`, `.gff3`, `.gtf`): `##gff-version`/`##sequence-region` metadata + `gene`/`transcript`/`region` feature blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    last_feat_i = -1000
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s:
            continue
        if _GFF_META_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "gff_meta", _sig_from_line(ln)))
            continue
        if s.startswith("#"):
            continue
        mf = _GFF_FEAT_RX.match(ln)
        if mf and (i - last_feat_i >= 12 or not anchors or anchors[-1][1] == "imports"):
            seqid = mf.group(1).strip()[:16]
            ftype = mf.group(2).lower()
            anchors.append((i, "class", f"{ftype}:{seqid}", _sig_from_line(ln)))
            last_feat_i = i
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="const")
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "gff_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 4. Chess PGN & Go SGF Game Records (.pgn, .sgf)
# =============================================================================

_PGN_EVENT_RX = re.compile(r'^\[Event\s+"([^"]*)"\]')
_SGF_GAME_RX = re.compile(r"^\s*\(;[^\n]*(?:GM\[|PB\[|PW\[|EV\[|GN\[)")


def extract_pgn_sgf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Chess PGN & Go SGF (`.pgn`, `.sgf`): `[Event "..."]` games or SGF `(;GM[...]...)` game trees."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_sgf = path.lower().endswith(".sgf")
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if is_sgf:
            if _SGF_GAME_RX.match(ln):
                anchors.append((i, "class", f"sgf_game_{len(anchors)+1}", _sig_from_line(ln)))
        else:
            me = _PGN_EVENT_RX.match(ln.strip())
            if me:
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", me.group(1)).strip("_")[:24] or f"g{len(anchors)+1}"
                anchors.append((i, "class", f"game:{nm}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="class")
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "game_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("%", ";"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("%", ";")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 5. Quarto & R Markdown Computational Notebooks (.qmd, .rmd)
# =============================================================================

_QMD_HDR_RX = re.compile(r"^(#{1,4})\s+(.+)")
_QMD_CHUNK_RX = re.compile(r"^```\{([A-Za-z0-9_+-]+)(?:[,\s]+([A-Za-z0-9_.-]+))?")


def extract_quarto_rmd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Quarto & R Markdown (`.qmd`, `.rmd`): YAML `---` frontmatter, Markdown headings, and executable ```{r/python/julia} chunks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    i = 0
    in_fence = False
    if lines[0].strip() == "---":
        anchors.append((0, "imports", "yaml_frontmatter", _sig_from_line(lines[0])))
        i = 1
        while i < n and lines[i].strip() not in ("---", "..."):
            i += 1
        i += 1
    while i < n:
        ln = lines[i]
        s = ln.strip()
        mc = _QMD_CHUNK_RX.match(s)
        if not in_fence and mc:
            lang = mc.group(1)
            lbl = (mc.group(2) or f"{lang}_L{i+1}")[:24]
            anchors.append((i, "func", f"chunk:{lbl}", _sig_from_line(ln)))
            in_fence = True
            i += 1
            continue
        if s.startswith("```"):
            in_fence = not in_fence
            i += 1
            continue
        if not in_fence:
            mh = _QMD_HDR_RX.match(ln)
            if mh:
                lvl = len(mh.group(1))
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", mh.group(2).strip()).strip("_")[:26] or f"sec_{i+1}"
                anchors.append((i, "class", f"h{lvl}:{nm}", _sig_from_line(ln)))
        i += 1
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "qmd_preamble", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = max(floor, idx)
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = nxt - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)
