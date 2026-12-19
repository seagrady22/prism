"""File names as git hands them over: by default été.py comes as "\\303\\251t\\303\\251.py", and each starts at the top of the repository."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from prism._safe_io import git_prefix
from prism.bio_primitives import compute_git_evolutionary_ms
from prism.eidophone import analyze_modal_mismatch, build_code_graph
from prism.replay import OutputSetSpec, ReplayArm, _file_at, _git_diff_stats, _gold_files, compute_patch_delta, run_replay_suite
from prism.timelapse import _discover_symbols_in_commit, _extract_blame_ancestors, trace_security_timelapse

NAMES = ["plain.py", "été.py"]


def _git(repo: Path, *args: str) -> str:
    cmd = ["git", "-c", "user.name=t", "-c", "user.email=t@t.local", "-C", str(repo), *args]
    return subprocess.run(cmd, check=True, capture_output=True, encoding="utf-8").stdout.strip()


@pytest.fixture(params=[".", "services/café"], ids=["a repository", "a folder of one"])
def repo(request: pytest.FixtureRequest, tmp_path: Path) -> Path:
    """Both files change together in four commits."""
    folder = tmp_path / request.param
    folder.mkdir(parents=True, exist_ok=True)
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "core.quotepath", "true")  # ensure global user config cannot mask regressions
    for step in range(4):
        for name in NAMES:
            (folder / name).write_text(f"def f(x):\n    return x + {step}\n", encoding="utf-8")
        _git(tmp_path, "add", "-A")
        _git(tmp_path, "commit", "-qm", f"fix: step {step}")
    return folder


def test_replay_names_the_files_of_a_change(repo: Path) -> None:
    assert _gold_files(repo, "HEAD") == set(NAMES)
    assert compute_patch_delta(repo, "HEAD~1", "HEAD", "", NAMES)["got_and_needed_files"] == NAMES
    (repo / "été.py").write_text("def f(x):\n    return 0\n", encoding="utf-8")
    (repo / "año.py").write_text("y = 1\n", encoding="utf-8")
    assert sorted(_git_diff_stats(repo)[1]) == ["año.py", "été.py"]


def test_replay_brings_in_files_of_the_real_commit(repo: Path) -> None:
    """After the AI tool is done, so that an error here would lose a paid run."""
    assert b"x + 3" in _file_at(repo, "HEAD", "./plain.py")
    check = f'"{sys.executable}" -c "assert \'x + 3\' in open(\'plain.py\').read()"'
    later = OutputSetSpec(name="later", verify_cmd=check, commit="HEAD", inject_files=("plain.py",))
    [result] = run_replay_suite(
        repo, "HEAD~1", [ReplayArm(name="a", prompt="p")], verify_cmd=check,
        gold_commit="HEAD", gold_test_files=("plain.py",), output_sets=[later], dry_run=True,
    )
    assert result.verify_passed and result.output_horizons["later"]["passed"]


def test_timelapse_finds_what_a_fix_changed(repo: Path) -> None:
    assert sorted(_discover_symbols_in_commit(repo, _git(repo, "rev-parse", "HEAD"))) == [(name, "f") for name in NAMES]
    report = trace_security_timelapse(repo, "été.py", "f", ["HEAD"])
    assert report["security_fix_commits_count"] == 1 and len(report["frames"]) == 4
    assert _extract_blame_ancestors(repo, "HEAD", "since_moved/été.py")  # found by its name
    # User diff.relative=true must not break root-relative blob reads in a subfolder
    _git(repo, "config", "diff.relative", "true")
    rel_report = trace_security_timelapse(repo, "été.py", "f", ["HEAD"])
    assert len(rel_report["frames"]) == 4


def test_git_prefix_returns_empty_without_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "")
    assert git_prefix(tmp_path) == ""


def test_modal_mismatch_in_subfolder_ignores_outside_commits(tmp_path: Path) -> None:
    sub = tmp_path / "services" / "café"
    other = tmp_path / "other"
    sub.mkdir(parents=True)
    other.mkdir()
    _git(tmp_path, "init", "-q")
    for step in range(3):
        for name in NAMES:
            (sub / name).write_text(f"def f(x):\n    return x + {step}\n", encoding="utf-8")
        _git(tmp_path, "add", "-A")
        _git(tmp_path, "commit", "-qm", f"sub {step}")
    for step in range(4):
        (other / "noise.py").write_text(f"N = {step}\n", encoding="utf-8")
        _git(tmp_path, "add", "-A")
        _git(tmp_path, "commit", "-qm", f"other {step}")
    graph = build_code_graph(sub)
    res = analyze_modal_mismatch(sub, graph, max_commits=3, min_cochanges=3)
    assert res["commits_scanned"] == 3 and len(res["hidden_contracts"]) == 1


def test_the_churn_report_counts_every_commit(repo: Path) -> None:
    files = compute_git_evolutionary_ms(repo, NAMES)["files"]
    assert [files[name]["commits"] for name in NAMES] == [4, 4]
    newest = compute_git_evolutionary_ms(repo, NAMES, max_commits=3)["files"]  # git is asked in another way for these
    assert all(newest[name]["commits"] for name in NAMES)


def test_files_that_change_together_are_found(repo: Path) -> None:
    res = analyze_modal_mismatch(repo, build_code_graph(repo))
    assert res["commits_scanned"] == 4 and len(res["hidden_contracts"]) == 1
    assert all(name in str(res["hidden_contracts"]) for name in NAMES)
