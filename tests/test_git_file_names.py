"""File names with an accent, as git hands them over: by default été.py comes as "\\303\\251t\\303\\251.py"."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from prism.bio_primitives import compute_git_evolutionary_ms
from prism.eidophone import analyze_modal_mismatch, build_code_graph
from prism.replay import _git_diff_stats, _gold_files, compute_patch_delta
from prism.timelapse import _discover_symbols_in_commit

NAMES = ["plain.py", "été.py"]


def _git(repo: Path, *args: str) -> str:
    cmd = ["git", "-c", "user.name=t", "-c", "user.email=t@t.local", "-C", str(repo), *args]
    return subprocess.run(cmd, check=True, capture_output=True, encoding="utf-8").stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Both files change together in four commits."""
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "core.quotepath", "true")  # ensure global user config cannot mask regressions
    for step in range(4):
        for name in NAMES:
            (tmp_path / name).write_text(f"def f(x):\n    return x + {step}\n", encoding="utf-8")
        _git(tmp_path, "add", "-A")
        _git(tmp_path, "commit", "-qm", f"fix: step {step}")
    return tmp_path


def test_replay_names_the_files_of_a_change(repo: Path) -> None:
    assert _gold_files(repo, "HEAD") == set(NAMES)
    assert compute_patch_delta(repo, "HEAD~1", "HEAD", "", NAMES)["got_and_needed_files"] == NAMES
    (repo / "été.py").write_text("def f(x):\n    return 0\n", encoding="utf-8")
    (repo / "año.py").write_text("y = 1\n", encoding="utf-8")
    assert sorted(_git_diff_stats(repo)[1]) == ["año.py", "été.py"]


def test_timelapse_finds_what_a_fix_changed(repo: Path) -> None:
    assert sorted(_discover_symbols_in_commit(repo, _git(repo, "rev-parse", "HEAD"))) == [(name, "f") for name in NAMES]


def test_the_churn_report_counts_every_commit(repo: Path) -> None:
    files = compute_git_evolutionary_ms(repo, NAMES)["files"]
    assert [files[name]["commits"] for name in NAMES] == [4, 4]


def test_files_that_change_together_are_found(repo: Path) -> None:
    res = analyze_modal_mismatch(repo, build_code_graph(repo))
    assert res["commits_scanned"] == 4 and len(res["hidden_contracts"]) == 1
    assert all(name in str(res["hidden_contracts"]) for name in NAMES)
