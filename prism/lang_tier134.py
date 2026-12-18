"""Prism Tier-134 polyglot skeleton extractors (652-656: Podman Quadlet / CoreOS Butane-Ignition / Cloud-Init / U-Boot .container/.kube/.butane/.ignition/.cloudinit/.uenv, Java-JTE / Pebble / Phalcon-Volt / Smarty-Go Templates .jte/.peb/.volt/.tpl/.eta_html/.eta_js, Music Notation Gregorian-GABC / PMX / Mup / Humdrum / LilyPond-Book .gabc/.pmx/.mup/.humdrum/.lytex, Geospatial & Meteorology Unidata-NcML / CityGML / LandXML / GrADS .ncml/.citygml/.landxml/.ifcxml/.fgdc/.grads, Compiler IRs GCC-GIMPLE / GHC-Core-STG / S-Expr .gim/.core_hs/.stg/.s_expr/.wat2/.bc_ll).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    build_from_anchors as _build_from_anchors,
    clean_ident as _clean_ident,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_compact as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_quadlet_butane_cloudinit_sys_skeleton",
    "extract_jte_pebble_volt_tpl_web_skeleton",
    "extract_gabc_pmx_humdrum_music_skeleton",
    "extract_ncml_citygml_landxml_geo_skeleton",
    "extract_gimple_ghc_stg_compiler_ir_skeleton",
]

TIER134_SUFFIXES = (
    ".container", ".kube", ".butane", ".ignition", ".cloudinit", ".uenv",
    ".jte", ".peb", ".volt", ".tpl", ".eta_html", ".eta_js",
    ".gabc", ".pmx", ".mup", ".humdrum", ".lytex",
    ".ncml", ".citygml", ".landxml", ".ifcxml", ".fgdc", ".grads",
    ".gim", ".core_hs", ".stg", ".s_expr", ".wat2", ".bc_ll",
)


# 652: Podman Quadlet / CoreOS Butane-Ignition / Cloud-Init / U-Boot (.container/.kube/.butane/.ignition/.cloudinit/.uenv)
_QUADLET_RE = re.compile(
    r"^(?:"
    r"\s*\[([A-Za-z][A-Za-z0-9_-]*)\]\s*$"
    r"|([a-zA-Z_][a-zA-Z0-9_-]*):\s*$"
    r"|\s*-\s*(?:name|path|id)\s*:\s*[\"']?([^\n\"'#]+)"
    r"|([A-Za-z_][A-Za-z0-9_]*)=(.+)"
    r")"
)


def extract_quadlet_butane_cloudinit_sys_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", ";")):
            continue
        m = _QUADLET_RE.match(ln)
        if m:
            if m.group(1):
                anchors.append((idx, "class", f"unit:{_clean_ident(m.group(1))}", st))
            elif m.group(2):
                anchors.append((idx, "class", f"cfg:{_clean_ident(m.group(2))}", st))
            elif m.group(3):
                anchors.append((idx, "function", f"item:{_clean_ident(m.group(3))}", st))
            elif m.group(4):
                if anchors and idx - anchors[-1][0] < 4:
                    continue
                anchors.append((idx, "const", f"env:{_clean_ident(m.group(4))}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "sys_unit", band=band))


# 653: Java-JTE / Pebble / Phalcon-Volt / Go-Helm-Smarty Templates (.jte/.peb/.volt/.tpl/.eta_html/.eta_js)
_TPL_WEB_RE = re.compile(
    r"^\s*(?:"
    r"@(param|import|template|for|if)\b([^\n]*)"
    r"|\{\{-?\s*(?:define|block|template)\s+[\"']([^\"']+)[\"']"
    r"|\{%\s*(?:block|macro|extends|include|import)\s+([A-Za-z0-9_\"'./-]+)"
    r"|\{\s*(?:block|function)\s+(?:name=)?[\"']?([A-Za-z0-9_.-]+)"
    r")"
)


def extract_jte_pebble_volt_tpl_web_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("<!--", "{#", "{{/*")):
            continue
        m = _TPL_WEB_RE.match(ln)
        if m:
            if m.group(1):
                if m.group(1) in ("for", "if"):
                    continue
                nm = (m.group(2) or m.group(1)).strip().split()[-1].rstrip(";")
                anchors.append((idx, "function", f"jte:{_clean_ident(nm)}", st))
            else:
                raw = m.group(3) or m.group(4) or m.group(5) or f"L{idx}"
                anchors.append((idx, "function", f"tpl:{_clean_ident(raw)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "web_tpl", band=band))


# 654: Music Notation Gregorian-GABC / PMX / Mup / Humdrum / LilyPond-Book (.gabc/.pmx/.mup/.humdrum/.lytex)
_MUSIC_GABC_RE = re.compile(
    r"^(?:"
    r"(name|gabc-copyright|score-copyright|office-part|occasion|meter|commentary|arranger|mode|initial-style|annotation)\s*:\s*([^;]+)"
    r"|%%\s*$"
    r"|\s*(?:score|staff|voice|header|footer|music|define)\b([^\n]*)"
    r"|\\begin\{(lilypond|document|section)\}"
    r"|\*\*(kern|recip|pitch|text|harm)\b"
    r")",
    re.IGNORECASE,
)


def extract_gabc_pmx_humdrum_music_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or (st != "%%" and st.startswith(("%", "!!", "//"))):
            continue
        m = _MUSIC_GABC_RE.match(ln)
        if m:
            if m.group(1):
                anchors.append((idx, "const", f"gabc:{_clean_ident(m.group(1))}", st))
            elif st == "%%":
                anchors.append((idx, "function", "gabc:chant_body", st))
            elif m.group(4):
                anchors.append((idx, "class", f"lytex:{_clean_ident(m.group(4))}", st))
            elif m.group(5):
                anchors.append((idx, "class", f"hum:{_clean_ident(m.group(5))}", st))
            else:
                kw = st.split()[0]
                anchors.append((idx, "class", f"mus:{_clean_ident(kw)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "music_not", band=band))


# 655: Geospatial & Meteorology Unidata-NcML / CityGML / LandXML / GrADS (.ncml/.citygml/.landxml/.ifcxml/.fgdc/.grads)
_GEO_NCML_RE = re.compile(
    r"^\s*(?:"
    r"<(?:netcdf|dimension|variable|attribute|aggregation|group|CityModel|cityObjectMember|Building|LandXML|Alignments|Alignment|Surfaces|Surface|Parcels|ifcXML|metadata)\b(?:[^>]*?(?:name|id|gml:id|type)=\"([^\"]+)\")?"
    r"|(DSET|TITLE|UNDEF|XDEF|YDEF|ZDEF|TDEF|VARS|ENDVARS)\b([^\n]*)"
    r")"
)


def extract_ncml_citygml_landxml_geo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("<!--", "<?", "*")):
            continue
        m = _GEO_NCML_RE.match(ln)
        if m:
            if m.group(2):
                anchors.append((idx, "const", f"grads:{_clean_ident(m.group(2))}", st))
            else:
                tag = st.lstrip("<").split()[0].rstrip(">/")
                nm = m.group(1) or f"{tag}_L{idx}"
                anchors.append((idx, "class", f"geo:{_clean_ident(nm)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "geo_xml", band=band))


# 656: Compiler IRs GCC-GIMPLE / GHC-Core-STG / S-Expr (.gim/.core_hs/.stg/.s_expr/.wat2/.bc_ll)
_COMP_IR_RE = re.compile(
    r"^(?:"
    r"([A-Za-z_$.][A-Za-z0-9_$.]*)\s*\([^)]*\)\s*(?:\{|$)"
    r"|([A-Za-z_][A-Za-z0-9_.$']*)\s*::\s*(.+)"
    r"|([A-Za-z_][A-Za-z0-9_.$']*)\s*=\s*(?:\\|SAT_FUN|FUN|THUNK|CON|CAF)\b"
    r"|\(\s*(?:module|func|define|def|defun)\s+([A-Za-z0-9_$.-]+)"
    r")"
)


def extract_gimple_ghc_stg_compiler_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith((";", "//", "--", "#")):
            continue
        m = _COMP_IR_RE.match(ln)
        if m:
            raw = m.group(1) or m.group(2) or m.group(4) or m.group(5) or f"L{idx}"
            anchors.append((idx, "function", f"ir:{_clean_ident(raw)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "comp_ir", band=band))
