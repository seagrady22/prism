"""Windows opens no path over 260 characters, unless its own setting is on or the program says it copes with them."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(os.name != "nt", reason="only Windows has this limit")

PRISM_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def project(tmp_path: Path):
    """Two files. The path of deep.py is over 260 characters long, which git can check out."""
    (tmp_path / "app.py").write_text("def near(x):\n    return x\n", encoding="utf-8")
    folder = "\\\\?\\" + str(tmp_path.joinpath(*["a_folder_with_a_rather_long_name"] * 8))
    os.makedirs(folder)
    with open(folder + "\\deep.py", "w", encoding="utf-8") as out:
        out.write("def far(x):\n    return x\n")
    try:
        yield tmp_path
    finally:
        shutil.rmtree("\\\\?\\" + str(tmp_path / "a_folder_with_a_rather_long_name"), ignore_errors=True)


def _run(project: Path, *argv: str, stdin: str = "") -> str:
    env = {**os.environ, "PYTHONPATH": str(PRISM_ROOT)}
    cmd = [sys.executable, "-m", *argv]
    return subprocess.run(cmd, cwd=project, env=env, input=stdin, capture_output=True, encoding="utf-8", timeout=120, check=True).stdout


def test_commands_read_a_file_with_a_long_path(project: Path) -> None:
    assert "::far" in _run(project, "prism", ".")
    assert "(2 files" in _run(project, "prism", "xray", ".")
    assert "far" in _run(project, "prism", "primes", ".")  # one unreadable file used to stop this one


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
