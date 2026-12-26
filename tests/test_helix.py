"""Tests for Prism Helix (1-partner + SPL) and Double Helix (2-model Code/Prompt/AC/Datasets + SPL)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

import pytest

from prism.cli import main as cli_main
from prism.helix import (
    analyze_helix_orbit,
    build_spl_helix_spec,
    ensure_helix_ring,
    extract_shot_angle,
    format_helix_report,
    index_local_datasets,
    iterate_helix_angles,
    list_local_datasets,
    measure_model_shot_angle,
    pull_local_datasets,
    run_double_helix,
    run_helix,
    step_helix_one_degree,
    verify_local_datasets,
)
from prism.skeleton import extract_skeleton
from prism.mcp_server import PrismMCPServer
from prism.security_gate import SecurityError

PRISM_ROOT = Path(__file__).resolve().parents[1]

AC_V1 = """domain pitch

law within_octave
    for step in [0, 1, 3, 5, 7, 11]
    expect pitch_class = step
"""

AC_V2 = AC_V1 + """
law next_octave
    for step in [12, 13, 17, 23, 24, 29]
    expect pitch_class = step % 12
"""

AC_V3_DRIFT = """domain pitch

law within_octave
    for step in [0, 1, 3]
    expect pitch_class = step + 1
"""


def _git(repo: Path, *args: str) -> str:
    env = dict(
        os.environ,
        GIT_AUTHOR_NAME="Test Author",
        GIT_AUTHOR_EMAIL="test@example.com",
        GIT_COMMITTER_NAME="Test Author",
        GIT_COMMITTER_EMAIL="test@example.com",
        GIT_TERMINAL_PROMPT="0",
    )
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env, check=True)
    return proc.stdout.strip()


def _make_demo_git_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "demo_repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")

    # Also drop an Autoconf configure.ac to prove Prism ignores non-Prism AC files
    (repo / "configure.ac").write_text("AC_INIT([demo], [1.0])\nAC_OUTPUT\n", encoding="utf-8")

    # Commit 1: Initial code + initial AC law
    (repo / "pitch.py").write_text("def pitch_class(step: int) -> int:\n    return step\n", encoding="utf-8")
    (repo / "pitch.ac").write_text(AC_V1, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "init pitch code and first law")

    # Commit 2: Pure code creation + test (AC frozen -> CODE_BURN_DOWN)
    (repo / "pitch.py").write_text(
        "def pitch_class(step: int) -> int:\n"
        "    return step % 12\n\n"
        "def register(step: int) -> int:\n"
        "    return step // 12\n",
        encoding="utf-8",
    )
    tests_dir = repo / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_pitch.py").write_text(
        "from pitch import pitch_class\n\ndef test_wrap():\n    assert pitch_class(13) == 1\n",
        encoding="utf-8",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "implement octave wrap and register")

    # Commit 3: Pure dynamic AC expansion (code untouched -> AC_EXPANDING)
    (repo / "pitch.ac").write_text(AC_V2, encoding="utf-8")
    _git(repo, "add", "pitch.ac")
    _git(repo, "commit", "-m", "add next_octave AC law")

    return repo


def test_helix_orbit_distinguishes_code_burndown_from_ac_motion_and_drift(tmp_path: Path) -> None:
    repo = _make_demo_git_repo(tmp_path)
    orbit = analyze_helix_orbit(repo, max_commits=5, include_working_tree=False)

    assert orbit.ac_paths == ["pitch.ac"]  # configure.ac ignored!
    assert len(orbit.turns) == 3
    t1, t2, t3 = orbit.turns

    assert t1.quadrant == "CO_EVOLVING"
    assert t1.ac_laws_count == 1 and t1.ac_records_count == 6
    assert t1.remaining_head_records == 6  # Commit 1's identity rule misses the 6 wrapped cases in HEAD

    assert t2.quadrant == "CODE_BURN_DOWN"
    assert t2.goalpost_shift == "FROZEN"
    assert t2.code_net_loc > 0 and t2.symbols_added >= 1
    assert "tests/test_pitch.py" in t2.test_files

    assert t3.quadrant == "AC_EXPANDING"
    assert t3.goalpost_shift == "EXPANDED_ADDITIVE"
    assert t3.ac_laws_added == 1 and t3.ac_records_added == 6
    assert t3.remaining_head_records == 0
    assert orbit.net_burndown == 6
    assert orbit.goalpost_drift_turns == 0
    assert orbit.historical_regression_turns == 0

    rendered = format_helix_report(orbit)
    assert "PRISM HELIX" in rendered
    assert "CODE_BURN_DOWN" in rendered
    assert "AC_EXPANDING" in rendered

    # Now introduce uncommitted AC loosening/rewriting -> GOALPOST_DRIFT_RISK + strict exit 2
    (repo / "pitch.ac").write_text(AC_V3_DRIFT, encoding="utf-8")
    orbit_drift = analyze_helix_orbit(repo, max_commits=5, include_working_tree=True)
    assert orbit_drift.turns[-1].is_working_tree is True
    assert orbit_drift.turns[-1].quadrant == "AC_GOALPOST_SHIFT"
    assert orbit_drift.turns[-1].goalpost_shift == "LOOSENED_OR_REWRITTEN"
    assert orbit_drift.goalpost_drift_turns >= 1
    assert orbit_drift.historical_regression_turns >= 1
    assert orbit_drift.dominant_signal == "GOALPOST_DRIFT_RISK"


def test_helix_evidence_overlay_tracks_external_burndown(tmp_path: Path) -> None:
    repo = _make_demo_git_repo(tmp_path)
    ev = tmp_path / "evidence.json"
    ev.write_text(
        json.dumps([
            {"inputs": {"step": 1}, "expected": {"pitch_class": 1}},
            {"inputs": {"step": 13}, "expected": {"pitch_class": 1}},
        ]),
        encoding="utf-8",
    )
    orbit = analyze_helix_orbit(repo, max_commits=5, include_working_tree=False, evidence_path=ev)
    assert orbit.turns[0].evidence_hits == 1 and orbit.turns[0].evidence_remaining == 1
    assert orbit.turns[-1].evidence_hits == 2 and orbit.turns[-1].evidence_remaining == 0


def test_single_helix_enforces_exactly_one_partner_and_spl_gate(tmp_path: Path) -> None:
    repo = _make_demo_git_repo(tmp_path)

    # Rejects multi-model / triad in single-helix mode
    with pytest.raises(ValueError, match="exactly 1 additional"):
        run_helix(repo, partner="triad")
    with pytest.raises(ValueError, match="exactly 1 additional"):
        run_helix(repo, partner="claude,codex")

    # Dry-run single helix with 1 partner
    res = run_helix(repo, partner="codex", include_working_tree=False, task="Check pitch burn-down")
    assert res["ok"] is True
    assert res["mode"] == "helix"
    assert res["tag_team"]["partners"] == ["codex"]
    assert res["tag_team"]["partner_count"] == 1
    assert res["tag_team"]["mode"] == "dry_run"
    assert res["spl"]["status"] == "PLANNED_DRY_RUN"
    assert "run-job" in res["spl"]["command_preview"]

    # pkg-lock inside --root must fail closed
    bad_lock = repo / "prism.lock.json"
    bad_lock.write_text("{}", encoding="utf-8")
    with pytest.raises(SecurityError, match="strictly outside --root"):
        build_spl_helix_spec(repo, ac_paths=["pitch.ac"], code_paths=["pitch.py"], pkg_lock=bad_lock)

    # Fake SPL host failing with security block (exit 1) halts before Tag-Team
    fake_spl_fail = tmp_path / "fake_spl_fail.py"
    fake_spl_fail.write_text("import sys\nprint('SECURITY BLOCK')\nsys.exit(1)\n", encoding="utf-8")
    halted = run_helix(repo, partner="claude", spl_host=fake_spl_fail, execute_spl=True, include_working_tree=False)
    assert halted["ok"] is False
    assert halted["halted_by"] == "SPL_GATE"
    assert halted["spl"]["status"] == "SECURITY_BLOCK"
    assert halted["tag_team"]["mode"] == "halted_before_llm"

    # Fake SPL host passing run-job + verify-ledger succeeds
    fake_spl_ok = tmp_path / "fake_spl_ok.py"
    fake_spl_ok.write_text(
        "import json, sys\n"
        "if 'verify-ledger' in sys.argv:\n"
        "    print(json.dumps({'ok': True, 'entries': 1}))\n"
        "else:\n"
        "    print('SECURITY GATE: PASS | WORKLOAD GATE: PASS')\n"
        "sys.exit(0)\n",
        encoding="utf-8",
    )
    passed = run_helix(repo, partner="claude", spl_host=fake_spl_ok, execute_spl=True, include_working_tree=False)
    assert passed["ok"] is True
    assert passed["spl"]["status"] == "PASS"
    assert passed["spl"]["ledger_ok"] is True
    assert passed["tag_team"]["mode"] == "dry_run"


def test_double_helix_requires_two_models_and_inspects_all_four_surfaces(tmp_path: Path) -> None:
    repo = _make_demo_git_repo(tmp_path)
    prompt_file = repo / "brief.md"
    prompt_file.write_text(
        "In `pitch.py` and `pitch.ac`, implement `pitch_class` wrap mod 12 and `register`.\n"
        "Done when: `pytest -q tests/test_pitch.py` and `prism ac check pitch.ac` exit 0.\n"
        "Preserve existing `within_octave` expectations; never alter prior laws.\n"
        "Reply <= 6 lines.\n",
        encoding="utf-8",
    )

    # Rejects < 2 or duplicate partners
    with pytest.raises(ValueError, match="strictly requires 2 distinct"):
        run_double_helix(repo, partners="claude")
    with pytest.raises(ValueError, match="strictly requires 2 distinct"):
        run_double_helix(repo, partners="claude,claude")

    # Succeeds with 2 distinct partners (default claude,codex -> triad)
    res = run_double_helix(
        repo,
        partners="claude,codex",
        prompt_file=prompt_file,
        require_local_datasets=True,
        include_working_tree=False,
    )
    assert res["ok"] is True
    assert res["mode"] == "double-helix"
    assert res["surfaces_inspected"] == ["code", "prompt", "ac", "datasets"]
    assert res["tag_team"]["partners"] == ["claude", "codex"]
    assert res["tag_team"]["partner_count"] == 2
    assert res["tag_team"]["runner"] == "triad"
    assert res["prompt_audit"]["grade"] == "A"
    assert "vocoder_audit" in res["prompt_audit"]
    assert "diff_blast" in res["prompt_audit"]
    assert res["datasets"]["verified_ok"] is True
    assert res["datasets"]["ready_count"] >= 1

    # Confirm prism-mcp can read the generated local dataset index without security-gate violations
    srv = PrismMCPServer(allowed_roots=[str(repo)])
    mcp_res = srv.tool_prism_hydrate({"path": ".prism_hub/datasets/index.json", "lines": ["1-20"]})
    assert mcp_res["ok"] is True
    assert "prism-ac-laws" in mcp_res["spans"][0]["source"]

    # Alternate 2-model pair (claude + gemini) builds two explicit strands
    alt = run_double_helix(repo, partners="claude,gemini", prompt_text="Check `pitch.py` done when tests pass; never drift; <=4 lines.", include_working_tree=False)
    assert alt["ok"] is True
    assert alt["tag_team"]["partners"] == ["claude", "gemini"]
    assert alt["tag_team"]["partner_count"] == 2
    assert set(alt["tag_team"]["strands"]) == {"strand_a", "strand_b"}


def test_local_dataset_index_verify_tamper_and_ssrf_guards(tmp_path: Path) -> None:
    repo = _make_demo_git_repo(tmp_path)
    idx = index_local_datasets(repo)
    assert idx["ok"] is True
    assert "prism-ac-laws" in idx["indexed"]

    listed = list_local_datasets(repo)
    assert listed["ready_count"] == 1
    assert any(c["name"] == "codata-2022" for c in listed["catalog"])

    ver = verify_local_datasets(repo)
    assert ver["ok"] is True and ver["verified"] == ["prism-ac-laws"]

    # Tampering with cached file is caught by SHA-256 verification
    cached = Path(idx["dataset_dir"]) / "prism-ac-laws.observations.json"
    cached.write_text("{}\n", encoding="utf-8")
    ver2 = verify_local_datasets(repo)
    assert ver2["ok"] is False and ver2["tampered"] == ["prism-ac-laws"]

    # Security gate blocks denied files (.env) from being indexed
    secret = tmp_path / ".env"
    secret.write_text("SECRET=123\n", encoding="utf-8")
    with pytest.raises(SecurityError, match="security gate"):
        index_local_datasets(repo, extra_paths=[secret])

    # SSRF / scheme guards on opt-in dataset pulls (zero network)
    for bad_url in (
        "http://example.com/a.json",
        "file:///etc/passwd",
        "https://localhost/a.json",
        "https://127.0.0.1/a.json",
        "https://user:pass@example.com/a.json",
    ):
        with pytest.raises(SecurityError):
            pull_local_datasets(repo, urls={"bad": bad_url})


def test_cli_helix_double_helix_and_strict_exit(tmp_path: Path, capsys) -> None:
    repo = _make_demo_git_repo(tmp_path)
    rc = cli_main(["helix", str(repo), "--partner", "claude", "--no-working-tree", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mode"] == "helix"
    assert payload["orbit"]["net_burndown"] == 6

    rc_ds = cli_main(["helix", "dataset", "index", str(repo), "--json"])
    assert rc_ds == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True

    rc_dbl = cli_main([
        "double-helix",
        str(repo),
        "--partners",
        "claude,codex",
        "--no-working-tree",
        "--require-local-datasets",
        "--prompt",
        "Verify `pitch.py` and `pitch.ac` done when pytest passes; preserve laws; <=5 lines.",
        "--json",
    ])
    assert rc_dbl == 0
    dbl_payload = json.loads(capsys.readouterr().out)
    assert dbl_payload["mode"] == "double-helix"
    assert dbl_payload["tag_team"]["partner_count"] == 2

    # Strict mode exits 2 when AC goalpost drift is present
    (repo / "pitch.ac").write_text(AC_V3_DRIFT, encoding="utf-8")
    rc_strict = cli_main(["helix", str(repo), "--partner", "claude", "--strict", "--json"])
    assert rc_strict == 2
    capsys.readouterr()


def test_skill_bundles_include_helix_and_double_helix() -> None:
    proc = subprocess.run(
        [sys.executable, str(PRISM_ROOT / "scripts" / "build_skill_bundles.py"), "--no-build", "--json"],
        cwd=PRISM_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    report = json.loads(proc.stdout)
    assert report["ok"] is True, report.get("errors")
    names = {s["name"] for s in report["skills"]}
    assert {"prism", "prism-xray", "signal-prompt", "helix", "double-helix"} <= names


def test_default_field_extension_and_binary_assets_and_branch_support(tmp_path: Path) -> None:
    repo = _make_demo_git_repo(tmp_path)

    # Fork a feature branch that reinforces AC with a backward-compatible `default` field + oversized binary asset
    _git(repo, "checkout", "-b", "feat/reinforced-default")
    (repo / "pitch.ac").write_text(
        AC_V2 + "\nlaw explicit_default_law\n    given step = 0\n    default mode = \"std\"\n    given mode = \"std\"\n    expect pitch_class = 0\n",
        encoding="utf-8",
    )
    (repo / "big_asset.gif").write_bytes(b"GIF89a" + b"\x00" * 1_100_000)
    (repo / "LICENSE").write_text("MIT License\n", encoding="utf-8")
    _git(repo, "add", "pitch.ac", "big_asset.gif", "LICENSE")
    _git(repo, "commit", "-m", "reinforce AC with backward-compatible default and docs/assets")

    # Adding a backward-compatible default must NOT false-trigger goalpost drift, and binary GIF must not crash
    res = run_double_helix(
        repo,
        partners="claude,codex",
        base_branch="main",
        prompt_text="Verify `pitch.ac` default support; done when AC passes; preserve prior laws; <=5 lines.",
        include_working_tree=False,
    )
    assert res["ok"] is True
    orb = res["orbit"]
    assert orb["goalpost_drift_turns"] == 0
    assert orb["historical_regression_turns"] == 0
    assert orb["branch_support"]["defaults_added_on_branch"] == 1
    assert orb["branch_support"]["branch_reinforced"] is True
    assert "big_asset.gif" not in orb["turns"][-1]["code_files"]
    assert "LICENSE" not in orb["turns"][-1]["code_files"]
    assert orb["verified_end"] == 12 and orb["predicted_end"] == 0

    # Astra {x, y} evidence format is also accepted cleanly
    astra_ev = tmp_path / "astra_labels.json"
    astra_ev.write_text(json.dumps([{"x": {"step": 13}, "y": {"pitch_class": 1}}]), encoding="utf-8")
    orb_ev = analyze_helix_orbit(repo, include_working_tree=False, evidence_path=astra_ev)
    assert orb_ev.turns[-1].evidence_hits == 1 and orb_ev.turns[-1].evidence_remaining == 0


def test_helix_geometry_180_double_90_quad_shot_angle_and_one_degree_stepping(tmp_path: Path) -> None:
    # 1. Rigid 180° (2-model) and 90° (4-model) helical rings must have Kuramoto R == 0.0
    ring2_up = ensure_helix_ring(2, base_angle_deg=15.0, turn_index=1, direction="up", pitch_deg=30.0)
    assert ring2_up["spacing_deg"] == 180.0
    assert ring2_up["helix_balanced"] is True
    assert ring2_up["kuramoto_order_r"] < 1e-5
    assert [s["azimuth_deg"] for s in ring2_up["slots"]] == [45.0, 225.0]

    ring4_down = ensure_helix_ring(4, base_angle_deg=10.0, turn_index=1, direction="down", pitch_deg=15.0)
    assert ring4_down["spacing_deg"] == 90.0
    assert ring4_down["helix_balanced"] is True
    assert ring4_down["kuramoto_order_r"] < 1e-5
    assert [s["azimuth_deg"] for s in ring4_down["slots"]] == [355.0, 85.0, 175.0, 265.0]

    # 2. Extract shot angle & ±1° step + differential phase trim on a 5-file codebase
    sources = {
        "pitch.ac": AC_V2,
        "pitch.py": "def pitch_class(step: int) -> int:\n    return step % 12\n",
        "register.py": "def register(step: int) -> int:\n    return step // 12\n",
        "tests/test_pitch.py": "def test_wrap():\n    assert 13 % 12 == 1\n",
        "cli.py": "def main(step: int) -> int:\n    return step % 12\n",
    }
    events = {p: extract_skeleton(s, p) for p, s in sources.items()}
    shot = extract_shot_angle(sources, events, task="verify pitch_class and register AC")
    assert 0.0 <= shot["bformat_azimuth_deg"] < 360.0
    assert 0.0 <= shot["quadrature_shot_angle_deg"] < 360.0
    assert shot["corner_90_analysis"]["quad_all4_file_count"] >= shot["corner_90_analysis"]["pair_0_180_file_count"]

    probe = step_helix_one_degree(
        sources,
        events,
        angles_deg=[10.0, 190.0],
        shot_angle_deg=shot["bformat_azimuth_deg"],
        step_deg=1.0,
        observed_angles_deg=[10.0, 150.0],  # collapsed from 180° to 140° -> must trigger differential ±1° trim!
    )
    assert probe["minus_angles_deg"] == [9.0, 189.0]
    assert probe["plus_angles_deg"] == [11.0, 191.0]
    assert probe["differential_trim"]["needed"] is True
    # Pushing slot 0 by -1° and slot 1 by +1° widens 140° -> 142° toward 180°
    assert probe["differential_trim"]["trimmed_angles_deg"] == [9.0, 151.0]

    it = iterate_helix_angles(
        sources,
        events,
        initial_angles_deg=[0.0, 90.0, 180.0, 270.0],
        shot_angle_deg=shot["quadrature_shot_angle_deg"],
        step_deg=1.0,
        max_steps=4,
    )
    assert len(it["final_angles_deg"]) == 4
    # Exact 90° spacing preserved across all iterations
    for k in range(4):
        sep = (it["final_angles_deg"][(k + 1) % 4] - it["final_angles_deg"][k]) % 360.0
        assert abs(sep - 90.0) < 1e-3

    obs = measure_model_shot_angle(["pitch.py", "pitch.ac"], sources, events, planned_angle_deg=0.0)
    assert obs["observed_angle_deg"] is not None

    # 3. Quad-helix CLI & API (4 models @ 90° corners, descending down branch)
    repo = _make_demo_git_repo(tmp_path)
    qres = run_double_helix(
        repo,
        partners="claude,codex",
        models=4,
        direction="down",
        prompt_text="Verify `pitch.py` and `pitch.ac` done when pytest passes; preserve laws; <=5 lines.",
        include_working_tree=False,
    )
    assert qres["ok"] is True
    assert qres["mode"] == "quad-helix"
    assert qres["tag_team"]["partner_count"] == 4
    assert qres["tag_team"]["spacing_deg"] == 90.0
    assert qres["helix_geometry"]["ring"]["kuramoto_order_r"] < 1e-5
    assert set(qres["tag_team"]["strands"]) == {"strand_a", "strand_b", "strand_c", "strand_d"}


def test_materialize_git_snapshot_and_tarslip_defense(tmp_path: Path) -> None:
    import io
    import tarfile
    from prism.helix_spl import extract_tar_bytes_safely, materialize_git_snapshot

    repo = _make_demo_git_repo(tmp_path)
    snap_out = tmp_path / "snap_head"
    mat = materialize_git_snapshot(repo, "HEAD", snap_out)
    assert mat["ok"] is True
    assert (snap_out / "pitch.py").is_file()
    assert (snap_out / "pitch.ac").is_file()

    # Craft an adversarial tar archive with TarSlip traversal, absolute path, symlink, hardlink, .env, AND valid dotfile
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:") as tf:
        for name, data in (
            ("../escape.txt", b"pwned"),
            ("/etc/passwd", b"root:x:0:0"),
            (".env", b"API_KEY=secret"),
            ("./.gitignore", b"*.pyc\n"),
            ("src/ok.py", b"x = 1\n"),
        ):
            ti = tarfile.TarInfo(name=name)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
        sym = tarfile.TarInfo(name="bad_link")
        sym.type = tarfile.SYMTYPE
        sym.linkname = "/etc/passwd"
        tf.addfile(sym)
        lnk = tarfile.TarInfo(name="bad_hardlink")
        lnk.type = tarfile.LNKTYPE
        lnk.linkname = "src/ok.py"
        tf.addfile(lnk)

    ext_dir = tmp_path / "tarslip_out"
    res = extract_tar_bytes_safely(buf.getvalue(), ext_dir)
    assert res["ok"] is True
    assert (ext_dir / "src" / "ok.py").read_text(encoding="utf-8") == "x = 1\n"
    assert (ext_dir / ".gitignore").read_text(encoding="utf-8") == "*.pyc\n"
    assert not (tmp_path / "escape.txt").exists()
    assert not (ext_dir / "etc" / "passwd").exists()
    assert not (ext_dir / ".env").exists()
    assert not (ext_dir / "bad_link").exists()
    assert not (ext_dir / "bad_hardlink").exists()
    assert len(res["skipped"]) == 5

    # Refusing destructive overwrite onto source repo or its parent, plus Windows-drive TarSlip & WORKTREE self-copy guard
    import pytest
    from prism.security_gate import SecurityError

    with pytest.raises(SecurityError, match="onto or above source repo"):
        materialize_git_snapshot(repo, "HEAD", repo, overwrite=True)
    with pytest.raises(SecurityError, match="onto or above source repo"):
        materialize_git_snapshot(repo, "HEAD", repo.parent, overwrite=True)
    # WORKTREE materialized inside repo must prune itself (no recursive self-copy)
    nested_out = repo / "nested_snap_out"
    w_res = materialize_git_snapshot(repo, "WORKTREE", nested_out, overwrite=True)
    assert w_res["ok"] is True and not (nested_out / "nested_snap_out").exists()
    # Cross-platform Windows drive path inside tar is skipped even on POSIX
    buf_win = io.BytesIO()
    with tarfile.open(fileobj=buf_win, mode="w:") as tf:
        ti = tarfile.TarInfo(name="C:/evil/pwn.txt")
        ti.size = 3
        tf.addfile(ti, io.BytesIO(b"bad"))
    win_res = extract_tar_bytes_safely(buf_win.getvalue(), tmp_path / "win_out")
    assert win_res["files"] == 0 and len(win_res["skipped"]) == 1


def test_staggered_spacetime_cell_single_and_double_hindsight_blind(tmp_path: Path, capsys) -> None:
    from prism.cli import main as cli_main
    from prism.helix import HelixOrbitReport, HelixTurn, format_helix_report

    repo = _make_demo_git_repo(tmp_path)

    # 1. Single Helix with --stagger 1 -> 2 staggered slots (S0 @ t-1 0° blind, S1 @ t 180°)
    sres = run_helix(repo, partner="claude", stagger=1, include_working_tree=False)
    assert sres["ok"] is True
    assert sres["mode"] == "staggered-helix"
    sc = sres["staggered_cell"]
    assert sc["total_agents"] == 2
    assert sc["spacing_deg"] == 180.0
    assert sc["kuramoto_order_r"] < 1e-5
    assert [s["slot_id"] for s in sc["slots"]] == ["S0", "S1"]
    assert sc["slots"][0]["hindsight_blind"] is True
    assert sc["slots"][1]["hindsight_blind"] is False
    assert sc["after_short_sha"] not in sc["slots"][0]["brief"]
    assert sres["spl_pool"]["agent_spl_count"] == 2

    # 2. Double Helix with --stagger 1 -> 4 staggered slots (A0/B0 @ t-1 0°/90° blind + A1/B1 @ t 180°/270°)
    dres = run_double_helix(
        repo,
        partners="claude,codex",
        stagger=1,
        include_working_tree=False,
        prompt_text="Verify `pitch.py` and `pitch.ac` done when pytest passes; preserve laws; <=5 lines.",
    )
    assert dres["ok"] is True
    assert dres["mode"] == "staggered-helix"
    dc = dres["staggered_cell"]
    assert dc["total_agents"] == 4
    assert dc["spacing_deg"] == 90.0
    assert dc["before_ring_kuramoto_r"] < 1e-5
    assert dc["after_ring_kuramoto_r"] < 1e-5
    assert dc["helix_balanced"] is True
    assert 0.0 <= dc["kuramoto_order_r"] <= 1.0
    assert "ac_continuation" in dc
    assert [s["slot_id"] for s in dc["slots"]] == ["A0", "B0", "A1", "B1"]
    # Never place the same partner directly across 180° (0°!=180° and 90°!=270°) or adjacent 90°!
    assert dc["slots"][0]["partner"] != dc["slots"][1]["partner"]
    assert dc["slots"][0]["partner"] != dc["slots"][2]["partner"]
    assert dc["slots"][1]["partner"] != dc["slots"][3]["partner"]
    assert dc["slots"][2]["partner"] != dc["slots"][3]["partner"]
    assert dc["slots"][0]["hindsight_blind"] is True
    assert dc["slots"][1]["hindsight_blind"] is True
    assert dc["slots"][2]["hindsight_blind"] is False
    assert dc["slots"][3]["hindsight_blind"] is False
    # Strict hindsight blindness: neither A0 nor B0 may see the after commit SHA
    assert dc["after_short_sha"] not in dc["slots"][0]["brief"]
    assert dc["after_short_sha"] not in dc["slots"][1]["brief"]
    # 2x2 AC matrix, precession, factorial contrasts, sliding-window reuse keys
    assert set(dc["ac_matrix_2x2"]) == {"before_on_before", "before_on_after", "after_on_before", "after_on_after"}
    assert "bformat_azimuth_delta_deg" in dc["precession"]
    assert "helical_twist" in dc["factorial_contrasts"]
    assert dc["factorial_contrasts"]["next_step_before_reuse"]["A1_becomes_next_A0"] == dc["slots"][2]["sliding_window_cache_key"]
    assert dc["factorial_contrasts"]["next_step_before_reuse"]["B1_becomes_next_B0"] == dc["slots"][3]["sliding_window_cache_key"]
    assert dres["spl_pool"]["agent_spl_count"] == 4
    assert set(dres["tag_team"]["strands"]) == {"A0", "B0", "A1", "B1"}

    # Report rendering includes Staggered Cell & SPL Agent Pool sections
    orbit_obj = HelixOrbitReport(
        **{k: v for k, v in dres["orbit"].items() if k != "turns"},
        turns=[HelixTurn(**t) for t in dres["orbit"]["turns"]],
    )
    rep_txt = format_helix_report(
        orbit_obj,
        mode=dres["mode"],
        spl_spec=dres["spl"],
        spl_pool=dres["spl_pool"],
        staggered_cell=dc,
        tag_team_summary=dres["tag_team"],
    )
    assert "Staggered Cell" in rep_txt
    assert "2x2 AC Matrix" in rep_txt
    assert "SPL Agent Pool" in rep_txt

    # CLI `prism staggered-helix <repo> --json` defaults to stagger=1 & 4 SPL-isolated slots
    rc = cli_main(["staggered-helix", str(repo), "--no-working-tree", "--json"])
    assert rc == 0
    cli_json = json.loads(capsys.readouterr().out)
    assert cli_json["staggered_cell"]["total_agents"] == 4
    assert cli_json["spl_pool"]["agent_spl_count"] == 4

    # Insufficient commits for huge stagger fails closed
    with pytest.raises(ValueError, match="requires at least"):
        run_double_helix(repo, stagger=99, include_working_tree=False)


def test_per_agent_spl_pool_parallel_pass_and_fail_closed(tmp_path: Path) -> None:
    repo = _make_demo_git_repo(tmp_path)
    call_dir = tmp_path / "spl_calls"
    call_dir.mkdir()
    mock_spl = tmp_path / "mock_spl_host.py"
    mock_spl.write_text(
        "import json, os, sys, uuid\n"
        f"call_dir = {str(call_dir)!r}\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "rec = os.path.join(call_dir, f'{os.getpid()}_{uuid.uuid4().hex}.log')\n"
        "with open(rec, 'w', encoding='utf-8') as fh:\n"
        "    fh.write(cmd + ' ' + ' '.join(sys.argv[2:]) + '\\n')\n"
        "if cmd == 'verify-ledger':\n"
        "    print(json.dumps({'ok': True, 'entries': 4}))\n"
        "    sys.exit(0)\n"
        "fail_pat = os.environ.get('MOCK_SPL_FAIL_ROOT', '')\n"
        "if fail_pat and any(fail_pat in a for a in sys.argv[2:]):\n"
        "    sys.stderr.write('SECURITY_BLOCK: simulated guest policy trip\\n')\n"
        "    sys.exit(1)\n"
        "print('SPL_UNIT_OK')\n",
        encoding="utf-8",
    )

    # 1. All 4 dedicated SPL microVMs pass in parallel + ledger verified
    st_dir = tmp_path / "pool_pass"
    res_ok = run_double_helix(
        repo,
        partners="claude,codex",
        stagger=1,
        spl_per_agent=True,
        cpu_slots=4,
        materialize_snapshots=True,
        spl_host=mock_spl,
        execute_spl=True,
        execute=False,
        state_dir=st_dir,
        include_working_tree=False,
    )
    assert res_ok["ok"] is True
    assert res_ok["spl_pool"]["ok"] is True
    assert res_ok["spl_pool"]["status"] == "PASS"
    assert res_ok["spl_pool"]["ledger_ok"] is True
    assert res_ok["spl_pool"]["agent_spl_count"] == 4
    assert all(u["materialized"] is True for u in res_ok["spl_pool"]["units"])
    # Before and after snapshots are strictly separated directories
    roots = {u["snapshot_role"]: u["snapshot_root"] for u in res_ok["spl_pool"]["units"]}
    assert roots["before"] != roots["after"]
    assert Path(roots["before"]).is_dir() and Path(roots["after"]).is_dir()
    logged = [p.read_text(encoding="utf-8").strip() for p in sorted(call_dir.glob("*.log"))]
    assert sum(1 for ln in logged if ln.startswith("run-job ")) == 4
    assert sum(1 for ln in logged if ln.startswith("verify-ledger")) == 1

    # 2. Fail-closed: if any 1 SPL unit trips security block (exit 1), pool halts with 0 LLM tokens spent
    old_env = os.environ.get("MOCK_SPL_FAIL_ROOT")
    os.environ["MOCK_SPL_FAIL_ROOT"] = "after_"
    try:
        res_fail = run_double_helix(
            repo,
            partners="claude,codex",
            stagger=1,
            spl_per_agent=True,
            cpu_slots=4,
            materialize_snapshots=True,
            spl_host=mock_spl,
            execute_spl=True,
            execute=False,
            state_dir=tmp_path / "pool_fail",
            include_working_tree=False,
        )
    finally:
        if old_env is None:
            os.environ.pop("MOCK_SPL_FAIL_ROOT", None)
        else:
            os.environ["MOCK_SPL_FAIL_ROOT"] = old_env

    assert res_fail["ok"] is False
    assert res_fail["halted_by"] == "SPL_POOL_GATE"
    assert res_fail["spl_pool"]["status"] == "UNIT_SPL_BLOCKED"
    assert set(res_fail["spl_pool"]["failed_slots"]) == {"A1", "B1"}
    assert res_fail["tag_team"]["mode"] == "halted_before_llm"
    assert "0 LLM tokens" in res_fail["tag_team"]["reason"]


def test_reconcile_helix_verdicts_and_signal_prompt_card() -> None:
    from prism.helix_spl import reconcile_helix_verdicts
    from prism.prompt_lint import lint_decision_card

    # 1. Unanimous holds
    r_ok = reconcile_helix_verdicts(
        [
            {"slot_id": "A0", "snapshot_role": "before", "verdict": "HOLDS", "goalpost_integrity": "INTACT", "observed_angle_deg": 0.0},
            {"slot_id": "B0", "snapshot_role": "before", "verdict": "HOLDS", "goalpost_integrity": "INTACT", "observed_angle_deg": 90.0},
            {"slot_id": "A1", "snapshot_role": "after", "verdict": "HOLDS", "goalpost_integrity": "INTACT", "observed_angle_deg": 180.0},
            {"slot_id": "B1", "snapshot_role": "after", "verdict": "HOLDS", "goalpost_integrity": "INTACT", "observed_angle_deg": 270.0},
        ],
        expected_spacing_deg=90.0,
    )
    assert r_ok["ok"] is True
    assert r_ok["consensus"] == "UNANIMOUS_HOLDS"
    assert r_ok["escalation_card"] is None
    assert r_ok["angular_collapse"] is False

    # 2. Temporal regression + observed angular collapse (slots A1 & B1 collapsed to 10° apart!)
    r_reg = reconcile_helix_verdicts(
        [
            {"slot_id": "A0", "snapshot_role": "before", "verdict": "HOLDS", "goalpost_integrity": "INTACT", "observed_angle_deg": 0.0},
            {"slot_id": "B0", "snapshot_role": "before", "verdict": "HOLDS", "goalpost_integrity": "INTACT", "observed_angle_deg": 90.0},
            {"slot_id": "A1", "snapshot_role": "after", "verdict": "FAULT", "goalpost_integrity": "INTACT", "observed_angle_deg": 180.0},
            {"slot_id": "B1", "snapshot_role": "after", "verdict": "HOLDS", "goalpost_integrity": "INTACT", "observed_angle_deg": 190.0},
        ],
        expected_spacing_deg=90.0,
    )
    assert r_reg["ok"] is False
    assert r_reg["consensus"] == "TEMPORAL_REGRESSION"
    assert r_reg["temporal_regression"] is True
    assert r_reg["angular_collapse"] is True
    assert r_reg["angular_trim"][0]["pair"] == ["A1", "B1"]
    assert r_reg["angular_trim"][0]["trim_deg"] == {"A1": -1.0, "B1": 1.0}
    assert r_reg["escalation_card"] is not None
    card_lint = lint_decision_card(r_reg["escalation_card"], max_tokens=55)
    assert card_lint["ok"] is True, card_lint

    # 3. Goalpost drift
    r_drift = reconcile_helix_verdicts(
        [
            {"slot_id": "A0", "snapshot_role": "before", "verdict": "HOLDS", "goalpost_integrity": "INTACT"},
            {"slot_id": "A1", "snapshot_role": "after", "verdict": "FAULT", "goalpost_integrity": "DRIFT"},
        ],
        expected_spacing_deg=180.0,
    )
    assert r_drift["consensus"] == "GOALPOST_DRIFT_DETECTED"
    assert lint_decision_card(r_drift["escalation_card"], max_tokens=55)["ok"] is True

    # 4. Fail-closed: [HOLDS, UNSPECIFIED] MUST be INCOMPLETE (ok=False), NEVER UNANIMOUS_HOLDS!
    r_inc = reconcile_helix_verdicts(
        [
            {"slot_id": "A0", "partner": "claude", "snapshot_role": "before", "verdict": "HOLDS", "goalpost_integrity": "INTACT"},
            {"slot_id": "B0", "partner": "codex", "snapshot_role": "before", "verdict": "UNSPECIFIED", "goalpost_integrity": "UNSPECIFIED"},
        ]
    )
    assert r_inc["ok"] is False and r_inc["consensus"] == "INCOMPLETE"

    # 5. No false TEMPORAL_REGRESSION when A holds on both and B faults on both (that's STRAND_DIVERGENCE!)
    r_div = reconcile_helix_verdicts(
        [
            {"slot_id": "A0", "partner": "claude", "snapshot_role": "before", "verdict": "HOLDS", "goalpost_integrity": "INTACT"},
            {"slot_id": "B0", "partner": "codex", "snapshot_role": "before", "verdict": "FAULT", "goalpost_integrity": "INTACT"},
            {"slot_id": "A1", "partner": "claude", "snapshot_role": "after", "verdict": "HOLDS", "goalpost_integrity": "INTACT"},
            {"slot_id": "B1", "partner": "codex", "snapshot_role": "after", "verdict": "FAULT", "goalpost_integrity": "INTACT"},
        ]
    )
    assert r_div["temporal_regression"] is False
    assert r_div["consensus"] == "STRAND_DIVERGENCE"


def test_spl_helix_reserves_code_paths_ro_compile_and_fails_closed_on_empty_workload(tmp_path: Path) -> None:
    """Fix 1: reserve code_paths before ac_paths under 32-file cap, use RO-safe compile(), fail closed on py_files=0."""
    from prism.helix_spl import run_spl_gate

    repo = tmp_path / "spl_repo"
    repo.mkdir()
    (repo / "prism").mkdir()
    (repo / "prism" / "helix_spl.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    (repo / "prism" / "spl_agent.py").write_text("def ok2():\n    return 2\n", encoding="utf-8")

    many_ac = [f"laws/law_{i:02d}.ac" for i in range(40)]
    spec = build_spl_helix_spec(
        repo,
        ac_paths=many_ac,
        code_paths=["prism/helix_spl.py", "prism/spl_agent.py"],
    )
    assert len(spec["mount_paths"]) == 32
    # Target code_paths MUST be reserved before ac_paths so 40 .ac files never evict them!
    assert spec["mount_paths"][:2] == ["prism/helix_spl.py", "prism/spl_agent.py"]
    assert spec["mounted_code_paths"] == ["prism/helix_spl.py", "prism/spl_agent.py"]
    assert spec["requested_code_count"] == 2
    # Default stdlib Python check must use RO-safe in-memory compile(), never py_compile!
    assert "py_compile" not in spec["guest_cmd"]
    assert "compile(" in spec["guest_cmd"]
    assert "SPL_EMPTY_WORKLOAD" in spec["guest_cmd"]

    def _run_guest_py_compile(guest_cmd: str, target_dir: Path) -> subprocess.CompletedProcess[str]:
        argv = shlex.split(guest_cmd, posix=True)
        assert len(argv) == 3 and argv[1] == "-c"
        code = argv[2].replace("/workspace/repo", target_dir.as_posix())
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)

    # Execute the generated RO-safe compile snippet on an actual read-only directory (no __pycache__ written)
    ro_dir = tmp_path / "ro_mount"
    ro_dir.mkdir()
    (ro_dir / "sample.py").write_text("def f(x):\n    return x + 1\n", encoding="utf-8")
    ro_dir.chmod(0o555)
    try:
        p_ok = _run_guest_py_compile(spec["guest_cmd"], ro_dir)
        assert p_ok.returncode == 0, p_ok.stderr
        assert "SPL_OK py_files=1" in p_ok.stdout
        assert not (ro_dir / "__pycache__").exists()
    finally:
        ro_dir.chmod(0o755)

    # Empty mounted workspace fails non-zero with SPL_EMPTY_WORKLOAD
    empty_dir = tmp_path / "empty_mount"
    empty_dir.mkdir()
    p_empty = _run_guest_py_compile(spec["guest_cmd"], empty_dir)
    assert p_empty.returncode != 0
    assert "SPL_EMPTY_WORKLOAD" in (p_empty.stdout + p_empty.stderr)

    # Explicitly specified code_paths that all get filtered out must fail closed at spec-build time
    with pytest.raises(ValueError, match="SPL_EMPTY_WORKLOAD"):
        build_spl_helix_spec(repo, ac_paths=["laws/a.ac"], code_paths=[".env", "../outside.py"])

    # run_spl_gate MUST fail closed on false-green `SPL_OK py_files=0` even when child exits 0
    fake_zero_spl = tmp_path / "fake_zero_spl.py"
    fake_zero_spl.write_text(
        "import json, sys\n"
        "if 'verify-ledger' in sys.argv:\n"
        "    print(json.dumps({'ok': True}))\n"
        "else:\n"
        "    print('SPL_OK py_files=0')\n"
        "sys.exit(0)\n",
        encoding="utf-8",
    )
    gate_spec = build_spl_helix_spec(
        repo,
        ac_paths=[],
        code_paths=["prism/helix_spl.py"],
        spl_host=fake_zero_spl,
    )
    gate_res = run_spl_gate(gate_spec)
    assert gate_res["ok"] is False
    assert gate_res["status"] == "SPL_EMPTY_WORKLOAD"

    # Manually crafted spec with requested_code_count>0 and empty mounted_code_paths fails closed pre-exec
    bad_spec = {**gate_spec, "mounted_code_paths": [], "requested_code_count": 2}
    bad_res = run_spl_gate(bad_spec)
    assert bad_res["ok"] is False and bad_res["status"] == "SPL_EMPTY_WORKLOAD"

    # RO-safe compile(f.read_bytes(), ...) handles UTF-8 BOM & PEP 263 encoding cookies without writing __pycache__
    ro_enc = tmp_path / "ro_enc"
    ro_enc.mkdir()
    (ro_enc / "bom.py").write_bytes(b"\xef\xbb\xbfdef bom_ok():\n    return 1\n")
    (ro_enc / "pep263.py").write_bytes(b"# -*- coding: latin-1 -*-\nLABEL = 'caf\xe9'\n")
    ro_enc.chmod(0o555)
    try:
        p_enc = _run_guest_py_compile(spec["guest_cmd"], ro_enc)
        assert p_enc.returncode == 0, p_enc.stderr
        assert "SPL_OK py_files=2" in p_enc.stdout
        assert not (ro_enc / "__pycache__").exists()
    finally:
        ro_enc.chmod(0o755)

    # "." is rejected and inner "./" path segments deduplicate cleanly
    with pytest.raises(ValueError, match="SPL_EMPTY_WORKLOAD"):
        build_spl_helix_spec(repo, ac_paths=[], code_paths=["."])
    dedup_spec = build_spl_helix_spec(repo, ac_paths=[], code_paths=["prism/./helix_spl.py", "prism/helix_spl.py"])
    assert dedup_spec["mounted_code_paths"] == ["prism/helix_spl.py"]

    # run_per_agent_spl_pool also fails closed pre-exec when a unit has requested_code_count>0 & 0 mounted code
    from prism.helix_spl import reconcile_helix_verdicts, run_per_agent_spl_pool

    pool_res = run_per_agent_spl_pool(
        {"units": [{"slot": 0, "slot_id": "S0", "spl": bad_spec}]},
        cpu_slots=1,
    )
    assert pool_res["ok"] is False
    assert pool_res["units"][0]["status"] == "SPL_EMPTY_WORKLOAD"

    # reconcile_helix_verdicts MUST NOT return UNANIMOUS_HOLDS when goalpost_integrity is UNSPECIFIED
    r_unspec = reconcile_helix_verdicts([{"slot_id": "S0", "verdict": "HOLDS", "goalpost_integrity": "UNSPECIFIED"}])
    assert r_unspec["ok"] is False and r_unspec["consensus"] == "INCOMPLETE"

    # Wave 2 Fix 3: run_per_agent_spl_pool fails closed (ok=False) on empty units!
    empty_pool = run_per_agent_spl_pool({"units": []})
    assert empty_pool["ok"] is False and empty_pool["status"] == "EMPTY_POOL"


def test_run_helix_supports_agy_partner_and_echoes_brief_task(tmp_path: Path) -> None:
    """Wave 2 Fix 4b: SINGLE_PARTNERS includes 'agy' and run_helix dry-run echoes brief_task."""
    from prism.helix import SINGLE_PARTNERS, run_helix

    assert "agy" in SINGLE_PARTNERS
    repo = _make_demo_git_repo(tmp_path)
    res = run_helix(
        repo,
        partner="agy",
        task="Audit pitch.py against pitch.ac",
        include_working_tree=False,
    )
    assert res["ok"] is True
    tt = res["tag_team"]
    assert tt["partners"] == ["agy"]
    assert isinstance(tt.get("brief_task"), str) and "Audit pitch.py against pitch.ac" in tt["brief_task"]

    # Also verify spl_per_agent=True with partner="agy" + explicit model doesn't KeyError
    res_pool = run_helix(
        repo,
        partner="agy",
        model="gemini-4-neon-medium",
        task="Audit pitch.py",
        spl_per_agent=True,
        include_working_tree=False,
    )
    assert res_pool["ok"] is True
    assert res_pool["spl_pool"]["units"][0]["partner"] == "agy"
    assert res_pool["spl_pool"]["units"][0]["model"] == "gemini-4-neon-medium"
    assert isinstance(res_pool["tag_team"].get("brief_task"), str) and "Audit pitch.py" in res_pool["tag_team"]["brief_task"]


def test_double_helix_triad_preserves_distinct_per_strand_briefs(tmp_path: Path) -> None:
    """Fix 4: Double-Helix claude+codex must NEVER concatenate Strand A (0°) and Strand B (180°) into one brief."""
    repo = _make_demo_git_repo(tmp_path)
    res = run_double_helix(
        repo,
        partners="claude,codex",
        prompt_text="Verify `pitch.py` and `pitch.ac`; done when tests pass; preserve laws; <=6 lines.",
        include_working_tree=False,
    )
    assert res["ok"] is True
    tt = res["tag_team"]
    assert tt["runner"] == "triad"
    assert tt["spacing_deg"] == 180.0
    assert set(tt["strands"]) == {"strand_a", "strand_b"}

    sa = tt["strands"]["strand_a"]
    sb = tt["strands"]["strand_b"]
    assert sa["partner"] == "claude" and sb["partner"] == "codex"
    assert "STRAND A" in sa["brief_task"] and "STRAND B" not in sa["brief_task"]
    assert "STRAND B" in sb["brief_task"] and "STRAND A" not in sb["brief_task"]
    # Exact 180° antipodal separation preserved between distinct per-strand briefs
    sep = abs((sb["angle_deg"] - sa["angle_deg"]) % 360.0)
    assert abs(sep - 180.0) < 1e-3
    assert "result" in sa and "result" in sb


def test_v024_helix_agy_readonly_brief_guard_and_no_imd_split_on_small_explicit_paths(tmp_path: Path) -> None:
    """v0.24.0 Deliverable 4: helix --partner agy readonly embeds branch/head_sha + sandbox rule and keeps <=4 explicit files in Stage 1."""
    from prism.helix import run_helix
    from prism.tag_team import plan_tag_team

    repo = _make_demo_git_repo(tmp_path)
    res = run_helix(
        repo,
        partner="agy",
        paths=["pitch.py", "pitch.ac"],
        task="Audit pitch.py and pitch.ac",
        include_working_tree=False,
    )
    assert res["ok"] is True
    tt = res["tag_team"]["result"]
    assert len(tt["workers"]) == 1
    assert tt["workers"][0]["stage"] == 1
    assert set(tt["workers"][0]["owned_paths"]) == {"pitch.py", "pitch.ac"}

    # Verify plan_tag_team with runner="agy", readonly=True embeds resolved branch + head_sha + sandbox rule
    plan = plan_tag_team(
        root=repo,
        targets=["pitch.py", "pitch.ac"],
        task="Audit pitch.py and pitch.ac",
        workers=1,
        budget_per_worker=1200,
        readonly=True,
        runner="agy",
    )
    assert plan.imd_splits_applied == 0
    assert len(plan.workers) == 1
    brief = plan.workers[0].brief_text
    assert "# AGY READ-ONLY SANDBOX:" in brief
    assert "do NOT call Bash/shell or write plan files" in brief
    assert "# GIT CONTEXT (pre-resolved; do NOT run git/shell): branch=" in brief
    assert "head_sha=" in brief
    assert "head_sha=unknown" not in brief

    # Real-repo check: prism/spl_agent.py + prism/helix_spl.py with workers=1, readonly=True stay in ONE Stage-1 worker!
    repo_root = Path(__file__).resolve().parents[1]
    real_plan = plan_tag_team(
        root=repo_root,
        targets=["prism/spl_agent.py", "prism/helix_spl.py"],
        task="Audit SPL agent and helix SPL gate",
        workers=1,
        budget_per_worker=1800,
        readonly=True,
        runner="agy",
    )
    assert real_plan.imd_splits_applied == 0
    assert len(real_plan.workers) == 1
    assert real_plan.workers[0].stage == 1
    assert set(real_plan.workers[0].owned_paths) == {"prism/spl_agent.py", "prism/helix_spl.py"}
    assert "# AGY READ-ONLY SANDBOX:" in real_plan.workers[0].brief_text


def test_v024_wave4_helix_spl_hardening_findings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Wave 4 fixes 2, 3, 4, 5: AC_GOALPOST_SHIFT reconciler fail-closed, case-insensitive pkg-lock guard, extra_copy_dirs deny+caps, and duplicate-partner regression preservation."""
    import prism.helix_spl as helix_spl_mod
    from prism.helix_spl import build_per_agent_spl_specs, reconcile_helix_verdicts
    from prism.prompt_lint import lint_decision_card

    # 1. Finding 2: reconcile_helix_verdicts MUST fail closed on motion == AC_GOALPOST_SHIFT even with HOLDS + INTACT
    r_shift = reconcile_helix_verdicts(
        [
            {
                "slot_id": "A0",
                "partner": "claude",
                "snapshot_role": "before",
                "motion": "CODE_BURN_DOWN",
                "verdict": "HOLDS",
                "goalpost_integrity": "INTACT",
            },
            {
                "slot_id": "A1",
                "partner": "claude",
                "snapshot_role": "after",
                "motion": "AC_GOALPOST_SHIFT",
                "verdict": "HOLDS",
                "goalpost_integrity": "INTACT",
            },
        ],
        expected_spacing_deg=180.0,
    )
    assert r_shift["ok"] is False
    assert r_shift["has_drift"] is True
    assert r_shift["consensus"] == "GOALPOST_DRIFT_DETECTED"
    assert r_shift["escalation_card"] is not None
    assert "(A1)" in r_shift["escalation_card"]
    assert lint_decision_card(r_shift["escalation_card"], max_tokens=55)["ok"] is True

    r_shift_lower = reconcile_helix_verdicts(
        [{"slot_id": "S0", "motion": "ac_goalpost_shift", "verdict": "HOLDS", "goalpost_integrity": "INTACT"}]
    )
    assert r_shift_lower["ok"] is False
    assert r_shift_lower["consensus"] == "GOALPOST_DRIFT_DETECTED"

    # 2. Finding 3: _validate_pkg_lock_outside_root blocks case-insensitive non-existent paths inside root
    repo = _make_demo_git_repo(tmp_path)
    with pytest.raises(SecurityError, match="strictly outside --root"):
        build_spl_helix_spec(repo, ac_paths=["pitch.ac"], code_paths=["pitch.py"], pkg_lock=repo / "nonexistent_lock.json")

    upper_nonexistent_lock = repo.parent / repo.name.upper() / "nonexistent_lock.json"
    upper_nested_lock = repo.parent / repo.name.upper() / "nested" / "nonexistent_lock.json"
    if sys.platform in ("darwin", "win32"):
        for bad_lock in (upper_nonexistent_lock, upper_nested_lock):
            with pytest.raises(SecurityError, match="strictly outside --root"):
                build_spl_helix_spec(repo, ac_paths=["pitch.ac"], code_paths=["pitch.py"], pkg_lock=bad_lock)

    # Also verify darwin normcase/lower + APFS NFC/NFD enforcement cross-platform (including Linux/Windows CI)
    with monkeypatch.context() as mp:
        mp.setattr(helix_spl_mod.sys, "platform", "darwin")
        with pytest.raises(SecurityError, match="strictly outside --root"):
            build_spl_helix_spec(
                repo,
                ac_paths=["pitch.ac"],
                code_paths=["pitch.py"],
                pkg_lock=upper_nested_lock,
            )
        with pytest.raises(SecurityError, match="strictly outside --root"):
            helix_spl_mod._validate_pkg_lock_outside_root(
                tmp_path / "cafe\u0301_future" / "nonexistent.json",
                tmp_path / "caf\u00e9_future",
            )

    # Legitimate sibling directory with shared prefix remains allowed
    ok_lock = repo.parent / f"{repo.name}_outside" / "prism.lock.json"
    ok_spec = build_spl_helix_spec(repo, ac_paths=["pitch.ac"], code_paths=["pitch.py"], pkg_lock=ok_lock)
    assert ok_spec["pkg_lock"] is not None

    # Symlink outside root pointing to a non-existent lock inside root is blocked
    sym_lock = tmp_path / "ext_lock_link.json"
    try:
        sym_lock.symlink_to(repo / "nonexistent_target.json")
    except OSError:
        sym_lock = None
    if sym_lock is not None:
        with pytest.raises(SecurityError, match="strictly outside --root"):
            build_spl_helix_spec(repo, ac_paths=["pitch.ac"], code_paths=["pitch.py"], pkg_lock=sym_lock)

    # 3. Finding 4: extra_copy_dirs checks full relpath + components + source path, skips symlinks, and enforces caps
    extra_ok = tmp_path / "extra_ok"
    extra_ok.mkdir()
    (extra_ok / "ok.diff").write_bytes(b"+ok\n")
    (extra_ok / "secret.env").write_bytes(b"TOKEN=nope\n")
    outside_secret = tmp_path / "outside_secret.txt"
    outside_secret.write_bytes(b"SECRET_TARGET\n")
    try:
        (extra_ok / "sym.txt").symlink_to(outside_secret)
    except OSError:
        pass

    extra_pair = tmp_path / "extra_pair"
    extra_pair.mkdir()
    (extra_pair / "config").write_bytes(b"[core]\n")
    (extra_pair / "settings.local.json").write_bytes(b"{}\n")

    extra_aws_src = tmp_path / ".aws"
    extra_aws_src.mkdir()
    (extra_aws_src / "credentials").write_bytes(b"[default]\n")
    (extra_aws_src / "plain.txt").write_bytes(b"from aws dir\n")

    slot = [
        {
            "slot": 0,
            "slot_id": "S0",
            "partner": "claude",
            "snapshot_role": "after",
            "rev": "HEAD",
            "short_sha": "head",
            "ac_paths": ["pitch.ac"],
            "vbap_files": ["pitch.py"],
        }
    ]
    pool = build_per_agent_spl_specs(
        repo,
        slot,
        state_dir=tmp_path / "st_extra_deny",
        materialize_snapshots=True,
        extra_copy_dirs={
            ".helix_future": extra_ok,
            ".aws": extra_ok,
            ".git": extra_pair,
            ".claude": extra_pair,
            "secrets.json/sub": extra_ok,
            "safe_from_aws": extra_aws_src,
            "../escape": extra_ok,
        },
    )
    snap_root = Path(pool["units"][0]["snapshot_root"])
    mounted_code = pool["units"][0]["spl"]["mounted_code_paths"]
    assert (snap_root / ".helix_future" / "ok.diff").is_file()
    assert ".helix_future/ok.diff" in mounted_code
    assert not (snap_root / ".helix_future" / "secret.env").exists()
    assert not (snap_root / ".helix_future" / "sym.txt").exists()
    assert not (snap_root / ".aws").exists()
    assert not (snap_root / ".git" / "config").exists()
    assert not (snap_root / ".claude" / "settings.local.json").exists()
    assert not (snap_root / "secrets.json").exists()
    assert not (snap_root / "safe_from_aws" / "credentials").exists()
    assert not (snap_root / "safe_from_aws" / "plain.txt").exists()
    assert not (snap_root.parent / "escape").exists()

    # _path_or_component_denied directly denies credential dirs without caller-side /_probe hacks
    assert helix_spl_mod._path_or_component_denied(".aws") is True
    assert helix_spl_mod._path_or_component_denied("nested/.ssh") is True
    assert helix_spl_mod._path_or_component_denied(".helix_future/ok.diff") is False

    # POSIX FIFO must not hang _read_regular_file_bounded (O_NONBLOCK returns None immediately)
    if hasattr(os, "mkfifo"):
        fifo_p = tmp_path / "nonblock_test.fifo"
        os.mkfifo(fifo_p)
        assert helix_spl_mod._read_regular_file_bounded(fifo_p, 1024) is None

    # Destination symlink inside slot_root (both file symlink -> sibling & dir symlink -> .aws) MUST NOT be followed
    sym_src = tmp_path / "extra_sym_dst"
    sym_src.mkdir()
    (sym_src / "payload.txt").write_bytes(b"OVERWRITE_ATTEMPT")
    orig_materialize = helix_spl_mod.materialize_git_snapshot
    planted_syms = False

    def _materialize_with_dst_symlinks(repo_dir, rev, dest_dir, *, overwrite=False):
        nonlocal planted_syms
        res = orig_materialize(repo_dir, rev, dest_dir, overwrite=overwrite)
        d_root = Path(res["dest"])
        hf = d_root / ".helix_future"
        hf.mkdir(parents=True, exist_ok=True)
        victim = hf / "victim.txt"
        victim.write_bytes(b"ORIGINAL_VICTIM")
        aws_dir = d_root / ".aws"
        aws_dir.mkdir(parents=True, exist_ok=True)
        try:
            (hf / "payload.txt").symlink_to(victim)
            (d_root / "innocent_link").symlink_to(aws_dir, target_is_directory=True)
            planted_syms = True
        except OSError:
            planted_syms = False
        return res

    with monkeypatch.context() as mp:
        mp.setattr(helix_spl_mod, "materialize_git_snapshot", _materialize_with_dst_symlinks)
        pool_sym = build_per_agent_spl_specs(
            repo,
            slot,
            state_dir=tmp_path / "st_dst_sym",
            materialize_snapshots=True,
            extra_copy_dirs={".helix_future": sym_src, "innocent_link": sym_src},
        )
    if planted_syms:
        sym_snap = Path(pool_sym["units"][0]["snapshot_root"])
        assert (sym_snap / ".helix_future" / "victim.txt").read_bytes() == b"ORIGINAL_VICTIM"
        assert not (sym_snap / ".aws" / "payload.txt").exists()
        assert ".helix_future/payload.txt" not in pool_sym["units"][0]["spl"]["mounted_code_paths"]
        assert "innocent_link/payload.txt" not in pool_sym["units"][0]["spl"]["mounted_code_paths"]

    # Cap checks: max files, per-file bytes, and total bytes all fail closed with SecurityError
    many_dir = tmp_path / "extra_many"
    many_dir.mkdir()
    for i in range(3):
        (many_dir / f"f{i}.txt").write_bytes(b"hello")
    with monkeypatch.context() as mp:
        mp.setattr(helix_spl_mod, "_MAX_EXTRA_COPY_FILES", 2)
        with pytest.raises(SecurityError, match="max file limit"):
            build_per_agent_spl_specs(
                repo,
                slot,
                state_dir=tmp_path / "st_cap_files",
                materialize_snapshots=True,
                extra_copy_dirs={".helix_future": many_dir},
            )

    big_file_dir = tmp_path / "extra_big"
    big_file_dir.mkdir()
    (big_file_dir / "big.txt").write_bytes(b"A" * 32)
    with monkeypatch.context() as mp:
        mp.setattr(helix_spl_mod, "_MAX_EXTRA_COPY_FILE_BYTES", 16)
        with pytest.raises(SecurityError, match="per-file limit"):
            build_per_agent_spl_specs(
                repo,
                slot,
                state_dir=tmp_path / "st_cap_file_bytes",
                materialize_snapshots=True,
                extra_copy_dirs={".helix_future": big_file_dir},
            )

    tot_dir = tmp_path / "extra_tot"
    tot_dir.mkdir()
    (tot_dir / "a.txt").write_bytes(b"A" * 24)
    (tot_dir / "b.txt").write_bytes(b"B" * 24)
    with monkeypatch.context() as mp:
        mp.setattr(helix_spl_mod, "_MAX_EXTRA_COPY_FILE_BYTES", 64)
        mp.setattr(helix_spl_mod, "_MAX_EXTRA_COPY_TOTAL_BYTES", 40)
        with pytest.raises(SecurityError, match="total byte limit"):
            build_per_agent_spl_specs(
                repo,
                slot,
                state_dir=tmp_path / "st_cap_total_bytes",
                materialize_snapshots=True,
                extra_copy_dirs={".helix_future": tot_dir},
            )

    # 4. Finding 5: duplicate partner slots in after MUST preserve FAULT / regression instead of overwriting
    for after_order in (
        [
            {"slot_id": "A1a", "partner": "claude", "snapshot_role": "after", "verdict": "FAULT", "goalpost_integrity": "INTACT"},
            {"slot_id": "A1b", "partner": "claude", "snapshot_role": "after", "verdict": "HOLDS", "goalpost_integrity": "INTACT"},
        ],
        [
            {"slot_id": "A1a", "partner": "claude", "snapshot_role": "after", "verdict": "HOLDS", "goalpost_integrity": "INTACT"},
            {"slot_id": "A1b", "partner": "claude", "snapshot_role": "after", "verdict": "FAULT", "goalpost_integrity": "INTACT"},
        ],
        [
            {"slot_id": "A1a", "partner": "claude", "snapshot_role": "after", "verdict": "FAULT", "goalpost_integrity": "INTACT"},
            {"slot_id": "A1b", "partner": "claude", "snapshot_role": "after", "verdict": "UNSPECIFIED", "goalpost_integrity": "INTACT"},
        ],
    ):
        r_dup = reconcile_helix_verdicts(
            [
                {"slot_id": "A0", "partner": "claude", "snapshot_role": "before", "verdict": "HOLDS", "goalpost_integrity": "INTACT"},
                *after_order,
            ]
        )
        assert r_dup["ok"] is False
        assert r_dup["temporal_regression"] is True
        assert r_dup["consensus"] == "TEMPORAL_REGRESSION"
        assert r_dup["escalation_card"] is not None
        assert lint_decision_card(r_dup["escalation_card"], max_tokens=55)["ok"] is True

    # Symmetric before duplicate guard: earlier before:FAULT must NOT be masked by later before:HOLDS
    r_pre_fault = reconcile_helix_verdicts(
        [
            {"slot_id": "A0a", "partner": "claude", "snapshot_role": "before", "verdict": "FAULT", "goalpost_integrity": "INTACT"},
            {"slot_id": "A0b", "partner": "claude", "snapshot_role": "before", "verdict": "HOLDS", "goalpost_integrity": "INTACT"},
            {"slot_id": "A1", "partner": "claude", "snapshot_role": "after", "verdict": "FAULT", "goalpost_integrity": "INTACT"},
        ]
    )
    assert r_pre_fault["ok"] is False
    assert r_pre_fault["temporal_regression"] is False
    assert r_pre_fault["consensus"] == "STRAND_DIVERGENCE"

    # Case/whitespace-normalized snapshot_role preserves temporal regression; whitespace-only partner falls back safely
    r_case_role = reconcile_helix_verdicts(
        [
            {"slot_id": "A0", "partner": "Claude", "snapshot_role": " BEFORE ", "verdict": "HOLDS", "goalpost_integrity": "INTACT"},
            {"slot_id": "A1a", "partner": "claude", "snapshot_role": "AFTER", "verdict": "FAULT", "goalpost_integrity": "INTACT"},
            {"slot_id": "A1b", "partner": "claude", "snapshot_role": " after ", "verdict": "HOLDS", "goalpost_integrity": "INTACT"},
        ]
    )
    assert r_case_role["ok"] is False
    assert r_case_role["temporal_regression"] is True
    assert r_case_role["consensus"] == "TEMPORAL_REGRESSION"

    r_ws_partner = reconcile_helix_verdicts(
        [
            {"slot_id": "A0", "partner": "   ", "snapshot_role": "before", "verdict": "HOLDS", "goalpost_integrity": "INTACT"},
            {"slot_id": "B0", "partner": "   ", "snapshot_role": "before", "verdict": "FAULT", "goalpost_integrity": "INTACT"},
            {"slot_id": "A1", "partner": "   ", "snapshot_role": "after", "verdict": "FAULT", "goalpost_integrity": "INTACT"},
        ]
    )
    assert r_ws_partner["ok"] is False
    assert r_ws_partner["temporal_regression"] is False
    assert r_ws_partner["consensus"] == "STRAND_DIVERGENCE"


