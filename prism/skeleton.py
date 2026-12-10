"""Prism token skeletons: a compact, addressed map of code and Markdown files.

1. Extract (`extract_skeleton`, `extract_python_skeleton`, `extract_markdown_skeleton`,
   `extract_ts_skeleton`, `extract_rust_skeleton`, `extract_sql_skeleton`).
   Every top-level statement of a Python file becomes one entry with its exact line range:
   the module docstring, each block of imports, each constant, function and class, and each
   method of a class (`Class.method`). Decorators and the comment lines directly above a
   definition belong to it. Markdown sections (`#` to `###`, skipping fenced code), plus
   TypeScript/JavaScript, Rust, and SQL DDL declarations follow the same exact-span contract.
2. Rank (`assign_relative_tiers`). Entries are ranked high/mid/low against each other by
   lexical novelty. Given a task, the entries that share its words (in their name,
   signature or source lines) come first instead.
3. Compress (`compress_skeleton`). Each of the twelve bands (`prism.bands`) gets its own
   token budget, and inside it each entry is shown in full, as a one-line stub, or as its
   address only. Sidechain keys are always full and push everything else down to stubs and
   addresses (while 1-hop `neighbor_ids` stay at stub); focus entries are full too.
4. Render (`render_skeleton`) & KV-Cache Frozen Prefix (`FrozenPrefixSession`).
   `render_skeleton` produces text whose header counts that exact text; `FrozenPrefixSession`
   locks Turn-1 bytes `0..len(prefix)` and appends deduplicated `+HYDRATE` / `+FOCUS_CUE` /
   `+DELTA_NOTE` deltas strictly to the tail so provider prompt caches stay warm.
   To see an entry's exact source, read its line range from the file (`hydrate_spans`
   does the same in Python).

Tokens are estimated as UTF-8 bytes / 4 (`estimate_tokens`). Zero external dependencies
(Python standard library only). Run it from a shell with
`python -m prism <files or folders> [--task "..."]`.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import math
import re
import sys
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Iterator, Mapping, Sequence

from prism.bands import DEFAULT_MULTIBAND_RACK, BandCompressorSpec, multiband_compress_bands

__all__ = [
    "SUPPORTED_SKELETON_SUFFIXES",
    "MAX_SOURCE_BYTES",
    "SkeletonEvent",
    "CompressedEvent",
    "CompressedSkeleton",
    "HydratedSpan",
    "PrefixTurnResult",
    "FrozenPrefixSession",
    "estimate_tokens",
    "infer_se_band",
    "extract_skeleton",
    "extract_file_skeleton",
    "extract_python_skeleton",
    "extract_markdown_skeleton",
    "extract_ts_skeleton",
    "extract_rust_skeleton",
    "extract_sql_skeleton",
    "extract_call_edges",
    "assign_relative_tiers",
    "compress_skeleton",
    "render_skeleton",
    "hydrate_spans",
    "main",
]

SUPPORTED_SKELETON_SUFFIXES: frozenset[str] = frozenset(
    {".py", ".md", ".markdown", ".ts", ".tsx", ".js", ".jsx", ".rs", ".sql"}
)
MAX_SOURCE_BYTES = 2_000_000  # 2 MB safety ceiling per walked file (guards against minified bundles/DoS)
_SENSITIVE_NAMES = frozenset({".env", "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa"})
_SENSITIVE_SUFFIXES = frozenset({".pem", ".key", ".p12", ".pfx"})

_WORD_RX = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
_COMMON_STOP = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "return", "self", "none",
    "true", "false", "def", "class", "import", "else", "elif", "not", "are", "was",
})
_TASK_STOP = _COMMON_STOP | frozenset({
    "add", "all", "any", "can", "did", "does", "fix", "get", "how", "its", "make", "new",
    "set", "should", "than", "then", "there", "use", "what", "when", "where", "which", "why",
    "will", "would", "into", "onto", "about", "code", "file", "files", "function", "method",
})
_IDENT_RX = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_IDENT_PARTS_RX = re.compile(r"_+|(?<=[a-z0-9])(?=[A-Z])")
_SUFFIXES = (("ies", "y"), ("ing", ""), ("ion", ""), ("ed", ""), ("es", ""), ("e", ""), ("s", ""))
_HEADING_RX = re.compile(r"^#{1,3}\s+\S")
_FENCE_RX = re.compile(r"^\s{0,3}(```|~~~)")
_SIG_MAX = 100
_TASK_FULL = 5  # with a task, the most entries shown in full for it
_NOVEL_FULL_KINDS = frozenset({"func", "async_func", "method", "class", "heading"})
_SKIP_DIRS = frozenset({".git", ".venv", "venv", "node_modules", "__pycache__", ".prism_hub", "build", "dist", "target"})


@dataclass(frozen=True)
class SkeletonEvent:
    """One addressed entry of a skeleton: a statement, definition, method or section."""

    event_id: str          # e.g. "prism/hub.py::NodeBroker.add_node" or "README.md#install"
    path: str
    start_line: int        # 1-indexed inclusive
    end_line: int          # 1-indexed inclusive
    kind: str              # func | async_func | method | class | const | imports | doc | block | file | heading
    band: str              # one of prism.bands.SE_BIN_KEYS
    signature: str         # one line: the def/class line, a constant's first line, a heading + first line
    raw_tokens: int        # the entry's source lines
    stub_tokens: int       # its rendered stub line
    addr_tokens: int       # its rendered address line
    novelty_crest: float   # 0.0..1.0: lexical uniqueness / rare-word density
    section_progress: float  # 0.0..1.0 position within the file
    full_tokens: int = 0   # its rendered full form: address line plus source
    relative_tier: str = "mid"  # "high" | "mid" | "low" (set by assign_relative_tiers)
    body_terms: frozenset[str] = field(default=frozenset(), repr=False, compare=False)  # word stems of its source


@dataclass(frozen=True)
class CompressedEvent:
    """A skeleton entry with the mode it is shown in."""

    event: SkeletonEvent
    mode: str              # "full" | "stub" | "addr"
    tokens_used: int       # tokens of its rendered form in that mode
    reason: str            # "sidechain_key" | "focus" | "neighbor_guard" | "task" | "multiband_fit" | "multiband_limit" | "sidechain_ducked"


@dataclass(frozen=True)
class CompressedSkeleton:
    """The entries with their modes, and the token budget they were fitted to.

    `raw_total_tokens` counts the entries' source lines; `compressed_total_tokens` counts their
    rendered forms. `render_skeleton` reports the exact count of the text it returns.
    """

    events: tuple[CompressedEvent, ...]
    raw_total_tokens: int
    compressed_total_tokens: int
    compression_ratio: float
    per_band_raw: Mapping[str, int]
    per_band_compressed: Mapping[str, int]
    sidechain_active: bool


@dataclass(frozen=True)
class HydratedSpan:
    """The exact source lines of one entry."""

    event_id: str
    path: str
    start_line: int
    end_line: int
    source: str
    tokens: int


def estimate_tokens(text: str) -> int:
    """Estimated tokens of `text`: UTF-8 bytes / 4, at least 1."""
    return max(1, round(len(text.encode("utf-8")) / 4.0))


def _novelty_crest(text: str) -> float:
    words = [w.lower() for w in _WORD_RX.findall(text) if w.lower() not in _COMMON_STOP]
    if not words:
        return 0.0
    unique_ratio = len(set(words)) / len(words)
    long_ratio = sum(1 for w in words if len(w) >= 8) / len(words)
    return round(min(1.0, 0.65 * unique_ratio + 0.35 * long_ratio), 4)


def _path_has(words: set[str], keys: Sequence[str]) -> bool:
    """A path word matches a key exactly, or starts with it when the key has 4+ letters."""
    return any(w == k or (len(k) >= 4 and w.startswith(k)) for w in words for k in keys)


def infer_se_band(path: str, *, kind: str = "", signature: str = "") -> str:
    """The band of an entry, from the words of its file's path (and a dataclass/router signature)."""
    low = path.replace("\\", "/").lower()
    parts = low.split("/")
    words = set(re.split(r"[^a-z0-9]+", low)) - {""}
    sig_low = signature.lower()
    if low.endswith((".md", ".markdown")):
        if _path_has(words, ("deploy", "infra", "ci", "devops")):
            return "DEVOPS"
        if _path_has(words, ("backlog", "process", "agreement", "agents", "skill")):
            return "PROCESS"
        if _path_has(words, ("frontend", "design", "ui")):
            return "INTERACTION"
        return "ARCH"
    if low.endswith(".sql"):
        return "TYPES"
    name = parts[-1]
    is_test = (
        name.startswith("test_")
        or name.endswith(("_test.py", "_test.rs", ".test.ts", ".test.tsx", ".test.js", ".spec.ts", ".spec.tsx", ".spec.js"))
        or any(p in ("tests", "test", "__tests__") for p in parts[:-1])
    )
    if is_test:
        return "INTEGRATION" if _path_has(words, ("e2e", "smoke", "integration")) else "UNIT"
    if _path_has(words, ("schema", "types", "contract", "protocol")) or "dataclass" in sig_low:
        return "TYPES"
    if _path_has(words, ("router", "route", "endpoint", "openapi")) or "@router." in sig_low:
        return "CONTRACT"
    dirs = set(parts[:-1])
    if dirs & {"ui", "web", "frontend"} or low.endswith((".tsx", ".jsx")):
        return "VIEW"
    if dirs & {"api", "server", "bin"}:
        return "CONTROLLER"
    return "MODEL"


