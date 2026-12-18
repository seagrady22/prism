"""Prism Tier-146 polyglot skeleton extractors (712-716):
- #712: Java EE / Jakarta XML Descriptors (JSP Taglib .tld, JAXB .xjb, Java Web Start .jnlp, Hibernate .hbm/.orm/.persistence)
- #713: Intel 8051 / Motorola 6809 / 8085 / Z80-AS Retro Embedded Assembly (.a51/.6809/.6800/.8085/.z8a/.snes)
- #714: Quantum Assembly & Photonic IR (.eqasm/.xbb/.qobj/.qsharp/.braket/.ionq)
- #715: Polyglot Toolchain & Version Pinning Configs (.tool-versions/.mise/.goreleaser/.yamllint/.rubocop)
- #716: LS-DYNA Explicit FEA Crash/Impact Keyword Decks (.lsdyna/.key2/.dat2/.inp3/.gmapping)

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
    "extract_javaee_tld_xjb_jnlp_xml_skeleton",
    "extract_retro_8051_6809_a51_asm_skeleton",
    "extract_quantum_eqasm_xbb_qobj_skeleton",
    "extract_toolchain_asdf_mise_lint_skeleton",
    "extract_lsdyna_explicit_fea_deck_skeleton",
]

TIER146_SUFFIXES = (
    ".tld", ".xjb", ".jnlp", ".hbm", ".orm", ".persistence",
    ".a51", ".6809", ".6800", ".8085", ".z8a", ".snes",
    ".eqasm", ".xbb", ".qobj", ".qsharp", ".braket", ".ionq",
    ".tool-versions", ".mise", ".goreleaser", ".yamllint", ".rubocop",
    ".lsdyna", ".key2", ".dat2", ".inp3", ".gmapping",
)


# ---------------------------------------------------------------------------
# #712: Java EE / Jakarta XML Descriptors (.tld/.xjb/.jnlp/.hbm/.orm/.persistence)
# ---------------------------------------------------------------------------
_JEE_TAG_RE = re.compile(
    r"^\s*<(?:[A-Za-z0-9_-]+:)?(taglib|tag-file|tag|function|validator|listener|bindings|schemaBindings|globalBindings|class|property|jnlp|information|security|resources|application-desc|applet-desc|hibernate-mapping|entity|mapped-superclass|embeddable|persistence-unit)(?![A-Za-z0-9_-])([^>]*)",
    re.IGNORECASE,
)


def extract_javaee_tld_xjb_jnlp_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("<!--", "<?")):
            continue
        m = _JEE_TAG_RE.match(st)
        if m:
            tag = m.group(1).lower()
            attrs = m.group(2)
            nm = re.search(r'\b(?:name|class|schemaLocation|main-class|table)="([^"]{1,44})"', attrs)
            name_val = nm.group(1) if nm else ""
            if not name_val and tag in ("tag", "tag-file", "function"):
                for k in range(i, min(len(lines), i + 5)):
                    mn = re.search(r"<name>([^<]{1,40})</name>", lines[k])
                    if mn:
                        name_val = mn.group(1).strip()
                        break
            lbl = f"jee:{tag}_{_clean_ident(name_val)}" if name_val else f"jee:{tag}_L{i}"
            kind = "func" if tag in ("function", "application-desc") else "class"
            anchors.append((i, kind, lbl, st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "javaee_xml"), band)


# ---------------------------------------------------------------------------
# #713: Intel 8051 / Motorola 6809 / 8085 / Z80-AS Retro Assembly (.a51/.6809/.6800/.8085/.z8a/.snes)
# ---------------------------------------------------------------------------
_A51_DIR_RE = re.compile(
    r"^\s*(?:\$INCLUDE|\$NOMOD51|NAME|PUBLIC|EXTRN|EXTERN|USING|CSEG|DSEG|XSEG|BSEG|ISEG|RSEG|SEGMENT|ORG|SECTION|INCLUDE|MACRO|ENDM)\b\s*([^\r\n;]{0,48})",
    re.IGNORECASE,
)
_A51_LBL_RE = re.compile(r"^([A-Za-z_?@][A-Za-z0-9_?@.$]*):|^\s*([A-Za-z_][A-Za-z0-9_]*)\s+(?:EQU|SET|BIT|DATA|IDATA|XDATA|CODE|MACRO|PROC)\b", re.IGNORECASE)


def extract_retro_8051_6809_a51_asm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith((";", "*", "//")):
            continue
        ml = _A51_LBL_RE.match(ln)
        if ml:
            nm = ml.group(1) or ml.group(2)
            kind = "func" if ml.group(1) else "const"
            anchors.append((i, kind, f"asm8:{_clean_ident(nm)}", st))
            continue
        md = _A51_DIR_RE.match(st)
        if md:
            kw = _clean_ident(st.split()[0].lstrip("$").lower())
            arg = _clean_ident(md.group(1).split(",")[0] or f"L{i}")
            kind = "imports" if kw in ("include", "extrn", "extern", "public", "name") else "class"
            anchors.append((i, kind, f"asm8:{kw}_{arg}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "retro_asm8"), band)


# ---------------------------------------------------------------------------
# #714: Quantum Assembly & Photonic IR (.eqasm/.xbb/.qobj/.qsharp/.braket/.ionq)
# ---------------------------------------------------------------------------
_QIR_DECL_RE = re.compile(
    r"^\s*(name|version|type|target|namespace|open|operation|function|newtype|bundle|def|circuit|gate|kernel)\s+([A-Za-z_][A-Za-z0-9_.:-]*)",
    re.IGNORECASE,
)
_EQASM_LBL_RE = re.compile(r"^([A-Za-z_.][A-Za-z0-9_.]*):|^\s*\.(register|section|global|def_sym)\b\s*([^\r\n#;]{0,40})")


def extract_quantum_eqasm_xbb_qobj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", "//", ";")):
            continue
        me = _EQASM_LBL_RE.match(ln)
        if me:
            if me.group(1):
                anchors.append((i, "func", f"qir:{_clean_ident(me.group(1))}", st))
            else:
                anchors.append((i, "class", f"qir:{me.group(2)}_{_clean_ident(me.group(3), f'L{i}')}", st))
            continue
        mq = _QIR_DECL_RE.match(st)
        if mq:
            kw, nm = mq.group(1).lower(), _clean_ident(mq.group(2))
            kind = "imports" if kw in ("open", "version", "target") else ("func" if kw in ("operation", "function", "gate", "kernel", "def") else "class")
            anchors.append((i, kind, f"qir:{kw}_{nm}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "quantum_ir"), band)


# ---------------------------------------------------------------------------
# #715: Polyglot Toolchain & Version Pinning Configs (.tool-versions/.mise/.goreleaser/.yamllint/.rubocop)
# ---------------------------------------------------------------------------
_TOOLVER_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s+([0-9A-Za-z_.:/+,-]+)")
_MISE_SEC_RE = re.compile(r"^\s*\[([^\]]{1,56})\]")
_YAML_TOP_RE = re.compile(r"^([A-Za-z0-9_./-]+)\s*:")


def extract_toolchain_asdf_mise_lint_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    is_tv = path.lower().endswith(".tool-versions")
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith("#"):
            continue
        if is_tv:
            mt = _TOOLVER_RE.match(st)
            if mt:
                anchors.append((i, "const", f"tool:{_clean_ident(mt.group(1))}", st))
            continue
        ms = _MISE_SEC_RE.match(st)
        if ms:
            anchors.append((i, "class", f"cfg:{_clean_ident(ms.group(1))}", st))
            continue
        my = _YAML_TOP_RE.match(ln)
        if my:
            anchors.append((i, "class", f"cfg:{_clean_ident(my.group(1))}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "toolchain_cfg"), band)


# ---------------------------------------------------------------------------
# #716: LS-DYNA Explicit FEA Crash/Impact Keyword Decks (.lsdyna/.key2/.dat2/.inp3/.gmapping)
# ---------------------------------------------------------------------------
_DYNA_KW_RE = re.compile(r"^\*([A-Z][A-Z0-9_-]{1,48})")


def extract_lsdyna_explicit_fea_deck_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("$", "#", "!")):
            continue
        md = _DYNA_KW_RE.match(st)
        if md:
            kw = md.group(1)
            kind = "imports" if kw in ("INCLUDE", "KEYWORD", "TITLE") else ("func" if kw.startswith(("CONTROL", "DATABASE", "DEFINE")) else "class")
            anchors.append((i, kind, f"dyna:{_clean_ident(kw)}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "lsdyna_fea"), band)
