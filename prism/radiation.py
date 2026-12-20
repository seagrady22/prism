"""Prism Boundary Radiation Classifier (Zero-Dependency Leaf Module).

Separates local computational heat (alpha: branches/loops) from escaping boundary
radiation that crosses scope or privilege walls:

  - **Gamma (`γ`) — Penetrating Privilege / Security / OS-Boundary Crossings:**
    code execution (`eval`/`exec`/`subprocess`), `unsafe`/`asm`/BPF/LSM/syscalls,
    dangerous deserializers/archives (`yaml.load`/`pickle`/`extractall`), and
    fail-closed security gates (`EPERM`/`EACCES`/`return false|False`/`PermissionError`).
  - **Beta (`β`) — Medium-Range Non-Local State / Concurrency / Heap / I/O Flux:**
    `global`/`nonlocal`/`os.environ`, atomics/locks/threads, raw heap/mmap,
    filesystem/socket writes (AST-verified Python `open()` write modes).
  - **Alpha (`α`) — Short-Range Local Structural Complexity:**
    local control-flow branches/guards confined inside the function body.

Unlike line-density metrics (`transients / body_lines`), even ONE gamma or beta
emitter inside a 200-line function is detected unconditionally (never diluted by
function length), and comments/string literals (including Python 3.12+ f-strings,
JS template literals, and C++/Rust raw strings) are stripped first so prose never
triggers false positives.

Leaf dependency rule: imports ONLY Python stdlib + `prism.skeleton_types`, so
`skeleton`, `dsp_fx`, `synth`, `mcp_server`, and `func_chem` can all consume it
with zero dependency cycles.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
import io
from pathlib import Path
import re
import textwrap
import tokenize
from typing import Any, Sequence

from prism._comments import without_comments_and_strings
from prism.skeleton_types import SkeletonEvent, split_source_lines

__all__ = [
    "RadiationSpectrum",
    "strip_comments_and_strings",
    "classify_boundary_radiation",
    "measure_event_radiation",
]

_PY_EXTS: frozenset[str] = frozenset({".py", ".pyw", ".pyi"})
_JS_EXTS: frozenset[str] = frozenset({".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"})
_RUST_EXTS: frozenset[str] = frozenset({".rs"})
_FSTRING_MIDDLE = getattr(tokenize, "FSTRING_MIDDLE", None)

# C/C++ raw strings `R"d(...)d"`, block/line comments, double-quoted strings, and char literals
_CPP_STRIP_RX = re.compile(
    r'R"([A-Za-z0-9_]*)\([\s\S]*?\)\1"|//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\''
)
# Rust: raw strings r#"..."#, comments, strings, single-char literals (never eating lifetimes like `'a`)
_RUST_STRIP_RX = re.compile(
    r'r(#*)"[\s\S]*?"\1|//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\\n])*"|\'(?:\\(?:x[0-9a-fA-F]{2}|u\{[0-9a-fA-F]+\}|.)|[^\'\\\n])\''
)
# JS/TS: template literals `...`, comments, double/single quoted strings
_JS_STRIP_RX = re.compile(
    r'//[^\n]*|/\*[\s\S]*?\*/|`(?:\\.|[^`\\])*`|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\''
)

_GAMMA_SPECS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "exec",
        re.compile(
            r"(?<![.\w])(?:eval|exec|compile|__import__)\s*\(|"
            r"\bsubprocess\.(?:run|Popen|call|check_call|check_output)\b|"
            r"\bos\.(?:system|popen|execv|execve|execvp|execvpe|execl|execlp)\s*\("
        ),
    ),
    (
        "unsafe",
        re.compile(
            r"\bunsafe\s*(?:\{|fn\b|impl\b|trait\b)|\basm!\s*\(|\b__asm__\b|\bctypes\b|\bcffi\b|"
            r"\b(?:BPF_PROG_LOAD|bpf_prog_load|policy_seal|static_call|landlock_[a-z0-9_]*|"
            r"setuid|setgid|setgroups|prctl|seccomp|ioctl|syscall)\b"
        ),
    ),
    (
        "deser",
        re.compile(
            r"\byaml\.(?:load|unsafe_load)\s*\(|"
            r"\b(?:pickle|marshal)\.loads?\s*\(|"
            r"\bshelve\.open\s*\(|\btarfile\.open\s*\(|\.\s*extractall\s*\("
        ),
    ),
    (
        "gate",
        re.compile(
            r"\breturn\s+(?:false|False)\b|\b-?(?:EPERM|EACCES)\b|"
            r"\braise\s+(?:PermissionError|SecurityError)\b"
        ),
    ),
)

_BETA_SPECS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "global",
        re.compile(r"(?m)^\s*(?:global|nonlocal)\s+[A-Za-z_]\w*|\bos\.environ\b"),
    ),
    (
        "sync",
        re.compile(
            r"\b(?:std::atomic|atomic_[a-z0-9_]+|std::mutex|std::lock_guard|"
            r"std::unique_lock|pthread_mutex[a-z0-9_]*|std::thread|threading\.Lock|"
            r"threading\.RLock|asyncio\.Lock|memory_order_[a-z0-9_]*|__atomic_[a-z0-9_]*)\b"
        ),
    ),
    (
        "heap",
        re.compile(r"\b(?:malloc|calloc|realloc|free|mmap|munmap)\s*\("),
    ),
    (
        "io",
        re.compile(
            r"\b(?:socket|connect|bind|listen|unlink|os\.replace|shutil\.rmtree)\s*\(|"
            r"\.(?:write_text|write_bytes|unlink|rmdir)\s*\("
        ),
    ),
)

_NEW_ALLOC_RX = re.compile(r"\bnew\s+[A-Za-z_]\w*")

_ALPHA_RX = re.compile(
    r"\b(?:if|elif|else|for|while|try|except|switch|case|match|assert)\b"
)


@dataclass(frozen=True)
class RadiationSpectrum:
    """Alpha/Beta/Gamma boundary-radiation readout for a code span or function."""

    alpha: int
    beta: int
    gamma: int
    tier: str  # "none" | "alpha" | "beta" | "gamma"
    emits_radiation: bool
    badges: tuple[str, ...]
    gamma_hits: tuple[str, ...]
    beta_hits: tuple[str, ...]

    def format_badge(self, *, max_tags: int = 4) -> str:
        """Compact Geiger badge for ducked skeleton lines, e.g. '[γ:exec β:global]'."""
        if not self.badges:
            return ""
        shown = self.badges[: max(1, max_tags)]
        return "[" + " ".join(shown) + "]"

    def to_dict(self) -> dict[str, Any]:
        return {
            "alpha": self.alpha,
            "beta": self.beta,
            "gamma": self.gamma,
            "tier": self.tier,
            "emits_radiation": self.emits_radiation,
            "badges": list(self.badges),
            "gamma_hits": list(self.gamma_hits),
            "beta_hits": list(self.beta_hits),
        }


def _count_python_write_opens(body: str) -> int:
    """Count AST-verified Python `open(...)` / `Path.open(...)` calls with writable mode (w/a/x/+)."""
    if "open" not in body:
        return 0
    tree: ast.AST | None = None
    for candidate in (body, textwrap.dedent(body)):
        try:
            tree = ast.parse(candidate)
            break
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            continue
    if tree is None:
        return 0
    count = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        is_open = (isinstance(fn, ast.Name) and fn.id == "open") or (
            isinstance(fn, ast.Attribute) and fn.attr == "open"
        )
        if not is_open:
            continue
        mode_node: ast.AST | None = None
        for kw in node.keywords:
            if kw.arg == "mode":
                mode_node = kw.value
                break
        if mode_node is None:
            # Builtin open(file, mode='r'); Path.open(mode='r') takes mode as arg[0] when attribute call
            if isinstance(fn, ast.Name) and len(node.args) >= 2:
                mode_node = node.args[1]
            elif isinstance(fn, ast.Attribute) and len(node.args) >= 1:
                mode_node = node.args[0]
        if isinstance(mode_node, ast.Constant) and isinstance(mode_node.value, str):
            if any(ch in mode_node.value for ch in ("w", "a", "x", "+")):
                count += 1
    return count


def strip_comments_and_strings(body: str, path: str = "") -> str:
    """Strip comments and string literals without removing C/C++ preprocessor lines."""
    if not body:
        return ""
    ext = Path(path).suffix.lower() if path else ""
    if ext in _PY_EXTS:
        try:
            out: list[str] = []
            prev_end = (1, 0)
            strip_types = {tokenize.COMMENT, tokenize.STRING}
            if _FSTRING_MIDDLE is not None:
                strip_types.add(_FSTRING_MIDDLE)
            for tok in tokenize.generate_tokens(io.StringIO(body, newline=None).readline):
                if tok.type in strip_types:
                    srow, scol = tok.start
                    erow, ecol = tok.end
                    if srow > prev_end[0]:
                        out.append("\n" * (srow - prev_end[0]))
                    out.append(" " * max(1, (ecol - scol) if erow == srow else 1))
                    if erow > srow:
                        out.append("\n" * (erow - srow))
                    prev_end = tok.end
                elif tok.type != tokenize.ENDMARKER:
                    srow, scol = tok.start
                    if srow > prev_end[0]:
                        out.append("\n" * (srow - prev_end[0]))
                        out.append(" " * scol)
                    elif scol > prev_end[1]:
                        out.append(" " * (scol - prev_end[1]))
                    out.append(tok.string)
                    prev_end = tok.end
            return "".join(out)
        except (tokenize.TokenError, IndentationError):
            cleaned = re.sub(r"#[^\r\n]*", lambda m: " " * len(m.group(0)), body)
            return re.sub(
                r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"(?:\\.|[^"\\\r\n])*"|\'(?:\\.|[^\'\\\r\n])*\'',
                '""',
                cleaned,
            )

    def _repl(m: re.Match[str]) -> str:
        txt = m.group(0)
        return "\n" * txt.count("\n") if txt.startswith("/") else " "

    cleaned = without_comments_and_strings(body, path)
    if cleaned is not None:
        return cleaned
    if ext in _RUST_EXTS:
        return _RUST_STRIP_RX.sub(_repl, body)
    if ext in _JS_EXTS:
        return _JS_STRIP_RX.sub(_repl, body)
    return _CPP_STRIP_RX.sub(_repl, body)


def classify_boundary_radiation(body: str, path: str = "") -> RadiationSpectrum:
    """Classify escaping boundary radiation (`gamma`, `beta`) vs local heat (`alpha`)."""
    if not body or not body.strip():
        return RadiationSpectrum(0, 0, 0, "none", False, (), (), ())

    ext = Path(path).suffix.lower() if path else ""
    is_py = ext in _PY_EXTS
    stripped = strip_comments_and_strings(body, path)

    gamma_count = 0
    gamma_hits: list[str] = []
    for label, rx in _GAMMA_SPECS:
        matches = rx.findall(stripped)
        if matches:
            gamma_count += len(matches)
            gamma_hits.append(label)

    beta_count = 0
    beta_hits: list[str] = []
    for label, rx in _BETA_SPECS:
        matches = rx.findall(stripped)
        n_hits = len(matches)
        if label == "heap" and not is_py:
            n_hits += len(_NEW_ALLOC_RX.findall(stripped))
        if label == "io" and is_py:
            n_hits += _count_python_write_opens(body)
        if n_hits > 0:
            beta_count += n_hits
            beta_hits.append(label)

    alpha_count = len(_ALPHA_RX.findall(stripped))
    badges = tuple([*(f"γ:{h}" for h in gamma_hits), *(f"β:{h}" for h in beta_hits)])
    emits = gamma_count > 0 or beta_count > 0
    if gamma_count > 0:
        tier = "gamma"
    elif beta_count > 0:
        tier = "beta"
    elif alpha_count >= 4:
        tier = "alpha"
    else:
        tier = "none"

    return RadiationSpectrum(
        alpha=alpha_count,
        beta=beta_count,
        gamma=gamma_count,
        tier=tier,
        emits_radiation=emits,
        badges=badges,
        gamma_hits=tuple(gamma_hits),
        beta_hits=tuple(beta_hits),
    )


def measure_event_radiation(
    ev: SkeletonEvent,
    source_text: str,
    *,
    lines: Sequence[str] | None = None,
) -> RadiationSpectrum:
    """Measure boundary radiation for a single SkeletonEvent slice (accepts pre-split lines)."""
    src_lines = lines if lines is not None else (split_source_lines(source_text) if source_text else ())
    if not src_lines:
        return RadiationSpectrum(0, 0, 0, "none", False, (), (), ())
    s = max(0, ev.start_line - 1)
    e = min(len(src_lines), ev.end_line)
    body = "\n".join(src_lines[s:e])
    return classify_boundary_radiation(body, ev.path)
