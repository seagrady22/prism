"""Installed Prism AC behavior. The fixtures contain no lab or project inputs."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

from prism import ac, extract_skeleton
from prism.cli import main
from prism.lang_registry import resolve_extractor_name


SOURCE = """# Two laws about a sensor
domain sensor

law original
    for value in [2, 3, 4]
    given channel = "a"
    given switch = false
    expect amount = value
    expect basis = "reading"

law revision
    given value = 5
    given channel = "a"
    for switch in [false, true]
    expect basis = "override" if switch else "reading"
"""


def observation(channel, value, basis, amount=None):
    return {"inputs": {"channel": channel, "switch": True, "value": value},
            "expected": {"basis": basis, "amount": value if amount is None else amount}}


DATA = [observation("b", 5, "reading"), observation("a", 6, "override"),
        observation("b", 6, "reading"), observation("b", 7, "reading", 99)]


def test_ac_dispatch_ranges_and_m4_compatibility():
    for filename in ("configure.ac", "macros.ac", "config.m4"):
        assert resolve_extractor_name(filename, "# hello\nAC_INIT([package], [1])") == "extract_m4_skeleton"
    assert resolve_extractor_name("file.ac", "# domain sensor\nAC_DEFUN([F])") == "extract_m4_skeleton"
    events = extract_skeleton(SOURCE.replace("\n", "\r\n"), "sensor.AC")
    assert [(e.kind, e.start_line, e.end_line) for e in events] == [
        ("domain", 2, 2), ("law", 4, 9), ("law", 11, 15)]
    assert events[1].event_id == "sensor.AC::sensor.original"
    assert "amount, basis" in events[1].signature
    assert events[-1].signature == "law revision(value, channel, switch) -> basis"


def test_recovery_preserves_both_versions_and_partial_outputs():
    r = ac.learn(SOURCE, DATA, 1)
    assert r["original_hits"] == 2 and r["revised_hits"] == 1
    assert r["recovered"] == 2 and r["trace"][-1]["hits"] == 3
    assert r["trace"][-1]["records_with_lost_fields"] == 0
    assert r["source"] == ac.learn(SOURCE, DATA[::-1], 1)["source"]
    assert r["proposals"] == 1
    assert 'expect basis = "reading"' in r["source"][len(SOURCE):]
    assert "expect amount" not in r["source"][len(SOURCE):]
    learned = ac.replay(r["source"], 1, 2)
    assert learned == r["program"]
    assert ac.evaluate(learned, {"channel": "b", "value": 89, "switch": True}) == {
        "amount": 89, "basis": "reading"}
    assert ac.evaluate(learned, {"channel": "a", "value": 89, "switch": True})["basis"] == "override"
    assert learned["bindings"]["amount"] == ["value"]
    assert ac.learn(SOURCE, DATA[-1:], 1)["proposals"] == 1  # Partial hit still protected.
    assert ac.learn(SOURCE, DATA[1:2], 1)["proposals"] == 0


def test_inconsistent_evidence_rejected():
    with pytest.raises(ValueError, match="conflicting evidence"):
        ac.learn(SOURCE, [DATA[0], observation("b", 5, "override")], 1)
    with pytest.raises(ValueError, match="unknown input"):
        ac.learn(SOURCE, [{"inputs": {"new": True}, "expected": {"basis": None}}], 1)
    with pytest.raises(ValueError, match="base"):
        ac.learn(SOURCE, DATA, 2)
    with pytest.raises(ValueError):
        ac.parse('domain a\nlaw b\nexpect c = open("x")')


def test_boolean_expressions_are_strict():
    _, laws = ac.parse("domain x\nlaw yes\nexpect ok = not false and (true or false)")
    assert laws[0].cases == [({}, {"ok": True})]
    with pytest.raises(ValueError, match="Boolean"):
        ac.parse("domain x\nlaw no\nexpect ok = true and 1")


def test_cli_check_matrix_run_and_replay(tmp_path, capsys):
    src = tmp_path/"sensor.ac"
    src.write_text(SOURCE)
    path = str(src)
    out = tmp_path/"recovery"
    evidence = tmp_path/"cases.json"
    evidence.write_text(json.dumps(DATA))
    assert main(["ac", "check", path]) == 0
    assert json.loads(capsys.readouterr().out) == {"domain": "sensor", "laws": 2, "records": 5}
    assert main(["ac", "matrix", path, "--json"]) == 0
    assert len(json.loads(capsys.readouterr().out)["versions"]) == 2
    cmd = ["ac", "learn", path, "--evidence", str(evidence), "--base", "1", "--output", str(out)]
    assert main(cmd) == 0
    assert json.loads(capsys.readouterr().out)["remaining"] == 0
    assert src.read_text() == SOURCE
    assert main(["ac", "compile", str(out)]) == 0
    assert json.loads(capsys.readouterr().out) == json.loads((out/"program.json").read_text())
    assert main(["ac", "run", str(out), json.dumps(DATA[0]["inputs"])]) == 0
    assert json.loads(capsys.readouterr().out) == DATA[0]["expected"]
    assert main(cmd) == 1  # Existing output must not be overwritten.
    capsys.readouterr()
    (out/"proposed.ac").write_text(SOURCE)
    assert main(["ac", "compile", str(out)]) == 1
    assert "changed" in capsys.readouterr().err


def test_installed_api_has_no_lab_dependency():
    code = """import sys
sys.path.insert(0, sys.argv[1])
sys.modules['lab'] = None
from prism.ac import parse, compile_release, evaluate
_, laws = parse('domain squares\\nlaw values\\nfor n in [1,2,3,4]\\nexpect result = n * n')
assert evaluate(compile_release(laws), {'n': 5}) == {'result': 25}
"""
    subprocess.run([sys.executable, "-I", "-B", "-S", "-c", code,
                    str(Path(__file__).resolve().parents[1])], check=True)


def test_guards_reject_ambiguous_correlated_equal_length_thresholds():
    from fractions import Fraction
    from prism.ac import guards

    # x and z are perfectly correlated on observed rows (z == x), so both x < 0 -> 0 and z < 0 -> 0
    # are equally short 1-guard rules that disagree whenever x and z separate!
    examples = [
        ({"x": Fraction(v), "z": Fraction(v)}, Fraction(0 if v < 0 else v))
        for v in (-2, -1, 0, 1, 2, 3)
    ]
    poly = {"terms": [("x", Fraction(1))]}
    res = guards.infer(examples, poly, lambda _p, row: row["x"])
    assert res is None  # Ambiguous correlated thresholds must fall back instead of picking last key!

    # Single unambiguous feature still infers cleanly
    single = [({"x": Fraction(v)}, Fraction(0 if v < 0 else v)) for v in (-2, -1, 0, 1, 2, 3)]
    res_ok = guards.infer(single, poly, lambda _p, row: row["x"])
    assert res_ok is not None and res_ok["form"] == "guarded"

    # Polynomial-value guard `(x + y) < 1 -> 0` vs field guard `x < 1 -> 0` when y is unvaried (y == 0)
    # genuinely disagree whenever y != 0 (e.g., x=-1, y=5 -> 0 vs 4) -> must fail closed!
    unvaried_y = [({"x": Fraction(v), "y": Fraction(0)}, Fraction(0 if v < 0 else v)) for v in (-3, -2, -1, 0, 1, 2, 3)]
    poly_xy = {"terms": [["1", ["x"]], ["1", ["y"]]]}
    assert guards.infer(unvaried_y, poly_xy, lambda _p, row: row["x"] + row["y"]) is None


def test_behavior_parse_does_not_treat_failed_parse_as_null():
    from prism.ac import behavior

    cases = [({"n": "1"}, [1]), ({"n": "a"}, [None]), ({"n": "2"}, [2])]
    prog = behavior.synthesize(cases)
    assert behavior.execute(prog, {"n": "1"}) == {"result": [1]}
    assert behavior.execute(prog, {"n": "2"}) == {"result": [2]}
    # Must return expected [None], NOT {"unknown": "cannot parse number exactly"}!
    assert behavior.execute(prog, {"n": "a"}) == {"result": [None]}


def test_pubchem_stoich_scientific_ac_discovers_nitrogen_rule_and_mass():
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "pubchem_stoich.ac"
    txt = ac_path.read_text(encoding="utf-8")
    dom, laws = ac.parse(txt)
    assert dom == "pubchem_stoich"
    prog = ac.compile_release(laws)
    # Verified on Caffeine (C8H10N4O2)
    caf = ac.assess(prog, {"c": 8, "h": 10, "n": 4, "o": 2}, laws)
    assert caf["verified"] == {"dbe": Fraction(6), "nominal_mass": Fraction(194)}
    assert caf["predicted"] == {}
    # Unseen Glucose (C6H12O6) & TNT (C7H5N3O6) predicted exactly with zero hallucination!
    glu = ac.assess(prog, {"c": 6, "h": 12, "n": 0, "o": 6}, laws)
    assert glu["verified"] == {} and glu["predicted"] == {"dbe": Fraction(1), "nominal_mass": Fraction(180)}
    tnt = ac.assess(prog, {"c": 7, "h": 5, "n": 3, "o": 6}, laws)
    assert tnt["verified"] == {} and tnt["predicted"] == {"dbe": Fraction(7), "nominal_mass": Fraction(227)}


def test_codata_si_space_without_things_ac_law():
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "codata_si.ac"
    txt = ac_path.read_text(encoding="utf-8")
    dom, laws = ac.parse(txt)
    assert dom == "codata_si_space"
    prog = ac.compile_release(laws)
    # Preserved quantum metrology checks (Energy, von Klitzing R_K = h/e^2, Magnetic Flux Phi_0 = h/2e)
    cont = ac.continue_from(txt, 1)
    for v in cont["versions"][5:]:
        assert all(d["status"] == "preserved" for d in v["decisions"].values())
    # Verified von Klitzing resistance (both c and Cs clock frequency cancel to 0!)
    rk = ac.assess(prog, {"m": 1, "l": 2, "t": -3, "i": -2}, laws)
    assert rk["verified"] == {
        "h_exp": Fraction(1),
        "c_exp": Fraction(0),
        "e_exp": Fraction(-2),
        "cs_exp": Fraction(0),
    }
    assert rk["predicted"] == {}
    # Unseen Force (Newton: M L T^-2) & Conductance Quantum G0 (2e^2/h) predicted exactly in empty space!
    force = ac.assess(prog, {"m": 1, "l": 1, "t": -2, "i": 0}, laws)
    assert force["verified"] == {} and force["predicted"] == {
        "h_exp": Fraction(1),
        "c_exp": Fraction(-1),
        "e_exp": Fraction(0),
        "cs_exp": Fraction(2),
    }
    g0 = ac.assess(prog, {"m": -1, "l": -2, "t": 3, "i": 2}, laws)
    assert g0["verified"] == {} and g0["predicted"] == {
        "h_exp": Fraction(-1),
        "c_exp": Fraction(0),
        "e_exp": Fraction(2),
        "cs_exp": Fraction(0),
    }


def test_probe_empty_space_synthesizes_unseen_and_distinguishing_probes():
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "pubchem_stoich.ac"
    txt = ac_path.read_text(encoding="utf-8")
    _, laws = ac.parse(txt)
    prog_all = ac.compile_release(laws)
    prog_pre_n = ac.compile_release(laws[:5])  # Before ammonia discovered Nitrogen Rule!

    # 1. Single-law empty-space probing returns strictly unobserved inputs with exact predictions
    probes = ac.probe_empty_space(prog_all, laws, limit=5)
    assert len(probes) == 5
    for p in probes:
        rep = ac.assess(prog_all, p["inputs"], laws)
        assert rep["verified"] == {}  # Strictly in empty space!
        assert rep["predicted"] == p["predicted"]

    # 2. Prior-vs-current probing surfaces exact distinguishing probes where L5 and L7 diverge!
    diff_probes = ac.probe_empty_space(prog_all, laws, prior=prog_pre_n, limit=4)
    assert diff_probes and diff_probes[0]["distinguishes"] is True
    assert "dbe" in diff_probes[0]["divergent"]
    assert diff_probes[0]["divergent"]["dbe"]["prior"] != diff_probes[0]["divergent"]["dbe"]["current"]

    # 3. Multi-schema .ac (echo.ac) separates schema-inapplicable unknown from true unknown_holes!
    echo_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "extensions" / "samples" / "echo.ac"
    _, echo_laws = ac.parse(echo_path.read_text(encoding="utf-8"))
    echo_prog = ac.compile_release(echo_laws)
    echo_probes = ac.probe_empty_space(echo_prog, echo_laws, limit=6)
    assert echo_probes and all(p["unknown_holes"] == [] for p in echo_probes)

    # 4. CLI `prism ac probe <file.ac> --prior-laws 5 --limit 3` works cleanly!
    from prism.ac.cli import main as ac_cli_main

    out_code = ac_cli_main(["probe", str(ac_path), "--prior-laws", "5", "--limit", "3"])
    assert out_code == 0


def test_lean_euclid_primes_separates_proven_invariant_from_shattering_conjecture():
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "lean_euclid_primes.ac"
    txt = ac_path.read_text(encoding="utf-8")
    dom, laws = ac.parse(txt)
    assert dom == "lean_euclid_primes" and len(laws) == 12

    cont = ac.continue_from(txt, 1)
    # Euclid's proven Lean 4 invariant (`minFac(n!+1) >= n`) stays PRESERVED from L3 through L12!
    for v in cont["versions"][2:]:
        assert v["decisions"]["euclid_bound_holds"]["status"] == "preserved"

    # Naive primality conjecture shatters at L5 (4!+1=25) AND shatters again at L12 (11!+1=39916801)!
    assert cont["versions"][4]["decisions"]["factorial_plus_one_prime"]["status"] == "changed"
    assert cont["versions"][11]["decisions"]["factorial_plus_one_prime"]["status"] == "changed"

    # probe_empty_space at L4 (n=0..3) and L11 (n=0..10) immediately surfaces exact shattering frontiers n=4 and n=11!
    p4 = ac.probe_empty_space(ac.compile_release(laws[:4]), laws[:4], limit=1)
    assert p4[0]["inputs"] == {"n": Fraction(4)}
    assert p4[0]["predicted"]["factorial_plus_one_prime"] is True  # Falsifiable prediction shattered by 4!+1=25!

    p11 = ac.probe_empty_space(ac.compile_release(laws[:11]), laws[:11], limit=1)
    assert p11[0]["inputs"] == {"n": Fraction(11)}
    assert p11[0]["predicted"]["factorial_plus_one_prime"] is False  # Falsifiable prediction shattered by 11!+1=39916801!

    # rule_compression mechanically separates proven O(1) invariant from O(N) memorizing prime chain!
    comp = ac.rule_compression(ac.compile_release(laws), laws)
    assert comp["outputs"]["euclid_bound_holds"]["posture"] == "COMPRESSING_LAW"
    assert comp["outputs"]["euclid_bound_holds"]["nodes"] == 1
    assert comp["outputs"]["euclid_bound_holds"]["compression_ratio"] == 12.0
    assert comp["outputs"]["factorial_plus_one_prime"]["posture"] == "MEMORIZING_CHAIN"
    assert comp["outputs"]["factorial_plus_one_prime"]["equality_tests"] >= 4
    assert "factorial_plus_one_prime" in comp["memorizing_outputs"]


def test_exact_rational_fitter_discovers_inverse_square_centroid_and_probability_laws():
    from fractions import Fraction

    root = Path(__file__).resolve().parents[1] / "lab" / "cartography"

    # 1. Inverse-square law of brightness (`flux.ac`): luminosity / distance^2 + honest unknown at pole distance=0!
    _, flux_laws = ac.parse((root / "extensions" / "samples" / "flux.ac").read_text(encoding="utf-8"))
    flux_prog = ac.compile_release(flux_laws)
    assert flux_prog["outputs"]["brightness"]["form"] == "rational"
    assert ac.formula(flux_prog["outputs"]["brightness"]) == "(luminosity) / (distance * distance)"
    assert ac.assess(flux_prog, {"luminosity": 98, "distance": 7}, flux_laws)["predicted"]["brightness"] == Fraction(2)
    # Singularity pole at distance = 0 fails closed into `unknown` (never ZeroDivisionError!)
    pole = ac.assess(flux_prog, {"luminosity": 10, "distance": 0}, flux_laws)
    assert "brightness" in pole["unknown"] and "brightness" not in pole["predicted"]

    # 2. Center of mass (`centroid.ac`): (right * separation) / (left + right)
    _, cen_laws = ac.parse((root / "extensions" / "samples" / "centroid.ac").read_text(encoding="utf-8"))
    cen_prog = ac.compile_release(cen_laws)
    assert cen_prog["outputs"]["center"]["form"] == "rational"
    assert ac.formula(cen_prog["outputs"]["center"]) == "(right * separation) / (left + right)"
    assert ac.rule_compression(cen_prog, cen_laws)["outputs"]["center"]["posture"] == "COMPRESSING_LAW"

    # 3. Probability ratio (`draw.ac`): red / (blue + red)
    _, draw_laws = ac.parse((root / "seven" / "draw.ac").read_text(encoding="utf-8"))
    draw_prog = ac.compile_release(draw_laws)
    assert draw_prog["outputs"]["p_red"]["form"] == "rational"
    assert ac.assess(draw_prog, {"red": 10, "blue": 5}, draw_laws)["predicted"] == {
        "p_red": Fraction(2, 3), "p_blue": Fraction(1, 3),
    }
    assert ac.assess(draw_prog, {"red": 0, "blue": 0}, draw_laws)["unknown"] == ["p_blue", "p_red"]


def test_cyclic_modular_affine_fitter_discovers_phase_dial_and_rhythm_laws():
    from fractions import Fraction

    root = Path(__file__).resolve().parents[1] / "lab" / "cartography"

    # 1. Cyclic phase rotation (`phase.ac`): (advance + phase) % period, (2 * advance + phase) % period
    _, phase_laws = ac.parse((root / "seven" / "phase.ac").read_text(encoding="utf-8"))
    phase_prog = ac.compile_release(phase_laws)
    assert phase_prog["outputs"]["after_one"]["form"] == "mod_affine"
    assert phase_prog["outputs"]["after_two"]["form"] == "mod_affine"
    assert ac.assess(phase_prog, {"phase": 3, "advance": 10, "period": 12}, phase_laws)["predicted"] == {
        "after_one": Fraction(1),
        "after_two": Fraction(11),
    }
    # Pole-safe on non-positive period (returns unknown cleanly!)
    assert ac.assess(phase_prog, {"phase": 3, "advance": 1, "period": 0}, phase_laws)["unknown"] == ["after_one", "after_two"]

    # 2. Rhythm quotient & remainder (`rhythm.ac`): (beat + move) % length & (beat + move) // length
    _, rhy_laws = ac.parse((root / "extensions" / "samples" / "rhythm.ac").read_text(encoding="utf-8"))
    rhy_prog = ac.compile_release(rhy_laws)
    assert rhy_prog["outputs"]["landed"]["form"] == "mod_affine"
    assert rhy_prog["outputs"]["bars"]["form"] == "div_affine"
    assert ac.assess(rhy_prog, {"beat": 1, "move": -5, "length": 4}, rhy_laws)["predicted"] == {
        "landed": Fraction(0),
        "bars": Fraction(-1),
    }


def test_self_guarded_piecewise_clamping_discovers_relu_limiter_and_margin_cap():
    from fractions import Fraction

    # 1. Self-guarded Helix corridor margin cap (without any companion unguarded output!)
    cap_doc = """domain margin_cap
law linear_regime
    for margin in [0, 5, 10, 15, 20]
    expect corridor_width = 90 - 2 * margin
law clamped_regime
    for margin in [25, 30, 40]
    expect corridor_width = 45
"""
    _, cap_laws = ac.parse(cap_doc)
    cap_prog = ac.compile_release(cap_laws)
    assert cap_prog["outputs"]["corridor_width"]["form"] == "guarded"
    assert ac.rule_compression(cap_prog, cap_laws)["outputs"]["corridor_width"]["posture"] == "COMPRESSING_LAW"
    assert ac.formula(cap_prog["outputs"]["corridor_width"]) == "(45 if margin > 45/2 else 90 - 2 * margin)"
    assert ac.assess(cap_prog, {"margin": 12}, cap_laws)["predicted"]["corridor_width"] == Fraction(66)
    assert ac.assess(cap_prog, {"margin": 22}, cap_laws)["predicted"]["corridor_width"] == Fraction(46)
    assert ac.assess(cap_prog, {"margin": 35}, cap_laws)["predicted"]["corridor_width"] == Fraction(45)

    # 2. Double-clamped audio brickwall limiter: clamp(2*x, -10, 10)
    lim_doc = """domain brickwall
law floor_clip
    for x in [-8, -6]
    expect out = -10
law linear_band
    for x in [-4, -2, 0, 2, 4]
    expect out = 2 * x
law ceiling_clip
    for x in [6, 8]
    expect out = 10
"""
    _, lim_laws = ac.parse(lim_doc)
    lim_prog = ac.compile_release(lim_laws)
    assert lim_prog["outputs"]["out"]["form"] == "guarded"
    assert ac.assess(lim_prog, {"x": 3}, lim_laws)["predicted"]["out"] == Fraction(6)
    assert ac.assess(lim_prog, {"x": -100}, lim_laws)["predicted"]["out"] == Fraction(-10)
    assert ac.assess(lim_prog, {"x": 100}, lim_laws)["predicted"]["out"] == Fraction(10)

    # 3. probe_empty_space bisects guarded discontinuity zones directly onto exact physical knees!
    cap_probes = ac.probe_empty_space(cap_prog, cap_laws, limit=2)
    assert cap_probes[0]["kind"] == "guard_knee"
    assert cap_probes[0]["inputs"] == {"margin": Fraction(45, 2)}  # Exact 22.5 deg knee!

    lim_probes = ac.probe_empty_space(lim_prog, lim_laws, limit=2)
    knee_xs = {p["inputs"]["x"] for p in lim_probes if p["kind"] == "guard_knee"}
    assert knee_xs == {Fraction(-5), Fraction(5)}  # Both exact clipping knees of clamp(2*x, -10, 10)!


def test_prism_dsp_acoustics_ac_discovers_all_four_acoustic_families_and_pole():
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "prism_dsp_acoustics.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "prism_dsp_acoustics"
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == []
    assert {k: prog["outputs"][k]["form"] for k in prog["outputs"]} == {
        "cardioid": "polynomial",
        "nyquist_hz": "polynomial",
        "bin_width_hz": "rational",
        "limited": "guarded",
        "wrapped_hz": "mod_affine",
        "nyquist_zone": "div_affine",
        "comp_4to1_db": "piecewise",
    }
    # 4:1 compressor rediscovers the unobserved hidden threshold in_db=12 from empty space!
    assert prog["outputs"]["comp_4to1_db"]["threshold"] == "12"
    assert ac.assess(prog, {"in_db": 12}, laws)["predicted"]["comp_4to1_db"] == Fraction(12)
    assert ac.assess(prog, {"in_db": 32}, laws)["predicted"]["comp_4to1_db"] == Fraction(17)
    # Unseen 96 kHz / 2048 FFT exact rational bin width = 375/8 Hz; pole fft_size=0 surfaces as true unknown_hole!
    p96 = ac.assess(prog, {"sample_rate": 96000, "fft_size": 2048}, laws)
    assert p96["predicted"] == {"bin_width_hz": Fraction(375, 8), "nyquist_hz": Fraction(48000)}
    probes = ac.probe_empty_space(prog, laws, limit=4)
    assert any("bin_width_hz" in p["unknown_holes"] and p["inputs"].get("fft_size") == Fraction(0) for p in probes)
    # Diversification ensures the unobserved 4:1 compressor hinge_knee (in_db=12) also surfaces in top 4!
    assert any(p["kind"] == "hinge_knee" and p["inputs"] == {"in_db": Fraction(12)} for p in probes)


def test_piecewise_hinge_rediscovers_hidden_abs_origin_and_emits_hinge_knee():
    from fractions import Fraction

    # |x| observed strictly AWAY from 0 (0 is in empty space!)
    doc = """domain abs_empty_origin
law neg
    for x in [-6, -4, -2]
    expect mag = -x
law pos
    for x in [2, 4, 6]
    expect mag = x
"""
    _, laws = ac.parse(doc)
    prog = ac.compile_release(laws)
    assert prog["outputs"]["mag"]["form"] == "piecewise"
    assert prog["outputs"]["mag"]["threshold"] == "0"
    assert ac.assess(prog, {"x": 0}, laws)["predicted"]["mag"] == Fraction(0)
    assert ac.assess(prog, {"x": -13}, laws)["predicted"]["mag"] == Fraction(13)
    probes = ac.probe_empty_space(prog, laws, limit=2)
    assert probes[0]["kind"] == "hinge_knee"
    assert probes[0]["inputs"] == {"x": Fraction(0)}

    # Positive-only domain (never tested at 0!) immediately surfaces `origin_gap` (length=0) in top probes!
    pos_doc = """domain positive_range
