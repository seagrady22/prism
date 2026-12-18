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
        "diff --git a/app/demo.py b/app/demo.py\n"
        "--- a/app/demo.py\n"
        "+++ b/app/demo.py\n"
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


# What these tools print on Windows: the log, and what nobody can do without
FAILING_TOOLS = {
    "PowerShell 5.1": (
        """Get-Item : Cannot find path 'C:\\no\\folder' because it does not exist.
At D:\\t\\build.ps1:2 char:1
+ Get-Item C:\\no\\folder
+ ~~~~~~~~~~~~~~~~~~~~~
    + CategoryInfo          : ObjectNotFound: (C:\\no\\folder:String) [Get-Item], ItemNotFoundException
    + FullyQualifiedErrorId : PathNotFound,Microsoft.PowerShell.Commands.GetItemCommand
""",
        ["Cannot find path", "build.ps1:2 char:1"],
    ),
    "PowerShell 5.1, throw": (
        """The rates are missing
At D:\\t\\build.ps1:6 char:24
+ function Install-Pay { throw "The rates are missing" }
+                        ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    + CategoryInfo          : OperationStopped: (The rates are missing:String) [], RuntimeException
    + FullyQualifiedErrorId : The rates are missing
""",
        ["\nThe rates are missing\n", "build.ps1:6 char:24"],
    ),
    "PowerShell 5.1, syntax": (
        """At D:\\t\\syntax.ps1:2 char:12
+ if ($true) { "open"
+            ~
Missing closing '}' in statement block or type definition.
    + CategoryInfo          : ParserError: (:) [], ParentContainsErrorRecordException
    + FullyQualifiedErrorId : MissingEndCurlyBrace
""",
        ["syntax.ps1:2 char:12", "Missing closing '}'"],
    ),
    "PowerShell 7": (
        """Get-Rate: D:\\t\\build.ps1:8
Line |
   8 |  Get-Rate -Hours 13
     |  ~~~~~~~~~~~~~~~~~~
     | The rates are missing
""",
        ["build.ps1:8", "| The rates are missing"],
    ),
    "cmd": ("'rates.bat' is not recognized as an internal or external command,\noperable program or batch file.\n", ["'rates.bat' is not recognized"]),
    "cmd, del": ("Could Not Find D:\\t\\rates.csv\n", ["Could Not Find D:\\t\\rates.csv"]),
    "Pester": (
        """[-] pays 13 hours 39ms (37ms|2ms)
 Expected 520, but got 533.
 at <ScriptBlock>, D:\\t\\Pay.Tests.ps1:3
[+] pays 14 hours 2ms (1ms|1ms)
""",
        ["[-] pays 13 hours", "Expected 520, but got 533.", "Pay.Tests.ps1:3"],
    ),
    "dotnet test": (
        """  Failed Pays13Hours [42 ms]
  Error Message:
   Assertion failed. Expected values to be equal.

expected: 520
actual:   533

Assert.AreEqual(40 * 13, Rate(13))
  Stack Trace:
     at Pay.Tests.PayTests.Pays13Hours() in D:\\t\\PayTests.cs:line 17
   at System.Reflection.MethodBaseInvoker.InvokeWithNoArgs(Object obj, BindingFlags invokeAttr)

""",
        ["Failed Pays13Hours", "expected: 520", "actual:   533", "PayTests.cs:line 17"],
    ),
    "MSBuild": ("D:\\t\\Pay17.cs(5,16): error CS0103: The name 'hourz' does not exist in the current context [D:\\t\\lib.csproj]\n", ["Pay17.cs(5,16): error CS0103"]),
    "ESLint": (
        """D:\\t\\src\\pay17.js
  1:17  warning  'hours' is defined but never used  no-unused-vars
  2:12  error    'hourz' is not defined             no-undef

""",
        ["src\\pay17.js", "2:12  error    'hourz' is not defined"],
    ),
    "Jest": (
        """  ● pay › pays 13 hours

    expect(received).toBe(expected) // Object.is equality

    Expected: 520
    Received: 533

    > 3 |   test('pays 13 hours', () => { expect(rate(13)).toBe(520); });
        |                                                  ^

      at Object.toBe (pay.test.js:3:81)

""",
        ["● pay › pays 13 hours", "Expected: 520", "Received: 533", "pay.test.js:3:81"],
    ),
    "Jest, two objects": (
        """  ● pay › reads the slip

    expect(received).toEqual(expected) // deep equality

    - Expected  - 1
    + Received  + 1

      Object {
        "driver": "A",
        "hours": 13,
    -   "rate": 40,
    +   "rate": 41,
      }

      at Object.toEqual (pay.test.js:9:20)

""",
        ["● pay › reads the slip", '"rate": 40', '"rate": 41', "pay.test.js:9:20"],
    ),
    "Mocha": (
        """  1) pay
       pays 13 hours:

      AssertionError [ERR_ASSERTION]: Expected values to be strictly equal:
      + expected - actual

      -533
      +520

      at Context.<anonymous> (test\\pay.js:4:70)

""",
        ["pays 13 hours", "-533", "+520", "test\\pay.js:4:70"],
    ),
    "Cargo": (
        """thread 'tests::pays_13_hours' (7648) panicked at src\\lib.rs:32:26:
assertion `left == right` failed
  left: 533
 right: 520

""",
        ["panicked at src\\lib.rs:32:26", "left: 533", "right: 520"],
    ),
    "Cargo, types": (
        """error[E0308]: mismatched types
 --> src\\pay29.rs:3:5
  |
1 | pub fn rate(hours: i64) -> i64 {
  |                            --- expected `i64` because of return type
2 |     let spare = hours;
3 |     "none"
  |     ^^^^^^ expected `i64`, found `&str`

""",
        ["src\\pay29.rs:3:5", '3 |     "none"', "^^^^^^ expected `i64`, found `&str`"],
    ),
    "Ruff": ("F821 Undefined name `hourz`\n --> pay17.py:2:12\n  |\n2 |     return hourz * 40\n  |            ^^^^^\n\n", ["F821 Undefined name `hourz`", "pay17.py:2:12"]),
    "Go": ("pay17.go:4:9: undefined: hourz\n", ["pay17.go:4:9: undefined: hourz"]),
    "git": ("CONFLICT (content): Merge conflict in src/pay17.txt\nAutomatic merge failed; fix conflicts and then commit the result.\n", ["src/pay17.txt"]),
    "a count": ("Tests Passed: 74, Failed: 2, Skipped: 0\n", ["Failed: 2"]),
}


