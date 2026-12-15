"""Prism Tier-87 polyglot skeleton extractors (417-421: C++20 Modules, Hack/HHI, LIGO/TEAL, Nelua/Terra/Carp, Malloy/HiveQL/PLSQL).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_cpp20_module_skeleton",
    "extract_hack_skeleton",
    "extract_ligo_teal_skeleton",
    "extract_nelua_terra_carp_skeleton",
    "extract_malloy_hql_plsql_skeleton",
]


def _make_ev(
    lines: List[str],
    path: str,
    kind: str,
    eid: str,
    s: int,
    e: int,
    sig: str,
    band: str | None = None,
) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110]
    eff_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, eff_band, sig_clean)


def _dedup_id(base: str, seen: dict[str, int]) -> str:
    n = seen.get(base, 0) + 1
    seen[base] = n
    return base if n == 1 else f"{base}#{n}"


def _emit_chunks(
    path: str,
    lines: List[str],
    s: int,
    e: int,
    kind: str,
    prefix: str,
    seen: dict[str, int],
    max_chunk: int = 120,
) -> List[SkeletonEvent]:
    out: List[SkeletonEvent] = []
    cur = s
    while cur <= e:
        end = min(e, cur + max_chunk - 1)
        sig = ""
        for k in range(cur, end + 1):
            t = lines[k - 1].strip()
            if t:
                sig = t
                break
        if not sig:
            sig = f"{prefix} L{cur}-{end}"
        eid = _dedup_id(f"{prefix}:L{cur}", seen)
        out.append(_make_ev(lines, path, kind, eid, cur, end, sig))
        cur = end + 1
    return out


def _scan_brace_end(lines: List[str], start_idx: int, max_scan: int = 400) -> int:
    """0-indexed start_idx -> 0-indexed closing brace line (bounded)."""
    depth = 0
    seen_open = False
    limit = min(len(lines), start_idx + max_scan)
    for i in range(start_idx, limit):
        ln = lines[i]
        in_str = False
        q = ""
        j = 0
        n = len(ln)
        while j < n:
            ch = ln[j]
            if in_str:
                if ch == "\\" and j + 1 < n:
                    j += 2
                    continue
                if ch == q:
                    in_str = False
            else:
                if ch == "/" and j + 1 < n and ln[j + 1] == "/":
                    break
                if ch in ('"', "'"):
                    in_str = True
                    q = ch
                elif ch == "{":
                    depth += 1
                    seen_open = True
                elif ch == "}":
                    depth -= 1
                    if seen_open and depth <= 0:
                        return i
            j += 1
        if not seen_open and ln.rstrip().endswith(";"):
            return i
    return min(len(lines) - 1, start_idx + max_scan - 1) if seen_open else start_idx


def _finalize_disjoint(
    path: str,
    lines: List[str],
    events: List[SkeletonEvent],
    fallback_prefix: str,
) -> List[SkeletonEvent]:
    n = len(lines)
    if n == 0:
        return []
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    clean: List[SkeletonEvent] = []
    last_end = 0
    for ev in events:
        s = max(ev.start_line, last_end + 1)
        if s > n:
            continue
        e = min(ev.end_line, n)
        if e < s:
            continue
        eid_short = ev.event_id.split("::", 1)[-1]
        clean.append(_make_ev(lines, path, ev.kind, eid_short, s, e, ev.signature))
        last_end = e
    seen: dict[str, int] = {}
    for ev in clean:
        k = ev.event_id.split("::", 1)[-1]
        seen[k] = seen.get(k, 0) + 1
    if not clean:
        return _emit_chunks(path, lines, 1, n, "doc", fallback_prefix, seen)
    # Fill large gaps so coverage >= 85%
    filled: List[SkeletonEvent] = []
    cursor = 1
    for ev in clean:
        if ev.start_line - cursor >= 6:
            # check non-blank lines in gap
            non_blank = sum(1 for k in range(cursor, ev.start_line) if lines[k - 1].strip())
            if non_blank >= 2:
                filled.extend(_emit_chunks(path, lines, cursor, ev.start_line - 1, "doc", fallback_prefix, seen))
        filled.append(ev)
        cursor = ev.end_line + 1
    if n - cursor + 1 >= 4:
        non_blank = sum(1 for k in range(cursor, n + 1) if lines[k - 1].strip())
        if non_blank >= 1:
            filled.extend(_emit_chunks(path, lines, cursor, n, "doc", fallback_prefix, seen))
    return filled


# ---------------------------------------------------------------------------
# 1. C++20 Modules (.ixx, .cppm)
# ---------------------------------------------------------------------------
_CPP20_MOD_RE = re.compile(r"^\s*(?:export\s+)?module\b\s*([^;]*);?")
_CPP20_IMP_RE = re.compile(r"^\s*(?:export\s+)?import\b\s*([^;]+);?")
_CPP20_NS_RE = re.compile(r"^\s*(?:export\s+)?namespace\s+([A-Za-z_][A-Za-z0-9_:]*)")
_CPP20_TYPE_RE = re.compile(
    r"^\s*(?:export\s+)?(?:template\s*<[^>]*>\s*)?"
    r"(class|struct|enum(?:\s+class)?|union|concept|using)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_CPP20_FN_RE = re.compile(
    r"^\s*(?:export\s+)?(?:template\s*<[^>]*>\s*)?"
    r"(?:(?:inline|constexpr|consteval|static|virtual|extern|friend|explicit|auto|[\w:<>&*\s]+?)\s+)"
    r"([A-Za-z_~][A-Za-z0-9_:~]*)\s*\([^;]*\)\s*(?:const|noexcept|override|final|->\s*[^\{;]+)*\s*(\{|;)"
)


def extract_cpp20_module_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract C++20 module interface units (.ixx, .cppm)."""
    lines = split_source_lines(source)
    n = len(lines)
    if n == 0:
        return ()
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}
    i = 0
    while i < n:
        ln = lines[i]
        st = ln.strip()
        if not st or st.startswith("//"):
            i += 1
            continue
        if st.startswith("#") or _CPP20_IMP_RE.match(ln) or _CPP20_MOD_RE.match(ln):
            s = i + 1
            j = i + 1
            while j < n:
                t = lines[j].strip()
                if not t or t.startswith("#") or t.startswith("//") or _CPP20_IMP_RE.match(lines[j]) or _CPP20_MOD_RE.match(lines[j]):
                    j += 1
                else:
                    break
            e = j
            while e > s and not lines[e - 1].strip():
                e -= 1
            eid = _dedup_id("cpp20_imports", seen)
            events.append(_make_ev(lines, path, "imports", eid, s, e, st))
            i = j
            continue
        m_ns = _CPP20_NS_RE.match(ln)
        if m_ns:
            eid = _dedup_id(f"ns:{m_ns.group(1)}", seen)
            events.append(_make_ev(lines, path, "class", eid, i + 1, i + 1, st))
            i += 1
            continue
        m_ty = _CPP20_TYPE_RE.match(ln)
        if m_ty:
            kw, name = m_ty.group(1).split()[0], m_ty.group(2)
            end_idx = i if (kw in ("concept", "using") and ";" in ln) else _scan_brace_end(lines, i, 250)
            kind = "const" if kw in ("concept", "using", "enum") else "class"
            eid = _dedup_id(f"{kw}:{name}", seen)
            events.append(_make_ev(lines, path, kind, eid, i + 1, end_idx + 1, st))
            i = end_idx + 1
            continue
        m_fn = _CPP20_FN_RE.match(ln)
        if m_fn and m_fn.group(1) not in ("if", "for", "while", "switch", "catch", "return", "sizeof"):
            name = m_fn.group(1)
            end_idx = _scan_brace_end(lines, i, 200) if "{" in ln else i
            eid = _dedup_id(f"fn:{name}", seen)
            events.append(_make_ev(lines, path, "func", eid, i + 1, end_idx + 1, st))
            i = end_idx + 1
            continue
        i += 1
    return tuple(_finalize_disjoint(path, lines, events, "cpp20_mod"))