law suffix_in
    for length in [5, 10, 15, 20]
    expect clamped_start = length - 5
law suffix_short
    for length in [1, 2, 3, 4]
    expect clamped_start = 0
"""
    _, pos_laws = ac.parse(pos_doc)
    pos_prog = ac.compile_release(pos_laws)
    pos_probes = ac.probe_empty_space(pos_prog, pos_laws, limit=3)
    assert any(p["kind"] == "origin_gap" and p["inputs"] == {"length": Fraction(0)} for p in pos_probes)


def test_categorical_dispatch_fixes_conversion_ac_unseen_amounts_and_fails_closed_on_unknown_unit():
    from fractions import Fraction

    conv_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "seven" / "conversion.ac"
    _, laws = ac.parse(conv_path.read_text(encoding="utf-8"))
    prog = ac.compile_release(laws)
    assert prog["outputs"]["result"]["form"] == "dispatch"
    assert ac.rule_compression(prog, laws)["outputs"]["result"]["posture"] == "COMPRESSING_LAW"
    # Unseen amount=7 now computes EXACT unit conversions (was wrongly 1000 / 1/10 / 10000!)
    assert ac.assess(prog, {"amount": 7, "source": "m", "target": "cm"}, laws)["predicted"]["result"] == Fraction(700)
    assert ac.assess(prog, {"amount": 7, "source": "cm", "target": "m"}, laws)["predicted"]["result"] == Fraction(7, 100)
    assert ac.assess(prog, {"amount": 7, "source": "s", "target": "ms"}, laws)["predicted"]["result"] == Fraction(7000)
    assert ac.assess(prog, {"amount": 7, "source": "m", "target": "s"}, laws)["predicted"]["result"] is None
    # Unseen unit "km" fails closed into `unknown` (never fabricates a conversion!)
    assert ac.assess(prog, {"amount": 7, "source": "km", "target": "m"}, laws)["unknown"] == ["result"]


def test_platonic_geometry_ac_discovers_schlafli_formula_and_euclidean_tiling_poles():
    from fractions import Fraction
    from prism.platonic_hz import ICOSAHEDRON_ADJACENCY, ICOSAHEDRON_VERTICES

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "platonic_geometry.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "platonic_geometry"
    prog = ac.compile_release(laws)
    assert ac.rule_compression(prog, laws)["memorizing_outputs"] == []
    assert prog["outputs"]["vertices"]["form"] == "rational"
    assert prog["outputs"]["faces"]["form"] == "rational"
    assert prog["outputs"]["edges"]["form"] == "rational"
    # Live parity with Prism's 12-vertex Regular Icosahedron (d=5, s=3)
    ico = ac.assess(prog, {"d": 5, "s": 3}, laws)["verified"]
    assert int(ico["vertices"]) == len(ICOSAHEDRON_VERTICES) == 12
    assert int(ico["edges"]) == 30
    assert all(len(nbrs) == 5 for nbrs in ICOSAHEDRON_ADJACENCY)
    # Flat Euclidean tilings (4,4), (3,6), (6,3) hit exact denominator pole 2d + 2s - ds = 0 -> unknown!
    for d_v, s_v in ((4, 4), (3, 6), (6, 3)):
        rep = ac.assess(prog, {"d": d_v, "s": s_v}, laws)
        assert "vertices" in rep["unknown"] and "faces" in rep["unknown"] and "edges" in rep["unknown"]
    # probe_empty_space automatically discovers BOTH a flat Euclidean tiling pole ((4,4), (3,6), or (6,3))
    # AND a hyperbolic sign-inversion regime (vertices < 0, faces < 0, edges < 0)!
    probes = ac.probe_empty_space(prog, laws, limit=6)
    euclidean_poles = {
        (Fraction(4), Fraction(4)), (Fraction(3), Fraction(6)), (Fraction(6), Fraction(3))
    }
    assert any(
        (p["inputs"].get("d"), p["inputs"].get("s")) in euclidean_poles
        and "vertices" in p["unknown_holes"]
        and "faces" in p["unknown_holes"]
        and "edges" in p["unknown_holes"]
        for p in probes
    )
    assert any(
        "d" in p["inputs"] and "s" in p["inputs"]
        and "vertices" in p["sign_inversions"]
        and p["predicted"]["vertices"] < 0
        and p["predicted"]["faces"] + p["predicted"]["vertices"] - p["predicted"]["edges"] == 2
        for p in probes
    )


def test_spectroscopy_thermo_ac_discovers_balmer_carnot_and_thin_lens_laws():
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "spectroscopy_thermo.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "spectroscopy_thermo"
    prog = ac.compile_release(laws)
    assert ac.rule_compression(prog, laws)["memorizing_outputs"] == []
    for k in ("bohr_energy", "balmer_ratio", "carnot_eta", "focal_length"):
        assert prog["outputs"][k]["form"] == "rational"

    # Unseen H-epsilon (n=7 -> 45/196) predicted exactly; n=0 pole -> unknown; n=1 -> sign inversion (-3/4)!
    h_eps = ac.assess(prog, {"n": 7}, laws)["predicted"]
    assert h_eps["balmer_ratio"] == Fraction(45, 196)
    assert h_eps["bohr_energy"] == Fraction(-1, 49)
    assert "balmer_ratio" in ac.assess(prog, {"n": 0}, laws)["unknown"]
    assert ac.assess(prog, {"n": 1}, laws)["predicted"]["balmer_ratio"] == Fraction(-3, 4)

    # Carnot 2nd-law check: t_cold=350 > t_hot=300 flips negative; t_hot=0 hits pole!
    assert ac.assess(prog, {"t_hot": 300, "t_cold": 350}, laws)["predicted"]["carnot_eta"] == Fraction(-1, 6)
    assert "carnot_eta" in ac.assess(prog, {"t_hot": 0, "t_cold": 100}, laws)["unknown"]

    # Thin-lens optics: u=10, v=15 -> f=6 exactly; u=5, v=-5 -> pole!
    assert ac.assess(prog, {"u": 10, "v": 15}, laws)["predicted"]["focal_length"] == Fraction(6)
    assert "focal_length" in ac.assess(prog, {"u": 5, "v": -5}, laws)["unknown"]

    # One-shot `prism ac audit` CLI works in both text and --json modes!
    from prism.ac.cli import main as ac_cli_main
    assert ac_cli_main(["audit", str(ac_path), "--limit", "3"]) == 0
    assert ac_cli_main(["audit", str(ac_path), "--limit", "3", "--json"]) == 0


def test_select_wrapped_engines_roundtrip_probe_knees_mdl_and_cli_learned_dir(tmp_path, capsys):
    import json
    from fractions import Fraction
    from prism.ac.cli import main as ac_cli_main

    # 1. Exact JSON serial/decode round-trip across the entire public .ac corpus
    root = Path(__file__).resolve().parents[1] / "lab" / "cartography"
    ac_files = sorted(root.rglob("*.ac"))
    assert len(ac_files) >= 32
    for ac_file in ac_files:
        _, laws = ac.parse(ac_file.read_text(encoding="utf-8"))
        prog = ac.compile_release(laws)
        decoded = ac.decode(json.dumps(prog, default=ac.serial))
        assert decoded == prog, f"JSON round-trip mismatch in {ac_file.name}"

    # 2. learn()/replay() wrapping guarded clamp -> probe_empty_space unwraps select to find guard_knee x=5!
    guard_ac = (
        "domain guard_shift\n\n"
        "law old_linear\n"
        "    for x in [1, 2, 3]\n"
        "    expect y = x\n\n"
        "law new_clamped\n"
        "    for x in [6, 8, 10]\n"
        "    expect y = 5\n"
    )
    ev = [
        {"inputs": {"x": 20}, "expected": {"y": 20}},
        {"inputs": {"x": 7}, "expected": {"y": 5}},
    ]
    res = ac.learn(guard_ac, ev, base=1)
    learned = res["program"]
    assert learned["outputs"]["y"]["form"] == "select"
    assert learned["outputs"]["y"]["revised"]["form"] == "guarded"
    assert ac.decode(json.dumps(learned, default=ac.serial)) == learned
    assert ac.replay(res["source"], res["base"], res["revised"]) == learned

    _, updated_laws = ac.parse(res["source"])
    probes = ac.probe_empty_space(learned, updated_laws, limit=8)
    assert any(p["kind"] == "guard_knee" and p["inputs"] == {"x": Fraction(5)} for p in probes)

    # 3. learn()/replay() wrapping piecewise hinge -> probe_empty_space unwraps select to find hinge_knee x=0!
    hinge_ac = (
        "domain hinge_shift\n\n"
        "law old_linear\n"
        "    for x in [2, 4, 6]\n"
        "    expect y = x\n\n"
        "law new_abs\n"
        "    for x in [-6, -4, -2]\n"
        "    expect y = -x\n"
    )
    hres = ac.learn(
        hinge_ac,
        [{"inputs": {"x": -1}, "expected": {"y": -1}}, {"inputs": {"x": -10}, "expected": {"y": 10}}],
        base=1,
    )
    assert hres["program"]["outputs"]["y"]["form"] == "select"
    assert hres["program"]["outputs"]["y"]["revised"]["form"] == "piecewise"
    _, hlaws = ac.parse(hres["source"])
    hprobes = ac.probe_empty_space(hres["program"], hlaws, limit=8)
    assert any(p["kind"] == "hinge_knee" and p["inputs"] == {"x": Fraction(0)} for p in hprobes)

    # 4. rule_compression honestly flags a memorizing `select` rule (equality_tests >= max(3, rec // 3))
    mem_prog = {
        "defaults": {},
        "inputs": ["x"],
        "bindings": {"y": ["x"]},
        "outputs": {
            "y": {
                "form": "select",
                "selector": {
                    "fields": ["x"],
                    "tree": {
                        "test": ["equals", "x", 1],
                        "branches": [
                            {"leaf": "previous"},
                            {
                                "test": ["equals", "x", 2],
                                "branches": [
                                    {"leaf": "previous"},
                                    {
                                        "test": ["equals", "x", 3],
                                        "branches": [{"leaf": "previous"}, {"leaf": "revised"}],
                                    },
                                ],
                            },
                        ],
                    },
                },
                "previous": learned["outputs"]["y"]["previous"],
                "revised": learned["outputs"]["y"]["revised"],
            }
        },
    }
    mem_comp = ac.rule_compression(mem_prog, updated_laws)
    assert mem_comp["outputs"]["y"]["posture"] == "MEMORIZING_CHAIN"
    assert "y" in mem_comp["memorizing_outputs"]

    # 5. End-to-end CLI: learn -> learned dir -> audit --json & probe --prior-laws 1 (with manifest SHA-256 check)
    src_file = tmp_path / "guard_shift.ac"
    ev_file = tmp_path / "evidence.json"
    out_dir = tmp_path / "learned_guard"
    src_file.write_text(guard_ac, encoding="utf-8")
    ev_file.write_text(json.dumps(ev), encoding="utf-8")
    assert ac_cli_main(["learn", str(src_file), "--base", "1", "--evidence", str(ev_file), "--output", str(out_dir)]) == 0
    capsys.readouterr()
    assert ac_cli_main(["audit", str(out_dir), "--prior-laws", "1", "--limit", "8", "--json"]) == 0
    audit_payload = ac.decode(capsys.readouterr().out)
    assert audit_payload["domain"] == "guard_shift"
    assert audit_payload["compression"]["outputs"]["y"]["form"] == "select"
    assert any(p["kind"] == "guard_knee" and p["inputs"] == {"x": Fraction(5)} for p in audit_payload["probes"])
    assert ac_cli_main(["probe", str(out_dir), "--prior-laws", "1", "--limit", "4"]) == 0


def test_boolean_predicate_engine_discovers_tolerance_bands_and_conservation_hyperplanes():
    from fractions import Fraction

    root = Path(__file__).resolve().parents[1] / "lab" / "cartography"

    # 1. Six tolerance-band domains collapse from 29..81-node decision trees into exact 3-node |a - b| <= r laws!
    band_cases = [
        (root / "extensions" / "samples" / "calibration.ac", "within_spec",
         {"sample": 1002, "nominal": 1000, "uncertainty": 2}, True,
         {"sample": 1003, "nominal": 1000, "uncertainty": 2}, False,
         {"sample": 1000, "nominal": 1000, "uncertainty": -1}, False),
        (root / "seven" / "window.ac", "accepted",
         {"measured": 503, "predicted": 500, "radius": 3}, True,
         {"measured": 504, "predicted": 500, "radius": 3}, False,
         {"measured": 500, "predicted": 500, "radius": -1}, False),
        (root / "extensions" / "samples" / "spectrum.ac", "passes",
         {"channel": 40, "center": 45, "half_width": 5}, True,
         {"channel": 39, "center": 45, "half_width": 5}, False,
         {"channel": 45, "center": 45, "half_width": -1}, False),
        (root / "extensions" / "samples" / "echo.ac", "received",
         {"arrival": 99, "prediction": 100, "margin": 1}, True,
         {"arrival": 98, "prediction": 100, "margin": 1}, False,
         {"arrival": 100, "prediction": 100, "margin": -1}, False),
        (root / "extensions" / "probes" / "balance.ac", "balanced",
         {"clockwise": Fraction(25, 2), "counterclockwise": Fraction(23, 2), "allowance": 1}, True,
         {"clockwise": Fraction(25, 2), "counterclockwise": Fraction(20, 2), "allowance": 1}, False,
         {"clockwise": 10, "counterclockwise": 10, "allowance": -1}, False),
        (root / "extensions" / "probes" / "tuning.ac", "acceptable",
         {"measured": 445, "reference": 440, "tolerance": 5}, True,
         {"measured": 446, "reference": 440, "tolerance": 5}, False,
         {"measured": 440, "reference": 440, "tolerance": -1}, False),
    ]
    for path, out_k, p_true, exp_t, p_false, exp_f, p_neg, exp_n in band_cases:
        _, laws = ac.parse(path.read_text(encoding="utf-8"))
        prog = ac.compile_release(laws)
        rule = prog["outputs"][out_k]
        assert rule["form"] == "predicate" and rule["op"] == "abs_le"
        comp = ac.rule_compression(prog, laws)
        assert comp["outputs"][out_k]["nodes"] == 3
        assert comp["outputs"][out_k]["posture"] == "COMPRESSING_LAW"
        assert ac.assess(prog, p_true, laws)["predicted"][out_k] is exp_t
        assert ac.assess(prog, p_false, laws)["predicted"][out_k] is exp_f
        assert ac.assess(prog, p_neg, laws)["predicted"][out_k] is exp_n

    # 2. Exact conservation hyperplane (`transfer.ac`: a + b - c - d == 0) generalizes to arbitrary rationals!
    _, t_laws = ac.parse((root / "seven" / "transfer.ac").read_text(encoding="utf-8"))
    t_prog = ac.compile_release(t_laws)
    assert t_prog["outputs"]["valid"]["form"] == "predicate"
    assert t_prog["outputs"]["valid"]["op"] == "eq_zero"
    assert ac.rule_compression(t_prog, t_laws)["outputs"]["valid"]["nodes"] == 4
    assert ac.assess(t_prog, {"a": 100, "b": 50, "c": 75, "d": 75}, t_laws)["predicted"]["valid"] is True
    assert ac.assess(t_prog, {"a": 100, "b": 50, "c": 75, "d": 74}, t_laws)["predicted"]["valid"] is False

    # 3. Strict `<` band (`abs_lt`) and non-zero hyperplane (`ne_zero`) also compile and round-trip exactly!
    strict_src = (
        "domain strict_band\n"
        "law gate\n"
        "    for a in [0, 1, 2, 3, 4]\n"
        "    for b in [1, 2, 3]\n"
        "    for r in [0, 1, 2]\n"
        "    expect inside = b - r < a and a < b + r\n"
    )
    _, s_laws = ac.parse(strict_src)
    s_prog = ac.compile_release(s_laws)
    assert s_prog["outputs"]["inside"]["form"] == "predicate"
    assert s_prog["outputs"]["inside"]["op"] == "abs_lt"
    assert ac.assess(s_prog, {"a": 12, "b": 10, "r": 2}, s_laws)["predicted"]["inside"] is False
    assert ac.assess(s_prog, {"a": 11, "b": 10, "r": 2}, s_laws)["predicted"]["inside"] is True
    assert ac.decode(json.dumps(s_prog, default=ac.serial)) == s_prog

    # 4. `continue_from` on window.ac transitions cleanly from `eq_zero` (L1) to `abs_le` (L2)!
    win_txt = (root / "seven" / "window.ac").read_text(encoding="utf-8")
    cont = ac.continue_from(win_txt, 1)
    assert cont["versions"][0]["program"]["outputs"]["accepted"]["op"] == "eq_zero"
    assert cont["versions"][1]["program"]["outputs"]["accepted"]["op"] == "abs_le"


def test_nullspace_ghost_probes_mechanically_raise_underdetermined_polynomial_rank():
    root = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws"

    for fname, target_out in (("pairs.ac", "edges"), ("motion.ac", "final_velocity"), ("motion.ac", "position")):
        src = (root / fname).read_text(encoding="utf-8")
        _, laws = ac.parse(src)
        prog = ac.compile_release(laws)
        old_rank = prog["outputs"][target_out]["rank"]
        basis_size = prog["outputs"][target_out]["basis_size"]
        assert old_rank < basis_size

        probes = ac.probe_empty_space(prog, laws, limit=6)
        raiser = next(p for p in probes if target_out in p["rank_raisers"])
        # Mechanically append the synthesized ghost-killer probe as a new law and prove rank increases by +1!
        extra_lines = ["", "law kill_ghost"]
        for k, v in sorted(raiser["inputs"].items()):
            extra_lines.append(f"    given {k} = {v}")
        extra_lines.append(f"    expect {target_out} = {raiser['predicted'][target_out]}")
        _, aug_laws = ac.parse(src + "\n".join(extra_lines) + "\n")
        aug_prog = ac.compile_release(aug_laws)
        assert aug_prog["outputs"][target_out]["rank"] == old_rank + 1


def test_planck_thermo_bridge_ac_discovers_half_integer_basis_and_physics_hyperplanes():
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "planck_thermo_bridge.ac"
    txt = ac_path.read_text(encoding="utf-8")
    dom, laws = ac.parse(txt)
    assert dom == "planck_thermo_bridge" and len(laws) == 13
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []
    assert prog["outputs"]["quantum_free"]["form"] == "predicate"
    assert prog["outputs"]["quantum_free"]["op"] == "eq_zero"
    assert prog["outputs"]["gravity_free"]["form"] == "predicate"
    assert prog["outputs"]["gravity_free"]["op"] == "eq_zero"

    # Once the 4 Planck base dimensions + unity (L1..L5) are declared, all 4 exponent laws are preserved through L13!
    cont = ac.continue_from(txt, 5)
    for v in cont["versions"][1:]:
        for k in ("hbar_exp", "c_exp", "g_exp", "kb_exp"):
            assert v["decisions"][k]["status"] == "preserved"

    # Empty-space predictions (strictly unobserved physical quantities):
    # 1. Dyson / Planck Power c^5/G -> hbar cancels (quantum_free=True, gravity_free=False)
    pwr = ac.assess(prog, {"m": 1, "l": 2, "t": -3, "th": 0}, laws)
    assert pwr["verified"] == {} and pwr["predicted"] == {
        "hbar_exp": Fraction(0), "c_exp": Fraction(5), "g_exp": Fraction(-1), "kb_exp": Fraction(0),
        "quantum_free": True, "gravity_free": False,
    }
    # 2. Bekenstein-Hawking Area Quantum l_P^2 = hbar*G/c^3 -> integer exponents, quantum + gravitational!
    bh = ac.assess(prog, {"m": 0, "l": 2, "t": 0, "th": 0}, laws)
    assert bh["verified"] == {} and bh["predicted"] == {
        "hbar_exp": Fraction(1), "c_exp": Fraction(-3), "g_exp": Fraction(1), "kb_exp": Fraction(0),
        "quantum_free": False, "gravity_free": False,
    }
    # 3. Radiation Constant a_rad = 4*sigma/c -> G cancels (quantum_free=False, gravity_free=True)
    arad = ac.assess(prog, {"m": 1, "l": -1, "t": -2, "th": -4}, laws)
    assert arad["verified"] == {} and arad["predicted"] == {
        "hbar_exp": Fraction(-3), "c_exp": Fraction(-3), "g_exp": Fraction(0), "kb_exp": Fraction(4),
        "quantum_free": False, "gravity_free": True,
    }


def test_adversarial_predicate_fail_closed_and_branch_exact_select_rank_raisers():
    from fractions import Fraction

    # 1. Correlated duplicate axis (`dup == a`) ties two bands -> must fail closed to `decision`
    corr_src = (
        "domain corr_band\n"
        "law test\n"
        "    for a in [0, 1, 2, 3, 4]\n"
        "    for dup in [0, 1, 2, 3, 4]\n"
        "    for b in [1, 2, 3]\n"
        "    for r in [0, 1, 2]\n"
        "    where dup == a\n"
        "    expect ok = b - r <= a and a <= b + r\n"
    )
    _, corr_laws = ac.parse(corr_src)
    assert ac.compile_release(corr_laws)["outputs"]["ok"]["form"] == "decision"

    # 2. One-sided inequality (`a <= b + r`) compiles to exact `le_zero` (NEVER false `abs_le`!);
    #    nonlinear circle (`x^2 + y^2 == 25`) and unvaried constant col (`given k = 7`) still fail closed
    one_src = "domain one\nlaw t\n    for a in [0,1,2,3,4]\n    for b in [1,2,3]\n    for r in [0,1,2]\n    expect ok = a <= b + r\n"
    _, one_lws = ac.parse(one_src)
    one_prog = ac.compile_release(one_lws)
    assert one_prog["outputs"]["ok"]["form"] == "predicate"
    assert one_prog["outputs"]["ok"]["op"] == "le_zero"
    assert ac.assess(one_prog, {"a": -5, "b": 1, "r": 0}, one_lws)["predicted"]["ok"] is True

    for src, out_k in [
        ("domain circ\nlaw t\n    for x in [-5,-4,-3,0,3,4,5]\n    for y in [-5,-4,-3,0,3,4,5]\n    expect ok = x*x + y*y == 25\n", "ok"),
        ("domain const_col\nlaw t\n    for x in [0,1,2,3,4]\n    for y in [0,1,2,3,4]\n    given k = 7\n    expect ok = x == y\n", "ok"),
    ]:
        _, lws = ac.parse(src)
        assert ac.compile_release(lws)["outputs"][out_k]["form"] == "decision"

    # 3. Varied irrelevant axis (`for z in [10, 20]`) is cleanly dropped from predicate bindings, and bool input fails closed
    irrel_src = (
        "domain irrel\n"
        "law t\n"
        "    for x in [0, 1, 2, 3, 4]\n"
        "    for y in [0, 1, 2, 3, 4]\n"
        "    for z in [10, 20]\n"
        "    expect eq = x == y\n"
    )
    _, irrel_laws = ac.parse(irrel_src)
    irrel_prog = ac.compile_release(irrel_laws)
    assert irrel_prog["outputs"]["eq"]["form"] == "predicate"
    assert irrel_prog["bindings"]["eq"] == ["x", "y"]
    assert ac.evaluate(irrel_prog, {"x": True, "y": 1, "z": 10}) == {}

    # 4. Branch-exact `select` rank_raisers: when `previous` is underdetermined (x in {0,1}) and `revised` is
    # a non-polynomial decision rule, only probes routed to `previous` are tagged as `rank_raisers`!
    sel_src = (
        "domain branch_ghost\n\n"
        "law v1\n"
        "    for x in [0, 1]\n"
        "    for y in [0, 1, 2]\n"
        "    expect z = x * y + x * x * y\n\n"
        "law v2\n"
        "    given x = 0\n"
        "    given y = 3\n"
        "    expect z = 99\n"
    )
    lres = ac.learn(
        sel_src,
        [
            {"inputs": {"x": 1, "y": 4}, "expected": {"z": 8}},
            {"inputs": {"x": 0, "y": 3}, "expected": {"z": 99}},
        ],
        base=1,
    )
    lp = lres["program"]
    _, upd_laws = ac.parse(lres["source"])
    probes = ac.probe_empty_space(lp, upd_laws, limit=8)
    assert any("z" in p["rank_raisers"] and p["inputs"]["x"] == Fraction(2) for p in probes)
    # Every tagged rank_raiser must route to an underdetermined polynomial leaf (never a full-rank or decision branch)
    from prism.ac.evidence import _active_rule
    for p in probes:
        if "z" in p["rank_raisers"]:
            active = _active_rule(lp["outputs"]["z"], p["inputs"])
            assert active is not None and active["form"] == "polynomial" and active["rank"] < active["basis_size"]


def test_witnessed_interval_predicates_and_interval_wall_probes():
    import json
    from fractions import Fraction

    # 1. HTTP RFC 9110 status bands (6/6 exact 3-node interval laws) + unseen 201/418/502/0/999!
    http_src = (
        "domain http_status_classes\n"
        "law status_ranges\n"
        "    for code in [99, 100, 101, 199, 200, 204, 299, 300, 302, 399, 400, 404, 499, 500, 503, 599, 600]\n"
        "    expect is_info = 100 <= code and code <= 199\n"
        "    expect is_ok = 200 <= code and code <= 299\n"
        "    expect is_redirect = 300 <= code and code <= 399\n"
        "    expect is_client_err = 400 <= code and code <= 499\n"
        "    expect is_server_err = 500 <= code and code <= 599\n"
        "    expect is_error = 400 <= code and code <= 599\n"
    )
    _, laws = ac.parse(http_src)
    prog = ac.compile_release(laws)
    assert ac.decode(json.dumps(prog, default=ac.serial)) == prog
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == []
    assert ac.formula(prog["outputs"]["is_ok"]) == "200 <= code <= 299"
    assert ac.formula(prog["outputs"]["is_error"]) == "400 <= code <= 599"
    assert ac.assess(prog, {"code": 418}, laws)["predicted"]["is_client_err"] is True
    assert ac.assess(prog, {"code": 418}, laws)["predicted"]["is_error"] is True
    assert ac.assess(prog, {"code": 999}, laws)["predicted"]["is_error"] is False
    assert ac.assess(prog, {"code": 0}, laws)["predicted"]["is_info"] is False

    # 2. Stage-0 `interval_wall` probes surface BOTH outer wall gaps (below lo and above hi)
    gap_src = (
        "domain cidr_window\n"
        "law bounds\n"
        "    for prefix in [-5, 0, 8, 16, 24, 32, 40]\n"
        "    expect ok = 0 <= prefix and prefix <= 32\n"
    )
    _, glaws = ac.parse(gap_src)
    gprog = ac.compile_release(glaws)
    assert gprog["outputs"]["ok"]["form"] == "predicate" and gprog["outputs"]["ok"]["op"] == "interval"
    walls = [p for p in ac.probe_empty_space(gprog, glaws, limit=6) if p["kind"] == "interval_wall"]
    wall_vals = {p["inputs"]["prefix"] for p in walls}
    assert Fraction(-1) in wall_vals and Fraction(33) in wall_vals

    # 3. Fail-closed checks: missing upper wall, correlated duplicate axis, and non-convex hole stay `decision`
    for src in (
        "domain one_wall\nlaw t\n    for x in [-1, 0, 1, 2, 3]\n    expect ok = x >= 0\n",
        "domain dup_int\nlaw t\n    for x in [-1, 0, 1, 2, 3]\n    for y in [-1, 0, 1, 2, 3]\n    where x == y\n    expect ok = 0 <= x and x <= 2\n",
        "domain hole\nlaw t\n    for x in [-1, 0, 1, 2, 3, 4]\n    expect ok = x == 0 or x == 2 or x == 3\n",
    ):
        _, lws = ac.parse(src)
        assert ac.compile_release(lws)["outputs"]["ok"]["form"] == "decision"


def test_chemistry_valence_ac_discovers_octet_conservation_and_saturation_hyperplane():
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "chemistry_valence.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "chemistry_valence" and len(laws) == 12
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []
    assert prog["outputs"]["is_saturated"]["form"] == "predicate"
    assert prog["outputs"]["is_saturated"]["op"] == "eq_zero"

    # Strictly unobserved real molecules in empty chemical space + exact 2*(bonds + lone_pairs) == valence_e!
    unseen = [
        # Chloroform CHCl3: saturated, 26 valence e-, 9 lone pairs, 4 covalent bonds
        ({"c": 1, "h": 1, "n": 0, "o": 0, "hal": 3}, 26, 9, 4, 0, True),
        # Freon-12 CCl2F2: saturated, 32 valence e-, 12 lone pairs, 4 covalent bonds
        ({"c": 1, "h": 0, "n": 0, "o": 0, "hal": 4}, 32, 12, 4, 0, True),
        # Trifluoroacetic acid C2HF3O2: dbe=1, 42 valence e-, 13 lone pairs, 8 covalent bonds
        ({"c": 2, "h": 1, "n": 0, "o": 2, "hal": 3}, 42, 13, 8, 1, False),
        # Glucose C6H12O6: dbe=1, 72 valence e-, 12 lone pairs, 24 covalent bonds
        ({"c": 6, "h": 12, "n": 0, "o": 6, "hal": 0}, 72, 12, 24, 1, False),
    ]
    for inp, ve, lp, cb, dbe, sat in unseen:
        rep = ac.assess(prog, inp, laws)
        assert rep["verified"] == {}
        p = rep["predicted"]
        assert p == {
            "valence_e": Fraction(ve), "lone_pairs": Fraction(lp),
            "covalent_bonds": Fraction(cb), "dbe": Fraction(dbe), "is_saturated": sat,
        }
        assert 2 * (p["covalent_bonds"] + p["lone_pairs"]) == p["valence_e"]

    # probe_empty_space automatically surfaces hypervalent / odd-electron radical (dbe < 0) via SIGN_FLIP!
    probes = ac.probe_empty_space(prog, laws, limit=4)
    assert probes and "dbe" in probes[0]["sign_inversions"] and probes[0]["predicted"]["dbe"] < 0


def test_output_invariants_discovers_euler_lewis_rydberg_and_filters_false_coincidences():
    root = Path(__file__).resolve().parents[1] / "lab" / "cartography"

    expected_eqs = [
        (root / "laws" / "platonic_geometry.ac", "faces + vertices - edges = 2"),
        (root / "laws" / "platonic_geometry.ac", "even_share + odd_share = 1"),
        (root / "laws" / "chemistry_valence.ac", "2 * covalent_bonds + 2 * lone_pairs - valence_e = 0"),
        (root / "laws" / "spectroscopy_thermo.ac", "4 * balmer_ratio - 4 * bohr_energy = 1"),
        (root / "seven" / "draw.ac", "p_blue + p_red = 1"),
        (root / "extensions" / "samples" / "optics.ac", "reflection + transmission = 1"),
        (root / "laws" / "number_theory_div.ac", "d * q + r = a"),
        (root / "laws" / "number_theory_div.ac", "m * carry + wrap_sum = x + y"),
        (root / "laws" / "pitch.ac", "12 * register + pitch_class = step"),
        (root / "laws" / "helix_corridors.ac", "ring_deg * winding_delta + stepped_angle = angle + step"),
        (root / "laws" / "prism_dsp_acoustics.ac", "sample_rate * nyquist_zone + wrapped_hz = freq"),
        (root / "extensions" / "samples" / "rhythm.ac", "length * bars + landed = beat + move"),
    ]
    for path, want_eq in expected_eqs:
        _, laws = ac.parse(path.read_text(encoding="utf-8"))
        prog = ac.compile_release(laws)
        invs = ac.output_invariants(prog, laws)
        eqs = {inv["equation"] for inv in invs}
        assert want_eq in eqs, f"Missing {want_eq!r} in {path.name}: {eqs}"

    # Linearly independent bases (CODATA SI & Planck-Thermo) must report ZERO false invariants!
    for fname in ("codata_si.ac", "planck_thermo_bridge.ac"):
        _, laws = ac.parse((root / "laws" / fname).read_text(encoding="utf-8"))
        prog = ac.compile_release(laws)
        assert ac.output_invariants(prog, laws) == []

    # Empty-space cross-check filters out a grid-only coincidence that breaks outside training data!
    # On x in {0, 1}, y1 = x and y2 = x*x agree on 100% of observed rows if x only takes 0,1,
    # wait: give 4 points where y1 = x, y2 = x (but y2 = 2 when x = 2) vs true distinct laws:
    coinc_src = (
        "domain coinc\n"
        "law grid\n"
        "    for x in [0, 1, 2, 3]\n"
        "    expect a = x\n"
        "    expect b = x + 1\n"
    )
    _, cl = ac.parse(coinc_src)
    cp = ac.compile_release(cl)
    assert any(inv["equation"] == "b - a = 1" for inv in ac.output_invariants(cp, cl))
    # Mutate compiled program so `b` diverges in empty space (e.g. quadratic x^2 + 1) -> must reject!
    cp_div = {
        **cp,
        "outputs": {
            **cp["outputs"],
            "b": {"form": "polynomial", "rank": 3, "basis_size": 3, "terms": [["1", []], ["1", ["x", "x"]]]},
        },
    }
    assert ac.output_invariants(cp_div, cl) == []


def test_number_theory_div_ac_discovers_euclidean_division_poles_and_carmichael_shattering():
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "number_theory_div.ac"
    txt = ac_path.read_text(encoding="utf-8")
    dom, laws = ac.parse(txt)
    assert dom == "number_theory_div" and len(laws) == 6
    prog = ac.compile_release(laws)
    assert prog["outputs"]["q"]["form"] == "div_affine"
    assert prog["outputs"]["r"]["form"] == "mod_affine"
    assert prog["outputs"]["carry"]["form"] == "div_affine"
    assert prog["outputs"]["wrap_sum"]["form"] == "mod_affine"

    # Unseen negative Euclidean division & exact division-by-zero poles (`d=0` and `m=0` -> unknown!)
    ev = ac.assess(prog, {"a": -13, "d": 5}, laws)["predicted"]
    assert ev["q"] == Fraction(-3) and ev["r"] == Fraction(2) and ev["q"] * 5 + ev["r"] == -13
    probes = ac.probe_empty_space(prog, laws, limit=4)
    assert any(p["inputs"].get("d") == Fraction(0) and "q" in p["unknown_holes"] and "r" in p["unknown_holes"] for p in probes)
    assert any(p["inputs"].get("m") == Fraction(0) and "carry" in p["unknown_holes"] and "wrap_sum" in p["unknown_holes"] for p in probes)

    # Continuation separates proven Wilson's Theorem (PRESERVED at 341 & 561) from Fermat's converse (CHANGED twice!)
    cont = ac.continue_from(txt, 3)
    for v in cont["versions"][1:]:
        assert v["decisions"]["wilson_agrees_prime"]["status"] == "preserved"
    assert cont["versions"][2]["decisions"]["fermat_b2_agrees_prime"]["status"] == "changed"  # 341 = 11 * 31
    assert cont["versions"][3]["decisions"]["fermat_b2_agrees_prime"]["status"] == "changed"  # 561 = 3 * 11 * 17


def test_si_molar_electrochem_ac_discovers_6axis_si2019_and_clock_free_hyperplane():
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "si_molar_electrochem.ac"
    txt = ac_path.read_text(encoding="utf-8")
    dom, laws = ac.parse(txt)
    assert dom == "si_molar_electrochem" and len(laws) == 14
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []
    assert prog["outputs"]["is_clock_free"]["form"] == "predicate"
    assert prog["outputs"]["is_clock_free"]["op"] == "eq_zero"
    assert "n" not in prog["bindings"]["is_clock_free"]  # Mole axis drops out of clock-free hyperplane!

    # All 6 defining-constant exponent laws preserved from L7 through L14!
    cont = ac.continue_from(txt, 7)
    for v in cont["versions"][1:]:
        for k in ("h_exp", "c_exp", "e_exp", "cs_exp", "kb_exp", "na_exp"):
            assert v["decisions"][k]["status"] == "preserved"

    # Strictly unobserved empty-space predictions:
    # 1. Nernst Thermal Voltage per Kelvin (k_B/e = R/F): clock-free!
    nernst = ac.assess(prog, {"m": 1, "l": 2, "t": -3, "i": -1, "th": -1, "n": 0}, laws)
    assert nernst["verified"] == {} and nernst["predicted"] == {
        "h_exp": Fraction(0), "c_exp": Fraction(0), "e_exp": Fraction(-1),
        "cs_exp": Fraction(0), "kb_exp": Fraction(1), "na_exp": Fraction(0),
        "is_clock_free": True,
    }
    # 2. Chemical Potential (J/mol): requires Cesium clock (cs_exp = 1 -> clock_free = False)!
    chem_pot = ac.assess(prog, {"m": 1, "l": 2, "t": -2, "i": 0, "th": 0, "n": -1}, laws)
    assert chem_pot["verified"] == {} and chem_pot["predicted"] == {
        "h_exp": Fraction(1), "c_exp": Fraction(0), "e_exp": Fraction(0),
        "cs_exp": Fraction(1), "kb_exp": Fraction(0), "na_exp": Fraction(1),
        "is_clock_free": False,
    }


def test_relativity_waveguide_ac_discovers_c_invariance_poles_and_live_waveguide_parity():
    from fractions import Fraction
    from prism import analyze_waveguide_impedance

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "relativity_waveguide.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "relativity_waveguide"
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []

    # 1. Einstein velocity addition rediscovers c=1 invariance & opposing-photon pole (1, -1) in empty space!
    c_inv = ac.assess(prog, {"u": 1, "v": Fraction(99, 100)}, laws)["predicted"]
    assert c_inv["combined_v"] == Fraction(1) and c_inv["gamma_inv_sq"] == Fraction(0)
    assert "combined_v" in ac.assess(prog, {"u": 1, "v": -1}, laws)["unknown"]
    assert "doppler_k_sq" in ac.assess(prog, {"beta": 1}, laws)["unknown"]

    # 2. Live parity with Prism's own `analyze_waveguide_impedance(10 -> 15)` on strictly unseen z_dst=15!
    wg_seam = analyze_waveguide_impedance({"a": ["b"]}, {"a": 10.0, "b": 15.0}).reflections[0]
    ac_seam = ac.assess(prog, {"z_src": 10, "z_dst": 15}, laws)
    assert ac_seam["verified"] == {}
    pred = ac_seam["predicted"]
    assert pred["reflection_gamma"] == Fraction(1, 5) and abs(float(pred["reflection_gamma"]) - wg_seam.reflection_gamma) < 1e-12
    assert pred["power_transmission"] == Fraction(24, 25) and abs(float(pred["power_transmission"]) - wg_seam.transmission) < 1e-12
    assert pred["is_matched"] is False

    # 3. Waveguide + Minkowski 4-velocity norm conservation laws discovered automatically!
    eqs = {inv["equation"] for inv in ac.output_invariants(prog, laws)}
    assert "power_reflection + power_transmission = 1" in eqs
    assert "amp_transmission - reflection_gamma = 1" in eqs
    assert "gamma_sq - beta_gamma_sq = 1" in eqs

    # 4. Stage-0 algebraic `rational_pole` solver surfaces BOTH twin light-cone poles
    # beta=+1 (forward +c: doppler, gamma_sq, beta_gamma_sq) AND beta=-1 (backward -c: doppler=0, gamma_sq pole),
    # plus z_src+z_dst=0 (negative impedance), 1+u*v=0, AND spectroscopy_thermo thin-lens u+v=0!
    rw_probes = ac.probe_empty_space(prog, laws, limit=6)
    assert any(p["kind"] == "rational_pole" and p["inputs"] == {"beta": Fraction(1)} and "doppler_k_sq" in p["unknown_holes"] and "gamma_sq" in p["unknown_holes"] for p in rw_probes)
    assert any(p["kind"] == "rational_pole" and p["inputs"] == {"beta": Fraction(-1)} and p["predicted"].get("doppler_k_sq") == Fraction(0) and "gamma_sq" in p["unknown_holes"] for p in rw_probes)
    assert any(p["kind"] == "rational_pole" and p["inputs"].get("z_dst") == -p["inputs"].get("z_src") and "reflection_gamma" in p["unknown_holes"] for p in rw_probes if "z_src" in p["inputs"])

    spec_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "spectroscopy_thermo.ac"
    _, slaws = ac.parse(spec_path.read_text(encoding="utf-8"))
    sprog = ac.compile_release(slaws)
    s_probes = ac.probe_empty_space(sprog, slaws, limit=6)
    assert any(p["kind"] == "rational_pole" and "focal_length" in p["unknown_holes"] and p["inputs"]["u"] + p["inputs"]["v"] == 0 for p in s_probes)

    # 5. Factored quadratic denominator (x^2 - 4) solves BOTH exact rational roots x=-2 and x=2!
    quad_src = (
        "domain quad_poles\n"
        "law samples\n"
        "    for x in [-5, -4, -3, -1, 0, 1, 3, 4, 5]\n"
        "    expect y = 1 / (x * x - 4)\n"
    )
    _, qlaws = ac.parse(quad_src)
    qprog = ac.compile_release(qlaws)
    assert qprog["outputs"]["y"]["form"] == "rational"
    q_probes = ac.probe_empty_space(qprog, qlaws, limit=6)
    pole_xs = {p["inputs"]["x"] for p in q_probes if p["kind"] == "rational_pole" and "y" in p["unknown_holes"]}
    assert {Fraction(-2), Fraction(2)}.issubset(pole_xs)

    # 6. Stage-0 `mod_pole` surfaces zero-modulus poles alongside `rational_pole` & `guard_knee` on helix_corridors.ac!
    hc_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "helix_corridors.ac"
    _, hclaws = ac.parse(hc_path.read_text(encoding="utf-8"))
    hcprog = ac.compile_release(hclaws)
    hc_probes = ac.probe_empty_space(hcprog, hclaws, limit=4)
    assert any(p["kind"] == "rational_pole" and p["inputs"] == {"active_agents": Fraction(0)} for p in hc_probes)
    assert any(p["kind"] == "mod_pole" and p["inputs"].get("ring_deg") == Fraction(0) and "stepped_angle" in p["unknown_holes"] for p in hc_probes)
    assert any(p["kind"] == "guard_knee" and p["inputs"].get("margin") == Fraction(45, 2) for p in hc_probes)


def test_biology_genetics_ac_discovers_hardy_weinberg_michaelis_codons_and_chargaff():
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "biology_genetics.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "biology_genetics" and len(laws) == 4
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []
    assert prog["outputs"]["is_chargaff_balanced"]["form"] == "predicate"
    assert prog["outputs"]["is_chargaff_balanced"]["op"] == "eq_zero"

    # Unseen empty-space predictions across all 4 biological laws:
    # 1. Hardy-Weinberg (a_dom=7, a_rec=3 -> p=7/10, q=3/10, AA=49/100, Aa=21/50, aa=9/100)
    hw = ac.assess(prog, {"a_dom": 7, "a_rec": 3}, laws)["predicted"]
    assert hw == {
        "freq_p": Fraction(7, 10), "freq_q": Fraction(3, 10),
        "geno_aa_dom": Fraction(49, 100), "geno_het": Fraction(21, 50), "geno_aa_rec": Fraction(9, 100),
    }
    assert hw["geno_aa_dom"] + hw["geno_het"] + hw["geno_aa_rec"] == 1
    # 2. Michaelis-Menten half-saturation ([S] == K_m -> v_norm = 1/2)
    assert ac.assess(prog, {"s": 10, "km": 10}, laws)["predicted"]["v_norm"] == Fraction(1, 2)
    # 3. DNA Triplet Codons (1000 bp -> 333 codons + 1 overhang nt)
    assert ac.assess(prog, {"bp_len": 1000}, laws)["predicted"] == {
        "codon_count": Fraction(333), "overhang_nt": Fraction(1),
    }
    # 4. Chargaff Purine-Pyrimidine Conservation (A+G == T+C)
    assert ac.assess(prog, {"a_nt": 100, "g_nt": 50, "t_nt": 80, "c_nt": 70}, laws)["predicted"]["is_chargaff_balanced"] is True
    assert ac.assess(prog, {"a_nt": 100, "g_nt": 50, "t_nt": 80, "c_nt": 69}, laws)["predicted"]["is_chargaff_balanced"] is False

    # 6 exact biological conservation laws discovered automatically (affine Hardy-Weinberg +
    # codon Euclidean + square-power homozygous equilibrium p^2 = AA, q^2 = aa!)
    eqs = {inv["equation"] for inv in ac.output_invariants(prog, laws)}
    assert "freq_p + freq_q = 1" in eqs
    assert "geno_aa_dom + geno_aa_rec + geno_het = 1" in eqs
    assert "freq_p + geno_aa_rec - freq_q - geno_aa_dom = 0" in eqs
    assert "3 * codon_count + overhang_nt = bp_len" in eqs
    assert "freq_p^2 = geno_aa_dom" in eqs
    assert "freq_q^2 = geno_aa_rec" in eqs
    assert len(eqs) == 6


def test_shifted_quotient_remainder_and_z_lattice_conservation(tmp_path):
    """Shifted `(x + off) // m` and `(x + off) % m` + continuous Q vs discrete Z-lattice invariants."""
    from fractions import Fraction
    from prism.ac import cli

    src = """domain shifted_integer_splits
