"""Review 3 deterministic regressions: two-source reversed reading, strict input guards, and OSS doc parity."""
from __future__ import annotations

import io
import json
import re
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import MappingProxyType

import pytest

from prism import ac
from prism.ac import cli as ac_cli
from prism.defects import scan_python_defects

AGREEMENT_AC = """domain dual_sensor

law agreement
    for sensor_a in ["low", "high"]
    for sensor_b in ["low", "high"]
    where sensor_a == sensor_b
    expect alarm = sensor_a
"""

TRUST_A_AC = AGREEMENT_AC + """
law disagreement_policy
    for sensor_a in ["low", "high"]
    for sensor_b in ["low", "high"]
    where sensor_a != sensor_b
    expect alarm = sensor_a
"""

TRUST_B_AC = AGREEMENT_AC + """
law disagreement_policy
    for sensor_a in ["low", "high"]
    for sensor_b in ["low", "high"]
    where sensor_a != sensor_b
    expect alarm = sensor_b
"""

SAFE_LOW_AC = AGREEMENT_AC + """
law disagreement_policy
    for sensor_a in ["low", "high"]
    for sensor_b in ["low", "high"]
    where sensor_a != sensor_b
    expect alarm = "low"
"""


def test_two_agreed_readings_reversed_case_source_identity_and_settling_ac(tmp_path: Path):
    """Two readings that always agreed leave competing policies unverified until reversed cases settle them."""
    dom, hist_laws = ac.parse(AGREEMENT_AC)
    assert dom == "dual_sensor"
    hist_prog = ac.compile_release(hist_laws)

    # 1. Agreement history is verified; both disagreement directions are only predicted (proposed questions).
    assert ac.assess(hist_prog, {"sensor_a": "low", "sensor_b": "low"}, hist_laws) == {
        "verified": {"alarm": "low"},
        "predicted": {},
        "unknown": [],
    }
    q_ab = {"sensor_a": "low", "sensor_b": "high"}
    q_ba = {"sensor_a": "high", "sensor_b": "low"}
    rep_ab = ac.assess(hist_prog, q_ab, hist_laws)
    rep_ba = ac.assess(hist_prog, q_ba, hist_laws)
    assert rep_ab["verified"] == {} and "alarm" in rep_ab["predicted"]
    assert rep_ba["verified"] == {} and "alarm" in rep_ba["predicted"]

    # CLI --verified-only fails closed on the unverified disagreement question; --explain labels it predicted.
    ac_file = tmp_path / "dual_sensor.ac"
    ac_file.write_text(AGREEMENT_AC, encoding="utf-8")
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = ac_cli.main(["run", str(ac_file), json.dumps(q_ab), "--verified-only"])
    assert rc == 1 and out.getvalue() == "" and "unverified outputs: alarm" in err.getvalue()

    out_ex, err_ex = io.StringIO(), io.StringIO()
    with redirect_stdout(out_ex), redirect_stderr(err_ex):
        rc_ex = ac_cli.main(["run", str(ac_file), json.dumps(q_ab), "--explain"])
    assert rc_ex == 0
    assert json.loads(out_ex.getvalue()) == {"verified": {}, "predicted": {"alarm": "low"}, "unknown": []}

    # 2. Competing policies all satisfy the agreement history identically, yet diverge on the reversed reading.
    compiled = {}
    for name, src in (("trust_a", TRUST_A_AC), ("trust_b", TRUST_B_AC), ("safe_low", SAFE_LOW_AC)):
        _, laws = ac.parse(src)
        prog = ac.compile_release(laws)
        compiled[name] = (prog, laws)
        # All three preserve both historical agreement rows as verified
        assert ac.assess(prog, {"sensor_a": "low", "sensor_b": "low"}, laws)["verified"] == {"alarm": "low"}
        assert ac.assess(prog, {"sensor_a": "high", "sensor_b": "high"}, laws)["verified"] == {"alarm": "high"}
        # Adding the explicit disagreement law moves BOTH reversed readings from predicted to verified
        assert ac.assess(prog, q_ab, laws)["predicted"] == {}
        assert ac.assess(prog, q_ba, laws)["predicted"] == {}

    # Single case q_ab = (low, high) rules out trust_b ("high"), while trust_a and safe_low both return "low".
    assert ac.evaluate(compiled["trust_a"][0], q_ab) == {"alarm": "low"}
    assert ac.evaluate(compiled["safe_low"][0], q_ab) == {"alarm": "low"}
    assert ac.evaluate(compiled["trust_b"][0], q_ab) == {"alarm": "high"}

    # The reversed reading q_ba = (high, low) distinguishes trust_a ("high") from safe_low ("low").
    assert ac.evaluate(compiled["trust_a"][0], q_ba) == {"alarm": "high"}
    assert ac.evaluate(compiled["safe_low"][0], q_ba) == {"alarm": "low"}
    assert ac.evaluate(compiled["trust_b"][0], q_ba) == {"alarm": "low"}

    # 3. Keeping source identity matters: discarding who said what (collapsing to count of "high")
    # makes trust_a ("low" on (low,high), "high" on (high,low)) contradictory on the collapsed key.
    collapsed_trust_a = """domain collapsed_sensor
law cannot_express_priority
    given high_count = 1
    expect alarm = "low"
law reversed_contradiction
    given high_count = 1
    expect alarm = "high"
"""
    _, collapsed_laws = ac.parse(collapsed_trust_a)
    with pytest.raises(ValueError, match="disagree"):
        ac.combine(collapsed_laws)

    # 4. ac.series() shows the exact release matrix shift once disagreement_policy is added.
    mat_safe = ac.series(SAFE_LOW_AC)
    assert mat_safe["versions"][0]["scores"] == [[2, 2], [1, 2]]
    assert mat_safe["versions"][1]["scores"] == [[2, 2], [2, 2]]
    assert compiled["safe_low"][0]["bindings"] == {"alarm": ["sensor_a", "sensor_b"]}

    mat_b = ac.series(TRUST_B_AC)
    assert mat_b["versions"][0]["scores"] == [[2, 2], [0, 2]]
    assert mat_b["versions"][1]["scores"] == [[2, 2], [2, 2]]
    assert compiled["trust_b"][0]["bindings"] == {"alarm": ["sensor_b"]}


