"""Prism Tier-196 zero-dependency skeleton extractors (#962-#966 -> 966 Universal Languages, Prism v24.3):
1. PHP Official Regression Test Specs (.phpt, #962)
2. Swift GYB Codegen Templates & Mintfile (.gyb/.mintfile, #963)
3. R Documentation & Package Metadata (.rd/.rprofile/.namespace, #964)
4. Ruby Jbuilder, RABL & Thor DSL (.jbuilder/.rabl/.thor, #965)
5. Perl PSGI, Mojolicious EP & Mason Templates (.psgi/.ep/.mason, #966)
"""
from __future__ import annotations

import os
import re

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    chunk_fallback_part as _chunk_fallback,
    emit_anchored as _emit_anchored,
    make_ev as _make_ev,
    mk as _mk,
    slug as _slug,
)

__all__ = [
    "PHP_PHPT_TEST_SUFFIXES",
    "SWIFT_GYB_MINTFILE_SUFFIXES",
    "R_RD_RPROFILE_NAMESPACE_SUFFIXES",
    "RUBY_JBUILDER_RABL_THOR_SUFFIXES",
    "PERL_PSGI_EP_MASON_SUFFIXES",
    "extract_php_phpt_test_skeleton",
    "extract_swift_gyb_mintfile_skeleton",
    "extract_r_rd_rprofile_namespace_skeleton",
    "extract_ruby_jbuilder_rabl_thor_skeleton",
    "extract_perl_psgi_ep_mason_skeleton",
]

PHP_PHPT_TEST_SUFFIXES: frozenset[str] = frozenset({
    ".phpt",
})

SWIFT_GYB_MINTFILE_SUFFIXES: frozenset[str] = frozenset({
    ".gyb", ".mintfile",
})

R_RD_RPROFILE_NAMESPACE_SUFFIXES: frozenset[str] = frozenset({
    ".rd", ".rprofile", ".namespace",
})

RUBY_JBUILDER_RABL_THOR_SUFFIXES: frozenset[str] = frozenset({
    ".jbuilder", ".rabl", ".thor",
})

PERL_PSGI_EP_MASON_SUFFIXES: frozenset[str] = frozenset({
    ".psgi", ".ep", ".mason",
})


# ---------------------------------------------------------------------------
# 1. PHP Official Regression Test Specs (.phpt, #962)
# ---------------------------------------------------------------------------
_PHPT_SEC_RX = re.compile(r"^--([A-Z0-9_]+)--\s*$")


def extract_php_phpt_test_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        m = _PHPT_SEC_RX.match(ln)
        if m:
            sec = m.group(1)
            kind = "function" if sec in ("FILE", "SKIPIF", "CLEAN") else ("test" if sec.startswith("EXPECT") or sec == "TEST" else "config")
            anchors.append((idx, kind, f"sec_{sec.lower()}", ln.strip()))
    return _emit_anchored(lines, path, "phpt", band or "TESTS", anchors)


# ---------------------------------------------------------------------------
# 2. Swift GYB Codegen Templates & Mintfile (.gyb/.mintfile, #963)
# ---------------------------------------------------------------------------
_GYB_DIR_RX = re.compile(r"^\s*%\s*(for|if|def|import|from)\b(.*)$")
_GYB_SWIFT_RX = re.compile(
    r"^\s*(?:(?:public|internal|private|fileprivate|open|final|static|class|override|mutating|nonmutating|@inlinable|@usableFromInline)\s+)*"
    r"(protocol|struct|class|enum|extension|actor|func|init|subscript|typealias)\s+([A-Za-z0-9_$%{}\(\)_]+)"
)
_MINT_PKG_RX = re.compile(r"^\s*([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)(?:@(\S+))?")


