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
    detect_trip_idioms,
    encode_maneuver,
    encode_trip,
    explain_maneuver,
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
    compare_fingerprints,
    cosine_similarity,
    evaluate_leave_one_out,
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
