"""Git prints what the person's own settings ask for. Prism has to read the same change under all of them."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from prism.replay import ReplayArm, _git_diff_stats, compute_patch_delta, run_replay_suite
from prism.timelapse import _discover_symbols_in_commit, _extract_blame_ancestors, _parse_file_history_with_paths


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """app.py in two commits."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "empty_gitconfig"))
    root = tmp_path / "repo"
    root.mkdir()
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t.local", "-c", "commit.gpgsign=false", "-C", str(root)]
    subprocess.run([*git, "init", "-q"], check=True)
    for step in range(2):
        (root / "app.py").write_text(f"def f(x):\n    return x + {step}\n", encoding="utf-8")
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-qm", f"step {step}"], check=True)
    return root


def _set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **settings: str) -> None:
    config = tmp_path / "gitconfig"
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    for name, value in settings.items():
        subprocess.run(["git", "config", "--file", str(config), name.replace("_", "."), value], check=True)


@pytest.mark.parametrize(
    "setting",
    [
        {"diff_noprefix": "true"},
        {"diff_mnemonicPrefix": "true"},
        {"diff_external": "nowhere"},
        {"diff_relative": "true"},
        {"color_ui": "always"},
        {"blame_coloring": "highlightRecent"},
        {"log_showRoot": "false"},
    ],
)
def test_a_change_reads_the_same(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setting: dict[str, str]) -> None:
    _set(tmp_path, monkeypatch, **setting)
    assert compute_patch_delta(repo, "HEAD~1", "HEAD", "", ["app.py"])["got_and_needed_files"] == ["app.py"]
    assert _discover_symbols_in_commit(repo, "HEAD") == [("app.py", "f")]
    assert len(_parse_file_history_with_paths(repo, "app.py")) == 2
    assert len(_extract_blame_ancestors(repo, "HEAD", "app.py")) == 1
    (repo / "app.py").write_text("def f(x):\n    return 0\n", encoding="utf-8")
    assert _git_diff_stats(repo)[1:] == (("app.py",), 1, 1)


def test_replay_runs_for_a_person_who_signs_commits_and_has_hooks(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    hook = tmp_path / "hooks" / "prepare-commit-msg"
    hook.parent.mkdir()
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8", newline="\n")
    hook.chmod(0o755)
    ignore = tmp_path / "global_ignore"
    ignore.write_text("*.py\n", encoding="utf-8")
    for setting in (
        {"commit_gpgsign": "true", "gpg_program": "nowhere"},
        {"core_hooksPath": hook.parent.as_posix()},
        {"core_excludesFile": ignore.as_posix()},
    ):
        _set(tmp_path, monkeypatch, **setting)
        res = run_replay_suite(repo, "HEAD", [ReplayArm(name="a", prompt="p")], verify_cmd="exit 0", dry_run=True, verbose=False)
        assert res[0].verify_exit_code == 0
        (tmp_path / "gitconfig").unlink()