# ------------------------------------------------------------------ extraction


def _render_head(ev: SkeletonEvent, mode: str) -> str:
    """The line an entry renders as in `mode`, without the source of a full entry."""
    head = f"[{ev.band}:{mode}] {ev.event_id} (L{ev.start_line}-L{ev.end_line})"
    return f"{head}: {ev.signature}" if mode == "stub" and ev.signature else head


def _make_event(
    path: str, eid: str, kind: str, start: int, end: int, sig: str, lines: Sequence[str], band: str | None,
) -> SkeletonEvent:
    body = "\n".join(lines[start - 1 : end])
    ev = SkeletonEvent(
        event_id=eid,
        path=path,
        start_line=start,
        end_line=end,
        kind=kind,
        band=band or infer_se_band(path, kind=kind, signature=sig),
        signature=sig,
        raw_tokens=estimate_tokens(body),
        stub_tokens=0,
        addr_tokens=0,
        novelty_crest=_novelty_crest(body),
        section_progress=round((start - 1) / max(1, len(lines)), 3),
        body_terms=frozenset(_terms(body)),
    )
    return replace(
        ev,
        stub_tokens=estimate_tokens(_render_head(ev, "stub")),
        addr_tokens=estimate_tokens(_render_head(ev, "addr")),
        full_tokens=estimate_tokens(f"\n{_render_head(ev, 'full')}\n{body}"),
    )


def _clip(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= _SIG_MAX else text[: _SIG_MAX - 3] + "..."


def _first_line(node: ast.stmt, lines: Sequence[str]) -> str:
    first = lines[node.lineno - 1].strip()
    more = node.end_lineno is not None and node.end_lineno > node.lineno
    return _clip(first + (" ..." if more else ""))


def _first_doc_line(node: ast.AST) -> str:
    doc = ast.get_docstring(node) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)) else None
    if not doc:
        return ""
    first = doc.strip().splitlines()[0].strip()
    return first[:96] + ("..." if len(first) > 96 else "")


