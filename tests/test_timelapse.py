"""Tests for zero-dep function-level Causal Security Bug Lifetime Timelapse."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from prism.cli import main as cli_main
from prism.timelapse import (
    assess_patch_quality,
    format_timelapse_report,
    trace_commit_timelapses,
    trace_security_timelapse,
)


def _git(repo: Path, args: list[str], *, date: str) -> str:
    env = dict(
        os.environ,
        GIT_AUTHOR_NAME="Test Dev",
        GIT_AUTHOR_EMAIL="dev@example.com",
        GIT_COMMITTER_NAME="Test Dev",
        GIT_COMMITTER_EMAIL="dev@example.com",
        GIT_AUTHOR_DATE=f"{date}T12:00:00Z",
        GIT_COMMITTER_DATE=f"{date}T12:00:00Z",
    )
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    return proc.stdout.strip()


def _build_synthetic_cve_repo(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """Create a real local git repo with birth -> invisible chore -> rename -> causal edit -> fix."""
    repo = tmp_path / "demo_repo"
    repo.mkdir()
    _git(repo, ["init", "-b", "main"], date="2020-01-01")

    # 1. Birth commit: naive path join (high pressure, no boundary guard)
    f_old = repo / "utils.py"
    f_old.write_text(
        "import os\n\n"
        "def helper(x):\n"
        "    return x + 1\n\n"
        "def safe_join(base, name):\n"
        "    if not name or name == '/':\n"
        "        return None\n"
        "    return os.path.join(base, name)\n",
        encoding="utf-8",
    )
    _git(repo, ["add", "utils.py"], date="2020-01-10")
    _git(repo, ["commit", "-m", "Add initial safe_join"], date="2020-01-10")
    sha_birth = _git(repo, ["rev-parse", "HEAD"], date="2020-01-10")

    # 2. Invisible chore commit: docstring + type annotations + unrelated sibling edit
    f_old.write_text(
        "import os\n\n"
        "def helper(x: int) -> int:\n"
        "    return x + 2\n\n"
        "def safe_join(base: str, name: str) -> str | None:\n"
        '    """Join a relative filename onto base."""\n'
        "    if not name or name == '/':\n"
        "        return None\n"
        "    return os.path.join(base, name)\n",
        encoding="utf-8",
    )
    _git(repo, ["add", "utils.py"], date="2021-06-15")
    _git(repo, ["commit", "-m", "chore: add type hints and docstring"], date="2021-06-15")
    sha_chore = _git(repo, ["rev-parse", "HEAD"], date="2021-06-15")

    # 3. Directory move (`utils.py` -> `src/utils.py`)
    (repo / "src").mkdir()
    _git(repo, ["mv", "utils.py", "src/utils.py"], date="2022-03-01")
    _git(repo, ["commit", "-m", "refactor: move module to src/"], date="2022-03-01")
    f_new = repo / "src" / "utils.py"

    # 4. Causal blame mutation: alters the vulnerable join line
    f_new.write_text(
        "import os\n\n"
        "def helper(x: int) -> int:\n"
        "    return x + 2\n\n"
        "def safe_join(base: str, name: str) -> str | None:\n"
        '    """Join a relative filename onto base."""\n'
        "    if not name or name == '/':\n"
        "        return None\n"
        "    joined = os.path.join(base, name.lstrip('/'))\n"
        "    return joined\n",
        encoding="utf-8",
    )
    _git(repo, ["add", "src/utils.py"], date="2023-08-20")
    _git(repo, ["commit", "-m", "strip leading slash in safe_join"], date="2023-08-20")
    sha_causal = _git(repo, ["rev-parse", "HEAD"], date="2023-08-20")

    # 5. Security fix: realpath + commonpath guard + ValueError
    f_new.write_text(
        "import os\n\n"
        "def helper(x: int) -> int:\n"
        "    return x + 2\n\n"
        "def safe_join(base: str, name: str) -> str:\n"
        '    """Safely join a relative filename inside base."""\n'
        "    if not name or os.path.isabs(name):\n"
        "        raise ValueError('invalid path')\n"
        "    root = os.path.realpath(base)\n"
        "    target = os.path.realpath(os.path.join(root, name))\n"
        "    if os.path.commonpath([root, target]) != root:\n"
        "        raise ValueError('path traversal blocked')\n"
        "    return target\n",
        encoding="utf-8",
    )
    _git(repo, ["add", "src/utils.py"], date="2025-01-10")
    _git(repo, ["commit", "-m", "fix(security): block path traversal in safe_join"], date="2025-01-10")
    sha_fix = _git(repo, ["rev-parse", "HEAD"], date="2025-01-10")

    return repo, {
        "birth": sha_birth,
        "chore": sha_chore,
        "causal": sha_causal,
        "fix": sha_fix,
    }


def test_trace_security_timelapse_tracks_rename_blame_and_invisible_churn(tmp_path: Path) -> None:
    repo, shas = _build_synthetic_cve_repo(tmp_path)
    report = trace_security_timelapse(repo, "src/utils.py", "safe_join", fix_shas=[shas["fix"]])

    assert report["birth_date"] == "2020-01-10"
    assert report["birth_sha"] == shas["birth"][:8]
    assert report["first_fix_date"] == "2025-01-10"
    assert report["first_fix_sha"] == shas["fix"][:8]
    assert report["dwell_days"] == 1827
    # Pure type/docstring chore and directory rename must NOT inflate concrete AST frames
    assert report["invisible_file_churn_before_fix"] >= 1
    assert report["security_fix_commits_count"] == 1
    # git blame on the patched lines must pinpoint the causal mutation commit
    blamed_shas = {f["sha"] for f in report["frames"] if f["is_causal_blame"]}
    assert shas["causal"][:8] in blamed_shas
    # Security fix added path_guard + explicit_raise defensive markers
    fix_frame = next(f for f in report["frames"] if f["is_fix"])
    assert "path_guard" in fix_frame["fn_metrics"]["defensive_markers"]
    assert "explicit_raise" in fix_frame["fn_metrics"]["defensive_markers"]
    assert report["overall_patch_quality"]["verdict"] == "STRUCTURAL_HARDENING"

    rendered = format_timelapse_report(report)
    assert "PRISM SECURITY TIMELAPSE" in rendered
    assert "safe_join()" in rendered
    assert "STRUCTURAL_HARDENING" in rendered


def test_trace_commit_timelapses_auto_discovers_symbol_and_cli_works(tmp_path: Path, capsys) -> None:
    repo, shas = _build_synthetic_cve_repo(tmp_path)
    reports = trace_commit_timelapses(repo, [shas["fix"]])
    assert len(reports) == 1
    assert reports[0]["file"] == "src/utils.py"
    assert reports[0]["symbol"] == "safe_join"

    rc = cli_main(["timelapse", str(repo), "--fix", shas["fix"], "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["symbol"] == "safe_join"
    assert payload["overall_patch_quality"]["verdict"] == "STRUCTURAL_HARDENING"


def test_patch_quality_meter_distinguishes_structural_vs_denylist_accretion() -> None:
    # Structural hardening: R drops, BND rises, canonical primitive added
    good = assess_patch_quality(
        {"R": 2.44, "bnd_pct": 11.9, "branches": 13, "loc": 50, "defensive_markers": []},
        {"R": 2.22, "bnd_pct": 12.9, "branches": 9, "loc": 40, "defensive_markers": ["size_or_count_cap"]},
    )
    assert good["verdict"] == "STRUCTURAL_HARDENING"
    assert good["delta_r"] < 0
    assert "size_or_count_cap" in good["added_defensive_markers"]

    # Deny-list whack-a-mole: R surges, branches explode, BND erodes (PyJWT prepare_key pattern)
    warn = assess_patch_quality(
        {"R": 0.83, "bnd_pct": 10.7, "branches": 9, "loc": 49, "defensive_markers": ["explicit_raise"]},
        {"R": 2.56, "bnd_pct": 7.2, "branches": 26, "loc": 94, "defensive_markers": ["explicit_raise"]},
    )
    assert warn["verdict"] == "DENYLIST_ACCRETION_WARNING"
    assert warn["delta_branches"] == 17

    # Neutral small localized fix
    neutral = assess_patch_quality(
        {"R": 1.00, "bnd_pct": 10.0, "branches": 4, "loc": 20, "defensive_markers": []},
        {"R": 1.02, "bnd_pct": 10.1, "branches": 4, "loc": 21, "defensive_markers": []},
    )
    assert neutral["verdict"] == "NEUTRAL_PATCH"
