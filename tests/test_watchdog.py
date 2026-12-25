"""Tests for `prism.watchdog` (Rabbit-Hole Circuit Breaker & State-Packet Reset)."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from prism.watchdog import (
    TrajectoryWatchdog,
    WatchdogConfig,
    analyze_trajectory,
    main,
)


def test_watchdog_stays_ok_on_healthy_short_trajectory() -> None:
    wd = TrajectoryWatchdog(goal="Fix compute_tax rounding in pkg/tax.py")
    wd.observe("user", "Fix compute_tax rounding in pkg/tax.py. Done when pytest passes.")
    for i in range(4):
        v = wd.observe(
            "assistant",
            f"Inspecting unique module_{i} hypothesis_{i} branch_{i} in pkg/tax_{i}.py with detail_{i}.",
        )
        assert v.status == "ok"
        wd.observe("tool", f"pytest step_{i} output_{i} line_{i} passed_{i} assertions_{i}")
    final = wd.verdict()
    assert final.status == "ok"
    assert final.action == "continue"
    assert final.stuck_tool_loops == 0
    assert final.assistant_turns == 4
    assert "pkg/tax.py" in final.touched_files


def test_watchdog_trips_on_consecutive_stuck_tool_loops_and_emits_reset() -> None:
    wd = TrajectoryWatchdog(WatchdogConfig(max_stuck_tool_loops=2, max_assistant_turns=30))
    wd.observe("user", "Fix api/routers/ledger.py test failure")
    repeated_err = (
        "FAILED tests/test_ledger.py::test_rounding - AssertionError: "
        "expected decimal value 14.25 in api/routers/ledger.py compute_subtotal"
    )
    wd.observe("assistant", "Running pytest on api/routers/ledger.py")
    wd.observe("tool", repeated_err)
    wd.observe("assistant", "Tweaking rounding threshold in api/routers/ledger.py")
    v1 = wd.observe("tool", repeated_err + " retry_1")
    assert v1.status == "warn"
    assert v1.stuck_tool_loops == 1

    wd.observe("assistant", "Trying another minor tweak in api/routers/ledger.py")
    v2 = wd.observe("tool", repeated_err + " retry_2")
    assert v2.status == "trip"
    assert v2.stuck_tool_loops == 2
    assert any("stuck_tool_loops" in r for r in v2.reasons)

    pkt = wd.state_packet_reset()
    assert "1. Goal:" in pkt and "6. Next:" in pkt
    card = wd.escalation_card(handle="TICKET-99")
    assert card["choices"] == ["Approve", "Reject", "Refine"]
    assert card["ask_tokens_est"] <= 65


def test_watchdog_trips_on_novelty_collapse_and_computes_saved_tokens(tmp_path: Path, capsys) -> None:
    msgs = [{"role": "user", "content": "Debug failing worker queue in api/worker.py"}]
    # Seed vocabulary in turns 1..4, then recycle the exact same words in turns 5..12
    base_phrase = "investigating worker queue timeout lock retry handler in api/worker.py"
    for i in range(12):
        if i < 3:
            msgs.append({"role": "assistant", "content": f"Step {i}: {base_phrase} unique_alpha_{i} unique_beta_{i}"})
        else:
            msgs.append({"role": "assistant", "content": f"Still {base_phrase} again checking worker queue timeout"})
        msgs.append({"role": "tool", "content": f"step_{i} log_entry_{i} unique_obs_{i} status_ok_{i}"})

    cfg = WatchdogConfig(max_assistant_turns=30, novelty_min_turns=8, novelty_window=4, min_rolling_novelty_pct=25.0)
    res = analyze_trajectory(msgs, config=cfg)
    assert res["tripped"] is True
    assert res["first_trip_assistant_turn"] is not None
    assert res["first_trip_assistant_turn"] < 12
    assert any("novelty_collapse" in r for r in res["first_trip_reasons"])
    assert res["tokens_saved_if_tripped"] > 0

    jf = tmp_path / "traj.json"
    jf.write_text(json.dumps({"messages": msgs}), encoding="utf-8")
    rc = main([str(jf), "--max-turns", "30", "--min-novelty", "25.0", "--json"])
    assert rc == 2
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["tripped"] is True


@pytest.mark.parametrize("answer", ["def rate(hours): return hours * 42", [{"type": "text", "text": "def rate(hours): return hours * 42"}]])
def test_a_tool_that_answers_the_same_again_and_again_is_a_loop_in_claudes_format_too(answer: str | list[dict[str, str]]) -> None:
    call = {"role": "assistant", "content": [{"type": "text", "text": "Reading it again."}, {"type": "tool_use", "name": "Read", "input": {}}]}
    result = {"role": "user", "content": [{"type": "tool_result", "content": answer}]}
    res = analyze_trajectory([call, result] * 4)
    assert (res["verdict"]["status"], res["verdict"]["stuck_tool_loops"]) == ("trip", 3)
    assert "last_tool: def rate(hours): return hours * 42" in res["state_packet_reset"]


def test_mixed_user_text_and_tool_result_blocks_are_observed_separately() -> None:
    # Repeated user reminder prose beside distinct tool outputs must not trigger a false tool loop,
    # and the user's goal text must still be captured instead of discarded into the tool turn.
    msgs = [
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "content": f"unique_module_{i} distinct_symbol_{i} value_{i} alpha_{i}"},
                {"type": "text", "text": "Keep debugging billing tax rounding carefully without breaking existing exports."},
            ],
        }
        for i in range(4)
    ]
    res = analyze_trajectory(msgs)
    assert res["verdict"]["tool_turns"] == 4
    assert res["verdict"]["stuck_tool_loops"] == 0
    assert "1. Goal: Keep debugging billing tax rounding" in res["state_packet_reset"]


def test_assistant_message_with_tool_result_block_stays_assistant() -> None:
    msg = {"role": "assistant", "content": [{"type": "tool_result", "content": "def rate(hours): return hours * 42"}]}
    res = analyze_trajectory([msg] * 3)
    assert res["verdict"]["assistant_turns"] == 3
    assert res["verdict"]["tool_turns"] == 0


def test_deeply_nested_content_and_json_do_not_raise_recursion_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    nested: dict[str, object] = {"type": "text", "text": "leaf_symbol_value_123"}
    for _ in range(1500):
        nested = {"content": [nested]}
    res = analyze_trajectory([{"role": "assistant", "content": [nested]}])
    assert res["verdict"]["assistant_turns"] == 1

    deep_json = tmp_path / "deep.json"
    deep_json.write_text("[" * 2500 + "]" * 2500, encoding="utf-8")
    assert main([str(deep_json)]) == 1
    error = capsys.readouterr().err
    assert error.startswith("error: ") and "deep.json" in error and error.count("\n") == 1


@pytest.mark.parametrize("content", ["Copying pay.txt", "", "42", '["a"]', '{"a": 1}'])
def test_a_file_without_messages_ends_with_one_line_and_no_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: str
) -> None:
    (tmp_path / "session.json").write_text(content, encoding="utf-8")
    assert main([str(tmp_path / "session.json")]) == 1
    error = capsys.readouterr().err
    assert error.startswith("error: ") and "session.json" in error and error.count("\n") == 1


def test_watchdog_ignores_edit_success_receipts() -> None:
    wd = TrajectoryWatchdog(WatchdogConfig(max_stuck_tool_loops=2))
    wd.observe("user", "Apply multi-hunk refactor across module.py")
    for i in range(6):
        wd.observe("assistant", f"Applying distinct refactor step_{i} change_{i} in module.py")
        v = wd.observe(
            "tool",
            f"The file /tmp/wt/pkg/module.py has been updated successfully.",
        )
        assert v.stuck_tool_loops == 0
        assert v.status == "ok"


def test_watchdog_checkpoint_gate_defers_clean_read_and_trips_on_diff_or_ceiling() -> None:
    wd = TrajectoryWatchdog(WatchdogConfig(max_assistant_turns=4, max_stuck_tool_loops=2))
    wd.observe("user", "Refactor pkg/core.py")
    for i in range(4):
        wd.observe("assistant", f"Reading distinct module_{i} section_{i} symbol_{i} alpha_{i}")
    # At turn 4 with zero diff and healthy novelty, Checkpoint Gate defers premature reset
    allow_clean, note = wd.should_reset(has_diff=False)
    assert allow_clean is False
    assert "deferred_clean_read_phase" in note

    # The moment working-tree edits exist, reset is immediately permitted
    allow_with_diff, reason = wd.should_reset(has_diff=True)
    assert allow_with_diff is True
    assert "turn_cap" in reason

    # If zero edits continue past the 1.5x safety ceiling (turn 6), gate enforces trip
    for i in range(4, 6):
        wd.observe("assistant", f"Still reading unique_{i} block_{i} detail_{i} beta_{i}")
    allow_ceiling, _ = wd.should_reset(has_diff=False)
    assert allow_ceiling is True


def test_watchdog_ignores_placeholder_steps_in_state_packet() -> None:
    wd = TrajectoryWatchdog(WatchdogConfig(max_assistant_turns=10), goal="Fix parser")
    wd.observe("user", "Fix pkg/parser.py")
    wd.observe("assistant", "(agent_step_1)")
    wd.observe("tool", "Updated pkg/parser.py: Applied 1 edit")
    wd.observe("assistant", "(planning / tool call)")
    pkt = wd.state_packet_reset()
    assert "(agent_step_1)" not in pkt
    assert "(planning / tool call)" not in pkt
    assert "Edited pkg/parser.py" in pkt


@pytest.mark.parametrize(
    ("text", "files"),
    [
        (r"Edited src\pay.py and .\tests\test_pay.py", ("src/pay.py", "tests/test_pay.py")),
        (r"The file C:\proj\src\pay.py has been updated successfully.", ("C:/proj/src/pay.py",)),
        (r'{"file_path": "C:\\proj\\src\\pay.py"}', ("C:/proj/src/pay.py",)),
        ("The file /home/Zoë/src/pay.py has been updated successfully.", ("/home/Zoë/src/pay.py",)),
        ("修正src/pay.py中", ("src/pay.py",)),
        (r"https://example.com/docs/index.html, \\server\share\pay.py, split on \n or \d+\.\d+, main.py", ()),
    ],
)
def test_watchdog_finds_files_in_windows_and_linux_spelling(text: str, files: tuple[str, ...]) -> None:
    wd = TrajectoryWatchdog()
    wd.observe("tool", text)
    assert wd.verdict().touched_files == files


def test_watchdog_names_files_relative_to_the_agents_folder(tmp_path: Path) -> None:
    folder = tmp_path / "Zoë's work" / "wt"
    folder.mkdir(parents=True)
    link = tmp_path / "link"
    try:
        link.symlink_to(folder, target_is_directory=True)
    except OSError:  # Windows without the right to make one
        if os.name != "nt":
            raise
        import _winapi

        _winapi.CreateJunction(str(folder), str(link))
    for name, expected in ((os.path.join("src", "pay.py"), "src/pay.py"), ("main.py", "main.py")):
        path = str(folder / name)
        spellings = [path, path.replace("\\", "/"), json.dumps(path, ensure_ascii=False), str(link / name)]
        if os.name == "nt":
            git_bash = "/" + path[0].lower() + path[2:].replace("\\", "/")
            spellings += [path.lower(), git_bash]
        for spelling in spellings:
            wd = TrajectoryWatchdog(goal="Raise the rate", folder=link)
            wd.observe("tool", f"The file {spelling} has been updated successfully.")
            wd.observe("tool", r"See C:\Python\Lib\case.py and /usr/lib/python3/case.py")  # not in the folder
            packet = wd.state_packet_reset()
            assert f"3. Files: {expected}\n" in packet and f"Edited {expected} |" in packet, spelling


def test_watchdog_folder_rx_is_linear_and_rejects_foreign_and_escape_paths(tmp_path: Path) -> None:
    import time

    wt = tmp_path / "wt"
    wt.mkdir()
    wd = TrajectoryWatchdog(folder=wt)
    t0 = time.perf_counter()
    assert wd.relative("/" * 20000) == "/" * 20000
    assert (time.perf_counter() - t0) < 0.5

    # Foreign drive, URL, nested prefix, and parent escape paths must not register as touched in `wt`
    wd.observe("tool", f"Edited C:{wt.as_posix()}/src/pay.py")
    wd.observe("tool", f"Edited https:/{wt.as_posix()}/src/pay.py")
    wd.observe("tool", f"Edited /other/{wt.as_posix()}/src/pay.py")
    wd.observe("tool", f"Edited {wt.as_posix()}/../outside/secret.py")
    assert wd.verdict().touched_files == ()

    # Root folder does not corrupt URLs or operators
    if os.name != "nt":
        wd_root = TrajectoryWatchdog(folder="/")
        assert wd_root.relative("https://example.com/a/b.py") == "https://example.com/a/b.py"
        assert wd_root.relative("a / b") == "a / b"

    # Repeated `./` collapses cleanly and accented trailing letter does not truncate extension
    wd_plain = TrajectoryWatchdog()
    wd_plain.observe("tool", r"Edited ././src/pay.py and .\.\pkg\mod.py and src/pay.pyé")
    assert wd_plain.verdict().touched_files == ("src/pay.py", "pkg/mod.py")


def test_watchdog_accepts_paginated_read_receipts_but_trips_on_repeated_mcp_errors() -> None:
    """Fix 5: paginated Read({...}) -> N lines, M bytes receipts don't false-trip, while Carbon-style errors do."""
    wd_ok = TrajectoryWatchdog(WatchdogConfig(max_stuck_tool_loops=2))
    wd_ok.observe("user", "Audit prism/eidophone.py and prism/skeleton.py")
    pages = [
        'Read({"file_path": "/repo/prism/eidophone.py", "limit": 800, "offset": 1}) -> 3133 lines, 125235 bytes',
        'Read({"file_path": "/repo/prism/eidophone.py", "limit": 800, "offset": 801}) -> 3133 lines, 125235 bytes',
        'Read({"file_path": "/repo/prism/eidophone.py", "limit": 800, "offset": 1601}) -> 3133 lines, 125235 bytes',
        'Read({"file_path": "/repo/prism/eidophone.py", "limit": 800, "offset": 2401}) -> 3133 lines, 125235 bytes',
        'Read({"file_path": "/repo/prism/skeleton.py", "limit": 800, "offset": 1}) -> 3072 lines',
        'Read({"file_path": "/repo/prism/one.py"}) -> 1 line, 12 bytes',
        'Read({"file_path": "/very/long/truncated/path/without/closing/brace) -> 500 lines, 12000 bytes',
        'read_file({"Path": "/repo/prism/cli.py", "StartLine": 1, "EndLine": 800}) -> 2036 lines, 93740 bytes',
    ]
    for i, receipt in enumerate(pages):
        wd_ok.observe("assistant", f"Inspecting unique_chunk_{i} dispatch_path_{i} symbol_table_{i}")
        v = wd_ok.observe("tool", receipt)
        assert v.stuck_tool_loops == 0
        assert v.status == "ok"

    # Genuine repeated identical MCP errors (like Carbon's 0/11 loop) MUST still trip stuck_tool_loops!
    wd_err = TrajectoryWatchdog(WatchdogConfig(max_stuck_tool_loops=2))
    wd_err.observe("user", "Inspect files with prism_skeleton")
    for i in range(4):
        wd_err.observe("assistant", f"Attempt_{i} querying_module_{i} skeleton_call_{i}")
        v_err = wd_err.observe(
            "tool",
            'mcp__prism__prism_skeleton({"path": "/repo/prism/cli.py"}) -> ERROR: \'paths\' must be a non-empty list of file path strings.',
        )
    assert v_err.stuck_tool_loops >= 2
    assert v_err.status == "trip"
    assert any("stuck_tool_loops" in r for r in v_err.reasons)

    # Read({...}) -> ERROR: must NOT match progress receipt and MUST trip when repeated!
    wd_read_err = TrajectoryWatchdog(WatchdogConfig(max_stuck_tool_loops=2))
    for i in range(4):
        wd_read_err.observe("assistant", f"Retrying_read_{i} module_{i} section_{i}")
        v_re = wd_read_err.observe(
            "tool",
            'Read({"file_path": "/repo/prism/cli.py", "offset": 1}) -> ERROR: Permission denied outside workspace',
        )
    assert v_re.stuck_tool_loops >= 2 and v_re.status == "trip"

