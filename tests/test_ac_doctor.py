"""Tests for Slice 1: multi-domain first-class CLI + self-healing `prism ac doctor`."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import pytest

from prism.ac import axis_sensitivity, cli, diagnose_ac, format_doctor_report, parse, serial


MULTI_DOMAIN_GOOD = """\
# Multi-domain healthy contract
domain access_gate
  law access_matrix
    for has_token in [false, true]
    for is_expired in [false, true]
    expect decision = "allow" if (has_token and not is_expired) else ("expired" if has_token else "missing")

domain rate_limit
  law burst_linear
    for count in [1, 2, 3, 4]
    for weight in [1, 2, 3]
    expect cost = count * weight
"""

MULTI_DOMAIN_CLOSED = """\
domain gate_a
  law check_a
    for x in [false, true]
    for y in [false, true]
    expect out = "both" if (x and y) else ("x_only" if x else ("y_only" if y else "none"))

domain gate_b
  law check_b
    for mode in ["fast", "safe"]
    for retry in [false, true]
    expect route = "fast_retry" if (mode == "fast" and retry) else ("fast_once" if mode == "fast" else ("safe_retry" if retry else "safe_once"))
"""


# ---------------------------------------------------------------------------
# 1. Self-healing syntax / dialect error rewrites
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "source,expected_substr,expected_line",
    [
        ("", "domain my_contract", 1),
        ("# only comments\n\n", "domain my_contract", 1),
        ("domain BadName\nlaw ok\n  for x in [false, true]\n  expect y = x\n", "domain bad_name", 1),
        ("domain ok # inline comment\nlaw a\n  for x in [false, true]\n  expect y = x\n", "Inline `#`", 1),
        ("law orphan\n  for x in [false, true]\n  expect y = x\n", "before any `domain <name>`", 1),
        (
            "domain d\nlaw a\n  for x in [false, true]\n  expect y = x\ndomain d\nlaw b\n  for x in [false, true]\n  expect y = x\n",
            "duplicate domain",
            5,
        ),
        (
            "domain d\nlaw BadLaw\n  for x in [false, true]\n  expect y = x\n",
            "law bad_law",
            2,
        ),
        (
            "domain d\nlaw a\n  for x = [1, 2]\n  expect y = x\n",
            "for x in [1, 2]",
            3,
        ),
        (
            "domain d\nlaw a\n  given x in 1\n  expect y = x\n",
            "given x = 1",
            3,
        ),
        (
            "domain d\nlaw a\n  for x in [1, 2]\n  expect y = 0.5\n",
            "1/2",
            4,
        ),
        (
            "domain d\nlaw a\n  for x in [false, true]\n  expect y = True\n",
            "lowercase `true`",
            4,
        ),
        (
            "domain d\nlaw a\n  for mode in [\"a\", \"b\", \"c\"]\n  expect y = mode in [\"a\", \"b\"]\n",
            "mode == 'a' or mode == 'b'",
            4,
        ),
        (
            "domain d\nlaw a\n  for x in [0, 1, 2]\n  expect y = 0 <= x <= 2\n",
            "0 <= x and x <= 2",
            4,
        ),
        (
            "domain d\nlaw a\n  for x in [-1, 0, 1]\n  expect y = abs(x)\n",
            "if x >= 0 else -(x)",
            4,
        ),
        (
            "domain d\nlaw a\n  for s in [\"a\", \"b\"]\n  expect y = s + \"_ok\"\n",
            "String concatenation with `+`",
            4,
        ),
        (
            "domain tag\nlaw label\n  for a in [false, true]\n  for b in [false, true]\n  expect out = (\"h_\" if a else \"c_\") + (\"ok\" if b else \"err\")\n",
            "String concatenation with `+`",
            5,
        ),
        (
            "domain d\nlaw a\n  for x in [false, true]\n  expect first = x\n  expect second = not first\n",
            "Output `first` cannot be referenced",
            5,
        ),
        (
            "domain d\nlaw a\n  for alpha in [false, true]\n  expect y = alpa\n",
            "Did you mean `alpha`",
            4,
        ),
        (
            "domain d\nlaw a\n  for x in [1, 2]\n  where\n  expect y = x\n",
            "Empty `where`",
            4,
        ),
        (
            "domain d\nlaw a\n  for x in [1, 2]\n  where x > 10\n  expect y = x\n",
            "0 cases",
            2,
        ),
        (
            "domain d\nlaw a\n  for x in [1, 2]\n",
            "no `expect`",
            2,
        ),
        (
            "domain d\nlaw a\n  for x in [1, 2]\n  when x == 1\n  expect y = x\n",
            "Unknown clause keyword `when`",
            4,
        ),
        (
            "domain d\nlaw a\n  for x in [1, 2]\n  expect y = x ** 2\n",
            "Exponent operator `**`",
            4,
        ),
        (
            "domain d\nlaw a\n  for x in [false, true]\n  expect y = true\nlaw b\n  for x in [false, true]\n  expect y = false\n",
            "disagree on `y`",
            5,
        ),
    ],
)
def test_doctor_syntax_and_conflict_rewrites(source, expected_substr, expected_line):
    rep = diagnose_ac(source)
    assert rep["verdict"] == "FAIL"
    assert rep["findings"]
    f = rep["findings"][0]
    assert f["severity"] == "FAIL"
    if expected_substr != "disagree on `y`":
        assert f["code"] == "SYNTAX_FIX"
    combined = f["message"] + " " + f["fix"]
    assert expected_substr in combined, f"Expected {expected_substr!r} in {combined!r}"
    assert f["line"] == expected_line


def test_doctor_multi_domain_file_line_offset_on_second_domain_error():
    src = (
        "domain first_ok\n"
        "  law l1\n"
        "    for a in [false, true]\n"
        "    for b in [false, true]\n"
        "    expect out = \"both\" if (a and b) else \"other\"\n"
        "\n"
        "domain second_bad\n"
        "  law l2\n"
        "    for x in [1, 2]\n"
        "    expect y = 0.25\n"
    )
    rep = diagnose_ac(src)
    assert rep["verdict"] == "FAIL"
    assert rep["domains"]["first_ok"]["ok"] is True
    assert rep["domains"]["second_bad"]["ok"] is False
    fails = [f for f in rep["findings"] if f["severity"] == "FAIL"]
    assert len(fails) == 1
    assert fails[0]["domain"] == "second_bad"
    assert fails[0]["line"] == 10
    assert "1/4" in fails[0]["fix"]


def test_doctor_bom_and_crlf_handled_cleanly():
    src = "\ufeff" + MULTI_DOMAIN_CLOSED.replace("\n", "\r\n")
    rep = diagnose_ac(src)
    assert rep["verdict"] == "PASS"
    assert rep["summary"]["domains_ok"] == 2
    assert rep["summary"]["fail_count"] == 0


def test_doctor_max_cases_blowup_fails_fast_with_product():
    vals = ", ".join(str(i) for i in range(120))
    src = f"domain big\nlaw huge\n  for a in [{vals}]\n  for b in [{vals}]\n  expect y = a + b\n"
    rep = diagnose_ac(src)
    assert rep["verdict"] == "FAIL"
    assert "14400" in rep["findings"][0]["message"]


# ---------------------------------------------------------------------------
# 2. Semantic & structural lints + 1-hop axis sensitivity
# ---------------------------------------------------------------------------

def test_axis_sensitivity_and_inert_axis():
    src = """\
