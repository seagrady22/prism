"""Every command reads the files people really have: UTF-16 from PowerShell, a stray Ctrl-Z, one locked file."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from prism import prompt_lint
from prism._safe_io import read_text_file, safe_collect_source_files
from prism.cli import main

CODE = "def greet(name):\n    # naïve → ok\n    return eval(name)\n"


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16", "utf-16-be"])
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_the_encoding_is_read_from_the_file(tmp_path: Path, encoding: str, newline: str) -> None:
    mark = "\ufeff" if encoding == "utf-16-be" else ""  # "utf-16" writes its own byte-order mark
    path = tmp_path / "app.py"
    path.write_bytes((mark + CODE.replace("\n", newline)).encode(encoding))
    assert read_text_file(path) == CODE
    sources, unreadable = safe_collect_source_files([str(path)], skip_dirs=frozenset(), allowed_suffixes={".py"})
    assert [text.replace("\r\n", "\n") for text in sources.values()] == [CODE]
    assert unreadable == []


def test_a_ctrl_z_does_not_hide_the_rest_of_a_file(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_bytes(b"# note\x1a end of note\r\n" + CODE.encode())
    sources, _ = safe_collect_source_files([str(tmp_path)], skip_dirs=frozenset(), allowed_suffixes={".py"})
    assert "return eval(name)" in "".join(sources.values())


def test_a_utf16_file_is_mapped_like_any_other(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []
    for encoding in ("utf-8", "utf-16"):
        folder = tmp_path / encoding
        folder.mkdir()
        (folder / "app.py").write_bytes(CODE.encode(encoding))
        monkeypatch.chdir(folder)
        for command in (["."], ["chem", "."], ["isomers", "."], ["xray", ".", "--json"]):
            assert main(command) == 0
        out = capsys.readouterr().out
        assert "greet" in out
        seen.append([line for line in out.splitlines() if "greet" in line])
    assert seen[0] == seen[1]


def test_a_diff_redirected_by_powershell_is_linted_like_any_other(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    task = tmp_path / "task.md"
    task.write_text("Goal: greet people by name in app.py. Verify: pytest -q.\n", encoding="utf-8")
    diff = "diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-def greet():\n+def greet(name):\n"
    seen = []
    for encoding in ("utf-8", "utf-16"):
        (tmp_path / "landed.diff").write_bytes(diff.replace("\n", "\r\n").encode(encoding))
        prompt_lint.main(["--file", str(task), "--diff", str(tmp_path / "landed.diff"), "--json"])
        seen.append(json.loads(capsys.readouterr().out))
    assert seen[0] == seen[1]


def test_one_unreadable_file_does_not_stop_the_map(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "app.py").write_text(CODE, encoding="utf-8")
    (tmp_path / "held.py").write_text(CODE, encoding="utf-8")

    def locked(path: Path) -> str:
        if Path(path).name == "held.py":
            raise PermissionError(13, "Permission denied", str(path))
        return read_text_file(path)

    monkeypatch.setattr("prism.skeleton.read_text_file", locked)
    monkeypatch.setattr("prism.func_chem.read_text_file", locked)
    monkeypatch.chdir(tmp_path)
    assert main(["."]) == 0
    seen = capsys.readouterr()
    assert "greet" in seen.out
    assert seen.err == "Skipped held.py: Permission denied\n"
    assert main(["chem", "."]) == 1
    assert capsys.readouterr().err == "error: unreadable input path(s): held.py (PermissionError)\n"
