"""What the map reads, the commands that pick files for a task see as well: C#, Java, PowerShell, files in UTF-16."""
from __future__ import annotations

from pathlib import Path
import re
import subprocess
from typing import Any, Callable

import pytest

from prism._tag_team_plan import _select_tag_team_files, discover_target_paths
from prism.autocomplete import _collect_blind_sources, autocomplete_repo, scan_policy_scars
from prism.bio_primitives import splice_mixed_source
from prism.cli import main
from prism.eidophone import _SUPPORTED_GRAPH_EXTS, build_code_graph, build_code_graph_from_sources
from prism.fluor import tag_source_fluorophores
from prism.furnace import analyze_paths_focus
from prism.lambdaphone import _lang_family, focus_repo
from prism.lang_registry import PROGRAM_SUFFIXES, SUPPORTED_SKELETON_SUFFIXES
from prism.llm_anatomy import scan_dataset_pipeline_scars, scan_eval_grader_scars
from prism.py_to_cpp_tagger import tag_repo_for_py_to_cpp
from prism.radiation import classify_boundary_radiation
from prism.skeleton import extract_ast_seam_edges, extract_skeleton
from prism.skeleton_types import is_comment_line

INVOICES = "namespace Shop;\n\npublic class InvoiceService\n{\n    public decimal OpenTotal()\n    {\n        return _invoices.Sum(i => i.Open());\n    }\n}\n"
REPORT = "namespace Shop;\n\npublic class Report\n{\n    public string Title()\n    {\n        return \"month\";\n    }\n}\n"
TEST = "namespace Shop.Checks;\n\npublic class InvoiceServiceTests\n{\n    [Fact]\n    public void Adds_up()\n    {\n        Assert.Equal(6, new Shop.Thing().Sum());\n    }\n}\n"


def _write(root: Path, files: dict[str, str], encoding: str = "utf-8") -> Path:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding=encoding)
    return root


def test_the_map_reads_every_language_that_files_are_picked_from() -> None:
    assert _SUPPORTED_GRAPH_EXTS <= PROGRAM_SUFFIXES <= SUPPORTED_SKELETON_SUFFIXES


def test_focus_finds_the_file_and_its_test_in_a_csharp_project(tmp_path: Path) -> None:
    _write(tmp_path, {"src/InvoiceService.cs": INVOICES, "src/Report.cs": REPORT, "checks/InvoiceServiceTests.cs": TEST})
    found = focus_repo(tmp_path, "OpenTotal adds up the wrong invoices", use_git_cochange=False)
    assert found.total_files == 3
    assert found.hits[0].path == "src/InvoiceService.cs"
    [test] = [hit for hit in found.hits if hit.is_test]
    assert test.path == "checks/InvoiceServiceTests.cs"
    assert test.channel_scores["test_sibling"] > 0


def test_focus_pairs_a_powershell_script_with_the_tests_next_to_it(tmp_path: Path) -> None:
    _write(tmp_path, {"Get-Invoice.ps1": "function Get-Invoice { param($Month) }\n", "Get-Invoice.Tests.ps1": "Describe 'it' { It 'works' { $true | Should -Be $true } }\n"})
    found = {hit.path: hit for hit in focus_repo(tmp_path, "invoice of a month", use_git_cochange=False).hits}
    assert found["Get-Invoice.Tests.ps1"].is_test
    assert found["Get-Invoice.Tests.ps1"].channel_scores["test_sibling"] > 0


def test_focus_keeps_to_its_folders_and_its_limit_in_every_language(tmp_path: Path) -> None:
    _write(tmp_path, {"src/InvoiceService.cs": INVOICES, "src/a.py": "invoice = 1\n", "tests/InvoiceServiceTests.cs": TEST, "old/Report.cs": REPORT})
    folders = focus_repo(tmp_path, "invoice", include_subdirs=["src"], test_subdirs=["tests"], use_git_cochange=False, include_zero_scores=True)
    assert {hit.path for hit in folders.hits} == {"src/InvoiceService.cs", "src/a.py", "tests/InvoiceServiceTests.cs"}
    assert [focus_repo(tmp_path, "invoice", max_files=n, use_git_cochange=False).total_files for n in (1, 2, 4)] == [1, 2, 4]
    _write(tmp_path, {"src/Report.cs": REPORT, "tests/test_b.py": "invoice = 2\n"})
    past_the_limit = focus_repo(tmp_path, "invoice", include_subdirs=["src"], test_subdirs=["tests"], max_files=1, use_git_cochange=False)
    assert past_the_limit.total_files == 2  # one from each, and no more because the limit was passed