domain slick_like
  law check
    for target_kind in ["scalar", "fk"]
    for collides in [false, true]
    expect override = collides
"""
    _, laws = parse(src)
    sens = axis_sensitivity(laws)
    assert sens["target_kind"] == {"values": 2, "pairs": 2, "flips": 0, "flip_rate": 0.0, "inert": True}
    assert sens["collides"] == {"values": 2, "pairs": 2, "flips": 2, "flip_rate": 1.0, "inert": False}

    rep = diagnose_ac(src)
    assert rep["verdict"] == "WARN"
    codes = {f["code"] for f in rep["findings"]}
    assert "INERT_AXIS" in codes


def test_axis_sensitivity_calibrations_from_active_worktrees():
    # 1. `or true` tautology padding hides inert axes from AST checks, caught by 1-hop flips
    or_true = """\
domain gram_solve
  law batch_parity
    for is_spd in [false, true]
    for is_batched in [false, true]
    expect matches = is_spd and ((not is_batched) or true)
"""
    rep1 = diagnose_ac(or_true)
    assert rep1["domains"]["gram_solve"]["axis_sensitivity"]["is_batched"]["inert"] is True
    assert any(f["code"] == "INERT_AXIS" and "is_batched" in f["message"] for f in rep1["findings"])

    # 2. Combined-domain evaluation: sibling law with constant fallback must NOT false-alarm INERT_AXIS
    multi_law = """\
