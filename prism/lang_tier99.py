"""Prism Tier-99 polyglot skeleton extractors (477-481: Quantum Chem/mmCIF .gjf/.nw/.cml/.mmcif/.inp, PCB Gerber/Eagle .gtl/.gbl/.gts/.gbs/.lbr/.xln, Bio Stockholm/Clustal .sto/.stockholm/.aln/.clustal/.narrowpeak, GoTmpl/Smarty/Sass/Stylus .gotmpl/.smarty/.blade/.sass/.stylus, TTML/LRC/vCard/EML .ttml/.dfxp/.lrc/.vcard/.eml).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_filled as _anchors_to_events,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_filled as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_qchem_mmcif_skeleton",
    "extract_gerber_eagle_skeleton",
    "extract_stockholm_clustal_skeleton",
    "extract_gotmpl_sass_skeleton",
    "extract_ttml_vcard_eml_skeleton",
]


# 1. Quantum Chemistry & mmCIF (.gjf, .nw, .cml, .mmcif, .inp)
_MMCIF_RE = re.compile(r"^(data_\S+|loop_|_[a-zA-Z0-9_]+\.)")
_QCHEM_BLK_RE = re.compile(r"^\s*(%(?:chk|mem|nproc\w*)|#\w*|\$[A-Z]+|&[A-Z]+|start\s+\S+|geometry\b|basis\b|dft\b|scf\b|task\b|\*\s*xyz\b|![A-Za-z])", re.I)
_CML_TAG_RE = re.compile(r"<\s*(cml|molecule|atomArray|bondArray|propertyList|parameterList)\b", re.I)


def extract_qchem_mmcif_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".mmcif":
        last_cat = ""
        for idx, ln in enumerate(lines):
            m = _MMCIF_RE.match(ln)
            if m:
                tok = m.group(1)
                if tok.startswith("data_") or tok == "loop_":
                    anchors.append((idx + 1, "class", f"cif:{tok[:30]}", ln.strip()))
                    last_cat = ""
                elif tok != last_cat:
                    anchors.append((idx + 1, "const", f"cif:{tok.rstrip('.')[:30]}", ln.strip()))
                    last_cat = tok
    elif ext == ".cml":
        for idx, ln in enumerate(lines):
            m = _CML_TAG_RE.search(ln)
            if m and len(anchors) < 100:
                anchors.append((idx + 1, "class", f"cml:{m.group(1)}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _QCHEM_BLK_RE.match(ln)
            if m and len(anchors) < 100:
                tok = m.group(1).strip().split()[0].lstrip("%#$&*!")[:28]
                anchors.append((idx + 1, "func" if tok.lower() in ("task", "scf", "dft") else "class", f"qc:{tok or idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "chem", band=band))


# 2. PCB Gerber / Eagle / Excellon (.gtl, .gbl, .gts, .gbs, .lbr, .xln)
_GERB_RE = re.compile(r"^(%FS|%MO|%AD|%AM|%LP|G04|M48|T\d+C|%)")
_EAGLE_RE = re.compile(r"<\s*(eagle|drawing|library|packages|package|symbols|symbol|devicesets|deviceset)\b([^>]*)>")
_NAME_RE = re.compile(r'\bname="([^"]+)"')


def extract_gerber_eagle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".lbr":
        for idx, ln in enumerate(lines):
            m = _EAGLE_RE.search(ln)
            if m and len(anchors) < 100:
                tag = m.group(1)
                nm = _NAME_RE.search(m.group(2))
                lbl = f"{tag}:{nm.group(1)[:26]}" if nm else tag
                anchors.append((idx + 1, "class", f"eagle:{lbl}", ln.strip()))
    else:
        last_kind = ""
        for idx, ln in enumerate(lines):
            m = _GERB_RE.match(ln)
            if m and len(anchors) < 80:
                tok = m.group(1)[:6]
                if tok != last_kind:
                    anchors.append((idx + 1, "const", f"pcb:{tok}", ln.strip()))
                    last_kind = tok
    return tuple(_anchors_to_events(path, lines, anchors, "pcb", band=band))


# 3. Bioinformatics Stockholm / Clustal / NarrowPeak (.sto, .stockholm, .aln, .clustal, .narrowpeak)
_STO_RE = re.compile(r"^(#\s*STOCKHOLM|#=GF\s+\S+|#=GC\s+\S+|//|CLUSTAL\b)")


def extract_stockholm_clustal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    last_tag = ""
    for idx, ln in enumerate(lines):
        m = _STO_RE.match(ln)
        if m and len(anchors) < 100:
            tag = m.group(1).split()[0]
            if tag != last_tag or tag in ("#", "CLUSTAL", "//"):
                kind = "imports" if "STOCKHOLM" in ln or tag == "CLUSTAL" else "const"
                anchors.append((idx + 1, kind, f"msa:{tag.lstrip('#=') or 'end'}", ln.strip()))
                last_tag = tag
    return tuple(_anchors_to_events(path, lines, anchors, "msa", band=band))


# 4. Go-Template / Smarty / Blade / Indented Sass / Stylus (.gotmpl, .smarty, .blade, .sass, .stylus)
_GOTMPL_RE = re.compile(r"\{\{-?\s*(define|block|template)\s+\"([^\"]+)\"")
_SMARTY_RE = re.compile(r"\{\s*(function|block|include|extends)\b([^}]*)\}")
_BLADE_RE = re.compile(
    r"(?:^\s*@(extends|section|yield|include|component|slot|php|push|stack|livewire|props|foreach|if)\b|"
    r"^\s*<(x-[a-z0-9:._-]+)\b)",
    re.I,
)
_SASS_RE = re.compile(r"^(@import|@use|@forward|@mixin|@function|=|\+|%[A-Za-z_]|[.#][A-Za-z_][A-Za-z0-9_-]*|[a-z][a-z0-9_-]*\s*\()")


def extract_gotmpl_sass_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = ".blade" if path.lower().endswith(".blade.php") else ("." + path.lower().rsplit(".", 1)[-1] if "." in path else "")
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".gotmpl":
        for idx, ln in enumerate(lines):
            m = _GOTMPL_RE.search(ln)
            if m:
                kw, nm = m.group(1), m.group(2)[:32]
                anchors.append((idx + 1, "func" if kw in ("define", "block") else "imports", f"tmpl:{nm}", ln.strip()))
    elif ext == ".blade":
        for idx, ln in enumerate(lines):
            if len(anchors) >= 80:
                break
            m = _BLADE_RE.search(ln)
            if m:
                kw = (m.group(1) or m.group(2)).lower()
                kind = "imports" if kw in ("extends", "include") else ("func" if kw in ("section", "component", "slot", "php") else "block")
                anchors.append((idx + 1, kind, f"blade:{kw}:L{idx+1}", ln.strip()))
    elif ext == ".smarty":
        for idx, ln in enumerate(lines):
            m = _SMARTY_RE.search(ln)
            if m and len(anchors) < 100:
                kw = m.group(1)
                anchors.append((idx + 1, "imports" if kw in ("include", "extends") else "func", f"tpl:{kw}:L{idx+1}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            if _SASS_RE.match(ln) and len(anchors) < 100:
                s = ln.strip()
                kind = "imports" if s.startswith(("@import", "@use", "@forward")) else ("func" if s.startswith(("@mixin", "@function", "=")) else "class")
                tok = s.split()[0][:28]
                anchors.append((idx + 1, kind, f"style:{tok}", s))
    return tuple(_anchors_to_events(path, lines, anchors, "tplstyle", band=band))


# 5. TTML / DFXP / LRC / vCard / EML (.ttml, .dfxp, .lrc, .vcard, .eml)
_TTML_RE = re.compile(r"<\s*(tt|head|styling|layout|body|div)\b", re.I)
_VCARD_RE = re.compile(r"^(BEGIN:VCARD|FN:|N:|ORG:|From:|To:|Subject:|Date:|MIME-Version:)", re.I)
_LRC_META_RE = re.compile(r"^\[(ti|ar|al|by|offset):")


def extract_ttml_vcard_eml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".ttml", ".dfxp"):
        for idx, ln in enumerate(lines):
            m = _TTML_RE.search(ln)
            if m and len(anchors) < 80:
                anchors.append((idx + 1, "class", f"ttml:{m.group(1).lower()}", ln.strip()))
    elif ext == ".lrc":
        for idx, ln in enumerate(lines):
            m = _LRC_META_RE.match(ln)
            if m:
                anchors.append((idx + 1, "doc", f"lrc:{m.group(1)}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _VCARD_RE.match(ln)
            if m and len(anchors) < 80:
                anchors.append((idx + 1, "const", f"msg:{m.group(1).rstrip(':').lower()}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "media_msg", band=band))
