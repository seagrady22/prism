"""Per-Agent SPL Isolation, TarSlip-Safe Snapshot Materialization & Cross-Strand Reconciler.

Zero imports from `prism.helix` so the `prism/` dependency graph remains strictly acyclic
(`prism.helix` -> `prism.helix_spl` -> `prism.spl_agent`).

Provides:
  1. **SPL Command Spec & Single-Unit Fail-Closed Gate (`build_spl_helix_spec`, `run_spl_gate`):**
     Builds injection-safe `spl_host_v2.py` (`run-job` / `dispatch`) + `verify-ledger` invocations
     and enforces that `--pkg-lock` lives strictly outside `--root`.
  2. **TarSlip-Safe Snapshot Materialization (`materialize_git_snapshot`, `extract_tar_bytes_safely`):**
     Exports exact commits (`rev_{t-stagger}`, `rev_t`) via `git archive` (or `WORKTREE`) with
     explicit member validation (rejecting symlinks, hardlinks, devices, `..`, absolute paths,
     denied secrets, and oversized files) so every SPL microVM receives an isolated read-only tree
     without mutating the user's working copy.
  3. **Per-Agent SPL Pool (`build_per_agent_spl_specs`, `run_per_agent_spl_pool`):**
     Spawns **1 dedicated `spl_host_v2.py run-job` microVM per agent slot** in parallel
     (`ThreadPoolExecutor(max_workers=min(cpu_slots, N))`), plus optional Option-A in-VM agent
     invocation (`python3 -m prism.spl_agent` + `virtio-serial` secret-proxy descriptor), followed
     by `verify-ledger` with fail-closed gating.
  4. **Cross-Strand Mechanical Reconciler (`reconcile_helix_verdicts`):**
     Compares slot verdicts across 2 or 4 Helix/Staggered slots, flags strand divergence,
     temporal regressions, goalpost drift, and observed angular collapse (`±1°` differential trim),
     and emits a `<=55`-token 3-option `signal-prompt` escalation card.

Python 3.10+ stdlib only. Zero external dependencies.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import io
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import stat
import subprocess
import sys
import tarfile
import time
from typing import Any, Mapping, Sequence
import unicodedata

from prism.psycho import compute_fisher_rao_distance
from prism.security_gate import SecurityError, _matches_deny_list
from prism.spl_agent import DUMMY_KEY_PREFIX, VIRTIO_PORT_NAME, build_virtio_qemu_args

__all__ = [
    "SPL_FLAVORS",
    "SPL_BACKENDS",
    "build_spl_helix_spec",
    "run_spl_gate",
    "extract_tar_bytes_safely",
    "materialize_git_snapshot",
    "build_per_agent_spl_specs",
    "run_per_agent_spl_pool",
    "compute_spectral_spread",
    "reconcile_helix_verdicts",
]

SPL_FLAVORS: tuple[str, ...] = ("python-dev", "oss-untrusted", "cpp-dev", "cpp-oss")
SPL_BACKENDS: tuple[str, ...] = ("auto", "native-hvf", "native-kvm", "native-tcg", "docker-tcg")

_MAX_ARCHIVE_FILE_BYTES = 8 * 1024 * 1024  # 8 MiB per extracted file
_MAX_ARCHIVE_TOTAL_BYTES = 64 * 1024 * 1024  # 64 MiB total snapshot cap
_MAX_ARCHIVE_FILES = 16384
_MAX_EXTRA_COPY_FILES = 64
_MAX_EXTRA_COPY_FILE_BYTES = _MAX_ARCHIVE_FILE_BYTES  # 8 MiB per extra-copied file
_MAX_EXTRA_COPY_TOTAL_BYTES = 16 * 1024 * 1024  # 16 MiB total extra-copy cap per slot


# ---------------------------------------------------------------------------
# SPL Conjunction Builder & Fail-Closed Single Gate
# ---------------------------------------------------------------------------


def _resolve_spl_host(spl_host: str | Path | None) -> Path | None:
    raw = str(spl_host).strip() if spl_host is not None else os.environ.get("SPL_HOST", "").strip()
    if not raw:
        return None
    return Path(raw).expanduser().resolve()


def _validate_pkg_lock_outside_root(pkg_lock: Path, repo_dir: Path) -> None:
    real_lock = Path(os.path.realpath(str(Path(pkg_lock).expanduser())))
    real_root = Path(os.path.realpath(str(Path(repo_dir).expanduser())))
    if _paths_overlap_or_enclose(real_lock, real_root):
        raise SecurityError(
            f"SPL invariant violated: --pkg-lock ({real_lock}) must live strictly outside --root ({real_root})."
        )


def _path_or_component_denied(rel_path: str) -> bool:
    """Return True if `rel_path` or any individual path component violates the security deny-list."""
    if _matches_deny_list(rel_path) or _matches_deny_list(f"{rel_path}/_probe"):
        return True
    return any(
        _matches_deny_list(part) or _matches_deny_list(f"{part}/_probe")
        for part in Path(rel_path).parts
    )


def _read_regular_file_bounded(fp: Path, max_bytes: int) -> bytes | None:
    """Read a regular non-symlink file up to `max_bytes + 1` bytes, returning None if not a regular file."""
    if hasattr(os, "O_NOFOLLOW"):
        flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
        try:
            fd = os.open(str(fp), flags)
        except OSError:
            return None
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                return None
            with os.fdopen(fd, "rb") as fh:
                fd = -1
                return fh.read(max_bytes + 1)
        finally:
            if fd >= 0:
                os.close(fd)
    try:
        st = os.lstat(fp)
    except OSError:
        return None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        return None
    with fp.open("rb") as fh:
        return fh.read(max_bytes + 1)


def _write_regular_file_nofollow(dst: Path, data: bytes) -> bool:
    """Write `data` to `dst` without following symlinks, returning False if `dst` is a symlink or non-regular file."""
    try:
        st = os.lstat(dst)
    except FileNotFoundError:
        st = None
    except OSError:
        return False
    if st is not None and (stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode)):
        return False
    if hasattr(os, "O_NOFOLLOW"):
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
        try:
            fd = os.open(str(dst), flags, 0o644)
        except OSError:
            return False
        try:
            fst = os.fstat(fd)
            if not stat.S_ISREG(fst.st_mode):
                return False
            with os.fdopen(fd, "wb") as fh:
                fd = -1
                fh.write(data)
            return True
        finally:
            if fd >= 0:
                os.close(fd)
    dst.write_bytes(data)
    return True


def _normalize_mount_relpath(raw: str) -> str | None:
    """Normalize a repo-relative SPL mount path and reject traversal, absolute, or denied paths."""
    raw_s = str(raw or "").strip().replace("\\", "/")
    while raw_s.startswith("./"):
        raw_s = raw_s[2:]
    if (
        not raw_s
        or raw_s == "."
        or "\x00" in raw_s
        or raw_s.startswith("/")
        or Path(raw_s).is_absolute()
        or (len(raw_s) >= 2 and raw_s[1] == ":" and raw_s[0].isalpha())
        or ".." in Path(raw_s).parts
        or _matches_deny_list(raw_s)
    ):
        return None
    norm = Path(raw_s).as_posix()
    if not norm or norm == "." or norm.startswith("/") or ".." in Path(norm).parts or _matches_deny_list(norm):
        return None
    return norm


def _build_ro_python_compile_cmd(*, require_py_files: bool = True) -> str:
    """Build a Landlock / read-only-mount-safe stdlib Python compile check (never writes `__pycache__`)."""
    if require_py_files:
        script = (
            "import pathlib, sys; "
            'fs=sorted(pathlib.Path("/workspace/repo").rglob("*.py")); '
            'fs or sys.exit("SPL_EMPTY_WORKLOAD: 0 .py files mounted in /workspace/repo"); '
            '[compile(f.read_bytes(), str(f), "exec") for f in fs]; '
            'print(f"SPL_OK py_files={len(fs)}")'
        )
    else:
        script = (
            "import pathlib; "
            'fs=sorted(pathlib.Path("/workspace/repo").rglob("*.py")); '
            '[compile(f.read_bytes(), str(f), "exec") for f in fs]; '
            'print(f"SPL_OK py_files={len(fs)}")'
        )
    return f"python3 -c {shlex.quote(script)}"


_SPL_EMPTY_PY_OK_RX = re.compile(r"\bSPL_OK\s+py_files=0\b")


def _is_empty_spl_workload_output(stdout: str, stderr: str) -> bool:
    """Return True if SPL guest output signals an empty workload or false-green `SPL_OK py_files=0`."""
    return (
        "SPL_EMPTY_WORKLOAD" in (stdout or "")
        or "SPL_EMPTY_WORKLOAD" in (stderr or "")
        or bool(_SPL_EMPTY_PY_OK_RX.search(stdout or ""))
    )


def build_spl_helix_spec(
    root: str | Path,
    *,
    ac_paths: Sequence[str],
    code_paths: Sequence[str],
    mode: str = "helix",
    spl_host: str | Path | None = None,
    spl_mode: str = "run-job",
    spl_flavor: str = "python-dev",
    spl_backend: str = "auto",
    pkg_lock: str | Path | None = None,
    spl_cmd: str | None = None,
    workers: int = 2,
    runner: str = "claude",
    prompt: str = "",
    execute_tagteam: bool = False,
    with_audit: bool = False,
) -> dict[str, Any]:
    """Build exact, injection-safe SPL (`spl_host_v2.py`) argv & preview for Helix / Double-Helix / Quad-Helix."""
    repo_dir = Path(root).expanduser().resolve()
    if spl_flavor not in SPL_FLAVORS:
        raise ValueError(f"Unsupported --spl-flavor {spl_flavor!r}; choose from: {', '.join(SPL_FLAVORS)}")
    if spl_backend not in SPL_BACKENDS:
        raise ValueError(f"Unsupported --spl-backend {spl_backend!r}; choose from: {', '.join(SPL_BACKENDS)}")
    if spl_mode not in ("run-job", "dispatch"):
        raise ValueError(f"Unsupported --spl-mode {spl_mode!r}; choose from: run-job, dispatch")

    host_path = _resolve_spl_host(spl_host)
    host_display = str(host_path) if host_path is not None else "<path/to/spl_host_v2.py>"

    lock_path: Path | None = None
    if pkg_lock is not None:
        lock_path = Path(pkg_lock).expanduser().resolve()
        _validate_pkg_lock_outside_root(lock_path, repo_dir)

    # Reserve requested code_paths BEFORE ac_paths so large .ac suites can never evict target code under the 32-file cap.
    requested_code = [str(p).strip() for p in code_paths if str(p).strip()]
    mounted_code: list[str] = []
    for p in code_paths:
        norm = _normalize_mount_relpath(str(p))
        if norm and norm not in mounted_code:
            mounted_code.append(norm)

    mounted_ac: list[str] = []
    mounted_code_set = set(mounted_code)
    for p in ac_paths:
        norm = _normalize_mount_relpath(str(p))
        if norm and norm not in mounted_ac and norm not in mounted_code_set:
            mounted_ac.append(norm)

    mount_paths = [*mounted_code, *mounted_ac][:32]
    mounted_set = set(mount_paths)
    effective_code_paths = [p for p in mounted_code if p in mounted_set]
    effective_ac_paths = [p for p in mounted_ac if p in mounted_set]

    if requested_code and not effective_code_paths:
        raise ValueError(
            "SPL_EMPTY_WORKLOAD: code_paths were explicitly specified, but 0 target code files "
            "ended up in the mounted SPL workspace."
        )

    has_py_code = any(p.lower().endswith(".py") for p in effective_code_paths)
    py_prefix = "PYTHONPATH=/opt/prism-pkg " if lock_path is not None else ""

    if spl_cmd:
        guest_cmd = spl_cmd
    elif effective_ac_paths and lock_path is not None:
        checks = " && ".join(
            f"{py_prefix}python3 -m prism ac check {shlex.quote('/workspace/repo/' + p)}"
            for p in effective_ac_paths[:8]
        )
        matrices = " && ".join(
            f"{py_prefix}python3 -m prism ac matrix {shlex.quote('/workspace/repo/' + p)}"
            for p in effective_ac_paths[:4]
        )
        guest_cmd = f"{checks} && {matrices}"
        if has_py_code:
            guest_cmd = f"{guest_cmd} && {_build_ro_python_compile_cmd(require_py_files=True)}"
    elif has_py_code:
        # Read-only / Landlock-safe stdlib in-memory compile check (never writes __pycache__ on RO mount)
        ro_py_cmd = _build_ro_python_compile_cmd(require_py_files=True)
        guest_cmd = (
            f"{ro_py_cmd} && {py_prefix}python3 -m prism xray /workspace/repo --json"
            if lock_path is not None
            else ro_py_cmd
        )
    elif effective_ac_paths:
        checks = " && ".join(
            f"{py_prefix}python3 -m prism ac check {shlex.quote('/workspace/repo/' + p)}"
            for p in effective_ac_paths[:8]
        )
        matrices = " && ".join(
            f"{py_prefix}python3 -m prism ac matrix {shlex.quote('/workspace/repo/' + p)}"
            for p in effective_ac_paths[:4]
        )
        guest_cmd = f"{checks} && {matrices}"
    else:
        guest_cmd = f"{py_prefix}python3 -m prism xray /workspace/repo --json"

    if spl_mode == "dispatch":
        argv = [
            sys.executable,
            host_display,
            "dispatch",
            "--workers",
            str(max(1, workers)),
            "--backend",
            spl_backend,
            "--runner",
            runner,
            "--prompt",
            prompt or f"Prism {mode} git-tree AC burn-down verification",
        ]
        if mount_paths:
            argv.extend(["--paths", *mount_paths])
        if execute_tagteam:
            argv.append("--exec")
        if with_audit:
            argv.append("--with-audit")
    else:
        argv = [
            sys.executable,
            host_display,
            "run-job",
            "--flavor",
            spl_flavor,
            "--backend",
            spl_backend,
            "--root",
            str(repo_dir),
        ]
        if lock_path is not None:
            argv.extend(["--pkg-lock", str(lock_path)])
        if mount_paths:
            argv.extend(["--paths", *mount_paths])
        argv.extend(["--cmd", guest_cmd])

    verify_argv = [sys.executable, host_display, "verify-ledger"]
    return {
        "mode": spl_mode,
        "flavor": spl_flavor,
        "backend": spl_backend,
        "spl_host": str(host_path) if host_path is not None else None,
        "spl_host_exists": bool(host_path is not None and host_path.is_file()),
        "pkg_lock": str(lock_path) if lock_path is not None else None,
        "mount_paths": mount_paths,
        "mounted_code_paths": effective_code_paths,
        "mounted_ac_paths": effective_ac_paths,
        "requested_code_count": len(requested_code),
        "guest_cmd": guest_cmd,
        "argv": argv,
        "verify_ledger_argv": verify_argv,
        "command_preview": " ".join(shlex.quote(a) for a in argv),
        "verify_ledger_preview": " ".join(shlex.quote(a) for a in verify_argv),
        "status": "PLANNED_DRY_RUN",
    }


def run_spl_gate(spl_spec: dict[str, Any], *, timeout: int = 180) -> dict[str, Any]:
    """Execute the planned SPL command + `verify-ledger`, failing closed on any non-zero exit or empty workload."""
    if int(spl_spec.get("requested_code_count") or 0) > 0 and not (spl_spec.get("mounted_code_paths") or []):
        out_empty = dict(spl_spec)
        out_empty["wall_s"] = 0.0
        out_empty["exit_code"] = 2
        out_empty["stdout_tail"] = ""
        out_empty["stderr_tail"] = "SPL_EMPTY_WORKLOAD: code_paths requested but 0 target code files mounted."
        out_empty["status"] = "SPL_EMPTY_WORKLOAD"
        out_empty["ok"] = False
        return out_empty

    host = spl_spec.get("spl_host")
    if not host or not Path(host).is_file():
        raise FileNotFoundError(
            f"SPL host script not found ({host!r}); pass --spl-host /path/to/spl_host_v2.py or set SPL_HOST."
        )
    t0 = time.perf_counter()
    proc = subprocess.run(spl_spec["argv"], capture_output=True, text=True, timeout=timeout, errors="replace")
    wall = round(time.perf_counter() - t0, 2)
    out = dict(spl_spec)
    out["wall_s"] = wall
    out["exit_code"] = proc.returncode
    out["stdout_tail"] = "\n".join(proc.stdout.splitlines()[-25:])
    out["stderr_tail"] = "\n".join(proc.stderr.splitlines()[-15:])
    if _is_empty_spl_workload_output(proc.stdout, proc.stderr):
        out["status"] = "SPL_EMPTY_WORKLOAD"
        out["ok"] = False
        return out
    if proc.returncode != 0:
        out["status"] = "SECURITY_BLOCK" if proc.returncode == 1 else "WORKLOAD_FAIL"
        out["ok"] = False
        return out

    v_proc = subprocess.run(spl_spec["verify_ledger_argv"], capture_output=True, text=True, timeout=30, errors="replace")
    out["ledger_exit_code"] = v_proc.returncode
    out["ledger_stdout"] = v_proc.stdout.strip()[:1000]
    ledger_ok = False
    if v_proc.returncode == 0:
        try:
            parsed_l = json.loads(v_proc.stdout)
            ledger_ok = isinstance(parsed_l, dict) and bool(parsed_l.get("ok") is True)
        except Exception:
            ledger_ok = False
    out["ledger_ok"] = ledger_ok
    out["ok"] = ledger_ok
    out["status"] = "PASS" if ledger_ok else "LEDGER_VERIFY_FAIL"
    return out


# ---------------------------------------------------------------------------
# TarSlip-Safe Snapshot Materialization
# ---------------------------------------------------------------------------


def _strip_curdir_prefix(name: str) -> str:
    """Strip only explicit leading `./` prefixes without stripping dotfiles (`.gitignore`) or `/`."""
    clean = name.replace("\\", "/")
    while clean.startswith("./"):
        clean = clean[2:]
    return clean


def extract_tar_bytes_safely(tar_bytes: bytes, out_root: str | Path) -> dict[str, Any]:
    """Extract raw tar bytes into `out_root` with strict TarSlip, symlink, device, deny-list, and size guards."""
    dest = Path(os.path.realpath(str(out_root)))
    dest.mkdir(parents=True, exist_ok=True)
    extracted_files = 0
    extracted_bytes = 0
    skipped: list[str] = []
    cap_hit = False

    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:") as tf:
        for member in tf.getmembers():
            raw_name = _strip_curdir_prefix(member.name)
            if (
                not raw_name
                or "\x00" in raw_name
                or raw_name.startswith("/")
                or Path(raw_name).is_absolute()
                or (len(raw_name) >= 2 and raw_name[1] == ":" and raw_name[0].isalpha())
                or ".." in Path(raw_name).parts
            ):
                skipped.append(member.name)
                continue
            if member.issym() or member.islnk() or member.isdev() or member.isfifo():
                skipped.append(raw_name)
                continue
            if _matches_deny_list(raw_name):
                skipped.append(raw_name)
                continue
            target = (dest / raw_name).resolve()
            try:
                if os.path.commonpath([str(target), str(dest)]) != str(dest):
                    skipped.append(raw_name)
                    continue
            except ValueError:
                skipped.append(raw_name)
                continue
            if member.isdir():
                if extracted_files >= _MAX_ARCHIVE_FILES:
                    cap_hit = True
                    skipped.append(raw_name)
                    continue
                target.mkdir(parents=True, exist_ok=True)
                extracted_files += 1
                continue
            if target == dest:
                skipped.append(member.name)
                continue
            if not member.isfile():
                skipped.append(raw_name)
                continue
            if (
                member.size < 0
                or member.size > _MAX_ARCHIVE_FILE_BYTES
                or extracted_bytes + member.size > _MAX_ARCHIVE_TOTAL_BYTES
                or extracted_files >= _MAX_ARCHIVE_FILES
            ):
                if extracted_bytes + max(0, member.size) > _MAX_ARCHIVE_TOTAL_BYTES or extracted_files >= _MAX_ARCHIVE_FILES:
                    cap_hit = True
                skipped.append(raw_name)
                continue
            f_obj = tf.extractfile(member)
            if f_obj is None:
                continue
            with f_obj:
                data = f_obj.read(min(member.size, _MAX_ARCHIVE_FILE_BYTES) + 1)
            if len(data) > _MAX_ARCHIVE_FILE_BYTES or extracted_bytes + len(data) > _MAX_ARCHIVE_TOTAL_BYTES:
                if extracted_bytes + len(data) > _MAX_ARCHIVE_TOTAL_BYTES:
                    cap_hit = True
                skipped.append(raw_name)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            extracted_files += 1
            extracted_bytes += len(data)

    return {
        "ok": True,
        "dest": str(dest),
        "files": extracted_files,
        "bytes": extracted_bytes,
        "skipped": skipped,
        "truncated": cap_hit,
    }


def _norm_platform_path(path: Path) -> str:
    norm = os.path.normcase(str(path))
    if sys.platform == "darwin":
        norm = unicodedata.normalize("NFC", norm).casefold()
    return norm


def _paths_overlap_or_enclose(src_root: Path, out_root: Path) -> bool:
    """Case- and APFS/Windows-aware check: True if `out_root` equals or is an ancestor of `src_root`."""
    try:
        if out_root.exists() and src_root.exists() and os.path.samefile(src_root, out_root):
            return True
    except OSError:
        pass
    if out_root.exists():
        for anc in src_root.parents:
            try:
                if os.path.samefile(anc, out_root):
                    return True
            except OSError:
                continue
    norm_src = _norm_platform_path(src_root)
    norm_out = _norm_platform_path(out_root)
    try:
        return os.path.commonpath([norm_src, norm_out]) == norm_out
    except ValueError:
        return False


def _same_dir_case_safe(a: Path, b: Path) -> bool:
    try:
        if a.exists() and b.exists() and os.path.samefile(a, b):
            return True
    except OSError:
        pass
    return _norm_platform_path(a) == _norm_platform_path(b)


def _validate_safe_path_token(raw: str, label: str) -> str:
    tok = str(raw or "").strip()
    if not tok or not re.fullmatch(r"[A-Za-z0-9._-]+", tok) or tok in (".", "..") or ".." in tok:
        raise SecurityError(f"Unsafe {label} path token rejected: {raw!r}")
    return tok


def _validate_snapshot_paths(paths: Sequence[str] | None) -> list[str]:
    if not paths:
        return []
    cleaned: list[str] = []
    for raw in paths:
        rel = _strip_curdir_prefix(str(raw or "").strip()).rstrip("/")
        if (
            not rel
            or rel.startswith("-")
            or rel.startswith("/")
            or "\x00" in rel
            or any(ord(c) < 32 for c in rel)
            or Path(rel).is_absolute()
            or (len(rel) >= 2 and rel[1] == ":" and rel[0].isalpha())
            or ".." in Path(rel).parts
            or _matches_deny_list(rel)
        ):
            raise SecurityError(f"Unsafe snapshot path rejected: {raw!r}")
        if rel not in cleaned:
            cleaned.append(rel)
    return cleaned


def materialize_git_snapshot(
    repo_dir: str | Path,
    rev: str,
    dest_dir: str | Path,
    *,
    overwrite: bool = False,
    paths: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Safely export a git revision (or WORKTREE) into an isolated staging directory (TarSlip-proof).

    Optional `paths` scopes export to specific relative files/directories so large repositories
    (>4k files) materialize cleanly without hitting archive file caps.
    """
    src_root = Path(os.path.realpath(str(repo_dir)))
    out_root = Path(os.path.realpath(str(dest_dir)))
    clean_paths = _validate_snapshot_paths(paths)
    if out_root == out_root.parent:
        raise SecurityError(f"Refusing to materialize snapshot at filesystem root: {out_root}")
    if _paths_overlap_or_enclose(src_root, out_root):
        raise SecurityError(f"Refusing to materialize snapshot onto or above source repo: {out_root}")

    # Validate git revision BEFORE wiping any existing dest_dir!
    resolved_sha = ""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_LFS_SKIP_SMUDGE="1")
    if rev != "WORKTREE":
        raw_rev = str(rev or "").strip()
        if not raw_rev or raw_rev.startswith("-") or ".." in raw_rev or any(c.isspace() or ord(c) < 32 for c in raw_rev):
            raise SecurityError(f"Unsafe git revision rejected (possible option injection): {rev!r}")
        resolve_proc = subprocess.run(
            ["git", "-C", str(src_root), "rev-parse", "--verify", f"{raw_rev}^{{commit}}"],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
        )
        resolved_sha = resolve_proc.stdout.strip()
        if (
            resolve_proc.returncode != 0
            or not (40 <= len(resolved_sha) <= 64 and all(c in "0123456789abcdefABCDEF" for c in resolved_sha))
        ):
            raise ValueError(f"Cannot resolve git revision {rev!r}: {resolve_proc.stderr.strip()}")

    if out_root.exists():
        if not overwrite:
            raise ValueError(f"Snapshot directory already exists: {out_root}")
        shutil.rmtree(out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    if rev == "WORKTREE":
        import stat as _stat

        extracted_files = 0
        extracted_bytes = 0
        skipped: list[str] = []
        cap_hit = False
        skip_dirs = {
            ".git",
            ".venv",
            "venv",
            "node_modules",
            "__pycache__",
            ".prism_hub",
            ".prism_tag_team",
            ".prism_swarm",
        }
        for dp, dns, fns in os.walk(src_root):
            dns[:] = sorted(
                d for d in dns
                if d not in skip_dirs
                and not d.startswith(".")
                and not _same_dir_case_safe(Path(os.path.realpath(str(Path(dp) / d))), out_root)
            )
            for fn in sorted(fns):
                fp = Path(dp) / fn
                try:
                    st = os.lstat(fp)
                except OSError:
                    continue
                if _stat.S_ISLNK(st.st_mode) or not _stat.S_ISREG(st.st_mode):
                    skipped.append(fn)
                    continue
                rel = fp.relative_to(src_root).as_posix()
                if clean_paths and not any(rel == p or rel.startswith(p + "/") for p in clean_paths):
                    continue
                if _matches_deny_list(rel):
                    skipped.append(rel)
                    continue
                sz = st.st_size
                if (
                    sz > _MAX_ARCHIVE_FILE_BYTES
                    or extracted_bytes + sz > _MAX_ARCHIVE_TOTAL_BYTES
                    or extracted_files >= _MAX_ARCHIVE_FILES
                ):
                    if extracted_bytes + sz > _MAX_ARCHIVE_TOTAL_BYTES or extracted_files >= _MAX_ARCHIVE_FILES:
                        cap_hit = True
                    skipped.append(rel)
                    continue
                target = (out_root / rel).resolve()
                try:
                    if os.path.commonpath([str(target), str(out_root)]) != str(out_root):
                        skipped.append(rel)
                        continue
                except ValueError:
                    skipped.append(rel)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(fp, target)
                extracted_files += 1
                extracted_bytes += sz
        return {
            "ok": True,
            "rev": rev,
            "dest": str(out_root),
            "files": extracted_files,
            "bytes": extracted_bytes,
            "skipped": skipped,
            "truncated": cap_hit,
        }

    archive_argv = ["git", "-C", str(src_root), "archive", "--format=tar", resolved_sha]
    if clean_paths:
        archive_argv.extend(["--", *clean_paths])
    proc = subprocess.run(
        archive_argv,
        capture_output=True,
        env=env,
        timeout=60,
    )
    if proc.returncode != 0:
        raise ValueError(f"git archive failed for {rev!r}: {proc.stderr.decode('utf-8', errors='replace').strip()}")

    res = extract_tar_bytes_safely(proc.stdout, out_root)
    return {"rev": rev, **res}


# ---------------------------------------------------------------------------
# Per-Agent SPL Pool (1 Dedicated SPL MicroVM per Agent Slot)
# ---------------------------------------------------------------------------


def build_per_agent_spl_specs(
    repo_dir: str | Path,
    slots: Sequence[Mapping[str, Any]],
    *,
    spl_host: str | Path | None = None,
    spl_flavor: str = "python-dev",
    spl_backend: str = "auto",
    pkg_lock: str | Path | None = None,
    spl_cmd: str | None = None,
    state_dir: str | Path | None = None,
    materialize_snapshots: bool = False,
    in_vm_agent: bool = False,
    provider_models: Mapping[str, str] | None = None,
    extra_copy_dirs: Mapping[str, str | Path] | None = None,
) -> dict[str, Any]:
    """Build **1 dedicated SPL microVM `run-job` spec per agent slot** (with optional in-VM agent + virtio-serial bridge)."""
    root = Path(repo_dir).expanduser().resolve()
    base_state = (
        Path(state_dir).expanduser().resolve()
        if state_dir is not None
        else (root / ".prism_hub" / "helix_spl_runs" / f"run_{int(time.time())}").resolve()
    )

    partner_to_provider = {"claude": "anthropic", "codex": "openai", "gemini": "gemini", "agy": "gemini"}
    default_models = {
        "anthropic": os.environ.get("PRISM_ANTHROPIC_MODEL", "anthropic-default"),
        "openai": os.environ.get("PRISM_OPENAI_MODEL", "gpt-6.3-astra"),
        "gemini": os.environ.get("PRISM_GEMINI_MODEL", "gemini-2.5-pro"),
    }
    if provider_models:
        for k, v in provider_models.items():
            if v:
                default_models[k] = v

    materialized_revs: dict[str, str] = {}
    per_agent_specs: list[dict[str, Any]] = []

    for slot in slots:
        sid = _validate_safe_path_token(str(slot["slot_id"]), "slot_id")
        role = _validate_safe_path_token(str(slot.get("snapshot_role") or "after"), "snapshot_role")
        rev = str(slot.get("rev") or "WORKTREE")
        short_sha = _validate_safe_path_token(str(slot.get("short_sha") or "WORKTREE"), "short_sha")
        slot_ac = list(slot.get("ac_paths") or [])
        slot_files = list(slot.get("vbap_files") or [])

        # Per-slot isolation when in_vm_agent or extra_copy_dirs is active so briefs never bleed across sibling slots
        snap_key = f"{sid}_{role}_{short_sha}" if (in_vm_agent or extra_copy_dirs) else f"{role}_{short_sha}"
        snap_base = (base_state / "snapshots").resolve()
        snap_dir = (snap_base / snap_key).resolve()
        if os.path.commonpath([str(snap_dir), str(snap_base)]) != str(snap_base):
            raise SecurityError(f"Snapshot directory escapes staging root: {snap_dir}")
        if materialize_snapshots:
            if snap_key not in materialized_revs:
                materialize_git_snapshot(root, rev, snap_dir, overwrite=True)
                materialized_revs[snap_key] = str(snap_dir)
            slot_root = Path(materialized_revs[snap_key])
        elif rev == "WORKTREE" and not in_vm_agent and not extra_copy_dirs:
            slot_root = root
        else:
            slot_root = snap_dir

        extra_mounted: list[str] = []
        if extra_copy_dirs and materialize_snapshots and slot_root.is_dir():
            real_slot_root = Path(os.path.realpath(str(slot_root)))
            extra_files = 0
            extra_bytes = 0
            for dst_rel, src_dir_raw in extra_copy_dirs.items():
                clean_dst = _normalize_mount_relpath(str(dst_rel))
                if not clean_dst or _path_or_component_denied(clean_dst):
                    continue
                raw_src = Path(src_dir_raw).expanduser()
                try:
                    src_st = os.lstat(raw_src)
                except OSError:
                    continue
                if stat.S_ISLNK(src_st.st_mode) or not stat.S_ISDIR(src_st.st_mode):
                    continue
                src_d = Path(os.path.realpath(str(raw_src)))
                walk_d = real_slot_root
                dst_component_unsafe = False
                for part in Path(clean_dst).parts:
                    walk_d = walk_d / part
                    try:
                        wst = os.lstat(walk_d)
                    except FileNotFoundError:
                        break
                    except OSError:
                        dst_component_unsafe = True
                        break
                    if stat.S_ISLNK(wst.st_mode) or not stat.S_ISDIR(wst.st_mode):
                        dst_component_unsafe = True
                        break
                if dst_component_unsafe:
                    continue
                target_d = Path(os.path.realpath(str(real_slot_root / clean_dst)))
                if _same_dir_case_safe(target_d, real_slot_root) or not _paths_overlap_or_enclose(target_d, real_slot_root):
                    continue
                try:
                    resolved_dst_rel = target_d.relative_to(real_slot_root).as_posix()
                except ValueError:
                    continue
                if _path_or_component_denied(resolved_dst_rel):
                    continue
                for fp in sorted(src_d.iterdir()):
                    try:
                        st = os.lstat(fp)
                    except OSError:
                        continue
                    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
                        continue
                    rel_dst = f"{clean_dst}/{fp.name}"
                    if (
                        _path_or_component_denied(rel_dst)
                        or _path_or_component_denied(f"{src_d.name}/{fp.name}")
                        or _matches_deny_list(str(fp))
                    ):
                        continue
                    raw_dst = target_d / fp.name
                    try:
                        dst_lstat = os.lstat(raw_dst)
                    except FileNotFoundError:
                        dst_lstat = None
                    except OSError:
                        continue
                    if dst_lstat is not None and (stat.S_ISLNK(dst_lstat.st_mode) or not stat.S_ISREG(dst_lstat.st_mode)):
                        continue
                    dst_file = Path(os.path.realpath(str(raw_dst)))
                    if (
                        not _same_dir_case_safe(dst_file, raw_dst)
                        or not _same_dir_case_safe(dst_file.parent, target_d)
                        or not _paths_overlap_or_enclose(dst_file, real_slot_root)
                    ):
                        continue
                    if extra_files >= _MAX_EXTRA_COPY_FILES:
                        raise SecurityError(
                            f"extra_copy_dirs exceeds max file limit ({_MAX_EXTRA_COPY_FILES})."
                        )
                    if st.st_size > _MAX_EXTRA_COPY_FILE_BYTES:
                        raise SecurityError(
                            f"extra_copy_dirs file {rel_dst!r} exceeds per-file limit ({_MAX_EXTRA_COPY_FILE_BYTES} bytes)."
                        )
                    if extra_bytes + st.st_size > _MAX_EXTRA_COPY_TOTAL_BYTES:
                        raise SecurityError(
                            f"extra_copy_dirs exceeds total byte limit ({_MAX_EXTRA_COPY_TOTAL_BYTES} bytes)."
                        )
                    rem_cap = min(_MAX_EXTRA_COPY_FILE_BYTES, _MAX_EXTRA_COPY_TOTAL_BYTES - extra_bytes)
                    data = _read_regular_file_bounded(fp, rem_cap)
                    if data is None:
                        continue
                    if len(data) > _MAX_EXTRA_COPY_FILE_BYTES:
                        raise SecurityError(
                            f"extra_copy_dirs file {rel_dst!r} exceeds per-file limit ({_MAX_EXTRA_COPY_FILE_BYTES} bytes)."
                        )
                    if extra_bytes + len(data) > _MAX_EXTRA_COPY_TOTAL_BYTES:
                        raise SecurityError(
                            f"extra_copy_dirs exceeds total byte limit ({_MAX_EXTRA_COPY_TOTAL_BYTES} bytes)."
                        )
                    target_d.mkdir(parents=True, exist_ok=True)
                    if not _write_regular_file_nofollow(raw_dst, data):
                        continue
                    extra_files += 1
                    extra_bytes += len(data)
                    extra_mounted.append(rel_dst)

        provider = partner_to_provider.get(str(slot.get("partner", "claude")), "anthropic")
        model_id = str(slot.get("model_id") or default_models.get(provider, "openai-default"))
        dummy_token = f"{DUMMY_KEY_PREFIX}{sid}_{secrets.token_hex(12)}"
        virtio_sock = base_state / "sockets" / f"{sid}_secret_proxy.sock"
        brief_rel = f".helix_brief_{sid}.md"

        if in_vm_agent:
            py_pfx = "PYTHONPATH=/opt/prism-pkg " if pkg_lock is not None else ""
            guest_cmd = (
                f"SPL_UNIT_DUMMY_KEY={shlex.quote(dummy_token)} "
                f"{py_pfx}python3 -m prism.spl_agent "
                f"--provider {shlex.quote(provider)} "
                f"--model {shlex.quote(model_id)} "
                f"--slot-id {shlex.quote(sid)} "
                f"--repo /workspace/repo --out /workspace/out "
                f"--brief-file {shlex.quote('/workspace/repo/' + brief_rel)} "
                f"--proxy-dev /dev/vport0p1 --compact-json"
            )
            if materialize_snapshots and slot_root.is_dir():
                (slot_root / brief_rel).write_text(str(slot.get("brief") or ""), encoding="utf-8")
            mount_code = [*slot_files, *extra_mounted, brief_rel]
        else:
            guest_cmd = spl_cmd
            mount_code = [*slot_files, *extra_mounted]

        spec = build_spl_helix_spec(
            slot_root,
            ac_paths=slot_ac,
            code_paths=mount_code,
            mode=f"spl-unit-{sid}",
            spl_host=spl_host,
            spl_mode="run-job",
            spl_flavor=spl_flavor,
            spl_backend=spl_backend,
            pkg_lock=pkg_lock,
            spl_cmd=guest_cmd,
            workers=1,
            runner=str(slot.get("partner", "claude")),
            prompt=str(slot.get("brief") or ""),
        )
        per_agent_specs.append(
            {
                "slot": int(slot["slot"]),
                "slot_id": sid,
                "unit_id": int(slot["slot"]) + 1,
                "partner": str(slot["partner"]),
                "provider": provider,
                "model": model_id,
                "snapshot_role": role,
                "rev": rev,
                "short_sha": short_sha,
                "azimuth_deg": slot.get("azimuth_deg"),
                "hindsight_blind": bool(slot.get("hindsight_blind", False)),
                "snapshot_root": str(slot_root),
                "materialized": bool(materialize_snapshots and slot_root.is_dir()),
                "in_vm_agent": bool(in_vm_agent),
                "brief_staged": bool(in_vm_agent and materialize_snapshots and (slot_root / brief_rel).is_file()),
                "virtio_proxy": {
                    "port_name": VIRTIO_PORT_NAME,
                    "host_socket": str(virtio_sock),
                    "dummy_token_prefix": DUMMY_KEY_PREFIX,
                    "qemu_args": build_virtio_qemu_args(virtio_sock),
                },
                "spl": spec,
            }
        )

    return {
        "mode": "per_agent_spl_pool",
        "agent_spl_count": len(per_agent_specs),
        "state_dir": str(base_state),
        "materialized_snapshots": materialized_revs,
        "in_vm_agent": bool(in_vm_agent),
        "status": "PLANNED_DRY_RUN",
        "ok": True,
        "units": per_agent_specs,
    }


def run_per_agent_spl_pool(
    pool_spec: Mapping[str, Any],
    *,
    cpu_slots: int = 10,
    timeout: int = 180,
) -> dict[str, Any]:
    """Execute 1 isolated SPL instance per agent in parallel, then verify the host forensic ledger."""
    units = list(pool_spec.get("units") or [])
    if not units:
        return {**pool_spec, "ok": False, "status": "EMPTY_POOL", "units": []}

    host = units[0]["spl"].get("spl_host")
    if not host or not Path(host).is_file():
        raise FileNotFoundError(
            f"SPL host script not found ({host!r}); pass --spl-host /path/to/spl_host_v2.py or set SPL_HOST."
        )

    def _run_unit(u: Mapping[str, Any]) -> dict[str, Any]:
        spec = u["spl"]
        t0 = time.perf_counter()
        updated_spl = dict(spec)
        if int(spec.get("requested_code_count") or 0) > 0 and not (spec.get("mounted_code_paths") or []):
            updated_spl["wall_s"] = 0.0
            updated_spl["exit_code"] = 2
            updated_spl["stdout_tail"] = ""
            updated_spl["stderr_tail"] = "SPL_EMPTY_WORKLOAD: code_paths requested but 0 target code files mounted."
            updated_spl["status"] = "SPL_EMPTY_WORKLOAD"
            updated_spl["ok"] = False
            return {**u, "ok": False, "status": "SPL_EMPTY_WORKLOAD", "spl": updated_spl}
        try:
            proc = subprocess.run(spec["argv"], capture_output=True, text=True, timeout=timeout, errors="replace")
        except subprocess.TimeoutExpired as exc:
            updated_spl["wall_s"] = round(time.perf_counter() - t0, 2)
            updated_spl["exit_code"] = 124
            updated_spl["stdout_tail"] = ""
            updated_spl["stderr_tail"] = f"TimeoutExpired after {timeout}s: {exc}"
            updated_spl["status"] = "TIMEOUT"
            updated_spl["ok"] = False
            return {**u, "ok": False, "status": "TIMEOUT", "spl": updated_spl}
        wall = round(time.perf_counter() - t0, 2)
        updated_spl["wall_s"] = wall
        updated_spl["exit_code"] = proc.returncode
        updated_spl["stdout_tail"] = "\n".join(proc.stdout.splitlines()[-20:])
        updated_spl["stderr_tail"] = "\n".join(proc.stderr.splitlines()[-12:])
        verdict_line = next((ln for ln in reversed(proc.stdout.splitlines()) if ln.startswith("PRISM_SPL_VERDICT_JSON:")), None)
        if verdict_line:
            updated_spl["verdict_marker"] = verdict_line
        if _is_empty_spl_workload_output(proc.stdout, proc.stderr):
            updated_spl["status"] = "SPL_EMPTY_WORKLOAD"
            updated_spl["ok"] = False
        elif proc.returncode == 0:
            updated_spl["status"] = "PASS"
            updated_spl["ok"] = True
        else:
            updated_spl["status"] = "SECURITY_BLOCK" if proc.returncode == 1 else "WORKLOAD_FAIL"
            updated_spl["ok"] = False
        return {**u, "ok": updated_spl["ok"], "status": updated_spl["status"], "spl": updated_spl}

    max_par = max(1, min(int(cpu_slots), len(units)))
    t_pool = time.perf_counter()
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max_par) as pool:
        futs = [pool.submit(_run_unit, u) for u in units]
        for fut in as_completed(futs):
            results.append(fut.result())
    results.sort(key=lambda r: int(r["slot"]))
    pool_wall = round(time.perf_counter() - t_pool, 2)

    all_units_ok = all(r["ok"] for r in results)
    verify_argv = units[0]["spl"]["verify_ledger_argv"]
    v_proc = subprocess.run(verify_argv, capture_output=True, text=True, timeout=30, errors="replace")
    ledger_ok = False
    if v_proc.returncode == 0:
        try:
            parsed_l = json.loads(v_proc.stdout)
            ledger_ok = isinstance(parsed_l, dict) and bool(parsed_l.get("ok") is True)
        except Exception:
            ledger_ok = False

    overall_ok = all_units_ok and ledger_ok
    failed_slots = [r["slot_id"] for r in results if not r["ok"]]
    return {
        **pool_spec,
        "ok": overall_ok,
        "status": "PASS" if overall_ok else ("LEDGER_VERIFY_FAIL" if all_units_ok else "UNIT_SPL_BLOCKED"),
        "pool_wall_s": pool_wall,
        "cpu_slots_used": max_par,
        "ledger_ok": ledger_ok,
        "failed_slots": failed_slots,
        "units": results,
    }


