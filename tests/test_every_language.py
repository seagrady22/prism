"""What the map reads, the commands that pick files for a task see as well: C#, Java, PowerShell, files in UTF-16."""
from __future__ import annotations

from pathlib import Path

import pytest

from prism._tag_team_plan import _select_tag_team_files, discover_target_paths
from prism.autocomplete import _collect_blind_sources
from prism.eidophone import _SUPPORTED_GRAPH_EXTS
from prism.furnace import analyze_paths_focus
from prism.lambdaphone import focus_repo
from prism.lang_registry import PROGRAM_SUFFIXES, SUPPORTED_SKELETON_SUFFIXES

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


def test_the_tag_team_and_the_furnace_take_every_language(tmp_path: Path) -> None:
    files = {f"Invoice{suffix}" for suffix in PROGRAM_SUFFIXES}
    _write(tmp_path, {name: "invoice = open_total(month)\n" for name in files} | {"photo.png": "", "notes.txt": ""})
    assert set(discover_target_paths(tmp_path, ["."], max_files=500)) == files
    assert analyze_paths_focus([str(tmp_path)])["files_analyzed"] == len(files)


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
