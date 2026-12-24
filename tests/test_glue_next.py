"""Tests for Prism 21-next ergonomic fixes, predicate boundary prober, and AC -> test/red-banner scaffold."""
from __future__ import annotations

import json
import subprocess
import sys

import pytest

from prism import ac, glue
from prism.glue.cli import main
from prism.spl_agent import SPLGuestToolbox


MULTI_DOMAIN_WORK_GRADY = """# Realistic multi-domain work.grady contract
domain clock_punch_gate

law total_punch_rules
    for has_open_shift in [false, true]
    for gps_verified in [false, true]
    expect allow_submit = gps_verified
    expect call_payroll = (not gps_verified) or has_open_shift

domain shift_partial_gate

law happy_and_denied
    given clocked_in = true
    given verified_job = true
    expect proceed = true
law neither
    given clocked_in = false
    given verified_job = false
    expect proceed = false
"""


def test_parse_domains_and_traps_multi_domain_string_and_reason_alias():
    doms = ac.parse_domains(MULTI_DOMAIN_WORK_GRADY)
    assert list(doms) == ["clock_punch_gate", "shift_partial_gate"]

    # Pass raw multi-domain string directly to glue.traps() + use 'reason' alias for 'why'!
    reg = glue.traps({
        "family": "work_grady",
        "revision": "v21-next",
        "contracts": MULTI_DOMAIN_WORK_GRADY,
        "escalation_outputs": {
            "call_payroll": {"owner": "payroll_office", "reason": "Manual punch verification required."},
        },
        "unsettled": [{
            "id": "WG-OPEN-01",
            "domain": "shift_partial_gate",
            "trigger": "clocked_in_without_verified_job",
            "owner": "sean_owner",
            "exit_condition": "Decide whether unverified job routes to dispatcher or blocks submit.",
        }],
        "admin_owner": "sean_admin",
    })
    s = reg["summary"]
    assert s["domains"] == 2
    assert s["verified_records"] == 6
    assert s["empty_space_traps"] >= 1
    assert s["declared_open_traps"] == 1
    assert s["named_escalations"] == 1
    assert s["contradiction_guards"] == 2
    assert s["release_ready_for_codegen"] is False

    # Passing both 'why' and 'reason' fails with clear error
    with pytest.raises(ValueError, match="both 'why' and 'reason'"):
        glue.traps({
            "family": "f", "revision": "r", "contracts": MULTI_DOMAIN_WORK_GRADY,
            "escalation_outputs": {"call_payroll": {"owner": "o", "why": "a", "reason": "b"}},
        })

    # Improved _fields error names exact missing and unexpected keys!
    with pytest.raises(ValueError) as exc_info:
        glue.traps({
            "family": "f", "revision": "r", "contracts": MULTI_DOMAIN_WORK_GRADY,
            "unsettled": [{"id": "X", "domain": "d", "bad_key": "1"}],
        })
    err = str(exc_info.value)
    assert "missing:" in err and "unexpected: bad_key" in err

    # Duplicate domain rejected clearly
    with pytest.raises(ValueError, match="duplicate domain"):
        ac.parse_domains("domain dup\nlaw a\n    given x = true\n    expect y = true\ndomain dup\nlaw b\n    given x = false\n    expect y = false\n")


def test_memory_single_call_without_scope_dance():
    # Single call omitting scope & source on observations (still deterministic & complete!)
    req = {
        "family": "toggle_single_call",
        "revision": "v1",
        "authority": "bench",
        "alphabet": ["on", "off", "hold"],
        "depth": 2,
        "evidence": [
            {"word": ["on"], "answer": True},
            {"word": ["off"], "answer": False},
            {"word": ["hold"], "answer": False},
            {"word": ["on", "on"], "answer": True},
            {"word": ["on", "off"], "answer": False},
            {"word": ["on", "hold"], "answer": True},
            {"word": ["off", "on"], "answer": True},
            {"word": ["off", "off"], "answer": False},
            {"word": ["off", "hold"], "answer": False},
            {"word": ["hold", "on"], "answer": True},
            {"word": ["hold", "off"], "answer": False},
            {"word": ["hold", "hold"], "answer": False},
        ],
    }
    res = glue.step({"method": "memory", "payload": req})
    assert res["verdict"] == "RESOLVED"
    assert res["result"]["minimum_states"] == 2
    assert res["result"]["minimum_bits"] == 1

    # Explicitly wrong scope is STILL ignored (scoping security preserved!)
    bad_scope_req = {**req, "evidence": [{"scope": "stale_scope", "source": "bench", "word": ["on"], "answer": True}]}
    assert glue.memory(bad_scope_req)["ignored"] == 1