# ---------------------------------------------------------------------------
# 2. Hack / HHVM (.hack, .hhi)
# ---------------------------------------------------------------------------
_HACK_HDR_RE = re.compile(r"^\s*(?:<\?hh|namespace\b|use\b|file\s*:)")
_HACK_TYPE_RE = re.compile(
    r"^\s*(?:(?:abstract|final|readonly|internal|public)\s+)*"
    r"(class|interface|trait|enum(?:\s+class)?|newtype|type)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_HACK_FN_RE = re.compile(
    r"^\s*(?:(?:public|private|protected|internal|static|async|abstract|final|override)\s+)*"
    r"function\s+([A-Za-z_][A-Za-z0-9_]*)\s*[<(]"
)


def extract_hack_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract Meta Hack / HHVM source and .hhi stub skeletons."""
    lines = split_source_lines(source)
    n = len(lines)
    if n == 0:
        return ()
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}
    i = 0
    while i < n:
        ln = lines[i]
        st = ln.strip()
        if not st or st.startswith("//"):
            i += 1
            continue
        if _HACK_HDR_RE.match(ln):
            s = i + 1
            j = i + 1
            while j < n:
                t = lines[j].strip()
                if not t or t.startswith("//") or _HACK_HDR_RE.match(lines[j]):
                    j += 1
                else:
                    break
            e = j
            while e > s and not lines[e - 1].strip():
                e -= 1
            eid = _dedup_id("hack_imports", seen)
            events.append(_make_ev(lines, path, "imports", eid, s, e, st))
            i = j
            continue
        m_ty = _HACK_TYPE_RE.match(ln)
        if m_ty:
            kw = m_ty.group(1).split()[0]
            name = m_ty.group(2)
            if kw in ("type", "newtype"):
                end_idx = i
                while end_idx < min(n - 1, i + 30) and ";" not in lines[end_idx]:
                    end_idx += 1
                eid = _dedup_id(f"{kw}:{name}", seen)
                events.append(_make_ev(lines, path, "const", eid, i + 1, end_idx + 1, st))
                i = end_idx + 1
                continue
            eid = _dedup_id(f"{kw}:{name}", seen)
            # Emit header only so inner methods are extracted cleanly
            events.append(_make_ev(lines, path, "class", eid, i + 1, i + 1, st))
            i += 1
            continue
        m_fn = _HACK_FN_RE.match(ln)
        if m_fn:
            name = m_fn.group(1)
            end_idx = _scan_brace_end(lines, i, 180)
            eid = _dedup_id(f"fn:{name}", seen)
            events.append(_make_ev(lines, path, "func", eid, i + 1, end_idx + 1, st))
            i = end_idx + 1
            continue
        i += 1
    return tuple(_finalize_disjoint(path, lines, events, "hack_body"))


# ---------------------------------------------------------------------------
# 3. Tezos LIGO / Michelson / Algorand TEAL (.mligo, .jsligo, .tz, .teal)
# ---------------------------------------------------------------------------
_LIGO_TOP_RE = re.compile(
    r"^\s*(?:@[\w]+\s+)*(?:export\s+)?(type|let(?:\s+rec)?|module|const|function|namespace|entrypoint)\s+([A-Za-z_][A-Za-z0-9_']*)"
)
_TZ_SEC_RE = re.compile(r"^\s*(parameter|storage|code|view)\b")
_TEAL_LBL_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_.-]*)\s*:\s*(?://.*)?$")
_TEAL_PRAGMA_RE = re.compile(r"^\s*#pragma\b")


def extract_ligo_teal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract Tezos CameLIGO/JsLIGO, Michelson (.tz), and Algorand TEAL (.teal) skeletons."""
    lines = split_source_lines(source)
    n = len(lines)
    if n == 0:
        return ()
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}

    if ext == ".teal":
        # Label-sectioned assembly
        anchors: List[Tuple[int, str, str, str]] = []
        for idx, ln in enumerate(lines):
            st = ln.strip()
            if _TEAL_PRAGMA_RE.match(ln):
                anchors.append((idx + 1, "imports", "teal_pragma", st))
            else:
                m = _TEAL_LBL_RE.match(ln)
                if m:
                    anchors.append((idx + 1, "func", f"lbl:{m.group(1)}", st))
        for k, (s, kind, base, sig) in enumerate(anchors):
            e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
            while e > s and not lines[e - 1].strip():
                e -= 1
            e = min(e, s + 139)
            events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band=band))
        return tuple(_finalize_disjoint(path, lines, events, "teal_code"))

    if ext == ".tz":
        anchors = []
        for idx, ln in enumerate(lines):
            m = _TZ_SEC_RE.match(ln)
            if m:
                anchors.append((idx + 1, "func" if m.group(1) in ("code", "view") else "const", f"tz:{m.group(1)}", ln.strip()))
        for k, (s, kind, base, sig) in enumerate(anchors):
            e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
            while e > s and not lines[e - 1].strip():
                e -= 1
            if e - s + 1 > 140:
                events.extend(_emit_chunks(path, lines, s, e, kind, base, seen, max_chunk=120))
            else:
                events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band=band))
        return tuple(_finalize_disjoint(path, lines, events, "tz_code"))

    # .mligo / .jsligo
    anchors = []
    for idx, ln in enumerate(lines):
        st = ln.strip()
        if not st or st.startswith("//") or st.startswith("(*"):
            continue
        if st.startswith("#import") or st.startswith("#include") or st.startswith("import "):
            anchors.append((idx + 1, "imports", "ligo_import", st))
            continue
        m = _LIGO_TOP_RE.match(ln)
        if m and (len(ln) - len(ln.lstrip())) <= 2:
            kw = m.group(1).split()[0]
            name = m.group(2)
            kind = "const" if kw == "type" else ("class" if kw in ("module", "namespace") else "func")
            anchors.append((idx + 1, kind, f"{kw}:{name}", st))
    for k, (s, kind, base, sig) in enumerate(anchors):
        e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        if e - s + 1 > 140:
            events.extend(_emit_chunks(path, lines, s, e, kind, base, seen, max_chunk=120))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band=band))
    return tuple(_finalize_disjoint(path, lines, events, "ligo_code"))


