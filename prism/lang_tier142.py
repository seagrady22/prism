"""Prism Tier-142 polyglot skeleton extractors (692-696: RPC/Automotive IDL ZeroC-Ice/Franca-FDEPL/Sun-RPCL .ice/.fdepl/.franca/.rpcl/.someip/.fidl2/.aidl2, E-Book & Digital Library EPUB-OPF/NCX/ALTO-OCR/MARCXML/WebVTT .opf/.ncx/.alto/.pagexml/.marcxml/.opds/.webvtt, GPU Shaders CgFX & GLSL-Stage/Include .cgfx/.glsli/.glslv/.glslf/.hlsl2, Xilinx Vivado XPR / Quartus VQM / Code::Blocks CBP .xpr/.vqm/.cbp/.sdc2/.xdc2, CFD OpenFOAM Dict / Fluent CAS / BlockMesh .dict/.cas/.blockmesh/.msh2/.inp2/.mac2).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    apply_band as _apply_band,
    build_from_anchors as _build_from_anchors,
    clean_ident as _clean_ident,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_compact as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_rpc_ice_franca_idl_skeleton",
    "extract_ebook_opf_ncx_alto_xml_skeleton",
    "extract_gpu_cgfx_glslv_shader_skeleton",
    "extract_fpga_vivado_xpr_cbp_skeleton",
    "extract_cfd_openfoam_dict_cas_skeleton",
]

TIER142_SUFFIXES = (
    ".ice", ".fdepl", ".franca", ".rpcl", ".someip", ".fidl2", ".aidl2",
    ".opf", ".ncx", ".alto", ".pagexml", ".marcxml", ".opds", ".webvtt",
    ".cgfx", ".glsli", ".glslv", ".glslf", ".hlsl2",
    ".xpr", ".vqm", ".cbp", ".sdc2", ".xdc2",
    ".dict", ".cas", ".blockmesh", ".msh2", ".inp2", ".mac2",
)


# 692: RPC/Automotive IDL ZeroC-Ice / Franca FDEPL / Sun RPCL (.ice/.fdepl/.franca/.rpcl/.someip/.fidl2/.aidl2)
_IDL_RE = re.compile(
    r"^\s*(?:"
    r"#(include)\s+[<\"]([^>\"]+)[>\"]"
    r"|(import)\s+([^\n;]+)"
    r"|(?:local\s+)?(module|package|interface|class|struct|enum|exception|sequence|dictionary|specification|define|program|version|union|const|typedef|method|broadcast|attribute)\s+(?:<[^>]+>\s+)?([A-Za-z_][A-Za-z0-9_.:]*)"
    r"|(?:idempotent\s+|oneway\s+)?[A-Za-z_][A-Za-z0-9_:*<>, ]*?\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;{}]*\)\s*(?:throws\b[^;{}]*)?;"
    r")"
)


def extract_rpc_ice_franca_idl_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("//") or st.startswith("/*") or st.startswith("*"):
            continue
        m = _IDL_RE.match(line)
        if not m:
            continue
        if m.group(1):
            anchors.append((idx, "import", f"inc:{_clean_ident(m.group(2))}"[:56], st))
        elif m.group(3):
            anchors.append((idx, "import", f"imp:{_clean_ident(m.group(4))}"[:56], st))
        elif m.group(5):
            kw = m.group(5)
            kind = "class" if kw in ("module", "package", "interface", "class", "struct", "enum", "exception", "specification", "program", "version") else ("const" if kw in ("const", "typedef", "sequence", "dictionary") else "def")
            anchors.append((idx, kind, f"idl:{kw}_{_clean_ident(m.group(6))}"[:56], st))
        elif m.group(7):
            anchors.append((idx, "def", f"op:{_clean_ident(m.group(7))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "rpc_idl"), band)


# 693: E-Book & Digital Library EPUB-OPF/NCX/ALTO-OCR/MARCXML/WebVTT (.opf/.ncx/.alto/.pagexml/.marcxml/.opds/.webvtt)
_BOOK_XML_RE = re.compile(
    r"^\s*<(?:[A-Za-z0-9_-]+:)?(package|metadata|manifest|spine|guide|collection|ncx|head|docTitle|navMap|navPoint|"
    r"alto|Description|Styles|Layout|Page|PrintSpace|TextBlock|ComposedBlock|PcGts|TextRegion|"
    r"record|leader|controlfield|datafield|feed|entry)\b([^>]*?)(?:/?>|$)",
    re.IGNORECASE,
)
_BOOK_ATTR_RE = re.compile(r"""\b(?:id|ID|tag|type|class|unique-identifier)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


