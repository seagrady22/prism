"""Tests for Prism Driver Notation (PDN/1), SHA-256 Black-Box Audit Ledger, and Agent Fingerprints."""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import threading

import pytest

from prism.audit_ledger import (
    AUDIT_SCHEMA,
    GENESIS_HASH,
    PrismAuditLedger,
    compute_entry_hash,
    load_audit_entries,
    summarize_audit_log,
    verify_audit_chain,
)
from prism.cli import main as cli_main, render_mcp_config
from prism.driver_lang import (
    DriverManeuver,
    DriverTrip,
    brake_survival_check,
    detect_trip_idioms,
    encode_maneuver,
    encode_trip,
    explain_maneuver,
    hash_target_paths,
    maneuver_from_knob_event,
    maneuver_from_tool_call,
    normalize_tool_verb,
    parse_maneuver,
    parse_trip,
)
from prism.fingerprints import (
    build_fingerprint,
    build_fingerprints_by_model,
    classify_trip_road,
    cluster_trips_blind,
    cluster_verbs_blind,
    compare_fingerprints,
    compute_sideband_entropy,
    cosine_similarity,
    evaluate_leave_one_out,
    fold_trip_contacts,
    format_cluster_report,
    format_fingerprint_report,
    identify_driver,
    ingest_audit_ledger,
    ingest_knobs_ledger,
    ingest_path,
    ingest_replay_results,
    ingest_sources,
    ingest_tag_team_dir,
    ingest_worker_transcript,
    jensen_shannon_divergence,
    track_fingerprint_drift,
)
from prism.mcp_server import PrismMCPServer
from prism.replay import (
    _parse_agy_stream_line,
    _parse_claude_stream_line,
    _parse_codex_stream_line,
)
from prism.tag_team import (
    build_codex_argv,
    build_prism_codex_mcp_toml,
    build_prism_mcp_config,
    parse_claude_json_output,
    parse_codex_jsonl_output,
)
from prism.watchdog import TrajectoryWatchdog


# ---------------------------------------------------------------------------
# 1. PDN/1 Language Grammar & Round-Trip Tests
# ---------------------------------------------------------------------------


def test_pdn_maneuver_round_trip_all_prism_controls():
    cases = [
        ("prism_skeleton", {"paths": ["a.py", "b.py", "c.py"], "task": "fix auth", "max_tokens": 6000, "sidechain_key_ids": ["a.py::fn"], "band_gains": {"UNIT": 1.5}}, {"ok": True, "raw_tokens": 7060, "skeleton_tokens": 3752, "compression_ratio": 1.88}, "SKL[f3 +task +sc +eq b6000]->ok(7060>3752t 1.88x 12ms)"),
        ("prism_hydrate", {"path": "a.py", "event_ids": ["a.py::fn"]}, {"ok": True, "total_tokens": 420}, "HYD[f1 #evt]->ok(420t 12ms)"),
        ("prism_hydrate", {"path": "a.py", "lines": ["1-50"], "allow_large": True}, {"ok": True, "total_tokens": 3069}, "HYD[f1 #ln !large !blind]->ok(3069t 12ms)"),
        ("prism_session", {"op": "delta", "session_id": "s1", "hydrate_ids": ["a.py::fn"], "focus_cue_ids": ["a.py::bar"]}, {"ok": True, "op": "delta", "prefix_intact": True, "appended_delta_tokens": 240}, "SES[@delta #hyd #cue]->hit(240t 12ms)"),
        ("prism_spectrum", {"paths": ["a.py", "b.py"], "depth": 2, "closure": True, "audit": "xray"}, {"ok": True, "raw_tokens": 4000, "skeleton_tokens": 1000, "compression_ratio": 4.0}, "SPC[f2 @xray #d2 #cls]->ok(4000>1000t 4.0x 12ms)"),
        ("prism_packet", {"paths": ["a.py", "b.py"], "task": "diff", "mode": "mid_side", "budget_tokens": 2500, "position_independent": True}, {"ok": True, "raw_tokens": 9000, "packet_tokens": 2400, "truncated": True}, "PKT[f2 @mid_side +task +pi b2500]->trunc(9000>2400t 3.75x 12ms)"),
        ("prism_log", {"path": "build.log", "kind": "compiler", "max_tokens": 1500}, {"ok": True, "raw_tokens": 10000, "compressed_tokens": 500, "compression_ratio": 20.0}, "LOG[f1 @compiler #path b1500]->ok(10000>500t 20.0x 12ms)"),
        ("prism_binary", {"path": "lib.o", "k": 2, "top_n": 3}, {"ok": True, "zlib_ratio": 2.34}, "BIN[f1 k2 n3]->ok(2.34x 12ms)"),
    ]
    for idx, (tool, args, resp, expected) in enumerate(cases):
        prior_mapped = idx != 2  # case 2 intentionally tests !blind
        mv = maneuver_from_tool_call(tool, args, resp, elapsed_ms=12, prior_mapped=prior_mapped)
        encoded = encode_maneuver(mv)
        assert encoded == expected
        reparsed = parse_maneuver(encoded)
        assert reparsed.encode() == encoded
        assert reparsed.verb == mv.verb
        assert reparsed.outcome == mv.outcome
        assert reparsed.modifiers == mv.modifiers
        assert reparsed.raw_tokens == mv.raw_tokens
        assert reparsed.out_tokens == mv.out_tokens
        assert reparsed.elapsed_ms == 12


def test_pdn_trip_rle_round_trip_and_explain():
    mvs = (
        parse_maneuver("DSC->ok"),
        parse_maneuver("SKL[f3 +task b6000]->ok"),
        parse_maneuver("HYD[f1 #ln]->ok"),
        parse_maneuver("HYD[f1 #ln]->ok"),
        parse_maneuver("HYD[f1 #ln]->ok"),
        parse_maneuver("BIN[f1 k2 n3]->ok"),
    )
    trip = DriverTrip(
        trip_id="t1",
        model="claude-fable-5-2",
        agent="claude",
        visibility="transcript_jsonl",
        source="demo.jsonl",
        maneuvers=mvs,
    )
    trip_str = encode_trip(trip, rle=True)
    assert "HYD[f1 #ln]->ok×3" in trip_str
    parsed = parse_trip(trip_str)
    assert parsed["meta"]["model"] == "claude-fable-5-2"
    assert len(parsed["maneuvers"]) == 6
    assert [m.verb for m in parsed["maneuvers"]] == ["DSC", "SKL", "HYD", "HYD", "HYD", "BIN"]

    idioms = detect_trip_idioms(mvs)
    assert idioms["DISCOVERY_RITUAL"] == 1
    assert idioms["MAP_THEN_HYDRATE"] == 3
    assert idioms["LINE_SLICING"] == 3
    assert idioms["MULTI_FILE_BATCH"] == 1
    assert idioms["KNOB_TUNER"] >= 2

    gloss = explain_maneuver("HYD[f1 #ln !large !blind]->ok(3069t)")
    assert "prism_hydrate" in gloss
    assert "OVERRIDE allow_large" in gloss
    assert "BLIND" in gloss


def test_pdn_normalize_tool_verbs_and_invalid_syntax():
    assert normalize_tool_verb("mcp__prism__prism_skeleton") == "SKL"
    assert normalize_tool_verb("prism.prism_hydrate") == "HYD"
    assert normalize_tool_verb("read_file") == "RD"
    assert normalize_tool_verb("replace_file_content") == "EDT"
    assert normalize_tool_verb("command_execution") == "SH"
    assert normalize_tool_verb("ToolSearch") == "DSC"
    with pytest.raises(ValueError):
        parse_maneuver("not a valid pdn expression")
    with pytest.raises(ValueError):
        parse_trip("NOT_PDN[foo]")


# ---------------------------------------------------------------------------
# 2. Tamper-Evident SHA-256 Audit Ledger & MCP Server Black-Box Integration
# ---------------------------------------------------------------------------