@pytest.mark.parametrize("tool", FAILING_TOOLS)
def test_what_failed_survives_in_the_middle_of_a_long_log(tool: str) -> None:
    """All but the first 12 and the last 20 lines went, unless a line looked like pytest's, Go's or that of a C compiler."""
    log, needed = FAILING_TOOLS[tool]
    before = [f"Copying file {i} of 400" for i in range(1, 201)]
    after = [f"Copying file {i} of 400" for i in range(201, 401)]
    out = compress_log("\n".join([*before, *log.rstrip("\n").split("\n"), *after]))["output"]
    assert [part for part in needed if part not in out] == []
    # The line before may be the heading of something indented. The ones after it are no part of the failure
    assert "Copying file 199 of 400" not in out and "Copying file 201 of 400" not in out


def test_what_follows_a_failure_is_no_part_of_it() -> None:
    before, after = [f"Copying file {i} of 60" for i in range(60)], [f"Checking file {i} of 60" for i in range(60)]
    for tool in ("PowerShell 5.1", "PowerShell 7", "cmd"):
        log, needed = FAILING_TOOLS[tool]
        out = compress_log("\n".join([*before, *log.rstrip("\n").split("\n"), *after]))["output"]
        assert all(part in out for part in needed) and "Checking file 0 of 60" not in out, tool

    passed = ["    √ pays the night rate (1 ms)", "    √ reads the slip (1 ms)", "    √ finds the driver (1 ms)"]
    out = compress_log("\n".join([*before, "    × pays 13 hours (2 ms)", *passed, *after]))["output"]
    assert "× pays 13 hours" in out and [line for line in passed if line in out] == []


