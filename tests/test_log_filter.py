"""Unit tests for prism.log_filter (Bash, pytest, compiler, diff log compression)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from prism.log_filter import compress_log, detect_log_kind

PRISM_ROOT = Path(__file__).resolve().parent.parent


def test_pytest_log_drops_dots_and_passes_keeps_failures_and_summary() -> None:
    dots = "\n".join(["." * 80 + f" [{i:3d}%]" for i in range(1, 51)])
    passed = "\n".join([f"tests/test_mod_{i}.py::test_case_{i} PASSED" for i in range(60)])
    raw = (
        "\x1b[32mcollecting ... collected 120 items\x1b[0m\n"
        f"{dots}\n"
        f"{passed}\n"
        "=========================== FAILURES ===========================\n"
        "_______________________ test_overflow __________________________\n"
        "    def test_overflow():\n"
        ">       assert clamp(1e308) == 0\n"
        "E       AssertionError: assert -9223372036854775808 == 0\n"
        "=================== short test summary info ====================\n"
        "FAILED tests/test_route.py::test_overflow - AssertionError\n"
        "1 failed, 119 passed in 3.42s\n"
    )
    res = compress_log(raw)
    assert res["ok"] is True
    assert res["kind"] == "pytest"
    assert res["compression_ratio"] >= 5.0
    assert res["savings_pct"] >= 80.0
    assert "AssertionError" in res["output"]
    assert "FAILED tests/test_route.py::test_overflow" in res["output"]
    assert "1 failed, 119 passed in 3.42s" in res["output"]
    assert "PASSED" not in res["output"]
    assert "\x1b[" not in res["output"]


def test_compiler_log_collapses_duplicate_warnings_keeps_errors_and_ubsan() -> None:
    warnings = "\n".join(["src/foo.cpp:12:5: warning: unused variable 'x' [-Wunused-variable]"] * 40)
    raw = (
        "clang++ -O3 -std=c++20 -fsanitize=address,undefined src/foo.cpp\n"
        f"{warnings}\n"
        "src/foo.cpp:88:12: error: cannot convert 'double' to 'int64_t'\n"
        "    return val;\n"
        "           ^~~\n"
        "runtime error: signed integer overflow: 9223372036854775807 + 1\n"
        "SUMMARY: UndefinedBehaviorSanitizer: undefined-behavior src/foo.cpp:88:12\n"
        "Traceback (most recent call last):\n"
        "  File 'a.py', line 1\n  File 'b.py', line 2\n  File 'c.py', line 3\n  File 'd.py', line 4\n"
        "PermissionError: [Errno 13] Permission denied: '/cache/x.lock'\n"
    )
    res = compress_log(raw)
    assert res["kind"] == "compiler"
    assert res["compression_ratio"] >= 2.0
    assert "error: cannot convert" in res["output"]
    assert "UndefinedBehaviorSanitizer" in res["output"]
    assert "PermissionError: [Errno 13]" in res["output"]
    assert "collapsed duplicate warning [x40]" in res["output"]


def test_diff_log_strips_unchanged_context_keeps_hunks_and_changes() -> None:
    ctx = "\n".join([f" unchanged_line_{i} = {i}" for i in range(80)])
    raw = (
        "diff --git a/gex/demo.py b/gex/demo.py\n"
        "--- a/gex/demo.py\n"
        "+++ b/gex/demo.py\n"
        "@@ -1,84 +1,84 @@\n"
        f"{ctx}\n"
        "-old_val = 1\n"
        "+new_val = 2\n"
    )
    assert detect_log_kind(raw) == "diff"
    res = compress_log(raw)
    assert res["kind"] == "diff"
    assert "-old_val = 1" in res["output"]
    assert "+new_val = 2" in res["output"]
    assert "unchanged_line_10" not in res["output"]


def test_bash_log_strips_cr_progress_and_clips_budget() -> None:
    lines = ["Uploading... 10%\rUploading... 50%\rUploading... 100%"]
    lines += [f"info line {i}: processing routine work item {i}" for i in range(400)]
    lines.append("ERROR: disk quota exceeded on worker 3")
    lines += [f"tail status line {i}" for i in range(10)]
    res = compress_log("\n".join(lines), max_tokens=200)
    assert res["kind"] == "bash"
    assert res["compressed_tokens"] <= 220
    assert "ERROR: disk quota exceeded" in res["output"]
    assert "Uploading... 100%" in res["output"]
    assert "Uploading... 10%" not in res["output"]


def _failing_run(names: list[str], *, printed_after: int = 0) -> str:
    """A pytest log: a long traceback per failing test, the summary, then warnings printed after it."""
    out = ["=========================== FAILURES ==========================="]
    for name in names:
        out += [f"___________________ {name} ___________________"]
        out += [f"    step_{i} = prepare(order, {i})" for i in range(30)]
        out += [f"E       AssertionError: {name} broke"]
    out += ["=================== short test summary info ===================="]
    out += [f"FAILED tests/test_pay.py::{name} - AssertionError: {name} broke" for name in names]
    out += [f"================== {len(names)} failed, 15 passed in 4.44s =================="]
    out += [f"cleanup.py:103: UserWarning: could not remove scratch folder {i}" for i in range(printed_after)]
    return "\n".join(out)


def test_clipped_pytest_log_names_every_failure_and_keeps_the_count() -> None:
    names = [f"test_case_{i}" for i in range(5)]
    res = compress_log(_failing_run(names, printed_after=60))
    assert res["clipped"] is True
    assert res["compressed_tokens"] <= 1200
    for name in names:
        assert f"FAILED tests/test_pay.py::{name} " in res["output"]
    assert "5 failed, 15 passed in 4.44s" in res["output"]
    assert "of them failures" not in res["output"]


def test_clip_marker_counts_the_failures_that_did_not_fit() -> None:
    names = [f"test_case_{i:03d}" for i in range(300)]
    res = compress_log(_failing_run(names, printed_after=60), max_tokens=600)
    shown = sum(f"::{name} " in res["output"] for name in names)
    assert res["compressed_tokens"] <= 600
    assert 0 < shown < 300
    assert f", {300 - shown} of them failures, to fit 600 tok budget]" in res["output"]
    assert "300 failed, 15 passed in 4.44s" in res["output"]


def test_clipped_compiler_log_keeps_every_error_before_its_context() -> None:
    context = [f"    candidate {c}: {'route_segment_t, ' * 6}" for c in "abc"]
    errors = [f"src/route.cpp:{i}:5: error: no member named 'm{i}' in 'Route'" for i in range(1, 26)]
    res = compress_log("\n".join(ln for err in errors for ln in (err, *context)), kind="compiler")
    assert res["clipped"] is True
    assert res["compressed_tokens"] <= 1200
    assert [err for err in errors if err not in res["output"]] == []


def test_clip_respects_minimum_64_token_budget_across_kinds() -> None:
    # 1. 300 pytest failures at minimum budget (64 tokens)
    names = [f"test_case_{i:03d}" for i in range(300)]
    res_py = compress_log(_failing_run(names, printed_after=60), max_tokens=64)
    assert res_py["clipped"] is True
    assert res_py["compressed_tokens"] <= 64
    assert "of them failures" in res_py["output"]

    # 2. Alternating failure / context lines (multiple non-adjacent gaps) + multi-byte UTF-8
    alt_lines = []
    for i in range(25):
        alt_lines.append(f"FAILED tests/test_u.py::test_{i} - 日本語エラー → {i}")
        alt_lines.append(f"    context line {i}: {'payload ' * 12}")
    res_alt = compress_log("\n".join(alt_lines), kind="bash", max_tokens=64)
    assert res_alt["clipped"] is True
    assert res_alt["compressed_tokens"] <= 64

    # 3. Compiler log exceeding 64-token budget counts omitted errors
    comp = "\n".join(f"src/mod_{i}.cpp:{i}:5: error: bad symbol s{i}" for i in range(30))
    res_comp = compress_log(comp, kind="compiler", max_tokens=64)
    assert res_comp["clipped"] is True
    assert res_comp["compressed_tokens"] <= 64
    assert "of them failures" in res_comp["output"]

    # 4. Diff log at 64-token budget stays within budget without failure-marker prose
    diff_lines = ["diff --git a/a.py b/a.py", "@@ -1,40 +1,40 @@"] + [f"+line_{i} = {'x' * 40}" for i in range(40)]
    res_diff = compress_log("\n".join(diff_lines), kind="diff", max_tokens=64)
    assert res_diff["clipped"] is True
    assert res_diff["compressed_tokens"] <= 64
    assert "of them failures" not in res_diff["output"]


def test_bash_log_preserves_go_fail_and_fatal_lines() -> None:
    lines = [f"info step {i}" for i in range(25)]
    lines.append("--- FAIL: TestCheckout (0.04s)")
    lines.append("FATAL: database connection refused")
    lines.append("ERROR: hook check ....Passed")
    lines += [f"cleanup step {i}" for i in range(30)]
    res = compress_log("\n".join(lines), kind="bash")
    assert "--- FAIL: TestCheckout (0.04s)" in res["output"]
    assert "FATAL: database connection refused" in res["output"]
    assert "ERROR: hook check ....Passed" in res["output"]


def test_long_compiler_path_preserves_error_diagnostic_when_truncated() -> None:
    long_path = "/workspace/" + "/".join(f"nested_dir_{i:02d}" for i in range(35)) + "/route.cpp"
    err = f"{long_path}:42:5: error: missing semicolon"
    filler = [f"    candidate {i}: {'route_segment_t, ' * 8}" for i in range(80)]
    res = compress_log("\n".join([err, *filler]), kind="compiler", max_tokens=200)
    assert res["clipped"] is True
    assert res["compressed_tokens"] <= 200
    assert "/route.cpp:42:5: error: missing semicolon" in res["output"]


def test_pytest_verbose_failed_lines_preserved_when_clipped() -> None:
    lines = ["=========================== FAILURES ==========================="]
    lines += [f"    preamble detail line {i}: {'p' * 80}" for i in range(40)]
    lines += [f"tests/test_pay.py::test_case_{i} FAILED [ 10%]" for i in range(5)]
    lines += [f"    trailing warning line {i}: {'v' * 80}" for i in range(40)]
    res = compress_log("\n".join(lines), kind="pytest", max_tokens=300)
    assert res["clipped"] is True
    assert res["compressed_tokens"] <= 300
    for i in range(5):
        assert f"tests/test_pay.py::test_case_{i} FAILED" in res["output"]


def test_cli_stdin_pipe() -> None:
    raw = ("." * 80 + "\n") * 20 + "42 passed in 0.50s\n"
    proc = subprocess.run(
        [sys.executable, "-m", "prism.log_filter", "--max-tokens", "200", "--stats"],
        input=raw,
        capture_output=True,
        text=True,
        cwd=str(PRISM_ROOT),
        timeout=15,
    )
    assert proc.returncode == 0
    assert "42 passed in 0.50s" in proc.stdout
    assert "# prism_log (pytest):" in proc.stdout


def test_invalid_inputs_rejected() -> None:
    with pytest.raises(ValueError):
        compress_log("ok", kind="unknown")
    with pytest.raises(ValueError):
        compress_log("ok", max_tokens=10)