def test_audit_ledger_hash_chain_privacy_perms_and_tamper_detection(tmp_path: Path):
    audit_path = tmp_path / "mcp_audit.jsonl"
    ledger = PrismAuditLedger(
        audit_path,
        model="claude-fable-5-2",
        agent="claude",
        session_id="sess-01",
    )
    ledger.set_client_info("claude-code", "2.1.0")

    secret_phrase = "SUPER_SECRET_PROPRIETARY_TASK_STRING_999"
    secret_path = "/Users/alice/private_customer_repo/secret_billing_file.py"
    ledger.record_tool_call(
        "prism_skeleton",
        {"paths": [secret_path], "task": secret_phrase, "max_tokens": 6000},
        {"ok": True, "raw_tokens": 5000, "skeleton_tokens": 1200, "compression_ratio": 4.17},
        elapsed_ms=9,
    )
    ledger.record_tool_call(
        "prism_hydrate",
        {"path": secret_path, "event_ids": ["secret_billing_file.py::calc"]},
        {"ok": True, "total_tokens": 310},
        elapsed_ms=4,
    )
    ledger.record_tool_call(
        "prism_log",
        {"text": "RAW_LOG_SECRET_TOKEN_XYZ_123", "kind": "compiler"},
        {"ok": False, "error": "Access denied: path escapes allowed roots."},
        is_error=True,
        error_text="SecurityError: Access denied: path escapes allowed roots.",
        elapsed_ms=1,
    )

    # Privacy-by-construction: zero raw paths, zero raw task prose, zero raw log text
    raw_blob = audit_path.read_text(encoding="utf-8")
    assert secret_phrase not in raw_blob
    assert secret_path not in raw_blob
    assert "secret_billing_file" not in raw_blob
    assert "RAW_LOG_SECRET_TOKEN_XYZ_123" not in raw_blob

    # Owner-only 0600 permissions on POSIX
    if os.name == "posix":
        mode = stat.S_IMODE(audit_path.stat().st_mode)
        assert mode == 0o600

    ver = verify_audit_chain(audit_path)
    assert ver.ok is True
    assert ver.entry_count == 3
    assert ver.valid_links == 3
    assert ver.broken_at_seq is None
    assert ver.models == ("claude-fable-5-2",)

    entries = load_audit_entries(audit_path)
    assert entries[0]["schema"] == AUDIT_SCHEMA
    assert entries[0]["prev_sha256"] == GENESIS_HASH
    assert entries[1]["prev_sha256"] == entries[0]["entry_sha256"]
    assert entries[2]["outcome"] == "deny"
    assert "!blind" not in entries[1]["modifiers"]  # preceded by SKL

    # Tamper with entry 2 outcome -> chain verification MUST fail at seq 2!
    tampered = tmp_path / "tampered.jsonl"
    lines = audit_path.read_text(encoding="utf-8").splitlines()
    obj = json.loads(lines[1])
    obj["outcome"] = "err"
    lines[1] = json.dumps(obj, sort_keys=True, separators=(",", ":"))
    tampered.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tver = verify_audit_chain(tampered)
    assert tver.ok is False
    assert tver.broken_at_seq == 2
    assert any("entry_sha256 mismatch" in e for e in tver.errors)


def test_audit_ledger_refuses_symlink_and_handles_concurrent_appends(tmp_path: Path):
    target = tmp_path / "real.jsonl"
    target.write_text("", encoding="utf-8")
    link = tmp_path / "link.jsonl"
    link.symlink_to(target)
    with pytest.raises(ValueError, match="symlink"):
        PrismAuditLedger(link)

    shared = tmp_path / "concurrent.jsonl"
    errs: list[Exception] = []

    def _worker(wid: int) -> None:
        try:
            lg = PrismAuditLedger(shared, model=f"model-{wid}", agent="test", session_id=f"s-{wid}")
            for i in range(6):
                lg.record_tool_call("prism_binary", {"path": f"a_{i}.o", "k": 4}, {"ok": True}, elapsed_ms=2)
        except Exception as exc:  # pragma: no cover
            errs.append(exc)

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errs
    ver = verify_audit_chain(shared)
    assert ver.ok is True
    assert ver.entry_count == 24
    assert ver.valid_links == 24


def test_audit_ledger_takes_turns_between_processes(tmp_path: Path):
    """Agents that share a ledger each write through a server of their own."""
    shared = tmp_path / "shared.jsonl"
    code = (
        "import sys\n"
        "from prism.audit_ledger import PrismAuditLedger\n"
        "ledger = PrismAuditLedger(sys.argv[1])\n"
        "print('ready', flush=True)\n"
        "sys.stdin.readline()\n"
        "for i in range(25):\n"
        "    ledger.record_tool_call('prism_log', {'kind': 'bash'}, {'ok': True}, elapsed_ms=1)\n"
    )
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])}
    writers: list[subprocess.Popen[str]] = []
    try:
        for _ in range(4):
            writers.append(
                subprocess.Popen(
                    [sys.executable, "-c", code, str(shared)],
                    env=env,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    text=True,
                )
            )
        assert [w.stdout.readline().strip() for w in writers] == ["ready"] * 4
        for w in writers:
            w.stdin.write("go\n")
            w.stdin.flush()
        for w in writers:
            w.communicate(timeout=60)
        assert [w.returncode for w in writers] == [0] * 4
    finally:
        for w in writers:
            if w.poll() is None:
                w.kill()
                try:
                    w.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
            for stream in (w.stdin, w.stdout):
                if stream is not None:
                    try:
                        stream.close()
                    except OSError:
                        pass
    ver = verify_audit_chain(shared)
    assert (ver.ok, ver.entry_count, ver.valid_links) == (True, 100, 100)


def test_audit_ledger_does_not_unlock_when_lock_acquisition_fails(tmp_path: Path, monkeypatch) -> None:
    import prism.audit_ledger as al

    unlocked = []
    monkeypatch.setattr(al, "_lock_file", lambda fd: (_ for _ in ()).throw(OSError("lock timed out")))
    monkeypatch.setattr(al, "_unlock_file", lambda fd: unlocked.append(fd))
    ledger = PrismAuditLedger(tmp_path / "locked.jsonl")
    with pytest.raises(OSError, match="lock timed out"):
        ledger.record_tool_call("prism_log", {"kind": "bash"}, {"ok": True}, elapsed_ms=1)
    assert unlocked == []


def test_mcp_server_records_blackbox_audit_end_to_end(tmp_path: Path):
    sample_py = tmp_path / "billing.py"
    sample_py.write_text(
        '"""Billing module."""\n\n'
        + "\n".join(f"def helper_{i}(x: int) -> int:\n    return x + {i}\n" for i in range(25)),
        encoding="utf-8",
    )
    audit_log = tmp_path / "server_audit.jsonl"
    srv = PrismMCPServer(
        allowed_roots=[str(tmp_path)],
        audit_log=audit_log,
        audit_model="gpt-6.3-astra",
        audit_agent="codex",
        audit_session="live-mcp-1",
    )

    # 1. initialize captures clientInfo
    init_resp = srv.handle_message({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2024-11-05", "clientInfo": {"name": "codex-cli", "version": "0.180"}},
    })
    assert init_resp is not None and "result" in init_resp

    # 2. Blind hydrate BEFORE any skeleton -> tagged !blind
    srv.handle_message({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": "prism_hydrate", "arguments": {"path": "billing.py", "lines": ["1-10"]}},
    })
    # 3. Skeleton -> sets mapped state
    srv.handle_message({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {"name": "prism_skeleton", "arguments": {"paths": ["billing.py"], "task": "helper_5", "max_tokens": 2000}},
    })
    # 4. Mapped hydrate by event_id -> NOT blind!
    srv.handle_message({
        "jsonrpc": "2.0",
        "id": 4,
        "method": "tools/call",
        "params": {"name": "prism_hydrate", "arguments": {"path": "billing.py", "event_ids": ["billing.py::helper_5"]}},
    })
    # 5. Security denial (.env) -> recorded as ->deny
    srv.handle_message({
        "jsonrpc": "2.0",
        "id": 5,
        "method": "tools/call",
        "params": {"name": "prism_skeleton", "arguments": {"paths": [".env"]}},
    })
    # 6. Unknown tool -> recorded as OTH->err
    srv.handle_message({
        "jsonrpc": "2.0",
        "id": 6,
        "method": "tools/call",
        "params": {"name": "prism_nonexistent", "arguments": {}},
    })

    ver = verify_audit_chain(audit_log)
    assert ver.ok is True
    assert ver.entry_count == 5
    entries = load_audit_entries(audit_log)
    assert entries[0]["driver"]["client_name"] == "codex-cli"
    assert entries[0]["driver"]["model"] == "gpt-6.3-astra"
    assert entries[0]["verb"] == "HYD" and "!blind" in entries[0]["modifiers"]
    assert entries[1]["verb"] == "SKL" and "b2000" in entries[1]["modifiers"]
    assert entries[2]["verb"] == "HYD" and "#evt" in entries[2]["modifiers"] and "!blind" not in entries[2]["modifiers"]
    assert entries[3]["verb"] == "SKL" and entries[3]["outcome"] == "deny"
    assert entries[4]["verb"] == "OTH" and entries[4]["outcome"] == "err"

    # Ingesting mcp_blackbox NEVER fakes prism_adoption=1.0 (host reads unobserved!)
    trips = ingest_audit_ledger(audit_log)
    assert len(trips) == 1
    fp = build_fingerprint("gpt-6.3-astra", trips)
    assert fp.axes["prism_adoption"] is None
    assert fp.axes["map_discipline"] == 0.5  # 1 blind + 1 mapped
    assert fp.axes["symbol_precision"] == 0.5  # 1 #ln + 1 #evt
    assert fp.chains_verified == 1 and fp.chains_broken == 0

    summary = summarize_audit_log(audit_log)
    assert summary["chain_verified"] is True
    assert summary["prism_mcp_calls"] == 5


