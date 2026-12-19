"""Tests for `prism.watchdog` (Rabbit-Hole Circuit Breaker & State-Packet Reset)."""
from __future__ import annotations

import json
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
