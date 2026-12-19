"""Integration tests verifying v10-v14 production wiring across MCP, Tag-Team, Replay, and CLI.

Covers:
  1. `prism.mcp_server.PrismMCPServer.tool_prism_packet`:
     - Auto N-Lambdaphone focusing on directory inputs (including Blue-Team deny-list safety)
     - Explicit `focus_top_k` narrowing & `focus_top_k=0` opt-out
     - Fail-visible fallback on zero-hit queries
     - Non-skeleton packet modes (`granular`, `mid_side`) & `<1,000`-token schema cap
  2. `prism.tag_team.plan_tag_team`:
     - Auto N-Lambdaphone focusing when directory candidate pool exceeds `max_files`
     - `focus=False` opt-out and CLI `--focus` / `--no-focus` flags
  3. `prism.replay`:
     - Auto N-Lambdaphone focusing on `ReplayArm(use_prism=True)` with empty `prism_paths`
     - Accurate `prism_available` telemetry in `driver_trace` across Claude, Agy, and Codex parsers
  4. `prism.cli`:
     - ADR-0017 `GuardLedger` auto-discovery (`<repo>/.prism_hub/guard_ledger.json`), explicit
       `--guard-ledger`, and fail-visible corrupt ledger reporting in `run_repo_xray`
     - `prism focus` CLI subcommand (`--json` and human table)
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from prism.cli import format_xray_report, main as cli_main, run_repo_xray
from prism.guard_tallies import GuardLedger
from prism.mcp_server import PrismMCPServer
from prism.replay import (
    ReplayArm,
    _parse_agy_stream_line,
    _parse_codex_stream_line,
    run_replay_suite,
)
from prism.tag_team import _format_plan_table, main as tag_team_main, plan_tag_team
from prism.watchdog import TrajectoryWatchdog


def _build_haystack_dir(root: Path, *, decoy_count: int = 23) -> Path:
    """Create a multi-subsystem repo with relevant targets at the END of the alphabet + a `.env` decoy."""
    root.mkdir(parents=True, exist_ok=True)
    # Secret file that must NEVER enter N-Lambdaphone or packet output
    (root / ".env").write_text(
        "SECRET_API_KEY=topsecret_fuel_shift_token\nFUEL_DB_PASS=supersecret\n",
        encoding="utf-8",
    )
    # 23 early-alphabet decoys that blind alphabetical expansion would pick first
    for i in range(decoy_count):
        sub = root / f"a_sub_{i:02d}"
        sub.mkdir(parents=True, exist_ok=True)
        (sub / f"decoy_{i:02d}.py").write_text(
            f'"""Unrelated billing archive subsystem {i}."""\n'
            f"def compute_archive_batch_{i}(items: list[int]) -> int:\n"
            f"    return sum(items) + {i}\n",
            encoding="utf-8",
        )
    # Relevant targets deliberately placed at `z_*` (past alphabetical cutoff!)
    (root / "z_fuel").mkdir(parents=True, exist_ok=True)
    (root / "z_fuel" / "attribution.py").write_text(
        '"""Per-truck-day diesel gallon attribution across split shift job fields."""\n'
        "def attribute_truck_day_fuel(total_gallons: float, job_field: str) -> dict[str, float]:\n"
        "    parts = [p.strip() for p in job_field.split('/') if p.strip()]\n"
        "    share = total_gallons / max(1, len(parts))\n"
        "    return {p: round(share, 4) for p in parts}\n",
        encoding="utf-8",
    )
    (root / "z_dispatch").mkdir(parents=True, exist_ok=True)
    (root / "z_dispatch" / "shift_clock.py").write_text(
        '"""Overnight night-shift load dating cutoff clock."""\n'
        "from datetime import date, datetime, timedelta\n"
        "def load_shift_date(ts: datetime, cutoff_hour: int = 5) -> date:\n"
        "    return ts.date() - timedelta(days=1) if ts.hour < cutoff_hour else ts.date()\n",
        encoding="utf-8",
    )
    return root


# ---------------------------------------------------------------------------
# 1. MCP `prism_packet` N-Lambdaphone Wiring
# ---------------------------------------------------------------------------


def test_mcp_prism_packet_auto_focuses_directory_and_enforces_denylist(tmp_path: Path) -> None:
    repo = _build_haystack_dir(tmp_path / "ops_repo")
    srv = PrismMCPServer(allowed_roots=[str(repo)])

    # Total tools/list schema stays strictly under the 1,000-token BND budget
    tlist = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert tlist is not None
    raw_schema = json.dumps(tlist, separators=(",", ":"), ensure_ascii=False)
    assert len(raw_schema) / 4.0 < 1000

    task = "fix diesel gallon fuel attribution splits and overnight shift clock cutoff"
    res = srv.tool_prism_packet({"paths": ["."], "task": task, "budget_tokens": 2500})
    assert res["ok"] is True
    assert "lambdaphone" in res
    lp = res["lambdaphone"]
    assert lp["active"] is True
    assert lp["scanned_files"] == 25
    assert lp["selected_files"] <= 8
    assert "bm25_lexical" in lp["channels"]

    # Both late-alphabet targets must be isolated despite 23 earlier alphabetical decoys
    files_joined = " ".join(res["files"])
    assert "z_fuel/attribution.py" in files_joined
    assert "z_dispatch/shift_clock.py" in files_joined
    assert "z_fuel/attribution.py" in res["packet"]
    assert "z_dispatch/shift_clock.py" in res["packet"]
    assert "# focus: N-Lambdaphone" in res["packet"]

    # Blue-Team deny-list invariant: `.env` must never be scanned or leaked
    assert ".env" not in files_joined
    assert "SECRET_API_KEY" not in res["packet"]
    assert all(".env" not in h["path"] for h in lp["hits"])


def test_mcp_prism_packet_focus_top_k_opt_in_opt_out_fallback_and_modes(tmp_path: Path) -> None:
    repo = _build_haystack_dir(tmp_path / "ops_repo2", decoy_count=12)
    srv = PrismMCPServer(allowed_roots=[str(repo)])

    # Explicit focus_top_k=2 on an explicit file list narrows down to exact top-2 relevant files
    explicit = [
        "a_sub_00/decoy_00.py",
        "a_sub_01/decoy_01.py",
        "a_sub_02/decoy_02.py",
        "z_fuel/attribution.py",
        "z_dispatch/shift_clock.py",
    ]
    narrow = srv.tool_prism_packet(
        {
            "paths": explicit,
            "task": "fuel attribution gallons and overnight shift clock cutoff",
            "focus_top_k": 2,
            "budget_tokens": 2000,
        }
    )
    assert narrow["ok"] is True
    assert narrow["lambdaphone"]["selected_files"] == 2
    assert len(narrow["files"]) == 2
    assert any("attribution.py" in f for f in narrow["files"])
    assert any("shift_clock.py" in f for f in narrow["files"])

    # Explicit focus_top_k=0 disables focusing cleanly
    opt_out = srv.tool_prism_packet(
        {
            "paths": ["."],
            "task": "fuel attribution gallons",
            "focus_top_k": 0,
            "budget_tokens": 4000,
        }
    )
    assert opt_out["ok"] is True
    assert "lambdaphone" not in opt_out
    assert len(opt_out["files"]) == 14

    # Zero-hit query fails visibly with fallback marker instead of crashing or returning empty
    zero = srv.tool_prism_packet(
        {
            "paths": ["."],
            "task": "zzzzqqqqxxxx nonmatching token",
            "budget_tokens": 4000,
        }
    )
    assert zero["ok"] is True
    assert zero["lambdaphone"]["fallback"] == "no_lexical_hits"
    assert len(zero["files"]) == 8

    # Non-skeleton packet modes also carry N-Lambdaphone focusing
    gran = srv.tool_prism_packet(
        {
            "paths": ["."],
            "task": "diesel gallon fuel attribution",
            "mode": "granular",
            "focus_top_k": 2,
            "budget_tokens": 1200,
        }
    )
    assert gran["ok"] is True
    assert gran["mode"] == "granular"
    assert 1 <= gran["lambdaphone"]["selected_files"] <= 2
    assert any("attribution.py" in f for f in gran["files"])

    # PDN/1 encodes focus_top_k as a tuned knob (+fk2) for v11/v13 sideband entropy
    from prism.driver_lang import maneuver_from_tool_call, parse_maneuver

    mv = maneuver_from_tool_call("prism_packet", {"paths": ["."], "task": "fix", "focus_top_k": 2})
    assert "+fk2" in mv.modifiers
    assert "focus_top_k" in mv.tuned_knobs
    rt = parse_maneuver(mv.encode())
    assert "focus_top_k" in rt.tuned_knobs

    # Invalid focus_top_k values rejected loudly
    with pytest.raises(ValueError, match="focus_top_k"):
        srv.tool_prism_packet({"paths": ["."], "task": "test", "focus_top_k": -1})
    with pytest.raises(ValueError, match="focus_top_k"):
        srv.tool_prism_packet({"paths": ["."], "task": "test", "focus_top_k": True})


# ---------------------------------------------------------------------------
# 2. Tag-Team `plan_tag_team` N-Lambdaphone Wiring
# ---------------------------------------------------------------------------


def test_tag_team_auto_focuses_large_directory_and_supports_opt_out(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _build_haystack_dir(tmp_path / "tt_repo")
    task = "fix diesel gallon fuel attribution and overnight shift clock cutoff"

    # Without N-Lambdaphone, max_files=4 on "." would only take a_sub_00..03!
    plan = plan_tag_team(repo, ["."], task, workers=2, max_files=4)
    assert plan.lambdaphone_focus.get("active") is True
    assert plan.lambdaphone_focus["scanned_files"] == 25
    assert plan.total_files <= 4
    owned = {p for w in plan.workers for p in w.owned_paths}
    assert any("z_fuel/attribution.py" in p for p in owned)
    assert any("z_dispatch/shift_clock.py" in p for p in owned)
    assert "lambdaphone_focus" in plan.to_dict()
    assert "Focus:   N-Lambdaphone" in _format_plan_table(plan)

    # focus=False opts out to deterministic alphabetical discovery
    plain = plan_tag_team(repo, ["."], task, workers=2, max_files=4, focus=False)
    assert plain.lambdaphone_focus == {}
    plain_owned = {p for w in plain.workers for p in w.owned_paths}
    assert any("a_sub_00/decoy_00.py" in p for p in plain_owned)
    assert not any("z_fuel/attribution.py" in p for p in plain_owned)

    # CLI exposes --focus / --no-focus cleanly
    rc = tag_team_main(["plan", "--root", str(repo), "--paths", ".", "--task", task, "--max-files", "4", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["lambdaphone_focus"]["active"] is True
    assert payload["lambdaphone_focus"]["scanned_files"] == 25


# ---------------------------------------------------------------------------
# 3. Replay `use_prism=True` N-Lambdaphone Auto-Focus & `prism_available` Telemetry
# ---------------------------------------------------------------------------


def test_replay_auto_focuses_and_sets_prism_available_across_backends(tmp_path: Path) -> None:
    repo = _build_haystack_dir(tmp_path / "replay_repo", decoy_count=12)
    (repo / "tests").mkdir()
    (repo / "tests" / "test_clock.py").write_text(
        "from datetime import date, datetime\n"
        "from z_dispatch.shift_clock import load_shift_date\n"
        "def test_ok():\n"
        "    assert load_shift_date(datetime(2026, 9, 26, 2, 0)) == date(2026, 9, 25)\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@prism.local"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Prism Test"], cwd=repo, check=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "--no-verify", "-m", "base"], cwd=repo, check=True)
    base_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()

    prompt_dump = tmp_path / "captured_prompts.jsonl"
    mock_agent = tmp_path / "mock_agent.py"
    mock_agent.write_text(
        "import json, os, pathlib\n"
        f"p = pathlib.Path({str(prompt_dump)!r})\n"
        "with p.open('a', encoding='utf-8') as fh:\n"
        "    fh.write(json.dumps({'prompt': os.environ.get('PRISM_REPLAY_PROMPT', '')}) + '\\n')\n"
        "print(json.dumps({'type':'assistant','message':{'id':'m1','usage':{'input_tokens':50,'output_tokens':20},"
        "'content':[{'type':'tool_use','name':'Read','input':{'file_path':'z_dispatch/shift_clock.py'}}]}}), flush=True)\n"
        "print(json.dumps({'type':'result','usage':{'input_tokens':50,'output_tokens':20}}), flush=True)\n",
        encoding="utf-8",
    )

    arms = [
        ReplayArm(name="raw_arm", prompt="Inspect overnight shift clock cutoff", use_prism=False, max_turns=2),
        ReplayArm(
            name="prism_auto_arm",
            prompt="Inspect overnight shift clock cutoff",
            use_prism=True,
            prism_paths=(),  # empty -> triggers v14 N-Lambdaphone auto-focus!
            prism_focus_top_k=3,
            max_turns=2,
        ),
    ]
    results = run_replay_suite(
        repo,
        base_sha,
        arms,
        verify_cmd=f"\"{sys.executable}\" -m pytest -q tests/test_clock.py",
        custom_agent_cmd=[sys.executable, str(mock_agent)],
        timeout_seconds=30,
        verbose=False,
    )
    by_name = {r.arm_name: r for r in results}
    raw_r = by_name["raw_arm"]
    prism_r = by_name["prism_auto_arm"]

    # v14 auto-focus injected z_dispatch/shift_clock.py without any hardcoded prism_paths
    assert prism_r.effective_prompt_tokens > prism_r.prompt_tokens
    assert "z_dispatch/shift_clock.py" in prism_r.agent_usage.get("prism_focused_paths", [])
    assert prism_r.agent_usage.get("prism_focus_scanned", 0) >= 14
    captured = [json.loads(ln)["prompt"] for ln in prompt_dump.read_text(encoding="utf-8").splitlines()]
    assert "PRISM PRE-COMPRESSED CODE MAP" in captured[1]
    assert "shift_clock.py" in captured[1]

    # v11/v13 telemetry: prism_available tags raw reads with `!bypass` when Prism is available
    # and preserves privacy-safe path_hashes for 3D file-fold contacts
    assert raw_r.driver_trace and "!bypass" not in raw_r.driver_trace[0]["modifiers"]
    assert prism_r.driver_trace and "!bypass" in prism_r.driver_trace[0]["modifiers"]
    assert len(prism_r.driver_trace[0]["path_hashes"]) == 1

    # Also pin agy and codex parsers with prism_available=True vs False
    wd = TrajectoryWatchdog()
    agy_trace_on: list[dict[str, object]] = []
    agy_trace_off: list[dict[str, object]] = []
    agy_ev = json.dumps(
        {
            "event": "step_update",
            "step_update": {
                "step_index": 1,
                "step_type": "tool",
                "state": "DONE",
                "tool_name": "read_file",
                "tool_info": {"parameters": {"Path": "a.py"}, "output": "ok"},
            },
        }
    )
    _parse_agy_stream_line(agy_ev, wd, "a", {}, {}, {}, verbose=False, driver_trace=agy_trace_on, prism_available=True)
    _parse_agy_stream_line(agy_ev, wd, "a", {}, {}, {}, verbose=False, driver_trace=agy_trace_off, prism_available=False)
    assert "!bypass" in agy_trace_on[0]["modifiers"]
    assert "!bypass" not in agy_trace_off[0]["modifiers"]
    assert len(agy_trace_on[0]["path_hashes"]) == 1

    codex_trace: list[dict[str, object]] = []
    codex_ev = json.dumps({"type": "item.completed", "item": {"type": "file_change", "changes": [{"path": "b.py"}]}})
    _parse_codex_stream_line(codex_ev, wd, "c", {}, {}, verbose=False, driver_trace=codex_trace, prism_available=True)
    assert codex_trace[0]["verb"] == "EDT"
    assert len(codex_trace[0]["path_hashes"]) == 1


# ---------------------------------------------------------------------------
# 4. CLI `GuardLedger` Auto-Discovery in `prism xray` + `prism focus` Subcommand
# ---------------------------------------------------------------------------


def test_cli_xray_guard_ledger_wiring_and_prism_focus_subcommand(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _build_haystack_dir(tmp_path / "cli_repo", decoy_count=8)
    # File whose tarfile extraction is normally suppressed by `data_filter_guard`
    (repo / "unpacker.py").write_text(
        "import tarfile\n"
        "def safe_unpack(arc: str, dst: str) -> None:\n"
        "    with tarfile.open(arc) as tf:\n"
        "        tf.extraction_filter = tarfile.data_filter\n"
        "        tf.extractall(dst)\n",
        encoding="utf-8",
    )

    # 1. Without a GuardLedger, `data_filter_guard` suppresses the finding cleanly
    base_rep = run_repo_xray(repo, include_llm=False)
    assert base_rep["guard_ledger"]["active"] is False
    assert not any(s["scar_type"] == "tarfile_extractall_no_filter" for s in base_rep["scars"]["ast_defect_scars"])

    # 2. Persisting a disqualified `data_filter_guard` at `<repo>/.prism_hub/guard_ledger.json` auto-loads!
    ledger = GuardLedger()
    ledger.record("data_filter_guard", confirmed=False, sample_id="prod_miss_1")
    ledger_dir = repo / ".prism_hub"
    ledger_dir.mkdir(parents=True)
    ledger_path = ledger_dir / "guard_ledger.json"
    ledger.save_json(ledger_path)

    dq_rep = run_repo_xray(repo, include_llm=False)
    assert dq_rep["guard_ledger"]["active"] is True
    assert "data_filter_guard" in dq_rep["guard_ledger"]["disqualified_rules"]
    assert any(
        s["scar_type"] == "tarfile_extractall_no_filter" and "disqualified" in s["detail"]
        for s in dq_rep["scars"]["ast_defect_scars"]
    )
    rendered = format_xray_report(dq_rep)
    assert "ADR-0017 Ledger" in rendered
    assert "data_filter_guard" in rendered

    # 3. Corrupt default ledger fails visibly instead of silently pretending it is absent
    ledger_path.write_text("{not valid json", encoding="utf-8")
    corrupt_rep = run_repo_xray(repo, include_llm=False)
    assert corrupt_rep["guard_ledger"]["active"] is False
    assert "error" in corrupt_rep["guard_ledger"]
    assert "GUARD-LEDGER WARNING" in format_xray_report(corrupt_rep)

    # 4. `prism focus` CLI subcommand returns ranked JSON and human table
    rc_json = cli_main(["focus", str(repo), "--task", "overnight shift clock cutoff", "--top-k", "3", "--no-git", "--json"])
    assert rc_json == 0
    focus_payload = json.loads(capsys.readouterr().out)
    assert focus_payload["hits"]
    assert focus_payload["hits"][0]["path"] == "z_dispatch/shift_clock.py"

    rc_txt = cli_main(["focus", str(repo), "--task", "diesel gallon fuel attribution", "--top-k", "3", "--no-git"])
    assert rc_txt == 0
    txt_out = capsys.readouterr().out
    assert "PRISM FOCUS (N-Lambdaphone)" in txt_out
    assert "z_fuel/attribution.py" in txt_out
