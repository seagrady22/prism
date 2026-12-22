"""Skeleton extractors for Tier-13 universal OSS languages (stdlib only):
Protobuf (`.proto`), PowerShell (`.ps1`, `.psm1`), Lean 4 (`.lean`), and CMake (`.cmake`).

Expands Prism v6.0 to 50 universal languages (100% Python stdlib, zero external deps).

Every extractor enforces the strict Prism `SkeletonEvent` contract:
  - 1-based inclusive `(start_line, end_line)`, strictly ordered & disjoint (`next.start_line > prev.end_line`)
  - Leading comments / docstrings / attributes attached to their declaration
  - Non-empty clipped `signature`
  - Container declarations emit a header span (`start..line before first member`) with
    `container_end_line` on the container's closing line so nested members remain disjoint.
"""
from __future__ import annotations

import re
from typing import Sequence

from prism._comments import _either_rx, comment_and_string
from prism.lang_tier9 import _mask_c_like_lines
from prism.lang_tier12 import _find_matching_brace, _find_open_brace_or_semi
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    ev as _ev,
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_proto_skeleton",
    "extract_powershell_skeleton",
    "extract_lean_skeleton",
    "extract_cmake_skeleton",
]


def _attach_c_doc_ml(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `//` and `/* ... */` comments (allowing blank lines inside block comments)."""
    cur = idx
    in_blk = False
    while cur > floor:
        prev = lines[cur - 1].strip()
        if in_blk:
            cur -= 1
            if "/*" in prev:
                in_blk = False
            continue
        if not prev:
            break
        if prev.startswith("//"):
            cur -= 1
            continue
        if prev.endswith("*/"):
            cur -= 1
            if "/*" not in prev:
                in_blk = True
            continue
        break
    return cur


# =============================================================================
# 1. Protobuf (.proto)
# =============================================================================

_PROTO_IMP_RX = re.compile(r"^\s*(?:syntax|edition|package|import|option)\b")
_PROTO_CONT_RX = re.compile(r"^\s*(message|service|extend)\s+([A-Za-z_][A-Za-z0-9_.]*)\b")
_PROTO_ENUM_RX = re.compile(r"^\s*enum\s+([A-Za-z_][A-Za-z0-9_]*)\b")
_PROTO_ONEOF_RX = re.compile(r"^\s*oneof\s+([A-Za-z_][A-Za-z0-9_]*)\b")
_PROTO_RPC_RX = re.compile(r"^\s*rpc\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")


def extract_proto_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Protobuf (`.proto`): syntax/package/import/option, message/service/extend containers, enum, rpc, oneof."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _has_nested_proto(start_i: int, end_lim: int, is_service: bool) -> bool:
        for k in range(start_i, end_lim):
            mk = masked[k].strip()
            if not mk:
                continue
            if is_service and _PROTO_RPC_RX.match(mk):
                return True
            if _PROTO_CONT_RX.match(mk) or _PROTO_ENUM_RX.match(mk):
                return True
        return False

    def _walk(start_i: int, end_lim: int, prefix: str, in_service: bool = False, depth: int = 0) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";"):
                i += 1
                continue

            if not prefix and _PROTO_IMP_RX.match(ms):
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                j = end_idx + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _PROTO_IMP_RX.match(mj):
                        _, end_idx, _ = _find_open_brace_or_semi(masked, j, end_lim)
                        j = end_idx + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mc = _PROTO_CONT_RX.match(ms)
            if mc:
                kw, name = mc.group(1), mc.group(2)
                st = _attach_c_doc_ml(lines, i, floor)
                open_idx, end_idx = _find_matching_brace(masked, i, end_lim)
                qname = f"{prefix}{name}"
                is_svc = kw == "service"
                if open_idx >= 0 and end_idx > open_idx + 1 and depth < 4 and _has_nested_proto(open_idx + 1, end_idx, is_svc):
                    hdr_id = unique(qname, i + 1)
                    hdr_idx = len(events)
                    events.append(
                        _mk(
                            lines, path, st, open_idx, "class", hdr_id, b,
                            _sig_from_line(lines[i]), container_end_line=end_idx + 1,
                        )
                    )
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{qname}.", in_service=is_svc, depth=depth + 1)
                    if len(events) == before:
                        events[hdr_idx] = _mk(lines, path, st, end_idx, "class", hdr_id, b, _sig_from_line(lines[i]))
                else:
                    events.append(_mk(lines, path, st, end_idx, "class", unique(qname, i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            me = _PROTO_ENUM_RX.match(ms)
            if me:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx = _find_matching_brace(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "class", unique(f"{prefix}{me.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mr = _PROTO_RPC_RX.match(ms)
            if mr:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "method", unique(f"{prefix}{mr.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mo = _PROTO_ONEOF_RX.match(ms)
            if mo:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx = _find_matching_brace(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{mo.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            # Regular fields inside split containers (messages that also hold nested messages/enums)
            if prefix:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                # Coalesce consecutive simple fields inside split containers
                j = end_idx + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _PROTO_CONT_RX.match(mj) or _PROTO_ENUM_RX.match(mj) or _PROTO_RPC_RX.match(mj) or _PROTO_ONEOF_RX.match(mj) or mj == "}":
                        break
                    _, end_idx, _ = _find_open_brace_or_semi(masked, j, end_lim)
                    j = end_idx + 1
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}fields_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 2. PowerShell (.ps1, .psm1)
# =============================================================================

_PS_TYPE = r"\[(?:[^\[\]]|\[(?:[^\[\]]|\[[^\[\]]*\])*\])*\]\s*"  # [string], [List[int]], [ValidateSet("a", "b")]
_PS_TYPES = rf"(?:{_PS_TYPE})*"
_PS_SCOPE = r"(?:(?:script|global|local|private|variable|env):)?"
_PS_IMP_RX = re.compile(r"^\s*(?:using\s+(?:module|namespace|assembly)|#\s*requires\b|Import-Module\b|\.\s+[^\s{])", re.I)
_PS_REQUIRES_RX = re.compile(r"^\s*#\s*requires\b", re.I)
_PS_CLASS_RX = re.compile(rf"^\s*{_PS_TYPES}(class|enum)\s+([A-Za-z_][A-Za-z0-9_]*)\b", re.I)
_PS_FN_RX = re.compile(r"^\s*(?:(?:function|filter|workflow)\s+(?:[A-Za-z_]+:)?|configuration\s+(?=[\w-]+\s*(?:\{|$)))([A-Za-z_][A-Za-z0-9_:-]*)\b", re.I)
_PS_DATA_RX = re.compile(r"^\s*data\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:-supportedCommand\b[^{]*)?(?:\{|$)", re.I)
_PS_PLAIN_NAME_RX = re.compile(r"[\w:]+")
_PS_PARAM_RX = re.compile(r"^\s*param\s*\(", re.I)
_PS_ASSIGN_RX = re.compile(
    rf"^\s*{_PS_TYPES}\${_PS_SCOPE}([A-Za-z_][A-Za-z0-9_]*)\s*(?:,\s*{_PS_TYPES}\${_PS_SCOPE}\w+\s*)*=(?!=)", re.I
)
_PS_METHOD_RX = re.compile(rf"^\s*(?:(?:static|hidden)\s+|{_PS_TYPE})*([A-Za-z_][A-Za-z0-9_]*)\s*\(", re.I)
_PS_PROPERTY_RX = re.compile(rf"^\s*(?:(?:static|hidden)\s+|{_PS_TYPE})*\$", re.I)
_PS_GOES_ON_RX = re.compile(r"(?:[|,+=]|&&|(?<!\S)-(?:and|or|xor|eq|ne|join|replace|split))$", re.I)
_PS_ATTR_RX = re.compile(r"^\s*\[[A-Za-z_][A-Za-z0-9_.]*(?:\([^)]*\))?\]\s*$")


def _mask_ps_lines(lines: Sequence[str]) -> list[str]:
    """The code on each line: no comments, `""` for a string, `$name` for `${name}`, and nothing for an escaped `` `{ ``.

    Where a string goes on in the next line, a backtick ends the line. That is how PowerShell itself says "goes on".
    """

    def blank(m: re.Match[str]) -> str:
        breaks = m[0].count("\n")
        return ('""' + "`\n" * breaks) if m.lastgroup == "string" else "\n" * breaks or " "

    syntax = comment_and_string("a.ps1", "")
    assert syntax is not None
    code = re.sub(r"`[^\n]", " ", _either_rx(*syntax).sub(blank, "\n".join(lines)))
    return re.sub(r"\$\{([^{}\n]*)\}", lambda m: "$" + (m[1] if _PS_PLAIN_NAME_RX.fullmatch(m[1]) else ""), code).split("\n")


def _attach_ps_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `#`, `<# ... #>` comment blocks and `[CmdletBinding()]` attributes."""
    cur = idx
    in_blk = False
    while cur > floor:
        prev = lines[cur - 1].strip()
        if in_blk:
            cur -= 1
            if "<#" in prev:
                in_blk = False
            continue
        if not prev:
            break
        if prev.endswith("#>"):
            cur -= 1
            if "<#" not in prev:
                in_blk = True
            continue
        if prev.startswith("#"):
            cur -= 1
            continue
        if _PS_ATTR_RX.match(prev):
            cur -= 1
            continue
        break
    return cur


def _find_ps_balanced(masked: Sequence[str], start_idx: int, limit_idx: int, *, before_function: bool = False) -> int:
    """Last line of a PowerShell statement, with its `()`, `{}`, `@()` and `@{}`. Or the one before a function that stands in them."""
    depth = 0
    goes_on = False
    for j in range(start_idx, limit_idx):
        code = masked[j].strip()
        if before_function and j > start_idx and _PS_FN_RX.match(code):
            return j - 1
        for ch in code:
            if ch in "{([":
                depth += 1
            elif ch in "})]":
                depth = max(0, depth - 1)
        if depth or (goes_on and not code):  # after a `|`, PowerShell passes over empty lines and comments
            continue
        goes_on = _PS_GOES_ON_RX.search(code) is not None
        if not goes_on and not code.endswith("`") and not (j + 1 < limit_idx and masked[j + 1].lstrip().startswith("|")):
            return j
    return limit_idx - 1


def _find_ps_body(masked: Sequence[str], start_idx: int, limit_idx: int) -> tuple[int, int]:
    """First and last line of the `{}` of what begins on ``start_idx``: not the first `{` in `function Get-It($by = { $_ }) {`."""
    open_idx, depth, parens = -1, 0, 0
    for j in range(start_idx, limit_idx):
        code = masked[j].strip()
        if j > start_idx and not depth and not parens and code and code[0] not in "({:":
            return -1, start_idx  # something else begins here: the code isn't finished
        for ch in code:
            if not depth and ch in "()":
                parens = max(0, parens + (1 if ch == "(" else -1))
            elif ch == "{" and not parens:
                open_idx = j if open_idx < 0 else open_idx
                depth += 1
            elif ch == "}" and depth and not parens:
                depth -= 1
                if not depth:
                    return open_idx, j
    return (open_idx, limit_idx - 1) if depth or parens else (-1, start_idx)


def extract_powershell_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """PowerShell (`.ps1`, `.psm1`): using/imports, class/enum containers, functions/filters, param blocks, globals."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_ps_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk_class(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}") or _PS_ATTR_RX.match(ms):
                i += 1
                continue
            if _PS_PROPERTY_RX.match(ms):
                i = _find_ps_balanced(masked, i, end_lim) + 1
                continue
            mm = _PS_METHOD_RX.match(ms)
            if mm:
                st = _attach_ps_doc(lines, i, floor)
                _, end_idx = _find_ps_body(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "method", unique(f"{prefix}{mm.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue
            i += 1

    floor = 0
    i = 0
    while i < n:
        ms = masked[i].strip()
        raw = lines[i].strip()
        if not ms:
            if _PS_REQUIRES_RX.match(raw):
                st = _attach_ps_doc(lines, i, floor)
                events.append(_mk(lines, path, st, i, "imports", unique("requires", i + 1), b, _sig_from_line(lines[i])))
                floor = i + 1
            i += 1
            continue
        if _PS_ATTR_RX.match(ms):
            i += 1
            continue

        if _PS_IMP_RX.match(raw):
            st = _attach_ps_doc(lines, i, floor)
            end_idx = _find_ps_balanced(masked, i, n)
            j = end_idx + 1
            while j < n:
                rj = lines[j].strip()
                if not rj:
                    j += 1
                    continue
                if (_PS_IMP_RX if masked[j].strip() else _PS_REQUIRES_RX).match(rj):
                    end_idx = _find_ps_balanced(masked, j, n)
                    j = end_idx + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mc = _PS_CLASS_RX.match(ms)
        if mc:
            kw, name = mc.group(1).lower(), mc.group(2)
            st = _attach_ps_doc(lines, i, floor)
            open_idx, end_idx = _find_ps_body(masked, i, n)
            if kw == "class" and open_idx >= 0 and end_idx > open_idx + 1:
                hdr_id = unique(name, i + 1)
                hdr_idx = len(events)
                events.append(
                    _mk(lines, path, st, open_idx, "class", hdr_id, b, _sig_from_line(lines[i]), container_end_line=end_idx + 1)
                )
                before = len(events)
                _walk_class(open_idx + 1, end_idx, f"{name}.")
                if len(events) == before:
                    events[hdr_idx] = _mk(lines, path, st, end_idx, "class", hdr_id, b, _sig_from_line(lines[i]))
            else:
                events.append(_mk(lines, path, st, end_idx, "class", unique(name, i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mf = _PS_FN_RX.match(ms)
        if mf:
            st = _attach_ps_doc(lines, i, floor)
            _, end_idx = _find_ps_body(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "func", unique(mf.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        md = _PS_DATA_RX.match(ms)
        if md:
            st = _attach_ps_doc(lines, i, floor)
            _, end_idx = _find_ps_body(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "const", unique(md.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        if _PS_PARAM_RX.match(ms):
            st = _attach_ps_doc(lines, i, floor)
            end_idx = _find_ps_balanced(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "const", unique("param", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        ma = _PS_ASSIGN_RX.match(ms)
        if ma:
            st = _attach_ps_doc(lines, i, floor)
            end_idx = _find_ps_balanced(masked, i, n, before_function=True)
            if end_idx + 1 < n and _PS_FN_RX.match(masked[end_idx + 1]):
                end_idx = max(i, _attach_ps_doc(lines, end_idx + 1, i + 1) - 1)
            events.append(_mk(lines, path, st, end_idx, "const", unique(ma.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        # Top-level script block (`if (...) { ... }`, `try { ... }`, or top-level commands). A function in it is an entry of its own
        if not ms.strip("{})(]; "):
            i += 1
            continue
        st = _attach_ps_doc(lines, i, floor)
        end_idx = _find_ps_balanced(masked, i, n, before_function=True)
        if end_idx + 1 < n and _PS_FN_RX.match(masked[end_idx + 1]):
            end_idx = max(i, _attach_ps_doc(lines, end_idx + 1, i + 1) - 1)
        events.append(_mk(lines, path, st, end_idx, "block", unique(f"stmt_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
        floor = end_idx + 1
        i = floor

    return tuple(events)


# =============================================================================
# 3. Lean 4 (.lean)
# =============================================================================

_LEAN_IMP_RX = re.compile(r"^\s*(?:import|open|universe|universes|variable|variables|set_option|export)\b")
_LEAN_NS_RX = re.compile(r"^\s*(namespace|section|mutual)\b(?:\s+([A-Za-z_][A-Za-z0-9_.']*))?")
_LEAN_END_RX = re.compile(r"^\s*end\b")
_LEAN_ATTR_RX = re.compile(r"^\s*(?:@\[.*\]|attribute\s*\[.*\])\s*$")
_LEAN_MODS = r"(?:(?:private|protected|noncomputable|partial|unsafe|local|scoped|nonrec|meta|builtin_)\s+)*"
_LEAN_TYPE_RX = re.compile(
    r"^\s*" + _LEAN_MODS + r"(?:@\[[^\]]*\]\s+)*"
    r"(structure|inductive|coinductive|class)\s+([A-Za-z_][A-Za-z0-9_.']*)"
)
_LEAN_DECL_RX = re.compile(
    r"^\s*" + _LEAN_MODS + r"(?:@\[[^\]]*\]\s+)*"
    r"(def|theorem|lemma|abbrev|instance|axiom|opaque|example|macro|macro_rules|syntax|"
    r"elab|elab_rules|declare_syntax_cat|initialize|builtin_initialize|register_option|"
    r"builtin_dsimproc|simproc|dsimproc|notation|prefix|infixl|infixr|postfix|deriving)\b"
    r"(?:\s+([A-Za-z_][A-Za-z0-9_.']*))?"
)


def _mask_lean_lines(lines: Sequence[str]) -> list[str]:
    """Blank Lean 4 `--` comments, nested `/- ... -/` block comments, and `"..."` strings."""
    out: list[str] = []
    blk_depth = 0
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if blk_depth > 0:
                if line[i] == "/" and i + 1 < n and line[i + 1] == "-":
                    blk_depth += 1
                    buf.append("  ")
                    i += 2
                elif line[i] == "-" and i + 1 < n and line[i + 1] == "/":
                    blk_depth -= 1
                    buf.append("  ")
                    i += 2
                else:
                    buf.append(" ")
                    i += 1
                continue
            ch = line[i]
            if ch == "-" and i + 1 < n and line[i + 1] == "-":
                buf.append(" " * (n - i))
                break
            if ch == "/" and i + 1 < n and line[i + 1] == "-":
                blk_depth = 1
                buf.append("  ")
                i += 2
                continue
            if ch == '"':
                buf.append(" ")
                i += 1
                while i < n:
                    if line[i] == "\\" and i + 1 < n:
                        buf.append("  ")
                        i += 2
                        continue
                    if line[i] == '"':
                        buf.append(" ")
                        i += 1
                        break
                    buf.append(" ")
                    i += 1
                continue
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return out


def _attach_lean_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `--`, `/-- ... -/` docstrings, `/- ... -/` comments, and `@[attr]` lines."""
    cur = idx
    in_blk = False
    while cur > floor:
        prev = lines[cur - 1].strip()
        if in_blk:
            cur -= 1
            if "/-" in prev:
                in_blk = False
            continue
        if not prev:
            break
        if prev.startswith("--"):
            cur -= 1
            continue
        if prev.endswith("-/"):
            cur -= 1
            if "/-" not in prev:
                in_blk = True
            continue
        if _LEAN_ATTR_RX.match(prev):
            cur -= 1
            continue
        break
    return cur


_LEAN_CONTRACT_FILENAMES: frozenset[str] = frozenset(
    {"statements.lean", "challenge.lean", "main.lean", "spec.lean", "interface.lean"}
)


def _lean_event_band(path: str, kind: str, kw: str, base_band: str, explicit_band: str | None) -> str:
    """Chromatic SE band for Lean 4 declarations without desyncing path-only `infer_se_band`."""
    if explicit_band is not None:
        return explicit_band
    if base_band in ("UNIT", "INTEGRATION"):
        return base_band
    if kind in ("imports", "block"):
        return "ARCH"
    if kind in ("class", "const"):
        return "TYPES"
    if kw == "example":
        return "UNIT"
    norm = path.replace("\\", "/").lower()
    parts = norm.split("/")
    fname = parts[-1] if parts else ""
    if fname in _LEAN_CONTRACT_FILENAMES or kw == "theorem":
        return "CONTRACT"
    if "lib" in parts[:-1]:
        return "DOMAIN"
    return base_band


def extract_lean_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Lean 4 (`.lean`): imports/open, namespace/section, structure/inductive/class, def/theorem/lemma/instance/macro."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    base_b = band or infer_se_band(path)
    masked = _mask_lean_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    # First pass: locate all declaration anchor lines (indent <= 2 for Lean top-level / namespace-body decls)
    anchors: list[tuple[int, str, str, int, str]] = []  # (line_idx, kind_tag, name, indent, kw)
    ns_stack: list[str] = []
    i = 0
    while i < n:
        raw_m = masked[i]
        ms = raw_m.strip()
        if not ms:
            i += 1
            continue
        indent = len(raw_m) - len(raw_m.lstrip(" "))
        if indent <= 2:
            if _LEAN_IMP_RX.match(ms):
                anchors.append((i, "imports", "imports", indent, "import"))
            elif _LEAN_NS_RX.match(ms):
                mn = _LEAN_NS_RX.match(ms)
                assert mn is not None
                kw, nm = mn.group(1), mn.group(2) or ""
                if kw == "namespace" and nm:
                    ns_stack.append(nm)
                elif kw in ("section", "mutual"):
                    ns_stack.append("")
                anchors.append((i, "ns", nm or kw, indent, kw))
            elif _LEAN_END_RX.match(ms):
                if ns_stack:
                    ns_stack.pop()
                anchors.append((i, "end", "end", indent, "end"))
            else:
                mt = _LEAN_TYPE_RX.match(ms)
                if mt:
                    pref = ".".join(p for p in ns_stack if p)
                    nm = f"{pref}.{mt.group(2)}" if pref else mt.group(2)
                    anchors.append((i, "class", nm, indent, mt.group(1)))
                else:
                    md = _LEAN_DECL_RX.match(ms)
                    if md:
                        kw = md.group(1)
                        nm_raw = md.group(2) or f"{kw}_L{i + 1}"
                        pref = ".".join(p for p in ns_stack if p)
                        nm = f"{pref}.{nm_raw}" if pref else nm_raw
                        kind = "const" if kw in ("axiom", "syntax", "notation", "prefix", "infixl", "infixr", "postfix", "register_option") else "func"
                        anchors.append((i, kind, nm, indent, kw))
        i += 1

    # Second pass: convert anchors into disjoint spans, coalescing consecutive imports
    floor = 0
    idx_a = 0
    while idx_a < len(anchors):
        line_i, kind, name, _, kw = anchors[idx_a]
        if kind == "end":
            idx_a += 1
            continue
        if kind == "imports":
            st = _attach_lean_doc(lines, line_i, floor)
            j = idx_a
            while j + 1 < len(anchors) and anchors[j + 1][1] == "imports":
                j += 1
            end_i = anchors[j][0]
            # Extend past multi-line open/variable lines until next anchor or blank
            lim = anchors[j + 1][0] if j + 1 < len(anchors) else n
            k = end_i + 1
            while k < lim and lines[k].startswith(" "):
                end_i = k
                k += 1
            ev_b = _lean_event_band(path, "imports", "import", base_b, band)
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", line_i + 1), ev_b, _sig_from_line(lines[line_i])))
            floor = end_i + 1
            idx_a = j + 1
            continue
        if kind == "ns":
            st = _attach_lean_doc(lines, line_i, floor)
            ev_b = _lean_event_band(path, "block", kw, base_b, band)
            events.append(_mk(lines, path, st, line_i, "block", unique(f"ns.{name}", line_i + 1), ev_b, _sig_from_line(lines[line_i])))
            floor = line_i + 1
            idx_a += 1
            continue

        st = _attach_lean_doc(lines, line_i, floor)
        # Span ends right before the next anchor's leading doc/attributes (or EOF)
        if idx_a + 1 < len(anchors):
            nxt_line = anchors[idx_a + 1][0]
            nxt_doc = _attach_lean_doc(lines, nxt_line, line_i + 1)
            end_i = max(line_i, nxt_doc - 1)
        else:
            end_i = n - 1
        while end_i > line_i and not lines[end_i].strip():
            end_i -= 1
        ev_b = _lean_event_band(path, kind, kw, base_b, band)
        events.append(_mk(lines, path, st, end_i, kind, unique(name, line_i + 1), ev_b, _sig_from_line(lines[line_i])))
        floor = end_i + 1
        idx_a += 1

    return tuple(events)


# =============================================================================
# 4. CMake (.cmake)
# =============================================================================

_CM_IMP_RX = re.compile(r"^\s*(?:cmake_minimum_required|cmake_policy|include|include_guard|find_package)\s*\(", re.I)
_CM_FN_RX = re.compile(r"^\s*(function|macro)\s*\(\s*([A-Za-z_][A-Za-z0-9_.-]*)", re.I)
_CM_ENDFN_RX = re.compile(r"^\s*(endfunction|endmacro)\s*\(", re.I)
_CM_IF_RX = re.compile(r"^\s*if\s*\(", re.I)
_CM_ENDIF_RX = re.compile(r"^\s*endif\s*\(", re.I)
_CM_CMD_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(")


def _mask_cmake_lines(lines: Sequence[str]) -> list[str]:
    """Blank CMake `#[[...]]` / `#[=[...]=]` bracket comments, `#` comments, and `"..."` strings."""
    out: list[str] = []
    close_tag: str | None = None
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if close_tag is not None:
                q = line.find(close_tag, i)
                if q < 0:
                    buf.append(" " * (n - i))
                    i = n
                else:
                    buf.append(" " * (q + len(close_tag) - i))
                    i = q + len(close_tag)
                    close_tag = None
                continue
            ch = line[i]
            if ch == "#":
                # Check for bracket comment `#[=[`
                bm = re.match(r"#\[(=*)\[", line[i:])
                if bm:
                    close_tag = "]" + bm.group(1) + "]"
                    buf.append(" " * len(bm.group(0)))
                    i += len(bm.group(0))
                    continue
                buf.append(" " * (n - i))
                break
            if ch == '"':
                buf.append(" ")
                i += 1
                while i < n:
                    if line[i] == "\\" and i + 1 < n:
                        buf.append("  ")
                        i += 2
                        continue
                    if line[i] == '"':
                        buf.append(" ")
                        i += 1
                        break
                    buf.append(" ")
                    i += 1
                continue
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return out


def _attach_cmake_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `#` and `#[[ ... ]]` doc comments above a CMake command."""
    cur = idx
    in_br = False
    while cur > floor:
        prev = lines[cur - 1].strip()
        if in_br:
            cur -= 1
            if prev.startswith("#["):
                in_br = False
            continue
        if not prev:
            break
        if prev.startswith("#"):
            cur -= 1
            continue
        if prev.endswith("]]") or re.search(r"\]=+\]$", prev):
            cur -= 1
            if not prev.startswith("#["):
                in_br = True
            continue
        break
    return cur


def _find_cmake_call_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    """Find the line closing `(...)` for a CMake command starting at `start_idx`."""
    depth = 0
    opened = False
    for j in range(start_idx, limit_idx):
        for ch in masked[j]:
            if ch == "(":
                opened = True
                depth += 1
            elif ch == ")" and opened:
                depth -= 1
                if depth == 0:
                    return j
    return limit_idx - 1


def _find_cmake_block_end(
    masked: Sequence[str],
    start_idx: int,
    limit_idx: int,
    open_rx: re.Pattern[str],
    close_rx: re.Pattern[str],
) -> int:
    depth = 0
    for j in range(start_idx, limit_idx):
        ms = masked[j].strip()
        if open_rx.match(ms):
            depth += 1
        elif close_rx.match(ms):
            depth -= 1
            if depth <= 0:
                return _find_cmake_call_end(masked, j, limit_idx)
    return limit_idx - 1


def extract_cmake_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """CMake (`.cmake`): include/find_package imports, function/macro defs, guarded blocks, set/option/target commands."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_cmake_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, depth: int = 0) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or _CM_ENDIF_RX.match(ms) or re.match(r"^(?:else|elseif)\s*\(", ms, re.I):
                i += 1
                continue

            if depth == 0 and _CM_IMP_RX.match(ms):
                st = _attach_cmake_doc(lines, i, floor)
                end_idx = _find_cmake_call_end(masked, i, end_lim)
                j = end_idx + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _CM_IMP_RX.match(mj):
                        end_idx = _find_cmake_call_end(masked, j, end_lim)
                        j = end_idx + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mf = _CM_FN_RX.match(ms)
            if mf:
                st = _attach_cmake_doc(lines, i, floor)
                end_idx = _find_cmake_block_end(masked, i, end_lim, _CM_FN_RX, _CM_ENDFN_RX)
                events.append(_mk(lines, path, st, end_idx, "func", unique(mf.group(2), i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            if _CM_IF_RX.match(ms) and depth < 3:
                call_end = _find_cmake_call_end(masked, i, end_lim)
                blk_end = _find_cmake_block_end(masked, i, end_lim, _CM_IF_RX, _CM_ENDIF_RX)
                # Check if this if() wraps function/macro definitions
                has_fn = any(_CM_FN_RX.match(masked[k].strip()) for k in range(call_end + 1, blk_end))
                st = _attach_cmake_doc(lines, i, floor)
                if has_fn and blk_end > call_end + 1:
                    hdr_id = unique(f"if_L{i + 1}", i + 1)
                    events.append(
                        _mk(lines, path, st, call_end, "block", hdr_id, b, _sig_from_line(lines[i]), container_end_line=blk_end + 1)
                    )
                    _walk(call_end + 1, blk_end, depth + 1)
                else:
                    events.append(_mk(lines, path, st, blk_end, "block", unique(f"if_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
                floor = blk_end + 1
                i = floor
                continue

            mc = _CM_CMD_RX.match(ms)
            if mc:
                cmd = mc.group(1).lower()
                st = _attach_cmake_doc(lines, i, floor)
                end_idx = _find_cmake_call_end(masked, i, end_lim)
                # Try to name by first identifier arg (e.g. `set(FOO ...)` -> `FOO`)
                am = re.match(r"^\s*[A-Za-z_][A-Za-z0-9_]*\s*\(\s*([A-Za-z_][A-Za-z0-9_.-]*)", lines[i])
                sym = am.group(1) if am and cmd in ("set", "option", "project", "add_library", "add_executable", "find_library", "find_path", "find_program") else f"{cmd}_L{i + 1}"
                events.append(_mk(lines, path, st, end_idx, "const", unique(sym, i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    _walk(0, n, 0)
    return tuple(events)
