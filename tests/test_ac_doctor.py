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
            '(mode == "a" or mode == "b")',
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


# ---------------------------------------------------------------------------
# 4. Round-1 DHSPL (#19) & Tick-4 (#21) regression tests
# ---------------------------------------------------------------------------

def test_axis_sensitivity_ignores_rows_missing_axis():
    # Defect #1: rows missing `b` must not contaminate `b`'s 1-hop context buckets
    src = """\
domain partial_axis
  law base
    for a in [1, 2]
    expect out = 10
  law extra
    for a in [1, 2]
    for b in [false, true]
    expect out = 20
"""
    _, laws = parse(src)
    sens = axis_sensitivity(laws)
    assert sens["b"] == {"values": 2, "pairs": 2, "flips": 0, "flip_rate": 0.0, "inert": True}
    rep = diagnose_ac(src)
    assert any(f["code"] == "INERT_AXIS" and "`b`" in f["message"] for f in rep["findings"])


def test_axis_sensitivity_large_partial_outputs_no_cross_keyset_blindspot():
    # Defect #2: m > 64 with differing output keysets must not drop cross-keyset flips
    lo_vals = ", ".join(str(i) for i in range(35))
    hi_vals = ", ".join(str(i) for i in range(35, 70))
    src = (
        "domain large_partial\n"
        f"  law lo\n    for x in [{lo_vals}]\n    expect a = 0\n"
        f"  law hi\n    for x in [{hi_vals}]\n    expect a = 1\n    expect b = 1\n"
    )
    _, laws = parse(src)
    sens = axis_sensitivity(laws)
    assert sens["x"]["pairs"] == 70 * 69 // 2
    assert sens["x"]["flips"] == 35 * 35
    assert sens["x"]["inert"] is False

    # Partial observation where shared output `a` never changes value MUST report 0 flips (inert),
    # never counting an unshared output key `b` as a fake flip.
    src2 = """\
domain partial_no_flip
  law both_x
    for x in [0, 1]
    expect a = true
  law extra_b
    given x = 1
    expect b = false
"""
    _, laws2 = parse(src2)
    sens2 = axis_sensitivity(laws2)
    assert sens2["x"]["pairs"] == 1 and sens2["x"]["flips"] == 0 and sens2["x"]["inert"] is True

    # Disjoint partial outputs (`x=0 -> {a}`, `x=1 -> {b}`) share no output keys -> 0 pairs, 0 flips
    src3 = """\
domain disjoint_partial
  law zero
    given x = 0
    expect a = true
  law one
    given x = 1
    expect b = false
"""
    _, laws3 = parse(src3)
    sens3 = axis_sensitivity(laws3)
    assert sens3["x"]["pairs"] == 0 and sens3["x"]["flips"] == 0

    # High-cardinality (>64 unique signatures) partial-output bucket still detects real flips cleanly
    hi_vals_a = ", ".join(str(i) for i in range(70))
    hi_vals_b = ", ".join(str(i) for i in range(35, 70))
    src4 = (
        "domain high_card_partial\n"
        f"  law a_vals\n    for x in [{hi_vals_a}]\n    expect a = x\n"
        f"  law b_vals\n    for x in [{hi_vals_b}]\n    expect b = x * 2\n"
    )
    _, laws4 = parse(src4)
    sens4 = axis_sensitivity(laws4)
    assert sens4["x"]["pairs"] > 0 and sens4["x"]["flips"] > 0 and sens4["x"]["inert"] is False


def test_diagnose_where_before_for_two_pass_pinpoints_real_error():
    # Defect #3: `where` written before `for` must not mask a later error on line 5
    src = (
        "domain p1\n"
        "  law l1\n"
        "    where x > 0\n"
        "    for x in [1, 2]\n"
        "    expect y = 0.5\n"
    )
    rep = diagnose_ac(src)
    assert rep["verdict"] == "FAIL"
    f = rep["findings"][0]
    assert f["line"] == 5
    assert "(1/2)" in f["fix"]