def extract_swift_gyb_mintfile_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "gyb"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("//", "#")):
            continue
        if ext == ".mintfile":
            m = _MINT_PKG_RX.match(ln)
            if m:
                anchors.append((idx, "imports", f"pkg_{_slug(m.group(1))}", s))
            continue
        m_d = _GYB_DIR_RX.match(ln)
        if m_d and m_d.group(1) in ("for", "def", "import", "from"):
            kw = m_d.group(1)
            anchors.append((idx, "imports" if kw in ("import", "from") else "function", f"gyb_{kw}_L{idx}", s))
            continue
        m_s = _GYB_SWIFT_RX.match(ln)
        if m_s:
            kw, nm = m_s.group(1), m_s.group(2)
            kind = "class" if kw in ("protocol", "struct", "class", "enum", "extension", "actor") else "function"
            anchors.append((idx, kind, f"{kw}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "CODE", anchors)


# ---------------------------------------------------------------------------
# 3. R Documentation & Package Metadata (.rd/.rprofile/.namespace, #964)
# ---------------------------------------------------------------------------
_RD_SEC_RX = re.compile(r"^\s*\\(name|alias|title|description|usage|arguments|details|value|references|author|seealso|examples|section|keyword|concept|docType|format|source|note)\s*\{([^}\n]*)")
_RNS_DIR_RX = re.compile(r"^\s*(export|exportPattern|exportClasses|exportMethods|S3method|import|importFrom|importClassesFrom|importMethodsFrom|useDynLib)\s*\(([^)]*)\)")
_R_FN_RX = re.compile(r"^\s*([A-Za-z.][A-Za-z0-9_.]*)\s*(?:<-|=)\s*function\s*\(")


def extract_r_rd_rprofile_namespace_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "rd"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("%", "#")):
            continue
        if ext == ".namespace":
            m = _RNS_DIR_RX.match(ln)
            if m and (not anchors or (idx - anchors[-1][0]) >= 6 or m.group(1) in ("useDynLib", "exportClasses", "import")):
                anchors.append((idx, "imports" if m.group(1).startswith(("import", "useDynLib")) else "export", f"{m.group(1)}_{_slug(m.group(2) or str(idx))}", s))
            continue
        if ext == ".rprofile":
            m = _R_FN_RX.match(ln)
            if m:
                anchors.append((idx, "function", f"fn_{_slug(m.group(1))}", s))
            continue
        m_r = _RD_SEC_RX.match(ln)
        if m_r:
            tag, arg = m_r.group(1), m_r.group(2).strip()
            if tag != "alias" or not anchors or (idx - anchors[-1][0]) >= 8:
                nm = f"{tag}_{_slug(arg)}" if arg and tag in ("name", "section", "docType") else tag
                anchors.append((idx, "class" if tag in ("name", "title", "section") else "block", nm, s))
    return _emit_anchored(lines, path, pfx, band or "DOCS", anchors)


# ---------------------------------------------------------------------------
# 4. Ruby Jbuilder, RABL & Thor DSL (.jbuilder/.rabl/.thor, #965)
# ---------------------------------------------------------------------------
_RB_DSL_RX = re.compile(r"^\s*(class|module|def|desc|task|namespace|collection|object|extends|node|child|glue|attributes|attribute|cache|json\.[A-Za-z0-9_?!]+)\b(.*)$")


def extract_ruby_jbuilder_rabl_thor_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "jbuilder"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        m = _RB_DSL_RX.match(ln)
        if m:
            kw, rest = m.group(1), m.group(2).strip()
            is_major = kw in ("class", "module", "def", "namespace", "collection", "object", "child", "node")
            if is_major or not anchors or (idx - anchors[-1][0]) >= 5:
                tok = _slug(rest.split()[0].lstrip(":")) if rest else _slug(kw)
                kind = "class" if kw in ("class", "module", "namespace") else ("function" if kw in ("def", "task", "node") else "block")
                anchors.append((idx, kind, f"{_slug(kw)}_{tok}", s))
    return _emit_anchored(lines, path, pfx, band or "CODE", anchors)


# ---------------------------------------------------------------------------
# 5. Perl PSGI, Mojolicious EP & Mason Templates (.psgi/.ep/.mason, #966)
# ---------------------------------------------------------------------------
_PSGI_RX = re.compile(r"^\s*(use|package|sub|builder|enable|mount)\b\s*([A-Za-z0-9_:'\"/.-]*)")
_MASON_BLK_RX = re.compile(r"^\s*<%(args|init|once|perl|shared|attr|flags|filter|method|def|doc|class)\b([^>]*)>")
_EP_TAG_RX = re.compile(r"^\s*%\s*(my|sub|layout|title|content_for|helper|if|for|foreach|use)\b(.*)$")


def extract_perl_psgi_ep_mason_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "psgi"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if ext == ".mason":
            m = _MASON_BLK_RX.match(ln)
            if m:
                tag, rest = m.group(1), m.group(2).strip()
                anchors.append((idx, "function" if tag in ("method", "def", "perl") else "block", f"{tag}_{_slug(rest or str(idx))}", s))
            continue
        if ext == ".ep":
            m = _EP_TAG_RX.match(ln)
            if m and (m.group(1) in ("sub", "layout", "content_for", "helper") or not anchors or (idx - anchors[-1][0]) >= 6):
                anchors.append((idx, "function" if m.group(1) in ("sub", "helper") else "block", f"{m.group(1)}_L{idx}", s))
            continue
        m_p = _PSGI_RX.match(ln)
        if m_p:
            kw, nm = m_p.group(1), m_p.group(2)
            if kw in ("package", "sub", "builder", "mount") or not anchors or (idx - anchors[-1][0]) >= 8:
                kind = "class" if kw == "package" else ("function" if kw in ("sub", "builder", "mount") else "imports")
                anchors.append((idx, kind, f"{kw}_{_slug(nm or str(idx))}", s))
    return _emit_anchored(lines, path, pfx, band or "CODE", anchors)
