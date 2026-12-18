"""Skeleton extractors for Tier-49 universal OSS languages (stdlib only):
Intel ISPC (`.ispc`), Futhark (`.fut`), Varnish VCL (`.vcl`),
GN Build (`.gn`, `.gni`), and Boogie Verification IR (`.bpl`).

Expands Prism v9.6 to 231 universal languages (100% Python stdlib, zero external deps).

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

from prism.lang_tier9 import _mask_c_like_lines
from prism.lang_tier12 import _find_open_brace_or_semi
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_ispc_skeleton",
    "extract_futhark_skeleton",
    "extract_vcl_skeleton",
    "extract_gn_skeleton",
    "extract_boogie_skeleton",
]


def _attach_c_doc_blank(lines: Sequence[str], idx: int, floor: int) -> int:
    cur = idx
    k = idx - 1
    in_blk = False
    while k >= floor:
        s = lines[k].strip()
        if in_blk:
            cur = k
            if "/*" in s:
                in_blk = False
            k -= 1
            continue
        if not s:
            k -= 1
            continue
        if s.startswith("//"):
            cur = k
            k -= 1
            continue
        if s.endswith("*/"):
            cur = k
            if "/*" not in s:
                in_blk = True
            k -= 1
            continue
        break
    return cur


def _attach_hash_doc_blank(lines: Sequence[str], idx: int, floor: int) -> int:
    cur = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            k -= 1
            continue
        if s.startswith("#"):
            cur = k
            k -= 1
            continue
        break
    return cur


def _attach_dash_doc_blank(lines: Sequence[str], idx: int, floor: int) -> int:
    cur = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            k -= 1
            continue
        if s.startswith("--"):
            cur = k
            k -= 1
            continue
        break
    return cur


def _fallback_doc_event(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    sig_line = ""
    for ln in lines:
        s = ln.strip()
        if s:
            sig_line = s
            break
    if not sig_line:
        return ()
    return (
        _mk(
            lines,
            path,
            0,
            n - 1,
            kind,
            unique("file_doc", 1),
            band,
            _sig_from_line(sig_line),
        ),
    )


# =============================================================================
# 1. Intel ISPC (.ispc)
# =============================================================================

_ISPC_INC_RX = re.compile(r"^\s*#\s*include\b")
_ISPC_DEF_RX = re.compile(
    r"^\s*#\s*(define|pragma|if|ifdef|ifndef|elif|else|endif|undef|error|warning)\b\s*([A-Za-z_][A-Za-z0-9_]*)?"
)
_ISPC_TYPE_RX = re.compile(
    r"^\s*(?:template\s*<[^>]*>\s*)?(?:typedef\s+)?(?:uniform\s+|varying\s+)?(struct|enum|union)\s+([A-Za-z_][A-Za-z0-9_]*)?"
)
_ISPC_FN_RX = re.compile(
    r"^\s*(?:(?:template\s*<[^>]*>|extern\s+\"[^\"]*\"|extern|static|inline|noinline|export|task|unmasked|uniform|varying|const|unsigned|signed|struct|enum|typename|__regcall|__vectorcall)\s+)*"
    r"[A-Za-z_][A-Za-z0-9_:<>*&\s]*?\b([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
_ISPC_CTRL_WORDS = frozenset(
    {
        "if", "for", "foreach", "foreach_tiled", "foreach_active", "foreach_unique",
        "while", "switch", "return", "sizeof", "cfor", "cif", "cwhile", "cdo",
        "launch", "delete", "new", "assert", "print",
    }
)
_ISPC_GLOBAL_RX = re.compile(
    r"^\s*(?:(?:extern|static|const|uniform|varying|unsigned|signed|typedef|using)\s+)+[A-Za-z_][A-Za-z0-9_:<>*&\s]*?\b([A-Za-z_][A-Za-z0-9_]*)"
)


def extract_ispc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Intel ISPC (`.ispc`): preprocessor `#include`/`#define`, `struct`/`enum`, `export`/`task`/`uniform` functions & globals."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_c_like_lines(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        raw = lines[i]
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        # 1. Coalesce #include directives
        if _ISPC_INC_RX.match(raw):
            start_i = _attach_c_doc_blank(lines, i, floor)
            j = i + 1
            while j < n and (not masked[j].strip() or _ISPC_INC_RX.match(lines[j])):
                j += 1
            end_i = j - 1
            while end_i > i and not lines[end_i].strip():
                end_i -= 1
            events.append(_mk(lines, path, start_i, end_i, "imports", unique("includes", start_i + 1), b, _sig_from_line(raw)))
            floor = end_i + 1
            i = floor
            continue

        # 2. #define macros (skip stray #if/#endif guards so code inside them parses cleanly)
        if re.match(r"^\s*#\s*define\b", raw):
            start_i = _attach_c_doc_blank(lines, i, floor)
            md = _ISPC_DEF_RX.match(raw)
            name = md.group(2) if md and md.group(2) else f"macro_L{i+1}"
            end_i = i
            while end_i + 1 < n and lines[end_i].rstrip().endswith("\\"):
                end_i += 1
            events.append(_mk(lines, path, start_i, end_i, "const", unique(name, start_i + 1), b, _sig_from_line(raw)))
            floor = end_i + 1
            i = floor
            continue

        if raw.lstrip().startswith("#"):
            i += 1
            continue

        # 3. struct / enum / union
        mt = _ISPC_TYPE_RX.match(ms)
        if mt and not ms.startswith("return "):
            kw = mt.group(1)
            name = mt.group(2) or f"{kw}_L{i+1}"
            open_l, close_l, _ = _find_open_brace_or_semi(masked, i, n)
            if open_l >= 0 and close_l >= i:
                start_i = _attach_c_doc_blank(lines, i, floor)
                end_i = close_l
                events.append(_mk(lines, path, start_i, end_i, "type" if kw == "enum" else "class", unique(name, start_i + 1), b, _sig_from_line(raw)))
                floor = end_i + 1
                i = max(i + 1, floor)
                continue

        # 4. Function definitions / prototypes
        probe_text = ms
        if "(" not in ms and ";" not in ms and "{" not in ms and i + 1 < n and masked[i + 1].strip():
            probe_text = ms + " " + masked[i + 1].strip()
        mf = _ISPC_FN_RX.match(probe_text)
        if mf and mf.group(1) not in _ISPC_CTRL_WORDS:
            name = mf.group(1)
            open_l, close_l, _ = _find_open_brace_or_semi(masked, i, n)
            if close_l >= i:
                start_i = _attach_c_doc_blank(lines, i, floor)
                sig = _sig_from_line(raw if "(" in raw else f"{raw.strip()} {lines[i+1].strip()}" if i + 1 < n else raw)
                events.append(_mk(lines, path, start_i, close_l, "func", unique(name, start_i + 1), b, sig))
                floor = close_l + 1
                i = max(i + 1, floor)
                continue

        # 5. Top-level globals / typedef / uniform tables
        mg = _ISPC_GLOBAL_RX.match(ms)
        if mg:
            name = mg.group(1)
            _, close_l, _ = _find_open_brace_or_semi(masked, i, n)
            end_i = close_l if close_l >= i else i
            start_i = _attach_c_doc_blank(lines, i, floor)
            events.append(_mk(lines, path, start_i, end_i, "const", unique(name, start_i + 1), b, _sig_from_line(raw)))
            floor = end_i + 1
            i = max(i + 1, floor)
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 2. Futhark (.fut)
# =============================================================================

def _mask_futhark_lines(lines: Sequence[str]) -> list[str]:
    out: list[str] = []
    for ln in lines:
        buf: list[str] = []
        j = 0
        m = len(ln)
        in_str = False
        while j < m:
            ch = ln[j]
            if in_str:
                if ch == "\\" and j + 1 < m:
                    buf.append("  ")
                    j += 2
                    continue
                if ch == '"':
                    in_str = False
                buf.append(" ")
                j += 1
                continue
            if ch == '"':
                in_str = True
                buf.append(" ")
                j += 1
                continue
            if ch == "-" and j + 1 < m and ln[j + 1] == "-":
                break
            buf.append(ch)
            j += 1
        out.append("".join(buf))
    return out


_FUT_IMP_RX = re.compile(r"^(?:local\s+)?(import|open)\b")
_FUT_MOD_RX = re.compile(r"^(?:local\s+)?module\s+(?:type\s+)?([A-Za-z_][A-Za-z0-9_']*)")
_FUT_DECL_RX = re.compile(
    r"^(?:local\s+)?(entry|def|let|val|type[\^~]?)\s+(\([^)]+\)|[A-Za-z_][A-Za-z0-9_']*|[!#$%&*+./<=>?@\\^|~:-]+)"
)
_FUT_MEMBER_RX = re.compile(
    r"^\s+(?:local\s+)?(entry|def|let|val|type[\^~]?|module(?:\s+type)?|open|import)\s+([A-Za-z_][A-Za-z0-9_']*|\([^)]+\)|\"[^\"]*\")"
)


def extract_futhark_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Futhark (`.fut`): `import`/`open`, `module`/`module type` containers, `entry`/`def`/`let`/`val`/`type`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_futhark_lines(lines)
    n = len(lines)

    anchors: list[tuple[int, str, str]] = []
    i = 0
    while i < n:
        ml = masked[i]
        if not ml.strip() or ml[0] in (" ", "\t"):
            i += 1
            continue
        if _FUT_IMP_RX.match(ml):
            anchors.append((i, "imports", "imports"))
            i += 1
            continue
        mm = _FUT_MOD_RX.match(ml)
        if mm:
            open_l, close_l, _ = _find_open_brace_or_semi(masked, i, n)
            anchors.append((i, "class", mm.group(1)))
            if open_l >= 0 and close_l >= i and "{" in masked[open_l]:
                i = max(i + 1, close_l + 1)
            else:
                i += 1
            continue
        md = _FUT_DECL_RX.match(ml)
        if md:
            kw = md.group(1)
            name = md.group(2).strip("()")
            k = "type" if kw.startswith("type") else ("func" if kw in ("entry", "def", "let", "val") else "const")
            anchors.append((i, k, name))
            i += 1
            continue
        i += 1

    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)

    events: list[SkeletonEvent] = []
    floor = 0
    a_idx = 0
    while a_idx < len(anchors):
        idx, kind, name = anchors[a_idx]
        if idx < floor:
            a_idx += 1
            continue

        if kind == "imports":
            start_i = _attach_dash_doc_blank(lines, idx, floor)
            end_a = a_idx
            while end_a + 1 < len(anchors) and anchors[end_a + 1][1] == "imports":
                if any(masked[k_ln].strip() for k_ln in range(anchors[end_a][0] + 1, anchors[end_a + 1][0])):
                    break
                end_a += 1
            end_i = anchors[end_a][0]
            events.append(_mk(lines, path, start_i, end_i, "imports", unique("imports", start_i + 1), b, _sig_from_line(lines[idx])))
            floor = end_i + 1
            a_idx = end_a + 1
            continue

        next_idx = anchors[a_idx + 1][0] if a_idx + 1 < len(anchors) else n
        start_i = _attach_dash_doc_blank(lines, idx, floor)

        if kind == "class":
            open_l, close_l, _ = _find_open_brace_or_semi(masked, idx, next_idx)
            if open_l >= 0 and close_l > open_l and "{" in masked[open_l]:
                mem_anchors: list[tuple[int, str, str]] = []
                base_indent: int | None = None
                for k_ln in range(open_l + 1, close_l):
                    ml = masked[k_ln]
                    if not ml.strip():
                        continue
                    mm = _FUT_MEMBER_RX.match(ml)
                    if mm:
                        ind = len(ml) - len(ml.lstrip(" \t"))
                        if base_indent is None or ind <= base_indent:
                            base_indent = ind
                            kw = mm.group(1)
                            mname = mm.group(2).strip('()"')
                            mkind = (
                                "imports" if kw in ("open", "import")
                                else "type" if kw.startswith("type")
                                else "class" if kw.startswith("module")
                                else "func"
                            )
                            mem_anchors.append((k_ln, mkind, mname))
                if mem_anchors:
                    first_m_start = _attach_dash_doc_blank(lines, mem_anchors[0][0], open_l + 1)
                    hdr_end = max(open_l, first_m_start - 1)
                    cname = unique(name, start_i + 1)
                    events.append(
                        _mk(
                            lines, path, start_i, hdr_end, "class", cname, b,
                            _sig_from_line(lines[idx]), container_end_line=close_l + 1,
                        )
                    )
                    m_floor = hdr_end + 1
                    for mi, (m_idx, m_kind, m_name) in enumerate(mem_anchors):
                        if m_idx < m_floor:
                            continue
                        m_start = _attach_dash_doc_blank(lines, m_idx, m_floor)
                        if mi + 1 < len(mem_anchors):
                            nxt_m_start = _attach_dash_doc_blank(lines, mem_anchors[mi + 1][0], m_idx + 1)
                            m_end = max(m_idx, nxt_m_start - 1)
                        else:
                            m_end = close_l
                        while m_end > m_idx and not lines[m_end].strip():
                            m_end -= 1
                        events.append(
                            _mk(
                                lines, path, m_start, m_end, m_kind,
                                unique(f"{cname}.{m_name}", m_start + 1), b,
                                _sig_from_line(lines[m_idx]),
                            )
                        )
                        m_floor = m_end + 1
                    floor = close_l + 1
                    a_idx += 1
                    continue
                else:
                    events.append(_mk(lines, path, start_i, close_l, "class", unique(name, start_i + 1), b, _sig_from_line(lines[idx])))
                    floor = close_l + 1
                    a_idx += 1
                    continue

        if next_idx < n:
            nxt_doc = _attach_dash_doc_blank(lines, next_idx, idx + 1)
            end_i = max(idx, nxt_doc - 1)
        else:
            end_i = n - 1
        while end_i > idx and not lines[end_i].strip():
            end_i -= 1
        events.append(_mk(lines, path, start_i, end_i, kind, unique(name, start_i + 1), b, _sig_from_line(lines[idx])))
        floor = end_i + 1
        a_idx += 1

    return tuple(events)


# =============================================================================
# 3. Varnish VCL (.vcl)
# =============================================================================

def _mask_vcl_lines(lines: Sequence[str]) -> list[str]:
    """Mask VCL `#`, `//`, `/* ... */`, `"..."` strings, `{" ... "}` long strings, and `C{ ... }C` blocks."""
    out: list[str] = []
    in_blk = False
    in_lstr = False
    in_cblk = False
    for ln in lines:
        buf: list[str] = []
        j = 0
        m = len(ln)
        in_str = False
        while j < m:
            ch = ln[j]
            nxt = ln[j + 1] if j + 1 < m else ""
            if in_blk:
                if ch == "*" and nxt == "/":
                    in_blk = False
                    buf.append("  ")
                    j += 2
                    continue
                buf.append(" ")
                j += 1
                continue
            if in_lstr:
                if ch == '"' and nxt == "}":
                    in_lstr = False
                    buf.append("  ")
                    j += 2
                    continue
                buf.append(" ")
                j += 1
                continue
            if in_cblk:
                if ch == "}" and nxt == "C":
                    in_cblk = False
                    buf.append("  ")
                    j += 2
                    continue
                buf.append(" ")
                j += 1
                continue
            if in_str:
                if ch == "\\" and j + 1 < m:
                    buf.append("  ")
                    j += 2
                    continue
                if ch == '"':
                    in_str = False
                buf.append(" ")
                j += 1
                continue
            if ch == "#" or (ch == "/" and nxt == "/"):
                break
            if ch == "/" and nxt == "*":
                in_blk = True
                buf.append("  ")
                j += 2
                continue
            if ch == "{" and nxt == '"':
                in_lstr = True
                buf.append("  ")
                j += 2
                continue
            if ch == "C" and nxt == "{":
                in_cblk = True
                buf.append("  ")
                j += 2
                continue
            if ch == '"':
                in_str = True
                buf.append(" ")
                j += 1
                continue
            buf.append(ch)
            j += 1
        out.append("".join(buf))
    return out


def _attach_vcl_doc_blank(lines: Sequence[str], idx: int, floor: int) -> int:
    cur = idx
    k = idx - 1
    in_blk = False
    while k >= floor:
        s = lines[k].strip()
        if in_blk:
            cur = k
            if "/*" in s:
                in_blk = False
            k -= 1
            continue
        if not s:
            k -= 1
            continue
        if s.startswith("#") or s.startswith("//"):
            cur = k
            k -= 1
            continue
        if s.endswith("*/"):
            cur = k
            if "/*" not in s:
                in_blk = True
            k -= 1
            continue
        break
    return cur


_VCL_IMP_RX = re.compile(r"^\s*(vcl|import|include)\b")
_VCL_BLK_RX = re.compile(
    r"^\s*(sub|backend|probe|acl|director|table|ratecounter|penaltybox|log)\s+([A-Za-z_][A-Za-z0-9_.-]*)"
)


def extract_vcl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Varnish VCL (`.vcl`): `vcl`/`import`/`include`, `sub`, `backend`, `probe`, `acl`, `director`, `table`, inline `C{...}C`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_vcl_lines(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        raw = lines[i]
        ms = masked[i].strip()
        if re.match(r"^\s*C\{", raw):
            start_i = _attach_vcl_doc_blank(lines, i, floor)
            j = i
            while j < n and "}C" not in lines[j]:
                j += 1
            end_i = min(j, n - 1)
            events.append(_mk(lines, path, start_i, end_i, "func", unique(f"inline_c_L{i+1}", start_i + 1), b, _sig_from_line(raw)))
            floor = end_i + 1
            i = floor
            continue

        if not ms:
            i += 1
            continue

        if _VCL_IMP_RX.match(ms):
            start_i = _attach_vcl_doc_blank(lines, i, floor)
            j = i + 1
            while j < n and (not masked[j].strip() or _VCL_IMP_RX.match(masked[j].strip())):
                j += 1
            end_i = j - 1
            while end_i > i and not lines[end_i].strip():
                end_i -= 1
            events.append(_mk(lines, path, start_i, end_i, "imports", unique("vcl_imports", start_i + 1), b, _sig_from_line(raw)))
            floor = end_i + 1
            i = floor
            continue

        mb = _VCL_BLK_RX.match(ms)
        if mb:
            kw, name = mb.group(1), mb.group(2)
            kind = "func" if kw == "sub" else "const"
            open_l, close_l, _ = _find_open_brace_or_semi(masked, i, n)
            end_i = close_l if close_l >= i else i
            start_i = _attach_vcl_doc_blank(lines, i, floor)
            events.append(_mk(lines, path, start_i, end_i, kind, unique(name, start_i + 1), b, _sig_from_line(raw)))
            floor = end_i + 1
            i = max(i + 1, floor)
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 4. GN Build (.gn, .gni)
# =============================================================================

def _mask_gn_lines(lines: Sequence[str]) -> list[str]:
    out: list[str] = []
    for ln in lines:
        buf: list[str] = []
        j = 0
        m = len(ln)
        in_str = False
        while j < m:
            ch = ln[j]
            if in_str:
                if ch == "\\" and j + 1 < m:
                    buf.append("  ")
                    j += 2
                    continue
                if ch == '"':
                    in_str = False
                buf.append(" ")
                j += 1
                continue
            if ch == "#":
                break
            if ch == '"':
                in_str = True
                buf.append(" ")
                j += 1
                continue
            buf.append(ch)
            j += 1
        out.append("".join(buf))
    return out


_GN_IMP_RX = re.compile(r"^\s*import\s*\(")
_GN_TPL_RX = re.compile(r'^\s*template\s*\(\s*"([^"]+)"\s*\)')
_GN_TARGET_RX = re.compile(r'^\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*"([^"]+)"\s*\)')
_GN_CALL_BLK_RX = re.compile(r"^\s*(declare_args|pool|toolchain|set_defaults|if|foreach)\s*\(")
_GN_ASSIGN_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?:\+|-)?=")


def _gn_find_close_delim(masked: Sequence[str], start: int, end_lim: int, open_ch: str, close_ch: str) -> int:
    depth = 0
    seen = False
    for k in range(start, end_lim):
        for ch in masked[k]:
            if ch == open_ch:
                depth += 1
                seen = True
            elif ch == close_ch:
                depth -= 1
                if seen and depth <= 0:
                    return k
    return end_lim - 1


def extract_gn_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """GN Build (`.gn`, `.gni`): `import()`, `declare_args()`, `template()`, named target blocks, top-level assignments."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_gn_lines(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        raw = lines[i]
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        if _GN_IMP_RX.match(ms):
            start_i = _attach_hash_doc_blank(lines, i, floor)
            j = i + 1
            while j < n and (not masked[j].strip() or _GN_IMP_RX.match(masked[j].strip())):
                j += 1
            end_i = j - 1
            while end_i > i and not lines[end_i].strip():
                end_i -= 1
            events.append(_mk(lines, path, start_i, end_i, "imports", unique("imports", start_i + 1), b, _sig_from_line(raw)))
            floor = end_i + 1
            i = floor
            continue

        mtpl = _GN_TPL_RX.match(raw)
        if mtpl and masked[i].lstrip().startswith("template"):
            name = mtpl.group(1)
            open_l, close_l, _ = _find_open_brace_or_semi(masked, i, n)
            end_i = close_l if open_l >= 0 and close_l >= i else i
            start_i = _attach_hash_doc_blank(lines, i, floor)
            events.append(_mk(lines, path, start_i, end_i, "func", unique(name, start_i + 1), b, _sig_from_line(raw)))
            floor = end_i + 1
            i = max(i + 1, floor)
            continue

        mtgt = _GN_TARGET_RX.match(raw)
        if mtgt and re.match(r"^\s*[A-Za-z_][A-Za-z0-9_]*\s*\(", masked[i]):
            rule_kind, tname = mtgt.group(1), mtgt.group(2)
            open_l, close_l, _ = _find_open_brace_or_semi(masked, i, n)
            if open_l >= 0 and close_l >= i and "{" in masked[open_l]:
                start_i = _attach_hash_doc_blank(lines, i, floor)
                events.append(_mk(lines, path, start_i, close_l, "func", unique(f"{rule_kind}:{tname}", start_i + 1), b, _sig_from_line(raw)))
                floor = close_l + 1
                i = max(i + 1, floor)
                continue

        mcb = _GN_CALL_BLK_RX.match(ms)
        if mcb:
            kw = mcb.group(1)
            open_l, close_l, _ = _find_open_brace_or_semi(masked, i, n)
            if open_l >= 0 and close_l >= i and "{" in masked[open_l]:
                end_i = close_l
                if kw == "if":
                    while end_i < n:
                        tail = masked[end_i]
                        nxt_i = end_i if re.search(r"\}\s*else\b", tail) else end_i + 1
                        if nxt_i < n and re.match(r"^\s*(?:\}\s*)?else\b", masked[nxt_i]):
                            _, e_close, _ = _find_open_brace_or_semi(masked, nxt_i, n)
                            if e_close > end_i:
                                end_i = e_close
                                continue
                        break
                start_i = _attach_hash_doc_blank(lines, i, floor)
                kind = "const" if kw in ("declare_args", "set_defaults") else "func"
                events.append(_mk(lines, path, start_i, end_i, kind, unique(f"{kw}_L{i+1}", start_i + 1), b, _sig_from_line(raw)))
                floor = end_i + 1
                i = max(i + 1, floor)
                continue

        ma = _GN_ASSIGN_RX.match(ms)
        if ma:
            name = ma.group(1)
            start_i = _attach_hash_doc_blank(lines, i, floor)
            if "[" in ms and ms.count("[") > ms.count("]"):
                end_i = _gn_find_close_delim(masked, i, n, "[", "]")
            elif "{" in ms and ms.count("{") > ms.count("}"):
                end_i = _gn_find_close_delim(masked, i, n, "{", "}")
            else:
                end_i = i
            events.append(_mk(lines, path, start_i, end_i, "const", unique(name, start_i + 1), b, _sig_from_line(raw)))
            floor = end_i + 1
            i = max(i + 1, floor)
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 5. Boogie Verification IR (.bpl)
# =============================================================================

