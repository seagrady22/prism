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
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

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


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, pfx: str, band: str | None, max_chunk: int = 160) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    evs: list[SkeletonEvent] = []
    cur, idx = 1, 1
    while cur <= n:
        end = min(n, cur + max_chunk - 1)
        sig = next((lines[k - 1] for k in range(cur, end + 1) if lines[k - 1].strip()), f"{pfx} part {idx}")
        evs.append(_make_ev(lines, path, "block", f"{pfx}:part_{idx}", cur, end, sig, band))
        cur, idx = end + 1, idx + 1
    return tuple(evs)


def _emit_anchored(
    lines: list[str],
    path: str,
    pfx: str,
    band: str | None,
    anchors: list[tuple[int, str, str, str]],
) -> tuple[SkeletonEvent, ...]:
    if not anchors:
        return _chunk_fallback(lines, path, pfx, band)
    n = len(lines)
    evs: list[SkeletonEvent] = []
    seen: dict[str, int] = {}

    def _uniq(base: str) -> str:
        c = seen.get(base, 0) + 1
        seen[base] = c
        return base if c == 1 else f"{base}_{c}"

    if anchors[0][0] > 1:
        end_h = anchors[0][0] - 1
        while end_h > 1 and not lines[end_h - 1].strip():
            end_h -= 1
        if any(lines[k - 1].strip() for k in range(1, end_h + 1)):
            sub, part = 1, 1
            while sub <= end_h:
                sub_e = min(end_h, sub + 240 - 1)
                sig = next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), f"{pfx} header")
                eid = _uniq(f"{pfx}:header" if part == 1 else f"{pfx}:header_p{part}")
                evs.append(_make_ev(lines, path, "imports" if part == 1 else "block", eid, sub, sub_e, sig, band))
                sub, part = sub_e + 1, part + 1

    for i, (start, kind, name, sig) in enumerate(anchors):
        end = (anchors[i + 1][0] - 1) if (i + 1 < len(anchors)) else n
        while end > start and not lines[end - 1].strip():
            end -= 1
        if end - start + 1 > 420:
            sub, part = start, 1
            while sub <= end:
                sub_e = min(end, sub + 240 - 1)
                eid = _uniq(f"{pfx}:{name}" if part == 1 else f"{pfx}:{name}_p{part}")
                ssig = sig if part == 1 else next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), sig)
                evs.append(_make_ev(lines, path, kind if part == 1 else "block", eid, sub, sub_e, ssig, band))
                sub, part = sub_e + 1, part + 1
        else:
            evs.append(_make_ev(lines, path, kind, _uniq(f"{pfx}:{name}"), start, end, sig, band))
    return tuple(evs)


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
