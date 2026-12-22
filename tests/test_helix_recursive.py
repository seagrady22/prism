"""Tests for Retrograde Recursive Fixed-Point Helix (`prism/helix_recursive.py`)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import random
import subprocess

import pytest

from prism.cli import main as cli_main
from prism.helix_recursive import (
    MODEL_ROSTER,
    analyze_branch_divergence,
    build_disagreement_pipe_packet,
    compute_snapshot_energy,
    energy_strictly_improves,
    format_recursive_helix_report,
    format_stats_leaderboard,
    materialize_causal_cone,
    parse_model_pool,
    run_recursive_helix,
    sample_random_quad,
    summarize_recursive_stats,
)
from prism.prompt_lint import lint_decision_card
from prism.security_gate import SecurityError


def _git(repo: Path, *args: str) -> str:
    env = dict(
        os.environ,
        GIT_AUTHOR_NAME="Test",
        GIT_AUTHOR_EMAIL="test@example.com",
        GIT_COMMITTER_NAME="Test",
        GIT_COMMITTER_EMAIL="test@example.com",
        GIT_TERMINAL_PROMPT="0",
    )
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, env=env).stdout.strip()


def _make_three_commit_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "oss_sample"
    repo.mkdir()
    _git(repo, "init", "-b", "main")

    # Commit t-2: ancient history (MUST NOT be visible inside t-1 causal cone!)
    (repo / "ancient_secret_clue.txt").write_text("ONLY_IN_T_MINUS_2\n", encoding="utf-8")
    (repo / "app.py").write_text("def calc(x: int) -> int:\n    return x\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "t-2 ancient")

    # Commit t-1: removes ancient clue, introduces a real unsafe_yaml_load AST defect + v1 AC
    (repo / "ancient_secret_clue.txt").unlink()
    (repo / "app.py").write_text(
        "import yaml\n\n"
        "def load_cfg(raw: str):\n"
        "    return yaml.load(raw)  # unsafe_yaml_load introduced at t-1\n\n"
        "def calc(x: int) -> int:\n"
        "    return x\n",
        encoding="utf-8",
    )
    (repo / "laws.ac").write_text(
        "domain calc\n\nlaw id\n    for x in [0, 1, 2]\n    expect out = x\n",
        encoding="utf-8",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "t-1 add unsafe yaml.load defect and ac")

    # Commit t: builds on top of t-1 without fixing the unsafe yaml.load defect
    (repo / "app.py").write_text(
        "import yaml\n\n"
        "def load_cfg(raw: str):\n"
        "    return yaml.load(raw)  # still unsafe at t\n\n"
        "def calc(x: int) -> int:\n"
        "    return x\n\n"
        "def double(x: int) -> int:\n"
        "    return calc(x) * 2\n",
        encoding="utf-8",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "t add double")
    return repo


def test_random_quad_sampling_unbiased_and_cross_family() -> None:
    pool = parse_model_pool("all")
    assert len(pool) == len(MODEL_ROSTER) == 7

    rng = random.Random(42)
    seat_counts: dict[str, dict[str, int]] = {m.alias: {} for m in pool}
    for _ in range(140):
        q = sample_random_quad(pool, rng=rng, cross_family=True)
        # Antipodal pairs must always cross vendor families
        assert q["A_0deg"].family != q["B_180deg"].family
        assert q["S_90deg"].family != q["S_270deg"].family
        # All 4 seats are distinct models spanning all 3 vendor families
        assert len({m.alias for m in q.values()}) == 4
        assert len({m.family for m in q.values()}) == 3
        for seat, cand in q.items():
            seat_counts[cand.alias][seat] = seat_counts[cand.alias].get(seat, 0) + 1

    # Every single model in the 7-model pool appears across ALL 4 seats (zero hardcoded pinning!)
    for alias, seats in seat_counts.items():
        assert set(seats) == {"A_0deg", "B_180deg", "S_90deg", "S_270deg"}, f"{alias} missed seats: {seats}"


def test_causal_cone_hides_history_before_t_minus_1_and_exposes_future_diffs(tmp_path: Path) -> None:
    repo = _make_three_commit_repo(tmp_path)
    t_sha = _git(repo, "rev-parse", "HEAD")
    t1_sha = _git(repo, "rev-parse", "HEAD~1")

    cone_dir = tmp_path / "cone"
    pipe = build_disagreement_pipe_packet(
        divergence={"changed_a": ["app.py"], "changed_b": ["app.py"], "contested_files": ["app.py"], "divergence_score": 1.0},
        a_model=MODEL_ROSTER[0],
        b_model=MODEL_ROSTER[2],
        a_note="Fix eval in calc",
        b_note="Wrap calc in safe helper",
    )
    cone = materialize_causal_cone(
        repo,
        anchor_rev=t1_sha,
        forward_rev=t_sha,
        diff_t_to_a="--- a/app.py\n+++ b/app.py\n-eval\n+int\n",
        diff_t_to_b="--- a/app.py\n+++ b/app.py\n-eval\n+abs\n",
        pipe_packet=pipe,
        dest_dir=cone_dir,
    )
    assert cone["ok"] is True
    assert cone["has_git_history"] is False
    assert not (Path(cone["repo_dir"]) / ".git").exists()
    # Commit t-2 artifact MUST NOT exist inside the t-1 causal cone
    assert not (Path(cone["repo_dir"]) / "ancient_secret_clue.txt").exists()
    # Commit t-1 tree + forward diffs > t-1 MUST exist
    assert (Path(cone["repo_dir"]) / "app.py").is_file()
    assert "def double" in (Path(cone["future_dir"]) / "base_to_t.diff").read_text(encoding="utf-8")
    assert "+int" in (Path(cone["future_dir"]) / "t_to_A.diff").read_text(encoding="utf-8")
    assert "+abs" in (Path(cone["future_dir"]) / "t_to_B.diff").read_text(encoding="utf-8")
    assert json.loads((Path(cone["future_dir"]) / "ab_pipe.json").read_text(encoding="utf-8"))["contested_files"] == ["app.py"]


def test_recursive_helix_converges_via_retrograde_history_rewrite_and_logs_stats(tmp_path: Path) -> None:
    repo = _make_three_commit_repo(tmp_path)
    head_before = _git(repo, "rev-parse", "HEAD")

    # Round 1: A & B disagree on branch edits (still leaving eval defect or diverging);
    #          t-1 90° skeptic detects the eval defect originated at t-1 -> ALTER_HISTORY_PROPAGATE_UP (removes eval!).
    # Round 2: Both A & B and t-1 skeptics inspect the repaired shadow tree -> QUIESCENT fixed point!
    seen_phases: list[tuple[int, str, str]] = []

    def _sim_agent(req: dict) -> dict:
        rnd = req["round"]
        phase = req["phase"]
        seat = req["seat"]
        seen_phases.append((rnd, phase, seat))

        if rnd == 1:
            if phase == "forward_blind" and seat == "A_0deg":
                return {
                    "action": "LOCAL_RESOLVE",
                    "edits": {"app.py": "def calc(x: int) -> int:\n    return eval(str(x))\n\ndef double(x: int) -> int:\n    return int(x) * 2\n"},
                    "note": "Fixed double only",
                    "wall_s": 1.2,
                    "tokens": 400,
                    "cost_usd": 0.01,
                }
            if phase == "forward_blind" and seat == "B_180deg":
                return {
                    "action": "LOCAL_RESOLVE",
                    "edits": {"app.py": "def calc(x: int) -> int:\n    return eval(str(x))\n\ndef double(x: int) -> int:\n    return x + x\n"},
                    "note": "Alternative double impl",
                    "wall_s": 1.5,
                    "tokens": 520,
                    "cost_usd": 0.012,
                }
            if phase == "disagreement_pipe":
                return {"pipe_reply": "Disagree on double; root eval bug sits in calc at t-1."}
            if phase == "retrograde_skeptic" and seat == "S_90deg":
                # Verify strict causal cone has zero .git history!
                assert req["causal_cone"]["has_git_history"] is False
                return {
                    "action": "ALTER_HISTORY_PROPAGATE_UP",
                    "history_edits": {
                        "app.py": (
                            "def calc(x: int) -> int:\n"
                            "    return int(x)\n\n"
                            "def double(x: int) -> int:\n"
                            "    return calc(x) * 2\n"
                        )
                    },
                    "unique_catch": True,
                    "wall_s": 2.0,
                    "tokens": 600,
                    "cost_usd": 0.02,
                }
            return {"action": "QUIESCENT", "wall_s": 1.0, "tokens": 300, "cost_usd": 0.008}

        # Round 2: unsafe yaml.load is gone (ast_defects == 0) -> every seat returns QUIESCENT!
        if phase == "forward_blind":
            cur_code = (Path(req["branch_dir"]) / "app.py").read_text(encoding="utf-8")
            assert "yaml.load(" not in cur_code
        return {"action": "QUIESCENT", "wall_s": 0.8, "tokens": 250, "cost_usd": 0.005}

    stats_file = tmp_path / "stats.jsonl"
    res = run_recursive_helix(
        repo,
        seed=7,
        max_rounds=4,
        max_backtrack_depth=2,
        state_dir=tmp_path / "rstate",
        stats_path=stats_file,
        agent_executor=_sim_agent,
    )
    assert res["ok"] is True
    assert res["status"] == "CONVERGED_FIXED_POINT"
    assert res["main_untouched"] is True
    assert _git(repo, "rev-parse", "HEAD") == head_before
    assert res["rounds_completed"] == 2
    assert res["rounds"][0]["propagation_action"] == "ALTER_HISTORY_PROPAGATE_UP"
    assert res["rounds"][0]["accepted_by_lyapunov"] is True
    assert res["rounds"][0]["energy_after"]["ast_defects"] == 0
    assert res["rounds"][1]["propagation_action"] == "QUIESCENT"
    assert any(ph == "disagreement_pipe" for _, ph, _ in seen_phases)

    # Stats ledger recorded 8 unbiased model-seat rows (4 per round × 2 rounds)
    summ = summarize_recursive_stats(stats_file)
    assert summ["total_records"] == 8
    assert sum(r["unique_catches"] for r in summ["leaderboard"]) == 1
    board_txt = format_stats_leaderboard(summ)
    assert "RECURSIVE HELIX MODEL STATS" in board_txt
    rep_txt = format_recursive_helix_report(res)
    assert "CONVERGED_FIXED_POINT" in rep_txt


def test_recursive_helix_lyapunov_veto_and_cycle_breaker_and_cli(tmp_path: Path, capsys) -> None:
    repo = _make_three_commit_repo(tmp_path)

    # 1. Lyapunov gate vetoes cosmetic churn that adds an AST defect or drops zero energy
    e0 = compute_snapshot_energy(repo, divergence_score=0.0)
    ok_same, reason_same = energy_strictly_improves(e0, e0)
    assert ok_same is False and reason_same == "no_op_identical_state"

    e_worse = {**e0, "state_hash": "different0000001", "ast_defects": e0["ast_defects"] + 1}
    ok_w, reason_w = energy_strictly_improves(e0, e_worse)
    assert ok_w is False and "lyapunov_regression:ast_defects" in reason_w

    e_churn = {**e0, "state_hash": "different0000002"}
    ok_c, reason_c = energy_strictly_improves(e0, e_churn)
    assert ok_c is False and reason_c == "vetoed_cosmetic_churn"

    # 2. Cycle breaker catches A -> B -> A oscillation and emits a <=55-tok signal-prompt escalation card
    orig_app = (repo / "app.py").read_text(encoding="utf-8")

    def _oscillating_agent(req: dict) -> dict:
        rnd = req["round"]
        phase = req["phase"]
        seat = req["seat"]
        if phase == "forward_blind" and seat == "A_0deg":
            return {"action": "LOCAL_RESOLVE", "edits": {"app.py": "def calc(x: int) -> int:\n    return int(x)\n"}}
        if phase == "retrograde_skeptic" and seat == "S_90deg":
            if rnd == 1:
                return {"action": "ALTER_HISTORY_PROPAGATE_UP", "history_edits": {"app.py": "def calc(x: int) -> int:\n    return int(x)\n"}}
            # Round 2 tries to flip right back to the exact initial state -> CYCLE_BROKEN!
            return {"action": "ALTER_HISTORY_PROPAGATE_UP", "history_edits": {"app.py": orig_app}}
        return {"action": "QUIESCENT"}

    cyc = run_recursive_helix(
        repo,
        seed=11,
        max_rounds=4,
        state_dir=tmp_path / "cyc_state",
        stats_path=tmp_path / "cyc_stats.jsonl",
        agent_executor=_oscillating_agent,
    )
    assert cyc["ok"] is False
    assert cyc["status"] == "CYCLE_BROKEN"
    assert cyc["escalation_card"] is not None
    assert lint_decision_card(cyc["escalation_card"], max_tokens=55)["ok"] is True

    # 3. CLI dry-run (`prism recursive-helix` + `prism helix stats`)
    rc = cli_main(["recursive-helix", str(repo), "--seed", "99", "--state-dir", str(tmp_path / "cli_st"), "--stats-path", str(tmp_path / "cli_stats.jsonl"), "--json"])
    assert rc == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert cli_out["status"] == "DRY_RUN_PLANNED"
    assert cli_out["main_untouched"] is True
    assert cli_out["rounds"][0]["causal_cone"]["has_git_history"] is False

    rc_st = cli_main(["helix", "stats", str(repo), "--stats-path", str(tmp_path / "cli_stats.jsonl")])
    assert rc_st == 0
    assert "RECURSIVE HELIX MODEL STATS" in capsys.readouterr().out


def test_suggest_blame_anchor_locates_causal_origin(tmp_path: Path) -> None:
    from prism.helix_recursive import suggest_blame_anchor

    repo = _make_three_commit_repo(tmp_path)
    # Add a 4th unrelated commit (README only) so app.py's lines originate at depth >= 1..2
    (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "docs only")

    hint = suggest_blame_anchor(repo, head_rev="HEAD", target_files=["app.py", "laws.ac"])
    # laws.ac was last touched 2 commits back (before t and before docs-only)
    assert hint["file_depths"]["laws.ac"] == 2
    assert hint["file_depths"]["app.py"] == 1
    assert hint["recommended_depth"] == 2
    assert hint["recommended_rev"] == _git(repo, "rev-parse", "HEAD~2")


def test_skeptic_regressions_ac_deletion_churn_veto_exec_fail_closed_and_learn(tmp_path: Path) -> None:
    from prism.helix_recursive import _load_reference_ac_cases, propose_ac_refinement

    repo = _make_three_commit_repo(tmp_path)
    ref_ac = _load_reference_ac_cases(repo)
    e_base = compute_snapshot_energy(repo, reference_ac_cases=ref_ac)
    # 1. Real (x, y) tuple assessment verifies all 3 cases with 0 remaining and 0 drift!
    assert e_base["ac_verified"] == 3
    assert e_base["ac_remaining"] == 0
    assert e_base["goalpost_drift"] == 0

    # 2. Deleting a reference .ac file MUST spike goalpost_drift & ac_remaining and be VETOED!
    del_dir = tmp_path / "del_ac"
    import shutil
    shutil.copytree(repo, del_dir)
    (del_dir / "laws.ac").unlink()
    e_del = compute_snapshot_energy(del_dir, reference_ac_cases=ref_ac)
    assert e_del["goalpost_drift"] >= 1
    assert e_del["ac_remaining"] >= 3
    ok_del, note_del = energy_strictly_improves(e_base, e_del)
    assert ok_del is False and "lyapunov_regression" in note_del

    # 3. Changing an observable's required output triggers AC 0.20 extend() continuation shift -> VETOED!
    shift_dir = tmp_path / "shift_ac"
    shutil.copytree(repo, shift_dir)
    (shift_dir / "laws.ac").write_text(
        "domain calc\n\nlaw id\n    for x in [0, 1, 2]\n    expect out = x + 1\n",
        encoding="utf-8",
    )
    e_shift = compute_snapshot_energy(shift_dir, reference_ac_cases=ref_ac)
    assert e_shift["goalpost_drift"] >= 1
    assert len(e_shift["continuation_changes"]) >= 1
    assert energy_strictly_improves(e_base, e_shift)[0] is False

    # 4. Unilateral cosmetic whitespace edit is VETOED even if A/B diverge (no synthetic divergence=0 bypass!)
    def _whitespace_churn(req: dict) -> dict:
        if req["phase"] == "forward_blind" and req["seat"] == "A_0deg":
            orig = (Path(req["branch_dir"]) / "app.py").read_text(encoding="utf-8")
            return {"action": "LOCAL_RESOLVE", "edits": {"app.py": orig + "\n# cosmetic comment\n"}}
        if req["phase"] == "retrograde_skeptic":
            return {"action": "LOCAL_RESOLVE"}
        return {"action": "QUIESCENT"}

    res_churn = run_recursive_helix(
        repo,
        seed=5,
        max_rounds=1,
        state_dir=tmp_path / "churn_st",
        stats_path=tmp_path / "churn_stats.jsonl",
        agent_executor=_whitespace_churn,
    )
    assert res_churn["rounds"][0]["lyapunov_vetoed"] is True
    assert res_churn["rounds"][0]["lyapunov_note"] == "vetoed_cosmetic_churn"

    # 5. execute=True with agent_executor=None MUST fail closed (never fabricate QUIESCENT convergence!)
    with pytest.raises(ValueError, match="requires an explicit agent_executor"):
        run_recursive_helix(repo, execute=True, agent_executor=None)

    # 6. LOCAL_RESOLVE preserves B-only edits when A made no edits (fixes real unsafe_yaml_load defect -> 1->0!)
    def _b_only_fix(req: dict) -> dict:
        if req["round"] == 1:
            if req["phase"] == "forward_blind" and req["seat"] == "B_180deg":
                return {
                    "action": "LOCAL_RESOLVE",
                    "edits": {
                        "app.py": (
                            "import yaml\n\n"
                            "def load_cfg(raw: str):\n"
                            "    return yaml.safe_load(raw)\n\n"
                            "def calc(x: int) -> int:\n"
                            "    return x\n\n"
                            "def double(x: int) -> int:\n"
                            "    return calc(x) * 2\n"
                        )
                    },
                }
            if req["phase"] == "retrograde_skeptic":
                return {"action": "LOCAL_RESOLVE"}
        return {"action": "QUIESCENT"}

    res_b = run_recursive_helix(
        repo,
        seed=9,
        max_rounds=3,
        state_dir=tmp_path / "b_only_st",
        stats_path=tmp_path / "b_only_stats.jsonl",
        agent_executor=_b_only_fix,
    )
    assert res_b["status"] == "CONVERGED_FIXED_POINT"
    assert res_b["rounds"][0]["selected_branch"] == "B"
    assert res_b["rounds"][0]["accepted_by_lyapunov"] is True
    assert res_b["rounds"][0]["energy_before"]["ast_defects"] == 1
    assert res_b["rounds"][0]["energy_after"]["ast_defects"] == 0
    assert "yaml.load(" not in (Path(res_b["final_shadow_dir"]) / "app.py").read_text(encoding="utf-8")

    # 7. AC 0.20 propose_ac_refinement (learn + replay) produces reviewable recovered_* law
    ac_two = (
        "domain pitch\n\n"
        "law low\n    for x in [0, 1, 2]\n    expect y = x\n\n"
        "law high\n    for x in [10, 11, 12]\n    expect y = x + 1\n"
    )
    ref_res = propose_ac_refinement(
        ac_two,
        evidence=[{"inputs": {"x": 0}, "expected": {"y": 0}}, {"inputs": {"x": 10}, "expected": {"y": 11}}],
        base=1,
    )
    assert ref_res["ok"] is True and ref_res["replayed_ok"] is True


def test_disagreement_pipe_attaches_empty_space_witness_and_mdl_delta(tmp_path: Path) -> None:
    base_d = tmp_path / "base"
    a_d = tmp_path / "branch_a"
    b_d = tmp_path / "branch_b"
    for d in (base_d, a_d, b_d):
        d.mkdir()

    pub_lines = (Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "pubchem_stoich.ac").read_text(encoding="utf-8").splitlines()
    # Base & Branch B have only L1..L5 (before Nitrogen Rule); Branch A discovers full L1..L7!
    pre_n = "\n".join(pub_lines[:48]) + "\n"
    full_n = "\n".join(pub_lines) + "\n"
    (base_d / "chem.ac").write_text(pre_n, encoding="utf-8")
    (b_d / "chem.ac").write_text(pre_n, encoding="utf-8")
    (a_d / "chem.ac").write_text(full_n, encoding="utf-8")

    div = analyze_branch_divergence(base_d, a_d, b_d)
    pipe = build_disagreement_pipe_packet(
        divergence=div,
        a_model=MODEL_ROSTER[0],
        b_model=MODEL_ROSTER[4],
        a_note="Added ammonia + caffeine laws",
        b_note="Kept L1..L5 baseline",
    )
    assert len(pipe["ac_evidence"]) == 1
    ev = pipe["ac_evidence"][0]
    assert ev["path"] == "chem.ac"
    assert ev["comparison"] == "a_vs_b"
    assert ev["a_postures"]["dbe"] == "COMPRESSING_LAW"
    assert ev["a_memorizing"] == []
    assert ev["probes"] and ev["probes"][0]["distinguishes"] is True
    assert "dbe" in ev["probes"][0]["divergent"]


def test_local_resolve_unbiased_lyapunov_and_mdl_occam_tiebreaker(tmp_path: Path) -> None:
    # 1. MDL Occam tie-breaker accepts compressing a memorizing chain into a true law at equal verified count
    prev_e = {
        "state_hash": "aaa",
        "goalpost_drift": 0,
        "ac_remaining": 0,
        "ast_defects": 0,
        "ac_unknown": 0,
        "ac_verified": 10,
        "ac_memorizing_outputs": 1,
        "ac_rule_nodes": 15,
        "continuation_changes": [],
    }
    next_e = dict(prev_e, state_hash="bbb", ac_memorizing_outputs=0, ac_rule_nodes=3)
    ok, reason = energy_strictly_improves(prev_e, next_e)
    assert ok is True and reason == "mdl_compression_law_discovery"

    # 2. When BOTH A and B edit with no explicit prefer_branch, B wins if B actually fixes the defect!
    repo = _make_three_commit_repo(tmp_path)

    def _both_edit_b_better(req: dict[str, object]) -> dict[str, object]:
        if req["round"] == 1:
            if req["phase"] == "forward_blind" and req["seat"] == "A_0deg":
                # Cosmetic edit on A that leaves yaml.load() defect intact!
                return {"edits": {"app.py": "# comment\nimport yaml\ndef parse_cfg(s):\n    return yaml.load(s)\n"}}
            if req["phase"] == "forward_blind" and req["seat"] == "B_180deg":
                # Real fix on B removing yaml.load() defect!
                return {"edits": {"app.py": "import yaml\ndef parse_cfg(s):\n    return yaml.safe_load(s)\n"}}
            if req["phase"] == "retrograde_skeptic":
                # Neither skeptic specifies prefer_branch -> must pick B via unbiased Lyapunov ranking!
                return {"action": "LOCAL_RESOLVE"}
        return {"action": "QUIESCENT"}

    res = run_recursive_helix(
        repo,
        seed=13,
        max_rounds=3,
        state_dir=tmp_path / "ab_fair_st",
        stats_path=tmp_path / "ab_fair_stats.jsonl",
        agent_executor=_both_edit_b_better,
    )
    assert res["status"] == "CONVERGED_FIXED_POINT"
    assert res["rounds"][0]["selected_branch"] == "B"
    assert res["rounds"][0]["energy_after"]["ast_defects"] == 0
    assert "yaml.safe_load(" in (Path(res["final_shadow_dir"]) / "app.py").read_text(encoding="utf-8")


def test_ab_pipe_flags_broken_cross_output_conservation_invariants(tmp_path: Path) -> None:
    from prism.helix_recursive import _analyze_ac_branch_evidence

    base_ac = (
        "domain probs\n"
        "law normalized\n"
        "    for r in [1, 2, 3]\n"
        "    for b in [1, 2, 3]\n"
        "    expect p_red = r / (r + b)\n"
        "    expect p_blue = b / (r + b)\n"
    ).encode("utf-8")
    # Branch A preserves conservation (p_blue + p_red = 1) with an extra verified point;
    # Branch B introduces a leakage bug (p_red = r / (r + b) + 1/10 -> breaks p_blue + p_red = 1!)
    a_ac = (base_ac.decode("utf-8") + "\nlaw extra\n    given r = 4\n    given b = 4\n    expect p_red = 1/2\n    expect p_blue = 1/2\n").encode("utf-8")
    b_ac = (
        "domain probs\n"
        "law leaked\n"
        "    for r in [1, 2, 3]\n"
        "    for b in [1, 2, 3]\n"
        "    expect p_red = r / (r + b) + 1/10\n"
        "    expect p_blue = b / (r + b)\n"
    ).encode("utf-8")
    ev = _analyze_ac_branch_evidence(
        {"laws/probs.ac": base_ac},
        {"laws/probs.ac": a_ac},
        {"laws/probs.ac": b_ac},
        ["laws/probs.ac"],
    )
    assert len(ev) == 1
    row = ev[0]
    assert "p_blue + p_red = 1" in row["base_invariants"]
    assert row["a_lost_invariants"] == []
    assert "p_blue + p_red = 1" in row["b_lost_invariants"]
    assert "10 * p_blue + 10 * p_red = 11" in row["b_gained_invariants"]

    # Lyapunov gate MUST veto a candidate that breaks an existing cross-output conservation law,
    # and accept one that discovers a new conservation law at equal energy!
    prev_e = {
        "state_hash": "h1",
        "goalpost_drift": 0,
        "ac_remaining": 0,
        "ast_defects": 0,
        "ac_unknown": 0,
        "ac_verified": 9,
        "ac_memorizing_outputs": 0,
        "ac_rule_nodes": 4,
        "ac_invariants": {"laws/probs.ac": ["p_blue + p_red = 1"]},
        "ac_conservation_laws": 1,
        "continuation_changes": [],
    }
    broken_e = dict(
        prev_e,
        state_hash="h2",
        ac_verified=10,
        ac_invariants={"laws/probs.ac": ["10 * p_blue + 10 * p_red = 11"]},
    )
    ok_b, reason_b = energy_strictly_improves(prev_e, broken_e)
    assert ok_b is False and "conservation_broken" in reason_b

    gained_e = dict(
        prev_e,
        state_hash="h3",
        ac_invariants={"laws/probs.ac": ["p_blue + p_red = 1", "faces + vertices - edges = 2"]},
        ac_conservation_laws=2,
    )
    ok_g, reason_g = energy_strictly_improves(prev_e, gained_e)
    assert ok_g is True and reason_g == "conservation_law_discovery"


def test_conservation_barrier_basis_rotation_q_to_z_downgrade_and_minmax_leak(tmp_path: Path) -> None:
    """Exact Q-subspace conservation barrier accepts basis-rotated additive discovery,
    blocks Q -> Z-lattice downgrades, and rejects minmax Lavoisier leaks on real snapshots."""
    from prism.helix_recursive import _analyze_ac_branch_evidence

    # 1. Real Hardy-Weinberg additive basis rotation (2-D -> 3-D):
    #    prev has basis {freq_p+freq_q=1, 2*freq_p-2*geno_aa_dom-geno_het=0};
    #    next adds geno_aa_rec so L1 reduction rotates the 3-D basis to include
    #    geno_aa_dom+geno_aa_rec+geno_het=1 (implying the old equation via exact Q-span!).
    snap_prev = tmp_path / "hw_prev"
    snap_next = tmp_path / "hw_next"
    snap_prev.mkdir()
    snap_next.mkdir()
    (snap_prev / "hw.ac").write_text(
        "domain hw\nlaw alleles\n"
        "    for a in [1, 2, 3, 4, 5]\n"
        "    for b in [1, 2, 3, 4, 5]\n"
        "    expect freq_p = a / (a + b)\n"
        "    expect freq_q = b / (a + b)\n"
        "    expect geno_aa_dom = (a * a) / ((a + b) * (a + b))\n"
        "    expect geno_het = (2 * a * b) / ((a + b) * (a + b))\n",
        encoding="utf-8",
    )
    (snap_next / "hw.ac").write_text(
        "domain hw\nlaw alleles\n"
        "    for a in [1, 2, 3, 4, 5]\n"
        "    for b in [1, 2, 3, 4, 5]\n"
        "    expect freq_p = a / (a + b)\n"
        "    expect freq_q = b / (a + b)\n"
        "    expect geno_aa_dom = (a * a) / ((a + b) * (a + b))\n"
        "    expect geno_het = (2 * a * b) / ((a + b) * (a + b))\n"
        "    expect geno_aa_rec = (b * b) / ((a + b) * (a + b))\n",
        encoding="utf-8",
    )
    e_prev = compute_snapshot_energy(snap_prev)
    e_next = compute_snapshot_energy(snap_next)
    assert "2 * freq_p - 2 * geno_aa_dom - geno_het = 0" in e_prev["ac_invariants"]["hw.ac"]
    assert "geno_aa_dom + geno_aa_rec + geno_het = 1" in e_next["ac_invariants"]["hw.ac"]
    assert "2 * freq_p - 2 * geno_aa_dom - geno_het = 0" not in e_next["ac_invariants"]["hw.ac"]
    ok_rot, reason_rot = energy_strictly_improves(e_prev, e_next)
    assert ok_rot is True and reason_rot == "conservation_law_discovery"

    # 1b. HELIX-AB-PIPE-V1 (`_analyze_ac_branch_evidence`) must ALSO treat basis rotation as zero-loss!
    ev_rot = _analyze_ac_branch_evidence(
        {"hw.ac": (snap_prev / "hw.ac").read_bytes()},
        {"hw.ac": (snap_prev / "hw.ac").read_bytes()},
        {"hw.ac": (snap_next / "hw.ac").read_bytes()},
        ["hw.ac"],
    )
    assert ev_rot[0]["b_lost_invariants"] == []
    assert "geno_aa_dom + geno_aa_rec + geno_het = 1" in ev_rot[0]["b_gained_invariants"]

    # 2. Continuous Q -> discrete Z-lattice downgrade MUST be vetoed even when equation string matches!
    q_state = {
        "state_hash": "q1", "goalpost_drift": 0, "ac_remaining": 0, "ast_defects": 0,
        "ac_unknown": 0, "ac_verified": 10, "ac_memorizing_outputs": 0, "ac_rule_nodes": 5,
        "ac_invariants": {"s.ac": ["total - a - b = 1"]},
        "ac_invariants_spec": {"s.ac": [{"equation": "total - a - b = 1", "kind": "affine_conservation", "terms": [[1, "total"], [-1, "a"], [-1, "b"]], "rhs": 1}]},
        "ac_conservation_laws": 1, "continuation_changes": [],
    }
    z_downgrade = dict(
        q_state,
        state_hash="z2",
        ac_verified=12,
        ac_invariants_spec={"s.ac": [{"equation": "total - a - b = 1", "kind": "lattice_conservation", "terms": [[1, "total"], [-1, "a"], [-1, "b"]], "rhs": 1}]},
    )
    ok_qz, reason_qz = energy_strictly_improves(q_state, z_downgrade)
    assert ok_qz is False and "conservation_broken" in reason_qz

    # 3. MinMax stoichiometry branch comparison: Branch A leaks H2 conservation, Branch B preserves it
    base_stoich = (
        "domain water\nlaw rxn\n"
        "    for h2 in [1, 2, 3, 4, 5, 6]\n"
        "    for o2 in [1, 2, 3, 4, 5, 6]\n"
        "    expect water_mol = h2 if h2 <= 2 * o2 else 2 * o2\n"
        "    expect excess_h2 = 0 if h2 <= 2 * o2 else h2 - 2 * o2\n"
        "    expect h2_feed = h2\n"
    ).encode("utf-8")
    leak_a = base_stoich.replace(b"else h2 - 2 * o2", b"else h2 - 2 * o2 + 1")
    keep_b = base_stoich + b"    expect excess_o2 = 0 if 2 * o2 <= h2 else o2 - h2 / 2\n    expect o2_feed = o2\n"
    ev = _analyze_ac_branch_evidence(
        {"water.ac": base_stoich}, {"water.ac": leak_a}, {"water.ac": keep_b}, ["water.ac"]
    )
    assert "excess_h2 + water_mol - h2_feed = 0" in ev[0]["a_lost_invariants"]
    assert ev[0]["b_lost_invariants"] == []
    assert "2 * excess_o2 + water_mol - 2 * o2_feed = 0" in ev[0]["b_gained_invariants"]


def test_snapshot_energy_state_hash_is_crlf_lf_invariant(tmp_path: Path) -> None:
    lf_dir = tmp_path / "lf"
    crlf_dir = tmp_path / "crlf"
    lf_dir.mkdir()
    crlf_dir.mkdir()
    src = "def calc(x: int) -> int:\n    return int(x)\n"
    (lf_dir / "app.py").write_bytes(src.encode("utf-8"))
    (crlf_dir / "app.py").write_bytes(src.replace("\n", "\r\n").encode("utf-8"))
    e_lf = compute_snapshot_energy(lf_dir)
    e_crlf = compute_snapshot_energy(crlf_dir)
    assert e_lf["state_hash"] == e_crlf["state_hash"]