def test_cli_rejects_non_finite_json_and_assess_rejects_mapping_float(tmp_path: Path):
    """CLI rejects NaN/Infinity in run and learn; assess rejects floats even inside read-only Mapping."""
    ac_src = """domain linear
law base
    for x in [1, 2, 3]
    expect y = 2 * x
"""
    ac_file = tmp_path / "linear.ac"
    ac_file.write_text(ac_src, encoding="utf-8")

    # Non-finite JSON constants fail closed in `prism ac run`
    for bad in ('{"x": NaN}', '{"x": Infinity}', '{"x": -Infinity}'):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = ac_cli.main(["run", str(ac_file), bad])
        assert rc == 1 and "non-finite JSON constant" in err.getvalue()

    # Non-finite JSON constants also fail closed in `prism ac learn --evidence`
    ev_file = tmp_path / "bad_evidence.json"
    ev_file.write_text('[{"inputs": {"x": NaN}, "expected": {"y": 2}}]', encoding="utf-8")
    out_l, err_l = io.StringIO(), io.StringIO()
    with redirect_stdout(out_l), redirect_stderr(err_l):
        rc_l = ac_cli.main([
            "learn", str(ac_file), "--base", "1",
            "--evidence", str(ev_file), "--output", str(tmp_path / "out_dir"),
        ])
    assert rc_l == 1 and "non-finite JSON constant" in err_l.getvalue()
    assert not (tmp_path / "out_dir").exists()

    # Read-only Mapping with float is rejected by ac.assess
    _, laws = ac.parse(ac_src)
    prog = ac.compile_release(laws)
    with pytest.raises(ValueError, match="exact Fraction or integer"):
        ac.assess(prog, MappingProxyType({"x": 1.5}), laws)