# ---------------------------------------------------------------------------
# 3. Tag-Team & Replay Audit Hook Tests
# ---------------------------------------------------------------------------


def test_tag_team_audit_config_and_parsers(tmp_path: Path):
    audit_p = tmp_path / "w1.prism_audit.jsonl"
    cfg = build_prism_mcp_config(
        [tmp_path],
        audit_log=audit_p,
        audit_model="claude-fable-5-2",
        audit_agent="claude",
        audit_session="run1:w1",
    )
    env = cfg["mcpServers"]["prism"]["env"]
    assert env["PRISM_AUDIT_LOG"] == str(audit_p)
    assert env["PRISM_AUDIT_MODEL"] == "claude-fable-5-2"
    assert env["PRISM_AUDIT_AGENT"] == "claude"
    assert env["PRISM_AUDIT_SESSION"] == "run1:w1"

    toml = build_prism_codex_mcp_toml([tmp_path], audit_log=audit_p, audit_model="gpt-6.3-astra", audit_agent="codex")
    assert "PRISM_AUDIT_LOG" in toml
    assert "gpt-6.3-astra" in toml

    argv = build_codex_argv(allowed_roots=[tmp_path], audit_log=audit_p, audit_session="run1:w1")
    joined = " ".join(argv)
    assert "PRISM_AUDIT_LOG" in joined

    claude_raw = json.dumps({
        "type": "result",
        "session_id": "s-123",
        "num_turns": 4,
        "total_cost_usd": 0.42,
        "usage": {"input_tokens": 100, "cache_read_input_tokens": 900, "cache_creation_input_tokens": 0, "output_tokens": 200},
        "modelUsage": {"claude-fable-5-2": {"inputTokens": 100}},
        "result": "done",
    })
    parsed_c = parse_claude_json_output(claude_raw)
    assert parsed_c is not None
    assert parsed_c["model"] == "claude-fable-5-2"
    assert parsed_c["models"] == ["claude-fable-5-2"]

    codex_raw = "\n".join([
        json.dumps({"type": "thread.started", "thread_id": "th-1"}),
        json.dumps({"type": "turn.started"}),
        json.dumps({"type": "item.completed", "item": {"type": "mcp_tool_call", "server": "prism", "tool": "prism_skeleton", "status": "completed", "arguments": {"paths": ["a.py"], "task": "fix"}}}),
        json.dumps({"type": "item.completed", "item": {"type": "agent_message", "phase": "final_answer", "text": "ok"}}),
        json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1000, "cached_input_tokens": 800, "output_tokens": 50}}),
    ])
    parsed_x = parse_codex_jsonl_output(codex_raw, model="gpt-6.3-astra")
    assert parsed_x is not None
    assert parsed_x["prism_mcp_calls"] == 1
    assert len(parsed_x["mcp_tool_events"]) == 1
    assert parsed_x["mcp_tool_events"][0]["tool"] == "prism_skeleton"
    assert parsed_x["mcp_tool_events"][0]["arg_keys"] == ["paths", "task"]


def test_replay_stream_parsers_capture_driver_trace_across_all_3_backends():
    # Claude stream
    wd_c = TrajectoryWatchdog()
    trace_c: list[dict] = []
    usage_c: dict = {}
    _parse_claude_stream_line(
        json.dumps({
            "type": "assistant",
            "message": {
                "id": "m1",
                "model": "claude-fable-5-2",
                "content": [
                    {"type": "tool_use", "name": "mcp__prism__prism_skeleton", "input": {"paths": ["a.py", "b.py"], "task": "fix", "max_tokens": 5000}},
                    {"type": "tool_use", "name": "Edit", "input": {"file_path": "a.py"}},
                ],
            },
        }),
        wd_c, "arm1", usage_c, set(), {}, verbose=False, driver_trace=trace_c,
    )
    assert usage_c["resolved_model"] == "claude-fable-5-2"
    assert [t["verb"] for t in trace_c] == ["SKL", "EDT"]

    # Agy stream
    wd_a = TrajectoryWatchdog()
    trace_a: list[dict] = []
    usage_a: dict = {}
    _parse_agy_stream_line(
        json.dumps({
            "event": "step_update",
            "step_update": {
                "step_index": 1,
                "step_type": "tool",
                "state": "DONE",
                "tool_name": "read_file",
                "tool_info": {"parameters": {"Path": "a.py", "StartLine": 1, "EndLine": 40}, "output": "ok"},
            },
        }),
        wd_a, "arm2", usage_a, {}, {}, verbose=False, driver_trace=trace_a,
    )
    assert [t["verb"] for t in trace_a] == ["RD"]

    # Codex stream
    wd_x = TrajectoryWatchdog()
    trace_x: list[dict] = []
    usage_x: dict = {}
    _parse_codex_stream_line(
        json.dumps({
            "type": "item.completed",
            "item": {"type": "mcp_tool_call", "server": "prism", "tool": "prism_packet", "status": "completed", "arguments": {"paths": ["a.py", "b.py"], "task": "fix", "mode": "mid_side"}},
        }),
        wd_x, "arm3", usage_x, {}, verbose=False, driver_trace=trace_x,
    )
    assert [t["verb"] for t in trace_x] == ["PKT"]
    assert "@mid_side" in trace_x[0]["modifiers"]


# ---------------------------------------------------------------------------
# 4. Fingerprinting, Boundary Guard, Drift & LOOCV Attribution Tests
# ---------------------------------------------------------------------------


def test_fingerprints_refuse_claude_projects_boundary():
    with pytest.raises(PermissionError, match=r"\.claude/projects"):
        ingest_path("/Users/example/.claude/projects/demo/session.jsonl")


def _make_synthetic_trip(trip_id: str, model: str, pdns: list[str], ts: str) -> DriverTrip:
    return DriverTrip(
        trip_id=trip_id,
        model=model,
        agent="test",
        visibility="transcript_jsonl",
        source=f"{trip_id}.jsonl",
        started_at=ts,
        ended_at=ts,
        maneuvers=tuple(parse_maneuver(p) for p in pdns),
    )


