"""Prism Tier-175 zero-dependency skeleton extractors (#857-#861 -> 861 Universal Languages, Prism v22.2):
1. Qt QML Module Metadata & wxFormBuilder/JAXB XML (.qmltypes/.qmlproject/.qmlmodule/.qmldir/.fbp/.jxb/.jaxws, #857)
2. Linux Distro Repos, CoreOS Ignition, DEB822 & Freedesktop (.repo/.ign/.comps/.mirrorlist/.sources/.list/.thumbnailer, #858)
3. Picat Logic/CP, Bosque, C2, Janet JDN, Tonel Smalltalk, Newspeak & ChaiScript (.pi/.picat/.bsq/.bosque/.c2/.c2i/.jdn/.ns/.newspeak/.chaiscript/.gravity/.ioke/.tonel/.mrb, #859)
4. SCons, Boost.Build, Tup & Linter/Release Configs (.sconstruct/.sconscript/.bjam/.tup/.shellcheckrc/.hadolint/.commitlintrc/.lintstagedrc/.releaserc/.markdownlint/.bandit/.pydocstyle, #860)
5. OPeNDAP/THREDDS Earth Science & Archival XML PREMIS/EAC/NLM (.das/.dmr/.thredds/.premis/.eac/.nlm/.pubmed/.blq/.otl, #861)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "QML_META_WXFB_SUFFIXES",
    "DISTRO_REPO_IGNITION_SUFFIXES",
    "PICAT_BOSQUE_C2_TONEL_SUFFIXES",
    "SCONS_BJAM_TUP_LINT_SUFFIXES",
    "OPENDAP_PREMIS_ARCHIVAL_SUFFIXES",
    "extract_qml_meta_wxfb_skeleton",
    "extract_distro_repo_ignition_skeleton",
    "extract_picat_bosque_c2_tonel_skeleton",
    "extract_scons_bjam_tup_lint_skeleton",
    "extract_opendap_premis_archival_skeleton",
]

QML_META_WXFB_SUFFIXES: frozenset[str] = frozenset({
    ".qmltypes", ".qmlproject", ".qmlmodule", ".qmldir", ".fbp", ".jxb", ".jaxws",
})

DISTRO_REPO_IGNITION_SUFFIXES: frozenset[str] = frozenset({
    ".repo", ".ign", ".comps", ".mirrorlist", ".sources", ".list", ".thumbnailer",
})

PICAT_BOSQUE_C2_TONEL_SUFFIXES: frozenset[str] = frozenset({
    ".pi", ".picat", ".bsq", ".bosque", ".c2", ".c2i", ".jdn",
    ".ns", ".newspeak", ".chaiscript", ".gravity", ".ioke", ".tonel", ".mrb",
})

SCONS_BJAM_TUP_LINT_SUFFIXES: frozenset[str] = frozenset({
    ".sconstruct", ".sconscript", ".bjam", ".tup", ".shellcheckrc", ".hadolint",
    ".commitlintrc", ".lintstagedrc", ".releaserc", ".markdownlint", ".bandit", ".pydocstyle",
})

OPENDAP_PREMIS_ARCHIVAL_SUFFIXES: frozenset[str] = frozenset({
    ".das", ".dmr", ".thredds", ".premis", ".eac", ".nlm", ".pubmed", ".blq", ".otl",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _emit_chunks(lines: list[str], path: str, prefix: str, band: str | None, *, chunk_size: int = 80) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    out: list[SkeletonEvent] = []
    i = 0
    while i < n:
        if not lines[i].strip():
            i += 1
            continue
        start = i
        end = min(n - 1, i + chunk_size - 1)
        while end > start and not lines[end].strip():
            end -= 1
        out.append(_make_ev(lines, path, "block", f"{prefix}:block@L{start + 1}", start + 1, end + 1, lines[start].strip(), band))
        i = end + 1
    return tuple(out)


def _partition_by_anchors(
    lines: list[str],
    path: str,
    prefix: str,
    anchors: list[tuple[int, str, str, str]],
    band: str | None,
    *,
    max_span: int = 120,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    if not anchors:
        return _emit_chunks(lines, path, prefix, band, chunk_size=80)
    anchors.sort(key=lambda a: a[0])
    dedup: list[tuple[int, str, str, str]] = []
    seen_lines: set[int] = set()
    for a in anchors:
        if a[0] not in seen_lines:
            seen_lines.add(a[0])
            dedup.append(a)

    out: list[SkeletonEvent] = []
    seen_ids: dict[str, int] = {}

    def _add(start_0: int, end_0: int, kind: str, name: str, sig: str) -> None:
        while start_0 <= end_0 and not lines[start_0].strip():
            start_0 += 1
        while end_0 >= start_0 and not lines[end_0].strip():
            end_0 -= 1
        if start_0 > end_0:
            return
        if end_0 - start_0 + 1 > max_span:
            cur = start_0
            part = 0
            while cur <= end_0:
                while cur <= end_0 and not lines[cur].strip():
                    cur += 1
                if cur > end_0:
                    break
                ce = min(end_0, cur + max_span - 1)
                while ce > cur and not lines[ce].strip():
                    ce -= 1
                sub_name = name if part == 0 else f"{name}_p{part + 1}"
                base_id = f"{prefix}:{sub_name}"
                cnt = seen_ids.get(base_id, 0)
                seen_ids[base_id] = cnt + 1
                eid = base_id if cnt == 0 else f"{base_id}@L{cur + 1}"
                out.append(_make_ev(lines, path, kind if part == 0 else "block", eid, cur + 1, ce + 1, sig if part == 0 else lines[cur].strip(), band))
                cur = ce + 1
                part += 1
            return
        base_id = f"{prefix}:{name}"
        cnt = seen_ids.get(base_id, 0)
        seen_ids[base_id] = cnt + 1
        eid = base_id if cnt == 0 else f"{base_id}@L{start_0 + 1}"
        out.append(_make_ev(lines, path, kind, eid, start_0 + 1, end_0 + 1, sig, band))

    if dedup[0][0] > 0:
        _add(0, dedup[0][0] - 1, "doc", "preamble", lines[0].strip() or prefix)
    for idx, (s0, kind, name, sig) in enumerate(dedup):
        e0 = (dedup[idx + 1][0] - 1) if idx + 1 < len(dedup) else (n - 1)
        _add(s0, e0, kind, name, sig)
    return tuple(out)


_XML_ATTR_RX = re.compile(r'\b(?:name|id|class|node|schemaLocation|version)\s*=\s*["\']([^"\']+)["\']')

# ----------------------------------------------------------------------------- #857 QML Meta & wxFormBuilder/JAXB
_QML_BLK_RX = re.compile(r"^\s*(Module|Component|Enum|Method|Signal|Property|Project|QmlFiles|JavaScriptFiles|ImageFiles|import)\b\s*([^\{\n]*)")
_QMLDIR_RX = re.compile(r"^(module|plugin|classname|typeinfo|depends|singleton|internal|prefer|import|[A-Z][A-Za-z0-9_]*)\s+(\S+)")
_WXFB_XML_RX = re.compile(r"^\s*<(?:[A-Za-z0-9_-]+:)?(wxFormBuilder_Project|object|bindings|schemaBindings|globalBindings|package|class)\b([^>]*)")


def extract_qml_meta_wxfb_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """Qt .qmltypes/.qmlproject/.qmlmodule/.qmldir & wxFormBuilder .fbp / JAXB .jxb (.jaxws) (#857)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "qmltypes"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith(("//", "#")):
            continue
        if ext in ("fbp", "jxb", "jaxws"):
            mx = _WXFB_XML_RX.match(raw)
            if mx:
                tag = mx.group(1)
                ma = _XML_ATTR_RX.search(mx.group(2))
                nm = f"{tag}_{_slug(ma.group(1))}" if ma else f"{tag}_{i + 1}"
                anchors.append((i, "class" if tag in ("wxFormBuilder_Project", "object", "class") else "section", nm, s))
            continue
        if ext == "qmldir":
            mq = _QMLDIR_RX.match(raw)
            if mq:
                kw, arg = mq.group(1), _slug(mq.group(2))
                kind = "imports" if kw in ("depends", "import") else "class" if kw[0].isupper() else "section"
                anchors.append((i, kind, f"{kw}_{arg}", s))
            continue
        mb = _QML_BLK_RX.match(raw)
        if mb:
            kw = mb.group(1)
            mn = re.search(r'name:\s*"([^"]+)"', raw)
            arg = _slug(mn.group(1) if mn else mb.group(2)) if (mn or mb.group(2).strip()) else str(i + 1)
            kind = "imports" if kw == "import" else "class" if kw in ("Module", "Component", "Project", "Enum") else "func" if kw in ("Method", "Signal") else "const"
            anchors.append((i, kind, f"{kw}_{arg}", s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #858 Distro Repos, Ignition, DEB822
_INI_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]")
_JSON_TOP_RX = re.compile(r'^\s{0,4}"([A-Za-z_][A-Za-z0-9_-]*)"\s*:\s*[\[\{]')
_COMPS_XML_RX = re.compile(r"^\s*<(comps|group|category|environment|langpacks)\b([^>]*)")
_DEB822_RX = re.compile(r"^(Types|URIs|Suites|Components|Signed-By|Package|Pin|deb(?:-src)?)\b[:\s]+(.*)")


def extract_distro_repo_ignition_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """Linux .repo/.ign/.comps/.mirrorlist/.sources/.list/.thumbnailer configs (#858)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "repo"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if ext == "ign":
            mj = _JSON_TOP_RX.match(raw)
            if mj:
                anchors.append((i, "section", f"ign_{_slug(mj.group(1))}", s))
            continue
        if ext == "comps":
            mc = _COMPS_XML_RX.match(raw)
            if mc:
                anchors.append((i, "section", f"{mc.group(1)}_{i + 1}", s))
            continue
        if ext in ("sources", "list"):
            md = _DEB822_RX.match(raw)
            if md and (md.group(1) in ("Types", "deb", "deb-src")):
                anchors.append((i, "section", f"apt_{_slug(md.group(2)[:32])}_{i + 1}", s))
            continue
        mi = _INI_SEC_RX.match(raw)
        if mi:
            anchors.append((i, "section", f"sec_{_slug(mi.group(1))}", s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #859 Picat, Bosque, C2, JDN, Tonel, Newspeak, ChaiScript
_PICAT_RX = re.compile(r"^(?:(module|import|include)\s+([A-Za-z_][A-Za-z0-9_]*)|([a-z][A-Za-z0-9_]*)\s*(?:\([^)]*\))?(?:\s*,[^=:-]+)?\s*(?:\?=>|=>|-->|=|:-))")
_BSQ_C2_RX = re.compile(
    r"^\s*(?:(?:public|private|export|local|static|inline|override|abstract|recursive|concept|entity|datatype|struct|union|enum|type|namespace|module|import|using|fn|func|function|def|class|method|task|entrypoint)\s+)*"
    r"(namespace|module|import|using|entity|concept|datatype|struct|union|enum|class|type|fn|func|function|def|entrypoint|task)\s+([A-Za-z_][A-Za-z0-9_.:]*)"
)
_TONEL_RX = re.compile(r"^(Class|Extension|Trait)\s*\{|^([A-Za-z_][A-Za-z0-9_]*)\s*>>\s*([^\[]+)\[")


def extract_picat_bosque_c2_tonel_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """Picat (.pi/.picat), Bosque (.bsq), C2 (.c2/.c2i), Janet .jdn, Tonel Smalltalk, Newspeak & ChaiScript (#859)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "pi"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith(("%", "//", "#")):
            continue
        if ext in ("pi", "picat"):
            mp = _PICAT_RX.match(raw)
            if mp:
                if mp.group(1):
                    kw, nm = mp.group(1), _slug(mp.group(2))
                    anchors.append((i, "imports" if kw in ("import", "include") else "class", f"{kw}_{nm}", s))
                elif mp.group(3):
                    anchors.append((i, "func", _slug(mp.group(3)), s))
            continue
        if ext == "tonel":
            mt = _TONEL_RX.match(raw)
            if mt:
                if mt.group(1):
                    anchors.append((i, "class", f"{mt.group(1).lower()}_{i + 1}", s))
                else:
                    anchors.append((i, "method", f"{_slug(mt.group(2))}.{_slug(mt.group(3))}", s))
            continue
        if ext == "jdn":
            mj = re.match(r"^\s*:([A-Za-z_][A-Za-z0-9_-]*)\s+", raw)
            if mj and len(raw) - len(raw.lstrip()) <= 2:
                anchors.append((i, "section", f"jdn_{_slug(mj.group(1))}", s))
            continue
        mb = _BSQ_C2_RX.match(raw)
        if mb:
            kw, nm = mb.group(1), _slug(mb.group(2))
            kind = "imports" if kw in ("import", "using") else "class" if kw in ("namespace", "module", "entity", "concept", "datatype", "struct", "union", "enum", "class", "type") else "func"
            anchors.append((i, kind, f"{kw}_{nm}", s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #860 SCons, Boost.Build, Tup, Linter Configs
_SCONS_RX = re.compile(r"^\s*(?:(def|class)\s+([A-Za-z_][A-Za-z0-9_]*)|(import|from)\s+([A-Za-z0-9_.]+)|([A-Za-z_][A-Za-z0-9_.]*\.(?:Program|Library|SharedLibrary|StaticLibrary|Object|Command|Install|Alias)|SConscript|Export|Import)\s*\()")
_BJAM_RX = re.compile(r"^\s*(project|rule|actions|lib|exe|install|alias|unit-test|run|compile|import|using|local\s+rule)\s+([A-Za-z0-9_.:/-]*)")
_TUP_RX = re.compile(r"^\s*(include_rules|include|!([A-Za-z0-9_.-]+)\s*=|:[^!]*\|>)\s*(.*)")
_CFG_TOP_RX = re.compile(r"^(?:\[([^\]]+)\]|([A-Za-z_][A-Za-z0-9_.-]*)\s*[:=])")


def extract_scons_bjam_tup_lint_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """SCons (.sconstruct/.sconscript), Boost.Build (.bjam), Tup (.tup) & linter/release configs (#860)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "sconstruct"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if ext in ("sconstruct", "sconscript"):
            ms = _SCONS_RX.match(raw)
            if ms:
                if ms.group(1):
                    anchors.append((i, "class" if ms.group(1) == "class" else "func", _slug(ms.group(2)), s))
                elif ms.group(3):
                    anchors.append((i, "imports", f"import_{_slug(ms.group(4))}", s))
                elif ms.group(5):
                    anchors.append((i, "block", f"target_{_slug(ms.group(5))}_{i + 1}", s))
            continue
        if ext == "bjam":
            mb = _BJAM_RX.match(raw)
            if mb:
                kw = _slug(mb.group(1).replace(" ", "_"))
                nm = _slug(mb.group(2)) if mb.group(2) else str(i + 1)
                kind = "imports" if kw in ("import", "using") else "func" if "rule" in kw or kw == "actions" else "section"
                anchors.append((i, kind, f"{kw}_{nm}", s))
            continue
        if ext == "tup":
            mt = _TUP_RX.match(raw)
            if mt:
                nm = _slug(mt.group(2)) if mt.group(2) else f"rule_{i + 1}"
                anchors.append((i, "imports" if s.startswith("include") else "func", nm, s))
            continue
        mc = _CFG_TOP_RX.match(raw)
        if mc:
            nm = _slug(mc.group(1) or mc.group(2))
            anchors.append((i, "section" if mc.group(1) else "const", nm, s))
        elif re.match(r'^\s{0,4}"([A-Za-z_][A-Za-z0-9_-]*)"\s*:', raw):
            mjk = re.match(r'^\s{0,4}"([A-Za-z_][A-Za-z0-9_-]*)"\s*:', raw)
            if mjk:
                anchors.append((i, "const", _slug(mjk.group(1)), s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #861 OPeNDAP/THREDDS & Archival XML (PREMIS/EAC/NLM)
_DAP_BLK_RX = re.compile(r"^\s*(Attributes|Dataset|Grid|Structure|Sequence|Array|[A-Za-z_][A-Za-z0-9_.-]*)\s*\{")
_ARC_XML_RX = re.compile(
    r"^\s*<(?:[A-Za-z0-9_-]+:)?(Dataset|Dimension|Group|Attribute|Float32|Float64|Int32|String|catalog|dataset|service|"
    r"premis|object|event|agent|rights|eac-cpf|control|cpfDescription|article|front|body|back|sec|PubmedArticle)\b([^>]*)"
)
_OTL_RX = re.compile(r"^(\t*)([^\t\s].*)")


def extract_opendap_premis_archival_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """OPeNDAP .das/.dmr, THREDDS .thredds, Archival XML .premis/.eac/.nlm/.pubmed & .blq/.otl (#861)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "das"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith(("#", "$$")):
            continue
        if ext == "das":
            md = _DAP_BLK_RX.match(raw)
            if md:
                anchors.append((i, "section", f"das_{_slug(md.group(1))}", s))
            continue
        if ext == "otl":
            mo = _OTL_RX.match(raw)
            if mo and len(mo.group(1)) == 0:
                anchors.append((i, "section", f"h1_{_slug(mo.group(2))}", s))
            continue
        mx = _ARC_XML_RX.match(raw)
        if mx:
            tag = mx.group(1)
            ma = _XML_ATTR_RX.search(mx.group(2))
            nm = f"{tag}_{_slug(ma.group(1))}" if ma else f"{tag}_{i + 1}"
            anchors.append((i, "class" if tag in ("Dataset", "catalog", "premis", "eac-cpf", "article", "PubmedArticle") else "section", nm, s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)