domain storage_dispatch
  law fallback_branch
    for mode in ["add"]
    for a in [false, true]
    for b in [false, true]
    expect action = "elementwise_add"
  law active_branch
    for mode in ["rebin"]
    for a in [false, true]
    for b in [false, true]
    expect action = "both" if (a and b) else ("a_only" if a else ("b_only" if b else "none"))
"""
    rep2 = diagnose_ac(multi_law)
    assert not any(f["code"] == "INERT_AXIS" for f in rep2["findings"])
    assert not any(f["code"] == "CONSTANT_LAW" for f in rep2["findings"])

    # 3. Dual-output tuple sensitivity: axis used only by `outcome` (not `flag`) is NOT inert
    dual_out = """\
domain dual_contract
  law elem
    for irregular in [false, true]
    for block in ["s", "d"]
    expect has_irregularity = irregular
    expect outcome = "d_irreg" if (irregular and block == "d") else ("s_irreg" if irregular else ("d_reg" if block == "d" else "s_reg"))
"""
    rep3 = diagnose_ac(dual_out)
    sens = rep3["domains"]["dual_contract"]["axis_sensitivity"]
    assert sens["irregular"]["inert"] is False and sens["block"]["inert"] is False
    assert not any(f["code"] == "INERT_AXIS" for f in rep3["findings"])


def test_per_law_1d_checklist_catches_flat_enum_and_singleton_split():
    flat_enum = """\
domain checklist
  law flat_cases
    for case in ["a", "b", "c"]
    expect out = "x" if case == "a" else "y"
"""
    rep1 = diagnose_ac(flat_enum)
    assert any(f["code"] == "PER_LAW_1D_CHECKLIST" and f["law"] == "flat_cases" for f in rep1["findings"])

    # Per-law singleton split (Vol. 013 scar)
    split_laws = """\
domain optics
  law without_aberration
    for aberration in [false]
    for sensor in ["a", "b"]
    expect status = "sharp" if sensor == "a" else "ok"
  law with_aberration
    for aberration in [true]
    for sensor in ["a", "b"]
    expect status = "blur" if sensor == "a" else "severe"
"""
    rep2 = diagnose_ac(split_laws)
    laws_flagged = {f["law"] for f in rep2["findings"] if f["code"] == "PER_LAW_1D_CHECKLIST"}
    assert laws_flagged == {"without_aberration", "with_aberration"}

    # Genuine 1D numeric mathematical law must NOT be flagged as a 1D checklist!
    math_1d = """\
domain squares
  law sq
    for n in [1, 2, 3, 4]
    expect y = n * n
"""
    rep3 = diagnose_ac(math_1d)
    assert not any(f["code"] == "PER_LAW_1D_CHECKLIST" for f in rep3["findings"])


def test_constant_law_catches_tautology_and_dead_branch_not_valid_partition():
    taut = """\
domain taut
  law always_ok
    for a in ["x", "y"]
    for b in [false, true]
    expect ok = true
"""
    rep_t = diagnose_ac(taut)
    assert any(f["code"] == "CONSTANT_LAW" for f in rep_t["findings"])

    # Valid multi-law regime partition must NOT trigger CONSTANT_LAW
    partition = """\
domain valid_part
  law bad
    for a in [false]
    for b in [false, true]
    expect outcome = "reject"
  law good
    for a in [true]
    for b in [false, true]
    expect outcome = "accept" if b else "partial"
"""
    rep_p = diagnose_ac(partition)
    assert not any(f["code"] == "CONSTANT_LAW" for f in rep_p["findings"])

    # Dead conditional branch inside a law DOES trigger CONSTANT_LAW
    dead_br = """\
