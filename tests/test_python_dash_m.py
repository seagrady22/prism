"""`python -m prism` puts the current folder before Python's own library. Nothing in a project may run in its place."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

PRISM_ROOT = Path(__file__).resolve().parents[1]


def _run(folder: Path, *command: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(PRISM_ROOT)}
    env.pop("PYTHONSAFEPATH", None)
    return subprocess.run([sys.executable, *command], cwd=folder, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)


@pytest.mark.parametrize(
    "command",
    [
        "-m prism src",
        "-mprism src",
        "-m prism xray src",
        "-m prism.mcp_server --help",
        "-m prism.tag_team plan --root . --paths src --task pay",
    ],
)
def test_a_command_runs_nothing_of_the_project(command: str, tmp_path: Path) -> None:
    for file in ("secrets.py", "random.py", "string.py", "token.py", "logging.py", "email/__init__.py", "lab/__init__.py", "lab/spectrum.py"):
        (tmp_path / file).parent.mkdir(exist_ok=True)
        (tmp_path / file).write_text("raise SystemExit('this is the project')\n", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "pay.py").write_text("def pay(hours):\n    return hours * 2\n", encoding="utf-8")
    ran = _run(tmp_path, *command.split())
    assert (ran.returncode, ran.stderr) == (0, "")


def test_a_program_that_uses_prism_keeps_its_folder(tmp_path: Path) -> None:
    (tmp_path / "tool").mkdir()
    (tmp_path / "tool" / "__init__.py").write_text("import prism\nimport rates\n", encoding="utf-8")
    (tmp_path / "tool" / "__main__.py").write_text("import rates\n\nprint(rates.NIGHT)\n", encoding="utf-8")
    (tmp_path / "rates.py").write_text("NIGHT = 42\n", encoding="utf-8")
    ran = _run(tmp_path, "-m", "tool")
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, "42\n", "")


@pytest.mark.parametrize(
    ("argv", "started_as", "leaves"),
    [
        (["-m"], ["python", "-m", "prism"], True),
        (["-m", "-m", "x"], ["python", "-X", "utf8", "-um", "prism.hub", "-m", "x"], True),
        (["-m"], ["python", "-m", "prismatic"], False),
        (["-m", "prism"], ["python", "-m", "tool", "prism"], False),
        (["-m", "a", "b"], ["host.exe"], False),
        (["prism.exe"], ["python", "prism.exe"], False),
        ([""], [""], False),
    ],
)
def test_only_prism_itself_leaves_the_folder(
    argv: list[str], started_as: list[str], leaves: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    start = PRISM_ROOT / "prism" / "__init__.py"

    def stays(folder: Path, first: str | None = None) -> bool:
        monkeypatch.chdir(folder)
        first = first or os.getcwd()
        monkeypatch.setattr(sys, "argv", list(argv))
        monkeypatch.setattr(sys, "orig_argv", list(started_as))
        monkeypatch.setattr(sys, "path", [first, *before])
        exec(compile(start.read_bytes(), str(start), "exec"), {"__name__": "prism", "__file__": str(start)})
        return sys.path == [first, *before]

    before = list(sys.path)
    assert stays(tmp_path) is not leaves
    assert stays(PRISM_ROOT)
    assert stays(tmp_path, first=str(tmp_path / "another"))
    monkeypatch.setattr(sys, "flags", SimpleNamespace(safe_path=True))  # python -P adds no folder, so the first one is wanted
    assert stays(tmp_path)