def test_1d_numeric_predicate_not_flagged_as_1d_checklist():
    # Defect #4: 1D numeric ordered threshold predicate is NOT a non-numeric checklist
    src = """\
domain p4
  law threshold
    for x in [-2, -1, 0, 1, 2]
    expect positive = x > 0
"""
    rep = diagnose_ac(src)
    assert not any(f["code"] == "PER_LAW_1D_CHECKLIST" for f in rep["findings"])


def test_constant_law_singleton_partial_and_both_branches_executed_and_companion_info():
    # Defect #5a: output observed only ONCE must not be flagged as constant
    src_single = """\
domain single_obs
  law l1
    given x = 0
    expect a = true
  law l2
    given x = 1
    expect b = false
"""
    rep_s = diagnose_ac(src_single)
    assert not any(f["code"] == "CONSTANT_LAW" for f in rep_s["findings"])

    # Defect #5b: IfExp where BOTH branches execute (yielding same output) is NOT a dead branch
    src_both = """\
domain abs_sym
  law sym
    for x in [-1, 1]
    expect y = x if x > 0 else -x
  law two
    given x = 2
    expect y = 2
"""
    rep_b = diagnose_ac(src_both)
    assert not any(f["code"] == "CONSTANT_LAW" for f in rep_b["findings"])

    # #21 item 2: companion universal safety invariant alongside varying output -> INFO (not WARN)
    src_comp = """\
domain parser_safety
  law parse_case
    for kind in ["iso", "leap"]
    for mod in ["prev", "next"]
    expect valid_offset = kind == "iso" and mod == "next"
    expect crashes_value_error = false
"""
    rep_c = diagnose_ac(src_comp)
    const_f = [f for f in rep_c["findings"] if f["code"] == "CONSTANT_LAW"]
    assert len(const_f) == 1
    assert const_f[0]["severity"] == "INFO"
    assert rep_c["verdict"] == "PASS"


def test_posture_calibration_requires_full_per_output_coverage():
    # Defect #6: partial output `y` (fewer rows than full cube) must not be promoted to CLOSED_FINITE_TABLE
    src = """\
domain partial_posture
  law a_only
    for a in [false, true]
    for b in [false, true]
    for c in [false, true]
    where a
    expect z = "z1" if (b and c) else ("z2" if b else ("z3" if c else "z4"))
    expect y = "y1" if (b and c) else ("y2" if b else ("y3" if c else "y4"))
  law not_a
    for a in [false]
    for b in [false, true]
    for c in [false, true]
    expect z = "z5" if (b and c) else ("z6" if b else ("z7" if c else "z8"))
"""
    rep = diagnose_ac(src)
    outs = rep["domains"]["partial_posture"]["outputs"]
    assert outs["z"]["posture"] == "CLOSED_FINITE_TABLE"
    assert outs["y"]["posture"] != "CLOSED_FINITE_TABLE"


def test_hole_stubs_avoid_existing_law_name_collision_and_keep_unicode():
    # Defect #7: existing `fill_gap_1` must not collide with generated stub name; non-ASCII stays unescaped
    src = """\
domain gap
  law fill_gap_1
    for x in [1, 3]
    for label in ["café"]
    expect y = x * 2
"""
    rep = diagnose_ac(src)
    stub_names = [s["law_name"] for s in rep["hole_stubs"]]
    assert stub_names and "fill_gap_1" not in stub_names
    assert stub_names[0] == "fill_gap_2"
    assert "café" in rep["hole_stubs"][0]["stub"]
    assert "\\u00e9" not in rep["hole_stubs"][0]["stub"]
    # Paste stub right back into original contract -> parses with 0 duplicate-law errors
    combined = src + "\n" + rep["hole_stubs"][0]["stub"]
    dom, laws = parse(combined)
    assert dom == "gap" and len(laws) == 2


