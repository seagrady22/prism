"""Prism Tier-184 zero-dependency skeleton extractors (#902-#906 -> 906 Universal Languages, Prism v23.1):
1. Catala Legal DSL & Accord Project Concerto/Ergo Smart Contracts (.catala_en/.catala_fr/.catala_pl/.cto/.ergo/.tem/.quickfix, #902)
2. openEHR Archetype ADL & OMG KerML / Eclipse OCL / EMOF (.adl/.adls/.adlt/.oet/.opt/.kerml/.ocl/.emof/.mig, #903)
3. Qlik Sense Load Script, LookML Views/Models & RATS/Ox Econometrics (.qvs/.view/.model/.explore/.dashboard/.rpf/.oxh, #904)
4. TI XDCtools Embedded Build/Config & NXP MCUXpresso Pin/Clock (.xs/.bld/.rov/.mex/.pinmux/.pincfg/.cgen/.mc3, #905)
5. Interactive Fiction Dialog/DG, Naninovel, Hugo, Dendry & AGS (.dg/.nani/.hug/.dendry/.squiffy/.ags/.choicescript/.dialog/.lpmud, #906)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "CATALA_CONCERTO_ERGO_SUFFIXES",
    "OPENEHR_KERML_OCL_SUFFIXES",
    "QLIK_LOOKML_ECON_SUFFIXES",
    "TI_XDC_MCUXPRESSO_SUFFIXES",
    "DIALOG_NANINOVEL_IF_SUFFIXES",
    "extract_catala_concerto_ergo_skeleton",
    "extract_openehr_kerml_ocl_skeleton",
    "extract_qlik_lookml_econ_skeleton",
    "extract_ti_xdc_mcuxpresso_skeleton",
    "extract_dialog_naninovel_if_skeleton",
]

CATALA_CONCERTO_ERGO_SUFFIXES: frozenset[str] = frozenset({
    ".catala_en", ".catala_fr", ".catala_pl", ".cto", ".ergo", ".tem", ".quickfix",
})

OPENEHR_KERML_OCL_SUFFIXES: frozenset[str] = frozenset({
    ".adl", ".adls", ".adlt", ".oet", ".opt", ".kerml", ".ocl", ".emof", ".mig",
})

QLIK_LOOKML_ECON_SUFFIXES: frozenset[str] = frozenset({
    ".qvs", ".view", ".model", ".explore", ".dashboard", ".rpf", ".oxh",
})

TI_XDC_MCUXPRESSO_SUFFIXES: frozenset[str] = frozenset({
    ".xs", ".bld", ".rov", ".mex", ".pinmux", ".pincfg", ".cgen", ".mc3",
})

DIALOG_NANINOVEL_IF_SUFFIXES: frozenset[str] = frozenset({
    ".dg", ".nani", ".hug", ".dendry", ".squiffy", ".ags", ".choicescript", ".dialog", ".lpmud",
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
# 1. Catala Legal DSL & Accord Project Concerto/Ergo Smart Contracts (#902)
# ---------------------------------------------------------------------------
_CATALA_RX = re.compile(
    r"^\s*(?:(#{1,4}\s+.+)|"
    r"declaration\s+(structure|enumeration|scope)\s+([A-Za-z0-9_]+)|"
    r"déclaration\s+(structure|énumération|champ d'application)\s+([A-Za-z0-9_]+)|"
    r"(scope|champ d'application)\s+([A-Za-z0-9_]+)\s*:|"
    r"(?:>\s*)?(Include|Module)\s+([^\s:]+))"
)
_CTO_ERGO_RX = re.compile(
    r"^\s*(?:(namespace|import)\s+([A-Za-z0-9_.*]+)|"
    r"(?:abstract\s+)?(concept|asset|participant|transaction|event|enum|scalar|contract|clause|define\s+function|define\s+concept|define\s+constant)\s+([A-Za-z_][A-Za-z0-9_]*))"
)


def extract_catala_concerto_ergo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cto"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    imp_seen = False
    if ext.startswith("catala_"):
        for idx, line in enumerate(lines, 1):
            m = _CATALA_RX.match(line)
            if m:
                if m.group(1):
                    anchors.append((idx, "doc", _slug(m.group(1).lstrip("#"), f"sec_{idx}"), line))
                elif m.group(2):
                    anchors.append((idx, "class", _slug(m.group(3), f"{m.group(2)}_{idx}"), line))
                elif m.group(4):
                    anchors.append((idx, "class", _slug(m.group(5), f"decl_{idx}"), line))
                elif m.group(6):
                    anchors.append((idx, "func", _slug(m.group(7), f"scope_{idx}"), line))
                elif m.group(8):
                    if m.group(8) == "Include" and not imp_seen:
                        anchors.append((idx, "imports", "includes", line))
                        imp_seen = True
                    elif m.group(8) == "Module":
                        anchors.append((idx, "class", _slug(m.group(9), f"mod_{idx}"), line))
        return _emit_anchored(lines, path, ext, b, anchors)
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("//", "/*", "*")):
            continue
        m = _CTO_ERGO_RX.match(line)
        if m:
            if m.group(1):
                if m.group(1) == "import":
                    if not imp_seen:
                        anchors.append((idx, "imports", "imports", line))
                        imp_seen = True
                else:
                    anchors.append((idx, "class", _slug(m.group(2), f"ns_{idx}"), line))
            elif m.group(3):
                kw, nm = m.group(3), _slug(m.group(4), f"decl_{idx}")
                kind = "func" if kw in {"clause", "define function"} else ("const" if kw == "define constant" else "class")
                anchors.append((idx, kind, nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 2. openEHR Archetype ADL & OMG KerML / Eclipse OCL / EMOF (#903)
# ---------------------------------------------------------------------------
_ADL_SEC_RX = re.compile(
    r"^\s*(archetype|template|speciali[sz]e|concept|language|description|definition|rules|ontology|terminology|annotations|rm_overlay|component_terminologies)\b\s*([^\s(]*)"
)
_KERML_OCL_RX = re.compile(
    r"^\s*(?:(standard\s+library\s+package|library\s+package|package|namespace|import)\s+([A-Za-z0-9_.:'*-]+)|"
    r"(?:abstract\s+|private\s+|protected\s+|public\s+)?(classifier|class|struct|datatype|assoc|behavior|function|predicate|feature|step|expr|context|inv|def|pre|post|derive|init|migrate|rule)\s+([A-Za-z0-9_.:'-]+))"
)


def extract_openehr_kerml_ocl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "adl"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    imp_seen = False
    if ext in {"adl", "adls", "adlt"}:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("--"):
                continue
            if not line.startswith((" ", "\t")):
                m = _ADL_SEC_RX.match(line)
                if m:
                    kw = m.group(1).lower()
                    anchors.append((idx, "class" if kw in {"archetype", "template", "definition", "ontology", "terminology"} else "block", _slug(kw, f"sec_{idx}"), line))
        return _emit_anchored(lines, path, ext, b, anchors)
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("--", "//", "/*")):
            continue
        m = _KERML_OCL_RX.match(line)
        if m:
            if m.group(1):
                if m.group(1) == "import":
                    if not imp_seen:
                        anchors.append((idx, "imports", "imports", line))
                        imp_seen = True
                else:
                    anchors.append((idx, "class", _slug(m.group(2), f"pkg_{idx}"), line))
            elif m.group(3):
                kw, nm = m.group(3), _slug(m.group(4), f"{m.group(3)}_{idx}")
                kind = "func" if kw in {"function", "predicate", "behavior", "def", "inv", "pre", "post", "migrate", "rule"} else "class"
                anchors.append((idx, kind, nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 3. Qlik Sense Load Script, LookML Views/Models & RATS/Ox Econometrics (#904)
# ---------------------------------------------------------------------------
_QVS_RX = re.compile(
    r"^\s*(?:(SUB|CALL|SET|LET|TRACE|DROP\s+TABLE|STORE|QUALIFY|UNQUALIFY)\s+([A-Za-z0-9_.$]+)|"
    r"([A-Za-z_][A-Za-z0-9_ ]{0,40}):\s*$|///\$tab\s+(.+))"
    , re.I,
)
_LOOKML_RX = re.compile(
    r"^\s*(include|connection|explore|view|dimension|dimension_group|measure|filter|parameter|set|derived_table|join|dashboard|element)\s*:\s*([A-Za-z0-9_.\"-]+)"
)
_OX_RATS_RX = re.compile(r"^\s*(#include|class|struct|proc|procedure|function|decl)\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)


def extract_qlik_lookml_econ_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "qvs"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    imp_seen = False
    if ext == "qvs":
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or (s.startswith("//") and not s.startswith("///$tab")):
                continue
            m = _QVS_RX.match(line)
            if m:
                if m.group(4):
                    anchors.append((idx, "class", f"tab_{_slug(m.group(4), str(idx))}", line))
                elif m.group(3):
                    anchors.append((idx, "class", _slug(m.group(3), f"tbl_{idx}"), line))
                elif m.group(1):
                    kw = m.group(1).upper()
                    if kw == "SUB":
                        anchors.append((idx, "func", _slug(m.group(2), f"sub_{idx}"), line))
                    elif kw in {"SET", "LET"} and len(anchors) < 40:
                        anchors.append((idx, "const", _slug(m.group(2), f"var_{idx}"), line))
        return _emit_anchored(lines, path, ext, b, anchors)
    if ext in {"view", "model", "explore", "dashboard"}:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            m = _LOOKML_RX.match(line)
            if m:
                kw, nm = m.group(1), _slug(m.group(2), f"{m.group(1)}_{idx}")
                if kw == "include":
                    if not imp_seen:
                        anchors.append((idx, "imports", "includes", line))
                        imp_seen = True
                elif kw in {"view", "explore", "dashboard", "derived_table"}:
                    anchors.append((idx, "class", nm, line))
                else:
                    anchors.append((idx, "method", nm, line))
        return _emit_anchored(lines, path, ext, b, anchors)
    for idx, line in enumerate(lines, 1):
        m = _OX_RATS_RX.match(line)
        if m:
            kw, nm = m.group(1).lower(), _slug(m.group(2), f"decl_{idx}")
            if kw == "#include":
                if not imp_seen:
                    anchors.append((idx, "imports", "includes", line))
                    imp_seen = True
            else:
                anchors.append((idx, "class" if kw in {"class", "struct"} else "func", nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 4. TI XDCtools Embedded Build/Config & NXP MCUXpresso Pin/Clock (#905)
# ---------------------------------------------------------------------------
_XDC_JS_RX = re.compile(
    r"^\s*(?:var\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*xdc\.(?:useModule|loadPackage|loadCapsule)|"
    r"function\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\(|"
    r"([A-Za-z_$][A-Za-z0-9_$.]*)\s*=\s*function\s*\()"
)
_MEX_XML_RX = re.compile(r"^\s*<(configuration|common|tools|pins|clocks|peripherals|dcd|tee|functional_group|clock_configuration)\b([^>]*)")
_MEX_NM_RX = re.compile(r'\bname\s*=\s*["\']([^"\']+)["\']')


def extract_ti_xdc_mcuxpresso_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "xs"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    if ext in {"mex", "pincfg", "mc3"}:
        for idx, line in enumerate(lines, 1):
            m = _MEX_XML_RX.match(line)
            if m:
                tag = m.group(1)
                nm_m = _MEX_NM_RX.search(m.group(2))
                nm = _slug(nm_m.group(1), f"{tag}_{idx}") if nm_m else f"{tag}_L{idx}"
                anchors.append((idx, "class" if tag in {"configuration", "pins", "clocks", "peripherals", "functional_group"} else "block", nm, line))
        return _emit_anchored(lines, path, ext, b, anchors)
    imp_seen = False
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("//", "/*", "*")):
            continue
        m = _XDC_JS_RX.match(line)
        if m:
            if m.group(1):
                if not imp_seen:
                    anchors.append((idx, "imports", "xdc_imports", line))
                    imp_seen = True
            else:
                nm = _slug(m.group(2) or m.group(3), f"fn_{idx}")
                anchors.append((idx, "func", nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 5. Interactive Fiction Dialog/DG, Naninovel, Hugo, Dendry & AGS (#906)
# ---------------------------------------------------------------------------
_DG_RULE_RX = re.compile(r"^(?:#([A-Za-z0-9_-]+)|(\([^)\n]{1,64}\))\s*$|\(\s*interface\s+\(([^)\n]{1,60})\)\s*\))")
_NANI_RX = re.compile(r"^\s*(?:#\s*([A-Za-z0-9_.-]+)|@(goto|gosub|title|bgm|char|back|choice|set|if|endif|stop)\b\s*([^\s]*))")
_HUG_RX = re.compile(r"^\s*(routine|room|object|character|class|property|attribute|verb|xverb|grammar|constant|global)\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)
_DENDRY_RX = re.compile(r"^\s*(title|subtitle|on-arrival|go-to|choices|tags)\s*:\s*(.*)$")
_SQUIFFY_RX = re.compile(r"^\s*\[\[([^\]]+)\]\]:\s*$")


def extract_dialog_naninovel_if_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "dg"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    if ext in {"dg", "dialog"}:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("%%"):
                continue
            m = _DG_RULE_RX.match(line)
            if m:
                if m.group(1):
                    anchors.append((idx, "class", _slug(m.group(1), f"obj_{idx}"), line))
                elif m.group(3):
                    anchors.append((idx, "class", f"iface_{_slug(m.group(3), str(idx))}", line))
                elif m.group(2) and len(anchors) < 120:
                    anchors.append((idx, "func", _slug(m.group(2), f"pred_{idx}"), line))
        return _emit_anchored(lines, path, ext, b, anchors)
    if ext == "nani":
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith(";"):
                continue
            m = _NANI_RX.match(line)
            if m and m.group(1):
                anchors.append((idx, "func", f"lbl_{_slug(m.group(1), str(idx))}", line))
        return _emit_anchored(lines, path, ext, b, anchors)
    if ext == "hug":
        for idx, line in enumerate(lines, 1):
            m = _HUG_RX.match(line)
            if m:
                kw, nm = m.group(1).lower(), _slug(m.group(2), f"{m.group(1)}_{idx}")
                anchors.append((idx, "func" if kw == "routine" else ("class" if kw in {"room", "object", "character", "class"} else "const"), nm, line))
        return _emit_anchored(lines, path, ext, b, anchors)
    if ext == "squiffy":
        for idx, line in enumerate(lines, 1):
            m = _SQUIFFY_RX.match(line)
            if m:
                anchors.append((idx, "func", _slug(m.group(1), f"sec_{idx}"), line))
        return _emit_anchored(lines, path, ext, b, anchors)
    for idx, line in enumerate(lines, 1):
        m = _DENDRY_RX.match(line)
        if m:
            anchors.append((idx, "block", _slug(f"{m.group(1)}_{m.group(2)}", f"sec_{idx}"), line))
    return _emit_anchored(lines, path, ext, b, anchors)