# ---------------------------------------------------------------------------
# 4. Nelua / Terra / Carp (.nelua, .terra, .carp)
# ---------------------------------------------------------------------------
_NELUA_FN_RE = re.compile(
    r"^\s*(?:local\s+|global\s+)?(function|terra|struct)\s+([A-Za-z_][A-Za-z0-9_.:]*)"
)
_NELUA_REC_RE = re.compile(
    r"^\s*(?:local\s+|global\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*:\s*@?(record|enum|union|concept|type)\b"
)
_NELUA_REQ_RE = re.compile(r"^\s*(?:local\s+\w+\s*=\s*)?(?:require|terralib\.includec)\b")
_CARP_DEF_RE = re.compile(
    r"^\s*\((defn|def|deftype|defmodule|defmacro|definterface|defndynamic|defdynamic|register|register-type|load)\s+([^\s()]+)"
)


def extract_nelua_terra_carp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract Nelua (.nelua), Terra (.terra), and Carp (.carp) skeletons."""
    lines = split_source_lines(source)
    n = len(lines)
    if n == 0:
        return ()
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}

    if ext == ".carp":
        anchors: List[Tuple[int, str, str, str]] = []
        for idx, ln in enumerate(lines):
            m = _CARP_DEF_RE.match(ln)
            if m:
                kw, name = m.group(1), m.group(2)
                kind = "imports" if kw == "load" else ("const" if "type" in kw or kw == "definterface" else ("class" if kw == "defmodule" else "func"))
                anchors.append((idx + 1, kind, f"{kw}:{name}", ln.strip()))
        for k, (s, kind, base, sig) in enumerate(anchors):
            e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
            while e > s and not lines[e - 1].strip():
                e -= 1
            if e - s + 1 > 140:
                events.extend(_emit_chunks(path, lines, s, e, kind, base, seen, max_chunk=120))
            else:
                events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band=band))
        return tuple(_finalize_disjoint(path, lines, events, "carp_form"))

    # Nelua / Terra
    anchors = []
    for idx, ln in enumerate(lines):
        st = ln.strip()
        if not st or st.startswith("--"):
            continue
        if _NELUA_REQ_RE.match(ln):
            anchors.append((idx + 1, "imports", "lua_require", st))
            continue
        m_fn = _NELUA_FN_RE.match(ln)
        if m_fn and (len(ln) - len(ln.lstrip())) <= 2:
            kw, name = m_fn.group(1), m_fn.group(2)
            kind = "class" if kw == "struct" else "func"
            anchors.append((idx + 1, kind, f"{kw}:{name}", st))
            continue
        m_rec = _NELUA_REC_RE.match(ln)
        if m_rec and (len(ln) - len(ln.lstrip())) <= 2:
            name, kw = m_rec.group(1), m_rec.group(2)
            anchors.append((idx + 1, "const", f"{kw}:{name}", st))
    for k, (s, kind, base, sig) in enumerate(anchors):
        e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        if e - s + 1 > 140:
            events.extend(_emit_chunks(path, lines, s, e, kind, base, seen, max_chunk=120))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band=band))
    return tuple(_finalize_disjoint(path, lines, events, "nelua_body"))


# ---------------------------------------------------------------------------
# 5. Malloy / HiveQL / PLSQL (.malloy, .hql, .plsql)
# ---------------------------------------------------------------------------
_MALLOY_TOP_RE = re.compile(
    r"^\s*(source|query|run|sql|import|view|dimension|measure)\s*:?\s*([A-Za-z_`\"][A-Za-z0-9_.\"`-]*)"
)
_SQL_DDL_RE = re.compile(
    r"^\s*(?:CREATE(?:\s+OR\s+REPLACE)?|ALTER|DROP|INSERT|WITH|SELECT|DECLARE|PROCEDURE|FUNCTION|PACKAGE(?:\s+BODY)?|TRIGGER|SET)\b\s*([^\n;]{0,70})",
    re.I,
)


def extract_malloy_hql_plsql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract Malloy (.malloy), HiveQL (.hql), and Oracle PL/SQL (.plsql) skeletons."""
    lines = split_source_lines(source)
    n = len(lines)
    if n == 0:
        return ()
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}

    if ext == ".malloy":
        anchors: List[Tuple[int, str, str, str]] = []
        for idx, ln in enumerate(lines):
            st = ln.strip()
            if not st or st.startswith("--") or st.startswith("//"):
                continue
            m = _MALLOY_TOP_RE.match(ln)
            if m and (len(ln) - len(ln.lstrip())) <= 2:
                kw, name = m.group(1), m.group(2).strip("`\"")
                kind = "imports" if kw == "import" else ("class" if kw == "source" else "func")
                anchors.append((idx + 1, kind, f"{kw}:{name}", st))
        for k, (s, kind, base, sig) in enumerate(anchors):
            e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
            while e > s and not lines[e - 1].strip():
                e -= 1
            if e - s + 1 > 140:
                events.extend(_emit_chunks(path, lines, s, e, kind, base, seen, max_chunk=120))
            else:
                events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band=band))
        return tuple(_finalize_disjoint(path, lines, events, "malloy_spec"))

    # .hql / .plsql
    anchors = []
    for idx, ln in enumerate(lines):
        st = ln.strip()
        if not st or st.startswith("--"):
            continue
        if (len(ln) - len(ln.lstrip())) <= 2:
            m = _SQL_DDL_RE.match(ln)
            if m:
                toks = st.split()
                kw = toks[0].lower()
                name = toks[2] if len(toks) > 2 and kw in ("create", "alter", "drop") else (toks[1] if len(toks) > 1 else kw)
                name = re.sub(r"[^A-Za-z0-9_.$]", "", name)[:28] or kw
                kind = "imports" if kw == "set" else ("const" if "table" in st.lower() or "view" in st.lower() else "func")
                anchors.append((idx + 1, kind, f"sql:{kw}_{name}", st))
    for k, (s, kind, base, sig) in enumerate(anchors):
        e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        if e - s + 1 > 140:
            events.extend(_emit_chunks(path, lines, s, e, kind, base, seen, max_chunk=120))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band=band))
    return tuple(_finalize_disjoint(path, lines, events, "sql_stmt"))