def test_oss_workflow_doc_scanner_snippet_matches_real_api():
    """The documented Python snippet in docs/OSS_CONTRIBUTION_WORKFLOW.md matches scan_python_defects()."""
    root = Path(__file__).resolve().parents[1]
    doc = (root / "docs" / "OSS_CONTRIBUTION_WORKFLOW.md").read_text(encoding="utf-8")
    assert "Prism’s external submission and hosted fork program has ended." in doc
    assert "scan_python_defects(src, str(path))" not in doc
    assert "scan_python_defects(sources)" in doc
    # Verify real API returns list[dict] with the documented keys
    findings = scan_python_defects({
        "demo.py": "import tarfile\ndef x(p):\n    with tarfile.open(p) as tf:\n        tf.extractall('/tmp/out')\n"
    })
    assert findings and all(k in findings[0] for k in ("severity", "scar_type", "file", "line", "detail"))
    assert not re.search(r"Whenever a maintainer flags a false positive", doc)


def test_021_skeptic_regressions_ac_defects_and_security(tmp_path: Path):
    """Targeted regression tests for every critical bug uncovered by the 90°-offset Tag-Team Skeptics."""
    from fractions import Fraction
    from prism.ac.codegen import _wrap_f2008, emit_code
    from prism.defects import scan_boundary_defects
    from prism.helix_self_heal import QuadrantCorridor, clamp_angle_to_corridor, self_heal_helix_ring
    from prism.helix_spl import build_per_agent_spl_specs, extract_tar_bytes_safely
    from prism.security_gate import SecurityError
    from prism.spl_agent import SPLGuestToolbox

    # 1. Sparse extended-modulus neighbor uniqueness: x // 400 on 100-step grid must NOT miscompile to x // 360
    sparse_ac = """domain sparse_step
law step400
    for x in [0, 100, 200, 300, 400, 500, 600, 700]
    expect q = x // 400
"""
    _, sp_laws = ac.parse(sparse_ac)
    sp_prog = ac.compile_release(sp_laws)
    assert sp_prog["outputs"]["q"] != {"form": "quotient", "field": "x", "modulus": 360}

    # 2. Valid MappingProxyType succeeds in ac.assess while float MappingProxyType still fails
    lin_ac = """domain lin
law f
    for x in [1, 2, 3]
    expect y = 2 * x
"""
    _, lin_laws = ac.parse(lin_ac)
    lin_prog = ac.compile_release(lin_laws)
    assert ac.assess(lin_prog, MappingProxyType({"x": 2}), lin_laws)["verified"] == {"y": Fraction(4)}

    # 3. _wrap_f2008 terminates cleanly on deeply indented lines (no infinite loop)
    deep_line = " " * 120 + "if (q_cmp(a, b) > 0 .and. q_cmp(c, d) > 0) then"
    wrapped = _wrap_f2008(deep_line)
    assert wrapped and all(len(ln) <= 132 for ln in wrapped)

    # 4. Untagged string copy (AGREEMENT_AC) is not misclassified as PrismQ in C11/Fortran/Rust
    _, agr_laws = ac.parse(AGREEMENT_AC)
    agr_prog = ac.compile_release(agr_laws)
    c_src = emit_code(agr_prog, "dual_sensor", language="c")
    assert "o_alarm" not in c_src

    # 5. scan_boundary_defects: 1024-bit int (no OverflowError), >=2**53 exact range (no FP),
    #    impure attribute chain (no FP), except-in-__init__ return self (TP), shadowed TimeoutError (no FP),
    #    try/else raise-to-skip (no FP).
    big_hex = "0x1" + "0" * 260
    bnd_cases = {
        "safe_edge.py": (
            f"def big(x):\n    return 0 <= x < {big_hex}\n"
            "def wide64(x):\n    return 9007199254740992 <= x < 9007199254740993\n"
            "def impure(it):\n    return (next(it).val < next(it).val) or (next(it).val > 10 and next(it).val < 5)\n"
            "from multiprocessing import TimeoutError\n"
            "def mp_try():\n    try:\n        return 1\n    except OSError:\n        return 2\n    except TimeoutError:\n        return 3\n"
            "def try_else(s):\n    try:\n        x = int(s)\n        if x < 0:\n            raise ValueError()\n    except ValueError:\n        pass\n    else:\n        return x\n"
        ),
        "bad_init_except.py": (
            "class Box:\n    def __init__(self, x):\n        try:\n            self.x = int(x)\n"
            "        except ValueError:\n            return self\n"
        ),
    }
    bhits = scan_boundary_defects(bnd_cases, max_findings=20)
    assert not any(h["file"] == "safe_edge.py" for h in bhits), bhits
    assert any(h["file"] == "bad_init_except.py" and h["scar_type"] == "non_none_return_in_init" for h in bhits)

    # 6. self_heal_helix_ring: NaN angle fails closed; respawn clears stale verdict/executed & avoids failed model
    q0 = QuadrantCorridor(0, "Q0", 0.0, 90.0, 45.0, 5.0, 85.0, 90.0)
    with pytest.raises(ValueError):
        clamp_angle_to_corridor(float("nan"), q0)
    pool = [
        {"alias": "astra", "family": "openai", "runner": "codex", "model_id": "m1"},
        {"alias": "opus", "family": "anthropic", "runner": "claude", "model_id": "m2"},
        {"alias": "neon", "family": "google", "runner": "gemini", "model_id": "m3"},
    ]
    healed = self_heal_helix_ring(
        [
            {"slot_id": "S0", "azimuth_deg": 45.0, "model_alias": "astra", "family": "openai", "verdict": "UNSPECIFIED", "executed": True},
            {"slot_id": "S1", "azimuth_deg": 225.0, "model_alias": "opus", "family": "anthropic", "status": "TIMEOUT"},
        ],
        model_pool=pool,
    )
    assert healed["ok"] is True
    assert all(s["model_alias"] not in ("astra", "opus") for s in healed["slots"])

    # 7. helix_spl: "." tar entry does not crash; slot_id traversal rejected
    import io as _io, tarfile as _tf
    tbuf = _io.BytesIO()
    with _tf.open(fileobj=tbuf, mode="w") as tf:
        ti = _tf.TarInfo(".")
        ti.size = 1
        tf.addfile(ti, _io.BytesIO(b"x"))
    res_tar = extract_tar_bytes_safely(tbuf.getvalue(), tmp_path / "tar_out")
    assert res_tar["files"] == 0 and "." in res_tar["skipped"]
    with pytest.raises(SecurityError):
        build_per_agent_spl_specs(
            tmp_path,
            [{"slot_id": "../evil", "snapshot_role": "after", "rev": "WORKTREE", "short_sha": "WORKTREE"}],
            materialize_snapshots=False,
        )

    # 8. spl_agent: non-Mapping args, C:evil.txt artifact name, and with_tests="false" handled safely
    tb = SPLGuestToolbox(repo_root=tmp_path, out_dir=tmp_path / "out")
    assert tb.execute("list_files", [])["ok"] is False  # type: ignore[arg-type]
    assert tb.execute("write_artifact", {"name": "C:evil.txt", "content": "hi"})["ok"] is False
    ac_p = tmp_path / "m.ac"
    ac_p.write_text(lin_ac, encoding="utf-8")
    r_no_t = tb.execute("prism_ac_codegen", {"path": "m.ac", "language": "python", "with_tests": "false"})
    assert r_no_t["ok"] is True and "PRISM_AC_SELF_TEST_OK" not in r_no_t["code"]