# ---------------------------------------------------------------------------
# Cross-Strand Mechanical Verdict Reconciler + ±1° Collapse Trim
# ---------------------------------------------------------------------------


def _angular_sep_180(a_deg: float, b_deg: float) -> float:
    diff = abs((a_deg - b_deg) % 360.0)
    return min(diff, 360.0 - diff)


_SPECTRAL_LENS_ORDER: tuple[str, ...] = ("science", "craft", "law", "art")
_SPECTRAL_LENS_COLOR: dict[str, str] = {
    "science": "Blue",
    "craft": "Amber",
    "law": "Violet",
    "art": "Magenta",
}


def compute_spectral_spread(
    flavor_distributions: Sequence[Mapping[str, float]],
    *,
    blind_spot_threshold: float = 0.14,
) -> dict[str, Any]:
    """Compute Fisher-Rao spectral spread and underrepresented flavor blind spots across DHSPL slots."""
    valid = [d for d in flavor_distributions if isinstance(d, Mapping) and any(float(d.get(k, 0.0)) > 0 for k in _SPECTRAL_LENS_ORDER)]
    if not valid:
        return {
            "count": 0,
            "verdict": "UNMEASURED",
            "dominant_colors": [],
            "mean_lens_dfr": 0.0,
            "pool_mix": {},
            "blind_spots": [],
            "spectral_echo_chamber": False,
        }

    vecs = [[max(1e-6, float(d.get(k, 0.0))) for k in _SPECTRAL_LENS_ORDER] for d in valid]
    doms = sorted({
        f"{_SPECTRAL_LENS_COLOR[k]}:{k}"
        for d in valid
        for k in [max(_SPECTRAL_LENS_ORDER, key=lambda x: float(d.get(x, 0.0)))]
    })
    dists: list[float] = []
    for i in range(len(vecs)):
        for j in range(i + 1, len(vecs)):
            dists.append(compute_fisher_rao_distance(vecs[i], vecs[j]).normalized_distance)
    mean_dfr = sum(dists) / len(dists) if dists else 0.0
    pool_mix = {
        k: round(sum(float(d.get(k, 0.0)) for d in valid) / len(valid), 3)
        for k in _SPECTRAL_LENS_ORDER
    }
    blind_spots = [k for k in _SPECTRAL_LENS_ORDER if pool_mix[k] < blind_spot_threshold]

    if len(doms) >= 3 or (len(doms) >= 2 and mean_dfr >= 0.16 and len(blind_spots) <= 1):
        verdict = "FULL_SPECTRUM"
    elif len(doms) >= 2 or mean_dfr >= 0.08:
        verdict = "PARTIAL_SPECTRUM"
    else:
        verdict = "ECHO_CHAMBER"

    return {
        "count": len(valid),
        "verdict": verdict,
        "dominant_colors": doms,
        "mean_lens_dfr": round(mean_dfr, 4),
        "pool_mix": pool_mix,
        "blind_spots": blind_spots,
        "spectral_echo_chamber": verdict == "ECHO_CHAMBER",
    }