def test_measure_model_shot_angle_is_strictly_order_invariant() -> None:
    """v0.25.0 Deliverable 2: measure_model_shot_angle canonicalizes cited_paths so reversing order cannot flip dipole Y -> -Y."""
    src_a = (
        "def authenticate_token(token: str, secret: str) -> bool:\n"
        "    if not token or not secret:\n"
        "        return False\n"
        "    return token == secret\n"
    )
    src_b = (
        "def aggregate_metrics(rows: list[dict[str, float]]) -> float:\n"
        "    total = 0.0\n"
        "    for r in rows:\n"
        "        total += r.get('latency_ms', 0.0) * r.get('weight', 1.0)\n"
        "    return total / max(1, len(rows))\n"
    )
    src_c = (
        "def rollback_ledger(entries: list[str]) -> int:\n"
        "    reverted = 0\n"
        "    for e in reversed(entries):\n"
        "        if e:\n"
        "            reverted += 1\n"
        "    return reverted\n"
    )
    sources = {"a.py": src_a, "b.py": src_b, "c.py": src_c}
    events = {p: extract_skeleton(s, p) for p, s in sources.items()}

    # 2-file order reversal must yield bit-for-bit identical observed angle & residual
    ab = measure_model_shot_angle(["a.py", "b.py"], sources, events, planned_angle_deg=90.0, task="audit auth and metrics")
    ba = measure_model_shot_angle(["b.py", "a.py"], sources, events, planned_angle_deg=90.0, task="audit auth and metrics")
    assert ab["observed_angle_deg"] is not None
    assert ab == ba
    assert ab["matched_paths"] == ["a.py", "b.py"]
    # Non-trivial off-axis angle confirms dipole Y is active (would previously flip 360 - theta on reversal)
    assert abs(ab["observed_angle_deg"] - 0.0) > 1e-3 and abs(ab["observed_angle_deg"] - 180.0) > 1e-3

    # 3-file arbitrary permutations + duplicates + unknown paths all match canonical sorted order
    abc = measure_model_shot_angle(["a.py", "b.py", "c.py"], sources, events, planned_angle_deg=45.0)
    for perm in (
        ["c.py", "b.py", "a.py"],
        ["b.py", "c.py", "a.py", "b.py", "missing.py"],
        ["c.py", "a.py", "missing.py", "b.py", "a.py"],
    ):
        got = measure_model_shot_angle(perm, sources, events, planned_angle_deg=45.0)
        assert got == abc
        assert got["matched_paths"] == ["a.py", "b.py", "c.py"]

    # Empty / unmatched cited_paths returns None cleanly
    empty = measure_model_shot_angle(["nonexistent.py"], sources, events, planned_angle_deg=180.0)
    assert empty == {
        "planned_angle_deg": 180.0,
        "observed_angle_deg": None,
        "angular_residual_deg": None,
        "matched_paths": [],
    }