def test_small_room_goes_to_the_values_and_places_first() -> None:
    log = "\n".join(log for log, _ in FAILING_TOOLS.values())
    ordinary = [f"Copying file {i} of 400 to the folder for the release build" for i in range(400)]
    res = compress_log("\n".join([*ordinary, log, *ordinary]), max_tokens=1000)
    assert res["clipped"] is True
    assert res["compressed_tokens"] <= 1000
    needed = [part for _, parts in FAILING_TOOLS.values() for part in parts]
    assert sum(part in res["output"] for part in needed) >= len(needed) * 3 // 4


def test_passing_tests_and_warnings_are_no_failures() -> None:
    """Their names may say "error", and a place in front of a warning is not one of a failure."""
    ordinary = [f"Copying file {i} of 400" for i in range(60)]
    fine = [
        "    √ shows an error for missing rates (3 ms)",
        "[+] says that the file cannot be found 2ms (1ms|1ms)",
        "  Passed Pay.Tests.PayTests.ThrowsAnException [< 1 ms]",
        "test tests::reads_the_error ... ok",
        "ok 12 - prints the error",
        "--- PASS: TestParseError (0.00s)",
        "Tests: 44 passed, 0 failed",
        "-- Looking for pthread_create in pthreads - not found",
        "-- Could NOT find PkgConfig (missing: PKG_CONFIG_EXECUTABLE)",
        "C:\\build\\setup.py:82: BuildBackendWarning: `project.license` is deprecated",
        "D:\\t\\Pay05.cs(4,13): warning CS0219: The variable 'spare' is never used [D:\\t\\lib.csproj]",
        "cleanup.py:103: UserWarning: could not remove the scratch folder",
        "warning: unused variable: `rate`",
        " --> src\\main.rs:4:9",
    ]
    out = compress_log("\n".join([*ordinary, *fine, *ordinary]), kind="bash")["output"]
    assert [line for line in fine if line in out] == []


def test_names_of_failing_tests_come_first_and_their_messages_next() -> None:
    names = [f"test_case_{i:02d}" for i in range(38)]
    out = compress_log(_failing_run(names, printed_after=60))["output"]
    assert [name for name in names if f"FAILED tests/test_pay.py::{name} " not in out] == []
    out = compress_log(_failing_run(names[:26], printed_after=60))["output"]
    assert [name for name in names[:26] if f"E       AssertionError: {name} broke" not in out] == []


def test_clip_marker_counts_the_errors_of_msbuild() -> None:
    errors = [f"D:\\t\\Pay{i:03d}.cs(5,16): error CS0103: The name 'hourz' does not exist [D:\\t\\lib.csproj]" for i in range(100)]
    out = compress_log("\n".join(errors), max_tokens=600)["output"]
    shown = sum(error in out for error in errors)
    assert 0 < shown < 100
    assert f", {100 - shown} of them failures, to fit 600 tok budget]" in out


def test_failures_mentioning_warning_errors_with_zero_failed_and_oversized_fatal_survive() -> None:
    before = [f"Copying file {i} of 400" for i in range(1, 101)]
    after = [f"Copying file {i} of 400" for i in range(101, 201)]
    cases = [
        ("src/warning.go:4:9: undefined: hourz", "warning.go:4:9"),
        ("CONFLICT (content): Merge conflict in src/warnings.py", "warnings.py"),
        ("fatal: cannot read warning.txt", "fatal: cannot read warning.txt"),
        ("'warning.bat' is not recognized as an internal or external command,", "warning.bat"),
        ("  ● warning › emits a warning\n    Expected: 1\n    Received: 2", "● warning"),
        ("F821 Undefined name `hourz`\n --> src/warnings.py:2:12", "warnings.py:2:12"),
        ("  1) warning helper\n       fails cleanly:", "1) warning helper"),
        ("Build: 1 error, 0 failed", "Build: 1 error, 0 failed"),
        ("FAILED test_warn ... ok", "FAILED test_warn ... ok"),
    ]
    for snippet, needle in cases:
        out = compress_log("\n".join([*before, *snippet.splitlines(), *after]), kind="bash")["output"]
        assert needle in out, snippet

    # Oversized lowercase `fatal:` and multi-fatal clipping preserve the failure and count omitted failures
    fatals = [f"fatal: error_{i:02d} " + ("界" * 60) for i in range(40)]
    res = compress_log("\n".join(fatals), kind="bash", max_tokens=120)
    assert res["clipped"] is True
    assert res["compressed_tokens"] <= 120
    assert "fatal: error_" in res["output"]
    assert "of them failures" in res["output"]

    # Oversized primary non-_FAILED_LINE_RE failure line is truncated cleanly instead of dropped at tight budget
    huge_conflict = "CONFLICT (content): Merge conflict in " + ("path/" * 120) + "file.py"
    res_c = compress_log("\n".join([*before[:20], huge_conflict, *after[:20]]), kind="bash", max_tokens=64)
    assert res_c["compressed_tokens"] <= 64
    assert "CONFLICT (content): Merge conflict in" in res_c["output"]