def test_focus_the_tag_team_and_the_furnace_take_every_language(tmp_path: Path) -> None:
    files = {f"Invoice{suffix}" for suffix in PROGRAM_SUFFIXES}
    _write(tmp_path, {name: "invoice = open_total(month)\n" for name in files} | {"photo.png": "", "notes.txt": ""})
    assert set(discover_target_paths(tmp_path, ["."], max_files=500)) == files
    assert analyze_paths_focus([str(tmp_path)])["files_analyzed"] == len(files)
    assert {hit.path for hit in focus_repo(tmp_path, "open total", top_k=500, use_git_cochange=False).hits} == files


@pytest.mark.parametrize("name", ["Invoice.cls", "Invoice.bas", "frmMain.frm", "pay.vbs", "Main.dfm.pas", "keys.ahk", "setup.iss", "setup.nsi", "Main.xaml", "Default.aspx", "View.mm", "solver.f90", "PAYROLL.CBL", "Token.sol"])
def test_focus_finds_a_file_in_a_language_that_it_used_to_skip(tmp_path: Path, name: str) -> None:
    _write(tmp_path, {f"src/{name}": "ComputeOvertime(hours)\n", "src/other.py": "rate = 2\n"})
    assert [hit.path for hit in focus_repo(tmp_path, "ComputeOvertime is wrong", use_git_cochange=False).hits] == [f"src/{name}"]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
def test_a_file_in_utf16_is_found_by_its_words(tmp_path: Path, encoding: str) -> None:
    _write(tmp_path, {"invoices.sql": "CREATE PROCEDURE dbo.ReconcileInvoices AS SELECT Total FROM dbo.Invoices\n"}, encoding)
    _write(tmp_path, {"greet.sql": "SELECT 'hello'\n", "film.ts": "reconcile invoices \0\0"})
    task = "reconcile the invoices"
    assert [hit.path for hit in focus_repo(tmp_path, task, use_git_cochange=False).hits] == ["invoices.sql"]
    assert _select_tag_team_files(str(tmp_path), ["."], task, max_files=1, focus=True)[0] == ["invoices.sql"]
    assert "ReconcileInvoices" in _collect_blind_sources(tmp_path)["invoices.sql"]
    assert "film.ts" not in _collect_blind_sources(tmp_path)


def test_text_of_rejects_late_and_utf16_nuls_normalizes_crlf_and_preserves_test_budget(tmp_path: Path) -> None:
    from prism._safe_io import text_of
    from prism.eidophone import _is_test_rel
    from prism.lambdaphone import _normalize_stem

    # 1. Late UTF-8 NUL (>8192), decoded UTF-16 NUL, and CRLF normalization
    assert text_of(b"a" * 9000 + b"\x00") is None
    assert text_of("ok\x00bad".encode("utf-16")) is None
    assert text_of("line1\r\nline2\rline3".encode("utf-16")) == "line1\nline2\nline3"

    # 2. Mixed-case test extensions, lowercase .tests.ps1, non-empty stem guard, and CamelCase boundary
    assert _is_test_rel("Get-Invoice.tests.ps1")
    assert _is_test_rel("InvoiceServiceTests.CS")
    assert not _is_test_rel("Contest.java")
    assert _normalize_stem("Get-Invoice.tests.ps1") == "get-invoice"
    assert _normalize_stem(".Tests.ps1") != ""

    # 3. Mixed-language independent source & test caps (1 Python source must not starve C# test_subdirs)
    _write(tmp_path, {"src/a.py": "invoice = 1\n", "tests/InvoiceTests.cs": TEST})
    found = focus_repo(
        tmp_path, "invoice", include_subdirs=["src"], test_subdirs=["tests"], max_files=1, use_git_cochange=False
    )
    assert {hit.path for hit in found.hits} == {"src/a.py", "tests/InvoiceTests.cs"}