def test_fingerprints_comparison_drift_road_shift_and_loocv(tmp_path: Path):
    # Driver A: disciplined SKL->HYD[#evt] knob-tuner & surgical editor
    a_trips = [
        _make_synthetic_trip(
            f"a{i}", "model-disciplined",
            [
                "SKL[f3 +task b6000]->ok(6000>1500t 4.0x)",
                "HYD[f1 #evt]->ok(400t)",
                "HYD[f1 #evt]->ok(350t)",
                "EDT[f1]->ok",
                "EDT[f1]->ok",
            ],
            f"2026-12-1{i}T10:00:00Z",
        )
        for i in range(1, 5)
    ]
    # Driver B: blind HYD[#ln] raw-read bypasser & whole-file writer
    b_trips = [
        _make_synthetic_trip(
            f"b{i}", "model-blind",
            [
                "RD[f1 !bypass]->ok",
                "RD[f1 !bypass]->ok",
                "HYD[f1 #ln !blind]->ok(1800t)",
                "BIN[f1]->ok",
                "WRT[f1]->ok",
            ],
            f"2026-12-1{i}T10:00:00Z",
        )
        for i in range(1, 5)
    ]

    all_trips = a_trips + b_trips
    fps = build_fingerprints_by_model(all_trips)
    fp_a = fps["model-disciplined"]
    fp_b = fps["model-blind"]
    assert fp_a.axes["map_discipline"] == 1.0
    assert fp_a.axes["symbol_precision"] == 1.0
    assert fp_b.axes["map_discipline"] == 0.0
    assert fp_b.axes["symbol_precision"] == 0.0
    assert fp_a.axes["edit_surgicality"] == 1.0
    assert fp_b.axes["edit_surgicality"] == 0.0

    cmp = compare_fingerprints(fp_a, fp_b)
    assert cmp["combined_distance"] > 0.45
    assert jensen_shannon_divergence({"A": 1.0}, {"A": 1.0}) == 0.0
    assert jensen_shannon_divergence({"A": 1.0}, {"B": 1.0}) == 1.0
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == 1.0

    # LOOCV must achieve 100% separation on distinct drivers!
    loocv = evaluate_leave_one_out(all_trips, min_maneuvers=4)
    assert loocv["evaluated"] == 8
    assert loocv["correct"] == 8
    assert loocv["accuracy_pct"] == 100.0

    # Single-trip attribution
    id_res = identify_driver(a_trips[0], fps)
    assert id_res["predicted_model"] == "model-disciplined"
    assert id_res["margin_over_second"] > 0.2

    # Stable driver -> STABLE verdict
    drift_stable = track_fingerprint_drift(a_trips, "model-disciplined", mode="halves")
    assert drift_stable["verdict"] == "STABLE"

    # Road shift (early binary_audit -> late code_map) -> ROAD_SHIFT, not false model drift!
    road_shift_trips = [
        _make_synthetic_trip("r1", "model-x", ["BIN[f1 k2 n3]->ok", "BIN[f1 k2 n3]->ok"], "2026-12-10T01:00:00Z"),
        _make_synthetic_trip("r2", "model-x", ["BIN[f1 k2 n3]->ok", "LOG[f1 @compiler #path]->ok"], "2026-12-10T02:00:00Z"),
        _make_synthetic_trip("r3", "model-x", ["SKL[f3 +task b6000]->ok", "HYD[f1 #evt]->ok"], "2026-12-11T01:00:00Z"),
        _make_synthetic_trip("r4", "model-x", ["SKL[f3 +task b6000]->ok", "HYD[f1 #evt]->ok"], "2026-12-11T02:00:00Z"),
    ]
    assert classify_trip_road(road_shift_trips[0]) == "binary_audit"
    assert classify_trip_road(road_shift_trips[2]) == "code_map"
    drift_rs = track_fingerprint_drift(road_shift_trips, "model-x", mode="halves")
    assert drift_rs["verdict"] == "ROAD_SHIFT"
    assert drift_rs["max_road_mix_js"] == 1.0

    # True behavioral drift on the SAME road -> DRIFTED!
    true_drift = [
        _make_synthetic_trip("d1", "model-y", ["SKL[f3 +task b6000]->ok", "HYD[f1 #evt]->ok", "EDT[f1]->ok"], "2026-12-10T01:00:00Z"),
        _make_synthetic_trip("d2", "model-y", ["SKL[f3 +task b6000]->ok", "HYD[f1 #evt]->ok", "EDT[f1]->ok"], "2026-12-10T02:00:00Z"),
        _make_synthetic_trip("d3", "model-y", ["RD[f1 !bypass]->ok", "HYD[f1 #ln !blind]->ok", "WRT[f1]->ok"], "2026-12-11T01:00:00Z"),
        _make_synthetic_trip("d4", "model-y", ["RD[f1 !bypass]->ok", "HYD[f1 #ln !blind]->ok", "WRT[f1]->ok"], "2026-12-11T02:00:00Z"),
    ]
    drift_td = track_fingerprint_drift(true_drift, "model-y", mode="halves", road="code_map")
    assert drift_td["verdict"] == "DRIFTED"

    # Markdown report formatting
    md = format_fingerprint_report(fps, comparisons=[cmp], drift_reports=[drift_stable], loocv=loocv)
    assert "# Prism Agent Driver Fingerprints" in md
    assert "100.0%" in md


def test_ingesters_knobs_tag_team_replay_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    # 1. Knobs ledger ingestion
    knobs_p = tmp_path / "knobs.jsonl"
    knobs_p.write_text(
        json.dumps({"session_id": "S1", "agent": "ag", "actor": "agent", "phase": "sustain", "tier": "fast", "knob": "hydrate", "raw_tokens": 1000, "tokens_after": 400, "compression_ratio": 2.5, "prefix_intact": True, "ts": 100.0}) + "\n",
        encoding="utf-8",
    )
    k_trips = ingest_knobs_ledger(knobs_p)
    assert len(k_trips) == 1 and k_trips[0].visibility == "knobs_ledger"
    assert k_trips[0].maneuvers[0].verb == "KNB"

    # 2. Replay JSON ingestion
    rep_p = tmp_path / "replay.json"
    rep_p.write_text(
        json.dumps([{
            "arm_name": "v9_arm",
            "verify_passed": True,
            "assistant_turns": 3,
            "tool_turns": 4,
            "elapsed_seconds": 25.0,
            "watchdog_status": "ok",
            "agent_usage": {"backend": "codex", "resolved_model": "gpt-6.3-astra", "input_tokens": 500, "cache_read_input_tokens": 4500, "output_tokens": 300},
            "driver_trace": [{"pdn": "SKL[f2 +task]->ok", "tool_name": "prism_skeleton", "file_count": 2, "tuned_knobs": []}],
        }]),
        encoding="utf-8",
    )
    r_trips = ingest_replay_results(rep_p)
    assert len(r_trips) == 1 and r_trips[0].visibility == "replay_stream"
    assert r_trips[0].model == "gpt-6.3-astra"

    # 3. Tag-team directory ingestion (summary-only vs blackbox upgrade)
    tt_dir = tmp_path / ".prism_tag_team" / "run-demo"
    tt_dir.mkdir(parents=True)
    (tt_dir / "w1.raw.log").write_text(
        json.dumps({"type": "result", "num_turns": 5, "total_cost_usd": 0.5, "modelUsage": {"claude-sonnet-5-5": {}}, "usage": {"input_tokens": 10, "cache_read_input_tokens": 90, "output_tokens": 50}}),
        encoding="utf-8",
    )
    tt_trips = ingest_tag_team_dir(tt_dir)
    assert len(tt_trips) == 1 and tt_trips[0].visibility == "tag_team_summary" and tt_trips[0].maneuvers == ()

    # 4. CLI verify + decode + scan + mcp-config --audit-log
    audit_p = tmp_path / "cli_audit.jsonl"
    lg = PrismAuditLedger(audit_p, model="claude-fable-5-2", agent="claude", session_id="cli-1")
    lg.record_tool_call("prism_skeleton", {"paths": ["x.py"], "task": "test", "max_tokens": 6000}, {"ok": True, "raw_tokens": 2000, "skeleton_tokens": 500})
    assert cli_main(["fingerprint", "verify", str(audit_p)]) == 0
    out_v = capsys.readouterr().out
    assert "[VERIFIED]" in out_v

    assert cli_main(["fingerprint", "decode", "SKL[f2 +task b6000]->ok(2000>500t 4.0x)"]) == 0
    assert "prism_skeleton" in capsys.readouterr().out

    assert cli_main(["fingerprint", "scan", str(audit_p), str(knobs_p), str(rep_p), "--json"]) == 0
    scan_data = json.loads(capsys.readouterr().out)
    assert scan_data["trip_count"] == 3

    cfg_txt = render_mcp_config(tmp_path, client="all", audit_log=audit_p)
    assert "--audit-log" in cfg_txt


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252", "utf-16", "utf-32"])  # utf-16 is what PowerShell 5.1 writes with ">"
def test_recordings_are_read_in_the_character_set_they_were_saved_in(tmp_path: Path, encoding: str) -> None:
    call = {"type": "tool_use", "id": "t1", "name": "mcp__prism__prism_skeleton", "input": {"paths": ["prämie.py"]}}
    recordings = {
        "worker.jsonl": [{"type": "system", "subtype": "init"}, {"type": "assistant", "message": {"id": "m1", "model": "claude-opus-5-5", "content": [call]}}],
        "knobs.jsonl": [{"session_id": "S1", "agent": "zoë €", "knob": "hydrate"}],
        "replay.json": [[{"arm_name": "v9-€", "agent_usage": {"backend": "codex", "resolved_model": "gpt-6.3-astra"}}]],
    }
    by_name = {}
    for name, records in recordings.items():
        (tmp_path / name).write_text("".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records), encoding=encoding)
        trips = ingest_path(tmp_path / name)
        assert len(trips) == 1, name
        by_name[name] = trips[0]
    assert by_name["worker.jsonl"].maneuvers[0].path_hashes == hash_target_paths(["prämie.py"])
    assert by_name["knobs.jsonl"].agent == "zoë €"
    assert by_name["replay.json"].trip_id == "replay:v9-€"

    # Audit ledgers and tag-team .raw.log files follow the same encoding support
    seed = tmp_path / "seed_audit.jsonl"
    PrismAuditLedger(seed, session_id="S1", agent="claude", model="claude-opus-5-5").record_tool_call(
        "prism_skeleton", {"paths": ["prämie.py"]}, {"ok": True, "raw_tokens": 100, "skeleton_tokens": 20}
    )
    audit_p = tmp_path / "audit.jsonl"
    audit_p.write_text(seed.read_text(encoding="utf-8"), encoding=encoding)
    audit_trips = ingest_path(audit_p)
    assert len(audit_trips) == 1 and audit_trips[0].summary_metrics["chain_verified"] is True

    tt_dir = tmp_path / ".prism_tag_team"
    tt_dir.mkdir()
    (tt_dir / "w1.raw.log").write_text(
        json.dumps({"num_turns": 2, "modelUsage": {"claude-opus-5-5": {}}, "usage": {"input_tokens": 50}}),
        encoding=encoding,
    )
    assert len(ingest_tag_team_dir(tt_dir)) == 1