_BPL_MODS = r"(?:(?:pure|async|yield|left|right|both|atomic|mover|unique|finite|complete|free)\s+)*"
_BPL_TOP_RX = re.compile(
    r"^\s*" + _BPL_MODS + r"(type|datatype|const|var|axiom|function|procedure|implementation|action|invariant)\b"
)
_BPL_NAME_RX = re.compile(
    r"^\s*" + _BPL_MODS
    + r"(?:type|datatype|const|var|axiom|function|procedure|implementation|action|invariant)\s+"
    r"(?:(?:unique|finite|complete|pure|async|yield|left|right|both|atomic|mover)\s+)*"
    r"(?:\{:[^}]*\}\s*)*"
    r"([A-Za-z_$.#'`~^\\?][A-Za-z0-9_$.#'`~^\\?]*)"
)
_BPL_SPEC_RX = re.compile(r"^\s*(?:free\s+)?(requires|ensures|modifies|preserves|invariant|asserts)\b")


def _bpl_find_decl_end(masked: Sequence[str], start: int, n: int, allow_brace_body: bool, has_specs: bool) -> int:
    """Find end line of a Boogie declaration, ignoring `{:attr}` and SMT `{trigger}` braces inside `(...)`."""
    def _strip_attrs(s: str) -> str:
        return re.sub(r"\{:[^}]*\}", " ", s)

    i = start
    depth = 0
    pdepth = 0
    seen_body = False
    while i < n:
        clean = _strip_attrs(masked[i])
        if not seen_body and pdepth == 0 and i > start:
            if _BPL_TOP_RX.match(clean):
                end_k = i - 1
                while end_k > start and not masked[end_k].strip():
                    end_k -= 1
                return end_k
        for ch in clean:
            if ch == "(":
                pdepth += 1
            elif ch == ")":
                pdepth = max(0, pdepth - 1)
            elif ch == "{" and allow_brace_body and pdepth == 0:
                depth += 1
                seen_body = True
            elif ch == "}" and seen_body:
                depth -= 1
                if depth <= 0:
                    return i
            elif ch == ";" and not seen_body and pdepth == 0:
                if not has_specs:
                    return i
                j = i + 1
                while j < n and not masked[j].strip():
                    j += 1
                if j < n:
                    nxt = _strip_attrs(masked[j]).lstrip()
                    if nxt.startswith("{") or _BPL_SPEC_RX.match(nxt):
                        break
                return i
        i += 1
    return n - 1


def extract_boogie_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Boogie Verification IR (`.bpl`): `type`/`datatype`, `const`, `var`, `axiom`, `function`, `procedure`/`action`/`invariant`, `implementation`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_c_like_lines(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue
        mt = _BPL_TOP_RX.match(ms)
        if mt:
            kw = mt.group(1)
            mn = _BPL_NAME_RX.match(ms)
            name = mn.group(1) if mn else f"{kw}_L{i+1}"
            kind = (
                "type" if kw in ("type", "datatype")
                else "func" if kw in ("function", "procedure", "implementation", "action", "invariant")
                else "const"
            )
            start_i = _attach_c_doc_blank(lines, i, floor)
            allow_brace = kw in ("datatype", "function", "procedure", "implementation", "action", "invariant")
            has_specs = kw in ("procedure", "function", "implementation", "action", "invariant")
            end_i = _bpl_find_decl_end(masked, i, n, allow_brace, has_specs)
            events.append(_mk(lines, path, start_i, end_i, kind, unique(name, start_i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = max(i + 1, floor)
            continue
        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)
