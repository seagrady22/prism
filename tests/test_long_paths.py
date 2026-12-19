"""Windows opens no path over 260 characters, unless its own setting is on or the program says it copes with them."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from prism._safe_io import _plain_form

pytestmark = pytest.mark.skipif(os.name != "nt", reason="only Windows has this limit")

PRISM_ROOT = Path(__file__).resolve().parents[1]


def _long(path: Path) -> str:
    text = str(path)
    if text.startswith("\\\\?\\"):
        return text
    if text.startswith("\\\\"):
        return "\\\\?\\UNC\\" + text[2:]
    return "\\\\?\\" + text


@pytest.fixture
def project(tmp_path: Path):
    """Two files. The path of deep.py is over 260 characters long, which git can check out."""
    (tmp_path / "app.py").write_text("def near(x):\n    return x\n", encoding="utf-8")
    folder = _long(tmp_path.joinpath(*["a_folder_with_a_rather_long_name"] * 8))
    os.makedirs(folder)
    with open(folder + "\\deep.py", "w", encoding="utf-8") as out:
        out.write("def far(x):\n    return x\n")
    try:
        yield tmp_path
    finally:
        shutil.rmtree(_long(tmp_path / "a_folder_with_a_rather_long_name"), ignore_errors=True)


def _run(project: Path, *argv: str, stdin: str = "") -> str:
    env = {**os.environ, "PYTHONPATH": str(PRISM_ROOT)}
    cmd = [sys.executable, "-m", *argv]
    return subprocess.run(cmd, cwd=project, env=env, input=stdin, capture_output=True, encoding="utf-8", timeout=120, check=True).stdout


def test_commands_read_a_file_with_a_long_path(project: Path) -> None:
    assert "::far" in _run(project, "prism", ".")
    assert "(2 files" in _run(project, "prism", "xray", ".")
    assert "far" in _run(project, "prism", "primes", ".")  # one unreadable file used to stop this one


def test_a_project_opened_in_the_long_form_is_read_like_any_other(project: Path) -> None:
    r"""Rust's ``canonicalize`` returns ``\\?\C:\shop``. A program started in a folder of that form finds neither ``.`` nor ``..``."""
    opened = Path(_long(project))
    for argv in (["prism", "."], ["prism", f"..\\{project.name}\\app.py"], ["prism", f"..\\{project.name}\\*.py"], ["prism", "mcp-config"]):
        assert _run(opened, *argv) == _run(project, *argv)


def test_a_folder_only_the_long_form_can_spell_is_not_mistaken_for_its_neighbour(tmp_path: Path) -> None:
    shop = _long(tmp_path / "shop")
    os.mkdir(shop)
    os.mkdir(shop + ".")  # Windows drops a dot at the end, so C:\shop. is C:\shop
    try:
        assert _plain_form(shop) == str(tmp_path / "shop")
        assert _plain_form(shop + ".") == shop + "."
        assert _plain_form(str(tmp_path)) == str(tmp_path)
    finally:
        os.rmdir(shop + ".")


def test_a_network_folder_in_the_long_form_is_the_one_on_the_server(monkeypatch: pytest.MonkeyPatch) -> None:
    """No server is asked here: the answer Windows would give is made up."""
    monkeypatch.setattr(os.path, "samefile", lambda one, other: True)
    assert _plain_form(r"\\?\UNC\server\share\shop") == r"\\server\share\shop"

    def out_of_reach(one: str, other: str) -> bool:
        raise FileNotFoundError(one)

    monkeypatch.setattr(os.path, "samefile", out_of_reach)
    assert _plain_form(r"\\?\UNC\server\share\shop") == r"\\?\UNC\server\share\shop"


def test_the_server_reads_a_file_with_a_long_path(project: Path) -> None:
    hello = {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}
    calls = [
        {"id": 1, "method": "initialize", "params": hello},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/call", "params": {"name": "prism_skeleton", "arguments": {"paths": ["."]}}},
    ]
    talk = "".join(json.dumps({"jsonrpc": "2.0", **call}) + "\n" for call in calls)
    out = _run(project, "prism.mcp_server", "--root", ".", stdin=talk)
    replies = {msg["id"]: msg for line in out.splitlines() if line.strip() and "id" in (msg := json.loads(line))}
    assert "error" not in replies[2]
    assert "far" in json.dumps(replies[2]["result"])


def test_replay_keeps_a_file_whose_path_is_too_long_for_git(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Git for Windows has a setting of its own for long paths. Replay's copy of a repository lies deeper than the repository."""
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(project / "none"))
    git = ["git", "-c", "core.longpaths=true", "-c", "user.name=t", "-c", "user.email=t@t.local"]
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "base"]):
        subprocess.run([*git, *args], cwd=project, check=True)
    rel_deep = "a_folder_with_a_rather_long_name/" * 8 + "deep.py"
    check_py = (
        "import os, sys; "
        "p = os.path.abspath(sys.argv[1]); "
        "p = chr(92)*2 + '?' + chr(92) + p if os.name == 'nt' else p; "
        "assert 'def far' in open(p, encoding='utf-8').read()"
    )
    tracked = f'git ls-files --error-unmatch "{rel_deep}" && "{sys.executable}" -c "{check_py}" "{rel_deep}"'
    spec = {"repo": ".", "base_commit": "HEAD", "arms": [{"name": "a", "prompt": "p"}], "verify_cmd": tracked}
    (project / "spec.json").write_text(json.dumps(spec), encoding="utf-8")

    _run(project, "prism.replay", "--spec", "spec.json", "--dry-run", "--out-json", "out.json")

    assert json.loads((project / "out.json").read_text(encoding="utf-8"))[0]["verify_exit_code"] == 0