def test_open_text_preserves_utf8_char_split_across_sample_boundary(tmp_path: Path) -> None:
    from prism._safe_io import _READ_CHUNK_BYTES, open_text

    payload = ("a" * (_READ_CHUNK_BYTES - 1)) + "€\n"
    p = tmp_path / "split_utf8.txt"
    p.write_text(payload, encoding="utf-8")
    with open_text(p) as fh:
        assert fh.read() == payload


def test_zero_deps_and_zero_cycles_for_new_modules():
    repo_root = Path(__file__).resolve().parents[1]
    code = """
import sys
class _Block:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in ('numpy', 'scipy', 'wn', 'lab'):
            raise ImportError('blocked')
        return None
sys.meta_path.insert(0, _Block())
import prism
from prism import (
    DriverManeuver, DriverTrip, PrismAuditLedger, AgentFingerprint,
    encode_maneuver, parse_maneuver, verify_audit_chain, build_fingerprints_by_model,
)
assert parse_maneuver('SKL[f2 +task b5000]->ok').verb == 'SKL'
print('DRIVER_ZERO_DEP_OK')
"""
    proc = subprocess.run([sys.executable, "-c", code], cwd=repo_root, capture_output=True, text=True, check=True)
    assert "DRIVER_ZERO_DEP_OK" in proc.stdout


# ---------------------------------------------------------------------------
# 5. Bio-Prism Upgrades: Stop-Brake Preservation, Sideband H, 3D Fold, Blind Fiedler
# ---------------------------------------------------------------------------


def test_stop_brake_preserving_encode_trip_prevents_moderna_trap():
    # Long 22-step trip with security denial & !large override buried right in the middle
    mvs: list[DriverManeuver] = []
    for i in range(10):
        mvs.append(parse_maneuver(f"SKL[f{(i % 3) + 1} +task b{5000 + i * 100}]->ok"))
    mvs.append(parse_maneuver("LOG[f1 @compiler #path]->deny"))
    mvs.append(parse_maneuver("HYD[f1 #ln !large]->ok"))
    for i in range(10):
        mvs.append(parse_maneuver(f"BIN[f1 n{(i % 4) + 2}]->ok"))

    trip = DriverTrip(
        trip_id="long-brake",
        model="claude-fable-5-2",
        agent="claude",
        visibility="mcp_blackbox",
        source="demo.jsonl",
        maneuvers=tuple(mvs),
    )

    # Naive truncation (preserve_brakes=False) commits the Moderna Trap and drops both brakes!
    naive = encode_trip(trip, max_steps=6, preserve_brakes=False)
    naive_chk = brake_survival_check(trip, naive)
    assert naive_chk["ok"] is False
    assert naive_chk["survived_brakes"] == 0

    # Default preserve_brakes=True auto-pins both middle brakes AND round-trips through parse_trip!
    safe = encode_trip(trip, max_steps=6, preserve_brakes=True)
    assert "LOG[f1 @compiler #path]->deny" in safe
    assert "HYD[f1 #ln !large]->ok" in safe
    safe_chk = brake_survival_check(trip, safe)
    assert safe_chk["ok"] is True
    assert safe_chk["survival_pct"] == 100.0
    parsed = parse_trip(safe)
    assert parsed["truncated"] is True
    assert any(m.outcome == "deny" for m in parsed["maneuvers"])


def test_sideband_entropy_and_3d_folded_contacts_across_introns(tmp_path: Path):
    # Path-hash alignment: absolute host path and repo-relative MCP path share identical tail2 hash!
    h_abs = hash_target_paths(["/Users/alice/repo/prism_pkg/billing.py"])
    h_rel = hash_target_paths(["prism_pkg/billing.py"])
    h_other = hash_target_paths(["tests/billing.py"])
    assert h_abs == h_rel
    assert h_abs != h_other

    # High-sideband tuner vs zero-sideband default cruiser
    tuner_mvs = [
        maneuver_from_tool_call("prism_skeleton", {"paths": ["prism_pkg/billing.py"], "task": "fix", "max_tokens": 6000}, {"ok": True}),
        maneuver_from_tool_call("Bash", {"command": "pytest"}, {"ok": True}),
        maneuver_from_tool_call("Bash", {"command": "git status"}, {"ok": True}),
        maneuver_from_tool_call("Bash", {"command": "ls"}, {"ok": True}),
        maneuver_from_tool_call("prism_hydrate", {"path": "/Users/alice/repo/prism_pkg/billing.py", "event_ids": ["billing.py::fn"]}, {"ok": True}, prior_mapped=True),
        maneuver_from_tool_call("Bash", {"command": "pytest"}, {"ok": True}),
        maneuver_from_tool_call("Edit", {"file_path": "/Users/alice/repo/prism_pkg/billing.py"}, {"ok": True}),
        maneuver_from_tool_call("prism_skeleton", {"paths": ["prism_pkg/billing.py", "prism_pkg/hours.py"], "task": "fix", "max_tokens": 9000}, {"ok": True}),
        maneuver_from_tool_call("prism_binary", {"path": "build/lib.o", "k": 2, "top_n": 3}, {"ok": True}),
        maneuver_from_tool_call("prism_binary", {"path": "build/lib.o", "k": 4, "top_n": 8}, {"ok": True}),
    ]
    cruiser_mvs = [
        maneuver_from_tool_call("prism_binary", {"path": "build/a.o"}, {"ok": True}),
        maneuver_from_tool_call("prism_binary", {"path": "build/b.o"}, {"ok": True}),
        maneuver_from_tool_call("prism_binary", {"path": "build/c.o"}, {"ok": True}),
    ]
    sb_tuner = compute_sideband_entropy(tuner_mvs)
    sb_cruiser = compute_sideband_entropy(cruiser_mvs)
    assert sb_tuner["sideband_entropy_bits"] > 0.5
    assert sb_cruiser["sideband_entropy_bits"] == 0.0

    # 3D folding bridges the 3 intervening Bash introns between SKL -> HYD -> EDT!
    fold = fold_trip_contacts(tuner_mvs)
    assert fold["total_contacts"] >= 3
    assert fold["intron_bridged_contacts"] >= 2
    assert fold["contact_counts"]["SKL->HYD"] == 1
    assert fold["contact_counts"]["HYD->EDT"] == 1
    assert fold["median_intron_span"] >= 1.0

    # Audit ledger round-trip preserves path_hashes_8 for 3D folding without leaking filenames!
    audit_p = tmp_path / "fold_audit.jsonl"
    lg = PrismAuditLedger(audit_p, model="claude-fable-5-2", agent="claude", session_id="fold-1")
    lg.record_tool_call("prism_skeleton", {"paths": ["prism_pkg/billing.py"], "task": "fix", "max_tokens": 6000}, {"ok": True})
    lg.record_tool_call("prism_binary", {"path": "build/lib.o", "k": 2, "top_n": 3}, {"ok": True})
    lg.record_tool_call("prism_hydrate", {"path": "/Users/alice/repo/prism_pkg/billing.py", "event_ids": ["billing.py::fn"]}, {"ok": True})
    trips = ingest_audit_ledger(audit_p)
    fp = build_fingerprint("claude-fable-5-2", trips)
    assert fp.sideband_entropy_bits is not None
    assert fp.fold_summary["total_contacts"] == 1
    assert dict(fp.top_3d_contacts)["SKL->HYD"] == 1
    assert "hside=" in fp.fingerprint_code