def test_a_failure_too_long_for_the_room_does_not_push_out_the_others() -> None:
    copied, checked = ([f"{word} file {i} of 60" for i in range(60)] for word in ("Copying", "Checking"))
    names = [f"    × pays {i} hours" for i in range(5)]
    long_names = [f"    × pays {i} hours {'at the night rate ' * 11}" for i in range(5, 10)]
    out = compress_log("\n".join([*copied, *names, *long_names, *checked]), max_tokens=150)["output"]
    assert [name for name in names if name not in out] == []


@pytest.mark.parametrize("line", [
    "[WARNING] Could not find artifact com.acme:pay:jar:1.0 in central",
    "##[warning]Unable to find the cache folder",
    "::warning file=pay.py,line=3::cannot find the rates",
    "CMake Warning (dev): cannot find Doxygen",
    "2026-12-19 08:00:01,123 - pay - WARNING - cannot open rates.txt, using the old ones",
    "\u2714 shows 1 error (0.4ms)",
    "ok 12 - finds 1 error",
])
def test_a_warning_or_a_passed_test_is_no_failure(line: str) -> None:
    copied, checked = ([f"{word} file {i} of 60" for i in range(60)] for word in ("Copying", "Checking"))
    assert line not in compress_log("\n".join([*copied, line, *checked]), max_tokens=150)["output"]


def test_log_filter_regexes_stay_linear_on_long_dotted_lines() -> None:
    import time
    from prism.log_filter import _BEGINS_WITH_FAILURE_RE, _FRAME_RE, _WARNING_DIAG_RE

    long_dots = "a." * 10000
    t0 = time.perf_counter()
    for rx in (_BEGINS_WITH_FAILURE_RE, _FRAME_RE, _WARNING_DIAG_RE):
        assert rx.search(long_dots) is None
    assert (time.perf_counter() - t0) < 0.5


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


_SPL_GATE_BANNER = (
    "=== [SPL-HOST v2 | SECURITY GATE: PASS | WORKLOAD GATE: PASS] flavor=oss-untrusted wall=2.719s | "
    "LivePrism=6/6 OK (9p=36KiB, mid=CAPTURED) | Wire=PASS | OutFiles=0 (suppressed=0) | "
    "Ledger#1410 (verified=True) ==="
)
_SPL_PACK_BANNER = (
    "=== [SPL-HOST v2 | Mode-1 Job Shuttle | flavor=oss-untrusted (oss) | backend=native-hvf] "
    "Packed 143 read-only files (3573525 B) ==="
)
_SPL_RECEIPT = "  Receipt: /Users/example/prism-linux-test/spl-host/runs/job_20261218T181412Z_31883/job_receipt.json"
_SPL_FAILED_IDS = [
    "FAILED tests/test_available_space_checks.py::test_backup_requires_free_space[10-True]",
    "FAILED tests/test_available_space_checks.py::test_backup_requires_free_space[999-True]",
    "FAILED tests/test_available_space_checks.py::test_darks_warns_on_low_free_space[10-True]",
    "FAILED tests/test_available_space_checks.py::test_darks_warns_on_low_free_space[599-True]",
]
_SPL_CHILD_LINES = [
    "python 3.13.5 pytest 9.2.0",
    "--- unpatched (exit 1)",
    "/usr/lib/python3.13/unittest/mock.py:990: AssertionError: Expected 'disk_usage' to be called once. Called 2 times.",
    "=========================== short test summary info ============================",
    *_SPL_FAILED_IDS,
    "6 failed, 2 passed in 0.10s",
    "--- patched (exit 0)",
    "........                                                                 [100%]",
    "8 passed in 0.10s",
    "unpatched_exit=1 patched_exit=0 views_guard_exit=0",
]