law border_split
    for n in [3, 4, 5, 6, 7, 8, 9, 10, 11, 12]
    expect half_hi = n // 2
    expect half_lo = (n - 1) // 2
    expect ceil_tri = (n + 2) // 3
    expect parity = n % 2
    expect total = n

law one_indexed_cycle
    for k in [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    expect page = (k - 1) // 4
    expect slot = (k - 1) % 4
"""
    dom, laws = ac.parse(src)
    assert dom == "shifted_integer_splits"
    prog = ac.compile_release(laws)
    assert prog["outputs"]["half_lo"] == {"form": "quotient", "field": "n", "modulus": 2, "offset": -1}
    assert prog["outputs"]["ceil_tri"] == {"form": "quotient", "field": "n", "modulus": 3, "offset": 2}
    assert prog["outputs"]["page"] == {"form": "quotient", "field": "k", "modulus": 4, "offset": -1}
    assert prog["outputs"]["slot"] == {"form": "remainder", "field": "k", "modulus": 4, "offset": -1}
    assert ac.formula(prog["outputs"]["half_lo"]) == "(n - 1) // 2"
    assert ac.formula(prog["outputs"]["ceil_tri"]) == "(n + 2) // 3"
    assert ac.formula(prog["outputs"]["slot"]) == "(k - 1) % 4"

    # Empty-space extrapolation (both large integers and origin sign-flip n=0 -> half_lo=-1)
    assert ac.assess(prog, {"n": 100}, laws)["predicted"] == {
        "half_hi": Fraction(50), "half_lo": Fraction(49),
        "ceil_tri": Fraction(34), "parity": Fraction(0), "total": Fraction(100),
    }
    assert ac.assess(prog, {"k": 13}, laws)["predicted"] == {
        "page": Fraction(3), "slot": Fraction(0),
    }

    # Separates continuous Q invariants from discrete Z-lattice conservation laws cleanly
    invs = {inv["equation"]: inv for inv in ac.output_invariants(prog, laws)}
    assert invs["2 * half_hi + parity = n"]["kind"] == "euclidean_decomposition"
    assert invs["4 * page + slot = k - 1"]["kind"] == "euclidean_decomposition"
    assert invs["total - half_hi - half_lo = 1"]["kind"] == "lattice_conservation"
    assert invs["total - half_hi - half_lo = 1"]["domain"] == "integer"
    assert invs["half_hi + parity - half_lo = 1"]["kind"] == "lattice_conservation"

    # CLI audit annotates Z-lattice laws honestly
    ac_file = tmp_path / "shifted.ac"
    ac_file.write_text(src, encoding="utf-8")
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = cli.main(["audit", str(ac_file), "--limit", "4"])
    assert rc == 0
    out = buf.getvalue()
    assert "(n - 1) // 2" in out
    assert "total - half_hi - half_lo = 1   [Z-lattice," in out
    assert "4 * page + slot = k - 1" in out


def test_electrical_circuits_ac_and_multi_schema_probe_fairness():
    """Verify electrical_circuits.ac (5 symbolic engines + Q/Z split) and no multi-schema probe starvation."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "electrical_circuits.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "electrical_circuits" and len(laws) == 4
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []

    # 1. Unobserved silicon diode forward knee V_f = 7/10 V rediscovered strictly from empty space
    assert prog["outputs"]["v_diode_out"]["form"] == "guarded"
    assert ac.assess(prog, {"v_src": Fraction(7, 10)}, laws)["predicted"]["v_diode_out"] == Fraction(0)
    assert ac.assess(prog, {"v_src": Fraction(17, 10)}, laws)["predicted"]["v_diode_out"] == Fraction(1)

    # 2. Resistor network parallel harmonic mean + KVL conservation + negative-R singularity
    r_eval = ac.assess(prog, {"r1": 3, "r2": 6}, laws)["predicted"]
    assert r_eval["r_parallel"] == Fraction(2)
    assert r_eval["v1_frac"] + r_eval["v2_frac"] == Fraction(1)

    # 3. KCL affine conservation hyperplane
    assert prog["outputs"]["kcl_conserved"]["form"] == "predicate"
    assert ac.assess(prog, {"i_in1": 5, "i_in2": 7, "i_out1": 4, "i_out2": 8}, laws)["predicted"]["kcl_conserved"] is True
    assert ac.assess(prog, {"i_in1": 5, "i_in2": 7, "i_out1": 4, "i_out2": 9}, laws)["predicted"]["kcl_conserved"] is False

    # 4. Multi-schema probe fairness: 4th schema (n_bins) must NOT be starved by 81-row KCL grid
    probes = ac.probe_empty_space(prog, laws, limit=8)
    assert any(p["kind"] == "rational_pole" and "r_parallel" in p["unknown_holes"] for p in probes)
    assert any(p["kind"] == "guard_knee" and p["inputs"] == {"v_src": Fraction(7, 10)} for p in probes)
    assert any(p["inputs"] == {"n_bins": Fraction(0)} and "neg_bins" in p["sign_inversions"] for p in probes)

    # 5. All 7 conservation laws get non-zero empty-space verification AND accurate Q vs Z-lattice typing
    invs = {inv["equation"]: inv for inv in ac.output_invariants(prog, laws)}
    assert len(invs) == 7
    assert all(inv["empty_space_checked"] >= 3 for inv in invs.values())
    assert invs["v1_frac + v2_frac = 1"]["kind"] == "affine_conservation"
    assert invs["dma_words_ceil - dma_word_idx = 1"]["kind"] == "affine_conservation"
    assert invs["total_bins - neg_bins - pos_bins = 1"]["kind"] == "lattice_conservation"
    assert invs["total_bins - neg_bins - pos_bins = 1"]["domain"] == "integer"
    assert invs["4 * dma_word_idx + dma_byte_lane = n_bins - 1"]["kind"] == "euclidean_decomposition"


def test_stage0_predicate_hyperplane_witness_and_tolerance_wall():
    """Stage-0 probes emit unseen on-hyperplane True witnesses and sharp tolerance walls."""
    from fractions import Fraction

    # 1. Both Planck hyperplanes (quantum_free: hbar=0, gravity_free: G=0) yield unseen True witnesses
    planck_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "planck_thermo_bridge.ac"
    _, p_laws = ac.parse(planck_path.read_text(encoding="utf-8"))
    p_prog = ac.compile_release(p_laws)
    p_probes = ac.probe_empty_space(p_prog, p_laws, limit=6)
    hw = [p for p in p_probes if p["kind"] == "hyperplane_witness"]
    assert len(hw) == 2
    assert any(p["predicted"]["quantum_free"] is True and p["predicted"]["hbar_exp"] == 0 for p in hw)
    assert any(p["predicted"]["gravity_free"] is True and p["predicted"]["g_exp"] == 0 for p in hw)

    # 2. Tolerance band |a - b| <= r emits both diagonal-shift True witness and half-step outside wall False
    bal_src = """domain tol_probe
law band
    for a in [1, 2, 3, 4]
    for b in [1, 2, 3, 4]
    for r in [0, 1, 2]
    expect ok = (a - b <= r and b - a <= r)
"""
    _, b_laws = ac.parse(bal_src)
    b_prog = ac.compile_release(b_laws)
    assert b_prog["outputs"]["ok"]["form"] == "predicate"
    assert b_prog["outputs"]["ok"]["op"] == "abs_le"
    b_probes = ac.probe_empty_space(b_prog, b_laws, limit=6)
    tw = [p for p in b_probes if p["kind"] == "tolerance_wall"]
    assert len(tw) == 2
    assert any(p["predicted"]["ok"] is True and p["inputs"]["a"] > Fraction(4) for p in tw)
    assert any(p["predicted"]["ok"] is False for p in tw)


def test_minmax_engine_discovers_stoichiometry_put_call_parity_and_creases():
    """Engine #9 minmax discovers continuous 2-face oblique hinges, conservation laws, and unseen creases."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "stoichiometry_and_hinges.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "stoichiometry_and_hinges" and len(laws) == 3
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []

    # All 8 nonlinear piecewise outputs compile cleanly to `minmax`
    for k in ("water_mol", "excess_h2", "excess_o2", "call_payoff", "put_payoff", "straddle", "out_db", "gain_reduction"):
        assert prog["outputs"][k]["form"] == "minmax"
    assert prog["outputs"]["water_mol"]["op"] == "min"
    assert prog["outputs"]["call_payoff"]["op"] == "max"
    assert prog["outputs"]["out_db"]["op"] == "min"

    # Unseen empty-space predictions across all 3 laws
    w = ac.assess(prog, {"n_h2": 100, "n_o2": 30}, laws)["predicted"]
    assert w == {"water_mol": Fraction(60), "excess_h2": Fraction(40), "excess_o2": Fraction(0),
                 "h2_feed": Fraction(100), "o2_feed": Fraction(30)}
    opt = ac.assess(prog, {"spot": 125, "strike": 100}, laws)["predicted"]
    assert opt == {"call_payoff": Fraction(25), "put_payoff": Fraction(0),
                   "straddle": Fraction(25), "forward": Fraction(25)}
    dsp = ac.assess(prog, {"in_db": 20, "thresh_db": 10}, laws)["predicted"]
    assert dsp == {"out_db": Fraction(15), "gain_reduction": Fraction(5), "in_mirror": Fraction(20)}

    # All 6 cross-branch conservation laws discovered automatically (5 affine + 1 quadratic |S-K|^2 = (S-K)^2!)
    eqs = {inv["equation"] for inv in ac.output_invariants(prog, laws)}
    assert eqs == {
        "call_payoff - forward - put_payoff = 0",
        "call_payoff + put_payoff - straddle = 0",
        "forward^2 - straddle^2 = 0",
        "2 * excess_o2 + water_mol - 2 * o2_feed = 0",
        "excess_h2 + water_mol - h2_feed = 0",
        "gain_reduction + out_db - in_mirror = 0",
    }

    # Stage-0 probes find unseen crease points along all 3 oblique/diagonal hinges
    probes = ac.probe_empty_space(prog, laws, limit=6)
    knees = [p for p in probes if p["kind"] == "hinge_knee"]
    assert len(knees) >= 3
    assert any(p["inputs"].get("n_h2") == 2 * p["inputs"].get("n_o2") for p in knees if "n_h2" in p["inputs"])
    assert any(p["inputs"].get("spot") == p["inputs"].get("strike") for p in knees if "spot" in p["inputs"])
    assert any(p["inputs"].get("in_db") == p["inputs"].get("thresh_db") for p in knees if "in_db" in p["inputs"])


def test_behavior_parse_exact_decimal_rationals_without_float_drift():
    """behavior.number parses non-dyadic decimals (0.1, CODATA h) to exact Fractions, unlocking O(1) parse rules."""
    from fractions import Fraction
    from prism.ac import behavior

    src = """domain decimal_parser
law d1
    given s = "0.1"
    expect y = 1/10
law d2
    given s = "0.2"
    expect y = 1/5
law d3
    given s = "0.3"
    expect y = 3/10
law d4
    given s = "0.5"
    expect y = 1/2
"""
    _, laws = ac.parse(src)
    prog = ac.compile_release(laws)
    # Collapses from a 4-node memorizing equals-chain to a 1-node exact ["parse", "s"] leaf
    assert prog["outputs"]["y"]["program"]["tree"] == {"emit": [["parse", "s"]], "vector": False}
    comp = ac.rule_compression(prog, laws)
    assert comp["outputs"]["y"]["nodes"] == 1
    assert comp["outputs"]["y"]["posture"] == "COMPRESSING_LAW"

    assert ac.assess(prog, {"s": "0.4"}, laws)["predicted"]["y"] == Fraction(2, 5)
    assert ac.assess(prog, {"s": "6.62607015e-34"}, laws)["predicted"]["y"] == Fraction(662607015, 10**42)
    assert ac.assess(prog, {"s": "0e-500"}, laws)["predicted"]["y"] == Fraction(0)
    assert ac.assess(prog, {"s": "not-a-num"}, laws)["unknown"] == ["y"]
    assert ac.assess(prog, {"s": "1e1000000"}, laws)["unknown"] == ["y"]
    assert ac.assess(prog, {"s": "1_000"}, laws)["unknown"] == ["y"]
    assert ac.assess(prog, {"s": " 0.1 "}, laws)["unknown"] == ["y"]
    assert behavior.number("17.5") == Fraction(35, 2)


def test_minmax_3d_continuation_extend_and_distinguishing_strip():
    """ac.extend upgrades 2-D min(cap, x) to 3-D min(x, bonus + cap) and probes the distinguishing strip."""
    from fractions import Fraction

    src = """domain cap_3d
law base_cap
    for x in [1, 2, 3, 4, 5, 6]
    for cap in [1, 2, 3, 4, 5, 6]
    expect out = x if x <= cap else cap

law boosted_cap
    for x in [1, 2, 3, 4, 5, 6]
    for cap in [1, 2, 3, 4, 5, 6]
    for bonus in [0, 2, 4]
    default bonus = 0
    expect out = x if x <= cap + bonus else cap + bonus
"""
    _, laws = ac.parse(src)
    v1 = ac.compile_release(laws[:1])
    v2, decisions = ac.extend(v1, laws)
    assert v1["outputs"]["out"]["form"] == "minmax"
    assert v2["outputs"]["out"]["form"] == "minmax"
    assert decisions["out"]["status"] == "changed"
    assert ac.assess(v2, {"x": 10, "cap": 5, "bonus": 3}, laws)["predicted"]["out"] == Fraction(8)

    # Distinguishing probes vs v1 land inside the strip cap < x <= cap + bonus (even at unseen bonus=1)
    probes = ac.probe_empty_space(v2, laws, prior=v1, limit=4)
    assert all(p.get("distinguishes") is True for p in probes)
    assert any(p["inputs"].get("bonus") == Fraction(1) for p in probes)


def test_guards_2d_same_axis_double_clamp_and_multi_value_interior():
    """guards.infer & infer_self peel double-sided clamps on the same axis even when 2-D interior values repeat."""
    from fractions import Fraction

    # Self-guarded (no companion) AND with companion linear rule: both must compress (4 nodes, not 37-node decision)
    for extra in ("", "    expect raw = x + y\n"):
        src = f"""domain double_clamp_2d
law clamped
    for x in [0, 1, 2, 3, 4, 5, 6, 7, 8]
    for y in [1, 2, 3]
{extra}    expect out = 0 if x < 2 else (20 if x > 6 else x + y)
"""
        _, laws = ac.parse(src)
        prog = ac.compile_release(laws)
        assert prog["outputs"]["out"]["form"] == "guarded"
        assert len(prog["outputs"]["out"]["guards"]) == 2
        comp = ac.rule_compression(prog, laws)
        assert comp["outputs"]["out"]["posture"] == "COMPRESSING_LAW"
        assert comp["outputs"]["out"]["nodes"] <= 5
        assert ac.assess(prog, {"x": -5, "y": 9}, laws)["predicted"]["out"] == Fraction(0)
        assert ac.assess(prog, {"x": 4, "y": 10}, laws)["predicted"]["out"] == Fraction(14)
        assert ac.assess(prog, {"x": 9, "y": 1}, laws)["predicted"]["out"] == Fraction(20)


def test_thermodynamics_carnot_ac_discovers_poles_third_law_and_duality():
    """Verify thermodynamics_carnot.ac: Carnot duality, T_h=0 & T_h=T_c poles, Third Law, radiator minmax, Clausius."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "thermodynamics_carnot.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "thermodynamics_carnot" and len(laws) == 3
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []

    # Third Law limit (T_cold = 0 -> eta = 1), Carnot efficiency at (300 K, 600 K -> 1/2), passive cooling, Clausius
    assert ac.assess(prog, {"t_cold": 0, "t_hot": 500}, laws)["predicted"]["carnot_eff"] == Fraction(1)
    carnot = ac.assess(prog, {"t_cold": 300, "t_hot": 600}, laws)["predicted"]
    assert carnot == {
        "carnot_eff": Fraction(1, 2), "waste_frac": Fraction(1, 2),
        "cop_heat_pump": Fraction(2), "cop_refrigerator": Fraction(1),
    }
    assert ac.assess(prog, {"t_in": 40, "t_sink": 25}, laws)["predicted"] == {
        "t_out": Fraction(25), "q_rejected": Fraction(15), "t_in_ref": Fraction(40),
    }
    assert ac.assess(prog, {"ds1": 5, "ds2": -2, "ds3": -3}, laws)["predicted"]["is_reversible"] is True

    # All 5 exact conservation laws (3 affine + 2 multiplicative Carnot duality laws!)
    eqs = {inv["equation"] for inv in ac.output_invariants(prog, laws)}
    assert eqs == {
        "cop_heat_pump - cop_refrigerator = 1",
        "carnot_eff + waste_frac = 1",
        "q_rejected + t_out - t_in_ref = 0",
        "carnot_eff * cop_heat_pump = 1",
        "carnot_eff * cop_refrigerator = waste_frac",
    }

    # Both singularities (T_h=0 & T_h=T_c), unseen radiator ridge, and unseen Clausius hyperplane witness
    probes = ac.probe_empty_space(prog, laws, limit=6)
    assert any(p["inputs"].get("t_hot") == Fraction(0) and "carnot_eff" in p["unknown_holes"] for p in probes)
    assert any(
        "t_hot" in p["inputs"] and p["inputs"]["t_hot"] == p["inputs"].get("t_cold")
        and "cop_heat_pump" in p["unknown_holes"]
        for p in probes
    )
    assert any(p["kind"] == "hinge_knee" and p["inputs"] == {"t_in": Fraction(13), "t_sink": Fraction(13)} for p in probes)
    assert any(p["kind"] == "hyperplane_witness" and p["predicted"].get("is_reversible") is True for p in probes)


def test_orbital_mechanics_ac_discovers_event_horizon_minkowski_kepler_and_virial():
    """Verify orbital_mechanics.ac: Schwarzschild event horizon r=r_s, Minkowski r_s=0, Kepler apsides, Virial 2K+U=0."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "orbital_mechanics.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "orbital_mechanics" and len(laws) == 3
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []

    # Flat Minkowski limit (r_s=0 -> g_tt=g_rr=1), photon sphere r = 3/2 r_s -> g_tt=1/3, g_rr=3
    assert ac.assess(prog, {"r_s": 0, "r": 10}, laws)["predicted"] == {
        "compactness": Fraction(0), "metric_gtt": Fraction(1),
        "metric_grr": Fraction(1), "redshift_sq_minus_1": Fraction(0),
    }
    ps = ac.assess(prog, {"r_s": 2, "r": 3}, laws)["predicted"]
    assert ps["metric_gtt"] == Fraction(1, 3) and ps["metric_grr"] == Fraction(3)
    assert ac.assess(prog, {"r1": 10, "r2": 4}, laws)["predicted"] == {
        "periapsis": Fraction(4), "apoapsis": Fraction(10),
        "semi_major": Fraction(7), "focal_dist": Fraction(6),
    }
    assert ac.assess(prog, {"k_avg": 7, "u_avg": -14}, laws)["predicted"]["is_virial_bound"] is True

    # All 6 conservation laws (4 affine + 2 multiplicative Schwarzschild metric laws!)
    eqs = {inv["equation"] for inv in ac.output_invariants(prog, laws)}
    assert eqs == {
        "apoapsis - focal_dist - periapsis = 0",
        "apoapsis + periapsis - 2 * semi_major = 0",
        "compactness + metric_gtt = 1",
        "metric_grr - redshift_sq_minus_1 = 1",
        "metric_grr * metric_gtt = 1",
        "compactness * metric_grr = redshift_sq_minus_1",
    }

    # Both Schwarzschild singularities (r=0 and event horizon r=r_s), unseen circular ridge, Virial witness
    probes = ac.probe_empty_space(prog, laws, limit=8)
    assert any(p["inputs"].get("r") == Fraction(0) and "metric_gtt" in p["unknown_holes"] for p in probes)
    assert any(
        "r" in p["inputs"] and p["inputs"]["r"] == p["inputs"].get("r_s")
        and "metric_grr" in p["unknown_holes"]
        for p in probes
    )
    assert any(p["kind"] == "hinge_knee" and p["inputs"] == {"r1": Fraction(7), "r2": Fraction(7)} for p in probes)
    assert any(p["kind"] == "hyperplane_witness" and p["predicted"].get("is_virial_bound") is True for p in probes)


def test_bayes_and_barycentric_ac_discovers_3var_deg22_and_avoids_cubic_overfit():
    """Verify 3-var deg-(2,2) Bayes' Theorem, 4-var center of mass, and underdetermined-poly deferral."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "bayes_and_barycentric.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "bayes_and_barycentric" and len(laws) == 3
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []

    # Every single output compiles cleanly as exact rational (w1/w2 NOT overfit by underdetermined cubic!)
    for k in ("p_post", "p_false_alarm", "x_cm", "w1", "w2", "wa", "wb", "wc"):
        assert prog["outputs"][k]["form"] == "rational"

    # Unseen classic rare-disease Bayes paradox: p=1/100, sens=99/100, fpr=1/100 -> p_post = 99/198 = 1/2!
    rare = ac.assess(prog, {"p": Fraction(1, 100), "sens": Fraction(99, 100), "fpr": Fraction(1, 100)}, laws)["predicted"]
    assert rare == {"p_post": Fraction(1, 2), "p_false_alarm": Fraction(1, 2)}

    # Unseen 4-variable center of mass (m1=10, x1=0, m2=30, x2=8 -> x_cm=6, w1=1/4, w2=3/4)
    cm = ac.assess(prog, {"m1": 10, "m2": 30, "x1": 0, "x2": 8}, laws)["predicted"]
    assert cm == {"x_cm": Fraction(6), "w1": Fraction(1, 4), "w2": Fraction(3, 4)}

    # All 3 simplex / probability conservation laws discovered automatically
    eqs = {inv["equation"] for inv in ac.output_invariants(prog, laws)}
    assert eqs == {"p_false_alarm + p_post = 1", "w1 + w2 = 1", "wa + wb + wc = 1"}

    # All 3 rational poles surfaced as top-3 probes
    probes = ac.probe_empty_space(prog, laws, limit=6)
    poles = [p for p in probes if p["kind"] == "rational_pole"]
    assert len(poles) >= 3
    assert any("p_post" in p["unknown_holes"] for p in poles)
    assert any("x_cm" in p["unknown_holes"] for p in poles)
    assert any("wa" in p["unknown_holes"] for p in poles)


def test_boolean_monotone_half_line_predicates_and_gap_bisection():
    """1-D monotone thresholds (ge/le) compress cleanly, bisect their undecided gap, and fail closed on ties."""
    from fractions import Fraction

    src = """domain thresholds
law half_lines
    for h in [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    expect is_ot = (h > 6)
    expect is_low = (h <= 3)
"""
    _, laws = ac.parse(src)
    prog = ac.compile_release(laws)
    assert prog["outputs"]["is_ot"] == {"form": "predicate", "op": "ge", "field": "h", "threshold": "7"}
    assert prog["outputs"]["is_low"] == {"form": "predicate", "op": "le", "field": "h", "threshold": "3"}
    assert ac.formula(prog["outputs"]["is_ot"]) == "h >= 7"
    assert ac.formula(prog["outputs"]["is_low"]) == "h <= 3"

    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == []
    assert comp["outputs"]["is_ot"]["compression_ratio"] == 5.0
    assert ac.assess(prog, {"h": 11}, laws)["predicted"] == {"is_ot": True, "is_low": False}
    assert ac.assess(prog, {"h": -5}, laws)["predicted"] == {"is_ot": False, "is_low": True}

    # Stage-0 bisects the exact undecided gaps: 13/2 between (6, 7) and 7/2 between (3, 4)
    probes = ac.probe_empty_space(prog, laws, limit=6)
    walls = [p["inputs"]["h"] for p in probes if p["kind"] == "threshold_gap"]
    assert Fraction(13, 2) in walls and Fraction(7, 2) in walls

    # Correlated axes (a == b) must fail closed rather than picking an arbitrary axis
    tie_src = """domain correlated_tie
law same_axis
    for a in [1, 2, 3, 4, 5, 6]
    for b in [1, 2, 3, 4, 5, 6]
    where a == b
    expect hi = (a >= 4)
"""
    _, t_laws = ac.parse(tie_src)
    t_prog = ac.compile_release(t_laws)
    assert t_prog["outputs"]["hi"]["form"] != "predicate"


def test_multivariable_affine_halfspace_predicates_nyquist_orbit_and_triangle():
    """Exact 2-D/3-D affine half-space predicates (`le_zero`/`lt_zero`) discover Nyquist, bound orbits, and 3-D triangle."""
    from fractions import Fraction

    src = """domain halfspace_physics
law nyquist_alias_free
    for f_sig in [1, 2, 3, 4, 5]
    for f_sample in [2, 4, 6, 8, 10, 12]
    expect alias_free = (2 * f_sig <= f_sample)

law bound_orbit_energy
    for k in [1, 2, 3, 4, 5]
    for u in [-6, -5, -4, -3, -2, -1]
    expect is_bound = (k + u < 0)

law triangle_inequality
    for a in [1, 2, 3, 4]
    for b in [1, 2, 3, 4]
    for c in [1, 2, 3, 4, 5]
    expect tri_ab = (a + b > c)
"""
    _, laws = ac.parse(src)
    prog = ac.compile_release(laws)
    assert prog["outputs"]["alias_free"]["form"] == "predicate" and prog["outputs"]["alias_free"]["op"] == "le_zero"
    assert prog["outputs"]["is_bound"]["form"] == "predicate" and prog["outputs"]["is_bound"]["op"] == "lt_zero"
    assert prog["outputs"]["tri_ab"]["form"] == "predicate" and prog["outputs"]["tri_ab"]["op"] == "lt_zero"

    assert ac.assess(prog, {"f_sig": 22050, "f_sample": 44100}, laws)["predicted"]["alias_free"] is True
    assert ac.assess(prog, {"f_sig": 22051, "f_sample": 44100}, laws)["predicted"]["alias_free"] is False
    assert ac.assess(prog, {"k": 10, "u": -11}, laws)["predicted"]["is_bound"] is True
    assert ac.assess(prog, {"k": 10, "u": -10}, laws)["predicted"]["is_bound"] is False
    assert ac.assess(prog, {"a": 10, "b": 10, "c": 19}, laws)["predicted"]["tri_ab"] is True
    assert ac.assess(prog, {"a": 3, "b": 4, "c": 7}, laws)["predicted"]["tri_ab"] is False

    # Stage-0 probes hit unseen boundary hyperplane witnesses on all 3 inequalities
    probes = ac.probe_empty_space(prog, laws, limit=6)
    hw = [p for p in probes if p["kind"] == "hyperplane_witness"]
    assert any(p["inputs"] == {"f_sig": Fraction(6), "f_sample": Fraction(12)} and p["predicted"]["alias_free"] is True for p in hw)
    assert any(p["inputs"] == {"k": Fraction(6), "u": Fraction(-6)} and p["predicted"]["is_bound"] is False for p in hw)
    assert any("a" in p["inputs"] and p["inputs"]["a"] + p["inputs"]["b"] == p["inputs"]["c"] and p["predicted"]["tri_ab"] is False for p in hw)


def test_euclid_inequalities_ac_discovers_all_5_predicate_ops_and_phase_gaps():
    """Verify euclid_inequalities.ac compiles all 14 outputs across 5 predicate ops + minmax + 3 conservation laws."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "euclid_inequalities.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "euclid_inequalities" and len(laws) == 4
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []

    # All 5 geometric boolean predicate ops appear cleanly in one public scientific suite
    pred_ops = {k: prog["outputs"][k]["op"] for k in ("ab_gt_c", "is_alias_free", "is_bound_orbit", "is_solid", "is_liquid", "is_vapor")}
    assert pred_ops == {
        "ab_gt_c": "lt_zero",
        "is_alias_free": "le_zero",
        "is_bound_orbit": "lt_zero",
        "is_solid": "le",
        "is_liquid": "interval",
        "is_vapor": "ge",
    }

    # All 4 conservation laws discovered automatically (3 affine Q + 1 exact boolean_partition);
    # the gapped 3-phase water diagram (sum==1 on all 12 verified rows) is HONESTLY REFUTED in empty space!
    invs = {inv["equation"]: inv for inv in ac.output_invariants(prog, laws)}
    assert set(invs) == {
        "alias_excess_hz + nyquist_margin - headroom_hz = 0",
        "binding_energy + total_energy - escape_excess = 0",
        "perimeter - 2 * semiperimeter = 0",
        "is_alias_free + is_aliased = 1",
    }
    assert invs["is_alias_free + is_aliased = 1"]["kind"] == "boolean_partition"
    assert "is_liquid + is_solid + is_vapor = 1" not in invs

    # Pure-boolean domain (zero numeric outputs) also certifies a true 3-way partition
    tri_bool = """domain sign_partition
law trichotomy
    for x in [-4, -3, -2, -1, 0, 1, 2, 3, 4]
    for y in [-4, -3, -2, -1, 0, 1, 2, 3, 4]
    expect is_lt = (x < y)
    expect is_eq = (x == y)
    expect is_gt = (x > y)
"""
    _, tb_laws = ac.parse(tri_bool)
    tb_prog = ac.compile_release(tb_laws)
    tb_invs = ac.output_invariants(tb_prog, tb_laws)
    assert any(inv["kind"] == "boolean_partition" and inv["equation"] == "is_eq + is_gt + is_lt = 1" for inv in tb_invs)

    # Empty-space Stage-0 probes discover the unspecified phase-transition gaps (temp_c=19 & 81 -> all 3 False!)
    probes = ac.probe_empty_space(prog, laws, limit=8)
    assert any(p["kind"] == "interval_wall" and p["inputs"] == {"temp_c": Fraction(19)} and all(v is False for v in p["predicted"].values()) for p in probes)
    assert any(p["kind"] == "interval_wall" and p["inputs"] == {"temp_c": Fraction(81)} and all(v is False for v in p["predicted"].values()) for p in probes)
    assert any(p["kind"] == "hinge_knee" and p["inputs"] == {"f_sig": Fraction(6), "f_sample": Fraction(12)} for p in probes)


def test_ac_diff_cli_and_diff_releases_conservation_and_drift(tmp_path):
    """`prism ac diff` reports formula changes, basis-invariant conservation deltas, drift, and distinguishing probes."""
    import contextlib, io
    from prism.ac import cli

    old_ac = tmp_path / "v1.ac"
    new_ac = tmp_path / "v2.ac"
    old_ac.write_text(
        "domain water_v1\n"
        "law rxn\n"
        "    for h2 in [1, 2, 3, 4, 5, 6]\n"
        "    for o2 in [1, 2, 3, 4, 5, 6]\n"
        "    expect water_mol = h2 if h2 <= 2 * o2 else 2 * o2\n"
        "    expect excess_h2 = 0 if h2 <= 2 * o2 else h2 - 2 * o2\n"
        "    expect h2_feed = h2\n",
        encoding="utf-8",
    )
    # Revised file introduces a +1 stoichiometric leak on excess_h2 AND adds excess_o2 + o2_feed
    new_ac.write_text(
        "domain water_v2\n"
        "law rxn\n"
        "    for h2 in [1, 2, 3, 4, 5, 6]\n"
        "    for o2 in [1, 2, 3, 4, 5, 6]\n"
        "    expect water_mol = h2 if h2 <= 2 * o2 else 2 * o2\n"
        "    expect excess_h2 = 0 if h2 <= 2 * o2 else h2 - 2 * o2 + 1\n"
        "    expect h2_feed = h2\n"
        "    expect excess_o2 = 0 if 2 * o2 <= h2 else o2 - h2 / 2\n"
        "    expect o2_feed = o2\n",
        encoding="utf-8",
    )

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = cli.main(["diff", str(old_ac), str(new_ac), "--limit", "4"])
    assert rc == 0
    out = buf.getvalue()
    assert "PRISM AC DIFF | water_v1 -> water_v2" in out
    assert "[LOST !]   excess_h2 + water_mol - h2_feed = 0" in out
    assert "[GAINED +] 2 * excess_o2 + water_mol - 2 * o2_feed = 0" in out
    assert "[DRIFT !] excess_h2" in out

    # JSON output round-trips cleanly through ac.decode
    jbuf = io.StringIO()
    with contextlib.redirect_stdout(jbuf):
        rc2 = cli.main(["diff", str(old_ac), str(new_ac), "--json", "--limit", "4"])
    assert rc2 == 0
    payload = ac.decode(jbuf.getvalue())
    assert "excess_h2" in payload["formulas"]["changed"]
    assert "excess_o2" in payload["formulas"]["added"]
    assert "excess_h2 + water_mol - h2_feed = 0" in payload["invariants"]["lost"]
    assert payload["broken_prior_expectations"]
    assert any(p.get("distinguishes") for p in payload["probes"])

    # Reverse-probe fallback (when new_laws deletes an output so new_laws's own empty space
    # has zero divergences) MUST still report divergent[k] as prior=OLD -> current=NEW!
    old_two_src = """domain shrink_v1

law linear_y
    for x in [1, 2, 3, 4]
    expect y = 2 * x

law removed_z
    for a in [1, 2, 3, 4]
    expect z = 3 * a
"""
    new_one_src = """domain shrink_v2

law linear_y
    for x in [1, 2, 3, 4]
    expect y = 2 * x
"""
    _, o_laws = ac.parse(old_two_src)
    _, n_laws = ac.parse(new_one_src)
    rep_rev = ac.diff_releases(ac.compile_release(o_laws), o_laws, ac.compile_release(n_laws), n_laws, limit=4)
    assert "z" in rep_rev["formulas"]["removed"]
    dist_rev = [p for p in rep_rev["probes"] if p.get("distinguishes")]
    assert dist_rev, "expected reverse empty-space witness for removed output z"
    pr0 = dist_rev[0]
    assert "z" in pr0["divergent"]
    assert pr0["divergent"]["z"]["prior"] == 3 * pr0["inputs"]["a"]
    assert pr0["divergent"]["z"]["current"] is None
    assert "z" not in pr0["predicted"]

    # CLI diff also accepts a verified prism-ac-1 learned artifact directory (manifest.json + proposed.ac)
    learned_src = new_one_src + "\nlaw linear_y_ext\n    for x in [5, 6]\n    expect y = 2 * x\n"
    learned_dir = tmp_path / "learned_v2"
    learned_dir.mkdir()
    (learned_dir / "proposed.ac").write_text(learned_src, encoding="utf-8")
    replayed_v2 = ac.replay(learned_src, 1, 2)
    manifest_v2 = {
        "format": "prism-ac-1",
        "base": 1,
        "revised": 2,
        "source_sha256": cli._hash(learned_src),
        "program_sha256": cli._hash(cli._dump(replayed_v2)),
    }
    (learned_dir / "manifest.json").write_text(json.dumps(manifest_v2), encoding="utf-8")
    old_two_path = tmp_path / "shrink_v1.ac"
    old_two_path.write_text(old_two_src, encoding="utf-8")
    dbuf = io.StringIO()
    with contextlib.redirect_stdout(dbuf):
        rc3 = cli.main(["diff", str(old_two_path), str(learned_dir), "--limit", "2"])
    assert rc3 == 0
    dout = dbuf.getvalue()
    assert "- z" in dout
    assert "-> None)" in dout


def test_quantum_hydrogen_rydberg_and_active_rational_and_origin_cone():
    """Verify degree-(2,4) active-subset rational discovery, |a| <= r cones, and quantum_hydrogen_rydberg.ac."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "quantum_hydrogen_rydberg.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "quantum_hydrogen_rydberg" and len(laws) == 5
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []
    assert all(v["posture"] == "COMPRESSING_LAW" for v in comp["outputs"].values())

    # 1. Exact degree-(2,4) Rydberg rationals via active-variable projection (28x compression)
    for k in ("nu_12", "nu_23", "nu_13"):
        assert prog["outputs"][k]["form"] == "rational"
    assert ac.formula(prog["outputs"]["nu_12"]) == "(-1 * n1 * n1 + n2 * n2) / (n1 * n1 * n2 * n2)"

    # Predict unseen Humphreys/infrared transitions (n1=6, n2=10, n3=12) + absorption sign flip
    hum = ac.assess(prog, {"n1": 6, "n2": 10, "n3": 12}, laws)["predicted"]
    assert hum["nu_12"] == Fraction(1, 36) - Fraction(1, 100)
    assert hum["nu_23"] == Fraction(1, 100) - Fraction(1, 144)
    assert hum["nu_13"] == Fraction(1, 36) - Fraction(1, 144)
    assert hum["nu_12"] + hum["nu_23"] == hum["nu_13"]

    # 2. Origin-centered symmetric cone |m_l| <= l_orb (Zeeman magnetic quantum numbers)
    assert prog["outputs"]["zeeman_allowed"] == {
        "form": "predicate", "op": "abs_le", "left": "m_l", "radius": "l_orb"
    }
    assert ac.formula(prog["outputs"]["zeeman_allowed"]) == "|m_l| <= l_orb"
    assert ac.assess(prog, {"l_orb": 5, "m_l": -5}, laws)["predicted"]["zeeman_allowed"] is True
    assert ac.assess(prog, {"l_orb": 4, "m_l": Fraction(9, 2)}, laws)["predicted"]["zeeman_allowed"] is False

    # 3. Automatic discovery of all 6 cross-output conservation laws (incl. Ritz & boolean partition)
    invs = {inv["equation"]: inv for inv in ac.output_invariants(prog, laws)}
    assert invs["nu_12 + nu_23 - nu_13 = 0"]["kind"] == "affine_conservation"
    assert invs["angular_nodes + radial_nodes - total_nodes = 0"]["kind"] == "affine_conservation"
    assert invs["subshell_states - 4 * angular_nodes = 2"]["kind"] == "affine_conservation"
    assert invs["j_max + j_min - j_sum_bounds = 0"]["kind"] == "affine_conservation"
    assert invs["j_diff_bounds + j_min - j_max = 0"]["kind"] == "affine_conservation"
    assert invs["is_forbidden_orbital + is_valid_orbital = 1"]["kind"] == "boolean_partition"

    # 4. Empty-space poles (n1=0, n2=0, n3=0) and Clebsch-Gordan singlet hinge (j1=7, j2=7)
    probes = ac.probe_empty_space(prog, laws, limit=12)
    pole_inputs = [p["inputs"] for p in probes if p["kind"] == "rational_pole"]
    assert any(inp.get("n1") == 0 for inp in pole_inputs)
    assert any(inp.get("n2") == 0 for inp in pole_inputs)
    assert any(inp.get("n3") == 0 for inp in pole_inputs)
    assert any(p["kind"] == "hinge_knee" and p["inputs"] == {"j1": 7, "j2": 7} for p in probes)

    # 5. Adversarial fail-closed checks:
    # (a) Correlated diagonal a == b must NOT falsely drop b in active-subset rational search
    diag_src = """domain diag_corr
law diag
    for a in [1, 2, 3, 4, 5, 6]
    for b in [1, 2, 3, 4, 5, 6]
    where a == b
    expect y = 1 / a
"""
    _, d_laws = ac.parse(diag_src)
    d_prog = ac.compile_release(d_laws)
    assert d_prog["outputs"]["y"]["form"] != "rational"

    # (b) Asymmetric cone (-2 * r <= a <= r) must NOT falsely fit |a| <= r
    asym_src = """domain asym_cone
law asym
    for r in [1, 2, 3, 4]
    for a in [-6, -5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5]
    expect ok = a <= r and -a <= 2 * r
"""
    _, a_laws = ac.parse(asym_src)
    a_prog = ac.compile_release(a_laws)
    assert a_prog["outputs"]["ok"].get("op") != "abs_le"


def test_coding_theory_modular_and_hensel_crt_fail_closed():
    """Verify Hensel+CRT Z/mZ mod/div affine discovery, Euclidean invariants, and fail-closed guards."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "coding_theory_modular.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "coding_theory_modular" and len(laws) == 4
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []
    assert all(v["posture"] == "COMPRESSING_LAW" for v in comp["outputs"].values())

    # 1. GF(2) Hamming (7,4) + extended SECDED (8,4) parity generators
    assert ac.formula(prog["outputs"]["p1"]) == "(d1 + d2 + d4) % 2"
    assert ac.formula(prog["outputs"]["p2"]) == "(d1 + d3 + d4) % 2"
    assert ac.formula(prog["outputs"]["p4"]) == "(d2 + d3 + d4) % 2"
    assert ac.formula(prog["outputs"]["p_secded"]) == "(d1 + d2 + d3) % 2"

    # 2. Composite Z/12Z (Hensel 2^2 + CRT 3) & Z/10Z (CRT 2*5) & prime GF(11)
    assert ac.formula(prog["outputs"]["transposed_pc"]) == "(interval + pitch) % 12"
    assert ac.formula(prog["outputs"]["octave_delta"]) == "(interval + pitch) // 12"
    assert ac.formula(prog["outputs"]["inverted_pc"]) == "(-1 * interval + 2 * pitch) % 12"
    assert ac.formula(prog["outputs"]["digit"]) == "(a + b + c_in) % 10"
    assert ac.formula(prog["outputs"]["carry"]) == "(a + b + c_in) // 10"
    assert ac.formula(prog["outputs"]["check_mod11"]) == "(x1 + 2 * x2 + 3 * x3 + 4 * x4) % 11"

    # Empty-space extrapolation (negative interval wrap & unseen ISBN weight)
    neg_wrap = ac.assess(prog, {"pitch": 0, "interval": -13}, laws)["predicted"]
    assert neg_wrap == {"transposed_pc": Fraction(11), "octave_delta": Fraction(-2), "inverted_pc": Fraction(1)}
    # 9 + 2*8 + 3*7 + 4*6 = 70 == 6*11 + 4
    assert ac.assess(prog, {"x1": 9, "x2": 8, "x3": 7, "x4": 6}, laws)["predicted"]["check_mod11"] == Fraction(4)

    # 3. Automatic Euclidean conservation laws for constant-modulus multi-variable div/mod pairs
    invs = {inv["equation"]: inv for inv in ac.output_invariants(prog, laws)}
    assert invs["10 * carry + digit = a + b + c_in"]["kind"] == "euclidean_decomposition"
    assert invs["12 * octave_delta + transposed_pc = interval + pitch"]["kind"] == "euclidean_decomposition"

    # 4. Adversarial fail-closed checks:
    # (a) Nonlinear AND gate must NOT fit mod_affine
    and_src = """domain and_gate
law gate
    for a in [0, 1]
    for b in [0, 1]
    for c in [0, 1]
    expect y = a * b
"""
    _, and_laws = ac.parse(and_src)
    assert ac.compile_release(and_laws)["outputs"]["y"]["form"] != "mod_affine"

    # (b) Even-only inputs mod 10 are rank-deficient mod 2 and must NOT guess coefficients
    even_src = """domain even_mod10
law even_only
    for a in [0, 2, 4, 6, 8]
    for b in [0, 2, 4, 6, 8]
    for c in [0, 1]
    expect y = (a + b + c) % 10
"""
    _, even_laws = ac.parse(even_src)
    assert ac.compile_release(even_laws)["outputs"]["y"]["form"] != "mod_affine"

    # (c) Binary {0,1} carry on {0,1}^3 has only 2 quotient levels (ambiguous //2 vs (+1)//3) -> fail closed
    carry_src = """domain bin_carry
law adder
    for a in [0, 1]
    for b in [0, 1]
    for c in [0, 1]
    expect carry = (a + b + c) // 2
"""
    _, carry_laws = ac.parse(carry_src)
    assert ac.compile_release(carry_laws)["outputs"]["carry"]["form"] != "div_affine"


def test_empty_space_probing_steps_below_zero_origin():
    """0-based non-negative specs MUST still emit frontier_low=-1 to catch sign-crossing bugs."""
    from fractions import Fraction

    src = """domain nonneg_mod
law pos_mod
    for a in [0, 1, 2, 3, 4, 5, 6, 7]
    for b in [2, 3, 4]
    expect rem = a % b
    expect quot = a // b
"""
    _, laws = ac.parse(src)
    prog = ac.compile_release(laws)
    probes = ac.probe_empty_space(prog, laws, limit=8)
    neg_probes = [p for p in probes if p["kind"] == "frontier_low" and p["inputs"].get("a") == Fraction(-1)]
    assert neg_probes, f"expected frontier_low probe at a=-1, got: {probes}"
    assert "quot" in neg_probes[0]["sign_inversions"]
    assert neg_probes[0]["predicted"]["quot"] == Fraction(-1)
    assert neg_probes[0]["predicted"]["rem"] == neg_probes[0]["inputs"]["b"] - 1


def test_epidemiology_kinetics_ac_sir_herd_and_michaelis_menten():
    """Verify SIR conservation, herd immunity, Michaelis-Menten active-subset rationals, and R0=1 hinges."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "epidemiology_kinetics.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "epidemiology_kinetics" and len(laws) == 4
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []
    assert all(v["posture"] == "COMPRESSING_LAW" for v in comp["outputs"].values())

    # 1. Active-subset rational projection cleanly separates 2-var occupancy from 3-var Michaelis-Menten rate
    assert ac.formula(prog["outputs"]["v_rate"]) == "(s_conc * v_max) / (k_m + s_conc)"
    assert ac.formula(prog["outputs"]["bound_frac"]) == "(s_conc) / (k_m + s_conc)"
    assert ac.formula(prog["outputs"]["free_frac"]) == "(k_m) / (k_m + s_conc)"

    # 2. Unseen real-pathogen & half-maximal enzyme predictions in exact Q
    measles = ac.assess(prog, {"beta": 15, "gamma": 1}, laws)["predicted"]
    assert measles == {"r0": Fraction(15), "endemic_s": Fraction(1, 15), "herd_crit": Fraction(14, 15)}
    half_sat = ac.assess(prog, {"v_max": 10, "k_m": 7, "s_conc": 7}, laws)["predicted"]
    assert half_sat == {"v_rate": Fraction(5), "bound_frac": Fraction(1, 2), "free_frac": Fraction(1, 2)}

    # 3. All 5 cross-output conservation laws (4 affine Q + 1 boolean partition)
    invs = {inv["equation"]: inv for inv in ac.output_invariants(prog, laws)}
    assert invs["i_next + r_next + s_next - pop_total = 0"]["kind"] == "affine_conservation"
    assert invs["endemic_s + herd_crit = 1"]["kind"] == "affine_conservation"
    assert invs["bound_frac + free_frac = 1"]["kind"] == "affine_conservation"
    assert invs["b_mirror - effective_cap - excess_trans = 0"]["kind"] == "affine_conservation"
    assert invs["is_contained + is_epidemic = 1"]["kind"] == "boolean_partition"

    # 4. Empty-space poles, R0=1 hinge, negative SIR step sign flip, and subcritical herd_crit sign flip
    probes = ac.probe_empty_space(prog, laws, limit=10)
    assert any(p["kind"] == "rational_pole" and p["inputs"] == {"beta": 2, "gamma": 0} and "r0" in p["unknown_holes"] for p in probes)
    assert any(p["kind"] == "rational_pole" and "v_rate" in p["unknown_holes"] and p["inputs"]["k_m"] + p["inputs"]["s_conc"] == 0 for p in probes)
    assert any(p["kind"] == "hinge_knee" and p["inputs"] == {"b_rate": 7, "g_rate": 7} for p in probes)
    assert any("s_next" in p["sign_inversions"] for p in probes)
    assert any("herd_crit" in p["sign_inversions"] and p["predicted"]["herd_crit"] < 0 for p in probes)


def test_behavior_conflict_and_single_scope_and_2d_guard_knee_snapping():
    """Extra unrelated fields must never bypass conflict guards or drop single-example laws;
    multi-variable expression guards (`field=None`) snap to exact continuous creases `pred == v`."""
    from fractions import Fraction
    from prism.ac import behavior

    # 1. Extra unrelated field cannot bypass behavior.execute conflict guard
    prog_conf = behavior.synthesize([
        ({"a": Fraction(1)}, "yes"),
        ({"a": Fraction(1)}, "no"),
        ({"a": Fraction(2)}, "yes"),
        ({"a": Fraction(3)}, "yes"),
    ])
    assert behavior.execute(prog_conf, {"a": Fraction(1)}) == {"unknown": "conflicting requirements"}
    assert behavior.execute(prog_conf, {"a": Fraction(1), "b": Fraction(9)}) == {"unknown": "conflicting requirements"}
    assert behavior.execute(prog_conf, {"a": Fraction(2), "b": Fraction(9)}) == {"result": "yes"}

    # 2. Single-example law inside multi-law .ac still evaluates when extra unrelated law fields are passed
    src_single = """domain multi_single
law one_fact
    given a = 1
    expect label = "ok"

law other_law
    for b in [1, 2, 3, 4]
    expect dbl = 2 * b
"""
    _, laws1 = ac.parse(src_single)
    prog1 = ac.compile_release(laws1)
    assert ac.evaluate(prog1, {"a": 1, "b": 3}) == {"label": "ok", "dbl": Fraction(6)}
    assert "label" not in ac.evaluate(prog1, {"a": 2, "b": 3})

    # 3. Malformed $rational payloads raise ValueError (rejecting scientific-notation/huge-digit DoS & 1/0)
    for bad_json in (
        '{"$rational": 123}',
        '{"$rational": "1/0"}',
        '{"$rational": "1/00"}',
        '{"$rational": " 1/2 "}',
        '{"$rational": "1_000/3"}',
        '{"$rational": "1e1000000"}',
        '{"$rational": "' + ("9" * 700) + '"}',
    ):
        with pytest.raises(ValueError):
            behavior.decode(bad_json)
    assert behavior.decode('{"$rational": "-7/10"}') == Fraction(-7, 10)
    assert behavior.decode('{"$rational": "0"}') == Fraction(0)

    # 4. 2-D clamped sum `0 if x+y < 0 else (10 if x+y > 10 else x+y)` on even grid snaps to exact creases 0 & 10
    src_2d = """domain clamp2d
law lim
    for x in [-4, -2, 0, 2, 4, 6, 8]
    for y in [-4, -2, 0, 2, 4, 6, 8]
    expect raw = x + y
    expect clamped = 0 if x + y < 0 else (10 if x + y > 10 else x + y)
"""
    _, laws2 = ac.parse(src_2d)
    prog2 = ac.compile_release(laws2)
    assert ac.formula(prog2["outputs"]["clamped"]) == "(0 if (x + y) < 0 else (10 if (x + y) > 10 else x + y))"
    assert ac.evaluate(prog2, {"x": Fraction(1, 2), "y": Fraction(0)})["clamped"] == Fraction(1, 2)
    assert ac.evaluate(prog2, {"x": Fraction(9), "y": Fraction(1, 2)})["clamped"] == Fraction(19, 2)
    assert ac.evaluate(prog2, {"x": Fraction(-1, 2), "y": Fraction(0)})["clamped"] == Fraction(0)
    assert ac.evaluate(prog2, {"x": Fraction(11), "y": Fraction(0)})["clamped"] == Fraction(10)
    # Stage-0 guard_knee probing solves BOTH oblique creases (x+y == 0 and x+y == 10) strictly outside the grid!
    probes2 = ac.probe_empty_space(prog2, laws2, limit=6)
    knees2 = [p for p in probes2 if p["kind"] == "guard_knee"]
    assert any(p["inputs"]["x"] + p["inputs"]["y"] == Fraction(0) and p["predicted"]["clamped"] == Fraction(0) for p in knees2)
    assert any(p["inputs"]["x"] + p["inputs"]["y"] == Fraction(10) and p["predicted"]["clamped"] == Fraction(10) for p in knees2)

    # 5. Discontinuous step guard MUST NOT snap past an observed jump
    src_disc = """domain step_disc
law jump
    for x in [-2, -1, 0, 1, 2, 5, 6, 7]
    expect raw = x
    expect stepped = 0 if x < 5 else x
"""
    _, laws3 = ac.parse(src_disc)
    prog3 = ac.compile_release(laws3)
    assert ac.formula(prog3["outputs"]["stepped"]) == "(0 if x < 5 else x)"


def test_digital_logic_interlocks_and_valiant_boolean_clauses():
    """Verify Valiant exact bool_and/bool_or discovery, De Morgan duals, boolean partitions, and fail-closed guards."""
    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "digital_logic_interlocks.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "digital_logic_interlocks" and len(laws) == 3
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []
    assert all(v["posture"] == "COMPRESSING_LAW" for v in comp["outputs"].values())

    # 1. Exact symbolic De Morgan duals + automatic elimination of irrelevant varying flags (shift_day, log_enabled)
    assert ac.formula(prog["outputs"]["go_launch"]) == "fuel_ready and not manual_abort and nav_locked and not range_fault and weather_clear"
    assert ac.formula(prog["outputs"]["scrub_launch"]) == "not fuel_ready or manual_abort or not nav_locked or range_fault or not weather_clear"
    assert ac.formula(prog["outputs"]["trip_alarm"]) == "e_stop or over_press or over_temp or power_loss"
    assert ac.formula(prog["outputs"]["all_clear"]) == "not e_stop and not over_press and not over_temp and not power_loss"
    assert ac.formula(prog["outputs"]["allow_write"]) == "auth_valid and not ip_blocked and mfa_passed and role_admin and not token_revoked"
    assert ac.formula(prog["outputs"]["deny_write"]) == "not auth_valid or ip_blocked or not mfa_passed or not role_admin or token_revoked"

    # 2. Unseen compound-fault extrapolation strictly in empty space
    unseen_fault = ac.assess(
        prog,
        {"fuel_ready": False, "nav_locked": True, "weather_clear": False, "range_fault": True, "manual_abort": True},
        laws,
    )
    assert unseen_fault["verified"] == {}
    assert unseen_fault["predicted"] == {"go_launch": False, "scrub_launch": True}

    # 3. All 3 boolean_partition conservation laws verified across unseen empty space!
    invs = {inv["equation"]: inv for inv in ac.output_invariants(prog, laws)}
    assert invs["go_launch + scrub_launch = 1"]["kind"] == "boolean_partition"
    assert invs["all_clear + trip_alarm = 1"]["kind"] == "boolean_partition"
    assert invs["allow_write + deny_write = 1"]["kind"] == "boolean_partition"

    # Stage-0 `compound_fault` probing synthesizes minimal unseen multi-fault combinations directly!
    cf_probes = ac.probe_empty_space(prog, laws, limit=8)
    assert any(p["kind"] == "compound_fault" and p["predicted"].get("all_clear") is False and p["predicted"].get("trip_alarm") is True for p in cf_probes)

    # Defaults-aware `compound_fault` probing skips default-equivalent verified rows cleanly
    def_src = """domain def_interlock
law safe_base
    given f1 = false
    expect alarm = false
law trip_f1
    given f1 = true
    expect alarm = true
law trip_f2
    default f2 = false
    given f1 = false
    given f2 = true
    expect alarm = true
law trip_f3
    default f3 = false
    given f1 = false
    given f3 = true
    expect alarm = true
law trip_f1_f2
    given f1 = true
    given f2 = true
    expect alarm = true
law trip_f1_f3
    given f1 = true
    given f3 = true
    expect alarm = true
"""
    _, d_laws = ac.parse(def_src)
    d_prog = ac.compile_release(d_laws)
    assert ac.formula(d_prog["outputs"]["alarm"]) == "f1 or f2 or f3"
    d_probes = ac.probe_empty_space(d_prog, d_laws, limit=6)
    cf_d = [p for p in d_probes if p["kind"] == "compound_fault"]
    assert cf_d, f"expected unseen compound_fault probe (e.g. f2=True,f3=True), got: {d_probes}"
    assert any(p["inputs"].get("f2") is True and p["inputs"].get("f3") is True for p in cf_d)

    # 4. Adversarial fail-closed checks:
    # (a) Correlated duplicate flags (a == b everywhere) MUST NOT fit bool_and/bool_or
    corr_src = """domain corr_bool
law dup
    for a in [false, true]
    for b in [false, true]
    for c in [false, true]
    where a == b
    expect ok = a and c
"""
    _, c_laws = ac.parse(corr_src)
    assert ac.compile_release(c_laws)["outputs"]["ok"].get("op") not in ("bool_and", "bool_or")

    # (b) Constant unvaried flag (c == true everywhere) MUST NOT guess whether c belongs in `a and b`
    const_src = """domain const_bool
law const_col
    for a in [false, true]
    for b in [false, true]
    given c = true
    expect ok = a and b
"""
    _, k_laws = ac.parse(const_src)
    assert ac.compile_release(k_laws)["outputs"]["ok"].get("op") not in ("bool_and", "bool_or")

    # (c) Nonlinear XOR (a != b) MUST NOT fit bool_and/bool_or
    xor_src = """domain xor_bool
law xor_gate
    for a in [false, true]
    for b in [false, true]
    for c in [false, true]
    expect out = (a and not b) or (not a and b)
"""
    _, x_laws = ac.parse(xor_src)
    assert ac.compile_release(x_laws)["outputs"]["out"].get("op") not in ("bool_and", "bool_or")


def test_fluid_and_optics_ac_continuity_bernoulli_and_virtual_image():
    """Verify thin-lens focal pole & virtual-image rediscovery, Bernoulli conservation, Venturi, and Reynolds."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "fluid_and_optics.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "fluid_and_optics" and len(laws) == 5
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []
    assert all(v["posture"] == "COMPRESSING_LAW" for v in comp["outputs"].values())

    # 1. Active-subset rational projection separates 1/f_len and a1/a2 cleanly alongside 2-var/3-var rationals
    assert prog["outputs"]["inv_sum"]["form"] == "rational"
    assert ac.formula(prog["outputs"]["inv_sum"]) == "(1) / (f_len)"
    assert ac.formula(prog["outputs"]["speed_gain"]) == "(a1) / (a2)"
    assert ac.formula(prog["outputs"]["v2"]) == "(a1 * v1) / (a2)"
    assert ac.formula(prog["outputs"]["is_transitional"]) == "2301 <= re_num <= 3999"

    # 2. Virtual upright magnifying-glass image rediscovered strictly in empty space (u < f)!
    virt = ac.assess(prog, {"u_obj": 2, "f_len": 4}, laws)["predicted"]
    assert virt == {"v_img": Fraction(-4), "mag": Fraction(2), "inv_sum": Fraction(1, 4)}

    # 3. Bernoulli & Poiseuille parallel conservation laws
    invs = {inv["equation"]: inv for inv in ac.output_invariants(prog, laws)}
    assert invs["p_dyn + p_stat_out - p_total = 0"]["kind"] == "affine_conservation"
    assert invs["q1_frac + q2_frac = 1"]["kind"] == "affine_conservation"

    # 4. Empty-space poles: focal point u == f, choked Venturi throat a2 == 0, and negative resistance r1 + r2 == 0
    probes = ac.probe_empty_space(prog, laws, limit=10)
    assert any(p["kind"] == "rational_pole" and "v_img" in p["unknown_holes"] and p["inputs"]["u_obj"] == p["inputs"]["f_len"] for p in probes)
    assert any(p["kind"] == "rational_pole" and "v2" in p["unknown_holes"] and p["inputs"]["a2"] == 0 for p in probes)
    assert any("mag" in p["sign_inversions"] and "v_img" in p["sign_inversions"] for p in probes)


def test_dsp_control_systems_ac_nyquist_tustin_pid_jury_and_watchdog():
    """Verify milestone 50th law: Nyquist -1 pole, Tustin z-map, PID anti-windup, oblique clamp, Jury cone, & watchdog."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "dsp_control_systems.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "dsp_control_systems" and len(laws) == 6
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []
    assert all(v["posture"] == "COMPRESSING_LAW" for v in comp["outputs"].values())

    # 1. All six engine representations verified
    assert ac.formula(prog["outputs"]["sensitivity"]) == "(k_d) / (k_d + k_p)"
    assert ac.formula(prog["outputs"]["comp_sens"]) == "(k_p) / (k_d + k_p)"
    assert ac.formula(prog["outputs"]["z_tustin"]) == "(2 * fs + s_val) / (2 * fs - 1 * s_val)"
    assert ac.formula(prog["outputs"]["u_cmd"]) == "min(u_max, i_term + p_term)"
    assert ac.formula(prog["outputs"]["u_windup"]) == "max(0, i_term + p_term - 1 * u_max)"
    assert ac.formula(prog["outputs"]["u_bipolar_sat"]) == "(-10 if (i_b + p_b) < -10 else (10 if (i_b + p_b) > 10 else i_b + p_b))"
    assert ac.formula(prog["outputs"]["jury_stable"]) == "|a1_q| < margin_q"
    assert ac.formula(prog["outputs"]["pwm_enable"]) == "clk_locked and not fault_latched and vbus_ok and not watchdog_expired"
    assert ac.formula(prog["outputs"]["pwm_trip"]) == "not clk_locked or fault_latched or not vbus_ok or watchdog_expired"

    # 2. All 3 conservation laws across rational, minmax, and boolean domains
    invs = {inv["equation"]: inv for inv in ac.output_invariants(prog, laws)}
    assert invs["comp_sens + sensitivity = 1"]["kind"] == "affine_conservation"
    assert invs["u_cmd + u_windup - u_raw = 0"]["kind"] == "affine_conservation"
    assert invs["pwm_enable + pwm_trip = 1"]["kind"] == "boolean_partition"

    # 3. Empty-space discoveries: Nyquist G=-1 critical pole + BOTH oblique bipolar creases ±10!
    probes = ac.probe_empty_space(prog, laws, limit=12)
    assert any(
        p["kind"] == "rational_pole"
        and "comp_sens" in p["unknown_holes"]
        and "sensitivity" in p["unknown_holes"]
        and p["predicted"].get("loop_gain") == Fraction(-1)
        for p in probes
    )
    assert any(p["kind"] == "guard_knee" and p["inputs"]["p_b"] + p["inputs"]["i_b"] == Fraction(-10) for p in probes)
    assert any(p["kind"] == "guard_knee" and p["inputs"]["p_b"] + p["inputs"]["i_b"] == Fraction(10) for p in probes)


def test_number_theory_identities_ac_euclid_faulhaber_f7_and_unit_circle():
    """Verify Euclid Pythagorean, Faulhaber-Pascal, F_7 Euclidean, S^1/Minkowski quadratic invariants, & poles."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "number_theory_identities.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "number_theory_identities" and len(laws) == 6
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == [] and comp["underdetermined_outputs"] == []
    assert all(v["posture"] == "COMPRESSING_LAW" for v in comp["outputs"].values())

    # 1. Exact F_7 linear algebra & quotient `(2*x + 3*y) // 7`
    assert ac.formula(prog["outputs"]["mod7_lin"]) == "(2 * x + 3 * y) % 7"
    assert ac.formula(prog["outputs"]["quot7_lin"]) == "(2 * x + 3 * y) // 7"
    assert ac.formula(prog["outputs"]["mod7_neg"]) == "(-2 * x - 3 * y) % 7"

    # 2. Stereographic S^1 predicts unseen rational Pythagorean triples (t=2/3 -> 5/13, 12/13; t=3/4 -> 7/25, 24/25)
    s1_a = ac.assess(prog, {"t": Fraction(2, 3)}, laws)["predicted"]
    assert s1_a == {"x_circle": Fraction(5, 13), "y_circle": Fraction(12, 13)}
    assert s1_a["x_circle"] ** 2 + s1_a["y_circle"] ** 2 == Fraction(1)
    s1_b = ac.assess(prog, {"t": Fraction(3, 4)}, laws)["predicted"]
    assert s1_b == {"x_circle": Fraction(7, 25), "y_circle": Fraction(24, 25)}

    # 3. All 8 conservation laws: 2 Euclid + 2 Faulhaber-Pascal + 1 F_7 Euclidean + 3 QUADRATIC!
    invs = {inv["equation"]: inv for inv in ac.output_invariants(prog, laws)}
    assert invs["diff_ac + leg_a - hypot = 0"]["kind"] == "affine_conservation"
    assert invs["hypot + leg_a - sum_ac = 0"]["kind"] == "affine_conservation"
    assert invs["sum_sq - tet_k - tet_prev = 0"]["kind"] == "affine_conservation"
    assert invs["tet_k - tet_prev - tri_k = 0"]["kind"] == "affine_conservation"
    assert invs["7 * quot7_lin + mod7_lin = 2 * x + 3 * y"]["kind"] == "euclidean_decomposition"
    assert invs["hypot^2 - leg_a^2 - leg_b^2 = 0"]["kind"] == "quadratic_conservation"
    assert invs["x_circle^2 + y_circle^2 = 1"]["kind"] == "quadratic_conservation"
    assert invs["gamma_boost^2 - p_boost^2 = 1"]["kind"] == "quadratic_conservation"

    # 4. Tangent orthogonality pole u*v == 1, twin light-cone poles rap = ±1, and Euclid m < n sign flip
    probes = ac.probe_empty_space(prog, laws, limit=10)
    assert any(p["kind"] == "rational_pole" and "tan_sum" in p["unknown_holes"] and p["inputs"]["u"] * p["inputs"]["v"] == Fraction(1) for p in probes)
    assert any(p["kind"] == "rational_pole" and p["inputs"] == {"rap": Fraction(1)} and "gamma_boost" in p["unknown_holes"] for p in probes)
    assert any(p["kind"] == "rational_pole" and p["inputs"] == {"rap": Fraction(-1)} and "gamma_boost" in p["unknown_holes"] for p in probes)
    assert any("leg_a" in p["sign_inversions"] and p["predicted"]["leg_a"] < 0 for p in probes)

    # 5. Trivial linear-implied squares (y2 = 2 * y1) MUST NOT emit spurious quadratic_conservation!
    lin_src = """domain lin_trivial
law scale
    for x in [1, 2, 3, 4, 5, 6]
    expect y1 = x
    expect y2 = 2 * x
"""
    _, l_laws = ac.parse(lin_src)
    l_invs = ac.output_invariants(ac.compile_release(l_laws), l_laws)
    assert any(inv["kind"] == "affine_conservation" for inv in l_invs)
    assert not any(inv["kind"] == "quadratic_conservation" for inv in l_invs)


def test_product_conservation_discovers_schwarzschild_carnot_endemic_and_bode():
    """6th conservation class discovers exact y_a*y_b = c and y_a*y_b = y_c across 4 physics/control domains."""
    laws_dir = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws"

    def _prod_eqs(filename: str) -> set[str]:
        _, laws = ac.parse((laws_dir / filename).read_text(encoding="utf-8"))
        prog = ac.compile_release(laws)
        return {inv["equation"] for inv in ac.output_invariants(prog, laws) if inv["kind"] == "product_conservation"}

    # 1. General Relativity (Schwarzschild metric determinant g_rr * g_tt = 1) + deduplicated 3-var rewrite
    assert _prod_eqs("orbital_mechanics.ac") == {
        "metric_grr * metric_gtt = 1",
        "compactness * metric_grr = redshift_sq_minus_1",
    }
    # 2. Thermodynamics (Carnot efficiency * heat-pump COP = 1) + deduplicated refrigerator rewrite
    assert _prod_eqs("thermodynamics_carnot.ac") == {
        "carnot_eff * cop_heat_pump = 1",
        "carnot_eff * cop_refrigerator = waste_frac",
    }
    # 3. Epidemiology (endemic equilibrium S* * R0 = 1)
    assert _prod_eqs("epidemiology_kinetics.ac") == {"endemic_s * r0 = 1"}
    # 4. Control theory (Bode/Nyquist closed-loop feedback G * S = T)
    assert _prod_eqs("dsp_control_systems.ac") == {"loop_gain * sensitivity = comp_sens"}

    # 5. Binary {0,1} outputs (< 3 distinct values) MUST NOT emit spurious product coincidences
    bin_src = """domain bin_no_prod
law bits
    for a in [0, 1]
    for b in [0, 1]
    for c in [0, 1]
    expect x = a
    expect y = b
    expect z = a * b
"""
    _, b_laws = ac.parse(bin_src)
    b_invs = ac.output_invariants(ac.compile_release(b_laws), b_laws)
    assert not any(inv["kind"] == "product_conservation" for inv in b_invs)


def test_wave_acoustics_and_standing_ac_all_six_conservation_classes():
    """Single scientific .ac domain (wave acoustics) simultaneously exercises ALL SIX conservation classes."""
    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "wave_acoustics_and_standing.ac"
    domain, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert domain == "wave_acoustics_and_standing"
    prog = ac.compile_release(laws)

    # 1. All 16 outputs compile as compressing symbolic laws
    comp = ac.rule_compression(prog, laws)
    assert comp["total_records"] == 144
    assert len(comp["outputs"]) == 16
    assert comp["memorizing_outputs"] == []
    assert comp["underdetermined_outputs"] == []
    assert all(row["posture"] == "COMPRESSING_LAW" for row in comp["outputs"].values())

    # 2. All 6 cross-output conservation classes fire simultaneously in one file
    invs = ac.output_invariants(prog, laws)
    kinds = {inv["kind"] for inv in invs}
    assert kinds == {
        "affine_conservation",
        "lattice_conservation",
        "euclidean_decomposition",
        "boolean_partition",
        "quadratic_conservation",
        "product_conservation",
    }
    eqs = {inv["equation"] for inv in invs}
    assert {
        "freq * period = 1",
        "freq * wavelength = wave_speed",
        "beat_f + f_lo - f_hi = 0",
        "2 * carrier_f - f_hi - f_lo = 0",
        "beat_f^2 - signed_diff^2 = 0",
        "2 * mode_div2 + mode_mod2 = mode_n",
        "open_nodes - closed_lo - mode_div2 = 1",
        "is_sub_pos + is_sup_pos = 1",
    }.issubset(eqs)

    # 3. Empty-space probing rediscovers 3 physical poles (L=0, n=0, v=0), unison beat hinge, mode=0 sign flip, Mach wall
    probes = ac.probe_empty_space(prog, laws, limit=10)
    assert any(p["kind"] == "rational_pole" and p["inputs"].get("length") == 0 and "freq" in p["unknown_holes"] for p in probes)
    assert any(p["kind"] == "rational_pole" and p["inputs"].get("mode") == 0 and "wavelength" in p["unknown_holes"] for p in probes)
    assert any(p["kind"] == "rational_pole" and p["inputs"].get("speed") == 0 and "period" in p["unknown_holes"] for p in probes)
    assert any(p["kind"] == "hinge_knee" and p["inputs"] == {"f1": 501, "f2": 501} and p["predicted"]["beat_f"] == 0 for p in probes)
    assert any(p["kind"] == "origin_gap" and p["inputs"] == {"mode_n": 0} and "closed_lo" in p["sign_inversions"] for p in probes)
    assert any(p["kind"] == "tolerance_wall" and "subsonic_cone" in p["predicted"] for p in probes)


def test_cli_diff_verifies_learned_directory_manifest_and_replay(tmp_path):
    """prism ac diff replays learned directories via manifest.json and fails closed on tampered proposed.ac."""
    from prism.ac import cli as ac_cli
    import io
    from contextlib import redirect_stdout, redirect_stderr

    src = tmp_path / "pricing.ac"
    src.write_text(
        """domain pricing
law base_tier
    for qty in [1, 2, 3, 4]
    expect cost = 10 * qty

law vip_bulk
    for qty in [10, 20, 30]
    expect cost = 8 * qty
""",
        encoding="utf-8",
    )
    ev = tmp_path / "evidence.json"
    ev.write_text(
        json.dumps([
            {"inputs": {"qty": 1}, "expected": {"cost": 10}},
            {"inputs": {"qty": 2}, "expected": {"cost": 20}},
            {"inputs": {"qty": 3}, "expected": {"cost": 30}},
            {"inputs": {"qty": 4}, "expected": {"cost": 40}},
            {"inputs": {"qty": 10}, "expected": {"cost": 80}},
            {"inputs": {"qty": 20}, "expected": {"cost": 160}},
        ]),
        encoding="utf-8",
    )
    out_dir = tmp_path / "learned"
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = ac_cli.main(["learn", str(src), "--base", "1", "--evidence", str(ev), "--output", str(out_dir)])
    assert rc == 0

    # 1. Valid learned directory diffs cleanly using verified replay()
    diff_out = io.StringIO()
    with redirect_stdout(diff_out):
        rc = ac_cli.main(["diff", str(src), str(out_dir), "--json"])
    assert rc == 0
    payload = json.loads(diff_out.getvalue())
    assert payload["old_domain"] == "pricing" and payload["new_domain"] == "pricing"

    # 2. Tampering proposed.ac MUST fail closed (hash mismatch), never silently compile tampered laws
    prop = out_dir / "proposed.ac"
    prop.write_text(prop.read_text(encoding="utf-8") + "\n# tampered\n", encoding="utf-8")
    err_buf = io.StringIO()
    with redirect_stderr(err_buf):
        rc_tamper = ac_cli.main(["diff", str(src), str(out_dir), "--json"])
    assert rc_tamper == 1
    assert "proposed AC has changed since verification" in err_buf.getvalue()


def test_missing_invariants_product_conservation_hnf_and_zero_guard():
    """missing_invariants uses exact Z-HNF + mod-2 sign + unit-safety for product_conservation."""
    from fractions import Fraction

    # 1. Wave-acoustics reciprocal rewrite: (freq*period=1, freq*wavelength=wave_speed)
    #    <=> (freq*period=1, period*wave_speed=wavelength) — zero false losses in either direction!
    basis_a = [
        {"kind": "product_conservation", "equation": "freq * period = 1",
         "exponents": ((1, "freq"), (1, "period")), "rhs": Fraction(1)},
        {"kind": "product_conservation", "equation": "freq * wavelength = wave_speed",
         "exponents": ((1, "freq"), (1, "wavelength"), (-1, "wave_speed")), "rhs": Fraction(1)},
    ]
    basis_b = [
        {"kind": "product_conservation", "equation": "freq * period = 1",
         "exponents": ((1, "freq"), (1, "period")), "rhs": Fraction(1)},
        {"kind": "product_conservation", "equation": "period * wave_speed = wavelength",
         "exponents": ((1, "period"), (1, "wave_speed"), (-1, "wavelength")), "rhs": Fraction(1)},
    ]
    assert ac.missing_invariants(basis_a, basis_b) == []
    assert ac.missing_invariants(basis_b, basis_a) == []

    # 2. Multi-hop rational + negative sign parity (Z/2Z mod-2 row):
    #    a*b = -2, b*c = 1, c*d = -3  =>  a*d = +6  (NOT -6, NOT +12!)
    chain = [
        {"kind": "product_conservation", "equation": "a * b = -2",
         "exponents": ((1, "a"), (1, "b")), "rhs": Fraction(-2)},
        {"kind": "product_conservation", "equation": "b * c = 1",
         "exponents": ((1, "b"), (1, "c")), "rhs": Fraction(1)},
        {"kind": "product_conservation", "equation": "c * d = -3",
         "exponents": ((1, "c"), (1, "d")), "rhs": Fraction(-3)},
    ]
    pos_six = [{"kind": "product_conservation", "equation": "a * d = 6",
                "exponents": ((1, "a"), (1, "d")), "rhs": Fraction(6)}]
    neg_six = [{"kind": "product_conservation", "equation": "a * d = -6",
                "exponents": ((1, "a"), (1, "d")), "rhs": Fraction(-6)}]
    pos_twelve = [{"kind": "product_conservation", "equation": "a * d = 12",
                   "exponents": ((1, "a"), (1, "d")), "rhs": Fraction(12)}]
    assert ac.missing_invariants(pos_six, chain) == []
    assert ac.missing_invariants(neg_six, chain) == ["a * d = -6"]
    assert ac.missing_invariants(pos_twelve, chain) == ["a * d = 12"]

    # 3. Fractional-exponent / sign-ambiguous square root MUST be rejected (a^2 * b^2 = 4 !=> a * b = 2)
    sq_law = [{"kind": "product_conservation", "equation": "a^2 * b^2 = 4",
               "exponents": ((2, "a"), (2, "b")), "rhs": Fraction(4)}]
    lin_law = [{"kind": "product_conservation", "equation": "a * b = 2",
                "exponents": ((1, "a"), (1, "b")), "rhs": Fraction(2)}]
    assert ac.missing_invariants(lin_law, sq_law) == ["a * b = 2"]
    assert ac.missing_invariants(sq_law, lin_law) == []  # squaring IS valid in Z-span!

    # 4. Zero-divisor soundness guard: a*b=c, a*d=e, e*f=c (no nonzero-constant unit laws!)
    #    MUST NOT imply d*f=b (counterexample at a=0: b=7, d=2, f=5, c=e=0).
    zero_trap = [
        {"kind": "product_conservation", "equation": "a * b = c",
         "exponents": ((1, "a"), (1, "b"), (-1, "c")), "rhs": Fraction(1)},
        {"kind": "product_conservation", "equation": "a * d = e",
         "exponents": ((1, "a"), (1, "d"), (-1, "e")), "rhs": Fraction(1)},
        {"kind": "product_conservation", "equation": "e * f = c",
         "exponents": ((1, "e"), (1, "f"), (-1, "c")), "rhs": Fraction(1)},
    ]
    bad_target = [{"kind": "product_conservation", "equation": "d * f = b",
                   "exponents": ((1, "d"), (1, "f"), (-1, "b")), "rhs": Fraction(1)}]
    assert ac.missing_invariants(bad_target, zero_trap) == ["d * f = b"]


def test_special_relativity_lorentz_ac_einstein_bondi_and_null_cone():
    """special_relativity_lorentz.ac rediscovers Einstein addition, Bondi k-calculus, c-invariance, and null-cone factorization."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "special_relativity_lorentz.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "special_relativity_lorentz"
    prog = ac.compile_release(laws)

    # 1. All 16 outputs compile as compressing symbolic laws
    comp = ac.rule_compression(prog, laws)
    assert len(comp["outputs"]) == 16
    assert comp["memorizing_outputs"] == []
    assert all(row["posture"] == "COMPRESSING_LAW" for row in comp["outputs"].values())

    # 2. All 9 physical conservation laws discovered across 4 classes (Affine, Quadratic, Product, Partition)
    invs = ac.output_invariants(prog, laws)
    eqs = {inv["equation"] for inv in invs}
    assert {
        "gamma + proper_u - k_blue = 0",
        "gamma - k_red - proper_u = 0",
        "gamma^2 - proper_u^2 = 1",
        "k_blue * k_red = 1",
        "beta * gamma = proper_u",
        "u_light * v_light = ds2",
        "is_inside_cone + is_outside_or_null = 1",
    }.issubset(eqs)

    # 3. Empty-space light-speed invariance (u = c = 10, v = 6 => w_rel = 10) & opposite-photon pole (u = 10, v = -10 => unknown)
    c_inv = ac.assess(prog, {"u": 10, "v": 6}, laws)
    assert c_inv["predicted"]["w_rel"] == Fraction(10)
    opp_photons = ac.assess(prog, {"u": 10, "v": -10}, laws)
    assert "w_rel" in opp_photons["unknown"]

    # 4. Auto-probes rediscover receding-photon k=0 pole + beta=-1 sign flip, null worldline (5,5), and w_rel pole
    probes = ac.probe_empty_space(prog, laws, limit=10)
    assert any(
        p["kind"] == "rational_pole"
        and p["inputs"] == {"k": 0}
        and p["predicted"].get("beta") == Fraction(-1)
        and "beta" in p["sign_inversions"]
        and {"gamma", "k_red", "proper_u"}.issubset(set(p["unknown_holes"]))
        for p in probes
    )
    assert any(
        p["kind"] == "tolerance_wall"
        and p["inputs"] == {"dt_c": 5, "dx_c": 5}
        and p["predicted"].get("is_causal") is True
        and p["predicted"].get("is_timelike") is False
        for p in probes
    )


def test_guards_do_not_linear_snap_nonlinear_polynomials():
    """_snap_continuous_knees must not solve linear x*=(v-b)/a when polynomial has degree>=2 or cross terms."""
    from fractions import Fraction

    # 1. 1-D quadratic plateau: y = 20 if x > 4 else x^2 + x on [1, 2, 3, 4, 25, 30].
    #    Previously snapped to bogus linear x* = 20/1 = 20, exploding y(5)=30, y(10)=110!
    quad_src = """domain quad_plateau_guard
law capped_parabola
    for x in [1, 2, 3, 4, 25, 30]
    expect p = x * x + x
    expect y = 20 if x > 4 else x * x + x
"""
    _, q_laws = ac.parse(quad_src)
    q_prog = ac.compile_release(q_laws)
    assert ac.evaluate(q_prog, {"x": 4})["y"] == Fraction(20)
    assert ac.evaluate(q_prog, {"x": 5})["y"] == Fraction(20)
    assert ac.evaluate(q_prog, {"x": 10})["y"] == Fraction(20)
    assert "x > 20" not in ac.formula(q_prog["outputs"]["y"])

    # 2. 2-D bilinear cross-term plateau: p = x * z + x (no linear z term, only cross term x*z!).
    #    Previously `other_nonzero` only checked `(z,)` and missed `("x", "z")`, snapping x* = 12!
    bilin_src = """domain bilin_plateau_guard
law capped_bilin
    for x in [1, 2, 3, 15, 20]
    for z in [1, 2, 3]
    expect p = x * z + x
    expect y = 12 if x > 3 else x * z + x
"""
    _, b_laws = ac.parse(bilin_src)
    b_prog = ac.compile_release(b_laws)
    assert ac.evaluate(b_prog, {"x": 5, "z": 2})["y"] == Fraction(12)
    assert ac.evaluate(b_prog, {"x": 10, "z": 1})["y"] == Fraction(12)
    assert "x > 12" not in ac.formula(b_prog["outputs"]["y"])


def test_electrochemistry_acid_base_ac_bjerrum_faraday_and_pkw():
    """electrochemistry_acid_base.ac rediscovers Bjerrum/Henderson-Hasselbalch, diprotic balance, Faraday n*z=Q, and 2*pH<pKw."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "electrochemistry_acid_base.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "electrochemistry_acid_base"
    prog = ac.compile_release(laws)

    comp = ac.rule_compression(prog, laws)
    assert len(comp["outputs"]) == 18
    assert comp["memorizing_outputs"] == []
    assert all(row["posture"] == "COMPRESSING_LAW" for row in comp["outputs"].values())

    invs = ac.output_invariants(prog, laws)
    eqs = {inv["equation"] for inv in invs}
    assert {
        "alpha_0 + alpha_1 = 1",
        "alpha_0 * buf_ratio = alpha_1",
        "alpha_a + alpha_h2a + alpha_ha = 1",
        "mol_metal * valence_out = charge_q",
        "drive_in + e_cell - work_out = 0",
        "abs_e - drive_in - work_out = 0",
        "abs_e^2 - e_cell^2 = 0",
        "ph_out + poh_out - pkw_out = 0",
        "is_acidic + is_neutral_or_basic = 1",
    }.issubset(eqs)

    # Empty-space checks: half-integer cold-water neutrality (pKw=15, pH=15/2) & zero-[H+] pure carbonate
    cold_neutral = ac.assess(prog, {"pkw": 15, "ph": Fraction(15, 2)}, laws)
    assert cold_neutral["predicted"]["is_acidic"] is False
    assert cold_neutral["predicted"]["is_neutral_or_basic"] is True
    assert cold_neutral["predicted"]["poh_out"] == Fraction(15, 2)
    zero_h = ac.assess(prog, {"h_dip": 0}, laws)
    assert zero_h["predicted"]["alpha_a"] == Fraction(1)
    assert zero_h["predicted"]["alpha_h2a"] == Fraction(0)


def test_ac_syntax_bool_ordering_and_learning_512bit_scalar_bound():
    """Reject ordered comparisons on Booleans and enforce 512-bit scalar caps upfront in learn()/assess()."""
    from fractions import Fraction

    # 1. Ordered comparisons (<, <=, >, >=) on Booleans must fail closed; == and != remain valid.
    for bad_op in ("<", "<=", ">", ">="):
        bad_src = f"domain b_ord\nlaw l1\n    for x in [1, 2]\n    where false {bad_op} true\n    expect y = x\n"
        with pytest.raises(ValueError, match="Booleans only support == and !="):
            ac.parse(bad_src)
    ok_src = "domain b_eq\nlaw l1\n    for flag in [true, false]\n    where flag != false\n    expect y = 1\n"
    _, ok_laws = ac.parse(ok_src)
    assert len(ok_laws[0].cases) == 1

    # 2. Negative rational Fraction(-1, 3) & escaped strings round-trip cleanly through learn() + replay().
    src_frac = "domain frac_l\nlaw v1\n    for x in [1, 2, 3]\n    expect y = 3 * x\nlaw v2\n    given x = 4\n    expect y = 20\n"
    ev_frac = [
        {"inputs": {"x": Fraction(-1, 3)}, "expected": {"y": Fraction(-1)}},
        {"inputs": {"x": Fraction(4)}, "expected": {"y": Fraction(20)}},
    ]
    res = ac.learn(src_frac, ev_frac, base=1)
    assert res["proposals"] == 1 and res["recovered"] == 1
    assert ac.replay(res["source"], 1, res["revised"]) == res["program"]

    # 3. Oversized >512-bit rational/float scalars fail upfront in both learn() and assess() (not mid-proposal).
    prog = ac.compile_release(ac.parse(src_frac)[1])
    laws = ac.parse(src_frac)[1]
    with pytest.raises(ValueError, match="512-bit AC scalar limit"):
        ac.assess(prog, {"x": Fraction(1, 2**600)}, laws)
    with pytest.raises(ValueError, match="512-bit AC scalar limit"):
        ac.learn(src_frac, [{"inputs": {"x": 1e300}, "expected": {"y": 3}}], base=1)


def test_information_markov_metrics_ac_detailed_balance_f1_and_simplex_poles():
    """information_markov_metrics.ac rediscovers Markov detailed balance, A*H=G^2, Gini+Purity=1, and p=0/p=1 poles."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "information_markov_metrics.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "information_markov_metrics"
    prog = ac.compile_release(laws)

    comp = ac.rule_compression(prog, laws)
    assert len(comp["outputs"]) == 20
    assert comp["memorizing_outputs"] == []
    assert all(row["posture"] == "COMPRESSING_LAW" for row in comp["outputs"].values())

    invs = ac.output_invariants(prog, laws)
    assert len(invs) == 13
    eqs = {inv["equation"] for inv in invs}
    assert {
        "pi_0 + pi_1 = 1",
        "alpha_out * pi_0 = flux",
        "beta_out * pi_1 = flux",
        "am_pr * f1_hm = gm_sq",
        "prec_max * prec_min = gm_sq",
        "gini + purity = 1",
        "2 * bernoulli_var - gini = 0",
        "odds_lose * odds_win = 1",
        "prob_p * prob_q = bernoulli_var",
        "pred_neg + pred_pos = 1",
    }.issubset(eqs)

    # Empty-space discoveries: twin probability simplex poles k_p=0 & k_p=10, absorbing state alpha=0, AM=GM=HM knee (6,6)
    probes = ac.probe_empty_space(prog, laws, limit=12)
    assert any(p["kind"] == "rational_pole" and p["inputs"] == {"k_p": 0} and "odds_lose" in p["unknown_holes"] for p in probes)
    assert any(p["kind"] == "rational_pole" and p["inputs"] == {"k_p": 10} and "odds_win" in p["unknown_holes"] for p in probes)
    assert any(p["kind"] == "hinge_knee" and p["inputs"] == {"prec": 6, "rec": 6} and p["predicted"]["f1_hm"] == Fraction(6) for p in probes)
    assert any(
        p["kind"] == "origin_gap"
        and p["inputs"] == {"alpha": 0, "beta": 1}
        and p["predicted"]["flux"] == Fraction(0)
        and p["predicted"]["pi_0"] == Fraction(1)
        for p in probes
    )


def test_linear_algebra_matrices_ac_inverse_pole_vieta_spd_and_so2():
    """linear_algebra_matrices.ac rediscovers 2x2 det*det_inv=1, tr(A^-1)=tr(A)/det(A), Newton-Vieta, SPD cone, and SO(2)."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "linear_algebra_matrices.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "linear_algebra_matrices"
    prog = ac.compile_release(laws)

    comp = ac.rule_compression(prog, laws)
    assert len(comp["outputs"]) == 20
    assert comp["memorizing_outputs"] == []
    assert all(row["posture"] == "COMPRESSING_LAW" for row in comp["outputs"].values())

    invs = ac.output_invariants(prog, laws)
    assert len(invs) == 12
    eqs = {inv["equation"] for inv in invs}
    assert {
        "det_a * det_inv = 1",
        "det_a * trace_inv = trace_a",
        "inv_00 + inv_11 - trace_inv = 0",
        "2 * det_v + disc_v - tr_sq_mat = 0",
        "l_max + l_min - tr_v = 0",
        "l_max * l_min = det_v",
        "cos_r^2 + sin_r^2 = 1",
        "signed_gap^2 - spec_gap^2 = 0",
        "signed_gap^2 = disc_v",
        "spec_gap^2 = disc_v",
        "is_singular_or_indef + is_strict_diag_dom = 1",
    }.issubset(eqs)

    # Empty-space discoveries: singular matrix pole (a=1/2, d=2, b=1 => det_a=0), degenerate eigenvalues (6,6), PSD-not-SPD (5,5)
    probes = ac.probe_empty_space(prog, laws, limit=10)
    assert any(
        p["kind"] == "rational_pole"
        and p["predicted"].get("det_a") == Fraction(0)
        and {"det_inv", "inv_00", "inv_11", "trace_inv"}.issubset(set(p["unknown_holes"]))
        for p in probes
    )
    assert any(p["kind"] == "hinge_knee" and p["inputs"] == {"l1": 6, "l2": 6} and p["predicted"]["disc_v"] == Fraction(0) for p in probes)
    assert any(
        p["kind"] == "tolerance_wall"
        and p["inputs"] == {"p_diag": 5, "q_off": 5}
        and p["predicted"]["is_psd"] is True
        and p["predicted"]["is_spd"] is False
        for p in probes
    )


def test_classical_mechanics_collisions_ac_momentum_ke_and_wall_bounce():
    """classical_mechanics_collisions.ac rediscovers degree-(3,2) elastic KE, momentum, restitution, mu*M=m1*m2, and wall bounce."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "classical_mechanics_collisions.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "classical_mechanics_collisions"
    prog = ac.compile_release(laws)

    comp = ac.rule_compression(prog, laws)
    assert len(comp["outputs"]) == 19
    assert comp["memorizing_outputs"] == []
    assert all(row["posture"] == "COMPRESSING_LAW" for row in comp["outputs"].values())

    invs = ac.output_invariants(prog, laws)
    assert len(invs) == 10
    eqs = {inv["equation"] for inv in invs}
    assert {
        "p1_after + p2_after - p_in = 0",
        "ke1_after + ke2_after - p_in = 0",
        "v2_after - v1_after = 1",
        "p1_after * v1_after = ke1_after",
        "p2_after * v2_after = ke2_after",
        "p_in * v1_after = p1_after",
        "m_red * m_tot = m_prod",
        "p_mom^2 + q_pos^2 = 1",
        "f_app_out - f_net_accel - f_static = 0",
        "slips_pos + sticks_pos = 1",
    } == eqs

    # Empty-space discoveries: zero-mass wall reflection {m1=0, m2=1} -> v1'=-1, v2'=0; zero-total-mass pole {m1=-1, m2=1}; incipient slip (5,5)
    probes = ac.probe_empty_space(prog, laws, limit=10)
    assert any(
        p["kind"] == "origin_gap"
        and p["inputs"] == {"m1": 0, "m2": 1}
        and p["predicted"]["v1_after"] == Fraction(-1)
        and p["predicted"]["v2_after"] == Fraction(0)
        for p in probes
    )
    assert any(
        p["kind"] == "rational_pole"
        and p["inputs"] == {"m1": -1, "m2": 1}
        and {"ke1_after", "ke2_after", "p1_after", "p2_after", "v1_after", "v2_after"}.issubset(set(p["unknown_holes"]))
        for p in probes
    )
    assert any(
        p["kind"] == "tolerance_wall"
        and p["inputs"] == {"f_norm": 5, "f_lat": 5}
        and p["predicted"]["is_sticking"] is True
        and p["predicted"]["is_strictly_static"] is False
        for p in probes
    )


def test_compiler_fails_closed_on_ambiguous_mod_and_quotient():
    """Univariate remainder/quotient inference must fail closed on tied moduli or correlated axes."""
    # 1. Tied moduli for %: on [1, 2, 7, 8], x % 3 and x % 6 agree on all rows (disagree at x=3)
    src_mod = "domain ambig_mod\nlaw l1\n    for x in [1, 2, 7, 8]\n    expect y = x % 3\n"
    p_mod = ac.compile_release(ac.parse(src_mod)[1])
    assert p_mod["outputs"]["y"]["form"] != "remainder"

    # 2. Tied moduli for //: on [0, 1, 4, 5], x // 3 and x // 4 agree on all rows (disagree at x=3)
    src_div = "domain ambig_div\nlaw l1\n    for x in [0, 1, 4, 5]\n    expect y = x // 3\n"
    p_div = ac.compile_release(ac.parse(src_div)[1])
    assert p_div["outputs"]["y"]["form"] != "quotient"

    # 3. Correlated axes: a == b on [1..6], a % 2 and b % 2 tie -> must NOT silently guess a % 2
    src_corr = "domain ambig_corr\nlaw l1\n    for a in [1, 2, 3, 4, 5, 6]\n    for b in [1, 2, 3, 4, 5, 6]\n    where a == b\n    expect y = a % 2\n"
    p_corr = ac.compile_release(ac.parse(src_corr)[1])
    assert p_corr["outputs"]["y"]["form"] != "remainder"

    # 4. Unambiguous [0..5] mod 3 still compiles cleanly to `x % 3`
    src_ok = "domain ok_mod\nlaw l1\n    for x in [0, 1, 2, 3, 4, 5]\n    expect y = x % 3\n"
    p_ok = ac.compile_release(ac.parse(src_ok)[1])
    assert p_ok["outputs"]["y"] == {"form": "remainder", "field": "x", "modulus": 3}


def test_quantitative_finance_parity_ac_fx_perpetuity_vwap_and_double_collar():
    """quantitative_finance_parity.ac rediscovers FX triangle, perpetuity PV*r=C, VWAP, Put-Call parity, and unseen collar knees."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "quantitative_finance_parity.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "quantitative_finance_parity"
    prog = ac.compile_release(laws)

    comp = ac.rule_compression(prog, laws)
    assert len(comp["outputs"]) == 23
    assert comp["memorizing_outputs"] == []
    assert all(row["posture"] == "COMPRESSING_LAW" for row in comp["outputs"].values())

    invs = ac.output_invariants(prog, laws)
    assert len(invs) == 13
    eqs = {inv["equation"] for inv in invs}
    assert {
        "fx_ab * fx_ba = 1",
        "fx_ac * fx_ca = 1",
        "fx_ab * fx_bc = fx_ac",
        "discount_1y * gross_1y = 1",
        "perpetuity_pv * yield_out = coupon_out",
        "tot_qty * vwap = notional",
        "w_ask + w_bid = 1",
        "call_pay - forward_pay - put_pay = 0",
        "forward_pay^2 - straddle_pay^2 = 0",
        "itm_call + otm_or_atm_call = 1",
    }.issubset(eqs)
    # 2-hop redundant FX rewrite `fx_bc * fx_ca = fx_ba` is eliminated from the minimal Z-HNF basis,
    # yet still proven implied by missing_invariants()!
    assert "fx_bc * fx_ca = fx_ba" not in eqs
    redundant_fx = [
        {"kind": "product_conservation", "equation": "fx_bc * fx_ca = fx_ba",
         "exponents": ((1, "fx_bc"), (1, "fx_ca"), (-1, "fx_ba")), "rhs": Fraction(1)}
    ]
    assert ac.missing_invariants(redundant_fx, invs) == []

    # Empty-space discoveries: BOTH unobserved collar strikes K1=5 & K2=10, zero-rate perpetuity pole, and -100% total-loss pole
    probes = ac.probe_empty_space(prog, laws, limit=12)
    assert any(p["kind"] == "guard_knee" and p["inputs"] == {"spot_c": 5} and p["predicted"]["collar_payoff"] == Fraction(5) for p in probes)
    assert any(p["kind"] == "guard_knee" and p["inputs"] == {"spot_c": 10} and p["predicted"]["collar_payoff"] == Fraction(10) for p in probes)
    assert any(p["kind"] == "rational_pole" and p["inputs"].get("r_pct") == 0 and "perpetuity_pv" in p["unknown_holes"] for p in probes)
    assert any(p["kind"] == "rational_pole" and p["inputs"].get("r_pct") == -100 and "discount_1y" in p["unknown_holes"] for p in probes)
    assert any(p["kind"] == "hinge_knee" and p["inputs"] == {"spot_s": 6, "strike_k": 6} and p["predicted"]["straddle_pay"] == Fraction(0) for p in probes)


def test_queueing_distributed_systems_ac_littles_law_amdahl_and_raft():
    """queueing_distributed_systems.ac rediscovers M/M/1 saturation pole, Little's Law, Amdahl speedup, token bucket, and Raft quorum."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "queueing_distributed_systems.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "queueing_distributed_systems"
    prog = ac.compile_release(laws)

    comp = ac.rule_compression(prog, laws)
    assert len(comp["outputs"]) == 22
    assert comp["memorizing_outputs"] == []
    assert all(row["posture"] == "COMPRESSING_LAW" for row in comp["outputs"].values())

    invs = ac.output_invariants(prog, laws)
    assert len(invs) == 14
    eqs = {inv["equation"] for inv in invs}
    assert {
        "headroom * sojourn_w = 1",
        "headroom * queue_l = lam_out",
        "idle_prob * queue_l = rho",
        "idle_prob + rho = 1",
        "par_time * speedup = tot_work",
        "admitted + dropped - req_out = 0",
        "admitted + rem_tok - tok_out = 0",
        "n_out - half_n - max_faults = 1",
        "2 * half_n + parity_n = n_nodes",
        "has_quorum + lacks_quorum = 1",
    }.issubset(eqs)

    # Little's Law (L = lam * W) is algebraically implied in the Z-HNF multiplicative span via unit `headroom`!
    littles_law = [
        {"kind": "product_conservation", "equation": "lam_out * sojourn_w = queue_l",
         "exponents": ((1, "lam_out"), (1, "sojourn_w"), (-1, "queue_l")), "rhs": Fraction(1)}
    ]
    assert ac.missing_invariants(littles_law, invs) == []

    # Empty-space discoveries: M/M/1 saturation pole (lam=1, mu=1 -> rho=1), overloaded SIGN_FLIP (lam=3, mu=2),
    # Amdahl cores=0 pole & 100%-serial limit (par=0 -> speedup=1), token-bucket ridge (6,6), 0-node Raft SIGN_FLIP
    probes = ac.probe_empty_space(prog, laws, limit=12)
    assert any(
        p["kind"] == "rational_pole"
        and p["inputs"] == {"lam": 1, "mu": 1}
        and p["predicted"].get("rho") == Fraction(1)
        and {"queue_l", "sojourn_w"}.issubset(set(p["unknown_holes"]))
        for p in probes
    )
    assert any(
        p["inputs"] == {"lam": 3, "mu": 2}
        and {"headroom", "idle_prob", "queue_l", "sojourn_w"}.issubset(set(p["sign_inversions"]))
        for p in probes
    )
    assert any(p["kind"] == "rational_pole" and p["inputs"].get("cores") == 0 and "par_time" in p["unknown_holes"] for p in probes)
    assert any(p["kind"] == "hinge_knee" and p["inputs"] == {"req": 6, "tok": 6} and p["predicted"]["dropped"] == Fraction(0) for p in probes)
    assert any(p["kind"] == "origin_gap" and p["inputs"] == {"n_nodes": 0} and "max_faults" in p["sign_inversions"] for p in probes)


def test_electromagnetism_fresnel_rf_ac_scattering_vswr_and_maxwell():
    """Milestone 60th .ac file: Fresnel R+T=1, tau-Gamma=1, Smith-Chart VSWR pole, Maxwell Z^2=mu/eps, and |S11|^2=1."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "electromagnetism_fresnel_rf.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "electromagnetism_fresnel_rf"
    prog = ac.compile_release(laws)

    comp = ac.rule_compression(prog, laws)
    assert len(comp["outputs"]) == 19
    assert comp["memorizing_outputs"] == []
    assert all(row["posture"] == "COMPRESSING_LAW" for row in comp["outputs"].values())

    invs = ac.output_invariants(prog, laws)
    assert len(invs) == 12
    eqs = {inv["equation"] for inv in invs}
    assert {
        "pow_refl + pow_trans = 1",
        "tau_trans - gamma_refl = 1",
        "v_max + v_min = 2",
        "im_s11^2 + re_s11^2 = 1",
        "c_sq_inv * v_phase_sq = 1",
        "y_sq * z_sq = 1",
        "eps_out * mu_out = c_sq_inv",
        "eps_out * z_sq = mu_out",
        "inv_vswr * vswr = 1",
        "inv_vswr * v_max = v_min",
        "gamma_refl^2 = pow_refl",
        "mismatched + within_vswr = 1",
    } == eqs

    # Empty-space checks: short-circuit mirror {z_l=0, z_0=1} -> Gamma=-1, R=1, T=0; matched load {z_l=7, z_0=7} -> R=0, T=1
    short_c = ac.assess(prog, {"z_l": 0, "z_0": 1}, laws)
    assert short_c["predicted"]["gamma_refl"] == Fraction(-1)
    assert short_c["predicted"]["pow_refl"] == Fraction(1)
    assert short_c["predicted"]["pow_trans"] == Fraction(0)
    matched = ac.assess(prog, {"z_l": 7, "z_0": 7}, laws)
    assert matched["predicted"]["pow_refl"] == Fraction(0)
    assert matched["predicted"]["pow_trans"] == Fraction(1)

    # Auto-probes: open-circuit voltage doubling (z_0=0 -> tau=2), infinite VSWR pole (k_g=10), 1:1 flat line (k_g=0)
    probes = ac.probe_empty_space(prog, laws, limit=12)
    assert any(p["kind"] == "rational_pole" and p["inputs"] == {"k_g": 10} and "vswr" in p["unknown_holes"] for p in probes)
    assert any(p["kind"] == "origin_gap" and p["inputs"] == {"k_g": 0} and p["predicted"]["vswr"] == Fraction(1) for p in probes)
    assert any(p["kind"] == "origin_gap" and p["inputs"] == {"z_l": 1, "z_0": 0} and p["predicted"]["tau_trans"] == Fraction(2) for p in probes)


def test_compute_snapshot_energy_json_serializable_and_lyapunov_six_class_barrier(tmp_path):
    """compute_snapshot_energy must plain-JSON-serialize all 6 classes, preserve exponents, and gate multiplicative rewrites."""
    from prism import helix_recursive

    wave_src = (Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "wave_acoustics_and_standing.ac").read_text(encoding="utf-8")
    snap = tmp_path / "snap"
    snap.mkdir()
    (snap / "wave.ac").write_text(wave_src, encoding="utf-8")
    e = helix_recursive.compute_snapshot_energy(snap)

    # 1. Plain json.dumps() MUST succeed across all 6 conservation classes (previously crashed on Fraction rhs!)
    dumped = json.dumps(e)
    reloaded = json.loads(dumped)
    prod_specs = [s for s in reloaded["ac_invariants_spec"]["wave.ac"] if s["kind"] == "product_conservation"]
    assert len(prod_specs) == 2
    assert all(isinstance(s.get("exponents"), list) and s["exponents"] for s in prod_specs)

    # 2. Lyapunov barrier accepts equivalent multiplicative rewrite (`period * wave_speed = wavelength`)
    rewritten = json.loads(dumped)
    rewritten["state_hash"] = "rewritten_state_hash"
    for s in rewritten["ac_invariants_spec"]["wave.ac"]:
        if s["equation"] == "freq * wavelength = wave_speed":
            s["equation"] = "period * wave_speed = wavelength"
            s["exponents"] = [[1, "period"], [1, "wave_speed"], [-1, "wavelength"]]
    ok_rw, note_rw = helix_recursive.energy_strictly_improves(reloaded, rewritten, allow_root_cause_tie=True)
    assert ok_rw is True, note_rw

    # 3. Lyapunov barrier rejects genuinely broken product_conservation (`freq * wavelength = wave_speed` dropped)
    broken = json.loads(dumped)
    broken["state_hash"] = "broken_state_hash"
    broken["ac_invariants_spec"]["wave.ac"] = [
        s for s in broken["ac_invariants_spec"]["wave.ac"] if s["equation"] != "freq * wavelength = wave_speed"
    ]
    ok_bad, note_bad = helix_recursive.energy_strictly_improves(reloaded, broken, allow_root_cause_tie=True)
    assert ok_bad is False and "conservation_broken" in note_bad


def test_kepler_conics_crystallography_ac_apsides_bragg_and_bcc_parity():
    """kepler_conics_crystallography.ac rediscovers Apollonius a*p=b^2, p=a(1-e^2), Bragg d^2*|G|^2=1, BCC F_2 parity, and e=1 parabola."""
    from fractions import Fraction
    from prism.ac import cli as ac_cli
    import io
    from contextlib import redirect_stdout

    laws_dir = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws"
    ac_path = laws_dir / "kepler_conics_crystallography.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "kepler_conics_crystallography"
    prog = ac.compile_release(laws)

    comp = ac.rule_compression(prog, laws)
    assert len(comp["outputs"]) == 17
    assert comp["memorizing_outputs"] == []
    assert all(row["posture"] == "COMPRESSING_LAW" for row in comp["outputs"].values())

    invs = ac.output_invariants(prog, laws)
    assert len(invs) == 10
    eqs = {inv["equation"] for inv in invs}
    assert {
        "ecc_sq + one_minus_e2 = 1",
        "r_apo + r_peri - 2 * semi_major = 0",
        "2 * bcc_half_sum + bcc_parity = h_b + k_b + l_b",
        "is_bound + is_escape = 1",
        "ecc_signed * semi_major = focal_signed",
        "one_minus_e2 * semi_major = semi_latus",
        "r_apo * r_peri = b_sq",
        "semi_latus * semi_major = b_sq",
        "d_sq * inv_d_sq = 1",
        "ecc_signed^2 = ecc_sq",
    } == eqs

    # Empty-space discoveries: circular diagonal (7,7), rectilinear free-fall (0,1), parabolic boundary e=1 (5,5), (0,1,1) Miller plane
    probes = ac.probe_empty_space(prog, laws, limit=12)
    assert any(p["kind"] == "hinge_knee" and p["inputs"] == {"r_1": 7, "r_2": 7} and p["predicted"]["ecc_sq"] == Fraction(0) for p in probes)
    assert any(p["kind"] == "origin_gap" and p["inputs"] == {"r_1": 0, "r_2": 1} and p["predicted"]["ecc_sq"] == Fraction(1) for p in probes)
    assert any(
        p["kind"] == "tolerance_wall"
        and p["inputs"] == {"e_den": 5, "e_num": 5}
        and p["predicted"]["is_elliptic"] is False
        and p["predicted"]["is_non_hyperbolic"] is True
        for p in probes
    )
    assert any(p["kind"] == "origin_gap" and p["inputs"] == {"h_m": 0, "k_m": 1} and p["predicted"]["d_sq"] == Fraction(1, 2) for p in probes)

    # Also verify `prism ac diff --json` cleanly serializes across all 6 conservation classes
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = ac_cli.main(["diff", str(laws_dir / "wave_acoustics_and_standing.ac"), str(ac_path), "--json", "--limit", "3"])
    assert rc == 0
    diff_payload = json.loads(buf.getvalue())
    assert diff_payload["old_domain"] == "wave_acoustics_and_standing"
    assert diff_payload["new_domain"] == "kepler_conics_crystallography"
    assert len(diff_payload["invariants"]["gained"]) == 10


def test_game_theory_nash_shapley_ac_all_six_conservation_classes():
    """200+ invariants milestone: game_theory_nash_shapley.ac exercises all 6 classes (Nash, Shapley, rationing, voting)."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "game_theory_nash_shapley.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "game_theory_nash_shapley"
    prog = ac.compile_release(laws)

    comp = ac.rule_compression(prog, laws)
    assert len(comp["outputs"]) == 24
    assert comp["memorizing_outputs"] == []
    assert all(row["posture"] == "COMPRESSING_LAW" for row in comp["outputs"].values())

    invs = ac.output_invariants(prog, laws)
    assert len(invs) == 15
    assert {inv["kind"] for inv in invs} == {
        "affine_conservation",
        "lattice_conservation",
        "euclidean_decomposition",
        "boolean_partition",
        "quadratic_conservation",
        "product_conservation",
    }
    eqs = {inv["equation"] for inv in invs}
    assert {
        "p_nash + q_nash = 1",
        "p_nash * ua_out = v_nash",
        "q_nash * ub_out = v_nash",
        "phi_1 * phi_2 = phi_max * phi_min",
        "grand_v - phi_1 - phi_2 = 0",
        "phi_diff^2 - phi_gap^2 = 0",
        "claim_out - payout - shortfall = 0",
        "est_out - payout - surplus = 0",
        "2 * half_v + tie_mod = n_voters",
        "voters_out - half_v - max_minority = 1",
        "loses_or_ties + wins_vote = 1",
    }.issubset(eqs)

    # Empty-space discoveries: degenerate game pole (u_a=-1, u_b=1), Shapley symmetry knee (6,6), pure strategy corner (0,1), exact 50% tie (6,3)
    probes = ac.probe_empty_space(prog, laws, limit=12)
    assert any(p["kind"] == "rational_pole" and p["inputs"] == {"u_a": -1, "u_b": 1} and {"p_nash", "q_nash", "v_nash"}.issubset(set(p["unknown_holes"])) for p in probes)
    assert any(p["kind"] == "hinge_knee" and p["inputs"] == {"v1": 6, "v2": 6} and p["predicted"]["phi_gap"] == Fraction(0) for p in probes)
    assert any(p["kind"] == "origin_gap" and p["inputs"] == {"u_a": 0, "u_b": 1} and p["predicted"]["p_nash"] == Fraction(1) for p in probes)
    assert any(p["kind"] == "hyperplane_witness" and p["inputs"] == {"n_tot": 6, "yes_v": 3} and p["predicted"]["wins_vote"] is False for p in probes)


def test_stage0_structural_walls_and_compound_faults_outrank_smooth_origin_gaps():
    """Stage-0 tolerance_wall, hyperplane_witness, and compound_fault probes must surface ahead of smooth origin_gap."""
    laws_dir = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws"

    for fname, expected_kinds in (
        ("quantitative_finance_parity.ac", {"tolerance_wall"}),
        ("queueing_distributed_systems.ac", {"tolerance_wall", "hyperplane_witness"}),
        ("digital_logic_interlocks.ac", {"compound_fault"}),
    ):
        _, laws = ac.parse((laws_dir / fname).read_text(encoding="utf-8"))
        prog = ac.compile_release(laws)
        top12_kinds = {p["kind"] for p in ac.probe_empty_space(prog, laws, limit=12)}
        assert expected_kinds.issubset(top12_kinds), f"{fname} missing {expected_kinds - top12_kinds} in top-12"


def test_robotics_kinematics_projective_ac_all_six_classes_and_moreau_deadzone():
    """Domain #63: Robotics kinematics, projective Möbius S¹ & 3-piece continuous Moreau deadzone (all 6 classes)."""
    from fractions import Fraction

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "robotics_kinematics_projective.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "robotics_kinematics_projective"
    prog = ac.compile_release(laws)

    comp = ac.rule_compression(prog, laws)
    assert len(comp["outputs"]) == 29
    assert comp["memorizing_outputs"] == []
    assert all(row["posture"] == "COMPRESSING_LAW" for row in comp["outputs"].values())

    # Moreau duals: clamp (`guarded`) + soft-thresholding deadzone (3-piece continuous `piecewise`) snap exact knots ±10
    assert prog["outputs"]["tau_out"]["form"] == "guarded"
    tau_ex = prog["outputs"]["tau_excess"]
    assert tau_ex["form"] == "piecewise"
    assert tau_ex["threshold"] == "-10" and tau_ex["high_threshold"] == "10" and tau_ex["continuous"] is True
    assert ac.evaluate(prog, {"tau_cmd": Fraction(-15, 1)}) == {
        "tau_in": Fraction(-15),
        "tau_out": Fraction(-10),
        "tau_excess": Fraction(-5),
    }
    assert ac.evaluate(prog, {"tau_cmd": Fraction(3, 2)}) == {
        "tau_in": Fraction(3, 2),
        "tau_out": Fraction(3, 2),
        "tau_excess": Fraction(0),
    }
    assert ac.evaluate(prog, {"tau_cmd": Fraction(25, 2)}) == {
        "tau_in": Fraction(25, 2),
        "tau_out": Fraction(10),
        "tau_excess": Fraction(5, 2),
    }

    invs = ac.output_invariants(prog, laws)
    assert len(invs) == 17
    assert {inv["kind"] for inv in invs} == {
        "affine_conservation",
        "lattice_conservation",
        "euclidean_decomposition",
        "boolean_partition",
        "quadratic_conservation",
        "product_conservation",
    }
    eqs = {inv["equation"] for inv in invs}
    assert {
        "tau_excess + tau_out - tau_in = 0",
        "r_in + track_w - r_out = 0",
        "2 * r_center - r_in - r_out = 0",
        "inv_ratio * speed_ratio = 1",
        "inv_ratio * r_out = r_in",
        "mob_inv * mob_w = 1",
        "one_plus_cos * t_slope = sin_th",
        "cos_th^2 + sin_th^2 = 1",
        "link_diff^2 - r_min^2 = 0",
        "4 * quad_rev + quad_phase = ticks",
        "ticks_out - half_rev - prev_half = 1",
        "is_overloaded + is_within_limit = 1",
    }.issubset(eqs)

    # Empty-space discoveries: Ackermann pivot pole, twin Möbius poles t=±1, equal-link ridge, ±10 torque knees, tank turn
    probes = ac.probe_empty_space(prog, laws, limit=15)
    assert any(p["kind"] == "rational_pole" and p["inputs"] == {"r_turn": 1, "h_track": 1} and "speed_ratio" in p["unknown_holes"] for p in probes)
    assert any(p["kind"] == "rational_pole" and p["inputs"] == {"t": 1} and "mob_w" in p["unknown_holes"] for p in probes)
    assert any(p["kind"] == "rational_pole" and p["inputs"] == {"t": -1} and "mob_inv" in p["unknown_holes"] for p in probes)
    assert any(p["kind"] == "hinge_knee" and p["inputs"] == {"l1": 6, "l2": 6} and p["predicted"]["r_min"] == Fraction(0) for p in probes)
    assert any(p["kind"] == "hinge_knee" and p["inputs"] == {"tau_cmd": -10} for p in probes)
    assert any(p["kind"] == "hinge_knee" and p["inputs"] == {"tau_cmd": 10} for p in probes)
    assert any(p["kind"] == "origin_gap" and p["inputs"] == {"r_turn": 0, "h_track": 1} and "speed_ratio" in p["sign_inversions"] for p in probes)

    # 3-piece continuous piecewise: exact non-integer rational knots (-5/2, +7/2) + fail-closed on discontinuity/underdetermination
    _, rat_laws = ac.parse(
        "domain lasso_asym\n"
        "law shrink\n"
        "    for x in [-6, -5, -4, -2, 0, 2, 3, 5, 6, 7]\n"
        "    expect y = x + 5/2 if x <= -5/2 else (x - 7/2 if x >= 7/2 else 0)\n"
    )
    rat_prog = ac.compile_release(rat_laws)
    yr = rat_prog["outputs"]["y"]
    assert yr["form"] == "piecewise" and yr["threshold"] == "-5/2" and yr["high_threshold"] == "7/2"
    assert ac.evaluate(rat_prog, {"x": Fraction(-3)})["y"] == Fraction(-1, 2)
    assert ac.evaluate(rat_prog, {"x": Fraction(4)})["y"] == Fraction(1, 2)

    _, disc_laws = ac.parse(
        "domain disc_step\n"
        "law step\n"
        "    for x in [-6, -5, -4, -1, 0, 1, 4, 5, 6]\n"
        "    expect y = x if x <= -3 else (x + 10 if x >= 3 else 0)\n"
    )
    assert ac.compile_release(disc_laws)["outputs"]["y"]["form"] == "decision"

    _, under_laws = ac.parse(
        "domain under_wing\n"
        "law shrink_sparse\n"
        "    for x in [-16, -12, -4, 0, 4, 12, 16]\n"
        "    expect y = x + 10 if x <= -10 else (x - 10 if x >= 10 else 0)\n"
    )
    assert ac.compile_release(under_laws)["outputs"]["y"]["form"] == "decision"


def test_decision_rules_fail_closed_when_always_present_fields_are_missing():
    """Decision trees must never hallucinate default leaves when an always-present required field is omitted."""
    from fractions import Fraction
    from prism.ac import behavior

    laws_dir = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws"

    # 1. riemann_proof.ac: omitting any (or all) proof obligations must stay unknown, never fail-open to "accept"!
    _, r_laws = ac.parse((laws_dir / "riemann_proof.ac").read_text(encoding="utf-8"))
    r_prog = ac.compile_release(r_laws)
    assert r_prog["outputs"]["verdict"]["form"] == "decision"
    assert ac.evaluate(r_prog, {}) == {}
    assert ac.evaluate(r_prog, {"pinned": "pass", "target": "pass", "kernel": "pass", "axioms": "pass"}) == {}
    assert ac.evaluate(
        r_prog,
        {"pinned": "pass", "target": "pass", "kernel": "pass", "axioms": "pass", "independent": "pass"},
    ) == {"verdict": "accept"}

    # 2. reading.ac: default cap=20 still satisfies {'reading': 8}, but omitting 'reading' itself stays unknown
    _, rd_laws = ac.parse((laws_dir / "reading.ac").read_text(encoding="utf-8"))
    rd_prog = ac.compile_release(rd_laws)
    assert ac.evaluate(rd_prog, {}) == {}
    assert ac.evaluate(rd_prog, {"reading": 8}) == {"amount": Fraction(8), "basis": "measured"}

    # 3. Disjoint multi-law file: a memorizing decision output on `x` must not bleed into empty-space probes on `z`
    _, mix_laws = ac.parse(
        "domain disjoint_decision\n"
        "law sparse_dec\n"
        "    for x in [1, 2, 3, 4]\n"
        "    expect tag = \"a\" if x == 2 else \"b\"\n"
        "law smooth_lin\n"
        "    for z in [1, 2, 3, 4]\n"
        "    expect y = 2 * z + 1\n"
    )
    mix_prog = ac.compile_release(mix_laws)
    assert mix_prog["outputs"]["tag"]["form"] == "decision"
    assert ac.evaluate(mix_prog, {"z": 10}) == {"y": Fraction(21)}
    assert "tag" not in ac.evaluate(mix_prog, {"z": 10})

    # 4. Optional `given`-split fields remain allowed when legitimately omitted in training examples
    opt_prog = behavior.synthesize([
        ({"a": 1}, "no1"),
        ({"a": 2}, "no2"),
        ({"a": 1, "b": True}, "yes1"),
        ({"a": 2, "b": True}, "yes2"),
    ])
    assert opt_prog["fields"] == ["a", "b"]
    assert opt_prog["required"] == ["a"]
    assert behavior.execute(opt_prog, {"a": 1}) == {"result": "no1"}
    assert behavior.execute(opt_prog, {"a": 1, "b": True}) == {"result": "yes1"}
    assert behavior.execute(opt_prog, {}) == {"unknown": "missing required field"}


def test_live_double_helix_catches_decode_nonfinite_and_extend_iterator():
    """Live 4-agent 90°-offset Double Helix catches: decode rejects NaN/Inf/1e999; extend handles iterators."""
    from prism.ac import behavior

    for bad in ("NaN", "Infinity", "-Infinity", '{"x": NaN}', '{"x": 1e999}', '{"x": -1e999}'):
        with pytest.raises(ValueError, match="non-finite"):
            behavior.decode(bad)
    assert behavior.decode('{"x": 1.5}') == {"x": 1.5}
    # Round-trip bit-limit parity: number() must never emit a Fraction exceeding decode()'s 1024-bit cap
    assert behavior.number("1.234567890123456789e-300") is None
    ok_tiny = behavior.number("1.25e-100")
    assert ok_tiny is not None and behavior.decode(behavior.freeze(ok_tiny)) == ok_tiny

    src = (
        "domain iter_ext\n"
        "law l1\n"
        "    for x in [1, 2, 3]\n"
        "    expect y = x\n"
        "law l2\n"
        "    for x in [4, 5, 6]\n"
        "    expect y = 2 * x\n"
    )
    _, laws = ac.parse(src)
    base_prog = ac.compile_release(laws[:1])
    # Passing a one-shot generator must still detect falsifying counterexamples and update the rule!
    ext_prog, decisions = ac.extend(base_prog, (law for law in laws))
    assert decisions["y"]["status"] == "changed"
    assert ac.score(ext_prog, laws[1].cases) == [3, 3]


def test_product_conservation_discovers_square_power_and_four_term_voigt_reuss_without_transitivity_dups():
    """5c (`a^2 = b`) and 5d (`a*b = c*d`) discover Poynting/Voigt-Reuss while filtering polynomial duplicates."""
    laws_dir = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws"
    # 1. Materials Science: Voigt-Reuss irreducible 4-term AM*HM = E1*E2 product law + hyperbolic cosh^2 - sinh^2 = 1
    _, mat_laws = ac.parse((laws_dir / "materials_gibbs_lever_crystal.ac").read_text(encoding="utf-8"))
    mat_invs = ac.output_invariants(ac.compile_release(mat_laws), mat_laws)
    mat_eqs = {i["equation"] for i in mat_invs}
    assert "e1_out * e2_out = e_reuss * e_voigt" in mat_eqs
    assert "hyp_cosh^2 - hyp_sinh^2 = 1" in mat_eqs

    # 2. Power Electronics: square-power Poynting identity gamma_refl^2 = pwr_refl
    _, pe_laws = ac.parse((laws_dir / "power_electronics_threephase_ieee1459.ac").read_text(encoding="utf-8"))
    pe_invs = ac.output_invariants(ac.compile_release(pe_laws), pe_laws)
    assert any(i["kind"] == "product_conservation" and i["equation"] == "gamma_refl^2 = pwr_refl" for i in pe_invs)

    # 3. Control Theory: redundant simplex cross-products (`ki_out * w_p = kp_out * w_i`) stay filtered out
    _, ctrl_laws = ac.parse((laws_dir / "control_tustin_nyquist_pid.ac").read_text(encoding="utf-8"))
    ctrl_invs = ac.output_invariants(ac.compile_release(ctrl_laws), ctrl_laws)
    assert not any(i["equation"].count("*") == 2 for i in ctrl_invs)


def test_extended_scientific_moduli_sexagesimal_byte_and_circle_degree_discovery():
    """Extended constant moduli (60, 256, 360) synthesize COMPRESSING_LAW + Euclidean conservation + fail-closed span guard."""
    from fractions import Fraction

    src = """domain sexagesimal_byte_circle
law sexagesimal_arcmin
    for arc in [0, 1, 29, 59, 60, 61, 119, 120, 121, 179, 180, 239]
    expect deg_q = arc // 60
    expect arc_r = arc % 60
law byte_wrap_256
    for raw in [0, 1, 127, 255, 256, 257, 511, 512, 767]
    expect hi_byte = raw // 256
    expect lo_byte = raw % 256
law circle_360
    for ang in [-360, -1, 0, 1, 180, 359, 360, 361, 719, 720]
    expect turns = ang // 360
    expect wrapped = ang % 360
"""
    dom, laws = ac.parse(src)
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert all(r["posture"] == "COMPRESSING_LAW" for r in comp["outputs"].values())
    assert prog["outputs"]["arc_r"] == {"form": "remainder", "field": "arc", "modulus": 60}
    assert prog["outputs"]["lo_byte"] == {"form": "remainder", "field": "raw", "modulus": 256}
    assert prog["outputs"]["wrapped"] == {"form": "remainder", "field": "ang", "modulus": 360}
    # Negative empty-space prediction preserves exact Euclidean floor semantics (-1 % 60 == 59, -90 % 360 == 270)
    assert ac.assess(prog, {"arc": -1}, laws)["predicted"] == {"deg_q": Fraction(-1), "arc_r": Fraction(59)}
    assert ac.assess(prog, {"ang": -90}, laws)["predicted"] == {"turns": Fraction(-1), "wrapped": Fraction(270)}
    invs = {i["equation"] for i in ac.output_invariants(prog, laws)}
    assert {"60 * deg_q + arc_r = arc", "256 * hi_byte + lo_byte = raw", "360 * turns + wrapped = ang"}.issubset(invs)

    # Fail-closed span guard: a narrow 3-point boundary step [59, 60, 61] (span 2 < 60)
    # must NOT hallucinate global period-60 quotient law.
    narrow_src = """domain narrow_step
law step_only
    for x in [59, 60, 61]
    expect q = x // 60
"""
    _, narrow_laws = ac.parse(narrow_src)
    narrow_prog = ac.compile_release(narrow_laws)
    assert narrow_prog["outputs"]["q"] != {"form": "quotient", "field": "x", "modulus": 60}


def test_geodesy_navigation_wgs84_mercator_6_classes_and_extended_moduli():
    """Domain #76 (Geodesy/WGS-84/Mercator) achieves 27/27 COMPRESSING_LAW, 20 invariants across 6/6 classes, and mod 60/360."""
    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "geodesy_navigation_wgs84_mercator.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "geodesy_navigation_wgs84_mercator"
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert len(comp["outputs"]) == 27
    assert comp["memorizing_outputs"] == []
    assert comp["underdetermined_outputs"] == []
    invs = ac.output_invariants(prog, laws)
    assert len(invs) == 20
    assert len({i["kind"] for i in invs}) == 6
    eqs = {i["equation"] for i in invs}
    assert {
        "60 * dms_deg + dms_min = arc_min",
        "360 * compass_turns + azimuth_deg = hdg",
        "a_share * e_sq = f_flat",
        "a_share * f_flat = n_third",
        "axis_ratio^2 = axis_ratio_sq",
        "merc_scale^2 - merc_tan^2 = 1",
        "parallel_r^2 + sin_lat^2 = 1",
        "merc_scale * parallel_r = 1",
        "above_horizon + below_horizon = 1",
        "arc_out - dms_even - dms_odd = 1",
    }.issubset(eqs)