def test_blind_eidophone_fiedler_clusters_models_and_flags_hidden_split(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    # Two distinct behavioral styles — fed blind (zero model labels used in clustering!)
    g1_conn = [
        _make_synthetic_trip(
            f"fc{i}", "driver-alpha",
            ["RD[f1]->ok", "SKL[f3 +task b6000]->ok", "HYD[f1 #ln]->ok", "HYD[f1 #ln]->ok", "WRT[f1]->ok"],
            f"2026-12-1{i}T01:00:00Z",
        )
        for i in range(1, 5)
    ]
    g2_conn = [
        _make_synthetic_trip(
            f"oc{i}", "driver-beta",
            ["RD[f1]->ok", "RD[f1 !bypass]->ok", "HYD[f1 #ln !blind]->ok", "BIN[f1]->ok", "EDT[f1]->ok"],
            f"2026-12-1{i}T02:00:00Z",
        )
        for i in range(1, 5)
    ]
    res_conn = cluster_trips_blind(g1_conn + g2_conn, road="code_map")
    assert res_conn["ok"] is True
    assert res_conn["lcc_size"] == 8
    assert res_conn["bipartition_purity_pct"] == 100.0
    assert res_conn["cluster_left_dominant_model"] != res_conn["cluster_right_dominant_model"]

    # Hidden sub-population test: pretend all 8 trips carry the SAME API model string -> must fire alert!
    masked = [
        DriverTrip(
            trip_id=t.trip_id,
            model="vendor-opaque-v1",
            agent="api",
            visibility=t.visibility,
            source=t.source,
            started_at=t.started_at,
            ended_at=t.ended_at,
            maneuvers=t.maneuvers,
        )
        for t in (g1_conn + g2_conn)
    ]
    res_hidden = cluster_trips_blind(masked, road="code_map")
    assert res_hidden["ok"] is True
    assert len(res_hidden["hidden_split_alerts"]) == 1
    assert res_hidden["hidden_split_alerts"][0]["model"] == "vendor-opaque-v1"

    v_axis = cluster_verbs_blind(g1_conn + g2_conn)
    assert v_axis["ok"] is True
    assert len(v_axis["axis"]) >= 5

    md = format_cluster_report(res_hidden)
    assert "Hidden Sub-Population Alerts" in md

    # CLI `prism fingerprint cluster` end-to-end check on a replay JSON
    rep_p = tmp_path / "cluster_replay.json"
    rep_rows = [
        {
            "arm_name": t.trip_id,
            "verify_passed": True,
            "assistant_turns": 3,
            "tool_turns": len(t.maneuvers),
            "elapsed_seconds": 10.0,
            "watchdog_status": "ok",
            "agent_usage": {"backend": "test", "resolved_model": t.model},
            "driver_trace": [m.to_dict() for m in t.maneuvers],
        }
        for t in (g1_conn + g2_conn)
    ]
    rep_p.write_text(json.dumps(rep_rows), encoding="utf-8")
    assert cli_main(["fingerprint", "cluster", str(rep_p), "--road", "code_map", "--json"]) == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert cli_out["bipartition_purity_pct"] == 100.0


def test_replay_schema_validation_codex_ndjson_and_native_agy_stream_ingestion(tmp_path: Path) -> None:
    """Fix 5: reject non-replay JSON lists, parse Codex NDJSON raw.log, and ingest native agy streams accurately."""
    from prism.fingerprints import ingest_agy_stream

    # 1. Arbitrary JSON list (like t4_turns.json) MUST NOT fabricate fake 'unknown' trips!
    turns_p = tmp_path / "t4_turns.json"
    turns_p.write_text(
        json.dumps([
            {"role": "assistant", "content": ""},
            {"role": "tool", "content": "Read prism/cli.py: 2036 lines"},
            {"role": "assistant", "content": "verdict: HOLDS"},
        ]),
        encoding="utf-8",
    )
    assert ingest_replay_results(turns_p) == []

    # Tag-team summary JSON with `results` list (no arm_name/driver_trace/agent_usage) also returns []
    tt_json = tmp_path / "t1_regular_triad.json"
    tt_json.write_text(
        json.dumps({"ok": True, "mode": "executed", "results": [{"worker_id": "w1", "runner": "claude", "model": "sonnet"}]}),
        encoding="utf-8",
    )
    assert ingest_replay_results(tt_json) == []

    # 2. Multi-line NDJSON Codex `.raw.log` inside a tag-team run dir parses cleanly (both ok & error runs)
    codex_dir = tmp_path / "t1b_regular_codex"
    codex_dir.mkdir()
    (codex_dir / "w1-ffi.codex.mcp.toml").write_text(
        '[mcp_servers.prism]\nenv = { PRISM_AUDIT_MODEL = "gpt-6.3-astra" }\n',
        encoding="utf-8",
    )
    (codex_dir / "w1-ffi.raw.log").write_text(
        "\n".join([
            json.dumps({"type": "thread.started", "thread_id": "thr-01"}),
            json.dumps({"type": "turn.started"}),
            json.dumps({
                "type": "item.completed",
                "item": {
                    "type": "mcp_tool_call",
                    "server": "prism",
                    "tool": "prism_skeleton",
                    "status": "completed",
                    "arguments": {"paths": ["prism/cli.py", "prism/skeleton.py"], "task": "trace"},
                },
            }),
            json.dumps({"type": "turn.completed", "usage": {"input_tokens": 10000, "cached_input_tokens": 8000, "output_tokens": 200}}),
        ]) + "\n",
        encoding="utf-8",
    )
    cx_trips = ingest_tag_team_dir(codex_dir)
    assert len(cx_trips) == 1
    assert cx_trips[0].model == "gpt-6.3-astra"
    assert cx_trips[0].agent == "codex"
    assert cx_trips[0].summary_metrics["cache_hit_pct"] == 80.0
    assert len(cx_trips[0].maneuvers) == 1 and cx_trips[0].maneuvers[0].verb == "SKL"

    # Failed quota-limit Codex multi-line NDJSON log still ingests cleanly as tag_team_summary (not dropped!)
    codex_fail = tmp_path / "t2b_codex_fail"
    codex_fail.mkdir()
    (codex_fail / "w1.codex.mcp.toml").write_text('env = { PRISM_AUDIT_MODEL = "gpt-6.3-astra" }\n', encoding="utf-8")
    (codex_fail / "w1.raw.log").write_text(
        json.dumps({"type": "thread.started", "thread_id": "thr-02"}) + "\n"
        + json.dumps({"type": "turn.started"}) + "\n"
        + json.dumps({"type": "error", "message": "usage limit reached"}) + "\n"
        + json.dumps({"type": "turn.failed", "error": {"message": "usage limit reached"}}) + "\n",
        encoding="utf-8",
    )
    cx_fail_trips = ingest_tag_team_dir(codex_fail)
    assert len(cx_fail_trips) == 1
    assert cx_fail_trips[0].model == "gpt-6.3-astra"
    assert cx_fail_trips[0].summary_metrics["is_error"] is True

    # 3. Native agy (`event: init|step_update|result`) JSONL stream ingestion
    agy_dir = tmp_path / "t4_agy_neon_run"
    agy_dir.mkdir()
    (agy_dir / "settings.json").write_text('{"permissions":{"allow":["mcp(prism/*)"]}}', encoding="utf-8")
    agy_lines = [
        {"event": "init", "conversation_id": "conv-12345678", "init": {"model": "gemini-4-neon-medium", "cwd": "/repo"}},
        {"event": "step_update", "step_update": {"step_index": 1, "state": "DONE", "step_type": "agent_response", "duration_seconds": 1.2, "usage": {"input_tokens": 1000, "cache_read_tokens": 500, "output_tokens": 50}}},
        # Parallel batch of 2: lazy MCP schema read (must classify as DSC!) + raw repo Read (RD)
        {"event": "step_update", "step_update": {"step_index": 2, "state": "DONE", "step_type": "tool", "tool_name": "read_file", "duration_seconds": 0.1, "tool_info": {"name": "read_file", "parameters": {"Path": "/home/u/.gemini/antigravity-cli/mcp/prism/prism_skeleton.json"}, "output": "1 lines, 500 bytes"}}},
        {"event": "step_update", "step_update": {"step_index": 3, "state": "DONE", "step_type": "tool", "tool_name": "read_file", "duration_seconds": 0.2, "tool_info": {"name": "read_file", "parameters": {"Path": "/repo/prism/cli.py", "StartLine": 1, "EndLine": 100}, "output": "2000 lines, 80000 bytes"}}},
        {"event": "step_update", "step_update": {"step_index": 4, "state": "DONE", "step_type": "agent_response", "duration_seconds": 2.0, "usage": {"input_tokens": 2000, "cache_read_tokens": 1500, "output_tokens": 100}}},
        # MCP prism_skeleton call at step 5 whose output spills to steps/5/output.txt
        {"event": "step_update", "step_update": {"step_index": 5, "state": "DONE", "step_type": "tool", "tool_name": "call_mcp_tool", "duration_seconds": 0.5, "tool_info": {"name": "call_mcp_tool", "parameters": {"ServerName": "prism", "ToolName": "prism_skeleton", "Arguments": {"paths": ["prism/cli.py", "prism/skeleton.py"], "task": "trace"}}, "output": None}}},
        {"event": "step_update", "step_update": {"step_index": 6, "state": "DONE", "step_type": "agent_response", "duration_seconds": 1.0}},
        # Reading spilled MCP output MUST classify as OTH (MCP follow-up), NEVER raw repo RD!
        {"event": "step_update", "step_update": {"step_index": 7, "state": "DONE", "step_type": "tool", "tool_name": "read_file", "duration_seconds": 0.1, "tool_info": {"name": "read_file", "parameters": {"Path": "/home/u/.gemini/antigravity-cli/brain/abc/.system_generated/steps/5/output.txt"}, "output": "1 lines, 9000 bytes"}}},
        {"event": "result", "result": {"conversation_id": "conv-12345678", "status": "SUCCESS", "response": "verdict: HOLDS", "duration_seconds": 8.0, "num_turns": 3, "usage": {"input_tokens": 3000, "cache_read_tokens": 2000, "output_tokens": 150}}},
    ]
    agy_stream = agy_dir / "stream.jsonl"
    agy_stream.write_text("\n".join(json.dumps(x) for x in agy_lines) + "\n", encoding="utf-8")

    agy_trips = ingest_agy_stream(agy_stream)
    assert len(agy_trips) == 1
    at = agy_trips[0]
    assert at.model == "gemini-4-neon-medium"
    assert at.agent == "agy"
    assert at.visibility == "transcript_jsonl"
    assert [m.verb for m in at.maneuvers] == ["DSC", "RD", "SKL", "OTH"]
    assert at.summary_metrics["parallel_batches"] == 1
    assert at.summary_metrics["mcp_spill_reads"] == 1
    assert at.summary_metrics["assistant_turns"] == 3
    assert at.started_at and at.ended_at and at.started_at < at.ended_at
    # Parallel batch tools share the turn's chronological timestamp and timestamps stay monotonic
    m_ts = [m.ts for m in at.maneuvers]
    assert m_ts[0] == m_ts[1]
    assert m_ts == sorted(m_ts)

    fp = build_fingerprint(at.model, agy_trips)
    assert fp.idiom_counts.get("DISCOVERY_RITUAL", 0) >= 1
    assert fp.host_verb_counts.get("DSC") == 1
    assert fp.host_verb_counts.get("OTH") == 1
    assert fp.host_verb_counts.get("RD") == 1  # spill read NOT counted as RD!

    # Empty stream.jsonl produces 0 trips (no fake unknown)
    empty_dir = tmp_path / "empty_probe"
    empty_dir.mkdir()
    (empty_dir / "stream.jsonl").write_text("", encoding="utf-8")
    assert ingest_agy_stream(empty_dir / "stream.jsonl") == []

    # Directory scan of tmp_path ingests codex + agy cleanly with ZERO unknown trips!
    all_dir_trips = ingest_path(tmp_path)
    assert len(all_dir_trips) == 3
    assert all(t.model != "unknown" for t in all_dir_trips)

    # 4. Single-line Codex error log & leading non-JSON warning line MUST still parse as codex (never Claude!)
    codex_1ln = tmp_path / "codex_single_line"
    codex_1ln.mkdir()
    (codex_1ln / "w1.codex.mcp.toml").write_text('env = { PRISM_AUDIT_MODEL = "gpt-6.3-astra" }\n', encoding="utf-8")
    (codex_1ln / "w1.raw.log").write_text(json.dumps({"type": "error", "message": "quota exceeded"}) + "\n", encoding="utf-8")
    c1_trips = ingest_tag_team_dir(codex_1ln)
    assert len(c1_trips) == 1
    assert c1_trips[0].agent == "codex" and c1_trips[0].model == "gpt-6.3-astra"
    assert c1_trips[0].summary_metrics["is_error"] is True

    codex_warn = tmp_path / "codex_with_warning"
    codex_warn.mkdir()
    (codex_warn / "w1.codex.mcp.toml").write_text('env = { PRISM_AUDIT_MODEL = "gpt-6.3-astra" }\n', encoding="utf-8")
    (codex_warn / "w1.raw.log").write_text(
        "WARN: experimental feature enabled\n"
        + json.dumps({"type": "thread.started", "thread_id": "t-w"}) + "\n"
        + json.dumps({"type": "turn.failed", "error": {"message": "rate limited"}}) + "\n",
        encoding="utf-8",
    )
    cw_trips = ingest_tag_team_dir(codex_warn)
    assert len(cw_trips) == 1 and cw_trips[0].agent == "codex" and cw_trips[0].summary_metrics["is_error"] is True

    # 5. Non-MCP spill read (e.g. from run_command step 8 after earlier MCP step 5) must NOT classify as mcp_spill_read
    spill_dir = tmp_path / "agy_non_mcp_spill"
    spill_dir.mkdir()
    spill_lines = [
        {"event": "init", "conversation_id": "conv-sp1", "init": {"model": "gemini-4-neon-medium", "cwd": "/repo"}},
        {"event": "step_update", "step_update": {"step_index": 1, "state": "DONE", "step_type": "agent_response", "duration_seconds": 0.5}},
        {"event": "step_update", "step_update": {"step_index": 2, "state": "DONE", "step_type": "tool", "tool_name": "call_mcp_tool", "duration_seconds": 0.2, "tool_info": {"name": "call_mcp_tool", "parameters": {"ServerName": "prism", "ToolName": "prism_skeleton", "Arguments": {"paths": ["a.py"]}}}}},
        {"event": "step_update", "step_update": {"step_index": 3, "state": "DONE", "step_type": "tool", "tool_name": "run_command", "duration_seconds": 0.2, "tool_info": {"name": "run_command", "parameters": {"CommandLine": "pytest"}}}},
        {"event": "step_update", "step_update": {"step_index": 4, "state": "DONE", "step_type": "agent_response", "duration_seconds": 0.5}},
        # Reads step 3's output (run_command, NOT MCP step 2!)
        {"event": "step_update", "step_update": {"step_index": 5, "state": "DONE", "step_type": "tool", "tool_name": "read_file", "duration_seconds": 0.1, "tool_info": {"name": "read_file", "parameters": {"Path": "/home/u/.gemini/antigravity-cli/brain/xyz/.system_generated/steps/3/output.txt"}}}},
        {"event": "result", "result": {"conversation_id": "conv-sp1", "status": "SUCCESS", "response": "ok", "duration_seconds": 2.0}},
    ]
    (spill_dir / "stream.jsonl").write_text("\n".join(json.dumps(x) for x in spill_lines) + "\n", encoding="utf-8")
    sp_trips = ingest_agy_stream(spill_dir / "stream.jsonl")
    assert len(sp_trips) == 1
    assert sp_trips[0].summary_metrics["mcp_spill_reads"] == 0
    assert [m.verb for m in sp_trips[0].maneuvers] == ["SKL", "SH", "RD"]

    # 6. Direct-bound `agy` MCP tool names (`mcp_prism_<tool>` & `mcp__prism__<tool>`) count as Prism calls + spill tracking
    direct_dir = tmp_path / "agy_direct_mcp"
    direct_dir.mkdir()
    direct_lines = [
        {"event": "init", "conversation_id": "conv-dm1", "init": {"model": "gemini-4-neon-medium", "cwd": "/repo"}},
        {"event": "step_update", "step_update": {"step_index": 1, "state": "DONE", "step_type": "agent_response", "duration_seconds": 0.4}},
        {"event": "step_update", "step_update": {"step_index": 2, "state": "DONE", "step_type": "tool", "tool_name": "read_file", "duration_seconds": 0.1, "tool_info": {"name": "read_file", "parameters": {"Path": "/repo/a.py"}}}},
        {"event": "step_update", "step_update": {"step_index": 3, "state": "ERROR", "step_type": "tool", "tool_name": "mcp_prism_prism_spectrum", "duration_seconds": 0.2, "tool_info": {"name": "mcp_prism_prism_spectrum", "parameters": {"paths": ["/repo/a.py"]}, "error": {"message": "Access denied"}}}},
        {"event": "step_update", "step_update": {"step_index": 4, "state": "DONE", "step_type": "tool", "tool_name": "mcp__prism__prism_hydrate", "duration_seconds": 0.2, "tool_info": {"name": "mcp__prism__prism_hydrate", "parameters": {"path": "/repo/a.py", "lines": ["1-5"]}}}},
        {"event": "step_update", "step_update": {"step_index": 5, "state": "DONE", "step_type": "tool", "tool_name": "read_file", "duration_seconds": 0.1, "tool_info": {"name": "read_file", "parameters": {"Path": "/home/u/.gemini/antigravity-cli/brain/xyz/.system_generated/steps/4/output.txt"}}}},
        {"event": "result", "result": {"conversation_id": "conv-dm1", "status": "SUCCESS", "response": "done", "duration_seconds": 1.2}},
    ]
    (direct_dir / "stream.jsonl").write_text("\n".join(json.dumps(x) for x in direct_lines) + "\n", encoding="utf-8")
    dm_trips = ingest_agy_stream(direct_dir / "stream.jsonl")
    assert len(dm_trips) == 1
    assert dm_trips[0].summary_metrics["prism_available"] is True
    assert dm_trips[0].summary_metrics["mcp_spill_reads"] == 1
    assert [m.verb for m in dm_trips[0].maneuvers] == ["RD", "SPC", "HYD", "OTH"]
    dm_fp = build_fingerprint("gemini-4-neon-medium", dm_trips)
    assert dm_fp.prism_maneuvers == 2
    assert dm_fp.prism_verb_counts == {"SPC": 1, "HYD": 1}
    assert dm_fp.axes["prism_adoption"] > 0.0

    # 7. v0.24.0: Short-alias `mcp_prism_<tool>` AND full `mcp_prism_prism_<tool>` both map to canonical Prism PDN verbs
    from prism.driver_lang import normalize_tool_verb

    expected_short = {
        "hydrate": "HYD",
        "skeleton": "SKL",
        "packet": "PKT",
        "spectrum": "SPC",
        "session": "SES",
        "log": "LOG",
        "binary": "BIN",
    }
    for short_name, verb in expected_short.items():
        assert normalize_tool_verb(f"mcp_prism_{short_name}") == verb
        assert normalize_tool_verb(f"mcp_prism_prism_{short_name}") == verb
        assert normalize_tool_verb(f"mcp__prism__{short_name}") == verb
        assert normalize_tool_verb(f"mcp__prism__prism_{short_name}") == verb
    # Non-Prism bare/other-server tool names MUST NOT be misclassified as Prism verbs
    for non_prism in ("session", "binary", "hydrate", "skeleton", "packet", "spectrum", "mcp_other_log", "mcp_other_hydrate"):
        assert normalize_tool_verb(non_prism) == "OTH"

    # Mixed-case direct-bound `MCP_PRISM_<tool>` maps consistently across fingerprints & agy telemetry parser
    from prism.fingerprints import _extract_agy_direct_prism_tool
    from prism._tag_team_runners import parse_agy_jsonl_output

    assert _extract_agy_direct_prism_tool("MCP_PRISM_HYDRATE") == "prism_hydrate"
    assert _extract_agy_direct_prism_tool("MCP_PRISM_PRISM_PACKET") == "prism_packet"
    mixed_tel = parse_agy_jsonl_output(
        "\n".join(
            json.dumps(x)
            for x in (
                {"event": "init", "conversation_id": "c-mc", "init": {"model": "gemini-4-carbon-high"}},
                {"event": "step_update", "step_update": {"step_index": 1, "state": "DONE", "step_type": "tool", "tool_name": "MCP_PRISM_HYDRATE"}},
                {"event": "result", "result": {"conversation_id": "c-mc", "status": "SUCCESS", "response": "ok"}},
            )
        )
    )
    assert mixed_tel is not None and mixed_tel["prism_mcp_calls"] == 1

    short_dir = tmp_path / "agy_short_alias"
    short_dir.mkdir()
    short_lines = [
        {"event": "init", "conversation_id": "conv-sa1", "init": {"model": "gemini-4-carbon-high", "cwd": "/repo"}},
        {"event": "step_update", "step_update": {"step_index": 1, "state": "DONE", "step_type": "agent_response", "duration_seconds": 0.2}},
        *[
            {
                "event": "step_update",
                "step_update": {
                    "step_index": idx,
                    "state": "DONE",
                    "step_type": "tool",
                    "tool_name": f"mcp_prism_{sname}",
                    "duration_seconds": 0.1,
                    "tool_info": {"name": f"mcp_prism_{sname}", "parameters": {"path": "/repo/a.py"}},
                },
            }
            for idx, sname in enumerate(expected_short.keys(), start=2)
        ],
        {"event": "result", "result": {"conversation_id": "conv-sa1", "status": "SUCCESS", "response": "ok", "duration_seconds": 1.0}},
    ]
    (short_dir / "stream.jsonl").write_text("\n".join(json.dumps(x) for x in short_lines) + "\n", encoding="utf-8")
    sa_trips = ingest_agy_stream(short_dir / "stream.jsonl")
    assert len(sa_trips) == 1
    assert [m.verb for m in sa_trips[0].maneuvers] == list(expected_short.values())
    sa_fp = build_fingerprint("gemini-4-carbon-high", sa_trips)
    assert sa_fp.prism_maneuvers == 7
    assert sa_fp.prism_verb_counts == {v: 1 for v in expected_short.values()}
