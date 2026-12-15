"""Prism Tier-229 zero-dependency skeleton extractors (#1127-#1131 -> 1,131 Universal Languages, Prism v27.6):
1. Yocto Wic Image Kickstart & Groff Macro Specs (.wks/.wic/.tmac/.tr/.groffrc, #1127)
2. Octo CHIP-8 & Retro CPU Assembly Specs (.8o/.o8/.octo/.8080/.8086/.68000/.subleq/.xa65, #1128)
3. Bioinformatics FOFN, Pileup & Genomic Run Specs (.fofn/.pileup/.mpileup/.rfa, #1129)
4. LuaMetaTeX, Gregorio/Music & Adobe Glyph Specs (.agl/.lmt/.xym/.gtex/.mus, #1130)
5. Emacs Lisp Data, Readline & Ghostty Terminal Specs (.eld/.readline/.ghostty, #1131)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "YOCTO_WIC_GROFF_SUFFIXES",
    "OCTO_RETRO_ASM_SUFFIXES",
    "BIO_FOFN_PILEUP_SUFFIXES",
    "LUAMETATEX_GLYPH_MUS_SUFFIXES",
    "EMACS_DATA_GHOSTTY_SUFFIXES",
    "extract_yocto_wic_groff_skeleton",
    "extract_octo_retro_asm_skeleton",
    "extract_bio_fofn_pileup_skeleton",
    "extract_luametatex_glyph_mus_skeleton",
    "extract_emacs_data_ghostty_skeleton",
]

YOCTO_WIC_GROFF_SUFFIXES: frozenset[str] = frozenset({
    ".wks", ".wic", ".tmac", ".tr", ".groffrc",
})

OCTO_RETRO_ASM_SUFFIXES: frozenset[str] = frozenset({
    ".8o", ".o8", ".octo", ".8080", ".8086", ".68000", ".subleq", ".xa65",
})

BIO_FOFN_PILEUP_SUFFIXES: frozenset[str] = frozenset({
    ".fofn", ".pileup", ".mpileup", ".rfa",
})

LUAMETATEX_GLYPH_MUS_SUFFIXES: frozenset[str] = frozenset({
    ".agl", ".lmt", ".xym", ".gtex", ".mus",
})

EMACS_DATA_GHOSTTY_SUFFIXES: frozenset[str] = frozenset({
    ".eld", ".readline", ".ghostty",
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


_WIC_GROFF_RX = re.compile(
    r"^(?:(part|bootloader|include|short-description|long-description)\b\s*(.*)|"
    r"\.\s*(de1?|am1?|ds1?|as1?|nr|ig|mso|so|if|ie|while|char|fchar|schar|tr|class|sty|fam|defcolor|box|ev|rm|rn|als)\s+([^\s\\]+))"
)


def extract_yocto_wic_groff_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "wks"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", '.\\"', "'\\\"")):
            continue
        m = _WIC_GROFF_RX.match(s)
        if m:
            if m.group(1):
                kw = m.group(1)
                rest = (m.group(2) or "").split()[0] if (m.group(2) or "").split() else f"L{i}"
                kind = "block" if kw in ("part", "bootloader") else "const"
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{rest}", f"L{i}"), s)
            else:
                req = m.group(3)
                sym = m.group(4)
                kind = "func" if req.startswith(("de", "am")) else ("const" if req.startswith(("ds", "as", "nr")) else "block")
                _append_anchor(anchors, i, kind, _slug(f"{req}_{sym}", f"L{i}"), s)
    return _anchors_to_events(lines, path, ext, anchors, band)


_OCTO_ASM_RX = re.compile(
    r"^(?::(macro|const|alias|calc|org|stringmode|breakpoint|monitor|proto|next|unpack|assert|include)\s+([A-Za-z0-9_.-]+)|"
    r":\s+([A-Za-z_][A-Za-z0-9_.-]*)|"
    r"([A-Za-z_.$][A-Za-z0-9_.$]*)\s*:\s*(?:$|;.*|\S.*)|"
    r"\s*(?:\.?)(org|equ|macro|proc|section|segment|text|data|bss|global|extern|include)\b\s*([^\s;]*))",
    re.I,
)


def extract_octo_retro_asm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "8o"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        s = ln.rstrip()
        st = s.strip()
        if not st or st.startswith(("#", ";", "//", "*")):
            continue
        m = _OCTO_ASM_RX.match(s)
        if m:
            if m.group(1):
                kw, nm = m.group(1).lower(), m.group(2)
                kind = "func" if kw in ("macro", "proto") else ("const" if kw in ("const", "alias", "calc", "org") else "block")
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{nm}", f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "func", _slug(m.group(3), f"L{i}"), st)
            elif m.group(4) and not s[0].isspace():
                _append_anchor(anchors, i, "func", _slug(m.group(4), f"L{i}"), st)
            elif m.group(5):
                kw = m.group(5).lower()
                nm = m.group(6) or f"L{i}"
                kind = "func" if kw in ("macro", "proc") else ("const" if kw in ("equ", "org") else "block")
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{nm}", f"L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_BIO_FOFN_RX = re.compile(
    r"^(?:>([A-Za-z0-9_.:|-]+)|"
    r"([A-Za-z0-9_.:|-]+)\t(\d+)\t([ACGTNacgtn*])\t(\d+)|"
    r"([^\s#]+\.(?:bam|cram|sam|fastq|fq|fasta|fa|fna|h5|subreads|vcf|bcf|bed|gz|pbi|rfa))(?:\s|$)|"
    r"(?:@|#)([A-Za-z0-9_.-]+)\s*[:=\t]\s*(.+))"
)


def extract_bio_fofn_pileup_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "fofn"
    anchors: list[tuple[int, str, str, str]] = []
    last_chrom = ""
    for i, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s:
            continue
        m = _BIO_FOFN_RX.match(s)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "block", _slug(m.group(1), f"seq_L{i}"), s)
            elif m.group(2):
                chrom = m.group(2)
                if chrom != last_chrom or not anchors or (i - anchors[-1][0]) >= 100:
                    last_chrom = chrom
                    _append_anchor(anchors, i, "block", _slug(f"{chrom}_{m.group(3)}", f"L{i}"), s)
            elif m.group(6):
                base = os.path.basename(m.group(6))
                _append_anchor(anchors, i, "const", _slug(base, f"f_L{i}"), s)
            elif m.group(7):
                _append_anchor(anchors, i, "const", _slug(m.group(7), f"hdr_L{i}"), s)
    return _anchors_to_events(lines, path, ext, anchors, band)


_LMT_GLYPH_RX = re.compile(
    r"^(?:local\s+function\s+([A-Za-z0-9_.:]+)|"
    r"function\s+([A-Za-z0-9_.:]+)|"
    r"([A-Za-z0-9_.]+)\s*=\s*(?:function\b|\{)|"
    r"\\(def|gdef|edef|xdef|newcommand|renewcommand|start[A-Za-z]+|Gre[A-Za-z]+|setstaffs|generalsignature)\b\s*([\\A-Za-z0-9_{}]*)|"
    r"([A-Za-z0-9_.]+);([0-9A-Fa-f]{4,6}(?:\s+[0-9A-Fa-f]{4,6})*)\s*$)"
)


def extract_luametatex_glyph_mus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "lmt"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("--", "%", "#")):
            continue
        m = _LMT_GLYPH_RX.match(s)
        if m:
            if m.group(1) or m.group(2):
                _append_anchor(anchors, i, "func", _slug(m.group(1) or m.group(2), f"fn_L{i}"), s)
            elif m.group(3):
                kind = "func" if "function" in s else "const"
                _append_anchor(anchors, i, kind, _slug(m.group(3), f"tbl_L{i}"), s)
            elif m.group(4):
                cmd = m.group(4)
                arg = m.group(5) or f"L{i}"
                kind = "func" if cmd in ("def", "gdef", "edef", "xdef", "newcommand", "renewcommand") else "block"
                _append_anchor(anchors, i, kind, _slug(f"{cmd}_{arg}", f"L{i}"), s)
            elif m.group(6):
                _append_anchor(anchors, i, "const", _slug(f"{m.group(6)}_{m.group(7).split()[0]}", f"L{i}"), s)
    return _anchors_to_events(lines, path, ext, anchors, band)


_ELD_GHOSTTY_RX = re.compile(
    r"^(?:\(\s*(defun|defvar|defconst|defcustom|cl-defstruct|provide|require|register-definition-prefixes|autoload|package-desc|:[A-Za-z0-9_-]+)\s+([^\s()]+)|"
    r"\$(if|else|endif|include)\b\s*(.*)|"
    r"(set)\s+([A-Za-z0-9_-]+)\s+(.+)|"
    r"([A-Za-z0-9_-]+)\s*=\s*(.+)|"
    r"(\"[^\"]+\")\s*:\s*(.+))"
)


def extract_emacs_data_ghostty_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ghostty"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", ";")):
            continue
        m = _ELD_GHOSTTY_RX.match(s)
        if m:
            if m.group(1):
                kw, nm = m.group(1), m.group(2)
                kind = "func" if kw in ("defun", "autoload") else ("class" if kw == "cl-defstruct" else "const")
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{nm}", f"L{i}"), s)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(3)}_{m.group(4) or i}", f"L{i}"), s)
            elif m.group(5):
                _append_anchor(anchors, i, "const", _slug(m.group(6), f"set_L{i}"), s)
            elif m.group(8):
                _append_anchor(anchors, i, "const", _slug(m.group(8), f"cfg_L{i}"), s)
            elif m.group(10):
                _append_anchor(anchors, i, "const", _slug(m.group(11), f"bind_L{i}"), s)
    return _anchors_to_events(lines, path, ext, anchors, band)