def _span_start(node: ast.stmt, lines: Sequence[str], floor: int = 0) -> int:
    """First line of a statement: its decorators, then the comment lines directly above it.

    It never reaches line `floor` (the end of the statement before), so spans never overlap.
    """
    start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", ())])
    while start - 1 > floor and lines[start - 2].strip().startswith("#"):
        start -= 1
    return start


def _def_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    decs = " ".join(f"@{ast.unparse(d)}" for d in node.decorator_list)
    ret = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    sig = f"{decs + ' ' if decs else ''}{'async ' if isinstance(node, ast.AsyncFunctionDef) else ''}def {node.name}({ast.unparse(node.args)}){ret}"
    doc = _first_doc_line(node)
    return sig + (f"  # {doc}" if doc else "")


def _class_signature(node: ast.ClassDef) -> str:
    decs = " ".join(f"@{ast.unparse(d)}" for d in node.decorator_list)
    bases = [ast.unparse(b) for b in node.bases] + [ast.unparse(k) for k in node.keywords]
    sig = f"{decs + ' ' if decs else ''}class {node.name}" + (f"({', '.join(bases)})" if bases else "")
    doc = _first_doc_line(node)
    return sig + (f"  # {doc}" if doc else "")


def _is_docstring(node: ast.stmt) -> bool:
    return isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)


