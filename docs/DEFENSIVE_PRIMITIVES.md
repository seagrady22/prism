# Prism Defensive Primitives & Santa Gate Playbook

> Distilled from Prism dual-spectrum analysis of **12 flagship open-source security packages**
> (`pyca/cryptography`, `PyCQA/bandit`, `Yelp/detect-secrets`, `GitGuardian/ggshield`, `pypa/pip-audit`,
> `authlib/authlib`, `jpadilla/pyjwt`, `tiran/defusedxml`, `freedomofpress/dangerzone`,
> `protectai/llm-guard`, `NVIDIA/garak`, `mitmproxy/mitmproxy`) compared against **155 general OSS repos**
> (`105,952` production Python files), and continuously sharpened across **312 OSS repositories** verified in airgapped SPL microVMs ([`OSS_CONTRIBUTION_WORKFLOW.md`](OSS_CONTRIBUTION_WORKFLOW.md)).
>
> **Modular Stage-1 AST Scanner (`prism/defects.py`):** Decomposed into five zero-dependency leaf analyzers — `_defects_regex.py` (PII/backreference/unescaped-backspace), `_defects_tarfile.py` (TarSlip with PEP 706 `tarfile.extraction_filter` & `hasattr` fallback precision guards), `_defects_sys_exc.py` (bare `raise` with transitive `except`-helper tracking), `_defects_flow.py` (mutation during iteration with zero-arg `.keys()/.items()/.values()` guard), and `_defects_calls.py` (safe YAML loader proof, `eval`/`exec`, `shell=True`).

---

## 1. The 7 Shareable Defensive Primitives (`prism.defects.DEFENSIVE_RECIPES`)

Every recipe below is **zero-dependency Python stdlib** (or standard minimal wrapper) designed to eliminate the top recurring scar classes observed across our 155-repo audit.

### 1.1 `safe_eval_and_parsers` — Forbid-by-Default Safe Parsing
- **Scars addressed:** `dynamic_eval`, `dynamic_exec`, `unsafe_yaml_load`
- **Reference repos:** `tiran/defusedxml`, `mitmproxy/mitmproxy`, `PyCQA/bandit`
- **Drop-in pattern:**
```python
import ast
from typing import Any

MAX_LITERAL_LEN = 4096

def safe_parse_literal(raw: str) -> Any:
    """Parse Python literals safely without eval() or deeply nested DoS payloads."""
    if len(raw) > MAX_LITERAL_LEN:
        raise ValueError(f"Literal exceeds {MAX_LITERAL_LEN} chars")
    if raw == "None":
        return None
    try:
        return ast.literal_eval(raw)
    except (ValueError, SyntaxError):
        return raw
```
- For YAML, always use `yaml.safe_load(text)` (PyYAML) or `ruamel.yaml.YAML(typ="safe", pure=True)`.
- For XML on untrusted input, wrap with `defusedxml` (forbids DTD, external entities, and billion-laughs expansion by default).

### 1.2 `safe_archive_and_paths` — Two-Tier Archive Extraction & Path Confinement
- **Scars addressed:** `tarfile_extractall_no_filter`, `path_startswith_prefix_bypass`
- **Reference repos:** `PyCQA/bandit` (`B202`), `davidjurgens/potato`
- **Drop-in pattern:**
```python
import tarfile
from pathlib import Path

def safe_extract_tar(archive: tarfile.TarFile, dest: str | Path) -> None:
    """Safely extract tar archive into dest across Python 3.9–3.15."""
    dest_resolved = Path(dest).resolve()
    if hasattr(tarfile, "data_filter"):
        archive.extractall(dest_resolved, filter="data")
        return
    members = archive.getmembers()
    for member in members:
        if member.issym() or member.islnk() or member.isdev():
            raise ValueError(f"Refusing special tar member: {member.name}")
        target = (dest_resolved / member.name).resolve()
        if not target.is_relative_to(dest_resolved):
            raise ValueError(f"Tar member escapes destination: {member.name}")
    archive.extractall(dest_resolved, members=members)
```
- Never check path confinement with `str(target).startswith(str(dest))` (bypassed by sibling `/dest_evil`); always resolve both sides and use `target.is_relative_to(dest_resolved)`.

### 1.3 `safe_subprocess_and_isolation` — Argv-Only Execution & OS Isolation
- **Scars addressed:** `subprocess_shell_true_dynamic`, `unsandboxed_code_execution`
- **Reference repos:** `freedomofpress/dangerzone` (`IsolationProvider`), `GitGuardian/ggshield`
- **Drop-in pattern:**
```python
import subprocess
from pathlib import Path

def run_tool(binary: Path, input_file: Path, output_dir: Path, *, timeout: float = 60.0) -> subprocess.CompletedProcess[str]:
    """Invoke an external binary with argv list, shell=False, and explicit flag binding."""
    cmd = [str(binary), "-i", str(input_file), "-o", str(output_dir)]
    return subprocess.run(cmd, shell=False, capture_output=True, text=True, timeout=timeout, check=True)
```
- When passing positional filenames to tools that accept leading-`-` options, insert `"--"` before untrusted paths to prevent argument injection.
- Never trust Python-level `exec()` deny-lists for untrusted code; isolate at the OS boundary (`--cap-drop=ALL`, `--security-opt=no-new-privileges`, `--network=none`, seccomp, `--userns nomap`).

