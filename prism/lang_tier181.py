"""Prism Tier-181 zero-dependency skeleton extractors (#887-#891 -> 891 Universal Languages, Prism v22.8):
1. Apertium Machine Translation & VISL Constraint Grammar 3 (.dix/.metadix/.t1x/.t2x/.t3x/.rtx/.lsx/.acx/.cg3/.rlx, #887)
2. DELPH-IN HPSG TDL / AMR / Penn Treebank / CoNLL / HFST NLP (.tdl/.hpsg/.lfg/.amr/.mrg/.psd/.ccg/.conll09/.conll2003/.elan/.chat/.hfst/.att, #888)
3. OpenFL/Lime XML, QSP/KAG Visual-Novel & QuickBMS Scripts (.lime/.nmml/.qsrc/.kag/.nscripter/.onscripter/.quickbms/.uhtmanifest/.tw3/.twine/.ink2/.yarn2, #889)
4. Retro 6502/6809/8051/Z80 Assembly, Graphviz Layouts & TeXmacs/SWIFT-MT (.a09/.asm65/.s51/.z80a/.neato/.circo/.fdp/.sfdp/.twopi/.texmacs/.freemind/.swiftmt, #890)
5. GraphQL Schema .gqls, PowerQuery, DB Migrations & Bio/XDS Specs (.gqls/.cqlsh/.liquibase/.flyway/.alembic/.knex/.dbt/.powerquery/.bdg/.tped/.tfam/.vcf4/.xds, #891)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "APERTIUM_CG3_NLP_SUFFIXES",
    "HPSG_TDL_AMR_TREEBANK_SUFFIXES",
    "OPENFL_LIME_QSP_QUICKBMS_SUFFIXES",
    "RETRO_ASM_GRAPHVIZ_TEXMACS_SUFFIXES",
    "GQLS_POWERQUERY_BIO_XDS_SUFFIXES",
    "extract_apertium_cg3_nlp_skeleton",
    "extract_hpsg_tdl_amr_treebank_skeleton",
    "extract_openfl_lime_qsp_quickbms_skeleton",
    "extract_retro_asm_graphviz_texmacs_skeleton",
    "extract_gqls_powerquery_bio_xds_skeleton",
]

APERTIUM_CG3_NLP_SUFFIXES: frozenset[str] = frozenset({
    ".dix", ".metadix", ".t1x", ".t2x", ".t3x", ".rtx", ".lsx", ".acx", ".cg3", ".rlx",
})

HPSG_TDL_AMR_TREEBANK_SUFFIXES: frozenset[str] = frozenset({
    ".tdl", ".hpsg", ".lfg", ".amr", ".mrg", ".psd", ".ccg",
    ".conll09", ".conll2003", ".elan", ".chat", ".hfst", ".att",
})

OPENFL_LIME_QSP_QUICKBMS_SUFFIXES: frozenset[str] = frozenset({
    ".lime", ".nmml", ".qsrc", ".kag", ".nscripter", ".onscripter",
    ".quickbms", ".uhtmanifest", ".tw3", ".twine", ".ink2", ".yarn2",
})

RETRO_ASM_GRAPHVIZ_TEXMACS_SUFFIXES: frozenset[str] = frozenset({
    ".a09", ".asm65", ".s51", ".z80a", ".neato", ".circo",
    ".fdp", ".sfdp", ".twopi", ".texmacs", ".freemind", ".swiftmt",
})

GQLS_POWERQUERY_BIO_XDS_SUFFIXES: frozenset[str] = frozenset({
    ".gqls", ".cqlsh", ".liquibase", ".flyway", ".alembic", ".knex",
    ".dbt", ".powerquery", ".bdg", ".tped", ".tfam", ".vcf4", ".xds",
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
        if any(lines[k - 1].strip() for k in range(1, end_h + 1)):
            sig = next((lines[k - 1] for k in range(1, end_h + 1) if lines[k - 1].strip()), f"{pfx} header")
            evs.append(_make_ev(lines, path, "imports", _uniq(f"{pfx}:header"), 1, end_h, sig, band))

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
# 1. Apertium MT (.dix/.t1x/.rtx) & VISL Constraint Grammar 3 (.cg3/.rlx) (#887)
# ---------------------------------------------------------------------------
_DIX_TAG_RX = re.compile(
    r"^\s*<(dictionary|alphabet|sdefs|pardefs|pardef|section|transfer|interchunk|postchunk|"
    r"section-def-cats|def-cat|section-def-attrs|def-attr|section-def-vars|section-def-lists|"
    r"section-def-macros|def-macro|section-rules|rule|analysis-chars)\b([^>]*)"
)
_XML_NM_ATTR_RX = re.compile(r'\b(?:n|id|name|comment)\s*=\s*["\']([^"\']+)["\']')
_CG3_SEC_RX = re.compile(
    r"^\s*(DELIMITERS|SOFT-DELIMITERS|PREFERRED-TAGS|LIST|SET|TEMPLATE|SECTION|BEFORE-SECTIONS|AFTER-SECTIONS|MAPPINGS|CONSTRAINTS|SELECT|REMOVE|MAP|REPLACE|SUBSTITUTE|ADD|COPY|INCLUDE)\b\s*([^\s;=]*)"
)
_RTX_DECL_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*(?::|->|=)")


def extract_apertium_cg3_nlp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "dix"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    if ext in {"cg3", "rlx"}:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            mc = _CG3_SEC_RX.match(line)
            if mc:
                kw = mc.group(1)
                arg = _slug(mc.group(2), f"L{idx}")
                if kw in {"SELECT", "REMOVE", "MAP", "REPLACE", "SUBSTITUTE", "ADD", "COPY"} and len(anchors) > 40:
                    continue
                kind = "imports" if kw == "INCLUDE" else ("class" if kw in {"SECTION", "BEFORE-SECTIONS", "AFTER-SECTIONS", "MAPPINGS", "CONSTRAINTS", "LIST", "SET"} else "func")
                anchors.append((idx, kind, f"{kw.lower()}_{arg}", line))
        return _emit_anchored(lines, path, ext, b, anchors)

    if ext == "rtx":
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("!"):
                continue
            mr = _RTX_DECL_RX.match(line)
            if mr:
                anchors.append((idx, "func", f"rule_{_slug(mr.group(1))}", line))
        return _emit_anchored(lines, path, ext, b, anchors)

    for idx, line in enumerate(lines, 1):
        m = _DIX_TAG_RX.match(line)
        if not m:
            continue
        tag = m.group(1)
        ma = _XML_NM_ATTR_RX.search(m.group(2))
        nm = f"{_slug(tag)}_{_slug(ma.group(1))}" if ma else f"{_slug(tag)}_L{idx}"
        kind = "func" if tag in {"rule", "def-macro", "pardef"} else "class"
        anchors.append((idx, kind, nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 2. DELPH-IN HPSG TDL / AMR / Penn Treebank / CoNLL / HFST NLP (#888)
# ---------------------------------------------------------------------------
_TDL_DEF_RX = re.compile(r"^([A-Za-z0-9_+*/<>-][A-Za-z0-9_+*/<>.-]*)\s*(?::=|:+)")
_AMR_ID_RX = re.compile(r"^#\s*::(?:id|snt)\s+(.+)$")
_CHAT_HDR_RX = re.compile(r"^@(Begin|Languages|Participants|ID|G|Types|End)\b(.*)")


def extract_hpsg_tdl_amr_treebank_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "tdl"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        if ext in {"tdl", "hpsg"}:
            if s.startswith(";"):
                continue
            if s.startswith(":include"):
                anchors.append((idx, "imports", f"inc_{_slug(s[8:])}", line))
                continue
            mt = _TDL_DEF_RX.match(line)
            if mt:
                anchors.append((idx, "class", f"type_{_slug(mt.group(1))}", line))
            continue
        if ext == "amr":
            ma = _AMR_ID_RX.match(line)
            if ma and "::id" in line:
                anchors.append((idx, "block", f"amr_{_slug(ma.group(1))}", line))
            continue
        if ext == "chat":
            mc = _CHAT_HDR_RX.match(line)
            if mc:
                anchors.append((idx, "class", f"hdr_{mc.group(1).lower()}_L{idx}", line))
            continue
        if ext in {"mrg", "psd"} and line.startswith("("):
            m = re.match(r"^\(\s*([A-Za-z0-9_-]+)", line)
            if m and len(anchors) < 120:
                anchors.append((idx, "block", f"tree_{_slug(m.group(1))}_L{idx}", line))
            continue
        if ext == "elan" and s.startswith("<"):
            mt = re.match(r"^\s*<(ANNOTATION_DOCUMENT|HEADER|TIME_ORDER|TIER|LINGUISTIC_TYPE)\b([^>]*)", line)
            if mt:
                ma = re.search(r'\bTIER_ID\s*=\s*"([^"]+)"', mt.group(2))
                nm = f"{mt.group(1).lower()}_{_slug(ma.group(1))}" if ma else mt.group(1).lower()
                anchors.append((idx, "class", nm, line))
            continue
        if ext == "lfg" and re.match(r"^(?:DEMO|STANDARD|CONFIG|RULES|TEMPLATES|LEXICON)\b", s):
            anchors.append((idx, "class", f"sec_{_slug(s.split()[0].lower())}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 3. OpenFL/Lime XML, QSP/KAG Visual-Novel & QuickBMS Scripts (#889)
# ---------------------------------------------------------------------------
_LIME_TAG_RX = re.compile(r"^\s*<(project|meta|app|window|source|haxelib|haxedef|assets|icon|section|target|architecture|ndll|define)\b([^>]*)")
_QSRC_LOC_RX = re.compile(r"^#\s*([^\r\n]+)$")
_KAG_LABEL_RX = re.compile(r"^(\*[A-Za-z0-9_|-]+|\[macro\s+name=[\"']?([^\"'\s\]]+))")
_QBMS_FN_RX = re.compile(r"^\s*(startfunction|comtype|encryption|idstring|get|findloc)\s+([A-Za-z0-9_.\"-]+)", re.IGNORECASE)
_TW3_PASSAGE_RX = re.compile(r"^::\s*([^\[{\r\n]+)")
_YARN2_NODE_RX = re.compile(r"^title:\s*(.+)$")


def extract_openfl_lime_qsp_quickbms_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "lime"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        if ext in {"lime", "nmml"}:
            ml = _LIME_TAG_RX.match(line)
            if ml:
                tag = ml.group(1)
                ma = _XML_NM_ATTR_RX.search(ml.group(2))
                nm = f"{tag}_{_slug(ma.group(1))}" if ma else f"{tag}_L{idx}"
                anchors.append((idx, "imports" if tag in {"haxelib", "source"} else "class", nm, line))
            continue
        if ext == "qsrc":
            mq = _QSRC_LOC_RX.match(line)
            if mq:
                anchors.append((idx, "func", f"loc_{_slug(mq.group(1))}", line))
            continue
        if ext in {"kag", "nscripter", "onscripter"}:
            if s.startswith(";"):
                continue
            mk = _KAG_LABEL_RX.match(line)
            if mk:
                nm = mk.group(2) or mk.group(1).lstrip("*")
                anchors.append((idx, "func", f"lbl_{_slug(nm)}", line))
            continue
        if ext == "quickbms":
            if s.startswith("#"):
                continue
            mq = _QBMS_FN_RX.match(line)
            if mq and mq.group(1).lower() in {"startfunction", "comtype", "encryption"}:
                anchors.append((idx, "func" if mq.group(1).lower() == "startfunction" else "const", f"{mq.group(1).lower()}_{_slug(mq.group(2))}", line))
            continue
        if ext in {"tw3", "twine"}:
            mt = _TW3_PASSAGE_RX.match(line)
            if mt:
                anchors.append((idx, "func", f"passage_{_slug(mt.group(1))}", line))
            continue
        if ext == "yarn2":
            my = _YARN2_NODE_RX.match(line)
            if my:
                anchors.append((idx, "func", f"node_{_slug(my.group(1))}", line))
            continue
        if ext == "ink2" and re.match(r"^(?:={2,3}\s*[A-Za-z_]\w*|INCLUDE\s+\S+)", s):
            anchors.append((idx, "func", f"knot_{_slug(s)}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 4. Retro 6502/6809/8051/Z80 Assembly, Graphviz & TeXmacs/SWIFT-MT (#890)
# ---------------------------------------------------------------------------
_ASM_LBL_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_.$]*)\s*:(?!\s*=)|^\s*\.(?:proc|macro|segment|section|include)\s+([A-Za-z0-9_.\"-]+)", re.IGNORECASE)
_GV_BLK_RX = re.compile(r"^\s*(?:strict\s+)?(digraph|graph|subgraph)\s+[\"']?([A-Za-z0-9_.-]+)")
_SWIFTMT_BLK_RX = re.compile(r"^\{([1-5]):|^:(\d{2}[A-Z]?):")
_TM_TAG_RX = re.compile(r"^<\\?(section|subsection|subsubsection|chapter|assign|theorem|proof|TeXmacs)\|([^>}|]*)")


def extract_retro_asm_graphviz_texmacs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "asm65"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        if ext in {"a09", "asm65", "s51", "z80a"}:
            if s.startswith((";", "*", "//")):
                continue
            ma = _ASM_LBL_RX.match(line)
            if ma:
                nm = ma.group(1) or ma.group(2)
                anchors.append((idx, "func", _slug(nm), line))
            continue
        if ext in {"neato", "circo", "fdp", "sfdp", "twopi"}:
            if s.startswith(("//", "#")):
                continue
            mg = _GV_BLK_RX.match(line)
            if mg:
                anchors.append((idx, "class", f"{mg.group(1)}_{_slug(mg.group(2))}", line))
            continue
        if ext == "swiftmt":
            ms = _SWIFTMT_BLK_RX.match(line)
            if ms:
                anchors.append((idx, "block", f"mt_{ms.group(1) or ms.group(2)}_L{idx}", line))
            continue
        if ext == "texmacs":
            mt = _TM_TAG_RX.match(s)
            if mt:
                anchors.append((idx, "doc", f"{mt.group(1)}_{_slug(mt.group(2) or f'L{idx}')}", line))
            continue
        if ext == "freemind" and "<node " in line:
            m = re.search(r'\bTEXT\s*=\s*"([^"]+)"', line)
            if m and len(line) - len(line.lstrip()) <= 6:
                anchors.append((idx, "doc", f"node_{_slug(m.group(1))}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 5. GraphQL Schema .gqls, PowerQuery, DB Migrations & Bio/XDS Specs (#891)
# ---------------------------------------------------------------------------
_GQLS_DECL_RX = re.compile(r"^\s*(?:extend\s+)?(schema|type|interface|union|enum|input|scalar|directive)\s+([@A-Za-z_][A-Za-z0-9_]*)")
_PQ_LET_RX = re.compile(r"^\s*(section\s+([A-Za-z_][\w.]*)|shared\s+([A-Za-z_][\w.]*)\s*=|([A-Za-z_][A-Za-z0-9_]*)\s*=\s*\([^)]*\)\s*=>)")
_XDS_KEY_RX = re.compile(r"^([A-Z][A-Z0-9_]+)\s*=")
_LIQ_TAG_RX = re.compile(r"^\s*<(databaseChangeLog|changeSet|createTable|addColumn|createIndex|sql)\b([^>]*)")


def extract_gqls_powerquery_bio_xds_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "gqls"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        if ext == "gqls":
            if s.startswith("#"):
                continue
            mg = _GQLS_DECL_RX.match(line)
            if mg:
                anchors.append((idx, "class", f"{mg.group(1)}_{_slug(mg.group(2))}", line))
            continue
        if ext == "powerquery":
            if s.startswith("//"):
                continue
            mp = _PQ_LET_RX.match(line)
            if mp:
                nm = mp.group(2) or mp.group(3) or mp.group(4)
                anchors.append((idx, "class" if mp.group(2) else "func", _slug(nm), line))
            continue
        if ext == "liquibase":
            ml = _LIQ_TAG_RX.match(line)
            if ml:
                ma = _XML_NM_ATTR_RX.search(ml.group(2))
                nm = f"{ml.group(1)}_{_slug(ma.group(1))}" if ma else f"{ml.group(1)}_L{idx}"
                anchors.append((idx, "func" if ml.group(1) == "changeSet" else "class", nm, line))
            continue
        if ext == "xds":
            if s.startswith("!"):
                continue
            mx = _XDS_KEY_RX.match(line)
            if mx:
                anchors.append((idx, "const", f"xds_{mx.group(1).lower()}", line))
            continue
        if ext in {"cqlsh", "flyway", "dbt"}:
            if s.startswith(("--", "#")):
                continue
            m = re.match(r"^\s*(CREATE|ALTER|DROP|INSERT|SELECT|WITH|USE)\b\s*(.*)", line, re.I)
            if m:
                anchors.append((idx, "func", f"{m.group(1).lower()}_{_slug(m.group(2)[:32], f'L{idx}')}", line))
            continue
        if ext == "vcf4" and s.startswith("#CHROM"):
            anchors.append((idx, "class", "vcf_records", line))
            continue
        if ext == "bdg" and s.startswith("track "):
            anchors.append((idx, "class", f"track_L{idx}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


