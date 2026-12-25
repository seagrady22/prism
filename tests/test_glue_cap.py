"""Height-2 capped Glue envelope (step) and AC -> Requirements Trap Registry (traps)."""
from __future__ import annotations

from itertools import product
import json

import pytest

from prism import glue
from prism.glue.cli import main
from prism.spl_agent import SPLGuestToolbox


def _plan_req():
    return {
        "family": "dispatch",
        "revision": "v1",
        "authority": "owner",
        "questions": [
            {"id": "q1", "prompt": "Case 1", "answers": {"a": True, "b": False}},
        ],
    }


def _seq_experiment(depth: int, cyclic: bool = False):
    symbols = ["A", "B", "|"]
    req = {"family": "seq", "revision": "v1", "authority": "bench", "alphabet": symbols, "depth": depth, "evidence": []}
    scope = glue.memory(req)["scope"]
    for n in range(1, depth + 1):
        for w in product(symbols, repeat=n):
            if w.count("|") == 1:
                i = w.index("|")
                a, b = w[:i], w[i + 1:]
                if a and b:
                    ans = (len(a) == len(b) and a == b[1:] + b[:1]) if cyclic else (a == b)
                else:
                    ans = False
            else:
                ans = False
            req["evidence"].append({"scope": scope, "source": "bench", "word": list(w), "answer": ans})
    return req


def test_step_plan_ask_resolved_and_hard_contradiction_halt():
    req = _plan_req()
    r0 = glue.step({"method": "plan", "payload": req, "escalation_owner": "admin"})
    assert r0["verdict"] == "ASK" and r0["raw_status"] == "ask"
    assert r0["next_question"]["source"] == "owner" and r0["escalation"] is None
    assert "finite_policy_table<=16x16" in r0["assumptions"]

    scope = r0["scope"]
    r1 = glue.step({
        "method": "plan",
        "payload": {**req, "evidence": [{"scope": scope, "source": "owner", "id": "q1", "answer": True}]},
    })
    assert r1["verdict"] == "RESOLVED" and r1["result"]["survivors"] == ["a"]

    # Contradictory authorized evidence halts directly to human even when synthesis_used == 0.
    r_bad = glue.step({
        "method": "plan",
        "payload": {
            **req,
            "evidence": [
                {"scope": scope, "source": "owner", "id": "q1", "answer": True},
                {"scope": scope, "source": "owner", "id": "q1", "answer": False},
            ],
        },
        "max_synthesis": 4,
        "synthesis_used": 0,
        "escalation_owner": "payroll_admin",
    })
    assert r_bad["verdict"] == "ESCALATE" and r_bad["raw_status"] == "contradiction"
    esc = r_bad["escalation"]
    assert esc["broken_axiom"] == "contradiction"
    assert esc["synthesis_allowed"] is False and esc["halt_to_human"] is True
    assert esc["banner"] == "RED_CALL_ADMIN" and esc["owner"] == "payroll_admin"


def test_step_height2_synthesis_cap_on_adapt_and_hard_halt_on_bridge_and_corroborate():
    # Adapt: valid ordered rule -> RESOLVED; cyclic out-of-vocab -> ESCALATE bounded by max_synthesis
    ok_rep = glue.step({"method": "adapt", "payload": {"target": _seq_experiment(5, cyclic=False)}})
    assert ok_rep["verdict"] == "RESOLVED"

    cyc_payload = {"target": _seq_experiment(7, cyclic=True)}
    esc_try1 = glue.step({"method": "adapt", "payload": cyc_payload, "max_synthesis": 2, "synthesis_used": 0})
    assert esc_try1["verdict"] == "ESCALATE"
    assert esc_try1["escalation"]["broken_axiom"] == "vocabulary"
    assert esc_try1["escalation"]["synthesis_allowed"] is True
    assert esc_try1["escalation"]["halt_to_human"] is False
    assert esc_try1["escalation"]["banner"] == "AMBER_REFRAME_OR_ESCALATE"

    esc_capped = glue.step({"method": "adapt", "payload": cyc_payload, "max_synthesis": 2, "synthesis_used": 2, "escalation_owner": "admin"})
    assert esc_capped["verdict"] == "ESCALATE"
    assert esc_capped["escalation"]["synthesis_allowed"] is False
    assert esc_capped["escalation"]["halt_to_human"] is True
    assert esc_capped["escalation"]["banner"] == "RED_CALL_ADMIN"

    # Bridge unobservable conflict -> immediate hard halt even with synthesis budget remaining
    br_unobs = glue.step({
        "method": "bridge",
        "payload": {"family": "f", "revision": "v1", "authority": "obs", "goals": {"a": 1, "b": 2}, "questions": []},
        "max_synthesis": 3,
        "synthesis_used": 0,
    })
    assert br_unobs["verdict"] == "ESCALATE" and br_unobs["escalation"]["broken_axiom"] == "unobservable"
    assert br_unobs["escalation"]["halt_to_human"] is True

    # Corroborate fault-budget conflict -> immediate hard halt; unseparated -> ESCALATE
    corr_req = {"family": "w", "revision": "v1", "question": "q", "faults": 1,
                "history": {"a": "00", "b": "01", "c": "10", "d": "11"}}
    c_scope = glue.corroborate(corr_req)["scope"]
    corr_conflict = glue.step({
        "method": "corroborate",
        "payload": {
            **corr_req,
            "evidence": [
                {"source": s, "answer": ans, "scope": c_scope, "question": "q"}
                for s, ans in (("a", 0), ("b", 0), ("c", 1), ("d", 1))
            ],
        },
        "max_synthesis": 3,
    })
    assert corr_conflict["verdict"] == "ESCALATE"
    assert corr_conflict["escalation"]["broken_axiom"] == "corroboration_fault_budget"
    assert corr_conflict["escalation"]["halt_to_human"] is True

    corr_unsep = glue.step({
        "method": "corroborate",
        "payload": {"family": "w", "revision": "v1", "question": "q", "faults": 1, "history": {"a": "00", "b": "00"}},
    })
    assert corr_unsep["verdict"] == "ESCALATE" and corr_unsep["escalation"]["broken_axiom"] == "corroboration_unseparated"


