"""A folder can hold more than a call takes, or files that are too large or can't be read. The answer says so."""
from __future__ import annotations

import builtins
import os
from pathlib import Path
from typing import Any

import pytest

from prism import mcp_server, tag_team
from prism.mcp_server import PrismMCPServer

CALLS: tuple[tuple[str, dict[str, Any]], ...] = (
    ("skeleton", {}),
    ("skeleton", {"pack": "lossless"}),
    ("session", {"op": "start"}),
    ("spectrum", {"audit": "xray"}),
    ("packet", {"task": "rate", "focus_top_k": 0}),
)
LIMIT = "a call takes up to 3 files and 4 MB. Name folders or files to see others"


@pytest.fixture
def shop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> PrismMCPServer:
    """Five files and an empty one, for a server that takes three per call."""
    (tmp_path / "src").mkdir()
    for i in range(5):
        (tmp_path / "src" / f"m{i}.py").write_text(f"def rate_{i}(hours):\n    return hours * {i}\n", encoding="utf-8")
    (tmp_path / "src" / "__init__.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(mcp_server, "MAX_FILES_PER_CALL", 3)
    return PrismMCPServer(allowed_roots=[str(tmp_path)])


def _call(server: PrismMCPServer, tool: str, *paths: str, **arguments: Any) -> dict[str, Any]:
    return getattr(server, f"tool_prism_{tool}")({"paths": list(paths), **arguments})


def _lock(monkeypatch: pytest.MonkeyPatch, *names: str) -> None:
    """Make files unreadable the way another program does it on Windows, or a cloud folder that is offline."""

    def opens(path: Any, *args: Any, **options: Any) -> Any:
        if Path(path).name in names:
            raise PermissionError(13, "Permission denied", str(path))
        return builtins.open(path, *args, **options)

    monkeypatch.setattr(mcp_server, "open", opens, raising=False)


@pytest.mark.parametrize(("tool", "arguments"), CALLS)
def test_the_answer_says_how_many_files_a_call_did_not_take(shop: PrismMCPServer, tool: str, arguments: dict[str, Any]) -> None:
    part = _call(shop, tool, "src", **arguments)
    assert [f["path"] if tool == "spectrum" else f for f in part["files"]] == ["src/m0.py", "src/m1.py", "src/m2.py"]
    assert part["files_left_out"] == f"2 more files: {LIMIT}"
    assert "files_left_out" not in _call(shop, tool, "src/m3.py", "src/m4.py", **arguments)


def test_a_file_that_was_named_keeps_its_place_beside_a_full_folder(shop: PrismMCPServer) -> None:
    for paths in (("src", "src/m4.py"), ("src/m4.py", "src")):
        both = _call(shop, "skeleton", *paths)
        assert sorted(both["files"]) == ["src/m0.py", "src/m1.py", "src/m4.py"]
        assert both["files_left_out"] == f"2 more files: {LIMIT}"


def test_folders_share_the_places_of_a_call(shop: PrismMCPServer) -> None:
    (Path(shop.allowed_roots[0]) / "lib").mkdir()
    for i in range(2):
        (Path(shop.allowed_roots[0]) / "lib" / f"n{i}.py").write_text(f"def n{i}():\n    return {i}\n", encoding="utf-8")
    part = _call(shop, "skeleton", "lib", "src")
    assert part["files"] == ["lib/n0.py", "lib/n1.py", "src/m0.py"]
    assert part["files_left_out"] == f"4 more files: {LIMIT}"


def test_a_folder_says_which_files_are_too_large_or_cannot_be_read(shop: PrismMCPServer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_server, "MAX_FILE_BYTES", 100)
    (Path(shop.allowed_roots[0]) / "src" / "big.py").write_text("PAID = 1\n" * 50, encoding="utf-8")
    _lock(monkeypatch, "m0.py", "m1.py")
    part = _call(shop, "skeleton", "src")
    assert part["files"] == ["src/m2.py", "src/m3.py", "src/m4.py"]
    assert part["files_left_out"] == "src/big.py (too large); src/m0.py, src/m1.py (can't be read)"
    assert _call(shop, "skeleton", "src", blind=True)["files_left_out"] == "1 (too large); 2 (can't be read)"

    _lock(monkeypatch, *(f"m{i}.py" for i in range(5)))
    with pytest.raises(ValueError, match=r"no supported .* files, but src/big\.py \(too large\); src/m0\.py, .* \(can't be read\)\.$"):
        _call(shop, "skeleton", "src")
    with pytest.raises(FileNotFoundError, match=r"^Unable to read file: src/m3\.py \(Permission denied\)$"):
        _call(shop, "skeleton", "src/m3.py")


def test_a_folder_that_cannot_be_opened_is_named(shop: PrismMCPServer, monkeypatch: pytest.MonkeyPatch) -> None:
    root = Path(shop.allowed_roots[0])
    (root / "lib").mkdir()
    (root / "lib" / "n0.py").write_text("def n0():\n    return 0\n", encoding="utf-8")
    scandir = os.scandir

    def scans(path: Any) -> Any:
        if Path(path).name == "src":
            raise PermissionError(13, "Permission denied", str(path))
        return scandir(path)

    monkeypatch.setattr(os, "scandir", scans)
    part = _call(shop, "skeleton", ".")
    assert (part["files"], part["files_left_out"]) == (["lib/n0.py"], "src/ (can't be read)")
    with pytest.raises(ValueError, match=r"^Directory 'src' contains no .* files, but src/ \(can't be read\)\.$"):
        _call(shop, "skeleton", "src")


def test_the_tag_team_names_a_file_that_cannot_be_read(
    shop: PrismMCPServer, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _lock(monkeypatch, "m1.py")
    assert tag_team.main(["plan", "--root", shop.allowed_roots[0], "--paths", "src", "--max-files", "3", "--task", "rate"]) == 2
    assert capsys.readouterr().err == "tag-team error: Unable to read file: src/m1.py (Permission denied)\n"


def test_files_over_the_size_of_a_call_are_counted_and_smaller_ones_still_fit(shop: PrismMCPServer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_server, "MAX_FILES_PER_CALL", 9)
    monkeypatch.setattr(mcp_server, "MAX_TOTAL_BYTES", 250)
    (Path(shop.allowed_roots[0]) / "src" / "m1.py").write_text("PAID = 1\n" * 25, encoding="utf-8")
    part = _call(shop, "skeleton", "src")
    assert part["files"] == ["src/m0.py", "src/m2.py", "src/m3.py", "src/m4.py"]
    assert part["files_left_out"].startswith("1 more file: a call takes up to 9 files and ")


def test_prism_packet_says_which_files_it_did_not_compare(shop: PrismMCPServer, monkeypatch: pytest.MonkeyPatch) -> None:
    whole = _call(shop, "packet", "src", task="rate")
    assert whole["lambdaphone"]["scanned_files"] == 5 and "files_left_out" not in whole
    monkeypatch.setattr(mcp_server, "MAX_FOCUS_SCAN_FILES", 4)
    part = _call(shop, "packet", "src", "src/m4.py", task="rate_4")
    assert part["lambdaphone"]["scanned_files"] == 4 and "src/m4.py" in part["files"]
    assert part["files_left_out"] == "1 more file: prism_packet compares up to 4 files and 16 MB. Name folders or files to see others"

    monkeypatch.setattr(mcp_server, "MAX_FOCUS_SCAN_FILES", 600)
    size = (Path(shop.allowed_roots[0]) / "src" / "m4.py").stat().st_size
    for most in (2 * size, 2 * size + 1):
        monkeypatch.setattr(mcp_server, "MAX_FOCUS_SCAN_BYTES", most)
        part = _call(shop, "packet", "src", "src/m4.py", task="rate_4")
        assert part["lambdaphone"]["scanned_files"] == 2 and "src/m4.py" in part["files"]
        assert part["files_left_out"].startswith("3 more files: prism_packet compares up to 600 files")


def test_counting_stops_in_a_very_large_folder(shop: PrismMCPServer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_server, "MAX_FILES_PER_CALL", 1)
    monkeypatch.setattr(mcp_server, "MAX_COUNTED_LEFT_OUT", 3)
    visited: set[str] = set()
    real_stat = os.stat

    def counted_stat(path: Any, *args: Any, **kwargs: Any) -> Any:
        if Path(path).parent.name == "src":
            visited.add(Path(path).name)
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", counted_stat)
    assert _call(shop, "skeleton", "src")["files_left_out"].startswith("3+ more files: ")
    # 1 taken (m0.py) + 3 counted (m1..m3.py); m4.py is never visited once the count ceiling hits
    assert "m4.py" not in visited


def test_named_file_reserves_bytes_and_overlapping_or_empty_folders_account_cleanly(
    shop: PrismMCPServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = Path(shop.allowed_roots[0])
    # Named file after folder still succeeds under a tight byte cap
    monkeypatch.setattr(mcp_server, "MAX_FILES_PER_CALL", 9)
    size = (root / "src" / "m4.py").stat().st_size
    monkeypatch.setattr(mcp_server, "MAX_TOTAL_BYTES", size * 2 + 1)
    for paths in (("src", "src/m4.py"), ("src/m4.py", "src")):
        part = _call(shop, "skeleton", *paths)
        assert "src/m4.py" in part["files"]
        assert len(part["files"]) == 2
        assert part["files_left_out"].startswith("3 more files: ")

    # Overlapping folders do not consume duplicate slots or double-count skipped files
    monkeypatch.setattr(mcp_server, "MAX_FILES_PER_CALL", 3)
    monkeypatch.setattr(mcp_server, "MAX_TOTAL_BYTES", 4_000_000)
    dup = _call(shop, "skeleton", "src", "src")
    assert dup["files"] == ["src/m0.py", "src/m1.py", "src/m2.py"]
    assert dup["files_left_out"] == f"2 more files: {LIMIT}"

    # An empty second folder still errors without blaming an earlier folder's overflow
    (root / "empty").mkdir()
    with pytest.raises(ValueError, match=r"^Directory 'empty' contains no supported non-sensitive source files\.$"):
        _call(shop, "skeleton", "src", "empty")


def test_unreadable_folder_error_with_no_filename_does_not_crash(
    shop: PrismMCPServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    def walk_with_none(path: Any, onerror: Any = None) -> Any:
        if onerror is not None:
            onerror(PermissionError(13, "Permission denied"))
        return iter(())

    monkeypatch.setattr(mcp_server, "walk_folders", walk_with_none)
    with pytest.raises(ValueError, match=r"^Directory 'src' contains no supported non-sensitive source files\.$"):
        _call(shop, "skeleton", "src")
