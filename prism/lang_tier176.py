"""Prism Tier-176 zero-dependency skeleton extractors (#862-#866 -> 866 Universal Languages, Prism v22.3):
1. Apache Cocoon / Axis WSDD / Jakarta Faces / Struts / WDDX XML (.xmap/.xconf/.xsp/.wsdd/.wddx/.faces/.taglib/.struts/.portlet/.xreg, #862)
2. Vector VRL / Logstash / Fluent Bit / Nagios / Icinga / ALFA Policy (.vrl/.logstash/.fluentbit/.supervisord/.nagios/.icinga/.zabbix/.alfa/.scap/.sbom/.taxii, #863)
3. SATySFi / SILE / MyST / Zim / KDevelop Publishing & Project DSLs (.saty/.satyh/.sile/.myst/.zim/.kdev4/.mrss/.aria2/.sfv/.diz, #864)
4. Unicon / Intel PL/M / ALGOL / Urbi / Kona-K & Historic Languages (.unicon/.plm/.algol/.urbi/.kona/.ngn/.false/.fractran/.thue/.shakespeare/.lols/.unlambda/.ook/.malbolge, #865)
5. Synth Patch / QGIS Projection WKT & Carto Metadata (.synth/.rack/.fms/.tfi/.sunvox/.vstpreset/.fxp/.qpj/.epsg/.tm2/.lyr/.cpg/.o5m, #866)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "COCOON_WSDD_FACES_XML_SUFFIXES",
    "VRL_LOGSTASH_NAGIOS_ALFA_SUFFIXES",
    "SATYSFI_SILE_ZIM_PUB_SUFFIXES",
    "UNICON_PLM_ALGOL_URBI_SUFFIXES",
    "SYNTH_PATCH_QPJ_GIS_SUFFIXES",
    "extract_cocoon_wsdd_faces_xml_skeleton",
    "extract_vrl_logstash_nagios_alfa_skeleton",
    "extract_satysfi_sile_zim_pub_skeleton",
    "extract_unicon_plm_algol_urbi_skeleton",
    "extract_synth_patch_qpj_gis_skeleton",
]

COCOON_WSDD_FACES_XML_SUFFIXES: frozenset[str] = frozenset({
    ".xmap", ".xconf", ".xsp", ".wsdd", ".wddx", ".faces", ".taglib", ".struts", ".portlet", ".xreg",
})

VRL_LOGSTASH_NAGIOS_ALFA_SUFFIXES: frozenset[str] = frozenset({
    ".vrl", ".logstash", ".fluentbit", ".supervisord", ".nagios", ".icinga",
    ".zabbix", ".alfa", ".scap", ".sbom", ".taxii",
})

SATYSFI_SILE_ZIM_PUB_SUFFIXES: frozenset[str] = frozenset({
    ".saty", ".satyh", ".sile", ".myst", ".zim", ".kdev4", ".mrss", ".aria2", ".sfv", ".diz",
})

UNICON_PLM_ALGOL_URBI_SUFFIXES: frozenset[str] = frozenset({
    ".unicon", ".plm", ".algol", ".urbi", ".kona", ".ngn", ".false", ".fractran",
    ".thue", ".shakespeare", ".lols", ".unlambda", ".ook", ".malbolge",
})

SYNTH_PATCH_QPJ_GIS_SUFFIXES: frozenset[str] = frozenset({
    ".synth", ".rack", ".fms", ".tfi", ".sunvox", ".vstpreset", ".fxp",
    ".qpj", ".epsg", ".tm2", ".lyr", ".cpg", ".o5m",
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
    cur = 1
    idx = 1
    while cur <= n:
        end = min(n, cur + max_chunk - 1)
        sig = next((lines[k - 1] for k in range(cur, end + 1) if lines[k - 1].strip()), f"{pfx} part {idx}")
        evs.append(_make_ev(lines, path, "block", f"{pfx}:part_{idx}", cur, end, sig, band))
        cur = end + 1
        idx += 1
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
        if any(lines[k - 1].strip() for k in range(1, end_h + 1)):
            sig = next((lines[k - 1] for k in range(1, end_h + 1) if lines[k - 1].strip()), f"{pfx} header")
            evs.append(_make_ev(lines, path, "imports", _uniq(f"{pfx}:header"), 1, end_h, sig, band))

    for i, (start, kind, name, sig) in enumerate(anchors):
        end = (anchors[i + 1][0] - 1) if (i + 1 < len(anchors)) else n
        while end > start and not lines[end - 1].strip():
            end -= 1
        if end - start + 1 > 420:
            sub = start
            part = 1
            while sub <= end:
                sub_e = min(end, sub + 240 - 1)
                eid = _uniq(f"{pfx}:{name}" if part == 1 else f"{pfx}:{name}_p{part}")
                ssig = sig if part == 1 else next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), sig)
                evs.append(_make_ev(lines, path, kind if part == 1 else "block", eid, sub, sub_e, ssig, band))
                sub = sub_e + 1
                part += 1
        else:
            evs.append(_make_ev(lines, path, kind, _uniq(f"{pfx}:{name}"), start, end, sig, band))
    return tuple(evs)


# ---------------------------------------------------------------------------
# 1. Apache Cocoon / Axis WSDD / Jakarta Faces / Struts / WDDX XML (#862)
# ---------------------------------------------------------------------------
_XML_TAG_RX = re.compile(
    r"^\s*<(?:[A-Za-z_][\w-]*:)?("
    r"sitemap|components|pipelines|pipeline|match|select|when|otherwise|mount|flow|views|view|resources|resource|"
    r"generators|generator|transformers|transformer|serializers|serializer|matchers|matcher|selectors|selector|actions|action|"
    r"deployment|service|handler|transport|globalConfiguration|typeMapping|beanMapping|chain|requestFlow|responseFlow|"
    r"faces-config|managed-bean|navigation-rule|converter|validator|component|render-kit|lifecycle|application|factory|"
    r"facelet-taglib|tag|function|tag-name|function-name|"
    r"struts|package|action|interceptor-stack|interceptor|result-types|global-results|struts-config|action-mappings|form-beans|"
    r"portlet-app|portlet|portlet-entry|registry|media-type-entry|skin-entry|security-entry|"
    r"wddxPacket|header|data|struct|var|cocoon|page|logic"
    r")\b([^>]*)",
    re.IGNORECASE,
)
_XML_ATTR_NAME_RX = re.compile(r'\b(?:name|id|pattern|type|class|path|namespace|qname|role|src)\s*=\s*["\']([^"\']+)["\']')


def extract_cocoon_wsdd_faces_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "xmap"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        m = _XML_TAG_RX.match(line)
        if not m:
            continue
        tag = m.group(1).lower()
        attrs = m.group(2)
        ma = _XML_ATTR_NAME_RX.search(attrs)
        nm = f"{_slug(tag)}_{_slug(ma.group(1))}" if ma else _slug(tag)
        kind = "func" if tag in {"match", "action", "handler", "function", "pipeline", "service", "logic"} else "class"
        anchors.append((idx, kind, nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 2. Vector VRL / Logstash / Fluent Bit / Nagios / Icinga / ALFA Policy (#863)
# ---------------------------------------------------------------------------
_VRL_FN_RX = re.compile(r"^\s*(?:pub\s+)?(?:fn|function|def)\s+([A-Za-z_][A-Za-z0-9_]*)\b")
_VRL_TOP_ASSIGN_RX = re.compile(r"^(\.[A-Za-z0-9_.-]+|[A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?!.*==)")
_LOGSTASH_SEC_RX = re.compile(r"^\s*(input|filter|output)\s*\{")
_LOGSTASH_PLUG_RX = re.compile(r"^\s{2,4}([A-Za-z_][A-Za-z0-9_-]*)\s*\{")
_INI_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]")
_NAGIOS_DEF_RX = re.compile(
    r"^\s*(?:define|object|apply|template)\s+([A-Za-z_][A-Za-z0-9_-]*)(?:\s+[\"']?([^\"'\s{]+)[\"']?)?\s*(?:to\s+\S+\s*)?\{"
)
_ALFA_DECL_RX = re.compile(
    r"^\s*(namespace|policyset|policy|rule|attribute|import|advice|obligation)\s+([A-Za-z_][A-Za-z0-9_.]*)"
)
_JSON_KEY_RX = re.compile(r'^\s{0,4}"([A-Za-z0-9_:@./$-]+)"\s*:\s*[\[{]')
_ZABBIX_XML_RX = re.compile(r"^\s*<(zabbix_export|templates|template|hosts|host|items|item|triggers|trigger|graphs|graph|macros|Rule|Group|Benchmark|Profile)\b([^>]*)")


def extract_vrl_logstash_nagios_alfa_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "vrl"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    in_block_comment = False
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        if in_block_comment:
            if "*/" in s:
                in_block_comment = False
            continue
        if s.startswith("/*"):
            if "*/" not in s:
                in_block_comment = True
            continue
        if s.startswith(("#", "//", ";")):
            continue

        if ext in {"fluentbit", "supervisord"}:
            mi = _INI_SEC_RX.match(line)
            if mi:
                anchors.append((idx, "class", f"sec_{_slug(mi.group(1))}", line))
            continue

        if ext in {"zabbix", "scap"} and s.startswith("<"):
            mz = _ZABBIX_XML_RX.match(line)
            if mz:
                ma = _XML_ATTR_NAME_RX.search(mz.group(2))
                nm = f"{_slug(mz.group(1))}_{_slug(ma.group(1))}" if ma else _slug(mz.group(1))
                anchors.append((idx, "class", nm, line))
            continue

        if ext in {"sbom", "taxii"} and s.startswith('"'):
            mj = _JSON_KEY_RX.match(line)
            if mj:
                anchors.append((idx, "block", f"key_{_slug(mj.group(1))}", line))
            continue

        if ext == "alfa":
            ma = _ALFA_DECL_RX.match(line)
            if ma:
                kw = ma.group(1)
                kind = "imports" if kw == "import" else ("func" if kw == "rule" else "class")
                anchors.append((idx, kind, f"{kw}_{_slug(ma.group(2))}", line))
            continue

        if ext in {"nagios", "icinga"}:
            mn = _NAGIOS_DEF_RX.match(line)
            if mn:
                nm = f"{_slug(mn.group(1))}_{_slug(mn.group(2))}" if mn.group(2) else _slug(mn.group(1))
                anchors.append((idx, "class", nm, line))
            continue

        if ext == "logstash":
            ms = _LOGSTASH_SEC_RX.match(line)
            if ms:
                anchors.append((idx, "class", f"stage_{ms.group(1)}", line))
                continue
            mp = _LOGSTASH_PLUG_RX.match(line)
            if mp and mp.group(1) not in {"if", "else", "elsif"}:
                anchors.append((idx, "func", f"plugin_{_slug(mp.group(1))}", line))
                continue

        # VRL (and general fallback)
        mf = _VRL_FN_RX.match(line)
        if mf:
            anchors.append((idx, "func", _slug(mf.group(1)), line))
            continue
        if re.match(r"^(?:if|for|while|match)\b", line):
            anchors.append((idx, "block", f"stmt_L{idx}", line))
            continue
        ma = _VRL_TOP_ASSIGN_RX.match(line)
        if ma:
            anchors.append((idx, "block", f"assign_{_slug(ma.group(1))}", line))
            continue

    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 3. SATySFi / SILE / MyST / Zim / KDevelop Publishing & Project DSLs (#864)
# ---------------------------------------------------------------------------
_SATY_REQ_RX = re.compile(r"^\s*@(?:require|import|stage):\s*(\S+)")
_SATY_MOD_RX = re.compile(r"^\s*(?:module|signature)\s+([A-Z][A-Za-z0-9_-]*)")
_SATY_LET_RX = re.compile(
    r"^\s*(?:(let-inline|let-block|let-math|let-mutable|let-rec|let|val|direct|type)\s+)(?:rec\s+)?(?:\\|ctx\s+)?([A-Za-z_+-][A-Za-z0-9_'-]*|\\[A-Za-z0-9_-]+)"
)
_SILE_CMD_RX = re.compile(r"^\s*\\(begin|define|chapter|section|subsection|subsubsection|script|use|include|documentclass)\b(?:\[[^\]]*\])?(?:\{([^}]*)\})?")
_ZIM_HEAD_RX = re.compile(r"^\s*(={2,6})\s+(.+?)\s*=*\s*$")
_MYST_HEAD_RX = re.compile(r"^(#{1,6})\s+(.+)$")
_MYST_DIR_RX = re.compile(r"^`{3,}\{([A-Za-z0-9_:-]+)\}\s*(.*)$")


def extract_satysfi_sile_zim_pub_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "saty"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    in_fence = False
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        if ext in {"saty", "satyh"}:
            if s.startswith("%"):
                continue
            mr = _SATY_REQ_RX.match(line)
            if mr:
                anchors.append((idx, "imports", f"req_{_slug(mr.group(1))}", line))
                continue
            mm = _SATY_MOD_RX.match(line)
            if mm:
                anchors.append((idx, "class", f"mod_{_slug(mm.group(1))}", line))
                continue
            ml = _SATY_LET_RX.match(line)
            if ml:
                kw, nm = ml.group(1), ml.group(2).lstrip("\\")
                kind = "class" if kw == "type" else "func"
                anchors.append((idx, kind, f"{kw}_{_slug(nm)}", line))
            continue

        if ext == "sile":
            if s.startswith("%"):
                continue
            ms = _SILE_CMD_RX.match(line)
            if ms:
                cmd, arg = ms.group(1), (ms.group(2) or "").strip()
                kind = "imports" if cmd in {"use", "include", "documentclass"} else ("func" if cmd in {"define", "script"} else "doc")
                nm = f"{cmd}_{_slug(arg)}" if arg else f"{cmd}_L{idx}"
                anchors.append((idx, kind, nm, line))
            continue

        if ext == "myst":
            md = _MYST_DIR_RX.match(line)
            if md:
                in_fence = not in_fence
                nm = f"dir_{_slug(md.group(1))}" + (f"_{_slug(md.group(2))}" if md.group(2).strip() else "")
                anchors.append((idx, "block", nm, line))
                continue
            if s.startswith("```"):
                in_fence = not in_fence
                continue
            if not in_fence:
                mh = _MYST_HEAD_RX.match(line)
                if mh:
                    anchors.append((idx, "doc", f"h{len(mh.group(1))}_{_slug(mh.group(2))}", line))
            continue

        if ext == "zim":
            mz = _ZIM_HEAD_RX.match(line)
            if mz:
                anchors.append((idx, "doc", f"h_{_slug(mz.group(2))}", line))
            continue

        if ext == "kdev4":
            mi = _INI_SEC_RX.match(line)
            if mi:
                anchors.append((idx, "class", f"sec_{_slug(mi.group(1))}", line))
            continue

        if ext == "mrss" and s.startswith("<"):
            mt = re.match(r"^\s*<(?:[A-Za-z_][\w-]*:)?(rss|channel|item|content|group|feed|entry)\b", line, re.I)
            if mt:
                anchors.append((idx, "block", f"mrss_{mt.group(1).lower()}_L{idx}", line))
            continue

        if ext == "aria2":
            if not s.startswith("#") and "=" in s:
                k = s.split("=", 1)[0].strip()
                if k:
                    anchors.append((idx, "const", f"opt_{_slug(k)}", line))
            continue

    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 4. Unicon / Intel PL/M / ALGOL / Urbi / Kona-K & Historic Languages (#865)
# ---------------------------------------------------------------------------
_UNICON_DECL_RX = re.compile(
    r"^\s*(package|import|link|class|method|procedure|record|global|initially)\b(?:\s+([A-Za-z_][A-Za-z0-9_]*))?"
)
_PLM_PROC_RX = re.compile(r"^\s*([A-Za-z_$][A-Za-z0-9_$]*)\s*:\s*PROCEDURE\b", re.IGNORECASE)
_PLM_DECL_RX = re.compile(r"^\s*DECLARE\s+([A-Za-z_$][A-Za-z0-9_$]*)", re.IGNORECASE)
_ALGOL_PROC_RX = re.compile(
    r"^\s*(?:(?:INTEGER|REAL|BOOLEAN|STRING|COMPLEX|ARRAY)\s+)?(?:PROCEDURE|PROC)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.IGNORECASE,
)
_URBI_DECL_RX = re.compile(r"^\s*(class|function|var|import|do)\s+([A-Za-z_][A-Za-z0-9_.]*)")
_KONA_DEF_RX = re.compile(r"^([A-Za-z_.][A-Za-z0-9_.]*)\s*:\s*(?:\{|\[)")
_SHAKESPEARE_ACT_RX = re.compile(r"^\s*(Act|Scene)\s+([IVXLCDM0-9]+)\s*:", re.IGNORECASE)
_LOLS_RX = re.compile(r"^\s*(HAI|HOW\s+IZ\s+I|HOW\s+DUZ\s+I|O\s+HAI\s+IM)\b(?:\s+([A-Za-z_][A-Za-z0-9_]*))?")


def extract_unicon_plm_algol_urbi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "unicon"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        if ext == "unicon":
            if s.startswith("#"):
                continue
            mu = _UNICON_DECL_RX.match(line)
            if mu:
                kw, nm = mu.group(1), mu.group(2) or f"L{idx}"
                kind = "imports" if kw in {"import", "link", "package"} else ("class" if kw in {"class", "record"} else "func")
                anchors.append((idx, kind, f"{kw}_{_slug(nm)}", line))
            continue

        if ext == "plm":
            mp = _PLM_PROC_RX.match(line)
            if mp:
                anchors.append((idx, "func", f"proc_{_slug(mp.group(1))}", line))
                continue
            md = _PLM_DECL_RX.match(line)
            if md:
                anchors.append((idx, "const", f"decl_{_slug(md.group(1))}", line))
            continue

        if ext == "algol":
            ma = _ALGOL_PROC_RX.match(line)
            if ma:
                anchors.append((idx, "func", f"proc_{_slug(ma.group(1))}", line))
            continue

        if ext == "urbi":
            if s.startswith("//"):
                continue
            mu = _URBI_DECL_RX.match(line)
            if mu:
                kw, nm = mu.group(1), mu.group(2)
                kind = "imports" if kw == "import" else ("class" if kw == "class" else ("func" if kw == "function" else "block"))
                anchors.append((idx, kind, f"{kw}_{_slug(nm)}", line))
            continue

        if ext in {"kona", "ngn"}:
            if s.startswith("/"):
                continue
            mk = _KONA_DEF_RX.match(line)
            if mk:
                anchors.append((idx, "func", f"k_{_slug(mk.group(1))}", line))
            continue

        if ext == "shakespeare":
            ms = _SHAKESPEARE_ACT_RX.match(line)
            if ms:
                anchors.append((idx, "block", f"{ms.group(1).lower()}_{_slug(ms.group(2))}", line))
            continue

        if ext == "lols":
            ml = _LOLS_RX.match(line)
            if ml:
                kw = re.sub(r"\s+", "_", ml.group(1).lower())
                nm = _slug(ml.group(2)) if ml.group(2) else f"L{idx}"
                anchors.append((idx, "func", f"{kw}_{nm}", line))
            continue

    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 5. Synth Patch / QGIS Projection WKT & Carto Metadata (#866)
# ---------------------------------------------------------------------------
_WKT_CRS_RX = re.compile(
    r'\b(PROJCS|GEOGCS|PROJCRS|GEOGCRS|COMPD_CS|VERT_CS|LOCAL_CS|DATUM|PROJECTION|SPHEROID)\s*\[\s*"([^"]+)"'
)
_YAML_TOP_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:")


def extract_synth_patch_qpj_gis_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "qpj"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        mw = _WKT_CRS_RX.search(line)
        if mw:
            anchors.append((idx, "class", f"{mw.group(1).lower()}_{_slug(mw.group(2))}", line))
            continue
        mi = _INI_SEC_RX.match(line)
        if mi:
            anchors.append((idx, "class", f"sec_{_slug(mi.group(1))}", line))
            continue
        mj = _JSON_KEY_RX.match(line)
        if mj:
            anchors.append((idx, "block", f"key_{_slug(mj.group(1))}", line))
            continue
        my = _YAML_TOP_RX.match(line)
        if my and ext in {"tm2", "synth", "rack", "epsg"}:
            anchors.append((idx, "block", f"k_{_slug(my.group(1))}", line))
            continue
        if ext == "epsg" and s.startswith("<") and ">" in s:
            code = s[1:s.index(">")].strip()
            if code:
                anchors.append((idx, "const", f"epsg_{_slug(code)}", line))
            continue
    return _emit_anchored(lines, path, ext, b, anchors)