def test_step_covers_refine_memory_align_recursive_and_delegate():
    # refine: initial challenge -> ASK
    ref = glue.step({"method": "refine", "payload": {"family": "r", "revision": "v1", "authority": "a"}})
    assert ref["verdict"] == "ASK" and ref["raw_status"] == "challenge"

    # memory: collecting -> ASK, complete -> RESOLVED
    mem_req = {"family": "m", "revision": "v1", "authority": "a", "alphabet": ["X"], "depth": 1, "evidence": []}
    m0 = glue.step({"method": "memory", "payload": mem_req})
    assert m0["verdict"] == "ASK"
    m1 = glue.step({
        "method": "memory",
        "payload": {**mem_req, "evidence": [{"scope": m0["scope"], "source": "a", "word": ["X"], "answer": True}]},
    })
    assert m1["verdict"] == "RESOLVED" and m1["result"]["minimum_states"] == 1

    # align: unmatched markers -> ESCALATE(alignment)
    panel = {
        "family": "p", "revision": "v1", "events": ["e1", "e2"],
        "leaves": [
            {"name": "x", "observed": "01", "predicted": "01"},
            {"name": "y", "observed": "01", "predicted": "01"},
        ],
    }
    al_bad = glue.step({
        "method": "align",
        "payload": {"mode": "markers", "panel": panel, "markers": {"k": {"x": ["a", "b"], "y": ["a", "a"]}}},
    })
    assert al_bad["verdict"] == "ESCALATE" and al_bad["escalation"]["broken_axiom"] == "alignment"
    al_ok = glue.step({
        "method": "align",
        "payload": {"mode": "markers", "panel": panel, "markers": {"k": {"x": ["a", "b"], "y": ["b", "a"]}}},
    })
    assert al_ok["verdict"] == "RESOLVED" and al_ok["result"]["panel"]["leaves"][1]["observed"] == "10"

    # recursive: full cube (no missing combinations) -> RESOLVED; missing combination -> ESCALATE
    full_panel = {
        "family": "r", "revision": "v1", "events": ["e1", "e2", "e3", "e4"],
        "leaves": [
            {"name": "x", "observed": "0011", "predicted": "0011"},
            {"name": "y", "observed": "0101", "predicted": "0101"},
        ],
    }
    assert glue.step({"method": "recursive", "payload": full_panel})["verdict"] == "RESOLVED"
    gap_panel = {**full_panel, "events": ["e1", "e2", "e3"], "leaves": [
        {"name": "x", "observed": "001", "predicted": "001"},
        {"name": "y", "observed": "010", "predicted": "010"},
    ]}
    rec_gap = glue.step({"method": "recursive", "payload": gap_panel})
    assert rec_gap["verdict"] == "ESCALATE" and rec_gap["escalation"]["broken_axiom"] == "unconfirmed_joint_gap"

    # delegate: local -> RESOLVED; zero budget when local fails -> ESCALATE(budget)
    del_ok = glue.step({
        "method": "delegate",
        "payload": {"family": "d", "authority": "a", "revision": "v1", "fields": ["x"], "rows": [[0], [5]], "labels": [False, True]},
    })
    assert del_ok["verdict"] == "RESOLVED" and del_ok["raw_status"] == "local"

    del_bud = glue.step({
        "method": "delegate",
        "payload": {"family": "d", "authority": "a", "revision": "v1", "fields": ["x", "y"],
                    "rows": [[0, 1], [1, 0], [1, 1], [0, 0]], "labels": [True, True, False, False], "budget": 0},
    }, peers={"xor_peer": lambda p: p})
    assert del_bud["verdict"] == "ESCALATE" and del_bud["escalation"]["broken_axiom"] == "budget"

    # Malformed request still raises ValueError (never silently converted to contradiction)
    with pytest.raises(ValueError):
        glue.step({"method": "plan", "payload": {"family": "x"}})
    with pytest.raises(ValueError):
        glue.step({"method": "unknown_method", "payload": {}})