domain dead_branch
  law one
    for a in [true]
    for b in [false, true]
    expect outcome = "yes" if (a or b) else "no"
  law two
    for a in [false]
    for b in [false, true]
    expect outcome = "other" if b else "none"
"""
    rep_d = diagnose_ac(dead_br)
    assert any(f["code"] == "CONSTANT_LAW" and f["law"] == "one" for f in rep_d["findings"])


def test_compound_axis_name_and_discrete_int_trap():
    src = """\
domain traps
  law check
    for flag_a_or_b in [0, 1]
    for mode_code in [0, 1, 2]
    expect action = "go" if (flag_a_or_b == 1 and mode_code == 2) else "stop"
"""
    rep = diagnose_ac(src)
    codes = {f["code"] for f in rep["findings"]}
    assert "COMPOUND_AXIS_NAME" in codes
    assert "DISCRETE_INT_TRAP" in codes
    assert "EMPTY_SPACE_HOLES" in codes
    assert rep["hole_stubs"]
    # Every emitted stub must parse cleanly inside the domain
    stub_doc = "domain stub_check\n" + rep["hole_stubs"][0]["stub"]
    dom, laws = parse(stub_doc)
    assert dom == "stub_check" and len(laws) == 1


def test_trivial_conjunction_theater_is_info_only_and_passes_strict():
    src = """\
domain aead_safety
  law gate
    for k in [false, true]
    for n in [false, true]
    for m in [false, true]
    for p in [false, true]
    expect allow = k and n and m and p
"""
    rep = diagnose_ac(src)
    assert rep["verdict"] == "PASS"  # INFO never downgrades PASS to WARN
    assert any(f["code"] == "TRIVIAL_CONJUNCTION_THEATER" and f["severity"] == "INFO" for f in rep["findings"])


def test_posture_calibration_healthy_closed_cube_without_changing_rule_compression():
    from prism.ac import compile_release, rule_compression

    # 3-bool exhaustive dispatch table where raw rule_compression flags MEMORIZING_CHAIN
    src = """\
domain three_way
  law cube
    for a in [false, true]
    for b in [false, true]
    for c in [false, true]
    expect state = "s1" if (a and b and c) else ("s2" if (a and b) else ("s3" if (a and c) else ("s4" if b else ("s5" if c else "s6"))))
