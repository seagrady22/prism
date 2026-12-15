"""Skeleton extractors for Tier-55 universal OSS languages (stdlib only):
SPARQL Graph Query (`.rq`, `.sparql`), RDF Turtle Ontology (`.ttl`),
Cypher / CQL Graph & Wide-Column Query (`.cypher`, `.cql`),
PRQL Pipelined Relational Query (`.prql`), and Systemd Unit (`.service`, `.timer`, `.socket`).

Expands Prism v10.2 to 261 universal languages (100% Python stdlib, zero external deps).

Every extractor enforces the strict Prism `SkeletonEvent` contract:
  - 1-based inclusive `(start_line, end_line)`, strictly ordered & disjoint (`next.start_line > prev.end_line`)
  - Leading comments / docstrings attached to their declaration
  - Non-empty clipped `signature`
  - Container declarations emit a header span (`start..line before first member`) with
    `container_end_line` on the container's closing line so nested members remain disjoint.
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _find_open_brace_or_semi, _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_sparql_skeleton",
    "extract_turtle_skeleton",
    "extract_cypher_skeleton",
    "extract_prql_skeleton",
    "extract_systemd_skeleton",
]


def _fallback_doc_event(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    for ln in lines:
        s = ln.strip()
        if s:
            return (_mk(lines, path, 0, n - 1, kind, unique("file_doc", 1), band, _sig_from_line(s)),)
    return ()


def _attach_prefix_doc(lines: Sequence[str], idx: int, floor: int, prefixes: tuple[str, ...]) -> int:
    cur = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            k -= 1
            continue
        if any(s.startswith(p) for p in prefixes):
            cur = k
            k -= 1
            continue
        break
    return cur


# =============================================================================
# 1. SPARQL (.rq, .sparql)
# =============================================================================

_SPQ_PREF_RX = re.compile(r"^\s*(?:PREFIX|BASE)\b", re.I)
_SPQ_QUERY_RX = re.compile(r"^\s*(SELECT|CONSTRUCT|ASK|DESCRIBE|INSERT|DELETE|WITH|LOAD|CLEAR|DROP|CREATE|ADD|MOVE|COPY)\b", re.I)


def extract_sparql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """SPARQL (`.rq`, `.sparql`): `PREFIX`/`BASE` headers and `SELECT`/`CONSTRUCT`/`ASK`/`DESCRIBE`/`INSERT`/`DELETE` queries."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        raw = lines[i]
        s = raw.strip()
        if not s or s.startswith("#"):
            i += 1
            continue

        if _SPQ_PREF_RX.match(s):
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            j = i + 1
            while j < n and (not lines[j].strip() or lines[j].lstrip().startswith("#") or _SPQ_PREF_RX.match(lines[j])):
                j += 1
            en = j - 1
            while en > i and (not lines[en].strip() or lines[en].lstrip().startswith("#")):
                en -= 1
            events.append(_mk(lines, path, st, en, "imports", unique("prefixes", st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = floor
            continue

        mq = _SPQ_QUERY_RX.match(s)
        if mq:
            kw = mq.group(1).upper()
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            # Scan until next top-level PREFIX/query or semicolon-separated update
            j = i + 1
            depth = s.count("{") - s.count("}")
            while j < n:
                js = lines[j].split("#", 1)[0].strip()
                if depth <= 0 and (_SPQ_PREF_RX.match(js) or _SPQ_QUERY_RX.match(js)):
                    break
                depth += js.count("{") - js.count("}")
                if depth <= 0 and js.endswith(";"):
                    j += 1
                    break
                j += 1
            en = j - 1
            if j < n:
                nxt_st = _attach_prefix_doc(lines, j, i + 1, ("#",))
                en = min(en, nxt_st - 1)
            while en > i and not lines[en].strip():
                en -= 1
            events.append(_mk(lines, path, st, max(i, en), "func", unique(f"{kw}_L{i+1}", st + 1), b, _sig_from_line(raw)))
            floor = max(i, en) + 1
            i = floor
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 2. RDF Turtle (.ttl)
# =============================================================================

_TTL_PREF_RX = re.compile(r"^\s*(?:@prefix|@base|PREFIX|BASE)\b", re.I)
_TTL_SUBJ_RX = re.compile(r"^(<[^>]+>|[A-Za-z_][A-Za-z0-9_.-]*:[A-Za-z0-9_./#-]*|:[A-Za-z0-9_./#-]+|_:[A-Za-z0-9_.-]+)")


def extract_turtle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """RDF Turtle (`.ttl`): `@prefix`/`@base` blocks and col-0 RDF resource triple stanzas ending with `.`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def _strip_ttl_comment(ln: str) -> str:
        in_s = False
        in_uri = False
        for idx_c, ch in enumerate(ln):
            if in_uri:
                if ch == ">":
                    in_uri = False
            elif in_s:
                if ch == '"':
                    in_s = False
            else:
                if ch == "<":
                    in_uri = True
                elif ch == '"':
                    in_s = True
                elif ch == "#":
                    return ln[:idx_c]
        return ln

    def _find_stanza_end(start: int) -> int:
        in_tstr = False
        for k in range(start, n):
            ln = lines[k]
            # Track """ triple-quoted literals
            cnt = ln.count('"""') + ln.count("'''")
            if cnt % 2 == 1:
                in_tstr = not in_tstr
            if in_tstr:
                continue
            code = _strip_ttl_comment(ln).rstrip()
            if code.endswith("."):
                return k
        return n - 1

    while i < n:
        raw = lines[i]
        s = raw.strip()
        if not s or s.startswith("#"):
            i += 1
            continue

        if _TTL_PREF_RX.match(s):
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            j = i + 1
            while j < n and (not lines[j].strip() or lines[j].lstrip().startswith("#") or _TTL_PREF_RX.match(lines[j])):
                j += 1
            en = j - 1
            while en > i and (not lines[en].strip() or lines[en].lstrip().startswith("#")):
                en -= 1
            events.append(_mk(lines, path, st, en, "imports", unique("prefixes", st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = floor
            continue

        if not raw[0].isspace():
            ms = _TTL_SUBJ_RX.match(raw)
            if ms:
                subj = ms.group(1).strip("<>")[:48]
                st = _attach_prefix_doc(lines, i, floor, ("#",))
                en = _find_stanza_end(i)
                events.append(_mk(lines, path, st, en, "type", unique(subj, st + 1), b, _sig_from_line(raw)))
                floor = en + 1
                i = max(i + 1, floor)
                continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 3. Cypher / CQL (.cypher, .cql)
# =============================================================================

_CYP_STMT_RX = re.compile(
    r"^\s*(MATCH|OPTIONAL\s+MATCH|CREATE|MERGE|CALL|WITH|LOAD\s+CSV|USING|ALTER|DROP|INSERT|UPDATE|DELETE|SELECT|USE|GRANT|REVOKE|TRUNCATE|BATCH|BEGIN)\b\s*([A-Za-z0-9_.()`:-]*)",
    re.I,
)


def extract_cypher_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Cypher / CQL (`.cypher`, `.cql`): semicolon-delimited graph/CQL statements (`MATCH`, `CREATE`, `MERGE`, `CALL`, `CREATE TABLE`)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def _strip_cyp(ln: str) -> str:
        for tok in ("//", "--"):
            p = ln.find(tok)
            if p >= 0:
                ln = ln[:p]
        return ln

    while i < n:
        raw = lines[i]
        code = _strip_cyp(raw).strip()
        if not code or code.startswith("/*") or code.startswith("*"):
            i += 1
            continue

        ms = _CYP_STMT_RX.match(code)
        if ms:
            kw = re.sub(r"\s+", "_", ms.group(1).upper())
            st = _attach_prefix_doc(lines, i, floor, ("//", "--", "#"))
            # Scan until `;` or next top-level statement after a blank line
            j = i
            en = i
            while j < n:
                jc = _strip_cyp(lines[j]).rstrip()
                if jc.endswith(";"):
                    en = j
                    break
                if j > i and not lines[j].strip():
                    nxt = j + 1
                    while nxt < n and not _strip_cyp(lines[nxt]).strip():
                        nxt += 1
                    if nxt < n and _CYP_STMT_RX.match(_strip_cyp(lines[nxt]).strip()):
                        en = j - 1
                        break
                en = j
                j += 1
            while en > i and not lines[en].strip():
                en -= 1
            events.append(_mk(lines, path, st, en, "func", unique(f"{kw}_L{i+1}", st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = max(i + 1, floor)
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 4. PRQL Pipelined Relational Query Language (.prql)
# =============================================================================

_PRQL_LET_RX = re.compile(r"^\s*(?:let|func)\s+([A-Za-z_][A-Za-z0-9_]*)")
_PRQL_MOD_RX = re.compile(r"^\s*module\s+([A-Za-z_][A-Za-z0-9_]*)")
_PRQL_META_RX = re.compile(r"^\s*prql\b")
_PRQL_FROM_RX = re.compile(r"^\s*from\s+([A-Za-z_][A-Za-z0-9_.-]*)")


def extract_prql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """PRQL (`.prql`): `prql` target headers, `module ... { ... }`, `let`/`func` pipeline definitions, and `from` queries."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    masked = [ln.split("#", 1)[0] for ln in lines]

    anchors: list[tuple[int, str, str]] = []
    i = 0
    while i < n:
        ml = masked[i]
        if not ml.strip() or ml[0] in (" ", "\t"):
            i += 1
            continue
        if _PRQL_META_RX.match(ml):
            anchors.append((i, "imports", "prql_header"))
            i += 1
            continue
        mm = _PRQL_MOD_RX.match(ml)
        if mm:
            ol, cl, has_b = _find_open_brace_or_semi(masked, i, n)
            anchors.append((i, "class", mm.group(1)))
            i = max(i + 1, cl + 1) if has_b and ol >= i else i + 1
            continue
        mlt = _PRQL_LET_RX.match(ml)
        if mlt:
            anchors.append((i, "func", mlt.group(1)))
            i += 1
            continue
        mf = _PRQL_FROM_RX.match(ml)
        if mf:
            anchors.append((i, "func", f"from:{mf.group(1)}"))
            i += 1
            continue
        i += 1

    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)

    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, nm) in enumerate(anchors):
        if idx < floor:
            continue
        st = _attach_prefix_doc(lines, idx, floor, ("#",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = max(idx, _attach_prefix_doc(lines, nxt, idx + 1, ("#",)) - 1) if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        events.append(_mk(lines, path, st, en, kind, unique(nm, st + 1), b, _sig_from_line(lines[idx])))
        floor = en + 1
    return tuple(events)


# =============================================================================
# 5. Systemd Unit Files (.service, .timer, .socket)
# =============================================================================

_SYS_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]\s*$")


def extract_systemd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Systemd Units (`.service`, `.timer`, `.socket`): `[Unit]`, `[Service]`, `[Timer]`, `[Socket]`, `[Install]` sections."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)

    secs: list[tuple[int, str]] = []
    for i, ln in enumerate(lines):
        m = _SYS_SEC_RX.match(ln)
        if m:
            secs.append((i, m.group(1).strip()))

    if not secs:
        return _fallback_doc_event(lines, path, b, unique)

    events: list[SkeletonEvent] = []
    floor = 0
    for si, (idx, nm) in enumerate(secs):
        st = _attach_prefix_doc(lines, idx, floor, ("#", ";"))
        nxt = secs[si + 1][0] if si + 1 < len(secs) else n
        en = max(idx, _attach_prefix_doc(lines, nxt, idx + 1, ("#", ";")) - 1) if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        events.append(_mk(lines, path, st, en, "section", unique(nm, st + 1), b, _sig_from_line(lines[idx])))
        floor = en + 1
    return tuple(events)