def test_rewrite_accuracy_and_ifexp_test_ordering_skip():
    # Defect #8a: parenthesized fraction `(1/2)`, non-finite float `1e999` doesn't fabricate `1/2`
    rep_frac = diagnose_ac("domain d\nlaw a\n  for x in [1, 2]\n  expect y = 4 / 0.5\n")
    assert "(1/2)" in rep_frac["findings"][0]["fix"]

    rep_inf = diagnose_ac("domain d\nlaw a\n  for x in [1, 2]\n  expect y = 1e999\n")
    assert "Non-finite" in rep_inf["findings"][0]["message"]
    assert "Rewrite `inf` as exact" not in rep_inf["findings"][0]["fix"]

    # Defect #8b: parenthesized lhs on `in [...]` and no silent truncation of >4 items
    rep_in = diagnose_ac(
        "domain d\nlaw a\n  for f in [false, true]\n  expect y = (1 if f else 2) in [1, 2, 3, 4, 5]\n"
    )
    fix_in = rep_in["findings"][0]["fix"]
    assert "(1 if f else 2) == 1" in fix_in and "== 5" in fix_in

    # Defect #8c: IfExp.test inside `>` does NOT suppress DISCRETE_INT_TRAP on `mode`
    rep_ord = diagnose_ac(
        "domain d\nlaw a\n  for mode in [0, 1]\n  for flag in [false, true]\n  expect ok = ((10 if mode == 0 else 20) > 15) and flag\n"
    )
    trap_f = [f for f in rep_ord["findings"] if f["code"] == "DISCRETE_INT_TRAP"]
    assert len(trap_f) == 1
    assert "mode == 1" in trap_f[0]["fix"]


def test_line_numbers_default_conflict_dup_law_reserved_key_empty_domain_where():
    # Defect #9a: DEFAULT_CONFLICT points to the offending default line
    rep_def = diagnose_ac(
        "domain d\nlaw l1\n  for x in [1, 2]\n  default x = 1\n  expect y = x\n"
        "law l2\n  for x in [3, 4]\n  default x = 2\n  expect y = x\n"
    )
    assert rep_def["findings"][0]["code"] == "DEFAULT_CONFLICT"
    assert rep_def["findings"][0]["line"] == 8

    # Defect #9b: duplicate law with extra spaces points to first duplicate (hits[1])
    rep_dup = diagnose_ac(
        "domain d\nlaw dup\n  for x in [1]\n  expect y = x\n"
        "law  dup\n  for x in [2]\n  expect y = x\n"
        "law dup\n  for x in [3]\n  expect y = x\n"
    )
    assert rep_dup["findings"][0]["line"] == 5

    # Defect #9c: `for True in [0, 1]` does not suggest reserved `true`
    rep_res = diagnose_ac("domain d\nlaw a\n  for True in [0, 1]\n  expect y = 1\n")
    assert "`is_true`" in rep_res["findings"][0]["fix"]

    # Defect #9d: empty domain gives actionable law suggestion
    rep_empty = diagnose_ac("domain empty_dom\n")
    assert "no `law` blocks" in rep_empty["findings"][0]["message"]

    # Defect #9e: `where needs a Boolean` points to the exact `where` line
    rep_where = diagnose_ac("domain d\nlaw a\n  for x in [1, 2]\n  where x + 1\n  expect y = x\n")
    assert rep_where["findings"][0]["line"] == 4


