"""Tests for the unified 60-second `prism` CLI, `prism xray`, `prism mcp-config`, and MCP `audit` mode."""
from __future__ import annotations

import ast
import base64
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from typing import Any, Callable

import pytest

from prism import cli, skeleton
from prism.cli import _paste_line, _server_command, format_xray_report, main as cli_main, render_mcp_config, run_repo_xray
from prism.lambdaphone import focus_repo
from prism.mcp_server import PrismMCPServer
from prism.skeleton import SUPPORTED_SKELETON_SUFFIXES

PRISM_ROOT = Path(__file__).resolve().parents[1]


def test_cli_zero_external_deps() -> None:
    code = """
import sys
class _Block:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in ('numpy', 'scipy', 'pypdf', 'yaml'):
            raise ImportError('blocked')
        return None
sys.meta_path.insert(0, _Block())
import prism
from prism import run_repo_xray, format_xray_report, scan_eval_grader_scars
assert callable(run_repo_xray) and callable(format_xray_report) and callable(scan_eval_grader_scars)
print('CLI_ZERO_DEP_OK')
"""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=PRISM_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "CLI_ZERO_DEP_OK" in proc.stdout


def test_prism_xray_end_to_end_json_and_ci_gate(tmp_path: Path, capsys) -> None:
    # Build a tiny eval repo with a dependency cycle and a critical raw eval() scar
    pkg = tmp_path / "demo_eval"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "grader.py").write_text(
        "from demo_eval import runner\n"
        "def grade_completion(completion, gold):\n"
        "    return eval(completion) == gold\n",
        encoding="utf-8",
    )
    (pkg / "runner.py").write_text(
        "from demo_eval import grader\n"
        "def run_eval(items):\n"
        "    return [grader.grade_completion(x, y) for x, y in items]\n",
        encoding="utf-8",
    )

    rep = run_repo_xray(tmp_path, include_llm=True)
    assert rep["compression"]["hydration_lossless_pct"] == 100.0
    assert rep["architecture"]["dependency_cycles"] >= 1
    assert rep["scars"]["critical"] >= 1
    assert any(s["scar_type"] == "unsandboxed_code_execution" for s in rep["scars"]["eval_grader_scars"])

    txt = format_xray_report(rep)
    assert "PRISM X-RAY" in txt
    assert "TOKEN COMPRESSION" in txt
    assert "ARCHITECTURE & DEPENDENCY GRAPH" in txt
    assert "unsandboxed_code_execution" in txt

    # CLI --json + --fail-on-critical returns exit code 1 when critical scar present
    rc = cli_main(["xray", str(tmp_path), "--llm", "--json", "--fail-on-critical"])
    assert rc == 1
    out = capsys.readouterr().out
    parsed = json.loads(out)
    assert parsed["scars"]["critical"] >= 1


def test_xray_names_the_languages_a_part_did_not_read(tmp_path: Path) -> None:
    """A C# project read "0 source modules" and "Clean", as if those parts had looked at it."""
    for name, text in {
        "Invoice.cs": "public class Invoice { public decimal Open() { return 1; } }\n",
        "Report.cs": "public class Report { public string Title() { return Name; } }\n",
        "app.js": "export function start() { return 1; }\n",
        "README.md": "# Shop\n",
    }.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    report = run_repo_xray(tmp_path)
    assert report["architecture"]["languages_not_read"] == {".cs": 2}
    assert report["scars"]["languages_read_in_part"] == {".cs": 2, ".js": 1}
    text = format_xray_report(report)
    assert "Not in the graph  : .cs (2f) · it reads Python" in text
    assert "Checked in part   : .cs (2f), .js (1f) · most of these checks read Python only" in text

    one_file = format_xray_report(run_repo_xray(tmp_path / "Invoice.cs"))
    assert "Checked in part   : .cs (1f)" in one_file


def test_xray_calls_a_project_it_did_not_read_neither_clean_nor_safe(tmp_path: Path) -> None:
    """Files that are only in the cloud, or too large, can leave it with nothing. It said "Clean" and "A (100/100)" then."""
    (tmp_path / "rates.py").write_text("def rate(x):\n    return eval(x)\n" + "# a comment\n" * 25_000, encoding="utf-8")
    for target in (tmp_path, tmp_path / "rates.py"):
        report = run_repo_xray(target)
        assert report["files_scanned"] == 0 and report["security_posture"] is None
        text = format_xray_report(report)
        assert "Not looked at: rates.py (over 260 KB)" in text and "Nothing checked — no file was read." in text
        assert "Clean" not in text and "grade" not in text

    (tmp_path / "pay.py").write_text("def pay(hours):\n    return hours * 40\n", encoding="utf-8")
    text = format_xray_report(run_repo_xray(tmp_path))
    assert "Clean —" in text and "CODEBASE SURFACE & BOUNDARY TELEMETRY (UNGRADED" in text
    assert "White-Light grade" not in text and "CLI letter grades retired" in text


COMMANDS_ON_A_PROJECT = (
    ".", "xray .", "focus . --task rate", "topo .", "kinetics .", "chem .", "isomers .", "fluor .", "primes .", "thermo .", "psycho .", "field .",
    "furnace .", "furnace . --mode lobe --seed pay.py::rate", "phase-delta .", "skeleton . --blind", "skeleton . --radiation",
)


