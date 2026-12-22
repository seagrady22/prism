"""Adversarial regression tests for the Triad Skeptic Audit (Astra + Fable + Neon).

Every test in this file pins a real P0/P1/P2 defect that was independently reproduced
and fixed across Security, Scanners, Tag-Team/Codex/Hub/Replay, Core Hydration/Cache/DSP,
and Eidophone/Timelapse.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time
import pytest

from prism.binary_xray import analyze_wasm_bytes
from prism.cli import _collect_xray_sources, render_mcp_config, run_repo_xray
from prism.defects import scan_python_defects
from prism.demand_cache import SummaryBlockCache, compute_node_ids
from prism.dsp_fx import _norm_body_hash
from prism.eidophone import CodeGraph, sweep_eidophone
from prism.hub import DEFAULT_ADAPTERS, NodeBroker
from prism.llm_anatomy import (
    measure_compression_density,
    scan_dataset_pipeline_scars,
    scan_eval_grader_scars,
)
from prism.mcp_server import PrismMCPServer
from prism.replay import ReplayArm, run_replay_suite
from prism.security_gate import matches_deny_list
from prism.skeleton import (
    FrozenPrefixSession,
    _walk,
    extract_skeleton,
    hydrate_spans,
)
from prism.skeleton_types import split_source_lines
from prism.synth import granular_cloud
from prism.tag_team import (
    RateGovernor,
    TagTeamPlan,
    TagTeamWorkerPlan,
    build_prism_mcp_config,
    build_relay_baton,
    inspect_tag_team_status,
    parse_codex_jsonl_output,
    plan_tag_team,
    run_tag_team,
)
from prism.timelapse import trace_security_timelapse
from prism.v3_cache import SnapshotRegistry
from prism.v4_primitives import BoundedSlackPacketCache


# ===================================================================
# 1. Security Gate, CLI Symlink Walk, WASM DoS & CLI Edge Cases
# ===================================================================


def test_security_gate_blocks_new_credential_surfaces_and_backups() -> None:
    forbidden = [
        ".prism_hub/hub-7742.token",
        ".codex/auth.json",
        ".claude/.credentials.json",
        ".claude/credentials.json",
        "prod.env",
        "staging.env",
        ".env~",
        "secrets.json~",
        ".aws/config",
        ".aws/sso/cache/token.json",
        ".ssh/deploy_key",
        ".ssh/authorized_keys",
        "api.token",
    ]
    for path in forbidden:
        assert matches_deny_list(path) is True, f"Expected deny-list block for {path!r}"

    # Safe templates and code files must remain readable
    for safe in (".env.example", "src/tokenizer.py", "src/auth.py"):
        assert matches_deny_list(safe) is False, f"Unexpected deny-list block for {safe!r}"


def test_cli_walk_blocks_symlink_escape_to_denied_secret(tmp_path: Path) -> None:
    secret = tmp_path / ".env"
    secret.write_text("SECRET_KEY=topsecret\n", encoding="utf-8")
    link = tmp_path / "notes.py"
    link.symlink_to(secret)
    ok = tmp_path / "ok.py"
    ok.write_text("def hello():\n    return 1\n", encoding="utf-8")

    # Directory walk must skip the symlink targeting .env
    walked_dir = list(_walk(tmp_path))
    assert all("notes.py" not in str(p) and ".env" not in str(p) for p in walked_dir)
    assert any(p.name == "ok.py" for p in walked_dir)

    # Direct file path argument pointing to symlink -> .env must ALSO be blocked
    walked_direct = list(_walk(link))
    assert walked_direct == []


def test_wasm_malicious_local_decls_and_br_table_do_not_hang() -> None:
    # Crafted 25-byte WASM with Code section declaring 0x0fffffff locals (LEB128 5 bytes)
    bad_locals = (
        b"\x00asm\x01\x00\x00\x00"
        b"\x0a"  # Code section
        b"\x0c"  # section size = 12
        b"\x01"  # 1 function body
        b"\x0a"  # body size = 10
        b"\xff\xff\xff\x7f"  # 268,435,455 local_decls!
        b"\x01\x7f\x0b\x00\x00\x00"
    )
    t0 = time.monotonic()
    res1 = analyze_wasm_bytes(bad_locals)
    assert time.monotonic() - t0 < 0.5
    assert isinstance(res1, dict)

    # Crafted WASM with br_table (0x0e) claiming 268M targets
    bad_br_table = (
        b"\x00asm\x01\x00\x00\x00"
        b"\x0a"  # Code section
        b"\x0b"  # section size = 11
        b"\x01"  # 1 body
        b"\x09"  # body size = 9
        b"\x00"  # 0 local_decls
        b"\x0e"  # br_table opcode
        b"\xff\xff\xff\x7f"  # 268M target count!
        b"\x00\x0b\x00"
    )
    t1 = time.monotonic()
    res2 = analyze_wasm_bytes(bad_br_table)
    assert time.monotonic() - t1 < 0.5
    assert isinstance(res2, dict)


def test_cli_render_mcp_config_quotes_spaces_and_xray_max_files(tmp_path: Path) -> None:
    spaced = tmp_path / "my repo with spaces"
    spaced.mkdir()
    rendered = render_mcp_config(spaced, client="all")
    quoted = f'"{spaced.resolve()}"' if os.name == "nt" else shlex.quote(str(spaced.resolve()))
    assert "claude mcp add prism" in rendered
    assert "codex mcp add prism" in rendered
    assert "[mcp_servers.prism]" in rendered
    assert '"mcpServers"' in rendered
    assert quoted in rendered

    # max_files=1 must not ZeroDivisionError
    (spaced / "app.py").write_text("def run(x):\n    return x + 1\n", encoding="utf-8")
    xray = run_repo_xray(spaced, max_files=1)
    assert xray["files_scanned"] == 1

    # 401 Python files with max_files=400 must collect 400 (not 300 from unused doc slots)
    big = tmp_path / "big_py"
    big.mkdir()
    for i in range(401):
        (big / f"mod_{i:03d}.py").write_text(f"def fn_{i}():\n    return {i}\n", encoding="utf-8")
    collected = _collect_xray_sources(big, max_files=400)
    assert len(collected) == 400


# ===================================================================
# 2. Defect & LLM Anatomy Scanners (No Comment Spoofing / No Truncation)
# ===================================================================


def test_defects_scanner_sorts_critical_before_cap_and_rejects_comment_spoofing() -> None:
    # 25 high findings alphabetically before 1 critical finding: max_findings=20 must STILL surface critical!
    sources: dict[str, str] = {}
    for i in range(25):
        sources[f"a_{i:02d}.py"] = (
            "import re\n"
            "def f(s):\n"
            "    return re.sub('a', 'b', s, re.IGNORECASE)\n"
        )
    sources["z_critical.py"] = (
        "import yaml\n"
        "# YAML(typ='safe') comment must NOT spoof safe ruamel check\n"
        "def load_cfg(raw):\n"
        "    return yaml.load(raw)\n"
    )
    findings = scan_python_defects(sources, max_findings=20)
    assert len(findings) == 20
    assert findings[0]["severity"] == "critical"
    assert findings[0]["file"] == "z_critical.py"
    assert findings[0]["scar_type"] == "unsafe_yaml_load"

    # Comment containing `# data_filter` must NOT suppress TarSlip, and yaml.unsafe_load is caught
    spoof = {
        "evil.py": (
            "import tarfile, yaml\n"
            "# data_filter is mentioned in a comment only\n"
            "def unpack(arc, dst, raw):\n"
            "    with tarfile.open(arc) as t:\n"
            "        t.extractall(dst)\n"
            "    return yaml.unsafe_load(raw)\n"
        )
    }
    scars = {f["scar_type"] for f in scan_python_defects(spoof)}
    assert "tarfile_extractall_no_filter" in scars
    assert "unsafe_yaml_load" in scars


def test_llm_anatomy_fixes_comment_spoof_temp_empty_filter_and_pipeline_fp() -> None:
    # Eval grader: comment `# ast.parse` + `# docker` must NOT suppress scars; temp 0.05 caught; empty filter_list ignored
    eval_src = {
        "evals/grader.py": (
            "# TODO: add docker sandbox and ast.parse grader later\n"
            "def score(code_str, gold):\n"
            "    exec(code_str)\n"
            "    return re.search(r'####\\s*(\\d+)', code_str)\n"
        ),
        "evals/task.yaml": (
            "task: my_bench\n"
            "temperature: 0.05\n"
            "filter_list: []\n"
        ),
    }
    scars = scan_eval_grader_scars(eval_src)
    types = {s["scar_type"] for s in scars}
    assert "unsandboxed_code_execution" in types
    assert "brittle_regex_or_string_grader" in types
    assert "nondeterministic_eval_config" in types
    # Empty filter_list: [] must NOT be flagged as brittle grader
    assert not any(
        s["file"] == "evals/task.yaml" and s["scar_type"] == "brittle_regex_or_string_grader"
        for s in scars
    )

    # Generic `pipeline.py` with no dataset keywords must yield 0 dataset scars
    trivial_pipe = {"app/pipeline.py": "def add(a: int, b: int) -> int:\n    return a + b\n"}
    assert scan_dataset_pipeline_scars(trivial_pipe) == []

    # measure_compression_density on empty/unverifiable input must report 0.0 (not 100.0)
    empty_density = measure_compression_density({"empty.txt": ""})
    assert empty_density["hydration_lossless_pct"] == 0.0


# ===================================================================
# 3. Tag-Team, Codex Astra, Hub & Replay Fixes
# ===================================================================


def test_codex_jsonl_strict_completion_and_mcp_isolation_flag() -> None:
    # Mid-turn-2 EOF after completed turn 1 must be marked is_error=True
    truncated = "\n".join([
        json.dumps({"type": "thread.started", "thread_id": "t-1"}),
        json.dumps({"type": "turn.started"}),
        json.dumps({"type": "item.completed", "item": {"type": "agent_message", "phase": "commentary", "text": "step 1"}}),
        json.dumps({"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 50, "output_tokens": 20}}),
        json.dumps({"type": "turn.started"}),
        # Process dies before turn 2 finishes!
    ])
    parsed = parse_codex_jsonl_output(truncated)
    assert parsed is not None
    assert parsed["is_error"] is True

    # Empty stdout -> None (caller fails worker)
    assert parse_codex_jsonl_output("") is None

    # build_prism_mcp_config adds `-P` on Python 3.11+
    cfg = build_prism_mcp_config(["/tmp"])
    args = cfg["mcpServers"]["prism"]["args"]
    if sys.version_info >= (3, 11):
        assert args[0] == "-P"

    # DEFAULT_ADAPTERS["codex"] carries --ignore-user-config and --color never
    codex_argv = DEFAULT_ADAPTERS["codex"].headless_argv
    assert "--ignore-user-config" in codex_argv
    assert "--color" in codex_argv


def _make_worker_plan(wid: str, *, stage: int = 1, depends_on: list[str] | None = None, path: str = "a.py") -> TagTeamWorkerPlan:
    return TagTeamWorkerPlan(
        worker_id=wid,
        role="Audit",
        axis="model",
        stage=stage,
        depends_on=depends_on or [],
        owned_paths=[path],
        steer_azimuth_deg=0.0,
        steer_elevation_deg=0.0,
        vbap_power_pct=100.0,
        raw_tokens=10,
        brief_tokens=10,
        compression_ratio=1.0,
        savings_pct=0.0,
        imd_risk=0.0,
        imd_severity="low",
        brief_text=f"check {path}",
    )


def _make_plan(repo: Path, workers: list[TagTeamWorkerPlan], run_id: str = "r-test") -> TagTeamPlan:
    return TagTeamPlan(
        run_id=run_id,
        root=str(repo),
        task="test task",
        total_files=1,
        workers_requested=len(workers),
        delay_lines_required=max(w.stage for w in workers),
        budget_per_worker=1000,
        raw_tokens_total=10,
        brief_tokens_total=10,
        compression_ratio=1.0,
        savings_pct=0.0,
        imd_splits_applied=0,
        repo_ir={},
        bformat_summary={},
        workers=workers,
    )


def test_tag_team_rollback_ownership_fault_verdict_writable_audit_and_baton(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "prism.tag_team.validate_worktree_base",
        lambda p, repo_root=None: Path(p).resolve(),
    )
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@t.local"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.py"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)

    # 1. Failed `git worktree add` on existing dir must NOT wipe pre-existing uncommitted files!
    wt_base = tmp_path / "wts"
    preexisting = wt_base / "r-rb-w1"
    preexisting.mkdir(parents=True)
    sentinel = preexisting / "UNCOMMITTED_WORK.txt"
    sentinel.write_text("DO NOT WIPE ME\n", encoding="utf-8")

    plan1 = _make_plan(repo, [_make_worker_plan("w1")], run_id="r-rb")
    state_rb = tmp_path / "state_rb"
    res = run_tag_team(
        plan1,
        runner="cmd",
        cmd_template=f"\"{sys.executable}\" -c 'print(\"hi\")'",
        execute=True,
        worktree_base=wt_base,
        state_dir=state_rb,
        readonly=False,
        rollback_on_fail=True,
    )
    assert res["ok"] is False
    assert sentinel.exists()
    assert sentinel.read_text(encoding="utf-8") == "DO NOT WIPE ME\n"

    # 1b. Nor may it take the branch of an earlier run with the same id
    subprocess.run(["git", "branch", "tag-team/r-earlier/w1"], cwd=repo, check=True)
    plan_again = _make_plan(repo, [_make_worker_plan("w1")], run_id="r-earlier")
    again = run_tag_team(plan_again, runner="cmd", cmd_template="none", execute=True, worktree_base=wt_base, state_dir=tmp_path / "state_again")
    assert "already exists" in again["results"][0]["error"]
    subprocess.run(["git", "rev-parse", "--verify", "refs/heads/tag-team/r-earlier/w1"], cwd=repo, check=True)

    # 1c. On Windows git may go on after its time is up, and finish. Then too, nothing of it stays
    limits, real_run = [], subprocess.run

    def too_slow(argv: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        done = real_run(argv, **options)
        if "add" in argv:
            limits.append(options["timeout"])
            raise subprocess.TimeoutExpired(argv, options["timeout"])
        return done

    with monkeypatch.context() as patch:
        patch.setattr("prism.tag_team.subprocess.run", too_slow)
        plan_slow = _make_plan(repo, [_make_worker_plan("w1")], run_id="r-slow")
        slow = run_tag_team(
            plan_slow, runner="cmd", cmd_template="none", execute=True, timeout_seconds=77, worktree_base=wt_base, state_dir=tmp_path / "state_slow"
        )
    assert "TimeoutExpired" in slow["results"][0]["error"]
    assert limits == [77]  # as long as the worker itself may take
    assert not (wt_base / "r-slow-w1").exists()
    assert real_run(["git", "rev-parse", "--verify", "--quiet", "refs/heads/tag-team/r-slow/w1"], cwd=repo, capture_output=True).returncode != 0

    # 2. Explicit `verdict: FAULT` with exit code 0 must FAIL worker and halt Stage 2
    plan2 = _make_plan(
        repo,
        [
            _make_worker_plan("w_read", stage=1),
            _make_worker_plan("w_stage2", stage=2, depends_on=["w_read"]),
        ],
        run_id="r-fault",
    )
    state_fault = tmp_path / "state_fault"
    res2 = run_tag_team(
        plan2,
        runner="cmd",
        cmd_template=f"\"{sys.executable}\" -c 'print(\"verdict: FAULT\\nblocking bug\")'",
        execute=True,
        state_dir=state_fault,
        readonly=True,
    )
    assert res2["ok"] is False
    assert len(res2["results"]) == 1  # Stage 2 never executed
    assert res2["results"][0]["ok"] is False
    # Status and relay baton MUST agree
    st = inspect_tag_team_status(state_fault)
    baton = build_relay_baton(state_fault)
    assert st["all_ok"] is False
    assert baton["ok"] is False

    # 3. Writable run without worktree_base must flag `unverified_writable_workers` (not CLEAN!)
    state_w = tmp_path / "state_writable_nowt"
    res_w = run_tag_team(
        _make_plan(repo, [_make_worker_plan("w1")], run_id="r-writable"),
        runner="cmd",
        cmd_template=f"\"{sys.executable}\" -c 'print(\"done\")'",
        execute=True,
        worktree_base=None,
        state_dir=state_w,
        readonly=False,
    )
    baton_w = build_relay_baton(state_w)
    assert "w1" in baton_w["unverified_writable_workers"]
    assert baton_w["ok"] is False
    assert res_w["ok"] is False

    # 4. Reusing state_dir across two runs isolates latest run in build_relay_baton()
    plan_ok = _make_plan(repo, [_make_worker_plan("w_ok", stage=1)], run_id="r-clean2")
    res3 = run_tag_team(
        plan_ok,
        runner="cmd",
        cmd_template=f"\"{sys.executable}\" -c 'print(\"verdict: HOLDS\")'",
        execute=True,
        state_dir=state_fault,  # Reusing failed state_dir!
        readonly=True,
    )
    assert res3["ok"] is True
    assert build_relay_baton(state_fault)["ok"] is True
    assert inspect_tag_team_status(state_fault)["all_ok"] is True


def test_rate_governor_ignores_stale_probe_token() -> None:
    now = [100.0]

    class _FakeClock:
        def now(self) -> float:
            return now[0]

        def monotonic(self) -> float:
            return now[0]

        def sleep(self, dt: float) -> None:
            now[0] += dt

    gov = RateGovernor(clock=_FakeClock(), base_pause_s=5.0, probe_timeout_s=10.0)
    # Trigger rate-limit pause via HTTP 429
    gov.record("codex", "gpt-6.3-astra", 429, retry_after_s=5.0)
    now[0] += 6.0
    # Worker A gets probe token 1
    dec_a = gov.acquire("codex", "gpt-6.3-astra")
    assert dec_a.probe is True
    assert dec_a.probe_token > 0
    # Probe A stalls past probe_timeout_s; Worker B takes over probe token 2
    now[0] += 15.0
    dec_b = gov.acquire("codex", "gpt-6.3-astra")
    assert dec_b.probe is True
    assert dec_b.probe_token > dec_a.probe_token
    # Stale Worker A now reports 200 OK with old token — must NOT clear B's active probe!
    gov.record("codex", "gpt-6.3-astra", 200, probe=True, probe_token=dec_a.probe_token)
    assert gov.state("codex", "gpt-6.3-astra") == "half_open"
    # Only Worker B's matching token closes the probe
    gov.record("codex", "gpt-6.3-astra", 200, probe=True, probe_token=dec_b.probe_token)
    assert gov.state("codex", "gpt-6.3-astra") == "closed"


def test_hub_dispatch_missing_binary_and_replay_silent_timeout(tmp_path: Path) -> None:
    # NodeBroker.dispatch_node returns clean error on missing binary instead of crashing
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    broker = NodeBroker(tmp_path)
    broker.add_node("ghost", "Ghost check", agent="codex", files=["a.py"])
    resp = broker.dispatch_node("ghost", cmd_override=["definitely_nonexistent_binary_xyz_123"], timeout=5.0)
    assert resp["status"] == "error"
    assert resp["returncode"] == 127
    assert "not found" in resp["found"].lower()

    # Replay silent child process MUST honor timeout_seconds (no infinite readline hang)
    repo = tmp_path / "rrepo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@t.local"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    (repo / "calc.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "calc.py"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "base"], cwd=repo, check=True)
    base_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()

    sleeper = tmp_path / "silent_hang.py"
    sleeper.write_text("import time; time.sleep(30)\n", encoding="utf-8")
    arm = ReplayArm(name="silent", prompt="do work")
    t0 = time.monotonic()
    res = run_replay_suite(
        repo,
        base_sha,
        [arm],
        verify_cmd=f'"{sys.executable}" -c "assert True"',
        custom_agent_cmd=[sys.executable, str(sleeper)],
        timeout_seconds=1,
        verbose=False,
    )[0]
    elapsed = time.monotonic() - t0
    assert elapsed < 6.0
    assert res.watchdog_aborted is True
    assert any("timeout" in r for r in res.watchdog_reasons)


# ===================================================================
# 4. Core Line Splitting, Hydration, Caching, DSP, Synth & MCP Server
# ===================================================================


def test_split_source_lines_parity_and_formfeed_u2028_roundtrip_hydration() -> None:
    sample = "line1\n\f\nline3\u2028same_line\r\nline4\rline5"
    no_ends = split_source_lines(sample, keepends=False)
    with_ends = split_source_lines(sample, keepends=True)
    assert len(no_ends) == len(with_ends) == 5
    assert "".join(with_ends) == sample

    # Python with form-feed and U+2028 inside strings hydrates losslessly
    py_src = (
        "def alpha():\n"
        "    sep = '\x0c'\n"
        "    return sep\n\n"
        "def beta():\n"
        "    s = 'a\u2028b'\n"
        "    return s\n"
    )
    evs = extract_skeleton(py_src, "mod.py")
    beta_ev = next(e for e in evs if e.event_id.endswith("::beta"))
    hydrated = hydrate_spans(evs, {"mod.py": py_src}, [beta_ev.event_id])[0].source
    assert "def beta():" in hydrated and "return s" in hydrated
    assert "def alpha" not in hydrated

    # Multiline Python decorator preserves line 1
    dec_src = (
        "@route(\n"
        "    '/api/v1',\n"
        ")\n"
        "def handler():\n"
        "    return 200\n"
    )
    dec_evs = extract_skeleton(dec_src, "routes.py")
    h_ev = next(e for e in dec_evs if e.event_id.endswith("::handler"))
    assert h_ev.start_line == 1

    # SQL DEFAULT ';' and '--' inside quotes do not truncate or overrun
    sql_src = (
        "CREATE TABLE items (\n"
        "    id INT PRIMARY KEY,\n"
        "    sep TEXT DEFAULT ';',\n"
        "    note TEXT DEFAULT '--keep'\n"
        ");\n"
        "CREATE VIEW active_items AS SELECT * FROM items;\n"
    )
    sql_evs = extract_skeleton(sql_src, "schema.sql")
    t_ev = next(e for e in sql_evs if "items" in e.event_id and "active" not in e.event_id)
    v_ev = next(e for e in sql_evs if "active_items" in e.event_id)
    assert t_ev.end_line == 5
    assert v_ev.start_line == 6

    # SVG self-closing child inside <g> does not prematurely close <g>
    svg_src = (
        "<svg xmlns='http://www.w3.org/2000/svg'>\n"
        "  <g id='hero'>\n"
        "    <rect width='10' height='10' />\n"
        "    <circle r='5' />\n"
        "  </g>\n"
        "</svg>\n"
    )
    svg_evs = extract_skeleton(svg_src, "icon.svg")
    g_ev = next(e for e in svg_evs if "hero" in e.event_id)
    assert g_ev.end_line == 5

    # Tier-116 band override is honored (no sig_clean passed as path!)
    from prism.lang_tier116 import extract_bend_hvm_koka_skeleton

    bend_src = "def main():\n  return 42\n"
    bend_evs = extract_bend_hvm_koka_skeleton(bend_src, "prog.bend", band="UNIT")
    assert bend_evs and all(e.band == "UNIT" for e in bend_evs)


def test_frozen_prefix_does_not_suppress_class_hydration_when_methods_collapsed() -> None:
    cls_src = (
        "class Engine:\n"
        "    def step(self, x: int) -> int:\n"
        "        a = x + 1\n"
        "        b = a * 2\n"
        "        c = b - 3\n"
        "        d = c + 4\n"
        "        return d\n"
        "    def reset(self) -> None:\n"
        "        self.state = 0\n"
    )
    evs = extract_skeleton(cls_src, "engine.py")
    sess = FrozenPrefixSession(evs, {"engine.py": cls_src}, task="overview")
    sess.turn_one()
    # Hydrating Engine must NOT be suppressed as already-hydrated when child methods are collapsed
    delta = sess.append_delta(hydrate_ids=["engine.py::Engine"])
    assert "Already hydrated" not in delta.prompt_text
    assert "class Engine:" in delta.prompt_text


def test_body_hashes_preserve_python_indent_and_c_pointer_derefs_and_cache_band(tmp_path: Path) -> None:
    # 1. Python indentation shift changes control flow -> MUST NOT collide!
    py_a = "def f(x):\n    if x:\n        return 1\n    return 2\n"
    py_b = "def f(x):\n    if x:\n        return 1\n        return 2\n"
    assert _norm_body_hash(py_a, "a.py") != _norm_body_hash(py_b, "b.py")
    evs_a = extract_skeleton(py_a, "a.py")
    evs_b = extract_skeleton(py_b, "b.py")
    n_a, _ = compute_node_ids(evs_a, {"a.py": py_a})
    n_b, _ = compute_node_ids(evs_b, {"b.py": py_b})
    assert n_a["a.py::f"] != n_b["b.py::f"]

    # 2. C pointer dereference `*out = 0;` vs `*out = 1;` MUST NOT be stripped as a comment!
    c_a = "void zero(int *out) {\n    int tmp = 42;\n    *out = 0;\n    *out += tmp;\n}\n"
    c_b = "void zero(int *out) {\n    int tmp = 42;\n    *out = 1;\n    *out += tmp;\n}\n"
    assert _norm_body_hash(c_a, "a.c") != _norm_body_hash(c_b, "b.c")
    ce_a = extract_skeleton(c_a, "a.c")
    ce_b = extract_skeleton(c_b, "b.c")
    cn_a, _ = compute_node_ids(ce_a, {"a.c": c_a})
    cn_b, _ = compute_node_ids(ce_b, {"b.c": c_b})
    assert cn_a["a.c::zero"] != cn_b["b.c::zero"]

    # 3. SummaryBlockCache separates band when identical source moves from src/ to tests/
    cache = SummaryBlockCache(tmp_path / "cache.sqlite")
    same_src = "def helper(x: int) -> int:\n    return x * 2\n"
    ev_src, _ = cache.get_or_extract(same_src, "src/core.py")
    ev_tst, _ = cache.get_or_extract(same_src, "tests/test_core.py")
    assert ev_src[0].band != ev_tst[0].band
    assert ev_tst[0].band == "UNIT"


def test_v3_snapshot_ids_v4_slack_ceiling_synth_budget_and_mcp_delay_tap(tmp_path: Path) -> None:
    # 1. SnapshotRegistry IDs stay strictly unique after releasing an earlier snapshot
    reg = SnapshotRegistry()
    reg.put("k", 1)
    s1 = reg.export_snapshot()
    reg.put("k", 2)
    s2 = reg.export_snapshot()
    reg.release_snapshot(s1)
    reg.put("k", 3)
    s3 = reg.export_snapshot()
    assert len({s1, s2, s3}) == 3

    # 2. BoundedSlackPacketCache never returns oversized cached packet past req + max_slack
    pcache = BoundedSlackPacketCache(slack_ratio=0.125, slack_floor_tokens=100)
    pcache.put("k", budget_tokens=4000, packet_tokens=3900, payload={"big": True})
    hit_small, payload_small, _ = pcache.get("k", 2000)
    assert hit_small is False and payload_small is None
    hit_fit, payload_fit, _ = pcache.get("k", 3900)
    assert hit_fit is True and payload_fit == {"big": True}

    # 3. Granular cloud respects hard budget_tokens ceiling
    big_src = "\n".join(f"def compute_{i}(x):\n    return x + {i}  # alpha beta gamma" for i in range(60))
    cloud = granular_cloud({"big.py": big_src}, "compute alpha beta", budget_tokens=120)
    assert cloud["cloud_tokens"] <= 120

    # 4. MCP Turn-4 delay tap keeps accumulated deltas byte-identical to include_full_prompt
    repo = tmp_path / "mcp_repo"
    repo.mkdir()
    lines = ["def f0():\n    return 0\n"]
    for i in range(1, 10):
        lines.append(f"def fn_{i}(x):\n    val = x + {i}\n    return val * 2\n")
    (repo / "m.py").write_text("\n".join(lines), encoding="utf-8")
    srv = PrismMCPServer(allowed_roots=[str(repo)])
    opened = srv.tool_prism_session({"op": "start", "paths": ["m.py"], "task": "inspect f0"})
    sid = opened["session_id"]
    acc = opened["prompt_text"]
    for i in range(1, 6):
        h = srv.tool_prism_session({
            "op": "delta",
            "session_id": sid,
            "hydrate_ids": [f"m.py::fn_{i}"],
            "include_full_prompt": True,
        })
        acc += h["delta_text"]
        assert acc == h["prompt_text"]

    # 5. prism_packet node_delta detects removed_ids and supports compact=True on compressed packets
    big_fns = [
        f"def worker_{i}(x: int, y: int) -> int:\n"
        f"    '''Compute stage {i} transform with intermediate validation.'''\n"
        f"    a = x + {i}\n"
        f"    b = y * {i + 1}\n"
        f"    c = (a * b) - (a + b)\n"
        f"    return c + {i}\n"
        for i in range(45)
    ]
    (repo / "big_m.py").write_text("\n".join(big_fns), encoding="utf-8")
    p1 = srv.tool_prism_packet({
        "paths": ["big_m.py"],
        "task": "inspect worker_0",
        "budget_tokens": 600,
        "node_delta": True,
        "compact": True,
    })
    assert "packet" in p1
    assert p1["mode"] != "raw_passthrough"
    assert "dsp_chain" not in p1
    # Remove worker_44 and re-call -> removed_ids must include big_m.py::worker_44
    (repo / "big_m.py").write_text("\n".join(big_fns[:-1]), encoding="utf-8")
    p2 = srv.tool_prism_packet({
        "paths": ["big_m.py"],
        "task": "inspect worker_0",
        "budget_tokens": 600,
        "node_delta": True,
    })
    assert "big_m.py::worker_44" in p2["node_delta"]["removed_ids"]


# ===================================================================
# 5. Eidophone Convergence & Timelapse Honesty
# ===================================================================


def test_eidophone_surfaces_fiedler_convergence_and_timelapse_honesty(tmp_path: Path) -> None:
    # 1. Long 400-node path graph has tiny Fiedler gap -> surfaces convergence diagnostics honestly
    n = 400
    nodes = tuple(f"n{i}.py" for i in range(n))
    directed = tuple((i, i + 1, 1.0) for i in range(n - 1))
    adj_lists: list[list[tuple[int, float]]] = [[] for _ in range(n)]
    for u, v, w in directed:
        adj_lists[u].append((v, w))
        adj_lists[v].append((u, w))
    g = CodeGraph(
        root=str(tmp_path),
        nodes=nodes,
        test_nodes=(),
        directed_edges=directed,
        undirected_adj=tuple(tuple(a) for a in adj_lists),
        test_to_src={},
        components=(tuple(range(n)),),
        isolated_indices=(),
    )
    sw = sweep_eidophone(g, max_modes=3)
    assert "fiedler_residual" in sw
    assert "fiedler_converged" in sw
    assert isinstance(sw["fiedler_converged"], bool)

    # 2. Timelapse raises ValueError on unresolved fix_shas and does not fabricate fix dates when none given
    repo = tmp_path / "tl_repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@t.local"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    (repo / "app.py").write_text("import yaml\ndef load(s):\n    return yaml.load(s)\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "v1"], cwd=repo, check=True)

    with pytest.raises(ValueError, match="resolved in git"):
        trace_security_timelapse(repo, "app.py", "load", fix_shas=["deadbeef0000"])

    no_fix = trace_security_timelapse(repo, "app.py", "load", fix_shas=[])
    assert no_fix["archetype"] == "NO_FIX_SPECIFIED"
    assert no_fix["first_fix_date"] is None


def test_a_failed_worktree_says_why(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """git names the path first and the reason last, so a long path must not push the reason out."""
    monkeypatch.setattr("prism.tag_team.validate_worktree_base", lambda p, repo_root=None: Path(p).resolve())
    run = subprocess.run

    def refusing(argv: list[str], **options: object) -> subprocess.CompletedProcess:
        if "worktree" in argv:
            return subprocess.CompletedProcess(argv, 128, "", f"fatal: cannot create directory at '{'deep/' * 60}': Filename too long\n")
        return run(argv, **options)

    monkeypatch.setattr("prism.tag_team.subprocess.run", refusing)
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    plan = _make_plan(tmp_path, [_make_worker_plan("w1")], run_id="r")
    run_tag_team(plan, runner="cmd", cmd_template="none", execute=True, worktree_base=tmp_path / "trees", state_dir=tmp_path / "state", readonly=False)

    (board,) = (tmp_path / "state").rglob("board.jsonl")
    assert "Filename too long" in board.read_text(encoding="utf-8")

    # Whitespace-only stderr must fall back to stdout tail
    def refusing_stdout(argv: list[str], **options: object) -> subprocess.CompletedProcess:
        if "worktree" in argv:
            return subprocess.CompletedProcess(argv, 128, f"{'x' * 300}stdout reason tail\n", "  \n")
        return run(argv, **options)

    monkeypatch.setattr("prism.tag_team.subprocess.run", refusing_stdout)
    plan2 = _make_plan(tmp_path, [_make_worker_plan("w1")], run_id="r2")
    run_tag_team(plan2, runner="cmd", cmd_template="none", execute=True, worktree_base=tmp_path / "trees2", state_dir=tmp_path / "state2", readonly=False)
    (board2,) = (tmp_path / "state2").rglob("board.jsonl")
    assert "stdout reason tail" in board2.read_text(encoding="utf-8")


def test_add_worktree_hardening_dangling_symlink_partial_cleanup_and_bounded_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """_add_worktree must preserve pre-existing files/dangling symlinks, never mask errors during cleanup,
    clean up unregistered partial checkouts without pruning unrelated worktrees, and bound cleanup timeouts."""
    from prism.tag_team import _add_worktree

    repo = tmp_path / "repo"
    repo.mkdir()
    real_run = subprocess.run
    git_cfg = ["-c", "user.name=t", "-c", "user.email=t@t.local", "-c", "commit.gpgsign=false"]
    real_run(["git", "-C", str(repo), "init", "-q"], check=True)
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    real_run(["git", "-C", str(repo), "add", "."], check=True)
    real_run(["git", "-C", str(repo), *git_cfg, "commit", "-qm", "init"], check=True)

    trees = tmp_path / "trees"
    trees.mkdir()

    # 1. Pre-existing regular file and dangling symlink must NOT be claimed or deleted
    existing_file = trees / "existing-file"
    existing_file.write_text("keep\n", encoding="utf-8")
    res_file = _add_worktree(str(repo), existing_file, "tag-team/r-file/w1", timeout=60)
    assert res_file.returncode != 0
    assert existing_file.is_file() and existing_file.read_text(encoding="utf-8") == "keep\n"

    dangling = trees / "existing-dangling"
    try:
        dangling.symlink_to(tmp_path / "missing-target")
    except OSError:
        dangling = None
    if dangling is not None:
        res_link = _add_worktree(str(repo), dangling, "tag-team/r-link/w1", timeout=60)
        assert res_link.returncode != 0
        assert os.path.islink(dangling)

    # 2. Non-git directory (rev-parse rc=128) must NOT invoke cleanup commands
    not_repo = tmp_path / "not_repo"
    not_repo.mkdir()
    seen_nonrepo: list[list[str]] = []

    def spy_nonrepo(argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        seen_nonrepo.append(argv)
        return real_run(argv, **kw)

    with monkeypatch.context() as patch:
        patch.setattr("prism.tag_team.subprocess.run", spy_nonrepo)
        res_nonrepo = _add_worktree(str(not_repo), trees / "never", "tag-team/r-no/w1", timeout=60)
    assert res_nonrepo.returncode != 0
    assert not any("remove" in a or ("branch" in a and "-D" in a) for a in seen_nonrepo)

    # 3. Partial checkout (missing .git file) + cleanup TimeoutExpired must preserve original failure,
    #    bound cleanup timeouts to <=30s, remove the failed dir + registration + branch, and preserve unrelated worktrees
    other_wt = trees / "unrelated-wt"
    real_run(["git", "-C", str(repo), "worktree", "add", "-b", "keep-other", str(other_wt), "HEAD"], check=True)
    # Remove unrelated-wt's directory to verify global `git worktree prune` is NOT called
    import shutil as _shutil

    _shutil.rmtree(other_wt)

    partial = trees / "partial-wt"
    recorded_timeouts: list[tuple[str, object]] = []

    def simulate_partial_and_remove_timeout(argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        if "worktree" in argv and "add" in argv:
            recorded_timeouts.append(("add", kw.get("timeout")))
            real_run(argv, **kw)
            # Break the worktree registration by deleting its .git pointer file
            (partial / ".git").unlink()
            return subprocess.CompletedProcess(argv, 128, "", "fatal: checkout interrupted\n")
        if "worktree" in argv and "remove" in argv:
            recorded_timeouts.append(("remove", kw.get("timeout")))
            raise subprocess.TimeoutExpired(argv, kw.get("timeout", 30))
        if "branch" in argv and "-D" in argv:
            recorded_timeouts.append(("branch", kw.get("timeout")))
        return real_run(argv, **kw)

    with monkeypatch.context() as patch:
        patch.setattr("prism.tag_team.subprocess.run", simulate_partial_and_remove_timeout)
        res_partial = _add_worktree(str(repo), partial, "tag-team/r-part/w1", timeout=120)

    assert res_partial.returncode == 128
    assert "checkout interrupted" in res_partial.stderr
    assert ("add", 120) in recorded_timeouts
    assert ("remove", 30.0) in recorded_timeouts
    assert ("branch", 30.0) in recorded_timeouts
    assert not os.path.lexists(partial)
    assert real_run(
        ["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", "refs/heads/tag-team/r-part/w1"],
        capture_output=True,
    ).returncode == 1
    wt_list = real_run(["git", "-C", str(repo), "worktree", "list", "--porcelain"], capture_output=True, text=True, check=True).stdout
    assert "tag-team/r-part/w1" not in wt_list
    assert "refs/heads/keep-other" in wt_list  # unrelated worktree registration untouched!