def test_traps_registry_lights_up_empty_space_contradictions_escalations_and_open_stubs():
    partial_ac = """domain partial_gate
law ok
    given a = true
    given b = true
    expect allow = true
    expect call_payroll = false
law denied
    given a = false
    given b = false
    expect allow = false
    expect call_payroll = true
"""
    total_ac = partial_ac + """law mixed_ab
    given a = true
    given b = false
    expect allow = false
    expect call_payroll = true
law mixed_ba
    given a = false
    given b = true
    expect allow = false
    expect call_payroll = true
"""
    # Partial AC lights up empty-space RED_CALL_ADMIN stubs -> release_ready_for_codegen == False
    r_partial = glue.traps({
        "family": "work",
        "revision": "draft",
        "contracts": {"partial.ac": partial_ac},
        "escalation_outputs": {"call_payroll": {"owner": "payroll", "why": "Payroll must resolve discrepancy."}},
        "admin_owner": "admin_phone",
    })
    assert r_partial["summary"]["empty_space_traps"] >= 1
    assert r_partial["summary"]["release_ready_for_codegen"] is False
    assert r_partial["summary"]["contradiction_guards"] == 1
    assert r_partial["summary"]["named_escalations"] == 1

    # Total AC with 0 open stubs -> release_ready_for_codegen == True (contradiction guard + amber workflow still lit up)
    r_total = glue.traps({
        "family": "work",
        "revision": "locked",
        "contracts": {"total.ac": total_ac},
        "escalation_outputs": {"call_payroll": {"owner": "payroll", "why": "Payroll must resolve discrepancy."}},
    })
    assert r_total["summary"]["empty_space_traps"] == 0
    assert r_total["summary"]["unsettled_ac_stubs"] == 0
    assert r_total["summary"]["release_ready_for_codegen"] is True
    assert any(t["category"] == "contradiction_guard" and t["banner"] == "RED_CALL_ADMIN" for t in r_total["traps"])
    assert any(t["category"] == "named_operational_escalation" and t["banner"] == "AMBER_HUMAN_WORKFLOW" for t in r_total["traps"])

    # Declared open AC stub flips release_ready_for_codegen to False and lights up RED_CALL_ADMIN
    r_open = glue.traps({
        "family": "work",
        "revision": "with_stub",
        "contracts": {"total.ac": total_ac},
        "unsettled": [{
            "id": "WR-01C",
            "domain": "open_shift",
            "trigger": "clock_in_without_clock_out",
            "owner": "product_owner",
            "exit_condition": "Decide whether open Clock In creates In-Progress row.",
        }],
    })
    assert r_open["summary"]["declared_open_traps"] == 1
    assert r_open["summary"]["release_ready_for_codegen"] is False


def test_cli_and_spl_toolbox_step_and_traps(tmp_path, capsys):
    step_file = tmp_path / "step.json"
    step_file.write_text(json.dumps({"method": "plan", "payload": _plan_req()}), encoding="utf-8")
    assert main(["step", str(step_file)]) == 0
    cli_step = json.loads(capsys.readouterr().out)
    assert cli_step["verdict"] == "ASK"

    traps_req = {
        "family": "cli_demo",
        "revision": "v1",
        "contracts": {"tiny.ac": "domain tiny\nlaw t\n    given x = true\n    expect ok = true\nlaw f\n    given x = false\n    expect ok = false\n"},
    }
    traps_file = tmp_path / "traps.json"
    traps_file.write_text(json.dumps(traps_req), encoding="utf-8")
    assert main(["traps", str(traps_file)]) == 0
    cli_traps = json.loads(capsys.readouterr().out)
    assert cli_traps["summary"]["release_ready_for_codegen"] is True

    tb = SPLGuestToolbox(tmp_path, tmp_path / "out")
    spec = next(t for t in tb.tool_specs() if t["name"] == "prism_glue")
    assert "step" in spec["parameters"]["properties"]["action"]["enum"]
    assert "traps" in spec["parameters"]["properties"]["action"]["enum"]
    r_s = tb.execute("prism_glue", {"action": "step", "request": {"method": "plan", "payload": _plan_req()}})
    r_t = tb.execute("prism_glue", {"action": "traps", "request": traps_req})
    assert r_s["ok"] is True and r_s["step"]["verdict"] == "ASK"
    assert r_t["ok"] is True and r_t["traps"]["summary"]["release_ready_for_codegen"] is True