@pytest.mark.parametrize("parser_gives_up", [False, True], ids=["deep", "too-deep-for-the-parser"])
def test_one_very_long_expression_stops_no_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], parser_gives_up: bool
) -> None:
    """`a + a + ...` with 1,500 parts is a tree 1,500 levels deep. Python 3.13 reads 3,000 on Windows and 1,000 on Windows for ARM."""
    (tmp_path / "pay.py").write_text("def rate(hours):\n    return hours * 40\n", encoding="utf-8")
    long = " + ".join(["a"] * 1500)
    (tmp_path / "table.py").write_text(f"import pay\n\n\ndef table(a):\n    return {long}\n\n\ndef after():\n    return pay.rate(1)\n", encoding="utf-8")
    if parser_gives_up:
        parse = ast.parse

        def limited(source: str, *args: object, **kw: object) -> ast.AST:
            if str(source).startswith("import pay"):
                raise RecursionError("maximum recursion depth exceeded during ast construction")
            return parse(source, *args, **kw)  # type: ignore[call-overload,no-any-return]

        monkeypatch.setattr(ast, "parse", limited)
    monkeypatch.chdir(tmp_path)
    shown = {}
    for command in COMMANDS_ON_A_PROJECT:
        assert cli_main(command.split()) == 0, command
        shown[command] = capsys.readouterr().out
    assert "rate" in shown["."]
    if parser_gives_up:
        assert "::__file__ (L1-L9): (not parsed: maximum recursion depth" in shown["."]
    assert f"Not checked       : table.py · Python {sys.version_info[0]}.{sys.version_info[1]} cannot read this" in shown["xray ."]


def test_xray_names_python_files_it_could_not_read(tmp_path: Path) -> None:
    """A file with a mistake in it, or with syntax newer than this Python, was left out without a word."""
    for name in ("a", "b", "c", "d", "e"):
        (tmp_path / f"{name}.py").write_text("def broken(:\n    return 1\n", encoding="utf-8")
    (tmp_path / "fine.py").write_text("PAID = 1\n", encoding="utf-8")
    report = run_repo_xray(tmp_path)
    assert report["scars"]["python_files_not_read"] == ["a.py", "b.py", "c.py", "d.py", "e.py"]
    assert "Not checked       : a.py, b.py, c.py and 2 more · Python" in format_xray_report(report)
    assert "Not checked" not in format_xray_report(run_repo_xray(tmp_path / "fine.py"))


def test_deep_expressions_in_headers_primes_timelapse_tagger_and_defects(monkeypatch: pytest.MonkeyPatch) -> None:
    """Deep expressions in signatures/headers, top-level elif chains, timelapse, C++ tagger, and MemoryError stay safe."""
    from prism.defects import _PythonFlowState, scan_python_defects
    from prism.primes import analyze_sources_primes
    from prism.py_to_cpp_tagger import tag_python_file_for_cpp
    from prism.skeleton import extract_python_skeleton
    from prism.timelapse import _extract_symbol_node

    long_sum = " + ".join(["a"] * 1500)
    long_union = " | ".join(["int"] * 1500)
    long_attr = ".".join(["a"] * 1500)
    calls_700 = "a" + ".f()" * 700
    elif_1100 = "".join(f"elif x == {i}:\n    y = {i}\n" for i in range(1, 1100))

    header_cases = [
        f"if {long_sum}:\n    x = 1\n",
        f"def f(x={long_sum}) -> {long_union}:\n    return x\n",
        f"@dec({long_sum})\ndef f():\n    return 1\n",
        f"class C({long_sum}, k={long_sum}):\n    pass\n",
        f"{long_attr} = 1\n",
    ]
    for src in header_cases:
        assert extract_python_skeleton(src, "deep.py")

    # Main guard still matches O(1) without unparse.
    main_evs = extract_python_skeleton('if __name__ == "__main__":\n    run()\n', "app.py")
    assert any(ev.event_id == "app.py::__main__" for ev in main_evs)

    # Top-level and class-level deep elif chains never overflow primes._extract_python_units.
    top_elif = f"if x == 0:\n    y = 0\n{elif_1100}def tail():\n    return 1\n"
    cls_elif = "class C:\n    if x == 0:\n        def a(self):\n            pass\n" + "".join(
        f"    elif x == {i}:\n        pass\n" for i in range(1, 1100)
    )
    analyze_sources_primes({"top.py": top_elif, "cls.py": cls_elif})

    # Iterative primes expression walk preserves calls after a 1,500-term sum when the parser accepts it.
    sum_then_call = f"def g(v):\n    return v\n\ndef f(a):\n    x = {long_sum}\n    return g(x)\n"
    try:
        ast.parse(sum_then_call)
        parsed = True
    except RecursionError:
        parsed = False
    tbl = analyze_sources_primes({"t.py": sum_then_call})
    if parsed:
        assert [p.canonical_name for p in tbl.primes] == ["g"]
        assert len(tbl.composites) == 1

    # Timelapse and C++ tagger survive deep expressions, chained calls, and deep elif chains.
    fn_src, norm, branches = _extract_symbol_node(sum_then_call, "f")
    if parsed:
        assert fn_src is not None and norm is not None and branches == 0
    for src in (
        sum_then_call,
        f"def f(a):\n    return {calls_700}\n",
        "def f(x):\n    if x == 0:\n        return 0\n"
        + "".join(f"    elif x == {i}:\n        return {i}\n" for i in range(1, 1100)),
    ):
        tags = tag_python_file_for_cpp(src, "deep.py")
        try:
            ast.parse(src)
            src_parsed = True
        except RecursionError:
            src_parsed = False
        if src_parsed:
            assert tags

    # Post-parse MemoryError in defects prescan records the file as unread instead of crashing.
    def _oom(self: object) -> None:
        raise MemoryError("simulated oom")

    monkeypatch.setattr(_PythonFlowState, "run_prescan", _oom)
    unread: list[str] = []
    assert scan_python_defects({"app.py": "x = 1\n"}, not_read=unread) == []
    assert unread == ["app.py"]


