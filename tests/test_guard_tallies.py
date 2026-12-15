"""Tests for prism.guard_tallies (ADR-0017 graded suppression & exception pattern tallies)."""
from __future__ import annotations

from pathlib import Path
from prism.defects import scan_python_defects
from prism.guard_tallies import (
    CONFIRMED,
    CONTRADICTED,
    EXACT,
    PRISM_GUARD_RULES,
    UNCONFIRMED,
    UNEXPLAINED,
    UNTRUSTED,
    GuardLedger,
    audit_prism_guard_rules,
    readiness_summary,
)
from prism.llm_anatomy import scan_eval_grader_scars


def test_adr0017_six_state_verdicts_and_auto_disqualification(tmp_path: Path) -> None:
    ledger = GuardLedger()
    assert ledger.is_trusted("data_filter_guard") is True

    # 1. Exact pass needs no exception
    assert ledger.judge(exact=True) == EXACT
    # 2. Miss with no exception -> UNEXPLAINED
    assert ledger.judge(exact=False, rules_fired=()) == UNEXPLAINED
    # 3. Miss with exception but no ground-truth confirmation -> UNCONFIRMED
    assert ledger.judge(exact=False, rules_fired=["data_filter_guard"], record_confirms=None) == UNCONFIRMED
    # 4. Miss with exception contradicted by ground truth -> CONTRADICTED
    assert ledger.judge(exact=False, rules_fired=["data_filter_guard"], record_confirms=False) == CONTRADICTED
    # 5. Confirmed with trusted rule (confirmed >= contradicted) -> CONFIRMED
    ledger.record("data_filter_guard", confirmed=True, sample_id="s1")
    ledger.record("data_filter_guard", confirmed=False, sample_id="s2")
    assert ledger.is_trusted("data_filter_guard") is True  # tie 1 == 1 still trusted
    assert ledger.judge(exact=False, rules_fired=["data_filter_guard"], record_confirms=True) == CONFIRMED

    # 6. One more contradiction (1 confirmed < 2 contradicted) DISQUALIFIES the rule -> UNTRUSTED!
    ledger.record("data_filter_guard", confirmed=False, sample_id="s3")
    assert ledger.is_trusted("data_filter_guard") is False
    assert "data_filter_guard" in ledger.disqualified_rules()
    assert ledger.judge(exact=False, rules_fired=["data_filter_guard"], record_confirms=True) == UNTRUSTED

    # Persistence round-trip preserves disqualification state
    p = tmp_path / "ledger.json"
    ledger.save_json(p)
    reloaded = GuardLedger.load_json(p)
    assert reloaded.is_trusted("data_filter_guard") is False
    assert reloaded.tallies["data_filter_guard"].contradicted == 2


def test_disqualified_guard_cannot_suppress_defects_or_eval_scars() -> None:
    # Normally safe ruamel YAML(typ='safe') + data_filter + ast.parse + docker are suppressed
    tar_src = {
        "a.py": (
            "import tarfile\n"
            "def u(arc, dst):\n"
            "    with tarfile.open(arc) as t:\n"
            "        t.extraction_filter = tarfile.data_filter\n"
            "        t.extractall(dst)\n"
        )
    }
    yaml_src = {
        "b.py": (
            "from ruamel.yaml import YAML\n"
            "def l(raw):\n"
            "    yaml = YAML(typ='safe')\n"
            "    return yaml.load(raw)\n"
        )
    }
    eval_src = {
        "evals/g.py": (
            "import ast, re\n"
            "def score(code_str, gold):\n"
            "    ast.parse(code_str)\n"
            "    mode = 'docker run --network=none'\n"
            "    exec(code_str)\n"
            "    return re.search(r'####\\s*(\\d+)', code_str)\n"
        )
    }
    # Trusted ledger suppresses all four cleanly
    assert scan_python_defects(tar_src) == []
    assert scan_python_defects(yaml_src) == []
    assert scan_eval_grader_scars(eval_src) == []

    # Disqualify each rule (contradicted > confirmed) -> scanners MUST fail visibly!
    bad = GuardLedger()
    for rid in ("data_filter_guard", "ruamel_safe_yaml_guard", "eval_robust_grader_guard", "eval_os_sandbox_guard"):
        bad.record(rid, confirmed=False, sample_id="fp_miss")

    tar_hits = scan_python_defects(tar_src, guard_ledger=bad)
    assert any(h["scar_type"] == "tarfile_extractall_no_filter" and "disqualified" in h["detail"] for h in tar_hits)

    yaml_hits = scan_python_defects(yaml_src, guard_ledger=bad)
    assert any(h["scar_type"] == "unsafe_yaml_load" and "disqualified" in h["detail"] for h in yaml_hits)

    eval_hits = scan_eval_grader_scars(eval_src, guard_ledger=bad)
    eval_types = {h["scar_type"] for h in eval_hits}
    assert "brittle_regex_or_string_grader" in eval_types
    assert "unsandboxed_code_execution" in eval_types
    assert all("disqualified" in h["detail"] for h in eval_hits)

    # Disqualified noqa_s506_guard surfaces explicit override note too
    noqa_src = {"c.py": "import yaml\ndef r(s):\n    return yaml.load(s)  # noqa: S506\n"}
    assert scan_python_defects(noqa_src) == []
    bad.record("noqa_s506_guard", confirmed=False, sample_id="noqa_fp")
    noqa_hits = scan_python_defects(noqa_src, guard_ledger=bad)
    assert any("noqa_s506_guard" in h["detail"] for h in noqa_hits)


def test_strict_bar_and_live_prism_guard_self_audit() -> None:
    import pytest
    from prism import GuardLedger as TopGuardLedger
    from prism.guard_tallies import GuardTally

    assert TopGuardLedger is GuardLedger
    # Strict unrounded `> 98%` bar: 49/50 = 98.0% does NOT pass (> 98% required!),
    # while 2451/2501 = 98.0008% MUST pass even though round(..., 2) displays 98.0!
    assert readiness_summary([EXACT] * 49 + [UNEXPLAINED])["meets_bar"] is False
    assert readiness_summary([EXACT] * 2451 + [UNEXPLAINED] * 50)["meets_bar"] is True
    assert readiness_summary([EXACT] * 11)["meets_bar"] is False  # thin window (< 12)
    assert readiness_summary([EXACT] * 11 + [CONFIRMED])["meets_bar"] is True

    # Unknown verdict fails visibly instead of silently distorting counts
    with pytest.raises(ValueError, match="Unknown ADR-0017 verdict"):
        readiness_summary([EXACT] * 11 + ["PASS"])

    # Corrupted negative or boolean tallies fail visibly
    with pytest.raises(ValueError):
        GuardTally("data_filter_guard", confirmed=-1, contradicted=0)
    with pytest.raises(ValueError):
        GuardLedger.from_dict({"tallies": {"data_filter_guard": {"confirmed": True, "contradicted": 0}}})

    # Live Prism guard self-audit passes 100% with 0 disqualified rules!
    audit = audit_prism_guard_rules()
    assert audit["summary"]["meets_bar"] is True
    assert audit["summary"]["pass_pct"] == 100.0
    assert audit["summary"]["disqualified_rules"] == []
    assert len(PRISM_GUARD_RULES) >= 10