def _spl_wrap(child_lines: list[str]) -> str:
    wrapped = [f"  | {ln}" for ln in child_lines]
    return "\n".join([_SPL_PACK_BANNER, _SPL_GATE_BANNER, *wrapped, _SPL_RECEIPT]) + "\n"


@pytest.mark.parametrize("kind", ["pytest", "auto"])
def test_spl_wrapped_pytest_log_keeps_verdict_lines(kind: str) -> None:
    raw = _spl_wrap(_SPL_CHILD_LINES)
    assert detect_log_kind(raw) == "pytest"
    res = compress_log(raw, kind=kind)
    assert res["kind"] == "pytest"
    out_lines = res["output"].splitlines()
    assert _SPL_GATE_BANNER in out_lines
    assert _SPL_RECEIPT in out_lines
    for failed in _SPL_FAILED_IDS:
        assert f"  | {failed}" in out_lines
    assert "  | 6 failed, 2 passed in 0.10s" in out_lines
    assert "  | 8 passed in 0.10s" in out_lines
    assert "  | unpatched_exit=1 patched_exit=0 views_guard_exit=0" in out_lines
    assert "AssertionError: Expected 'disk_usage'" in res["output"]
    assert "python 3.13.5 pytest 9.2.0" not in res["output"]
    assert res["dropped_lines"] >= 1


@pytest.mark.parametrize("kind", ["pytest", "auto"])
def test_spl_wrapped_passing_only_run_keeps_summary_and_drops_dots(kind: str) -> None:
    noise = [f"setup step {i} ok" for i in range(12)]
    raw = _spl_wrap(
        [
            "python 3.13.5 pytest 9.2.0",
            *noise,
            "........                                                                 [100%]",
            "8 passed in 0.10s",
            *noise,
        ]
    )
    assert detect_log_kind(raw) == "pytest"
    res = compress_log(raw, kind=kind)
    assert res["kind"] == "pytest"
    out_lines = res["output"].splitlines()
    assert _SPL_GATE_BANNER in out_lines
    assert _SPL_RECEIPT in out_lines
    assert "  | 8 passed in 0.10s" in out_lines
    assert "[100%]" not in res["output"]
    assert "setup step 0 ok" not in res["output"]


def test_unwrapped_pytest_log_unchanged_and_pipe_prefix_needs_spl_banner() -> None:
    # Control: the same child output without the SPL wrapper keeps the same verdict lines.
    plain = "\n".join(_SPL_CHILD_LINES) + "\n"
    res = compress_log(plain, kind="pytest")
    out_lines = res["output"].splitlines()
    for failed in _SPL_FAILED_IDS:
        assert failed in out_lines
    assert "6 failed, 2 passed in 0.10s" in out_lines
    assert "8 passed in 0.10s" in out_lines
    # The wrapper changes nothing about which child lines survive.
    wrapped_child = [
        ln[4:] for ln in compress_log(_spl_wrap(_SPL_CHILD_LINES), kind="pytest")["output"].splitlines()
        if ln.startswith("  | ")
    ]
    assert wrapped_child == out_lines

    # A "  | " prefix without the SPL banner is not a wrapper: mid-log pipe lines are
    # classified as written, so the summary-shaped line is not promoted to a verdict.
    filler = [f"plain line {i}" for i in range(10)]
    piped = "\n".join(["  | 3 passed in 0.10s", "  | ....    [100%]", *filler]) + "\n"
    piped_res = compress_log(piped, kind="pytest")
    assert "3 passed in 0.10s" not in piped_res["output"]
    assert detect_log_kind("\n".join(["  | ....    [100%]", *filler])) == "bash"