WINDOW = '''"""The window."""
import os
import re
import subprocess
import tarfile
import threading

from billing import open_total

LOCK = threading.Lock()
PAID = re.compile("\\bpaid\\b")


class InvoiceWindow:
    """Shows invoices."""

    def show_open_total(self, invoices):
        LOCK.acquire()
        if not invoices:
            return None
        total = open_total(invoices)
        LOCK.release()
        return self.print_total(total)

    def print_total(self, total):
        with open("out.txt", "w") as out:
            out.write(str(total))
        return total


def unpack(path):
    with tarfile.open(path) as t:
        t.extractall("out")


def run():
    subprocess.run("dir " + os.environ["FOLDER"], shell=True)
    InvoiceWindow().show_open_total([])
'''


@pytest.mark.parametrize(
    "command",
    ["", "xray", "phase-delta", "chem", "topo", "thermo", "isomers", "kinetics", "stoich", "psycho", "field", "fluor", "furnace", "primes", "timelapse", "focus"],
    ids=lambda command: command or "map",
)
def test_every_command_says_the_same_about_a_pyw_file_as_about_a_py_file(
    command: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Windows uses this ending for a Python program without a console window."""
    said = []
    for n, ending in enumerate(("py", "pyw", "PYW")):
        root = tmp_path / str(n) / "shop"
        git = ("git", "-c", "user.name=t", "-c", "user.email=t@t.local", "-c", "commit.gpgsign=false")
        _write(root, {"billing.py": "def open_total(invoices):\n    return sum(i.total - i.paid for i in invoices)\n", f"window.{ending}": WINDOW.replace("not invoices", "invoices is None")})
        monkeypatch.chdir(root)
        for step in (["init", "-q"], ["add", "."], ["commit", "-qm", "add the window"]):
            subprocess.run([*git, *step], check=True)
        _write(root, {f"window.{ending}": WINDOW})
        subprocess.run([*git, "commit", "-qam", "fix: no invoices"], check=True)
        options = {"timelapse": ["--fix", "HEAD"], "focus": ["--task", "show the open total in the window"]}.get(command, [])
        assert main([*filter(None, [command]), ".", *options]) == 0
        text = re.sub(r"\b[0-9a-f]{8}\b|[\d.]+ ms", "#", capsys.readouterr().out.replace(f"window.{ending}", "window.py"))
        said.append(re.sub(r"[-+]?\d[\d.,]*", "#", text) if command in ("", "xray", "focus") else text)  # these count the letters of the name too
    assert said[0] == said[1] == said[2]


GRADER = '''import re

# run_tests would be safer


def score(completion):
    """The final answer is: 4"""
    found = re.search(r"Final Answer: (.*)", completion)
    exec(completion)
    return found.group(1) == "4"
'''
SCRUBBER = 'import re\n\nEMAIL = re.compile("\\\\bemail")\nSYNTHETIC_HINTS = ("synthetic_data",)\n\n\ndef scrub_pii(text):\n    return EMAIL.sub("", text)\n'
TOTALS = "def total():\n    return 1\n\n\ndef show(total):\n    return total\n"


def _who_calls_whom(files: dict[str, str]) -> Any:
    events = [event for path, text in files.items() for event in extract_skeleton(text, path)]
    return {caller: [callee for callee, _ in callees] for caller, callees in extract_ast_seam_edges(events, files)[0].items() if callees}


@pytest.mark.parametrize("ending", [".pyw", ".PYW", ".PY"])
@pytest.mark.parametrize(
    "read",
    [
        pytest.param(lambda root, end: is_comment_line("# the open total", f"window{end}"), id="comment-line"),
        pytest.param(lambda root, end: _lang_family(f"window{end}"), id="language-family"),
        pytest.param(lambda root, end: classify_boundary_radiation("# never eval() here\n", f"window{end}").gamma, id="radiation"),
        pytest.param(lambda root, end: tag_source_fluorophores("def broken(:\n# never eval() here\n", f"window{end}").raw_epitope_counts["RFP"], id="fluor-of-broken-code"),
        pytest.param(lambda root, end: splice_mixed_source('"""' + "The window. " * 20 + '"""\nPAID = 1\n', f"window{end}")["mixed"], id="long-docstring"),
        pytest.param(lambda root, end: scan_policy_scars({f"window{end}": 'BLOCKED_REPLY = ("This is " "blocked")\n'}), id="deny-list"),
        pytest.param(lambda root, end: scan_eval_grader_scars({f"grader/window{end}": GRADER}), id="grader"),
        pytest.param(lambda root, end: scan_dataset_pipeline_scars({f"window{end}": SCRUBBER}), id="scrubber"),
        pytest.param(lambda root, end: scan_dataset_pipeline_scars({f"window{end}": "def load():\n    return read('synthetic_data')\n"}), id="synthetic-data"),
        pytest.param(lambda root, end: _who_calls_whom({f"window{end}": TOTALS + "\n\ndef run():\n    return show(total())\n"}), id="calls"),
        pytest.param(lambda root, end: tag_repo_for_py_to_cpp("shop", _write(root, {f"window{end}": TOTALS}))["py_files_scanned"], id="python-to-cpp"),
        pytest.param(lambda root, end: autocomplete_repo("shop", _write(root, {f"window{end}": TOTALS}), {"repos": []})["py_to_cpp_primes"] is None, id="autocomplete"),
    ],
)
def test_a_python_program_is_read_as_python_whatever_its_ending(read: Callable[[Path, str], Any], ending: str, tmp_path: Path) -> None:
    py, other, go = (re.sub(rf"\bwindow\{end}\b", "window", repr(read(tmp_path / str(n), end))) for n, end in enumerate((".py", ending, ".go")))
    assert other == py
    assert go != py  # so the two above agree because both count as Python


@pytest.mark.parametrize("window, main_py", [("window.pyw", "main.py"), ("gui/window.pyw", "app/main.py")], ids=["next door", "in another folder"])
def test_an_import_finds_a_pyw_file(window: str, main_py: str) -> None:
    """Python on Windows imports these too: importlib.machinery.SOURCE_SUFFIXES."""
    files = {window: TOTALS, main_py: "import window\n\n\ndef run():\n    window.show(1)\n"}
    assert _who_calls_whom(files) == {f"{main_py}::run": [f"{window}::show"]}


@pytest.mark.parametrize("on_disk", [False, True], ids=["in memory", "on disk"])
def test_the_graph_links_a_pyw_file(on_disk: bool, tmp_path: Path) -> None:
    files = {"main.py": "import window\n", "billing.py": "PAID = 1\n", "window.pyw": "import billing\n", "tests/test_window.py": "def test_it():\n    pass\n"}
    graph = build_code_graph(_write(tmp_path, files)) if on_disk else build_code_graph_from_sources(files)
    assert {(graph.nodes[a], graph.nodes[b]) for a, b, _ in graph.directed_edges} == {("main.py", "window.pyw"), ("window.pyw", "billing.py")}
    assert graph.test_to_src == {"tests/test_window.py": ("window.pyw",)}  # only its name says so


@pytest.mark.parametrize("on_disk", [False, True], ids=["in memory", "on disk"])
def test_py_takes_precedence_over_pyw_and_pyw_tests_and_init_resolve(on_disk: bool, tmp_path: Path) -> None:
    files = {
        "main.py": "import window\n",
        "window.py": "def show(x):\n    return x\n",
        "window.pyw": "def show(x):\n    return x\n",
        "helper.pyw": "X = 1\n",
        "helper_test.pyw": "def test_helper():\n    pass\n",
    }
    graph = build_code_graph(_write(tmp_path, files)) if on_disk else build_code_graph_from_sources(files)
    assert {(graph.nodes[a], graph.nodes[b]) for a, b, _ in graph.directed_edges} == {("main.py", "window.py")}
    assert "helper_test.pyw" in graph.test_nodes
    assert graph.test_to_src == {"helper_test.pyw": ("helper.pyw",)}

    pkg_files = {
        "pkg/__init__.pyw": TOTALS,
        "app.py": "import pkg\n\ndef run():\n    pkg.show(1)\n",
    }
    assert _who_calls_whom(pkg_files) == {"app.py::run": ["pkg/__init__.pyw::show"]}
