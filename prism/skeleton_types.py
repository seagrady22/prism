"""Zero-dependency leaf types and helpers for Prism token skeletons.

This module sits strictly at the bottom of Prism's dependency DAG: it imports
ONLY Python standard-library modules and NEVER imports `prism.skeleton` or any
`prism.lang_*` extractor module. All language extractors (`prism/lang_*.py`)
import from here, while `prism/skeleton.py` re-exports every public and shared
symbol for full backwards compatibility.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from functools import lru_cache
import importlib
import io
from pathlib import Path
import re
import tokenize
from typing import Any, Callable, Sequence

from prism._comments import comment_and_string, is_comment_only

__all__ = [
    "SkeletonEvent",
    "estimate_tokens",
    "split_source_lines",
    "strip_py_comments",
    "is_comment_line",
    "infer_se_band",
    "register_core_extractor",
    "get_core_extractor",
    "_SIG_MAX",
    "_WORD_RX",
    "_COMMON_STOP",
    "_TASK_STOP",
    "_IDENT_RX",
    "_IDENT_PARTS_RX",
    "_SUFFIXES",
    "_novelty_crest",
    "_path_has",
    "_stem",
    "_terms",
    "plain_words",
    "_render_head",
    "_make_event",
    "_clip",
    "_split_lines_lf",
]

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
_UPPER, _LOWER = "A-ZΑ-ΩЀ-Я", "a-zα-ωа-џ"  # of text that went through `plain_words`
_IDENT_RX = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_IDENT_PARTS_RX = re.compile(rf"_+|(?<=[{_LOWER}0-9])(?=[{_UPPER}])")
_NOT_ASCII_RX = re.compile(r"[^\x00-\x7f]+")
_ACCENTS_RX = re.compile("[\u0300-\u036f\u0591-\u05c7\u064b-\u065f\u0670]+")
_NO_ACCENTS = str.maketrans({"ß": "ss", "ẞ": "SS", "æ": "ae", "œ": "oe", "ø": "o", "ł": "l", "đ": "d", "ı": "i", "Æ": "AE", "Œ": "OE", "Ø": "O", "Ł": "L", "Đ": "D"})
# Chinese, Japanese, Thai, Lao, Myanmar and Khmer put no spaces between words, and Korean adds endings
_PAIRED_RX = re.compile("[\u0e00-\u109f\u1780-\u17ff\u3005-\u3007\u3040-\u30ff\u31f0-\u31ff\u3400-\u9fff\uac00-\ud7a3\U00020000-\U0003ffff]+")
_SUFFIXES = (("ies", "y"), ("ing", ""), ("ion", ""), ("ed", ""), ("es", ""), ("e", ""), ("s", ""))
_SIG_MAX = 100


@lru_cache(maxsize=None)
def _script_mark_class(first: int = 0x0900, end: int = 0x1800) -> str:
    """Compact regex character-class ranges for combining marks (Mn/Mc), by default the Indic and Southeast Asian ones."""
    from unicodedata import category

    marks = [cp for cp in range(first, end) if category(chr(cp)) in ("Mn", "Mc")]
    parts: list[str] = []
    start = prev = -2
    for cp in marks:
        if cp == prev + 1:
            prev = cp
        else:
            if start >= 0:
                parts.append(f"{chr(start)}-{chr(prev)}" if prev > start else chr(start))
            start = prev = cp
    if start >= 0:
        parts.append(f"{chr(start)}-{chr(prev)}" if prev > start else chr(start))
    return "".join(parts)


@lru_cache(maxsize=1)
def _any_ident_rx() -> re.Pattern[str]:
    return re.compile(rf"[^\W\d_][\w{_script_mark_class()}]*")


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
    container_end_line: int = field(default=0, repr=False, compare=False)  # full closing line for split containers (C++ class/namespace/extern)


def estimate_tokens(text: str) -> int:
    """Estimated tokens of `text`: UTF-8 bytes / 4, at least 1."""
    return max(1, round(len(text.encode("utf-8", "replace")) / 4.0))


_LINE_BREAK_RX = re.compile(r"\r\n|\n|\r")


def split_source_lines(text: str, *, keepends: bool = False) -> list[str]:
    """Split source lines strictly on CRLF/LF/CR (never on ASCII form-feed ``\\x0c``, ``\\x0b``, or U+2028/U+2029).

    Matches ``wc -l``, ``grep -n``, and ``ast.parse()`` line numbers identically for both
    ``keepends=False`` and ``keepends=True`` on files containing ``^L`` page breaks, lone CR,
    or Unicode U+2028/U+2029 inside string literals.
    """
    if not text:
        return []
    if keepends:
        out: list[str] = []
        pos = 0
        for m in _LINE_BREAK_RX.finditer(text):
            out.append(text[pos : m.end()])
            pos = m.end()
        if pos < len(text):
            out.append(text[pos:])
        return out
    lines = _LINE_BREAK_RX.split(text)
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _split_lines_lf(source: str) -> list[str]:
    """Split on real line breaks (\\r\\n, \\n, \\r) ONLY so ast.parse() line numbers stay synchronized."""
    return split_source_lines(source)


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


@lru_cache(maxsize=1 << 15)
def _plain_letters(letters: str) -> str:
    from unicodedata import normalize

    letters = normalize("NFC", _ACCENTS_RX.sub("", normalize("NFKD", letters))).translate(_NO_ACCENTS)
    return _PAIRED_RX.sub(lambda m: f" {' '.join(m[0][i : i + 2] for i in range(max(1, len(m[0]) - 1)))} ", letters)


def plain_words(text: str) -> str:
    """``text`` ready to be taken apart into words: without accents, and in pairs of letters where a script needs it.

    So "número" meets `numero`, and "残業時間の計算" meets `残業時間`.
    """
    return text if text.isascii() else _NOT_ASCII_RX.sub(lambda m: _plain_letters(m[0]), text)


@lru_cache(maxsize=1 << 15)
def _ident_terms(ident: str) -> frozenset[str]:
    """Stems of one identifier. A project uses the same names over and over, so they are kept."""
    words = (part.lower().strip("_") for part in (ident, *_IDENT_PARTS_RX.split(ident)))
    return frozenset(_stem(word) for word in words if (len(word) >= 3 or (len(word) >= 2 and _PAIRED_RX.match(word))) and word not in _TASK_STOP)


def _terms(text: str) -> set[str]:
    """Stems of the words of 3+ letters, with identifiers also split at `_` and camelCase."""
    text = plain_words(text)
    return set().union(*map(_ident_terms, set((_IDENT_RX if text.isascii() else _any_ident_rx()).findall(text))))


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
        name in ("tests.py", "test.py", "conftest.py")
        or name.startswith("test_")
        or name.endswith((
            "_test.py", "_test.rs", "_test.cpp", "_test.cc", "_test.h", "_test.hpp",
            ".test.ts", ".test.tsx", ".test.js", ".test.mjs", ".spec.ts", ".spec.tsx", ".spec.js", ".spec.mjs",
        ))
        or any(p in ("tests", "test", "__tests__") for p in parts[:-1])
    )
    if is_test:
        return "INTEGRATION" if _path_has(words, ("e2e", "smoke", "integration")) else "UNIT"
    dirs = set(parts[:-1])
    if (
        _path_has(words, ("schema", "types", "contract", "protocol", "typedef"))
        or "dataclass" in sig_low
        or "typeddict" in sig_low
        or "namedtuple" in sig_low
    ):
        return "TYPES"
    if _path_has(words, ("router", "route", "endpoint", "openapi")) or "@router." in sig_low:
        return "CONTRACT"
    if dirs & {"ui", "web", "frontend"} or low.endswith((".tsx", ".jsx")):
        return "VIEW"
    if (
        dirs & {"security", "auth", "crypto", "sandbox", "isolation", "isolation_provider", "policy", "policies", "guardrails", "validators", "middleware"}
        or _path_has(words, ("security", "sandbox", "isolation", "guardrail", "policy", "validator", "auth", "crypto", "seccomp"))
        or name in ("jwt.py", "jws.py", "jwk.py", "oauth.py", "oauth2.py", "tls.py", "ssl.py")
    ):
        return "ARCH"
    if dirs & {"api", "server", "bin", "cli", "cmd", "commands"} or name in ("cli.py", "__main__.py", "server.py"):
        return "CONTROLLER"
    if dirs & {".github", "ci", "deploy", "infra", "packaging", "scripts", "hooks"} or name == "setup.py":
        return "DEVOPS"
    return "MODEL"


def _render_head(ev: SkeletonEvent, mode: str, position_independent: bool = False) -> str:
    """The line an entry renders as in `mode`, without the source of a full entry.

    `position_independent` (7-Zip BCJ style): a `stub` / `addr` line drops its `(Lstart-Lend)`, so it
    is anchored by its symbol alone and stays byte-identical when lines move above it.
    """
    if position_independent and mode in ("stub", "addr"):
        head = f"[{ev.band}:{mode}] {ev.event_id}"
    else:
        head = f"[{ev.band}:{mode}] {ev.event_id} (L{ev.start_line}-L{ev.end_line})"
    return f"{head}: {ev.signature}" if mode == "stub" and ev.signature else head


def _make_event(
    path: str,
    eid: str,
    kind: str,
    start: int,
    end: int,
    sig: str,
    lines: Sequence[str],
    band: str | None,
    *,
    container_end_line: int = 0,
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
        container_end_line=container_end_line,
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


# ------------------------------------------------------------------ core registry
# Allows leaf extractors (SFC/Astro/stub/whitepaper) to invoke core extractors
# registered by `prism.skeleton` at load time without creating back-edges in the DAG.

_CORE_EXTRACTORS: dict[str, Callable[..., Any]] = {}


def register_core_extractor(name: str, fn: Callable[..., Any]) -> None:
    """Register a core extractor/compressor callback by short name (`python`, `ts`, `cpp`, `compress`)."""
    _CORE_EXTRACTORS[name] = fn


def get_core_extractor(name: str) -> Callable[..., Any] | None:
    """Look up a registered core extractor/compressor callback, lazily loading `prism.skeleton` if needed."""
    fn = _CORE_EXTRACTORS.get(name)
    if fn is None:
        importlib.import_module("prism.skeleton")
        fn = _CORE_EXTRACTORS.get(name)
    return fn


_HASH_COMMENT_SUFFIXES: frozenset[str] = frozenset(
    {
        ".py", ".pyw", ".pyi", ".sh", ".bash", ".zsh", ".rb", ".pl", ".r", ".yaml", ".yml",
        ".toml", ".mk", ".cmake", ".dockerfile", ".cfg", ".ini", ".tf", ".hcl",
    }
)
_SLASH_COMMENT_SUFFIXES: frozenset[str] = frozenset(
    {
        ".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".js", ".jsx",
        ".ts", ".tsx", ".mjs", ".rs", ".go", ".java", ".kt", ".swift", ".cs",
        ".scala", ".zig", ".dart", ".php", ".cu", ".cuh",
    }
)
_DASH_COMMENT_SUFFIXES: frozenset[str] = frozenset(
    {".sql", ".lua", ".hs", ".elm", ".ada", ".adb", ".ads", ".vhd", ".vhdl"}
)


def is_comment_line(stripped_line: str, path: str = "", *, source: str = "") -> bool:
    """Return True only when `stripped_line` is a genuine whole-line comment for `path`'s language.

    Never discards `*` (C/C++ pointer dereference `*out = 0;`) or `#` on C/C++ (`#if`/`#define`)
    or `--` on C/C++/JS (`--refs;`).
    """
    suf = Path(path).suffix.lower() if path else ""
    syntax = comment_and_string(path, source or stripped_line)
    if syntax is not None:
        return is_comment_only(stripped_line, syntax[0])
    if suf in _HASH_COMMENT_SUFFIXES:
        return stripped_line.startswith("#")
    if suf in _SLASH_COMMENT_SUFFIXES:
        return stripped_line.startswith("//")
    if suf in _DASH_COMMENT_SUFFIXES:
        return stripped_line.startswith("--")
    return stripped_line.startswith("//")


def strip_py_comments(src: str) -> str:
    """Return Python source with `#` comment tokens blanked out (preserving exact line numbers)."""
    raw_lines = split_source_lines(src, keepends=True)
    if not raw_lines:
        return src
    try:
        spans: list[tuple[int, int, int]] = []
        for tok in tokenize.generate_tokens(io.StringIO(src, newline=None).readline):
            if tok.type == tokenize.COMMENT:
                spans.append((tok.start[0], tok.start[1], tok.end[1]))
        if not spans:
            return src
        for line_no, scol, ecol in spans:
            if 1 <= line_no <= len(raw_lines):
                ln = raw_lines[line_no - 1]
                raw_lines[line_no - 1] = ln[:scol] + (" " * (ecol - scol)) + ln[ecol:]
        return "".join(raw_lines)
    except (tokenize.TokenError, IndentationError):
        return re.sub(r"#[^\r\n]*", lambda m: " " * len(m.group(0)), src)