def test_xray_of_a_python_project_names_no_language(tmp_path: Path) -> None:
    for name in ("shop.py", "shop.pyi", "README.md"):
        (tmp_path / name).write_text("PAID = 1\n", encoding="utf-8")
    text = format_xray_report(run_repo_xray(tmp_path))
    assert "Not in the graph" not in text and "Checked in part" not in text


def test_a_report_says_which_files_it_did_not_look_at(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    for i in range(5):
        (tmp_path / f"m{i}.py").write_text(f"def rate_{i}(hours):\n    return hours * {i}\n", encoding="utf-8")
    (tmp_path / "empty.py").write_text("", encoding="utf-8")
    for command in ("xray", "phase-delta"):
        assert cli_main([command, str(tmp_path)]) == 0
        out = capsys.readouterr().out
        assert "Not looked at" not in out and ("(5 files · " in out or command != "xray")

    (tmp_path / "big.py").write_text("PAID = 1\n" * 40_000, encoding="utf-8")

    def refused(name: str, real: Callable[..., Any]) -> Callable[..., Any]:
        def call(path: Path, **options: Any) -> Any:
            if path.name == name:
                raise PermissionError(13, "Permission denied")
            return real(path, **options)
        return call

    monkeypatch.setattr(cli, "read_text_file", refused("m0.py", cli.read_text_file))
    left_out = {"over_the_limit": 2, "too_large": ["big.py"], "unreadable": ["m0.py"]}
    for command in ("xray", "phase-delta"):
        assert cli_main([command, str(tmp_path), "--max-files", "3"]) == 0
        out = capsys.readouterr().out
        assert "Not looked at: 2 files over the limit (--max-files) · big.py (over 260 KB) · m0.py (can't be read)" in out
        assert "(2 of 6 files · " in out or command != "xray"
        assert cli_main([command, str(tmp_path), "--max-files", "3", "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["files_left_out"] == left_out

    with monkeypatch.context() as patch:
        patch.setattr(Path, "stat", refused("m1.py", Path.stat))
        patch.setattr(Path, "is_symlink", refused("m2.py", Path.is_symlink))
        # Simulate reversed filesystem traversal order (as Linux ext4/tmpfs can return)
        real_walk = cli.walk_folders
        patch.setattr(cli, "walk_folders", lambda *p: ((dp, list(reversed(ds)), list(reversed(fs))) for dp, ds, fs in real_walk(*p)))
        left = cli._nothing_left_out()
        assert list(cli._collect_xray_sources(tmp_path, left_out=left)) == ["m3.py", "m4.py"]
    assert left["unreadable"] == ["m0.py", "m1.py", "m2.py"]
    # Explicit single-file root also enforces size and unreadable accounting
    single_left = cli._nothing_left_out()
    assert cli._collect_xray_sources(tmp_path / "big.py", left_out=single_left) == {}
    assert single_left["too_large"] == ["big.py"]
    # Partial files_left_out dicts format without KeyError
    assert cli._left_out_line({"too_large": ["big.py"]}) == "Not looked at: big.py (over 260 KB)"
    assert cli._left_out_line({"over_the_limit": 1, "too_large": list("abcde"), "unreadable": []}) == (
        "Not looked at: 1 file over the limit (--max-files) · a, b, c and 2 more (over 260 KB)"
    )


@pytest.mark.parametrize(
    ("command", "said"),
    [
        ([], "Skipped app/held.py, shut/: Permission denied"),
        (["xray"], "Not looked at: app/held.py, shut/ (can't be read)"),
        (["phase-delta"], "Not looked at: app/held.py, shut/ (can't be read)"),
        (["focus", "--task", "pay"], "Not looked at: app/held.py, shut/ (can't be read)"),
        (["topo"], "Not looked at: app/held.py (PermissionError), shut (PermissionError)"),
        (["thermo"], "Not looked at: app/held.py (PermissionError), shut (PermissionError)"),
        (["isomers"], "Not looked at: app/held.py (PermissionError), shut (PermissionError)"),
    ],
)
def test_a_command_names_what_it_cannot_read(
    command: list[str], said: str, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    for file in ("pay.py", "app/held.py", "shut/pay.py"):
        (tmp_path / file).parent.mkdir(exist_ok=True)
        (tmp_path / file).write_text("def pay(hours):\n    return hours * 2\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    def run() -> str:
        assert cli_main([*command, "."]) == 0
        seen = capsys.readouterr()
        return (seen.out + seen.err).replace("\\", "/")

    assert "Not looked at" not in (out := run()) and "Skipped" not in out

    def refused(real: Callable[..., Any]) -> Callable[..., Any]:
        def call(path: Any, *rest: Any, **options: Any) -> Any:
            if Path(path).name in ("shut", "held.py"):
                raise PermissionError(13, "Permission denied", str(path))
            return real(path, *rest, **options)
        return call

    for owner, name in ((os, "scandir"), (os, "open"), (Path, "open"), (cli, "read_text_file"), (skeleton, "read_text_file")):
        monkeypatch.setattr(owner, name, refused(getattr(owner, name)))
    assert said in run()


def test_a_folder_that_cannot_be_listed_stops_chem_and_one_of_secrets_is_not_named(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "app.py").write_text("def pay(hours):\n    return hours * 2\n", encoding="utf-8")
    (tmp_path / "prod.pem").mkdir()
    scandir = os.scandir

    def locked(path: Any) -> Any:
        if Path(path).name == "prod.pem":
            raise PermissionError(13, "Permission denied", str(path))
        return scandir(path)

    monkeypatch.setattr(os, "scandir", locked)
    assert cli_main([str(tmp_path)]) == 0
    seen = capsys.readouterr()
    assert seen.err == "" and "prod.pem" not in seen.out
    assert cli_main(["chem", str(tmp_path)]) == 1
    assert capsys.readouterr().err == f"error: unreadable input path(s): {tmp_path / 'prod.pem'} (PermissionError)\n"


def test_focus_counts_the_files_over_its_limits(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for file in ("src/a.py", "src/b.py", "src/c.py", "src/run.ps1", "src/send.ps1", "tests/test_a.py", "tests/test_b.py"):
        (tmp_path / file).parent.mkdir(exist_ok=True)
        (tmp_path / file).write_bytes(b"rate = 1\n")
    assert cli_main(["focus", str(tmp_path), "--task", "rate", "--max-files", "6"]) == 0
    assert "Not looked at: 1 file over the limit (--max-files, or 32 MB in all)" in capsys.readouterr().out
    assert cli_main(["focus", str(tmp_path), "--task", "rate", "--max-files", "3", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["files_left_out"] == {"over_the_limit": 4, "too_large": [], "unreadable": []}

    def over(**options: Any) -> int:
        left_out: dict[str, Any] = {}
        looked_at = focus_repo(tmp_path, "rate", use_git_cochange=False, left_out=left_out, **options).total_files
        assert looked_at + left_out["over_the_limit"] == 7
        return left_out["over_the_limit"]

    assert over() == 0
    assert over(max_total_bytes=len(b"rate = 1\n") * 2) == 5
    assert over(include_subdirs=["src"], test_subdirs=["tests"], max_files=1) == 5
    assert over(test_subdirs=["tests"], max_files=3) == 2  # the whole project has no place left for the tests, their folder has


def test_unreadable_reporting_edge_cases(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from prism import _safe_io, eidophone, func_chem

    # 1. _notes_folders handles bytes filenames and non-subpath filenames without crashing
    noted: list[str] = []
    rec = _safe_io._notes_folders(noted.append, tmp_path)
    rec(PermissionError(13, "Permission denied", os.fsencode(str(tmp_path / "shut"))))
    rec(PermissionError(13, "Permission denied", "/other/dir"))
    assert noted == ["shut/", "/other/dir/"]

    # 2. Subfolder of sensitive directory and unreadable blocked explicit path are not leaked by map
    (tmp_path / "app.py").write_text("def pay(hours):\n    return hours * 2\n", encoding="utf-8")
    (tmp_path / "private.key" / "sub").mkdir(parents=True)
    (tmp_path / ".env.private").write_text("SECRET=1\n", encoding="utf-8")
    (tmp_path / "held.py").write_text("x = 1\n", encoding="utf-8")
    real_scandir = os.scandir
    real_stat = Path.stat

    def locked_scandir(path: Any) -> Any:
        if Path(path).name == "sub":
            raise PermissionError(13, "Permission denied", str(path))
        return real_scandir(path)

    def locked_stat(self: Path, *args: Any, **kwargs: Any) -> Any:
        if self.name in (".env.private", "held.py"):
            raise PermissionError(13, "Permission denied", str(self))
        return real_stat(self, *args, **kwargs)

    monkeypatch.chdir(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(os, "scandir", locked_scandir)
        patch.setattr(Path, "stat", locked_stat)
        assert cli_main(["."]) == 0
        seen = capsys.readouterr()
        assert "private.key" not in seen.out and "private.key" not in seen.err
        assert "Skipped held.py: Permission denied" in seen.err
        assert cli_main([".env.private"]) == 1
        seen = capsys.readouterr()
        assert ".env.private" not in seen.err and ".env.private" not in seen.out
        # Repeated path deduplicates skipped entries
        assert cli_main(["held.py", "held.py"]) == 1
        assert capsys.readouterr().err == "Skipped held.py: Permission denied\nNo supported code or Markdown entries found.\n"
        # topo/thermo/isomers/chem propagate stat PermissionError cleanly as exit 1
        for cmd in ("topo", "thermo", "isomers", "chem"):
            assert cli_main([cmd, "held.py"]) == 1
            assert "error: unreadable input path(s):" in capsys.readouterr().err
        # _collect_xray_sources records unreadable explicit root instead of crashing
        xl = cli._nothing_left_out()
        assert cli._collect_xray_sources(tmp_path / "held.py", left_out=xl) == {}
        assert xl["unreadable"] == ["held.py"]

    # 2b. Syntactically invalid path error (e.g. Windows WinError 123 / EINVAL on '*.cob' or 'no project"') maps to "no such file or folder"
    with monkeypatch.context() as patch:
        def bad_name_stat(self: Path, *args: Any, **kwargs: Any) -> Any:
            if "*" in str(self):
                raise OSError(22, "The filename, directory name, or volume label syntax is incorrect", str(self))
            return real_stat(self, *args, **kwargs)
        patch.setattr(Path, "stat", bad_name_stat)
        with pytest.raises(SystemExit) as exc_info:
            cli_main(["src/*.cob"])
        assert exc_info.value.code == 2
        assert "no such file or folder" in capsys.readouterr().err

    # 3. chem deduplicates overlapping directory + file inputs
    single = func_chem.analyze_paths_chemistry([tmp_path / "app.py"])["molecule_count"]
    both = func_chem.analyze_paths_chemistry([tmp_path, tmp_path / "app.py"])["molecule_count"]
    assert single == 1 and both == single

    # 4. build_code_graph removes admitted test_subdirs from over_the_limit, skips node_modules subdirs, and records unreadable files
    g_root = tmp_path / "g"
    for rel, body in (("a.py", "x = 1\n"), ("tests/test_b.py", "y = 2\n"), ("node_modules/priv/c.py", "z = 3\n")):
        (g_root / rel).parent.mkdir(parents=True, exist_ok=True)
        (g_root / rel).write_bytes(body.encode("utf-8"))
    g_left: dict[str, set[str]] = {"over_the_limit": set(), "unreadable": set()}
    g = eidophone.build_code_graph(g_root, test_subdirs=["tests"], max_files=1, left_out=g_left)
    assert "tests/test_b.py" in g.test_nodes and "tests/test_b.py" not in g_left["over_the_limit"]
    nm_left: dict[str, set[str]] = {"over_the_limit": set(), "unreadable": set()}
    eidophone._iter_repo_files(g_root, ["node_modules/priv"], max_files=5, left_out=nm_left)
    assert nm_left["unreadable"] == set()

    # 5. focus_repo counts binary bytes toward max_total_bytes
    b_root = tmp_path / "b"
    b_root.mkdir()
    (b_root / "a.ts").write_bytes(b"\x00\x00\x00\x00")
    (b_root / "b.py").write_bytes(b"x=1\n")
    b_left: dict[str, Any] = {}
    focus_repo(b_root, "x", use_git_cochange=False, max_total_bytes=4, left_out=b_left)
    assert b_left["over_the_limit"] == 1


def test_the_map_says_which_files_are_too_large(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(skeleton, "MAX_SOURCE_BYTES", 1_000_000)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "app.py").write_text("def pay(hours):\n    return hours * 2\n", encoding="utf-8")
    for name in ("d.py", "c.py", "b.py", "a.py", "credentials.json"):
        (tmp_path / name).write_text("x = 1\n" * 170_000, encoding="utf-8")
    assert cli_main(["."]) == 0
    assert capsys.readouterr().err == "Skipped a.py, b.py, c.py and 1 more: over 1 MB\n"
    assert cli_main(["a.py"]) == 1
    assert capsys.readouterr().err == "Skipped a.py: over 1 MB\nNo supported code or Markdown entries found.\n"


def test_xray_scans_uppercase_py_and_reports_more_than_five_unread_languages(tmp_path: Path) -> None:
    (tmp_path / "LEGACY.PY").write_text("import yaml\ndef load(s):\n    return yaml.load(s)\n", encoding="utf-8")
    for name in ("a.rb", "b.go", "c.cs", "d.java", "e.php", "f.sh"):
        (tmp_path / name).write_text("x = 1\n", encoding="utf-8")
    report = run_repo_xray(tmp_path)
    assert report["scars"]["ast_defect_scars"], "uppercase .PY should be scanned, not silently skipped"
    unread = report["architecture"]["languages_not_read"]
    assert list(unread.keys()) == [".cs", ".go", ".java", ".php", ".rb", ".sh"]
    text = format_xray_report(report)
    assert "Not in the graph  : .cs (1f), .go (1f), .java (1f), .php (1f), .rb (1f) (+1 more) · it reads Python" in text
    assert "Checked in part   : .cs (1f), .go (1f), .java (1f), .php (1f), .rb (1f) (+1 more) · most of these checks read Python only" in text


def test_prism_mcp_config_and_backward_compat_skeleton(tmp_path: Path, capsys) -> None:
    cfg = render_mcp_config(tmp_path, client="all")
    assert "claude mcp add prism" in cfg
    assert "codex mcp add prism" in cfg
    assert "[mcp_servers.prism]" in cfg
    assert '"mcpServers"' in cfg

    codex_cfg = render_mcp_config(tmp_path, client="codex")
    assert "codex mcp add prism" in codex_cfg
    assert "[mcp_servers.prism]" in codex_cfg

    json_only = render_mcp_config(tmp_path, client="cursor")
    data = json.loads(json_only)
    assert "prism" in data["mcpServers"]

    # Backward-compatible shortcut: `prism <file>` delegates directly to skeleton
    sample = tmp_path / "hello.py"
    sample.write_text("def greet(name: str) -> str:\n    return f'hi {name}'\n", encoding="utf-8")
    rc = cli_main([str(sample)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "greet" in out


NO_REPO_IMPORTS = ["-P"] if sys.version_info >= (3, 11) else []


def _words(line: str) -> list[str]:
    """What a shell passes on: sh on POSIX, cmd or PowerShell on Windows."""
    return shlex.split(line) if os.name != "nt" else [word.strip('"') for word in shlex.split(line, posix=False)]


@pytest.mark.parametrize("use_binary", [True, False])
def test_mcp_config_preserves_three_roots(tmp_path: Path, monkeypatch, capsys, use_binary: bool) -> None:
    # Exercise both launchers independently of what is installed on this machine.
    python = tmp_path / "test python"
    binary = tmp_path / ("prism-mcp.exe" if os.name == "nt" else "prism-mcp")
    monkeypatch.setattr(sys, "executable", str(python))
    monkeypatch.setattr("prism.cli.shutil.which", lambda _: None)
    if use_binary:
        binary.touch()
    roots = [tmp_path / name for name in ("one", "two words", "three's repo")]
    for folder in roots:
        folder.mkdir()
    audit = tmp_path / "audit log.jsonl"
    flags = [arg for folder in roots for arg in ("--root", str(folder.resolve()))]
    flags.extend(["--audit-log", str(audit)])
    command = str(binary if use_binary else python)
    args = flags if use_binary else [*NO_REPO_IMPORTS, "-m", "prism.mcp_server", *flags]

    assert cli_main(["mcp-config", *flags]) == 0
    output = capsys.readouterr().out
    for client in ("claude", "codex"):
        line = next(s for s in output.splitlines() if s.startswith(f"{client} mcp add "))
        assert _words(line) == [client, "mcp", "add", "prism", "--", command, *args]
    toml_args = next(s for s in output.splitlines() if s.startswith("args = "))
    assert json.loads(toml_args.removeprefix("args = ")) == args
    decoder = json.JSONDecoder()
    config, end = decoder.raw_decode(output, output.index("{\n"))
    assert config["mcpServers"]["prism"] == {"command": command, "args": args}
    vscode_cfg, end = decoder.raw_decode(output, output.index("{\n", end))
    assert vscode_cfg["mcpServers"]["prism"] == {"type": "stdio", "command": command, "args": args, "tools": ["*"]}
    assert ("# 5. Visual Studio" in output[end:]) == (os.name == "nt")  # it runs on Windows only
    if os.name == "nt":
        vs_cfg, _ = decoder.raw_decode(output, output.index("{\n", end))
        assert vs_cfg["servers"]["prism"] == {"type": "stdio", "command": command, "args": args}


def test_the_windows_setup_line_suits_cmd_and_powershell() -> None:
    args = ["claude", "mcp", "add", "prism", "--", "C:\\my tools\\prism-mcp.exe", "--root", "C:\\three's repo", "--root", "D:\\"]
    assert _paste_line(args, windows=True) == (
        'claude mcp add prism "--" "C:\\my tools\\prism-mcp.exe" --root "C:\\three\'s repo" --root D:\\'
    )
    # Between double quotes PowerShell would fill in $HOME or expand backticks.
    assert _paste_line(["C:\\it's $HOME"], windows=True) == "'C:\\it''s $HOME'"
    assert _paste_line(["C:\\my `repo\\app"], windows=True) == "'C:\\my `repo\\app'"


def test_mcp_config_codex_toml_parses_non_bmp_unicode_root(tmp_path: Path) -> None:
    repo = tmp_path / "proj_\U0001f4c1"
    repo.mkdir()
    rendered = render_mcp_config(repo, client="codex")
    toml_body = rendered.split("[mcp_servers.prism]\n", 1)[1]
    toml_text = "[mcp_servers.prism]\n" + toml_body
    if sys.version_info >= (3, 11):
        import tomllib

        parsed = tomllib.loads(toml_text)
        assert str(repo.resolve()) in parsed["mcp_servers"]["prism"]["args"]
    else:
        assert json.dumps(str(repo.resolve()), ensure_ascii=False) in toml_text


@pytest.mark.skipif(os.name != "nt", reason="runs cmd and PowerShell")
@pytest.mark.parametrize("shell", ["cmd", "powershell"])
def test_the_setup_line_reaches_a_client_installed_with_npm_on_windows(tmp_path: Path, monkeypatch, shell: str) -> None:
    roots = [tmp_path / "one", tmp_path / "three's (repo) & co"]
    echo = tmp_path / "echo.py"
    echo.write_text("import json, sys\nprint('GOT' + json.dumps(sys.argv[1:]))\n", encoding="utf-8")
    (tmp_path / "claude.cmd").write_text(f'@"{sys.executable}" "{echo}" %*\r\n', encoding="oem")  # as cmd reads it
    (tmp_path / "claude.ps1").write_text(f'& "{sys.executable}" "{echo}" $args\r\n', encoding="utf-8-sig")
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    line = render_mcp_config(roots, client="claude")
    if shell == "cmd":
        proc = subprocess.run(["cmd", "/d", "/q"], input=line + "\n", capture_output=True, encoding="oem", timeout=60)
    else:
        script = base64.b64encode(line.encode("utf-16-le")).decode("ascii")
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", script],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60,
        )
    got = next((json.loads(out.split("GOT", 1)[1]) for out in proc.stdout.splitlines() if "GOT[" in out), proc.stderr)
    shared = [arg for root in roots for arg in ("--root", str(root.resolve()))]
    assert got == ["mcp", "add", "prism", "--", *_server_command(), *shared]


@pytest.mark.skipif(not NO_REPO_IMPORTS, reason="python -P is new in 3.11")
def test_the_printed_server_does_not_run_code_from_the_repo(tmp_path: Path, monkeypatch) -> None:
    """A client starts the server inside the repo, and ``python -m`` alone would import the repo's json.py."""
    (tmp_path / "json.py").write_text("raise SystemExit('the repo ran its own code')\n", encoding="utf-8")
    monkeypatch.setattr("prism.cli.shutil.which", lambda _: None)
    with monkeypatch.context() as patch:
        patch.setattr(sys, "executable", str(tmp_path / "python"))
        command = _server_command()
    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])}
    proc = subprocess.run(
        [sys.executable, *command[1:], "--root", str(tmp_path)],
        cwd=tmp_path, env=env, input=json.dumps(hello) + "\n", capture_output=True, text=True, timeout=60,
    )
    assert '"serverInfo"' in proc.stdout, proc.stderr


def test_mcp_config_prints_what_microsoft_documents_for_its_two_editors(tmp_path: Path, capsys) -> None:
    """VS Code: learn its .mcp.json from the example there. Visual Studio: another key, `servers`."""
    printed = {}
    for client in ("json", "vscode", "visualstudio"):
        assert cli_main(["mcp-config", "--client", client, "--root", str(tmp_path)]) == 0
        printed[client] = json.loads(capsys.readouterr().out)
    server = printed["json"]["mcpServers"]["prism"]
    assert printed["vscode"] == {"mcpServers": {"prism": {"type": "stdio", **server, "tools": ["*"]}}}
    assert printed["visualstudio"] == {"servers": {"prism": {"type": "stdio", **server}}}


def test_mcp_config_rejects_empty_root_list() -> None:
    with pytest.raises(ValueError, match="at least one workspace root"):
        render_mcp_config([])


@pytest.mark.parametrize(("client", "top_key"), [("json", "mcpServers"), ("vscode", "mcpServers"), ("visualstudio", "servers")])
def test_mcp_config_default_root_is_only_used_without_flags(
    tmp_path: Path, monkeypatch, capsys, client: str, top_key: str
) -> None:
    monkeypatch.chdir(tmp_path)
    assert cli_main(["mcp-config", "--client", client]) == 0
    args = json.loads(capsys.readouterr().out)[top_key]["prism"]["args"]
    assert args[args.index("--root"):] == ["--root", str(tmp_path.resolve())]


def test_mcp_prism_spectrum_audit_modes_under_1000_token_schema(tmp_path: Path) -> None:
    grader = tmp_path / "math_grader.py"
    grader.write_text(
        "import re\n"
        "def grade_completion(completion, gold):\n"
        "    m = re.search(r'Final Answer:\\s*(.*)', completion)\n"
        "    return bool(m and m.group(1).strip().lower() == gold.strip().lower())\n",
        encoding="utf-8",
    )
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # 1) tools/list remains strictly < 1,000 tokens
    resp_list = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    raw = json.dumps(resp_list, separators=(",", ":"), ensure_ascii=False)
    assert len(raw) / 4.0 < 1000

    # 2) prism_spectrum with audit="llm" surfaces eval scars & compression density
    res = srv.tool_prism_spectrum({"paths": ["math_grader.py"], "audit": "llm"})
    assert res["ok"] is True
    assert res["audit"]["mode"] == "llm"
    scar_types = {s["scar_type"] for s in res["audit"]["eval_grader_scars"]}
    assert "brittle_regex_or_string_grader" in scar_types
    assert res["audit"]["compression_density"]["hydration_lossless_pct"] == 100.0


def _extractor_counts() -> tuple[int, int]:
    """(core, lightweight) extractors reachable from `extract_skeleton`; lightweight ones delegate to `prism.lang_*`."""
    from prism.lang_registry import LANG_WRAPPERS, all_dispatched_extractors

    dispatched = all_dispatched_extractors()
    light = dispatched & set(LANG_WRAPPERS)
    return len(dispatched - light), len(light)


def test_release_metadata_and_scripts() -> None:
    tomllib = pytest.importorskip("tomllib")  # stdlib from Python 3.11
    project = tomllib.loads((PRISM_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["name"] == "prism-tokens"
    assert project["version"] == "0.19.0"
    assert project["urls"]["Homepage"] == "https://prismhz.dev"
    assert project["dependencies"] == []
    assert set(project["scripts"]) == {
        "prism", "prism-xray", "prism-mcp", "prism-skeleton", "prism-hub", "prism-tag-team", "prism-swarm",
    }


def test_readme_assets_and_links_resolve_on_disk_and_pypi() -> None:
    readme = (PRISM_ROOT / "README.md").read_text(encoding="utf-8")
    raw_base = "https://raw.githubusercontent.com/seagrady22/prism/main/"
    blob_base = "https://github.com/seagrady22/prism/blob/main/"

    # PyPI does not resolve repo-relative targets, so every asset and link must be absolute.
    assets = re.findall(r'(?:src|srcset)="([^"]+)"', readme)
    assert len(assets) == 3
    for url in assets:
        assert url.startswith(raw_base), url
        assert (PRISM_ROOT / url.removeprefix(raw_base)).is_file(), url

    links = re.findall(r"\]\(([^)\s]+)\)", readme)
    assert "https://prismhz.dev" in links
    for url in links:
        assert url.startswith(("https://", "#")), url
        if url.startswith(blob_base):
            assert (PRISM_ROOT / url.removeprefix(blob_base)).exists(), url


def test_public_coverage_claims_match_source() -> None:
    core, light = _extractor_counts()
    readme = (PRISM_ROOT / "README.md").read_text(encoding="utf-8")
    pyproject = (PRISM_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    suffixes = len(SUPPORTED_SKELETON_SUFFIXES)
    for text in (readme, pyproject):
        assert f"{core} core structural extractors" in text
        assert f"{light:,} lightweight extractors" in text
        assert re.search(rf"{suffixes:,} (?:recognized )?file suffixes", text)
        assert not re.search(r"\d+\+`? lang", text)
    assert "2-second" not in readme.lower()
    assert not re.search(r"context[^.\n]*losslessly", readme, re.IGNORECASE)
    assert "byte-exact source hydration" not in readme.lower()


def test_xray_even_sampling_keeps_tail_tests_and_labels_experimental_posture(tmp_path: Path) -> None:
    """`_collect_xray_sources` spreads samples evenly instead of prefix-truncating `tests/` when N < 2*cap."""
    (tmp_path / "pkg").mkdir()
    (tmp_path / "tests").mkdir()
    for idx in range(40):
        (tmp_path / "pkg" / f"m{idx:03d}.py").write_text(f"def f{idx}(x):\n    return x + {idx}\n", encoding="utf-8")
    for idx in range(10):
        (tmp_path / "tests" / f"test_m{idx:03d}.py").write_text(f"def test_f{idx}():\n    assert True\n", encoding="utf-8")

    # 50 code files with max_files=35 previously gave step = 50 // 35 == 1 and dropped all 10 tests!
    sampled = cli._collect_xray_sources(tmp_path, max_files=35)
    assert len(sampled) == 35
    test_hits = [k for k in sampled if k.startswith("tests/")]
    assert len(test_hits) >= 5

    rep = run_repo_xray(tmp_path, max_files=35, include_llm=False)
    assert rep["security_posture"]["calibration"] == "retired_uncalibrated_lexical_heuristic"
    assert rep["security_posture"]["grade_retired"] is True
    txt = format_xray_report(rep)
    assert "CODEBASE SURFACE & BOUNDARY TELEMETRY (UNGRADED · SAMPLED 35 OF 50 FILES)" in txt
    assert "CLI letter grades retired" in txt
    assert "White-Light grade" not in txt


def test_xray_section4_ignores_retired_lexical_word_bag_renames(tmp_path: Path) -> None:
    """Renaming `index` -> `bound` (which flipped retired `assess_security_posture` F 37 -> A 92) leaves X-Ray Section 4 identical."""
    r1 = tmp_path / "repo_index"
    r2 = tmp_path / "repo_bound"
    r1.mkdir()
    r2.mkdir()
    (r1 / "calc.py").write_text("def f(x):\n    index = x + 1\n    return index * index\n", encoding="utf-8")
    (r2 / "calc.py").write_text("def f(x):\n    bound = x + 1\n    return bound * bound\n", encoding="utf-8")
    t1 = format_xray_report(run_repo_xray(r1, include_llm=False))
    t2 = format_xray_report(run_repo_xray(r2, include_llm=False))
    s1 = t1.split("4. CODEBASE SURFACE", 1)[1]
    s2 = t2.split("4. CODEBASE SURFACE", 1)[1]
    assert s1 == s2


def test_challenge_venue_and_zero_dep_issue_template_consistency() -> None:
    """Challenge issue template, ledger, AGENTS.md, SKILL.md, and proposal.yml agree on zero-deps and claims."""
    assert (PRISM_ROOT / "docs/CLAIMS_AND_CHALLENGES.md").is_file()
    challenge_yml = (PRISM_ROOT / ".github/ISSUE_TEMPLATE/challenge.yml").read_text(encoding="utf-8")
    proposal_yml = (PRISM_ROOT / ".github/ISSUE_TEMPLATE/proposal.yml").read_text(encoding="utf-8")
    agents_md = (PRISM_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    skill_md = (PRISM_ROOT / "skills/prism/SKILL.md").read_text(encoding="utf-8")
    mcp_head = (PRISM_ROOT / "prism/mcp_server.py").read_text(encoding="utf-8")[:500]
    assert "Skeptic Challenge" in challenge_yml
    assert "stdlib + NumPy" not in proposal_yml
    assert "CLAIMS_AND_CHALLENGES.md" in agents_md
    assert "byte-exact" not in skill_md.lower()
    assert "byte-exact" not in mcp_head.lower()