def reconcile_helix_verdicts(
    slot_verdicts: Sequence[Mapping[str, Any]],
    *,
    expected_spacing_deg: float = 90.0,
) -> dict[str, Any]:
    """Mechanically reconcile verdicts across 2 or 4 Helix slots and emit a <=55-token escalation card on divergence."""
    verdicts = [str(v.get("verdict") or "UNSPECIFIED").strip().upper() for v in slot_verdicts]
    goalposts = [str(v.get("goalpost_integrity") or "UNSPECIFIED").strip().upper() for v in slot_verdicts]
    motions = [str(v.get("motion") or "UNSPECIFIED").strip().upper() for v in slot_verdicts]
    before_slots = [v for v in slot_verdicts if str(v.get("snapshot_role") or "").strip().lower() == "before"]
    after_slots = [v for v in slot_verdicts if str(v.get("snapshot_role") or "").strip().lower() == "after"]

    has_drift = ("DRIFT" in goalposts) or ("AC_GOALPOST_SHIFT" in motions)
    has_unverified_goalpost = any(g != "INTACT" for g in goalposts)
    has_fault = "FAULT" in verdicts
    has_unspecified = any(v in ("UNSPECIFIED", "UNVERIFIED") for v in verdicts)
    # Match before->after per partner when partner is recorded; preserve all verdicts per partner so duplicates never mask a FAULT
    if before_slots and after_slots and all(str(v.get("partner") or "").strip() for v in (*before_slots, *after_slots)):
        before_by_p: dict[str, list[str]] = {}
        for v in before_slots:
            before_by_p.setdefault(str(v["partner"]).strip().lower(), []).append(
                str(v.get("verdict") or "UNSPECIFIED").strip().upper()
            )
        after_by_p: dict[str, list[str]] = {}
        for v in after_slots:
            after_by_p.setdefault(str(v["partner"]).strip().lower(), []).append(
                str(v.get("verdict") or "UNSPECIFIED").strip().upper()
            )
        temporal_regression = any(
            bool(before_by_p.get(p))
            and all(bv == "HOLDS" for bv in before_by_p[p])
            and ("FAULT" in after_vs)
            for p, after_vs in after_by_p.items()
        )
    else:
        before_v = [str(v.get("verdict") or "UNSPECIFIED").strip().upper() for v in before_slots]
        after_v = [str(v.get("verdict") or "UNSPECIFIED").strip().upper() for v in after_slots]
        temporal_regression = bool(before_v) and all(v == "HOLDS" for v in before_v) and ("FAULT" in after_v)
    known_v = {v for v in verdicts if v not in ("UNSPECIFIED", "UNVERIFIED")}
    divergent = len(known_v) > 1

    # Check observed shot-angle collapse (if slots provide `observed_angle_deg`)
    angular_trim: list[dict[str, Any]] = []
    min_sep: float | None = None
    angled_slots = [
        (str(v.get("slot_id", f"S{i}")), float(v["observed_angle_deg"]))
        for i, v in enumerate(slot_verdicts)
        if v.get("observed_angle_deg") is not None
    ]
    if len(angled_slots) >= 2:
        threshold = max(5.0, 0.6 * float(expected_spacing_deg))
        for i in range(len(angled_slots)):
            for j in range(i + 1, len(angled_slots)):
                sid_i, ai = angled_slots[i]
                sid_j, aj = angled_slots[j]
                sep = round(_angular_sep_180(ai, aj), 2)
                if min_sep is None or sep < min_sep:
                    min_sep = sep
                if sep < threshold:
                    # Differential ±1° trim to push collapsing models apart
                    angular_trim.append({"pair": [sid_i, sid_j], "separation_deg": sep, "trim_deg": {sid_i: -1.0, sid_j: +1.0}})

    if has_drift:
        consensus = "GOALPOST_DRIFT_DETECTED"
    elif temporal_regression:
        consensus = "TEMPORAL_REGRESSION"
    elif divergent:
        consensus = "STRAND_DIVERGENCE"
    elif has_fault:
        consensus = "UNANIMOUS_FAULT"
    elif slot_verdicts and not has_unspecified and not has_unverified_goalpost and known_v == {"HOLDS"}:
        consensus = "UNANIMOUS_HOLDS"
    else:
        consensus = "INCOMPLETE"

    escalation_card: str | None = None
    if consensus in ("GOALPOST_DRIFT_DETECTED", "TEMPORAL_REGRESSION", "STRAND_DIVERGENCE", "UNANIMOUS_FAULT"):
        fault_ids = [
            str(v.get("slot_id", "?"))
            for v in slot_verdicts
            if str(v.get("verdict") or "").strip().upper() == "FAULT"
            or str(v.get("goalpost_integrity") or "").strip().upper() == "DRIFT"
            or str(v.get("motion") or "").strip().upper() == "AC_GOALPOST_SHIFT"
        ]
        pick = "Reject" if (has_drift or temporal_regression) else "Refine"
        slot_tag = ",".join(fault_ids[:4]) or "all"
        escalation_card = (
            f"Pick: {pick} — {consensus} ({slot_tag}); freeze merge until AC/code reconciled.\n"
            "Approve: override & keep commit\n"
            "Reject: revert/block commit\n"
            "Refine: add distinguishing AC case"
        )

    flavor_dists = [
        v["flavor_distribution"]
        for v in slot_verdicts
        if isinstance(v.get("flavor_distribution"), Mapping)
    ]
    spectral_spread = compute_spectral_spread(flavor_dists) if flavor_dists else None

    return {
        "consensus": consensus,
        "ok": consensus == "UNANIMOUS_HOLDS",
        "slot_count": len(slot_verdicts),
        "expected_spacing_deg": expected_spacing_deg,
        "min_observed_separation_deg": min_sep,
        "angular_collapse": bool(angular_trim),
        "angular_trim": angular_trim,
        "has_drift": has_drift,
        "temporal_regression": temporal_regression,
        "strand_divergence": divergent,
        "spectral_spread": spectral_spread,
        "escalation_card": escalation_card,
    }