def test_cli_diff_domain_on_added_or_removed_domain_and_module_entrypoint(tmp_path, capsys):
    # Defect #10: `diff --domain` on an added or removed domain works cleanly; missing from both fails closed
    f1 = tmp_path / "v1.ac"
    f2 = tmp_path / "v2.ac"
    f1.write_text(MULTI_DOMAIN_CLOSED, encoding="utf-8")
    f2.write_text(
        MULTI_DOMAIN_CLOSED
        + "\ndomain gate_new\n  law n\n    for p in [false, true]\n    for q in [false, true]\n    expect z = p or q\n",
        encoding="utf-8",
    )
    assert cli.main(["diff", str(f1), str(f2), "--domain", "gate_new", "--json"]) == 0
    js_add = json.loads(capsys.readouterr().out)
    assert js_add == {"multi_domain": True, "added_domains": ["gate_new"], "removed_domains": [], "domains": {}}

    assert cli.main(["diff", str(f2), str(f1), "--domain", "gate_new"]) == 0
    txt_rem = capsys.readouterr().out
    assert "- domain gate_new" in txt_rem

    assert cli.main(["diff", str(f1), str(f2), "--domain", "absent_in_both"]) == 1
    assert "unknown domain" in capsys.readouterr().err

    # #21 item 1: `python -m prism.ac.cli doctor ...` executes main() and emits output
    import subprocess
    import sys

    proc = subprocess.run(
        [sys.executable, "-m", "prism.ac.cli", "doctor", str(f1), "--json"],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    out_js = json.loads(proc.stdout)
    assert out_js["verdict"] == "PASS" and out_js["summary"]["domains"] == 2


def test_round2_dhspl_regressions(tmp_path, capsys):
    # #24 #1: `diff --domain target` must NOT parse/compile an unrelated broken sibling domain
    broken_v1 = tmp_path / "broken_v1.ac"
    broken_v2 = tmp_path / "broken_v2.ac"
    broken_v1.write_text(
        "domain target\n  law a\n    for x in [false, true]\n    for y in [false, true]\n    expect out = x and y\n"
        "domain unrelated_broken\n  law no_expect\n    for z in [1, 2]\n",
        encoding="utf-8",
    )
    broken_v2.write_text(
        "domain target\n  law a\n    for x in [false, true]\n    for y in [false, true]\n    expect out = x or y\n"
        "domain unrelated_broken\n  law also_broken\n    for z in [1, 2]\n",
        encoding="utf-8",
    )
    assert cli.main(["diff", str(broken_v1), str(broken_v2), "--domain", "target", "--json"]) == 0
    diff_js = json.loads(capsys.readouterr().out)
    assert diff_js["old_domain"] == "target" and "out" in diff_js["formulas"]["changed"]

    # #24 #3: Exact float token extraction preserves 9007199254740993.0 without float rounding
    rep_bigf = diagnose_ac("domain d\nlaw a\n  for x in [1, 2]\n  expect y = 9007199254740993.0\n")
    assert "9007199254740993" in rep_bigf["findings"][0]["fix"]
    assert "9007199254740992" not in rep_bigf["findings"][0]["fix"]

    # #24 #4: `in [...]` rewrite wrapped in outer parens for precedence safety
    rep_in = diagnose_ac(
        "domain d\nlaw a\n  for enabled in [false, true]\n  for x in [1, 2, 3]\n  expect ok = enabled and x in [1, 2]\n"
    )
    assert "(x == 1 or x == 2)" in rep_in["findings"][0]["fix"]

    # #24 #5: `abs(x if flag else z)` parenthesizes complex IfExp arg in rewrite
    rep_abs = diagnose_ac(
        "domain d\nlaw a\n  for flag in [false, true]\n  for x in [-1, 1]\n  for z in [-2, 2]\n  expect y = abs(x if flag else z)\n"
    )
    assert "((x if flag else z) if (x if flag else z) >= 0" in rep_abs["findings"][0]["fix"]

    # #24 #6: multi-`where` points to the actual non-Boolean `where` line (line 5, not line 4)
    rep_w = diagnose_ac(
        "domain d\nlaw a\n  for x in [1, 2]\n  where x > 0\n  where x + 1\n  expect y = x\n"
    )
    assert rep_w["findings"][0]["line"] == 5

    # #24 #7: `_has_dead_ifexp_branch` detects dead branch inside `IfExp.test`
    rep_dt = diagnose_ac(
        "domain d\nlaw a\n  for x in [0, 1]\n  expect y = 0 if (x == 0 if x < 2 else false) else 0\n"
        "law b\n  given x = 2\n  expect y = 1\n"
    )
    assert any(f["code"] == "CONSTANT_LAW" and f["law"] == "a" for f in rep_dt["findings"])

    # #24 #8: `[0, 1]` hint mentions `!= 0` / `!= 1`
    rep_01 = diagnose_ac(
        "domain d\nlaw a\n  for flag in [0, 1]\n  for other in [false, true]\n  expect ok = (flag != 0) and other\n"
    )
    trap = [f for f in rep_01["findings"] if f["code"] == "DISCRETE_INT_TRAP"]
    assert trap and "flag != 0" in trap[0]["fix"] and "flag != 1" in trap[0]["fix"]


def test_round3_dhspl_regressions(tmp_path, capsys):
    # #26 #1: Exact O(m*K) partial-observation sensitivity (65 distinct values -> exact 1024/2080)
    b_vals = ", ".join(str(i) for i in range(33))
    c_vals = ", ".join(str(i) for i in range(33, 65))
    src = (
        "domain exact_partial\n"
        f"  law ab\n    for x in [{b_vals}]\n    expect a = 0\n    expect b = x\n"
        f"  law ac\n    for x in [{c_vals}]\n    expect a = 0\n    expect c = x\n"
    )
    _, laws = parse(src)
    sens = axis_sensitivity(laws)
    assert sens["x"]["pairs"] == 2080
    assert sens["x"]["flips"] == 1024
    assert sens["x"]["inert"] is False

    # #26 #2: Multi-`where` attribution beyond 64 combinations pinpoints line 6 (second `where`)
    src_w = (
        "domain multi_where\n"
        "  law big\n"
        "    for x in [0, 1, 2, 3, 4, 5, 6, 7, 8]\n"
        "    for y in [0, 1, 2, 3, 4, 5, 6, 7]\n"
        "    where x >= 0\n"
        "    where true if x < 8 else 1\n"
        "    expect out = x + y\n"
    )
    rep_w = diagnose_ac(src_w)
    assert rep_w["findings"][0]["line"] == 6

    # #26 #3: `in [...]` element parens on complex IfExp element
    rep_in_e = diagnose_ac(
        "domain d\nlaw a\n  for flag in [false, true]\n  for x in [false, true]\n  expect ok = x in [true if flag else false]\n"
    )
    assert "(x == (true if flag else false))" in rep_in_e["findings"][0]["fix"]

    # #26 #4: Chained comparison outer parens preserve `not` precedence
    rep_ch = diagnose_ac(
        "domain d\nlaw a\n  for x in [0, 5, 10]\n  expect ok = not 0 < x < 10\n"
    )
    assert "(0 < x and x < 10)" in rep_ch["findings"][0]["fix"]

    # #26 #5: `abs(9007199254740993.0)` preserves exact float token without rounding
    rep_abs_f = diagnose_ac("domain d\nlaw a\n  for x in [1, 2]\n  expect y = abs(9007199254740993.0)\n")
    assert "9007199254740993.0" in rep_abs_f["findings"][0]["fix"]
    assert "9007199254740992" not in rep_abs_f["findings"][0]["fix"]

    # #26 #6: `doctor <learned_dir> --domain nonexistent --json` emits structured UNKNOWN_DOMAIN JSON
    src_f = tmp_path / "s.ac"
    src_f.write_text(
        "domain d\nlaw l1\n  for x in [1, 2, 3]\n  expect y = x + 1\n"
        "law l2\n  for x in [4, 5]\n  expect y = x * 2\n",
        encoding="utf-8",
    )
    ev_f = tmp_path / "ev.json"
    ev_f.write_text(json.dumps([{"inputs": {"x": 1}, "expected": {"y": 2}}, {"inputs": {"x": 4}, "expected": {"y": 8}}]))
    out_dir = tmp_path / "learned_unk"
    assert cli.main(["learn", str(src_f), "--base", "1", "--evidence", str(ev_f), "--output", str(out_dir)]) == 0
    capsys.readouterr()
    assert cli.main(["doctor", str(out_dir), "--domain", "nonexistent", "--json"]) == 1
    unk_js = json.loads(capsys.readouterr().out)
    assert unk_js["verdict"] == "FAIL" and unk_js["findings"][0]["code"] == "UNKNOWN_DOMAIN"


def test_round4_dhspl_regressions():
    # #30 #1: Unary `not` inside `in [...]` is parenthesized
    rep_not = diagnose_ac(
        "domain d\nlaw a\n  for flag in [false, true]\n  for other in [false, true]\n  expect ok = flag in [not other]\n"
    )
    assert "(flag == (not other))" in rep_not["findings"][0]["fix"]

    # #30 #2: Chained comparison preserves exact source float tokens without ast.unparse rounding
    rep_ch_f = diagnose_ac(
        "domain d\nlaw a\n  for x in [0, 1]\n  expect ok = 0.10000000000000001 <= x < 1\n"
    )
    assert "(0.10000000000000001 <= x and x < 1)" in rep_ch_f["findings"][0]["fix"]

    # #30 #3: Multi-`where` pinpoints exact offending line on both ZeroDivisionError and non-Boolean `where`
    rep_mw = diagnose_ac(
        "domain d\nlaw a\n  for x in [0, 1]\n  where x != 0\n  where 1 / x\n  expect out = x\n"
    )
    assert rep_mw["findings"][0]["line"] == 5

    rep_mw2 = diagnose_ac(
        "domain d\nlaw a\n  for x in [0, 1]\n  where x != 0\n  where (1 / x) if x != 0 else true\n  expect out = x\n"
    )
    assert rep_mw2["findings"][0]["line"] == 5
    assert "Boolean" in rep_mw2["findings"][0]["fix"]

    # #33: `expect` must NOT be evaluated on rows filtered out by `where` during ZeroDivisionError scan
    rep_mw3 = diagnose_ac(
        "domain d\nlaw example\n  for x in [0, 1]\n  where x != 0\n  where 1 / (1 - x) > 0\n  expect y = 1 / x\n"
    )
    assert rep_mw3["findings"][0]["line"] == 5
    assert "where" in rep_mw3["findings"][0]["fix"]

    # #36: `_looks_str` on `+` only fires when `reason` is `"arithmetic needs numbers"` (never masks ZeroDivisionError)
    rep_str_mask = diagnose_ac(
        'domain demo\nlaw sample\n  for x in [0, 1, 2]\n  where x > 0\n  expect adjusted = (x if x > 0 else "missing") + 1\n  expect ratio = 1 / (x - 2)\n'
    )
    assert rep_str_mask["findings"][0]["line"] == 6
    assert "Division by zero" in rep_str_mask["findings"][0]["fix"]

    # #39: Runtime attribution pinpoints exact throwing `"a" + "b"` on line 6 instead of reachable-numeric line 5
    rep_str_exact = diagnose_ac(
        'domain demo\nlaw example\n  for x in [0, 1]\n  where x == 1\n  expect good = (x if x == 1 else "skip") + 1\n  expect bad = "a" + "b"\n'
    )
    assert rep_str_exact["findings"][0]["line"] == 6
    assert "String concatenation" in rep_str_exact["findings"][0]["message"]

    # #43: Exact runtime str-add inspection ignores untaken `"free"` branch when `- discount` fails on `null`
    rep_untaken = diagnose_ac(
        'domain demo\nlaw amt\n  given rush = true\n  given discount = null\n  expect amount = 100 + (5 if rush else "free") - discount\n'
    )
    assert rep_untaken["findings"][0]["line"] == 5
    assert "String concatenation" not in rep_untaken["findings"][0]["message"]
    assert "works on numbers only" in rep_untaken["findings"][0]["fix"]


def test_slice4a_precision_lints_and_exemptions():
    # 1. DISJOINT_GRAB_BAG_DOMAIN: fires on disconnected law groups (2 and 3 groups)
    grab_bag = (
        "domain mixed_utils\n"
        "  law auth_check\n"
        "    for has_token in [false, true]\n"
        "    for is_admin in [false, true]\n"
        '    expect auth_out = "admin" if (has_token and is_admin) else ("user" if has_token else "deny")\n'
        "  law cache_check\n"
        "    for is_warm in [false, true]\n"
        "    for is_fresh in [false, true]\n"
        '    expect cache_out = "hit" if (is_warm and is_fresh) else ("stale" if is_warm else "miss")\n'
    )
    rep_gb = diagnose_ac(grab_bag)
    gb_hits = [f for f in rep_gb["findings"] if f["code"] == "DISJOINT_GRAB_BAG_DOMAIN"]
    assert len(gb_hits) == 1 and gb_hits[0]["severity"] == "WARN"
    assert "[auth_check]" in gb_hits[0]["message"] and "[cache_check]" in gb_hits[0]["message"]

    # Transitive connection via bridge law -> 1 connected component (zero false alarm)
    connected = (
        "domain linked_chain\n"
        "  law part_a\n"
        "    for x in [false, true]\n"
        "    expect out_a = x\n"
        "  law part_b\n"
        "    for y in [false, true]\n"
        "    expect out_b = y\n"
        "  law bridge\n"
        "    for x in [false, true]\n"
        "    for y in [false, true]\n"
        "    expect out_ab = x and y\n"
    )
    rep_conn = diagnose_ac(connected)
    assert not any(f["code"] == "DISJOINT_GRAB_BAG_DOMAIN" for f in rep_conn["findings"])

    # 2. CONSTANT_LAW: same-law / co-occurring-row sibling scoping (#74 crosshair / #75 dolma)
    masked_const = (
        "domain qualname_and_options\n"
        "  law load_by_qualname\n"
        '    for mod_state in ["ok", "missing", "bad_syntax"]\n'
        "    for has_attr in [false, true]\n"
        '    expect raises_nf = (mod_state == "missing")\n'
        '    expect raises_imp = (mod_state == "bad_syntax")\n'
        "    expect safe_guard = true\n"
        "  law collect_options\n"
        "    for has_name in [false, true]\n"
        "    for in_sys in [false, true]\n"
        "    expect raises_err = false\n"
        "    expect returns_set = true\n"
    )
    rep_mc = diagnose_ac(masked_const)
    assert any(f["code"] == "DISJOINT_GRAB_BAG_DOMAIN" for f in rep_mc["findings"])
    const_by_msg = {f["message"]: f["severity"] for f in rep_mc["findings"] if f["code"] == "CONSTANT_LAW"}
    assert any("`safe_guard`" in m and sev == "INFO" for m, sev in const_by_msg.items())
    assert any("`raises_err`" in m and sev == "WARN" for m, sev in const_by_msg.items())
    assert any("`returns_set`" in m and sev == "WARN" for m, sev in const_by_msg.items())

    # Partial-observation sibling laws sharing exact same x rows keep companion invariant as INFO
    partial_obs = (
        "domain partial_companion\n"
        "  law safety_layer\n"
        "    for a in [false, true]\n"
        "    for b in [false, true]\n"
        "    expect never_crashes = true\n"
        "  law outcome_layer\n"
        "    for a in [false, true]\n"
        "    for b in [false, true]\n"
        '    expect route = "both" if (a and b) else ("a" if a else ("b" if b else "none"))\n'
    )
    rep_po = diagnose_ac(partial_obs)
    po_const = [f for f in rep_po["findings"] if f["code"] == "CONSTANT_LAW"]
    assert len(po_const) == 1 and po_const[0]["severity"] == "INFO"

    # 3. PER_LAW_1D_CHECKLIST shared-axis-set sibling exemption:
    # (a) Vol. 036 Linear B 2x2 + 1x2 overflow split -> EXEMPTED (0 PER_LAW_1D_CHECKLIST)
    linear_b_split = (
        "domain pylos_ta641\n"
        "  law tripod_and_handled\n"
        '    for clause in ["tripod", "handled"]\n'
        '    for lens in ["greek", "unicode"]\n'
        '    expect out = ("t_gr" if lens == "greek" else "t_uc") if clause == "tripod" else ("h_gr" if lens == "greek" else "h_uc")\n'
        "  law handleless_overflow\n"
        '    for clause in ["handleless"]\n'
        '    for lens in ["greek", "unicode"]\n'
        '    expect out = "hl_gr" if lens == "greek" else "hl_uc"\n'
    )
    rep_lb = diagnose_ac(linear_b_split)
    assert rep_lb["verdict"] == "PASS"
    assert not any(f["code"] == "PER_LAW_1D_CHECKLIST" for f in rep_lb["findings"])

    # (b) Vol. 013 Hubble double singleton split (neither law varies >=2 axes) -> STILL FLAGGED
    hubble_split = (
        "domain psf\n"
        "  law aberrated_only\n"
        "    for aberrated in [true]\n"
        '    for mode in ["bright", "spec", "faint"]\n'
        '    expect out = "core" if mode == "bright" else ("loss" if mode == "spec" else "blocked")\n'
        "  law clean_only\n"
        "    for aberrated in [false]\n"
        '    for mode in ["bright", "spec", "faint"]\n'
        '    expect out = "design_psf"\n'
    )
    rep_hb = diagnose_ac(hubble_split)
    hb_1d = {f["law"] for f in rep_hb["findings"] if f["code"] == "PER_LAW_1D_CHECKLIST"}
    assert hb_1d == {"aberrated_only", "clean_only"}

    # (c) Flat 1-axis law (len(axis_set) == 1) -> STILL FLAGGED
    flat_1d = (
        "domain flat_members\n"
        "  law member_kind_list\n"
        '    for member_kind in ["alpha", "beta", "gamma"]\n'
        '    expect tag = "a" if member_kind == "alpha" else ("b" if member_kind == "beta" else "g")\n'
    )
    rep_flat = diagnose_ac(flat_1d)
    assert any(f["code"] == "PER_LAW_1D_CHECKLIST" for f in rep_flat["findings"])

    # (d) Inert pinned-column bypass attempt -> STILL FLAGGED (pinned axis is inert)
    inert_bypass = (
        "domain inert_bypass_try\n"
        "  law main_2d\n"
        '    for dead_col in ["d1", "d2"]\n'
        '    for mode in ["m1", "m2"]\n'
        '    expect out = "x" if mode == "m1" else "y"\n'
        "  law slice_1d\n"
        '    for dead_col in ["d3"]\n'
        '    for mode in ["m1", "m2"]\n'
        '    expect out = "x" if mode == "m1" else "y"\n'
    )
    rep_ib = diagnose_ac(inert_bypass)
    assert any(f["code"] == "INERT_AXIS" for f in rep_ib["findings"])
    assert any(
        f["code"] == "PER_LAW_1D_CHECKLIST" and f["law"] == "slice_1d"
        for f in rep_ib["findings"]
    )

    # #144 #1: Cross-law CONSTANT_LAW masking (Law A has no varying sibling even though Law B does) -> WARN
    cross_law_const = (
        "domain cross_const\n"
        "  law a\n"
        "    for x in [0, 1]\n"
        "    expect safe = x < 2\n"
        "  law b\n"
        "    for x in [2, 3]\n"
        "    expect safe = true\n"
        "    expect changed = x == 3\n"
    )
    rep_cl = diagnose_ac(cross_law_const)
    cl_hits = [f for f in rep_cl["findings"] if f["code"] == "CONSTANT_LAW"]
    assert cl_hits and all(f["severity"] == "WARN" for f in cl_hits)

    # Single-row laws sharing a varying companion sibling across co_rows stay INFO
    singleton_companion = (
        "domain singleton_comp\n"
        "  law a\n"
        "    given x = 0\n"
        "    expect safe = true\n"
        '    expect mode = "low"\n'
        "  law b\n"
        "    given x = 1\n"
        "    expect safe = true\n"
        '    expect mode = "high"\n'
    )
    rep_sc = diagnose_ac(singleton_companion)
    sc_hits = [f for f in rep_sc["findings"] if f["code"] == "CONSTANT_LAW"]
    assert len(sc_hits) == 1 and sc_hits[0]["severity"] == "INFO"

    # #144 #2: Inert axis in sibling law cannot manufacture a fake 2D sibling for PER_LAW_1D_CHECKLIST exemption
    fake_2d_inert = (
        "domain fake_2d\n"
        "  law a\n"
        '    for mode in ["a", "b"]\n'
        "    for flag in [false]\n"
        "    for pad in [false]\n"
        '    expect out = mode == "a"\n'
        "  law b\n"
        '    for mode in ["a", "b"]\n'
        "    for flag in [true]\n"
        "    for pad in [false, true]\n"
        '    expect out = mode == "b"\n'
    )
    rep_f2d = diagnose_ac(fake_2d_inert)
    assert any(f["code"] == "INERT_AXIS" for f in rep_f2d["findings"])
    assert any(
        f["code"] == "PER_LAW_1D_CHECKLIST" and f["law"] == "a"
        for f in rep_f2d["findings"]
    )






