"""A wrong path, commit or file gets one clear line. Before, it got a traceback, or no word at all."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

import prism
from prism._safe_io import git_problem
from prism.cli import main as cli_main
from prism.hub import main as hub_main
from prism.replay import main as replay_main


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The current folder: a repository with two commits, of which only the second changes a function."""
    monkeypatch.setenv("LC_ALL", "C")  # git's own words, in English
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "empty_gitconfig"))
    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.chdir(root)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t.local", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "init", "-q"], check=True)
    for step in range(2):
        (root / "app.py").write_text(f"def f(x):\n    return x + {step}\n", encoding="utf-8")
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-qm", f"step {step}"], check=True)
    return root


def _spec(repo: Path, encoding: str = "utf-8", /, **changes: str) -> list[str]:
    spec = {"repo": str(repo), "base_commit": "HEAD", "verify_cmd": "exit 0", "arms": [{"name": "a", "prompt": "p"}], **changes}
    path = repo.parent / "spec.json"
    path.write_text(json.dumps(spec), encoding=encoding)
    return ["--dry-run", "--spec", str(path)]


def _refusal(capsys: pytest.CaptureFixture[str], main, argv: list[str]) -> str:
    with pytest.raises(SystemExit) as stop:
        main(argv)
    assert stop.value.code == 2
    err = capsys.readouterr().err
    assert "Traceback (most recent call last):" not in err
    return err.splitlines()[-1]


def test_xray_names_a_missing_folder(capsys: pytest.CaptureFixture[str]) -> None:
    assert "no such file or folder: nowhere" in _refusal(capsys, cli_main, ["xray", "nowhere"])
    msg = _refusal(capsys, cli_main, ["xray", "x" * 5000])
    assert "no such file or folder" in msg or "cannot access" in msg


def test_a_missing_folder_is_named_not_taken_for_an_empty_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "app.py").write_text("def pay(x):\n    return x\n", encoding="utf-8")
    assert "no such file or folder: nowhere" in _refusal(capsys, cli_main, ["phase-delta", "app.py", "nowhere"])
    for option in ([], ["--no-git"], ["--json"]):
        assert "no such folder: nowhere" in _refusal(capsys, cli_main, ["focus", "nowhere", "--task", "pay", *option])
    assert "not a folder: app.py" in _refusal(capsys, cli_main, ["focus", "app.py", "--task", "pay"])
    monkeypatch.setattr("prism.hub.make_http_server", lambda *_, **__: pytest.fail("the hub starts"))
    assert "no such folder: nowhere" in _refusal(capsys, hub_main, ["serve", "--repo", "nowhere", "--port", "0"])
    assert [p.name for p in tmp_path.iterdir()] == ["app.py"]  # the hub made the folder, and served it
    for argv in (
        ["scan", "nowhere"],
        ["cluster", ".", "nowhere"],
        ["identify", "app.py", "--against", "nowhere"],
        ["identify", "nowhere", "--against", "."],
    ):
        assert "no such file or folder: nowhere" in _refusal(capsys, cli_main, ["fingerprint", *argv])
    assert "no such file or folder:" in _refusal(capsys, cli_main, ["xray", "bad\x00path"])
    assert cli_main(["mcp-config", "--root", ".", "--root", "nowhere", "--root", "nowhere", "--root", "absent/.."]) == 0
    assert capsys.readouterr().err.splitlines() == ["note: there is no folder nowhere, and the server does not start without it"]

    orig_stat = os.stat

    def denied(path: str | os.PathLike[str], **kw: object) -> os.stat_result:
        if os.fspath(path).endswith("app.py"):
            raise PermissionError(13, "denied", path)
        return orig_stat(path, **kw)

    monkeypatch.setattr(os, "stat", denied)
    assert "cannot access app.py: " in _refusal(capsys, cli_main, ["xray", "app.py"])
    assert cli_main(["mcp-config", "--root", "app.py"]) == 0
    assert capsys.readouterr().err.splitlines()[0].startswith("note: cannot access app.py:")


def test_timelapse_says_why_it_cannot_trace(repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert "nowhere" in _refusal(capsys, cli_main, ["timelapse", ".", "--fix", "nowhere"])
    assert "not a git repository" in _refusal(capsys, cli_main, ["timelapse", str(tmp_path), "--fix", "HEAD"])
    assert "Symbol 'g' not found" in _refusal(capsys, cli_main, ["timelapse", ".", "--file", "app.py", "--symbol", "g"])
    assert cli_main(["timelapse", ".", "--fix", "HEAD~1"]) == 0  # the first commit has nothing before it
    assert "No changed Python function" in capsys.readouterr().err
    assert cli_main(["timelapse", ".", "--fix", "nowhere", "--fix", "HEAD", "--json"]) == 0  # one good commit is enough
    assert json.loads(capsys.readouterr().out)["symbol"] == "f"


def test_replay_says_why_it_cannot_start(repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert "nowhere" in _refusal(capsys, replay_main, _spec(repo, base_commit="nowhere"))
    assert "nowhere" in _refusal(capsys, replay_main, _spec(repo, gold_commit="nowhere"))
    assert "not a git repository" in _refusal(capsys, replay_main, _spec(repo, repo=str(tmp_path)))
    assert "cannot read gone.json" in _refusal(capsys, replay_main, ["--spec", "gone.json"])
    (tmp_path / "spec.json").write_text("{not json", encoding="utf-8")
    assert "cannot read" in _refusal(capsys, replay_main, ["--spec", str(tmp_path / "spec.json")])
    for bad_spec in ("[]", "{}", '{"repo": ".", "base_commit": "HEAD", "arms": [null]}'):
        (tmp_path / "bad_shape.json").write_text(bad_spec, encoding="utf-8")
        assert "cannot read" in _refusal(capsys, replay_main, ["--spec", str(tmp_path / "bad_shape.json")])
    assert "invalid commit" in _refusal(capsys, replay_main, _spec(repo, base_commit="--help"))
    assert "cannot read" in git_problem(repo, "HEAD\x00bad")
    assert "empty" in git_problem("", "HEAD")


def test_both_say_when_git_is_missing(repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    argv = _spec(repo)
    monkeypatch.setenv("PATH", str(repo))
    assert "git is not installed" in _refusal(capsys, replay_main, argv)
    assert "git is not installed" in _refusal(capsys, cli_main, ["timelapse", ".", "--fix", "HEAD"])


@pytest.mark.parametrize("encoding", ["utf-16", "utf-8-sig"])
def test_replay_reads_a_spec_that_powershell_wrote(repo: Path, encoding: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert replay_main(_spec(repo, encoding)) == 0
    assert "PROMPT-TOKEN COMPARISON" in capsys.readouterr().out


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_main(["--version"]) == 0
    assert capsys.readouterr().out == f"prism {prism.__version__}\n"
