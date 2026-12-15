"""Prism Tier-135 polyglot skeleton extractors (657-661: Analytical/Warehouse SQL Dialects Postgres-PSQL/DuckDB/ClickHouse/Trino/Snowflake/BigQuery .psql/.duckdb/.clickhouse/.trino/.presto/.snowflake/.bigquery/.redshift/.vw_sql, 3D Scene Graphs SGI-OpenInventor/X3DV/VRML2/AC3D/Geomview-OOGL .iv/.x3dv/.vrml2/.ac3d/.oogl/.inc_pov, Formal CSP & Web/PKI Security Policies .csp/.openssl/.acme/.extfile/.ca_cnf/.hsts/.robots/.humans, NLP Sequence Tagging & ML Corpora IOB/CoNLL03/BRAT/FastText/SVMLight .iob/.iob2/.conll03/.brat/.standoff/.fasttext/.svmlight/.bio_ner, Classical Bioinformatics GFF2/GTF2/BED12/GCG & Parser-Gen Menhir/BNFC .gff2/.gtf2/.bed12/.gcg/.frn/.menhir/.bnfc).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_warehouse_psql_duckdb_sql_skeleton",
    "extract_openinventor_x3dv_oogl_scene_skeleton",
    "extract_csp_openssl_websec_policy_skeleton",
    "extract_iob_conll03_brat_ml_corpus_skeleton",
    "extract_gff2_gtf2_menhir_bio_gram_skeleton",
]

TIER135_SUFFIXES = (
    ".psql", ".duckdb", ".clickhouse", ".trino", ".presto", ".snowflake", ".bigquery", ".redshift", ".vw_sql",
    ".iv", ".x3dv", ".vrml2", ".ac3d", ".oogl", ".inc_pov",
    ".csp", ".openssl", ".acme", ".extfile", ".ca_cnf", ".hsts", ".robots", ".humans",
    ".iob", ".iob2", ".conll03", ".brat", ".standoff", ".fasttext", ".svmlight", ".bio_ner",
    ".gff2", ".gtf2", ".bed12", ".gcg", ".frn", ".menhir", ".bnfc",
)


def _make_ev(lines: List[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None = None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    eff_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, eff_band, sig_clean)


def _dedup_id(base: str, seen: dict[str, int]) -> str:
    n = seen.get(base, 0) + 1
    seen[base] = n
    return base if n == 1 else f"{base}#{n}"


def _emit_chunks(lines: List[str], path: str, s: int, e: int, kind: str, prefix: str, seen: dict[str, int], max_chunk: int = 120, band: str | None = None) -> List[SkeletonEvent]:
    out: List[SkeletonEvent] = []
    cur = s
    while cur <= e:
        end = min(e, cur + max_chunk - 1)
        cs, ce = cur, end
        while cs <= ce and not lines[cs - 1].strip():
            cs += 1
        while ce >= cs and not lines[ce - 1].strip():
            ce -= 1
        if cs <= ce:
            out.append(_make_ev(lines, path, kind, _dedup_id(f"{prefix}:L{cs}", seen), cs, ce, lines[cs - 1].strip(), band=band))
        cur = end + 1
    return out


def _finalize_disjoint(path: str, lines: List[str], events: List[SkeletonEvent], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    if not n:
        return []
    seen: dict[str, int] = {}
    if not events:
        return _emit_chunks(lines, path, 1, n, "module", fallback, seen, band=band)
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    out: List[SkeletonEvent] = []
    prev_end = 0
    for ev in events:
        s = max(ev.start_line, prev_end + 1)
        e = min(ev.end_line, n)
        if s > e:
            continue
        if s > prev_end + 1:
            out.extend(_emit_chunks(lines, path, prev_end + 1, s - 1, "const", f"{fallback}_gap", seen))
        if s != ev.start_line or e != ev.end_line:
            ev = _make_ev(lines, path, ev.kind, ev.event_id, s, e, ev.signature)
        out.append(ev)
        prev_end = e
    if prev_end < n:
        out.extend(_emit_chunks(lines, path, prev_end + 1, n, "const", f"{fallback}_tail", seen))
    return out


def _clean_ident(raw: str, default: str = "item") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw.strip()).strip("_")
    return cleaned[:56] if cleaned else default


def _build_from_anchors(
    lines: List[str],
    path: str,
    anchors: List[Tuple[int, str, str, str]],
    fallback: str,
    max_chunk: int = 120,
    band: str | None = None,
) -> List[SkeletonEvent]:
    n = len(lines)
    if not anchors:
        return _finalize_disjoint(path, lines, [], fallback, band=band)
    seen: dict[str, int] = {}
    events: List[SkeletonEvent] = []
    for idx, (ln, kind, label, sig) in enumerate(anchors):
        end = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        while end > ln and not lines[end - 1].strip():
            end -= 1
        if end - ln + 1 <= max_chunk:
            events.append(_make_ev(lines, path, kind, _dedup_id(label, seen), ln, end, sig, band=band))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(label, seen), ln, ln + max_chunk - 1, sig, band=band))
            events.extend(_emit_chunks(lines, path, ln + max_chunk, end, "const", f"{label}_cont", seen, max_chunk, band=band))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


# 657: Analytical/Warehouse SQL Dialects (.psql/.duckdb/.clickhouse/.trino/.presto/.snowflake/.bigquery/.redshift/.vw_sql)
_WH_SQL_RE = re.compile(
    r"^\s*(?:"
    r"CREATE\s+(?:OR\s+REPLACE\s+)?(?:TEMP(?:ORARY)?\s+|MATERIALIZED\s+|EXTERNAL\s+)?(TABLE|VIEW|FUNCTION|PROCEDURE|MACRO|SCHEMA|DATABASE|INDEX|TYPE|TRIGGER)\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"']?([A-Za-z0-9_.$]+)"
    r"|WITH\s+(?:RECURSIVE\s+)?([A-Za-z_][A-Za-z0-9_]*)\s+AS\s*\("
    r"|\\(set|i|ir|echo|connect|copy)\s+(\S+)"
    r"|(ALTER|DROP|INSERT\s+INTO|COPY|MERGE\s+INTO)\s+(?:TABLE\s+)?[`\"']?([A-Za-z0-9_.$]+)"
    r")",
    re.IGNORECASE,
)


def extract_warehouse_psql_duckdb_sql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("--", "/*", "#")):
            continue
        m = _WH_SQL_RE.match(ln)
        if m:
            if m.group(2):
                kind = "function" if m.group(1).upper() in ("FUNCTION", "PROCEDURE", "MACRO") else "class"
                anchors.append((idx, kind, f"sql:{_clean_ident(m.group(2))}", st))
            elif m.group(3):
                anchors.append((idx, "function", f"cte:{_clean_ident(m.group(3))}", st))
            elif m.group(4):
                anchors.append((idx, "const", f"psql:{_clean_ident(m.group(5))}", st))
            else:
                anchors.append((idx, "function", f"dml:{_clean_ident(m.group(7) or f'L{idx}')}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "wh_sql", band=band))


# 658: 3D Scene Graphs SGI-OpenInventor/X3DV/VRML2/AC3D/Geomview-OOGL (.iv/.x3dv/.vrml2/.ac3d/.oogl/.inc_pov)
_SCENE3D_RE = re.compile(
    r"^\s*(?:"
    r"(?:DEF|PROTO|EXTERNPROTO)\s+([A-Za-z_][A-Za-z0-9_.-]*)"
    r"|(Separator|Transform|Shape|Group|Switch|LOD|IndexedFaceSet|Coordinate3?|Material|Appearance|DirectionalLight|PerspectiveCamera)\s*\{"
    r"|(?:OBJECT|MATERIAL)\s+[\"']?([A-Za-z0-9_.-]+)"
    r"|#(?:declare|macro)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r")"
)


def extract_openinventor_x3dv_oogl_scene_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or (st.startswith("#") and not st.startswith(("#declare", "#macro"))):
            continue
        m = _SCENE3D_RE.match(ln)
        if m:
            if anchors and idx - anchors[-1][0] < 3:
                continue
            raw = m.group(1) or m.group(2) or m.group(3) or m.group(4) or f"L{idx}"
            anchors.append((idx, "class", f"sg:{_clean_ident(raw)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "scene3d", band=band))


# 659: Formal CSP & Web/PKI Security Policies (.csp/.openssl/.acme/.extfile/.ca_cnf/.hsts/.robots/.humans)
_CSP_SEC_RE = re.compile(
    r"^(?:"
    r"\s*\[([A-Za-z0-9_ .-]+)\]\s*$"
    r"|(?:channel|datatype|nametype|transparent|subtype)\s+([A-Za-z_][A-Za-z0-9_']*)"
    r"|([A-Z][A-Za-z0-9_']*)\s*(?:\([^)]*\))?\s*="
    r"|assert\s+([^\n]+)"
    r"|(User-agent|Sitemap|Disallow|Allow|Contact|Expires|Encryption)\s*:\s*([^\n]+)"
    r")"
)


def extract_csp_openssl_websec_policy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("--", "#", "//")):
            continue
        m = _CSP_SEC_RE.match(ln)
        if m:
            if m.group(1):
                anchors.append((idx, "class", f"pki:{_clean_ident(m.group(1))}", st))
            elif m.group(2):
                anchors.append((idx, "const", f"csp:{_clean_ident(m.group(2))}", st))
            elif m.group(3):
                anchors.append((idx, "function", f"proc:{_clean_ident(m.group(3))}", st))
            elif m.group(4):
                anchors.append((idx, "function", f"assert:L{idx}", st))
            else:
                if anchors and idx - anchors[-1][0] < 3:
                    continue
                anchors.append((idx, "const", f"pol:{_clean_ident(m.group(5) or f'L{idx}')}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "csp_sec", band=band))


# 660: NLP Sequence Tagging & ML Corpora (.iob/.iob2/.conll03/.brat/.standoff/.fasttext/.svmlight/.bio_ner)
_CORPUS_ML_RE = re.compile(
    r"^(?:"
    r"-DOCSTART-|\s*#\s*(?:sent_id|doc_id|text)\s*[:=]\s*([^\n]+)"
    r"|(__label__[A-Za-z0-9_.-]+)"
    r"|([TREMNA*]\d+)\t([A-Za-z0-9_.-]+)"
    r")"
)


def extract_iob_conll03_brat_ml_corpus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st:
            continue
        m = _CORPUS_ML_RE.match(ln)
        if m:
            if anchors and idx - anchors[-1][0] < 8:
                continue
            raw = m.group(1) or m.group(2) or m.group(3) or f"doc_L{idx}"
            anchors.append((idx, "const", f"ml:{_clean_ident(raw)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "ml_corpus", band=band))


# 661: Classical Bioinformatics GFF2/GTF2/BED12/GCG & Menhir/BNFC (.gff2/.gtf2/.bed12/.gcg/.frn/.menhir/.bnfc)
_BIO_GRAM_RE = re.compile(
    r"^(?:"
    r"##(?:gff-version|sequence-region|FASTA|species)\s*([^\n]*)"
    r"|(?:%[a-z]+|entrypoint|entrypoints|comment|token|layout|rules|coercions)\s+([A-Za-z0-9_ ,.-]+)"
    r"|([A-Za-z_][A-Za-z0-9_]*)\.\s*(?:[A-Za-z_][A-Za-z0-9_]*)\s*::="
    r"|([a-z_][a-z0-9_]*)\s*:\s*$"
    r"|([A-Za-z0-9_.-]+)\t[^\t]+\t(gene|mRNA|transcript|CDS|exon)\t"
    r")"
)


def extract_gff2_gtf2_menhir_bio_gram_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or (st.startswith("#") and not st.startswith("##")):
            continue
        m = _BIO_GRAM_RE.match(ln)
        if m:
            if anchors and idx - anchors[-1][0] < 4 and m.group(6):
                continue
            raw = m.group(1) or m.group(2) or m.group(3) or m.group(4) or (f"{m.group(5)}_{m.group(6)}" if m.group(5) else f"L{idx}")
            kind = "function" if (m.group(3) or m.group(4)) else "class"
            anchors.append((idx, kind, f"bg:{_clean_ident(raw)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "bio_gram", band=band))