def _statement_events(
    body: Sequence[ast.stmt], path: str, lines: Sequence[str], band: str | None, prefix: str = "", floor: int = 0,
) -> list[SkeletonEvent]:
    """One entry per statement of `body` (imports grouped); a class adds one entry per member."""
    events: list[SkeletonEvent] = []
    seen: set[str] = set()

    def add(name: str, kind: str, start: int, end: int, sig: str) -> str:
        eid = f"{path}::{prefix}{name}"
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        events.append(_make_event(path, eid, kind, start, end, sig, lines, band))
        return eid

    i = 0
    while i < len(body):
        node = body[i]
        start, end = _span_start(node, lines, floor), int(node.end_lineno or node.lineno)
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            j = i
            while j + 1 < len(body) and isinstance(body[j + 1], (ast.Import, ast.ImportFrom)):
                j += 1
            mods: list[str] = []
            for imp in body[i : j + 1]:
                if isinstance(imp, ast.Import):
                    mods.extend(a.name for a in imp.names)
                else:
                    mods.append("." * imp.level + (imp.module or ""))
            floor = int(body[j].end_lineno or body[j].lineno)
            add("imports", "imports", start, floor, _clip("imports: " + ", ".join(dict.fromkeys(mods))))
            i = j + 1
            continue
        i += 1
        floor = end
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            kind = "method" if prefix else ("async_func" if isinstance(node, ast.AsyncFunctionDef) else "func")
            add(node.name, kind, start, end, _def_signature(node))
        elif isinstance(node, ast.ClassDef):
            members = [m for m in node.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
            head_end, first, member_floor = end, 0, node.lineno
            if members:
                first = node.body.index(members[0])
                if first:
                    member_floor = int(node.body[first - 1].end_lineno or node.body[first - 1].lineno)
                head_end = _span_start(members[0], lines, member_floor) - 1
                while head_end > start and not lines[head_end - 1].strip():
                    head_end -= 1
            cls_id = add(node.name, "class", start, head_end, _class_signature(node))
            if members:
                name = cls_id.split("::", 1)[1]
                events.extend(_statement_events(node.body[first:], path, lines, band, prefix=f"{name}.", floor=member_floor))
        elif not prefix and node is body[0] and _is_docstring(node):
            doc = ast.get_docstring(ast.Module(body=[node], type_ignores=[])) or ""
            add("__doc__", "doc", start, end, _clip(doc.strip().splitlines()[0] if doc.strip() else '"""'))
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            add(", ".join(ast.unparse(t).strip("()") for t in targets), "const", start, end, _first_line(node, lines))
        elif isinstance(node, ast.If) and ast.unparse(node.test) == "__name__ == '__main__'":
            add("__main__", "block", start, end, _first_line(node, lines))
        else:
            add(f"{type(node).__name__.lower()}@L{node.lineno}", "block", start, end, _first_line(node, lines))
    return events


def extract_python_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """One entry per top-level statement of a Python file, plus one per method of each class.

    A file that does not parse becomes a single `path::__file__` entry covering all of it.
    """
    lines = source.splitlines()
    if not lines:
        return ()
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        sig = f"(not parsed: {exc.msg} at line {exc.lineno})"
        return (_make_event(path, f"{path}::__file__", "file", 1, len(lines), sig, lines, band),)
    return tuple(_statement_events(tree.body, path, lines, band))


def _fence_free(lines: Sequence[str]) -> Iterator[tuple[int, str]]:
    """(index, line) for lines outside fenced code blocks; fence lines themselves are skipped."""
    fence: str | None = None
    for i, ln in enumerate(lines):
        m = _FENCE_RX.match(ln)
        if m:
            fence = m.group(1) if fence is None else (None if m.group(1) == fence else fence)
            continue
        if fence is None:
            yield i, ln


def extract_markdown_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """One entry per Markdown section (`#` to `###`, ignoring fenced code), plus any text before the first."""
    lines = source.splitlines()
    if not lines:
        return ()
    sections = [(i + 1, ln.strip()) for i, ln in _fence_free(lines) if _HEADING_RX.match(ln)]
    first_heading = sections[0][0] if sections else len(lines) + 1
    if first_heading > 1 and any(ln.strip() for ln in lines[: first_heading - 1]):
        sections.insert(0, (1, ""))

    events: list[SkeletonEvent] = []
    seen: set[str] = set()
    for idx, (start, hdr) in enumerate(sections):
        end = sections[idx + 1][0] - 1 if idx + 1 < len(sections) else len(lines)
        body = lines[start:end] if hdr else lines[start - 1 : end]
        prose = [ln.strip() for _, ln in _fence_free(body) if ln.strip() and not ln.strip().startswith(("#", "|"))]
        contour = _clip(prose[0]) if prose else ""
        slug = re.sub(r"[^a-z0-9]+", "-", hdr.lstrip("#").lower()).strip("-") if hdr else "preamble"
        slug = slug or f"s{idx + 1}"
        eid, n = f"{path}#{slug}", 2
        while eid in seen:
            eid, n = f"{path}#{slug}-{n}", n + 1
        seen.add(eid)
        sig = (f"{hdr} — {contour}" if contour else hdr) if hdr else (contour or "(text before the first heading)")
        events.append(_make_event(path, eid, "heading", start, end, sig, lines, band))
    return tuple(events)


def _find_brace_block_end(lines: Sequence[str], start_idx: int) -> int:
    """Find 1-based inclusive end line for a brace-delimited block starting at 0-based `start_idx`."""
    depth = 0
    seen_open = False
    for idx in range(start_idx, len(lines)):
        code = lines[idx].split("//", 1)[0]
        for ch in code:
            if ch == "{":
                depth += 1
                seen_open = True
            elif ch == "}":
                depth -= 1
                if seen_open and depth <= 0:
                    return idx + 1
        if not seen_open and code.rstrip().endswith(";"):
            return idx + 1
    return len(lines)


_TS_DECL_RX = re.compile(
    r"^(?:export\s+(?:default\s+)?)?"
    r"(?:(async)\s+)?"
    r"(function|class|interface|type|const|let)\s+"
    r"([A-Za-z_$][A-Za-z0-9_$]*)"
)


def extract_ts_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract top-level functions, components, classes, interfaces & types from TS/TSX/JS/JSX."""
    lines = source.splitlines()
    if not lines:
        return ()
    events: list[SkeletonEvent] = []
    seen: set[str] = set()
    i = 0
    while i < len(lines):
        raw_ln = lines[i]
        if not raw_ln or raw_ln[0].isspace():
            i += 1
            continue
        m = _TS_DECL_RX.match(raw_ln)
        if not m:
            i += 1
            continue
        is_async, kw, name = m.group(1), m.group(2), m.group(3)
        if kw in ("const", "let"):
            is_interesting = (
                raw_ln.startswith("export ")
                or "=>" in raw_ln
                or "function" in raw_ln
                or raw_ln.rstrip().endswith(("{", "[", "("))
                or name.isupper()
            )
            if not is_interesting:
                i += 1
                continue
        start = i + 1
        end = _find_brace_block_end(lines, i)
        if kw == "type" and "{" not in raw_ln:
            end = start
            for k in range(i, len(lines)):
                if ";" in lines[k]:
                    end = k + 1
                    break
        eid = f"{path}::{name}"
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        kind = "class" if kw == "class" else "const" if kw in ("interface", "type", "const", "let") else ("async_func" if is_async else "func")
        ev_band = band or ("TYPES" if kw in ("interface", "type") else None)
        events.append(_make_event(path, eid, kind, start, end, _clip(raw_ln), lines, ev_band))
        i = max(i + 1, end)
    return tuple(events)


_RUST_DECL_RX = re.compile(
    r"^(?:pub(?:\([^)]*\))?\s+)?"
    r"(?:(async)\s+)?"
    r"(fn|struct|enum|trait|impl|const|static|mod)\s+"
    r"([A-Za-z_][A-Za-z0-9_<>:,\s]*?)(?:[(<{=;]|$)"
)


def extract_rust_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract top-level Rust functions, structs, enums, traits, impls & constants (stdlib only)."""
    lines = source.splitlines()
    if not lines:
        return ()
    events: list[SkeletonEvent] = []
    seen: set[str] = set()
    floor = 0
    i = 0
    while i < len(lines):
        raw_ln = lines[i]
        if not raw_ln or raw_ln[0].isspace():
            i += 1
            continue
        m = _RUST_DECL_RX.match(raw_ln)
        if not m:
            i += 1
            continue
        attr_start = i
        while attr_start > floor and lines[attr_start - 1].lstrip().startswith(("#[", "///")):
            attr_start -= 1
        is_async, kw, raw_name = m.group(1), m.group(2), m.group(3).strip()
        clean_name = re.sub(r"\s+", "_", raw_name.split("<", 1)[0].strip()) or f"{kw}@L{i + 1}"
        start = attr_start + 1
        end = _find_brace_block_end(lines, i)
        floor = end
        eid = f"{path}::{clean_name}"
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        kind = "class" if kw in ("struct", "enum", "trait", "impl") else "const" if kw in ("const", "static", "mod") else ("async_func" if is_async else "func")
        ev_band = band or ("TYPES" if kw in ("struct", "enum", "trait") else None)
        doc_lines = [lines[k].strip()[3:].strip() for k in range(attr_start, i) if lines[k].lstrip().startswith("///")]
        sig = raw_ln.strip().rstrip("{").strip()
        if doc_lines:
            sig = f"{sig}  // {doc_lines[0]}"
        events.append(_make_event(path, eid, kind, start, end, _clip(sig), lines, ev_band))
        i = max(i + 1, end)
    return tuple(events)


_SQL_DECL_RX = re.compile(
    r"^\s*(CREATE\s+(?:OR\s+REPLACE\s+)?(?:UNIQUE\s+)?(?:TABLE|VIEW|MATERIALIZED\s+VIEW|INDEX|FUNCTION|TRIGGER)|ALTER\s+TABLE)\s+"
    r"(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_.\"`]+)",
    re.IGNORECASE,
)


def extract_sql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract SQL DDL statements (CREATE TABLE/VIEW/INDEX/FUNCTION, ALTER TABLE) with exact line spans."""
    lines = source.splitlines()
    if not lines:
        return ()
    events: list[SkeletonEvent] = []
    seen: set[str] = set()
    i = 0
    while i < len(lines):
        m = _SQL_DECL_RX.match(lines[i])
        if not m:
            i += 1
            continue
        stmt_kind, obj_name = m.group(1).upper(), m.group(2).strip('"`')
        start = i + 1
        end = start
        for k in range(i, len(lines)):
            end = k + 1
            if ";" in lines[k]:
                break
        eid = f"{path}::{obj_name}"
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        sig = _clip(f"{stmt_kind} {obj_name}")
        events.append(_make_event(path, eid, "const", start, end, sig, lines, band or "TYPES"))
        i = max(i + 1, end)
    return tuple(events)


def extract_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Entries of a supported source or Markdown file, by its suffix; other files have none."""
    suf = Path(path).suffix.lower()
    if suf == ".py":
        return extract_python_skeleton(source, path, band=band)
    if suf in (".md", ".markdown"):
        return extract_markdown_skeleton(source, path, band=band)
    if suf in (".ts", ".tsx", ".js", ".jsx"):
        return extract_ts_skeleton(source, path, band=band)
    if suf == ".rs":
        return extract_rust_skeleton(source, path, band=band)
    if suf == ".sql":
        return extract_sql_skeleton(source, path, band=band)
    return ()


extract_file_skeleton = extract_skeleton


def extract_call_edges(
    events: Sequence[SkeletonEvent],
    sources_by_path: Mapping[str, str],
) -> dict[str, tuple[str, ...]]:
    """Build intra-slice 1-hop reference/caller graph (`event_id -> connected event_ids`) without an LLM."""
    sym_to_ids: dict[str, list[str]] = {}
    for ev in events:
        if "::" not in ev.event_id:
            continue
        raw_sym = ev.event_id.rsplit("::", 1)[1].split("@", 1)[0]
        short_sym = raw_sym.rsplit(".", 1)[-1]
        for sym in {raw_sym, short_sym}:
            if len(sym) >= 3 and sym not in ("imports", "__doc__", "__main__", "__file__", "__init__"):
                sym_to_ids.setdefault(sym, []).append(ev.event_id)

    adj: dict[str, set[str]] = {ev.event_id: set() for ev in events}
    for ev in events:
        src = sources_by_path.get(ev.path)
        if not src:
            continue
        body = "\n".join(src.splitlines()[ev.start_line - 1 : ev.end_line])
        for tok in set(_WORD_RX.findall(body)):
            targets = sym_to_ids.get(tok)
            if not targets:
                continue
            for tid in targets:
                if tid != ev.event_id:
                    adj[ev.event_id].add(tid)
                    adj[tid].add(ev.event_id)
    return {k: tuple(sorted(v)) for k, v in adj.items() if v}


# ------------------------------------------------------------------ ranking and compression


def assign_relative_tiers(events: Sequence[SkeletonEvent]) -> tuple[SkeletonEvent, ...]:
    """Rank events against each other into high/mid/low thirds by novelty (no fixed thresholds)."""
    if not events:
        return ()
    order = sorted(range(len(events)), key=lambda i: events[i].novelty_crest)
    n = len(events)
    tier_by_idx: dict[int, str] = {}
    for rank, idx in enumerate(order):
        frac = (rank + 1) / n
        tier_by_idx[idx] = "low" if frac <= 1 / 3 else "mid" if frac <= 2 / 3 else "high"
    return tuple(replace(e, relative_tier=tier_by_idx[i]) for i, e in enumerate(events))


def _stem(word: str) -> str:
    """A crude English stem: enough that "refuses" meets `_Refused` and "pages" meets "page"."""
    for _ in range(3):
        for suffix, repl in _SUFFIXES:
            stem = word[: -len(suffix)] + repl
            if word.endswith(suffix) and len(stem) >= 3 and not (suffix == "s" and word.endswith("ss")):
                word = stem
                break
        else:
            break
    return word


def _terms(text: str) -> set[str]:
    """Stems of the words of 3+ letters, with identifiers also split at `_` and camelCase."""
    out: set[str] = set()
    for ident in _IDENT_RX.findall(text):
        for part in (ident, *_IDENT_PARTS_RX.split(ident)):
            word = part.lower().strip("_")
            if len(word) >= 3 and word not in _TASK_STOP:
                out.add(_stem(word))
    return out


def _named(eid: str, ids: set[str]) -> bool:
    """`eid` is one of `ids`, or a member of a class that is."""
    return eid in ids or any(eid.startswith(k + ".") for k in ids)


def _event_terms(ev: SkeletonEvent) -> set[str]:
    name = ev.event_id.split("::", 1)[1] if "::" in ev.event_id else ev.event_id.split("#", 1)[-1]
    return _terms(name.replace("-", " ") + " " + ev.signature)


def compress_skeleton(
    events: Sequence[SkeletonEvent],
    *,
    rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
    sidechain_key_ids: Sequence[str] = (),
    focus_ids: Sequence[str] = (),
    neighbor_ids: Sequence[str] = (),
    task: str = "",
) -> CompressedSkeleton:
    """Fit the entries to per-band budgets: each is shown full, as a stub, or as an address.

    - Each band's budget comes from `multiband_compress_bands` over the band's raw tokens.
    - `sidechain_key_ids` are always full; while any is given, every other entry is a stub
      at most (and `neighbor_ids` — 1-hop callers/callees — are protected at stub so
      signature changes do not blindside callers).
    - `focus_ids` are always full.
    - A key or focus id that names a class covers its methods too.
    - Without a task, the definitions and sections in the top third by novelty are full if
      their band's ratio is under 8 and the budget allows.
    - With a task, each entry scores the task's words that its name and signature share
      (words only in its source lines count half), a rare word counting more than a common
      one. The five best-scoring entries are full if the budget allows; other matches come
      before the rest for stubs. A task that matches nothing is ignored.
    """
    ranked = assign_relative_tiers(events)
    keys, focus, neighbors = set(sidechain_key_ids), set(focus_ids), set(neighbor_ids)
    sidechain_active = bool(keys)
    task_terms = _terms(task)
    in_name = [task_terms & _event_terms(e) for e in ranked] if task_terms else [set() for _ in ranked]
    in_body = [(task_terms & e.body_terms) - n for e, n in zip(ranked, in_name)]
    shared_by = Counter(t for n, b in zip(in_name, in_body) for t in n | b)
    weight = {t: math.log(1 + len(ranked) / c) for t, c in shared_by.items()}
    relevance = [sum(weight[t] for t in n) + 0.5 * sum(weight[t] for t in b) for n, b in zip(in_name, in_body)]
    best = max(relevance, default=0.0)
    if task_terms and best == 0:  # the task matches nothing here: rank as if there were none
        task_terms = set()
    task_fulls = 0
    is_key = [_named(e.event_id, keys) for e in ranked]
    is_focus = [_named(e.event_id, focus) for e in ranked]
    is_neighbor = [_named(e.event_id, neighbors) for e in ranked]

    raw_by_band: dict[str, int] = {}
    for e in ranked:
        raw_by_band[e.band] = raw_by_band.get(e.band, 0) + e.raw_tokens
    remaining = dict(multiband_compress_bands(raw_by_band, rack=rack).per_band_compressed)

    tier_pri = {"high": 0, "mid": 1, "low": 2}
    order = sorted(
        range(len(ranked)),
        key=lambda i: (
            0 if is_key[i] else 1 if is_focus[i] else 2 if is_neighbor[i] else 3,
            -relevance[i],
            tier_pri.get(ranked[i].relative_tier, 1),
            -ranked[i].novelty_crest,
        ),
    )

    def take(i: int, mode: str, reason: str) -> None:
        ev = ranked[i]
        cost = {"full": ev.full_tokens, "stub": ev.stub_tokens, "addr": ev.addr_tokens}[mode]
        chosen[i] = CompressedEvent(ev, mode, cost, reason)
        remaining[ev.band] = max(0, remaining.get(ev.band, 0) - cost)

    chosen: dict[int, CompressedEvent] = {}
    for i in order:
        ev = ranked[i]
        rem = remaining.get(ev.band, 0)
        if is_key[i]:
            take(i, "full", "sidechain_key")
            continue
        if is_focus[i]:
            take(i, "full", "focus")
            continue
        detail = relevance[i] > 0 if task_terms else ev.relative_tier == "high"
        if sidechain_active:
            if is_neighbor[i]:
                take(i, "stub", "neighbor_guard")
            else:
                take(i, "stub" if detail and rem >= ev.stub_tokens else "addr", "sidechain_ducked")
            continue
        spec = rack.get(ev.band, BandCompressorSpec(4_000, 3.0, 12_000))
        if task_terms:
            if relevance[i] > 0 and task_fulls < _TASK_FULL and rem >= ev.full_tokens:
                take(i, "full", "task")
                task_fulls += 1
                continue
        else:
            # Explicitly boosted knobs (ratio <= 1.10 / <= 1.02) open mid/low tiers full up to ceiling.
            tier_allowed = (
                ev.relative_tier == "high"
                or (spec.ratio <= 1.10 and ev.relative_tier == "mid")
                or spec.ratio <= 1.02
            )
            if spec.ratio < 8.0 and tier_allowed and ev.kind in _NOVEL_FULL_KINDS and rem >= ev.full_tokens:
                take(i, "full", "multiband_fit")
                continue
        if rem >= ev.stub_tokens:
            take(i, "stub", "multiband_limit")
        else:
            take(i, "addr", "multiband_limit")

    ordered = tuple(chosen[i] for i in range(len(ranked)))
    comp_by_band: dict[str, int] = {}
    for ce in ordered:
        comp_by_band[ce.event.band] = comp_by_band.get(ce.event.band, 0) + ce.tokens_used
    raw_total = sum(raw_by_band.values())
    comp_total = sum(comp_by_band.values())
    return CompressedSkeleton(
        events=ordered,
        raw_total_tokens=raw_total,
        compressed_total_tokens=comp_total,
        compression_ratio=round(raw_total / max(1, comp_total), 2),
        per_band_raw=raw_by_band,
        per_band_compressed=comp_by_band,
        sidechain_active=sidechain_active,
    )


# ------------------------------------------------------------------ rendering, hydration & KV-cache prefix


def _render_entry(ce: CompressedEvent, sources_by_path: Mapping[str, str]) -> str:
    ev = ce.event
    if ce.mode == "full" and ev.path in sources_by_path:
        body = "\n".join(sources_by_path[ev.path].splitlines()[ev.start_line - 1 : ev.end_line])
        return f"\n{_render_head(ev, 'full')}\n{body}"
    return _render_head(ev, ce.mode)


def render_skeleton(compressed: CompressedSkeleton, sources_by_path: Mapping[str, str]) -> str:
    """The skeleton as text. Its header gives the files' tokens and the tokens of this text."""
    body = "\n".join(_render_entry(ce, sources_by_path) for ce in compressed.events)
    paths = dict.fromkeys(ce.event.path for ce in compressed.events)
    raw = sum(estimate_tokens(sources_by_path[p]) for p in paths if p in sources_by_path) or compressed.raw_total_tokens
    shown = estimate_tokens(body)
    text = ""
    for _ in range(10):  # the header holds its own count; settle it (a digit more or less)
        header = (
            f"# PRISM SKELETON: {raw:,} tok in the files -> {shown:,} tok here ({raw / max(1, shown):.1f}x)"
            f" | sidechain {'on' if compressed.sidechain_active else 'off'}"
        )
        text = f"{header}\n{body}\n"
        counted = estimate_tokens(text)
        if counted == shown:
            break
        shown = counted
    return text


def hydrate_spans(
    events: Sequence[SkeletonEvent],
    sources_by_path: Mapping[str, str],
    requested_ids: Sequence[str],
) -> tuple[HydratedSpan, ...]:
    """The exact source lines of the requested entries, in request order; unknown ids are skipped.

    A class comes back whole: its own lines and all its members'.
    """
    by_id = {e.event_id: e for e in events}
    out: list[HydratedSpan] = []
    for eid in requested_ids:
        ev = by_id.get(eid)
        if ev is None or ev.path not in sources_by_path:
            continue
        end = ev.end_line
        if ev.kind == "class":
            end = max([end] + [m.end_line for m in events if m.path == ev.path and m.event_id.startswith(eid + ".")])
        raw = "\n".join(sources_by_path[ev.path].splitlines()[ev.start_line - 1 : end])
        out.append(HydratedSpan(ev.event_id, ev.path, ev.start_line, end, raw, estimate_tokens(raw)))
    return tuple(out)


@dataclass(frozen=True)
class PrefixTurnResult:
    """KV-cache-aware turn output comparing append-only prefix stability vs. naive top re-renders."""

    turn_index: int
    prefix_sha256: str
    prefix_intact: bool
    cached_prefix_tokens: int
    appended_delta_tokens: int
    total_prompt_tokens: int
    effective_cached_cost: float
    naive_rerender_cost: float
    cache_savings_ratio: float
    prompt_text: str


class FrozenPrefixSession:
    """Append-only skeleton session that keeps KV prompt caches warm across intra-phase turns.

    - Turn 1 renders a deterministic base skeleton sorted by `(path, start_line, event_id)`
      and freezes its exact byte prefix (`prefix_sha256`).
    - Subsequent turns never rewrite bytes `0..len(prefix)`; hydrations, positional focus
      cues, and notes append strictly to the tail (deduplicated).
    - Call `reset_prefix(...)` only when crossing a phase or model-family switch where a KV
      cache does not transfer anyway.
    """

    def __init__(
        self,
        events: Sequence[SkeletonEvent],
        sources_by_path: Mapping[str, str],
        *,
        rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
        sidechain_key_ids: Sequence[str] = (),
        focus_ids: Sequence[str] = (),
        task: str = "",
        include_neighbors: bool = True,
        cache_read_weight: float = 0.10,
        cache_write_weight: float = 1.25,
    ) -> None:
        self.events = tuple(sorted(events, key=lambda e: (e.path, e.start_line, e.event_id)))
        self.sources_by_path = dict(sources_by_path)
        self.cache_read_weight = float(cache_read_weight)
        self.cache_write_weight = float(cache_write_weight)
        self.call_edges = extract_call_edges(self.events, self.sources_by_path) if include_neighbors else {}
        self.turn_index = 0
        self.prefix_busts = 0
        self.cache_hits = 0
        self._deltas: list[str] = []
        self._hydrated_seen: set[str] = set()
        self.frozen_prefix = ""
        self.prefix_sha256 = ""
        self.frozen_prefix_tokens = 0
        self._build_frozen_prefix(rack=rack, sidechain_key_ids=sidechain_key_ids, focus_ids=focus_ids, task=task)

    def _neighbors_for(self, key_ids: Sequence[str]) -> tuple[str, ...]:
        nb: set[str] = set()
        for kid in key_ids:
            nb.update(self.call_edges.get(kid, ()))
        return tuple(sorted(nb))

    def _build_frozen_prefix(
        self,
        *,
        rack: Mapping[str, BandCompressorSpec],
        sidechain_key_ids: Sequence[str],
        focus_ids: Sequence[str],
        task: str = "",
    ) -> None:
        comp = compress_skeleton(
            self.events,
            rack=rack,
            sidechain_key_ids=sidechain_key_ids,
            focus_ids=focus_ids,
            neighbor_ids=self._neighbors_for(sidechain_key_ids),
            task=task,
        )
        self.frozen_prefix = render_skeleton(comp, self.sources_by_path)
        self.prefix_sha256 = hashlib.sha256(self.frozen_prefix.encode("utf-8")).hexdigest()[:16]
        self.frozen_prefix_tokens = estimate_tokens(self.frozen_prefix)
        self._deltas = []
        self._hydrated_seen = {ce.event.event_id for ce in comp.events if ce.mode == "full"}

    def turn_one(self) -> PrefixTurnResult:
        """Emit Turn 1 (initial cache write of the frozen base skeleton)."""
        self.turn_index = 1
        cost = round(self.frozen_prefix_tokens * self.cache_write_weight, 1)
        return PrefixTurnResult(
            turn_index=1,
            prefix_sha256=self.prefix_sha256,
            prefix_intact=True,
            cached_prefix_tokens=0,
            appended_delta_tokens=self.frozen_prefix_tokens,
            total_prompt_tokens=self.frozen_prefix_tokens,
            effective_cached_cost=cost,
            naive_rerender_cost=cost,
            cache_savings_ratio=1.0,
            prompt_text=self.frozen_prefix,
        )

    def append_delta(
        self,
        *,
        hydrate_ids: Sequence[str] = (),
        focus_cue_ids: Sequence[str] = (),
        note: str = "",
    ) -> PrefixTurnResult:
        """Append tail-only deltas while keeping bytes `0..len(frozen_prefix)` 100% cache-intact."""
        if self.turn_index == 0:
            self.turn_one()

        prior_prompt = self.frozen_prefix + "".join(self._deltas)
        prior_tokens = estimate_tokens(prior_prompt)

        new_chunks: list[str] = []
        to_pull = [eid for eid in (*focus_cue_ids, *hydrate_ids) if eid not in self._hydrated_seen]
        if focus_cue_ids:
            nb = [n for n in self._neighbors_for(focus_cue_ids) if n not in self._hydrated_seen]
            cue_hdr = f"\n# +FOCUS_CUE (bias-free pointer): {', '.join(focus_cue_ids)}"
            if nb:
                cue_hdr += f" | 1-hop neighbors: {', '.join(nb[:6])}"
            new_chunks.append(cue_hdr + "\n")
        if to_pull:
            spans = hydrate_spans(self.events, self.sources_by_path, to_pull)
            for sp in spans:
                self._hydrated_seen.add(sp.event_id)
                new_chunks.append(f"\n# +HYDRATE {sp.event_id} (L{sp.start_line}-L{sp.end_line})\n{sp.source}\n")
        if note.strip():
            new_chunks.append(f"\n# +DELTA_NOTE\n{note.strip()}\n")

        delta_block = "".join(new_chunks)
        if delta_block:
            self._deltas.append(delta_block)

        self.turn_index += 1
        self.cache_hits += 1
        full_prompt = self.frozen_prefix + "".join(self._deltas)
        assert full_prompt.startswith(self.frozen_prefix)
        delta_tok = estimate_tokens(delta_block) if delta_block else 0
        total_tok = estimate_tokens(full_prompt)
        eff_cost = round(prior_tokens * self.cache_read_weight + delta_tok * 1.0, 1)
        naive_cost = round(total_tok * self.cache_write_weight, 1)
        savings = round(naive_cost / max(0.1, eff_cost), 2)
        return PrefixTurnResult(
            turn_index=self.turn_index,
            prefix_sha256=self.prefix_sha256,
            prefix_intact=True,
            cached_prefix_tokens=prior_tokens,
            appended_delta_tokens=delta_tok,
            total_prompt_tokens=total_tok,
            effective_cached_cost=eff_cost,
            naive_rerender_cost=naive_cost,
            cache_savings_ratio=savings,
            prompt_text=full_prompt,
        )

    def reset_prefix(
        self,
        *,
        rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
        sidechain_key_ids: Sequence[str] = (),
        focus_ids: Sequence[str] = (),
        task: str = "",
    ) -> PrefixTurnResult:
        """Intentionally rebuild the frozen prefix (use across phase/model switches)."""
        self.prefix_busts += 1
        self._build_frozen_prefix(rack=rack, sidechain_key_ids=sidechain_key_ids, focus_ids=focus_ids, task=task)
        self.turn_index += 1
        cost = round(self.frozen_prefix_tokens * self.cache_write_weight, 1)
        return PrefixTurnResult(
            turn_index=self.turn_index,
            prefix_sha256=self.prefix_sha256,
            prefix_intact=False,
            cached_prefix_tokens=0,
            appended_delta_tokens=self.frozen_prefix_tokens,
            total_prompt_tokens=self.frozen_prefix_tokens,
            effective_cached_cost=cost,
            naive_rerender_cost=cost,
            cache_savings_ratio=1.0,
            prompt_text=self.frozen_prefix,
        )


# ------------------------------------------------------------------ command line


def _is_sensitive_file(path: Path) -> bool:
    name = path.name.lower()
    return (
        name in _SENSITIVE_NAMES
        or name.startswith(".env.")
        or path.suffix.lower() in _SENSITIVE_SUFFIXES
    )


def _walk(path: Path) -> Iterator[Path]:
    """Yield supported non-sensitive files strictly inside `path` (refusing escaping symlinks and >2 MB files)."""
    if path.is_file():
        if not _is_sensitive_file(path) and path.stat().st_size <= MAX_SOURCE_BYTES:
            yield path
        return
    root_res = path.resolve()
    for p in sorted(path.rglob("*")):
        rel_parts = p.relative_to(path).parts
        if any(part in _SKIP_DIRS or part.startswith(".") for part in rel_parts[:-1]):
            continue
        if not p.is_file() or _is_sensitive_file(p):
            continue
        if p.suffix.lower() not in SUPPORTED_SKELETON_SUFFIXES:
            continue
        try:
            resolved = p.resolve()
            if not resolved.is_relative_to(root_res):
                continue
            if resolved.stat().st_size > MAX_SOURCE_BYTES:
                continue
        except OSError:
            continue
        yield p


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m prism",
        description="Print a token skeleton of code and Markdown files: one line per entry, with its line range.",
    )
    parser.add_argument("paths", nargs="+", type=Path, help="Files, or folders to walk for supported code and Markdown files.")
    parser.add_argument("--task", default="", help="What you are about to do; the entries that match it best are shown in full.")
    parser.add_argument("--key", action="append", default=[], help="An entry id to show in full while everything else shrinks (repeatable).")
    parser.add_argument("--focus", action="append", default=[], help="An entry id to show in full (repeatable).")
    args = parser.parse_args(argv)

    sources: dict[str, str] = {}
    for root in args.paths:
        if not root.exists():
            parser.error(f"no such file or folder: {root}")
        for f in _walk(root):
            sources[f.as_posix()] = f.read_text(encoding="utf-8", errors="replace")
    events = [ev for rel, src in sources.items() for ev in extract_skeleton(src, rel)]
    if not events:
        print("No supported code or Markdown entries found.", file=sys.stderr)
        return 1
    comp = compress_skeleton(events, sidechain_key_ids=args.key, focus_ids=args.focus, task=args.task)
    sys.stdout.write(render_skeleton(comp, sources))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