### 1.4 `allowlist_and_constant_time` — Allow-List-First Policies & Constant-Time Crypto
- **Scars addressed:** `deny_list_without_allow_list`, `in_parenthesized_str_not_tuple`
- **Reference repos:** `jpadilla/pyjwt`, `pyca/cryptography`, `authlib/authlib`
- **Drop-in pattern:**
```python
import hmac
import secrets

ALLOWED_STRATEGIES: frozenset[str] = frozenset({"breadth_first", "depth_first"})

def validate_strategy(strategy: object) -> str:
    if not isinstance(strategy, str) or strategy not in ALLOWED_STRATEGIES:
        raise ValueError(f"Unsupported strategy: {strategy!r}")
    return strategy

def verify_secret_token(provided: str, expected: str) -> bool:
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))

def generate_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)
```

### 1.5 `composable_secret_pii_pipeline` — Uniform Scanner Protocol + Two-Stage Filtering
- **Scars addressed:** `unguarded_pii_or_secret_regex_gap`, `missing_benchmark_decontamination`
- **Reference repos:** `Yelp/detect-secrets`, `protectai/llm-guard`
- **Drop-in pattern:**
```python
from typing import Protocol

class TextScanner(Protocol):
    def scan(self, text: str) -> tuple[str, bool, float]:
        """Return (sanitized_text, is_valid, risk_score in [0.0, 1.0])."""
        ...
```
- Separate **Stage 1 (high-recall detectors)** from **Stage 2 (low-FP heuristic/allowlist filters + hash-committed baseline)** so every ML/data loader can compose scanners uniformly.

### 1.6 `atomic_persistence_and_fds` — Single-Owner FD & Atomic File Replace
- **Scars addressed:** `double_os_close_in_except`, `non_atomic_multi_write`
- **Reference repos:** `pyca/cryptography`, `GitGuardian/ggshield`
- **Drop-in pattern:**
```python
import os
import tempfile
from pathlib import Path

def atomic_write_bytes(file_path: Path, data: bytes) -> None:
    """Write atomically without FD double-close races (CWE-675) or Windows rename errors."""
    file_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=file_path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, file_path)
    except BaseException:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise
```

### 1.7 `isolated_hook_and_boundary_tests` — Isolated Probe & ≥30% Unit Boundary Shell
- **Scars addressed:** Low `UNIT` band (<15%), high-pressure/low-boundary hotspots (`R > 0.70`)
- **Reference repos:** `GitGuardian/ggshield` (`probe.py`), `NVIDIA/garak`
- **Key rule:** Run installed CLI/agent hooks inside an ephemeral `tempfile.TemporaryDirectory()` with process-group timeout kills (`start_new_session=True` + `os.killpg` on POSIX, `taskkill /F /T` on Windows), and pair every security boundary with unit tests asserting fail-closed rejection of adversarial inputs.

---

## 2. The 5-Point "Santa Gate" (Pre-PR Safety Protocol)

Before opening any upstream open-source PR (or merging a security fix internally), verify all 5 gates:

1. **Correctness PR vs. Private Advisory Split:**
   - **Autonomous public PRs:** Correctness, crash, logic, and resource-leak defects only.
   - **Remotely exploitable security boundaries** (auth, sandbox escape, SSRF, SQLi, server RCE/path traversal): **Never open a public PR/issue.** Stage a private advisory draft for human review and responsible disclosure (GitHub Private Vulnerability Reporting or `SECURITY.md` contact) — even if `SECURITY.md` is absent.
2. **Adversarial "Break-My-Own-Patch" Cross-Check:**
   - Do not stop at proving the original bug exists. Ask a cross-family reviewer to **attack the proposed patch itself**: construct an adversarial input, OS edge case (Windows/macOS/Linux, minimum supported Python), or legitimate caller that breaks, bypasses, or regresses *after* the patch.
3. **Dominating-Vulnerability Check:**
   - Inspect surrounding code for a larger vulnerability on the same trust boundary (e.g., do not ship a bare `tar.extractall(filter="data")` hardening PR when the next line runs `torch.load(..., weights_only=False)` on the same untrusted archive).
4. **CI & Formatter Parity:**
   - Read `.pre-commit-config.yaml`, `pyproject.toml`, and `.github/workflows/` before pushing (line endings, EOF newline, quote style, line length, `requires-python` floor, type checker).
5. **Repo Governance & Policy Compliance:**
   - Always inspect `CONTRIBUTING.md`, `AGENTS.md`, `SECURITY.md`, and `.github/` for AI-contribution policies, human-review mandates, attribution trailers (`Co-authored-by:`), and CLA requirements. When a repo forbids pure-agent PRs (e.g., `NVIDIA/garak`), **stage the verified patch locally for human review** instead of auto-submitting.