"""
    _, laws = parse(src)
    prog = compile_release(laws)
    raw = rule_compression(prog, laws)
    assert raw["outputs"]["state"]["posture"] == "MEMORIZING_CHAIN"

    rep = diagnose_ac(src)
    assert rep["verdict"] == "PASS"
    assert rep["domains"]["three_way"]["outputs"]["state"]["raw_posture"] == "MEMORIZING_CHAIN"
    assert rep["domains"]["three_way"]["outputs"]["state"]["posture"] == "CLOSED_FINITE_TABLE"
    assert any(f["code"] == "POSTURE_CALIBRATION" and f["severity"] == "INFO" for f in rep["findings"])


def test_headroom_warning_on_long_expression():
    # Build a valid expression > 768 chars but <= 1024 chars and <= 150 AST nodes
    long_str = "x" * 760
    src = (
        "domain headroom\n"
        "  law long_expr\n"
        "    for a in [false, true]\n"
        "    for b in [false, true]\n"
        f'    expect out = "{long_str}" if (a and b) else "short"\n'
    )
    rep = diagnose_ac(src)
    assert any(f["code"] == "HEADROOM_WARNING" and f["severity"] == "WARN" for f in rep["findings"])


def test_diagnose_ac_determinism_and_json_serializability():
    r1 = diagnose_ac(MULTI_DOMAIN_GOOD)
    r2 = diagnose_ac(MULTI_DOMAIN_GOOD)
    s1 = json.dumps(r1, default=serial, sort_keys=True, allow_nan=False)
    s2 = json.dumps(r2, default=serial, sort_keys=True, allow_nan=False)
    assert s1 == s2
    txt = format_doctor_report(r1, emit_stubs=True)
    assert "PRISM AC DOCTOR" in txt
    assert "Hole Stubs" in txt


# ---------------------------------------------------------------------------
# 3. Multi-domain CLI commands + --domain selector + fail-closed guards
# ---------------------------------------------------------------------------

def test_multi_domain_cli_all_subcommands(tmp_path, capsys):
    f1 = tmp_path / "multi.ac"
    f1.write_text(MULTI_DOMAIN_CLOSED, encoding="utf-8")

    # check (multi-domain)
    assert cli.main(["check", str(f1)]) == 0
    chk = json.loads(capsys.readouterr().out)
    assert chk["multi_domain"] is True
    assert chk["domain_count"] == 2
    assert set(chk["domains"]) == {"gate_a", "gate_b"}

    # check with --domain yields exact single-domain schema
    assert cli.main(["check", str(f1), "--domain", "gate_a"]) == 0
    chk_one = json.loads(capsys.readouterr().out)
    assert chk_one == {"domain": "gate_a", "laws": 1, "records": 4}

    # observations / compile / probe / matrix / audit (multi-domain)
    assert cli.main(["observations", str(f1)]) == 0
    obs = json.loads(capsys.readouterr().out)
    assert obs["multi_domain"] is True and set(obs["domains"]) == {"gate_a", "gate_b"}

    assert cli.main(["compile", str(f1)]) == 0
    comp = json.loads(capsys.readouterr().out)
    assert comp["multi_domain"] is True and set(comp["domains"]) == {"gate_a", "gate_b"}

    assert cli.main(["probe", str(f1)]) == 0
    prb = json.loads(capsys.readouterr().out)
    assert prb["multi_domain"] is True and set(prb["domains"]) == {"gate_a", "gate_b"}

    assert cli.main(["matrix", str(f1)]) == 0
    mat_txt = capsys.readouterr().out
    assert "# domain gate_a" in mat_txt and "# domain gate_b" in mat_txt

    assert cli.main(["matrix", str(f1), "--json"]) == 0
    mat_js = json.loads(capsys.readouterr().out)
    assert mat_js["multi_domain"] is True

    assert cli.main(["audit", str(f1)]) == 0
    aud_txt = capsys.readouterr().out
    assert "domain=gate_a" in aud_txt and "domain=gate_b" in aud_txt

    assert cli.main(["audit", str(f1), "--json"]) == 0
    aud_js = json.loads(capsys.readouterr().out)
    assert aud_js["multi_domain"] is True and aud_js["domain_count"] == 2

    # diff multi-domain (with an added domain)
    f2 = tmp_path / "multi_v2.ac"
    f2.write_text(
        MULTI_DOMAIN_CLOSED
        + "\ndomain gate_c\n  law c\n    for p in [false, true]\n    for q in [false, true]\n    expect z = p or q\n",
        encoding="utf-8",
    )
    assert cli.main(["diff", str(f1), str(f2), "--json"]) == 0
    diff_js = json.loads(capsys.readouterr().out)
    assert diff_js["multi_domain"] is True
    assert diff_js["added_domains"] == ["gate_c"]
    assert set(diff_js["domains"]) == {"gate_a", "gate_b"}

    assert cli.main(["diff", str(f1), str(f2)]) == 0
    diff_txt = capsys.readouterr().out
    assert "PRISM AC DIFF (multi-domain)" in diff_txt
    assert "+ domain gate_c" in diff_txt

    # run / codegen / learn MUST fail closed when --domain omitted on multi-domain file
    assert cli.main(["run", str(f1), json.dumps({"x": True, "y": False})]) == 1
    err_run = capsys.readouterr().err
    assert "gate_a" in err_run and "gate_b" in err_run and "--domain" in err_run

    assert cli.main(["codegen", str(f1), "--lang", "python"]) == 1
    err_cg = capsys.readouterr().err
    assert "gate_a" in err_cg and "--domain" in err_cg

    # run / codegen succeed with --domain
    assert cli.main(["run", str(f1), "--domain", "gate_a", json.dumps({"x": True, "y": False})]) == 0
    assert json.loads(capsys.readouterr().out) == {"out": "x_only"}

    assert cli.main(["codegen", str(f1), "--domain", "gate_a", "--lang", "python", "--json"]) == 0
    cg_js = json.loads(capsys.readouterr().out)
    assert cg_js["domain"] == "gate_a"

    # unknown --domain fails closed listing valid domains
    assert cli.main(["check", str(f1), "--domain", "nonexistent"]) == 1
    err_unk = capsys.readouterr().err
    assert "gate_a" in err_unk and "gate_b" in err_unk


def test_doctor_cli_exit_codes_strict_and_unknown_domain(tmp_path, capsys):
    # Clean closed contract -> PASS -> exit 0 even with --strict
    good_f = tmp_path / "good.ac"
    good_f.write_text(MULTI_DOMAIN_CLOSED, encoding="utf-8")
    assert cli.main(["doctor", str(good_f), "--strict"]) == 0
    out_good = capsys.readouterr().out
    assert "verdict=PASS" in out_good

    # Contract with WARN (holes) -> exit 0 normally, exit 1 under --strict
    warn_f = tmp_path / "warn.ac"
    warn_f.write_text(MULTI_DOMAIN_GOOD, encoding="utf-8")
    assert cli.main(["doctor", str(warn_f), "--emit-stubs"]) == 0
    out_warn = capsys.readouterr().out
    assert "verdict=WARN" in out_warn
    assert "law fill_rate_limit_1" in out_warn
    assert cli.main(["doctor", str(warn_f), "--strict"]) == 1
    capsys.readouterr()

    # Syntax FAIL -> exit 1 always
    bad_f = tmp_path / "bad.ac"
    bad_f.write_text("domain broken\nlaw x\n  for a in [1, 2]\n  expect y = 0.5\n", encoding="utf-8")
    assert cli.main(["doctor", str(bad_f), "--json"]) == 1
    bad_js = json.loads(capsys.readouterr().out)
    assert bad_js["verdict"] == "FAIL"
    assert "1/2" in bad_js["findings"][0]["fix"]

    # Unknown --domain -> FAIL (exit 1)
    assert cli.main(["doctor", str(good_f), "--domain", "missing", "--json"]) == 1
    unk_js = json.loads(capsys.readouterr().out)
    assert unk_js["verdict"] == "FAIL"
    assert unk_js["findings"][0]["code"] == "UNKNOWN_DOMAIN"


def test_doctor_fails_closed_on_tampered_learned_dir(tmp_path, capsys):
    src = tmp_path / "s.ac"
    src.write_text(
        "domain d\nlaw l1\n  for x in [1, 2, 3]\n  expect y = x + 1\n"
        "law l2\n  for x in [4, 5]\n  expect y = x * 2\n",
        encoding="utf-8",
    )
    ev = tmp_path / "ev.json"
    ev.write_text(json.dumps([{"inputs": {"x": 1}, "expected": {"y": 2}}, {"inputs": {"x": 4}, "expected": {"y": 8}}]))
    out_dir = tmp_path / "learned"
    assert cli.main(["learn", str(src), "--base", "1", "--evidence", str(ev), "--output", str(out_dir)]) == 0
    capsys.readouterr()
    assert cli.main(["doctor", str(out_dir), "--json"]) == 0
    capsys.readouterr()
    # Tamper with proposed.ac -> doctor MUST fail closed
    (out_dir / "proposed.ac").write_text("domain d\nlaw tampered\n  for x in [1, 2]\n  expect y = x\n")
    assert cli.main(["doctor", str(out_dir)]) == 1
    assert "changed" in capsys.readouterr().err


def test_prism_ac_module_imports_are_strictly_acyclic():
    ac_dir = Path(__file__).resolve().parents[1] / "prism" / "ac"
    mods = {p.stem: p for p in sorted(ac_dir.glob("*.py"))}
    graph = {m: set() for m in mods}
    for name, path in mods.items():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 1:
                if node.module:
                    target = node.module.split(".")[0]
                    if target in graph and target != name:
                        graph[name].add(target)
                else:
                    for alias in node.names:
                        if alias.name in graph and alias.name != name:
                            graph[name].add(alias.name)
    # Standard 3-color DFS cycle check
    color = {m: 0 for m in graph}

    def dfs(u):
        color[u] = 1
        for v in sorted(graph[u]):
            assert color[v] != 1, f"Import cycle detected involving {u} -> {v}"
            if color[v] == 0:
                dfs(v)
        color[u] = 2

    for m in sorted(graph):
        if color[m] == 0:
            dfs(m)