def extract_ebook_opf_ncx_alto_xml_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    last_vtt = -100
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("<!--"):
            continue
        m = _BOOK_XML_RE.match(line)
        if m:
            tag = m.group(1).lower()
            am = _BOOK_ATTR_RE.search(m.group(2) or "")
            ident = _clean_ident(am.group(1), tag) if am else f"L{idx}"
            if tag in ("navpoint", "textblock", "datafield", "controlfield") and anchors and anchors[-1][2].startswith(f"doc:{tag}") and idx - anchors[-1][0] < 12:
                continue
            kind = "class" if tag in ("package", "metadata", "manifest", "spine", "ncx", "navmap", "alto", "layout", "page", "record", "feed") else "def"
            anchors.append((idx, kind, f"doc:{tag}_{ident}"[:56], st))
            continue
        if st.startswith(("WEBVTT", "STYLE", "REGION", "NOTE")):
            anchors.append((idx, "class", f"vtt:{_clean_ident(st.split()[0])}_L{idx}"[:56], st))
        elif "-->" in st and idx - last_vtt >= 25:
            last_vtt = idx
            anchors.append((idx, "def", f"vtt:cue_L{idx}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "ebook_xml"), band)


# 694: GPU Shaders CgFX & GLSL-Stage/Include (.cgfx/.glsli/.glslv/.glslf/.hlsl2)
_SHADER_RE = re.compile(
    r"^\s*(?:"
    r"#(version|extension|include|define)\s+([^\n]+)"
    r"|(technique\d*|pass|struct|cbuffer|tbuffer|interface|subroutine)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|(?:layout\s*\([^)]*\)\s*)?(uniform|in|out|buffer|shared|varying|attribute)\s+([^\n;]+)"
    r"|(?:inline\s+|static\s+)?(?:void|bool|int|uint|float|double|half|fixed|[ui]?vec[234]|bvec[234]|mat[234](?:x[234])?|float[234](?:x[234])?|half[234]|int[234]|[A-Z][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
    r")"
)


def extract_gpu_cgfx_glslv_shader_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("//") or st.startswith("/*") or st.startswith("*"):
            continue
        m = _SHADER_RE.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1)
            nm = _clean_ident(m.group(2).split()[0], kw)
            kind = "import" if kw == "include" else "const"
            anchors.append((idx, kind, f"gpu:{kw}_{nm}"[:56], st))
        elif m.group(3):
            anchors.append((idx, "class", f"gpu:{m.group(3)}_{_clean_ident(m.group(4))}"[:56], st))
        elif m.group(5):
            if anchors and anchors[-1][2].startswith(f"gpu:{m.group(5)}_") and idx - anchors[-1][0] < 8:
                continue
            anchors.append((idx, "const", f"gpu:{m.group(5)}_L{idx}"[:56], st))
        elif m.group(7):
            fn = m.group(7)
            if fn in ("if", "for", "while", "switch", "return"):
                continue
            anchors.append((idx, "def", f"fn:{_clean_ident(fn)}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "gpu_shader"), band)


# 695: Xilinx Vivado XPR / Quartus VQM / Code::Blocks CBP (.xpr/.vqm/.cbp/.sdc2/.xdc2)
_FPGA_RE = re.compile(
    r"^\s*(?:"
    r"<(Project|Configuration|FileSets|FileSet|Simulators|Runs|Run|Board|CodeBlocks_project_file|Build|Target|Compiler|Linker|Extensions)\b([^>]*?)(?:/?>|$)"
    r"|(module|primitive)\s+([A-Za-z_][A-Za-z0-9_$]*)"
    r"|(create_clock|create_generated_clock|set_input_delay|set_output_delay|set_false_path|set_multicycle_path|set_property)\s+([^\n]+)"
    r")"
)
_FPGA_ATTR_RE = re.compile(r"""\b(?:Name|title|Id|Type|Part)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


def extract_fpga_vivado_xpr_cbp_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("//") or st.startswith("#") or st.startswith("<!--"):
            continue
        m = _FPGA_RE.match(line)
        if not m:
            continue
        if m.group(1):
            tag = m.group(1)
            am = _FPGA_ATTR_RE.search(m.group(2) or "")
            ident = _clean_ident(am.group(1), tag) if am else tag
            kind = "class" if tag in ("Project", "FileSets", "FileSet", "Runs", "Run", "Build", "Target") else "def"
            anchors.append((idx, kind, f"ide:{tag.lower()}_{ident}"[:56], st))
        elif m.group(3):
            anchors.append((idx, "class", f"vqm:{_clean_ident(m.group(4))}"[:56], st))
        elif m.group(5):
            if anchors and anchors[-1][2].startswith(f"xdc:{m.group(5)}") and idx - anchors[-1][0] < 10:
                continue
            anchors.append((idx, "def", f"xdc:{m.group(5)}_L{idx}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "fpga_ide"), band)


# 696: CFD OpenFOAM Dict / Fluent CAS / BlockMesh (.dict/.cas/.blockmesh/.msh2/.inp2/.mac2)
_CFD_RE = re.compile(
    r"^(?:"
    r"\s*(FoamFile|vertices|blocks|edges|boundary|mergePatchPairs|solvers|relaxationFactors|functions|ddtSchemes|gradSchemes|divSchemes|laplacianSchemes|interpolationSchemes|snGradSchemes)\b"
    r"|([A-Za-z_][A-Za-z0-9_.:-]*)\s*(?:\{\s*$|$)"
    r"|\(\s*(\d+)\s+\"([^\"]{1,56})\""
    r"|\*\s*([A-Z][A-Z0-9_ ]{1,40})\b"
    r")"
)


def extract_cfd_openfoam_dict_cas_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("//") or st.startswith("/*") or st.startswith("*") and not re.match(r"^\*[A-Z]", st):
            continue
        m = _CFD_RE.match(line)
        if not m:
            continue
        if m.group(1):
            anchors.append((idx, "class", f"foam:{_clean_ident(m.group(1))}"[:56], st))
        elif m.group(2):
            # Only treat top-level col-0 ident as OpenFOAM dict block if `{` is on this line or next line
            has_brace = "{" in line or (idx < len(lines) and lines[idx].strip().startswith("{"))
            if not has_brace:
                continue
            anchors.append((idx, "class", f"dict:{_clean_ident(m.group(2))}"[:56], st))
        elif m.group(3):
            anchors.append((idx, "def", f"cas:s{m.group(3)}_{_clean_ident(m.group(4))}"[:56], st))
        elif m.group(5):
            anchors.append((idx, "class", f"deck:{_clean_ident(m.group(5))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "cfd_dict"), band)