def test_probe_boundaries_catches_nan_crash_nonbool_nondeterminism_and_ac_divergence():
    # 1. Catch classic NaN expiration bypass (`not (age > max_age)` returns True on NaN!),
    #    Unicode digit crash (`int("²")`), non-bool return, and nondeterminism!
    toggle = [False]

    def leaky_nan_check(max_age):
        return not (100.0 > max_age)  # NaN makes 100.0 > NaN == False -> returns True!

    def crash_unicode_digit(s):
        return int(s) > 0 if s.isdigit() else False  # crashes on "²"!

    def nonbool_pred(x):
        return None if x is None else (x > 0)

    def flaky_pred(_x):
        toggle[0] = not toggle[0]
        return toggle[0]

    def bool_as_int_pred(x):
        return isinstance(x, int) and x >= 0  # accepts True/False!

    def crlf_key_pred(s):
        return bool(s) and "=" not in s  # accepts "a\r\nb" and "a\x00b"!

    rep_bad = glue.probe_boundaries(
        {
            "max_age_ok": (leaky_nan_check, "float"),
            "truck_id_ok": (crash_unicode_digit, "str"),
            "amount_ok": (nonbool_pred, ("int", "nullable")),
            "val_split_ok": (flaky_pred, "int"),
            "exp_ok": (bool_as_int_pred, "int"),
            "env_key_ok": (crlf_key_pred, "str"),
        },
        fail_on_bool_as_int=True,
        fail_on_control_chars_true=True,
    )
    assert rep_bad["ok"] is False
    kinds = {t["kind"] for t in rep_bad["traps"]}
    assert {
        "nan_accepted",
        "boundary_crash",
        "non_boolean_return",
        "nondeterministic_predicate",
        "bool_as_int_accepted",
        "control_chars_accepted",
    } <= kinds

    # 2. Clean fail-closed predicates pass 100% AND catch an AC divergence in domain_cases!
    tiny_ac = "domain rate_gate\nlaw check\n    for rate_ok in [false, true]\n    expect accept = rate_ok\n"

    def clean_rate_ok(x):
        import math
        return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0.0

    rep_clean = glue.probe_boundaries(
        {"rate_ok": (clean_rate_ok, ("float", "int", "nullable"))},
        ac_source=tiny_ac,
        domain_cases=[
            {"raw": {"rate_ok": 25.0}, "actual": {"accept": True}},
            {"raw": {"rate_ok": float("nan")}, "actual": {"accept": True}},  # buggy impl accepted NaN!
        ],
    )
    assert rep_clean["ok"] is False
    assert [c["passed"] for c in rep_clean["case_checks"]] == [True, False]
    assert rep_clean["traps"][0]["kind"] == "ac_divergence"


def test_scaffold_generates_executable_guard_pytest_and_red_banner(tmp_path, capsys):
    req = {
        "family": "work_grady_timeclock",
        "revision": "2026-12-24",
        "contracts": MULTI_DOMAIN_WORK_GRADY,
        "escalation_outputs": {
            "call_payroll": {"owner": "payroll_office", "reason": "Driver punch needs payroll review."},
        },
        "unsettled": [{
            "id": "WG-OPEN-01",
            "domain": "shift_partial_gate",
            "trigger": "clocked_in_without_verified_job",
            "owner": "sean_owner",
            "exit_condition": "Decide dispatcher vs block behavior.",
        }],
        "admin_owner": "sean_admin",
    }

    # Test CLI `prism glue scaffold --out-dir`
    req_file = tmp_path / "req.json"
    req_file.write_text(json.dumps(req), encoding="utf-8")
    out_dir = tmp_path / "gen"
    rc = main([
        "scaffold", str(req_file),
        "--out-dir", str(out_dir),
        "--admin-name", "Sean",
        "--admin-phone", "555-0199",
        "--module-name", "work_grady_guard",
    ])
    assert rc == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert len(cli_out["written_files"]) == 3

    req_md = (out_dir / "work_grady_guard_requirements.md").read_text(encoding="utf-8")
    assert "```mermaid" in req_md and "RED_CALL_ADMIN" in req_md and "AMBER_HUMAN_WORKFLOW" in req_md
    assert "555-0199" in req_md

    # ACTUALLY RUN PYTEST ON THE AUTO-GENERATED TEST SUITE!
    pt = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "-q", str(out_dir / "test_work_grady_guard.py")],
        cwd=str(out_dir),
        capture_output=True,
        text=True,
    )
    assert pt.returncode == 0, f"Generated pytest failed:\n{pt.stdout}\n{pt.stderr}"
    assert "passed" in pt.stdout and "xfailed" in pt.stdout

    # Verify SPLGuestToolbox also exposes `scaffold`
    tb = SPLGuestToolbox(tmp_path, tmp_path / "out")
    res_tb = tb.execute("prism_glue", {"action": "scaffold", "request": req})
    assert res_tb["ok"] is True
    assert "ac_guard.py" in res_tb["scaffold"]["files"]
