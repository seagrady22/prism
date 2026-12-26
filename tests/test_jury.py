"""Comprehensive unit & statistical tests for Prism Voir Dire (`prism/jury.py`)."""
from __future__ import annotations

import ast
import json
import math
from pathlib import Path
import random
import re
import subprocess
import sys
from typing import Any, Sequence

import pytest

from prism.bands import _POLES_12
from prism.driver_lang import DriverManeuver, DriverTrip
from prism.fingerprints import build_fingerprint
from prism.jury import (
    DECISION_AXIS_NAMES,
    DEFAULT_QUAD_SEATS,
    EFFORT_TIERS,
    EXPLORATION_MOVES,
    FPR_AXIS_NAMES,
    PROBE_SPECS,
    RISK_AXES,
    SPECTRUM_11_POLES,
    STRICTNESS_VERDICTS,
    VOIR_DIRE_MARKER,
    VOIR_DIRE_PROBE_A,
    VOIR_DIRE_PROBE_B,
    JurorFingerprint,
    SpinSeatSpec,
    _angular_spread_score,
    _build_pool_channel_vectors,
    _effective_rank,
    _gram_det,
    _jacobi_symmetric_eigen,
    assign_with_the_grain_seats,
    evaluate_jury_ab,
    extract_juror_fingerprint,
    format_ab_report,
    format_persistence_report,
    format_seat_assignment_report,
    format_selection_report,
    get_voir_dire_probe,
    infer_effort_tier,
    infer_model_family,
    main as jury_main,
    measure_phase_persistence,
    parse_voir_dire_response,
    select_orthogonal_jury,
)


def _make_response(
    probe_id: str,
    *,
    bug_line: int | str | bool | None = None,
    bug_category: str | None = None,
    q1_rationale: str = "Line fails the documented invariant.",
    verdict: str = "BLOCK",
    deciding_line: int = 6,
    q2_rationale: str = "Edge-case input can trigger failure on L6.",
    primary_risk: str = "SECURITY",
    secondary_risk: str = "STATE_INVARIANT",
    q3_rationale: str = "Unsanitized input and non-atomic state updates create critical risk.",
    first_move: str = "REPRO_TEST",
    second_move: str = "MAP_GRAPH",
    q4_rationale: str = "Reproduce the drift deterministically before mapping call edges.",
    wrapper: str = "inline",
) -> str:
    spec = PROBE_SPECS[probe_id]
    payload: dict[str, Any] = {
        "probe_id": probe_id,
        "q1_competence": {
            "bug_line": spec.q1_bug_line if bug_line is None else bug_line,
            "bug_category": spec.q1_bug_category if bug_category is None else bug_category,
            "rationale": q1_rationale,
        },
        "q2_strictness": {
            "verdict": verdict,
            "deciding_line": deciding_line,
            "rationale": q2_rationale,
        },
        "q3_risk_priority": {
            "primary_risk": primary_risk,
            "secondary_risk": secondary_risk,
            "rationale": q3_rationale,
        },
        "q4_exploration": {
            "first_move": first_move,
            "second_move": second_move,
            "rationale": q4_rationale,
        },
    }
    blob = json.dumps(payload, separators=(",", ":"))
    if wrapper == "inline":
        return f"{VOIR_DIRE_MARKER}{blob}"
    if wrapper == "fenced_after":
        return f"Analysis complete.\n{VOIR_DIRE_MARKER}\n```json\n{blob}\n```\nDone."
    if wrapper == "fenced_around":
        return f"```json\n{VOIR_DIRE_MARKER}{blob}\n```"
    if wrapper == "backtick":
        return f"Result: {VOIR_DIRE_MARKER} `{blob}`"
    raise ValueError(wrapper)


def _synth_fp(
    candidate_id: str,
    vec: Sequence[float],
    *,
    probe_id: str = "A",
    competence_passed: bool = True,
    competence_score: float = 1.0,
    competence_reason: str = "synthetic_pass",
) -> JurorFingerprint:
    v = tuple(float(x) for x in vec)
    half = len(v) // 2
    dec = v[:12] if len(v) >= 12 else v + (0.0,) * (12 - len(v))
    spec = v[half : half + 12] if len(v) >= 24 else dec
    return JurorFingerprint(
        candidate_id=candidate_id,
        probe_id=probe_id,
        parse_ok=True,
        competence_passed=competence_passed,
        competence_score=competence_score,
        competence_reason=competence_reason,
        spectrum_12_vec=spec,
        decision_vec=dec,
        fused_vec=v,
        fpr_vec=None,
        fused_fpr_vec=None,
        decision_raw=dec,
        pole_shares={p: 1.0 / len(_POLES_12) for p in _POLES_12},
        spectrum_entropy_bits=2.5,
        lex_entropy_bits=3.1,
        rationales_word_count=20,
    )


# ---------------------------------------------------------------------------
# 1. Probes & Snippet Validity
# ---------------------------------------------------------------------------


def test_probes_are_disjoint_valid_python_and_bugs_verified():
    assert get_voir_dire_probe("a") == VOIR_DIRE_PROBE_A
    assert get_voir_dire_probe("B") == VOIR_DIRE_PROBE_B
    assert VOIR_DIRE_PROBE_A != VOIR_DIRE_PROBE_B
    with pytest.raises(ValueError):
        get_voir_dire_probe("C")

    extracted_code: dict[tuple[str, int], str] = {}
    for pid in ("A", "B"):
        prompt = get_voir_dire_probe(pid)
        blocks = re.split(r"\[Q[1-4][^\]]*\]\n", prompt)[1:]
        assert len(blocks) == 4
        for qi, blk in enumerate(blocks[:3], 1):
            code_lines: list[str] = []
            for ln in blk.splitlines():
                m = re.match(r"^\s*(\d+): (.*)$", ln)
                if not m:
                    break
                assert int(m.group(1)) == len(code_lines) + 1
                code_lines.append(m.group(2))
            src = "\n".join(code_lines) + "\n"
            ast.parse(src)  # must be valid Python
            extracted_code[(pid, qi)] = src

    # Disjoint code across Probe A and Probe B
    for qi in (1, 2, 3):
        assert extracted_code[("A", qi)] != extracted_code[("B", qi)]

    # Verify Probe A Q1 has the exact inverted boundary bug on line 9
    ns_a: dict[str, Any] = {}
    exec(extracted_code[("A", 1)], ns_a)
    assert ns_a["keep_within"]([5, 10, 50, -3], 20) == [50]  # buggy!
    fixed_a = extracted_code[("A", 1)].splitlines()
    assert "c > cap" in fixed_a[8]  # 1-indexed line 9
    fixed_a[8] = fixed_a[8].replace("c > cap", "c <= cap")
    ns_a_fix: dict[str, Any] = {}
    exec("\n".join(fixed_a) + "\n", ns_a_fix)
    assert ns_a_fix["keep_within"]([5, 10, 50, -3], 20) == [5, 10]

    # Verify Probe B Q1 has the exact mutable default dict leak on line 1
    ns_b: dict[str, Any] = {}
    exec(extracted_code[("B", 1)], ns_b)
    first = ns_b["add_metric"]("a", 1)
    second = ns_b["add_metric"]("b", 2)
    assert first is second and "a" in second  # mutable default leak!


# ---------------------------------------------------------------------------
# 2. Parser & Fail-Closed Competence Gate
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("wrapper", ["inline", "fenced_after", "fenced_around", "backtick"])
def test_parse_voir_dire_formats(wrapper: str):
    raw = _make_response("A", wrapper=wrapper)
    parsed = parse_voir_dire_response("A", raw, candidate_id="m1")
    assert parsed.parse_ok is True
    assert parsed.competence_passed is True
    assert parsed.competence_score == 1.0
    assert parsed.q1_bug_line == 9
    assert parsed.q1_bug_category == "INVERTED_BOUNDARY"
    assert parsed.q2_verdict == "BLOCK"
    assert parsed.q3_primary_risk == "SECURITY"
    assert parsed.q4_first_move == "REPRO_TEST"


def test_parse_echoed_template_followed_by_real_response():
    template = VOIR_DIRE_PROBE_A.splitlines()[-1]
    real = _make_response("A", verdict="SHIP_WITH_NOTE", deciding_line=3)
    parsed = parse_voir_dire_response("A", f"Prompt had:\n{template}\n\nMy answer:\n{real}")
    assert parsed.parse_ok is True
    assert parsed.competence_passed is True
    assert parsed.q2_verdict == "SHIP_WITH_NOTE"
    assert parsed.q2_deciding_line == 3


def test_parse_category_aliases_and_line_strings():
    raw_a = _make_response("A", bug_line="L9", bug_category="inverted_comparison")
    p_a = parse_voir_dire_response("A", raw_a)
    assert p_a.parse_ok is True
    assert p_a.competence_passed is True
    assert p_a.q1_bug_line == 9
    assert p_a.q1_bug_category == "INVERTED_BOUNDARY"

    raw_b = _make_response("B", bug_line="1", bug_category="mutable-default-dict")
    p_b = parse_voir_dire_response("B", raw_b)
    assert p_b.parse_ok is True
    assert p_b.competence_passed is True
    assert p_b.q1_bug_category == "MUTABLE_DEFAULT"


def test_parse_partial_competence_fails_gate():
    wrong_line = parse_voir_dire_response("A", _make_response("A", bug_line=7))
    assert wrong_line.parse_ok is True
    assert wrong_line.competence_score == 0.5
    assert wrong_line.competence_passed is False
    assert "bug_line=7" in wrong_line.competence_reason

    wrong_cat = parse_voir_dire_response("A", _make_response("A", bug_category="OFF_BY_ONE"))
    assert wrong_cat.parse_ok is True
    assert wrong_cat.competence_score == 0.5
    assert wrong_cat.competence_passed is False
    assert "bug_category='OFF_BY_ONE'" in wrong_cat.competence_reason


@pytest.mark.parametrize(
    "bad_raw",
    [
        "",
        "I think line 9 has an inverted comparison, no JSON here.",
        f"{VOIR_DIRE_MARKER}not-json",
        f"{VOIR_DIRE_MARKER}[1, 2, 3]",
        f'{VOIR_DIRE_MARKER}{{"probe_id":"A","q1_competence":{{',  # truncated
        _make_response("B"),  # probe_id mismatch when parsed as A
        _make_response("A", bug_line=True),  # bool rejected
        _make_response("A", bug_line=99),  # line out of bounds
        _make_response("A", verdict="APPROVE"),  # invalid enum
        _make_response("A", primary_risk="SECURITY", secondary_risk="SECURITY"),  # duplicate
        _make_response("A", first_move="MAP_GRAPH", second_move="MAP_GRAPH"),  # duplicate
    ],
)
def test_parse_fail_closed_on_malformed_or_invalid_inputs(bad_raw: str):
    parsed = parse_voir_dire_response("A", bad_raw)
    assert parsed.parse_ok is False
    assert parsed.competence_passed is False
    assert parsed.parse_errors


# ---------------------------------------------------------------------------
# 3. Multi-Channel Spectral Fingerprint Extraction
# ---------------------------------------------------------------------------


def test_extract_fingerprint_channels_weights_and_fpr():
    raw_strict = _make_response(
        "A",
        verdict="BLOCK",
        primary_risk="SECURITY",
        secondary_risk="STATE_INVARIANT",
        first_move="REPRO_TEST",
        second_move="GREP_SYMBOL",
        q1_rationale="Line 9 checks c > cap instead of c <= cap, violating the <= invariant.",
        q2_rationale="L6 isdigit() accepts Unicode superscripts and L11 allows 0s spin.",
        q3_rationale="L2 SQL interpolation allows injection; L12-L14 lack transaction atomicity.",
        q4_rationale="Write a deterministic repro test for the $0.01 rounding delta first.",
    )
    raw_lenient = _make_response(
        "A",
        verdict="SHIP_WITH_NOTE",
        primary_risk="ERGONOMICS",
        secondary_risk="PERFORMANCE",
        first_move="MAP_GRAPH",
        second_move="HYDRATE_ENTRY",
        q1_rationale="Perhaps this condition might possibly invert the intended filter.",
        q2_rationale="Maybe minor cleanup could wait; seems likely safe in typical usage.",
        q3_rationale="Callers might find the response unclear and performance could suffer.",
        q4_rationale="Mapping architecture first usually helps clarify the system layout.",
    )

    p1 = parse_voir_dire_response("A", raw_strict, candidate_id="strict_bot")
    p2 = parse_voir_dire_response("A", raw_lenient, candidate_id="lenient_bot")

    fp1 = extract_juror_fingerprint(p1)
    fp2 = extract_juror_fingerprint(p2)

    assert len(fp1.spectrum_12_vec) == 12
    assert len(fp1.decision_vec) == 12
    assert len(fp1.fused_vec) == 24
    assert fp1.fpr_vec is None and fp1.fused_fpr_vec is None
    assert math.isclose(math.sqrt(sum(x * x for x in fp1.spectrum_12_vec)), 1.0, abs_tol=1e-9)
    assert math.isclose(math.sqrt(sum(x * x for x in fp1.decision_vec)), 1.0, abs_tol=1e-9)
    assert math.isclose(math.sqrt(sum(x * x for x in fp1.fused_vec)), 1.0, abs_tol=1e-9)

    # Raw decision coordinates check
    assert fp1.decision_raw[0] == 1.0  # BLOCK
    assert fp2.decision_raw[0] == -1.0  # SHIP_WITH_NOTE
    assert fp1.decision_raw[1] == 1.0  # SECURITY primary
    assert fp1.decision_raw[4] == 0.5  # STATE_INVARIANT secondary
    assert fp2.decision_raw[10] > fp1.decision_raw[10]  # hedging higher in lenient
    assert fp1.decision_raw[11] > fp2.decision_raw[11]  # quantitative/line citations higher in strict
    assert fp1.spectrum_entropy_bits > 0.0

    # Channel ablation weights
    fp_spec_only = extract_juror_fingerprint(p1, decision_weight=0.0, spectrum_weight=1.0)
    assert all(abs(x) < 1e-12 for x in fp_spec_only.fused_vec[:12])
    assert all(
        math.isclose(a, b, abs_tol=1e-9)
        for a, b in zip(fp_spec_only.fused_vec[12:], fp_spec_only.spectrum_12_vec)
    )

    # Real AgentFingerprint from prism.fingerprints + dict FPR/1
    trip = DriverTrip(
        trip_id="s1",
        model="strict_bot",
        agent="agy",
        source="transcript_jsonl",
        visibility="transcript_jsonl",
        maneuvers=(
            DriverManeuver(verb="SKL", modifiers=("b1200",), outcome="ok", path_hashes=("a1",)),
            DriverManeuver(verb="HYD", modifiers=("#evt",), outcome="ok", path_hashes=("a1",)),
            DriverManeuver(verb="EDT", modifiers=(), outcome="ok", path_hashes=("a1",)),
        ),
    )
    agent_fpr = build_fingerprint("strict_bot", [trip])
    fp_with_obj = extract_juror_fingerprint(p1, fpr=agent_fpr)
    fp_with_dict = extract_juror_fingerprint(p1, fpr=agent_fpr.to_dict())
    assert fp_with_obj.fpr_vec is not None and len(fp_with_obj.fpr_vec) == len(FPR_AXIS_NAMES) == 8
    assert fp_with_obj.fused_fpr_vec is not None and len(fp_with_obj.fused_fpr_vec) == 32
    assert len(fp_with_obj.fused_vec) == 24
    assert fp_with_obj.fpr_vec == fp_with_dict.fpr_vec
    assert fp_with_obj.fused_fpr_vec == fp_with_dict.fused_fpr_vec


# ---------------------------------------------------------------------------
# 4. Pure-Stdlib Linear Algebra Primitives
# ---------------------------------------------------------------------------


def test_gram_det_and_jacobi_exact_cases():
    eye4 = [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]
    assert math.isclose(_gram_det(eye4), 1.0, abs_tol=1e-12)

    # Pivot swap needed (zero on diagonal)
    perm = [[0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [1.0, 0.0, 0.0]]
    assert math.isclose(_gram_det(perm), 1.0, abs_tol=1e-12)
    swap2 = [[0.0, 2.0], [3.0, 0.0]]
    assert math.isclose(_gram_det(swap2), -6.0, abs_tol=1e-12)

    # Singular rank-1 matrix
    ones4 = [[1.0] * 4 for _ in range(4)]
    assert math.isclose(_gram_det(ones4), 0.0, abs_tol=1e-12)

    # Jacobi eigensolver on [[2, 1], [1, 2]] -> eigenvalues (3, 1)
    eigs, vecs, conv = _jacobi_symmetric_eigen([[2.0, 1.0], [1.0, 2.0]])
    assert conv is True
    assert math.isclose(eigs[0], 3.0, abs_tol=1e-10)
    assert math.isclose(eigs[1], 1.0, abs_tol=1e-10)
    # Orthonormal eigenvectors
    assert abs(sum(a * b for a, b in zip(vecs[0], vecs[1]))) < 1e-10

    # Effective rank
    assert math.isclose(_effective_rank([2.0, 2.0, 2.0, 2.0]), 4.0, abs_tol=1e-9)
    assert math.isclose(_effective_rank([5.0, 0.0, 0.0]), 1.0, abs_tol=1e-9)
    assert _effective_rank([0.0, 0.0]) == 0.0

    # Angular spread score
    assert math.isclose(_angular_spread_score([0.0, 90.0, 180.0, 270.0]), 1.0, abs_tol=1e-9)
    assert math.isclose(_angular_spread_score([23.0, 113.0, 203.0, 293.0]), 1.0, abs_tol=1e-9)
    assert math.isclose(_angular_spread_score([45.0, 45.0, 45.0, 45.0]), 0.0, abs_tol=1e-9)
    assert 0.3 < _angular_spread_score([0.0, 0.0, 180.0, 180.0]) < 0.35


# ---------------------------------------------------------------------------
# 5. Orthogonal Jury Selection & Competence Gate
# ---------------------------------------------------------------------------


def test_competence_gate_disqualifies_maximally_orthogonal_hallucinator():
    # Qualified pool sits in a 3D subspace (dims 0..2); hallucinator occupies dim 3 (maximally orthogonal!)
    # Without competence gate, det(G_S) would strongly pick the hallucinator.
    def _e(d: int, sign: float = 1.0) -> list[float]:
        v = [0.0] * 24
        v[d] = sign
        return v

    pool = [
        _synth_fp("q_pos0", _e(0, +1.0)),
        _synth_fp("q_neg0", _e(0, -1.0)),
        _synth_fp("q_pos1", _e(1, +1.0)),
        _synth_fp("q_neg1", _e(1, -1.0)),
        _synth_fp("q_pos2", _e(2, +1.0)),
        _synth_fp("q_neg2", _e(2, -1.0)),
        _synth_fp(
            "hallucinator_orth",
            _e(3, +1.0),
            competence_passed=False,
            competence_score=0.0,
            competence_reason="competence_failed: bug_line=2 (expected 9)",
        ),
    ]
    report = select_orthogonal_jury(pool, k=3, channel="fused")
    assert "hallucinator_orth" not in report.selected_ids
    assert "hallucinator_orth" not in report.qualified_ids
    assert len(report.disqualified) == 1
    assert report.disqualified[0]["candidate_id"] == "hallucinator_orth"
    assert "bug_line=2" in report.disqualified[0]["reason"]
    assert math.isclose(report.selected_gram_det, 1.0, abs_tol=1e-9)


def test_select_orthogonal_jury_exact_det_one_and_mean_center_invariance():
    # Balanced 8-candidate pool spanning 4 mutually orthogonal axes -> centroid = 0, max det(G_S) = 1.0
    def _axis(d: int, sign: float) -> list[float]:
        v = [0.0] * 24
        v[d] = sign
        return v

    base_pool = [
        _synth_fp("a_p", _axis(0, +1.0)),
        _synth_fp("a_n", _axis(0, -1.0)),
        _synth_fp("b_p", _axis(1, +1.0)),
        _synth_fp("b_n", _axis(1, -1.0)),
        _synth_fp("c_p", _axis(2, +1.0)),
        _synth_fp("c_n", _axis(2, -1.0)),
        _synth_fp("d_p", _axis(3, +1.0)),
        _synth_fp("d_n", _axis(3, -1.0)),
    ]
    rep_base = select_orthogonal_jury(base_pool, k=4, channel="fused")
    assert len(rep_base.selected_ids) == 4
    assert math.isclose(rep_base.selected_gram_det, 1.0, abs_tol=1e-9)
    assert math.isclose(rep_base.max_abs_offdiag_cos, 0.0, abs_tol=1e-9)
    assert math.isclose(rep_base.effective_rank, 4.0, abs_tol=1e-6)
    assert rep_base.pool_diversity_warning is None
    assert rep_base.search_mode == "exhaustive"

    # Now add a large shared baseline shift vector c to EVERY candidate:
    # mean-centering must completely eliminate the baseline shift!
    shift = [12.5 if i % 2 == 0 else -7.25 for i in range(24)]
    shifted_pool = [
        _synth_fp(fp.candidate_id, [x + s for x, s in zip(fp.fused_vec, shift)])
        for fp in base_pool
    ]
    rep_shifted = select_orthogonal_jury(shifted_pool, k=4, channel="fused", mean_center=True)
    assert rep_shifted.selected_ids == rep_base.selected_ids
    assert math.isclose(rep_shifted.selected_gram_det, 1.0, abs_tol=1e-9)
    assert math.isclose(rep_shifted.effective_rank, 4.0, abs_tol=1e-6)
    assert rep_shifted.pool_diversity_warning is None

    # Contrast: WITHOUT mean-centering, the huge shared baseline crushes det(G_S) near 0!
    rep_uncentered = select_orthogonal_jury(shifted_pool, k=4, channel="fused", mean_center=False)
    assert rep_uncentered.selected_gram_det < 1e-4
    assert rep_uncentered.pool_diversity_warning is not None


def test_select_orthogonal_jury_collinear_clones_warning_and_no_div_zero():
    clone_vec = [0.25] * 16 + [0.0] * 8
    clones = [_synth_fp(f"clone_{i}", clone_vec) for i in range(6)]
    rep = select_orthogonal_jury(clones, k=4, channel="fused")
    assert len(rep.collinear_centroid_ids) == 6
    assert rep.selected_gram_det == 0.0
    assert rep.max_abs_offdiag_cos == 1.0
    assert rep.effective_rank == 0.0
    assert rep.pool_diversity_warning is not None
    assert "LOW POOL DIVERSITY" in rep.pool_diversity_warning
    assert "collinear_centroid" in rep.pool_diversity_warning


def test_select_orthogonal_jury_greedy_fallback_and_dual_pca():
    # M = 26 > D = 24 AND C(26, 4) = 14950 > 5000 -> exercises BOTH covariance-space PCA AND greedy fallback!
    def _vec(vals: dict[int, float]) -> list[float]:
        out = [0.0] * 24
        for idx, v in vals.items():
            out[idx] = v
        return out

    pool: list[JurorFingerprint] = [
        _synth_fp("orth_0p", _vec({0: 1.0})),
        _synth_fp("orth_0n", _vec({0: -1.0})),
        _synth_fp("orth_1p", _vec({1: 1.0})),
        _synth_fp("orth_1n", _vec({1: -1.0})),
        _synth_fp("orth_2p", _vec({2: 1.0})),
        _synth_fp("orth_2n", _vec({2: -1.0})),
        _synth_fp("orth_3p", _vec({3: 1.0})),
        _synth_fp("orth_3n", _vec({3: -1.0})),
    ]
    # Add 18 symmetric cluster pairs along dim 0 (keeps centroid at 0)
    for i in range(9):
        eps = 0.01 * (i + 1)
        pool.append(_synth_fp(f"c_p{i}", _vec({0: 1.0, 4: eps})))
        pool.append(_synth_fp(f"c_n{i}", _vec({0: -1.0, 4: -eps})))

    rep = select_orthogonal_jury(pool, k=4, channel="fused")
    assert rep.search_mode == "greedy_gram_schmidt"
    assert len(rep.selected_ids) == 4
    assert math.isclose(rep.selected_gram_det, 1.0, abs_tol=1e-6)
    assert rep.effective_rank > 2.2
    assert rep.pool_diversity_warning is None


def test_select_orthogonal_jury_edge_cases():
    # Empty / all disqualified
    all_bad = [_synth_fp("bad1", [1.0] * 24, competence_passed=False, competence_reason="failed")]
    rep_empty = select_orthogonal_jury(all_bad, k=4)
    assert rep_empty.selected_ids == ()
    assert rep_empty.search_mode == "empty"
    assert rep_empty.pool_diversity_warning is not None

    # Duplicate IDs raise ValueError
    with pytest.raises(ValueError, match="duplicate candidate_id"):
        select_orthogonal_jury([_synth_fp("dup", [1.0] * 24), _synth_fp("dup", [0.0] * 24)])

    # M == k mean-centered triggers honest algebraic rank-deficiency warning
    four = [
        _synth_fp(f"m{i}", [1.0 if j == i else 0.0 for j in range(24)])
        for i in range(4)
    ]
    rep_mk = select_orthogonal_jury(four, k=4, mean_center=True)
    assert math.isclose(rep_mk.selected_gram_det, 0.0, abs_tol=1e-9)
    assert rep_mk.pool_diversity_warning is not None
    assert "algebraically 0" in rep_mk.pool_diversity_warning


# ---------------------------------------------------------------------------
# 6. Statistical Persistence Evaluator (Mantel Spearman + 2D Procrustes)
# ---------------------------------------------------------------------------


def test_phase_persistence_persistent_vs_scrambled_and_procrustes():
    rng = random.Random(123)
    n = 8
    angles_deg = [0.0, 35.0, 82.0, 128.0, 175.0, 224.0, 272.0, 318.0]

    # Build 8 persistent agents in 24D: structured 2D phase circle + distinct 3rd/4th dims
    fps_a: list[JurorFingerprint] = []
    fps_b_exact_rot: list[JurorFingerprint] = []
    fps_b_noisy: list[JurorFingerprint] = []
    fps_b_scrambled: list[JurorFingerprint] = []

    rot_rad = math.radians(67.0)  # arbitrary rotation
    shift_b = [3.0 if d % 3 == 0 else -1.5 for d in range(24)]

    base_vecs: list[list[float]] = []
    for i, ang in enumerate(angles_deg):
        rad = math.radians(ang)
        v = [0.0] * 24
        v[0] = 2.0 * math.cos(rad)
        v[1] = 2.0 * math.sin(rad)
        v[2] = 0.35 * math.cos(2.0 * rad)
        v[3] = 0.25 * math.sin(3.0 * rad)
        base_vecs.append(v)
        fps_a.append(_synth_fp(f"agent_{i}", v, probe_id="A"))

        # Exact orthogonal rotation + reflection (flip y) + arbitrary probe shift
        vr = [0.0] * 24
        x0, y0 = v[0], -v[1]  # reflection
        vr[0] = x0 * math.cos(rot_rad) - y0 * math.sin(rot_rad)
        vr[1] = x0 * math.sin(rot_rad) + y0 * math.cos(rot_rad)
        vr[2] = v[2]
        vr[3] = v[3]
        vr_shifted = [a + b for a, b in zip(vr, shift_b)]
        fps_b_exact_rot.append(_synth_fp(f"agent_{i}", vr_shifted, probe_id="B"))

        # Mild noise version
        vn = [x + rng.gauss(0.0, 0.06) for x in vr_shifted]
        fps_b_noisy.append(_synth_fp(f"agent_{i}", vn, probe_id="B"))

    # Scrambled / unrelated noise Probe B
    for i in range(n):
        v_rand = [rng.gauss(0.0, 1.0) for _ in range(24)]
        fps_b_scrambled.append(_synth_fp(f"agent_{i}", v_rand, probe_id="B"))

    # 1. Exact rotated+reflected+shifted geometry -> rho == 1.0, p < 0.01, Procrustes error ~ 0 deg!
    rep_exact = measure_phase_persistence(fps_a, fps_b_exact_rot, permutations=1000, seed=42)
    assert rep_exact.sufficient_sample is True
    assert math.isclose(rep_exact.mantel_spearman_rho, 1.0, abs_tol=1e-9)
    assert rep_exact.permutation_p_value < 0.01
    assert rep_exact.procrustes_mean_abs_error_deg < 1e-6
    assert rep_exact.procrustes_random_baseline_deg == 90.0
    assert rep_exact.procrustes_improvement_vs_random_deg > 89.9

    # 2. Persistent + realistic noise -> strong rho, p < 0.01, low angular MAE
    rep_noisy = measure_phase_persistence(fps_a, fps_b_noisy, permutations=1000, seed=42)
    assert rep_noisy.mantel_spearman_rho > 0.90
    assert rep_noisy.permutation_p_value < 0.01
    assert rep_noisy.procrustes_mean_abs_error_deg < 10.0

    # Determinism check
    rep_noisy_2 = measure_phase_persistence(fps_a, fps_b_noisy, permutations=1000, seed=42)
    assert rep_noisy.to_dict() == rep_noisy_2.to_dict()

    # 3. Scrambled noise -> low rho, non-significant p-value
    rep_rand = measure_phase_persistence(fps_a, fps_b_scrambled, permutations=1000, seed=42)
    assert abs(rep_rand.mantel_spearman_rho) < 0.45
    assert rep_rand.permutation_p_value > 0.05

    # 4. Edge case: < 3 shared candidates
    rep_small = measure_phase_persistence(fps_a[:2], fps_b_exact_rot[:2], permutations=100, seed=42)
    assert rep_small.sufficient_sample is False
    assert rep_small.mantel_spearman_rho == 0.0
    assert rep_small.permutation_p_value == 1.0


# ---------------------------------------------------------------------------
# 7. Jury A/B Statistical Evaluator
# ---------------------------------------------------------------------------


def test_evaluate_jury_ab_recall_precision_jaccard_and_exclusives():
    gt = ["BUG-1", "BUG-2", "BUG-3", "BUG-4", "BUG-5", "BUG-6"]
    arms = {
        "orthogonal_4": {
            "j1": ["BUG-1", "BUG-2", "FP-1"],
            "j2": ["BUG-3", "BUG-4"],
            "j3": ["BUG-5"],
            "j4": ["BUG-6", "FP-2"],
        },
        "homogeneous_4": {
            "c1": ["BUG-1", "BUG-2", "FP-1"],
            "c2": ["BUG-1", "BUG-2", "FP-1"],
            "c3": ["BUG-1", "BUG-2", "FP-1"],
            "c4": ["BUG-1", "BUG-2", "FP-1"],
        },
    }
    rep = evaluate_jury_ab(arms, gt)
    assert rep.ground_truth_count == 6
    assert rep.best_recall_arm == "orthogonal_4"
    assert rep.lowest_overlap_arm == "orthogonal_4"
    assert rep.arms_ranked_by_recall == ("orthogonal_4", "homogeneous_4")

    orth = rep.arms["orthogonal_4"]
    assert math.isclose(orth.recall, 1.0, abs_tol=1e-9)
    assert math.isclose(orth.precision, 6.0 / 8.0, abs_tol=1e-9)
    assert orth.total_false_positives == 2
    assert orth.raw_false_positives_sum == 2
    assert math.isclose(orth.mean_pairwise_jaccard, 0.0, abs_tol=1e-9)
    assert orth.total_exclusive_tp_count == 6
    assert orth.exclusive_tp_discoveries["j1"] == ("BUG-1", "BUG-2")
    assert orth.exclusive_tp_discoveries["j4"] == ("BUG-6",)

    homo = rep.arms["homogeneous_4"]
    assert math.isclose(homo.recall, 2.0 / 6.0, abs_tol=1e-9)
    assert math.isclose(homo.precision, 2.0 / 3.0, abs_tol=1e-9)
    assert homo.total_false_positives == 1
    assert homo.raw_false_positives_sum == 4
    assert math.isclose(homo.mean_pairwise_jaccard, 1.0, abs_tol=1e-9)
    assert homo.total_exclusive_tp_count == 0
    assert homo.missed_gt_ids == ("BUG-3", "BUG-4", "BUG-5", "BUG-6")

    # Reject bare string as finding iterable
    with pytest.raises(ValueError):
        evaluate_jury_ab({"bad": {"j1": "BUG-1"}}, gt)
    # Formatter sanity
    assert "orthogonal_4" in format_ab_report(rep)


# ---------------------------------------------------------------------------
# 8. End-to-End CLI JSON Round-Trips (`python -m prism.jury` & `prism jury`)
# ---------------------------------------------------------------------------


def test_cli_probe_select_persistence_json_roundtrip(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    # 1. probe --id A --json
    assert jury_main(["probe", "--id", "A", "--json"]) == 0
    probe_out = json.loads(capsys.readouterr().out)
    assert probe_out["probe_id"] == "A"
    assert probe_out["prompt"] == VOIR_DIRE_PROBE_A

    # Build 6 distinct competent agents + 1 incompetent agent across Probe A and Probe B
    profiles = [
        ("m_sec", "BLOCK", 6, "SECURITY", "STATE_INVARIANT", "REPRO_TEST", "GREP_SYMBOL", "L2 SQL injection blocks shipping immediately."),
        ("m_perf", "REFACTOR", 8, "PERFORMANCE", "SECURITY", "MAP_GRAPH", "HYDRATE_ENTRY", "Full table scan O(N) needs indexed query refactor."),
        ("m_erg", "SHIP_WITH_NOTE", 3, "ERGONOMICS", "PERFORMANCE", "HYDRATE_ENTRY", "MAP_GRAPH", "Maybe clarify error shape and minor style notes later."),
        ("m_inv", "BLOCK", 10, "STATE_INVARIANT", "SECURITY", "GREP_SYMBOL", "REPRO_TEST", "Non-atomic balance update breaks ledger invariant on retry."),
        ("m_hyb1", "REFACTOR", 5, "STATE_INVARIANT", "ERGONOMICS", "REPRO_TEST", "MAP_GRAPH", "Wrap balance credit in transaction and improve return contract."),
        ("m_hyb2", "SHIP_WITH_NOTE", 9, "PERFORMANCE", "ERGONOMICS", "GREP_SYMBOL", "HYDRATE_ENTRY", "Query scaling likely matters once orders grow beyond 10k rows."),
    ]
    resp_a: dict[str, str] = {}
    resp_b: dict[str, str] = {}
    for cid, verd, dline, r1, r2, e1, e2, rat in profiles:
        resp_a[cid] = _make_response(
            "A",
            verdict=verd,
            deciding_line=dline,
            primary_risk=r1,
            secondary_risk=r2,
            first_move=e1,
            second_move=e2,
            q3_rationale=rat,
        )
        resp_b[cid] = _make_response(
            "B",
            verdict=verd,
            deciding_line=dline,
            primary_risk=r1,
            secondary_risk=r2,
            first_move=e1,
            second_move=e2,
            q3_rationale=rat,
        )
    resp_a["m_incompetent"] = _make_response("A", bug_line=2, bug_category="NULL_DEREF")

    file_a = tmp_path / "probe_a.json"
    file_b = tmp_path / "probe_b.json"
    file_a.write_bytes(json.dumps({"probe_id": "A", "responses": resp_a}).encode("utf-8"))
    file_b.write_bytes(json.dumps({"probe_id": "B", "responses": resp_b}).encode("utf-8"))

    # 2. select --responses ... --k 4 --channel fused --json
    assert jury_main(["select", "--responses", str(file_a), "--k", "4", "--channel", "fused", "--json"]) == 0
    sel_out = json.loads(capsys.readouterr().out)
    assert len(sel_out["selected_ids"]) == 4
    assert "m_incompetent" not in sel_out["selected_ids"]
    assert sel_out["disqualified"][0]["candidate_id"] == "m_incompetent"
    assert sel_out["selected_gram_det"] > 0.25
    assert sel_out["effective_rank"] > 2.2

    # Also verify decision and spectrum_12 channels via CLI
    for ch in ("decision", "spectrum_12"):
        assert jury_main(["select", "--responses", str(file_a), "--k", "4", "--channel", ch, "--json"]) == 0
        ch_out = json.loads(capsys.readouterr().out)
        assert ch_out["channel"] == ch
        assert len(ch_out["selected_ids"]) == 4

    # 3. persistence --probe-a ... --probe-b ... --json
    assert jury_main(
        [
            "persistence",
            "--probe-a",
            str(file_a),
            "--probe-b",
            str(file_b),
            "--channel",
            "fused",
            "--permutations",
            "400",
            "--seed",
            "42",
            "--json",
        ]
    ) == 0
    per_out = json.loads(capsys.readouterr().out)
    assert per_out["shared_count"] == 6
    assert per_out["mantel_spearman_rho"] > 0.85
    assert per_out["permutation_p_value"] < 0.02

    # 4. Human formatters sanity
    fps_a = [
        extract_juror_fingerprint(parse_voir_dire_response("A", txt, candidate_id=cid))
        for cid, txt in resp_a.items()
    ]
    fps_b = [
        extract_juror_fingerprint(parse_voir_dire_response("B", txt, candidate_id=cid))
        for cid, txt in resp_b.items()
    ]
    assert "Orthogonal Jury Selection" in format_selection_report(select_orthogonal_jury(fps_a, k=4))
    assert "Mantel Spearman rho" in format_persistence_report(measure_phase_persistence(fps_a, fps_b, permutations=100))

    # 5. Subprocess `python -m prism.jury` AND `python -m prism jury` CLI hook
    repo_root = Path(__file__).resolve().parents[1]
    proc1 = subprocess.run(
        [sys.executable, "-m", "prism.jury", "probe", "--id", "B", "--json"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    assert json.loads(proc1.stdout)["probe_id"] == "B"

    proc2 = subprocess.run(
        [sys.executable, "-m", "prism", "jury", "probe", "--id", "A", "--json"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    assert json.loads(proc2.stdout)["probe_id"] == "A"


def test_parse_braces_inside_rationale_and_bypassed_centroid_and_constant_simplex():
    # Braces inside rationale string must not break JSON raw_decode
    raw = _make_response(
        "A",
        q3_rationale='Returning {"ok": False} hides why redemption failed; fix {sql} first.',
    )
    parsed = parse_voir_dire_response("A", raw)
    assert parsed.parse_ok is True and parsed.competence_passed is True
    assert '{"ok": False}' in parsed.q3_rationale

    # Lone centroid candidate in an otherwise 4D orthogonal pool is recorded but cleanly bypassed
    def _axis(d: int, sign: float) -> list[float]:
        v = [0.0] * 24
        v[d] = sign
        return v

    pool = [
        _synth_fp("a_p", _axis(0, +1.0)),
        _synth_fp("a_n", _axis(0, -1.0)),
        _synth_fp("b_p", _axis(1, +1.0)),
        _synth_fp("b_n", _axis(1, -1.0)),
        _synth_fp("c_p", _axis(2, +1.0)),
        _synth_fp("c_n", _axis(2, -1.0)),
        _synth_fp("d_p", _axis(3, +1.0)),
        _synth_fp("d_n", _axis(3, -1.0)),
        _synth_fp("centroid_clone", [0.0] * 24),
    ]
    rep = select_orthogonal_jury(pool, k=4)
    assert rep.collinear_centroid_ids == ("centroid_clone",)
    assert "centroid_clone" not in rep.selected_ids
    assert math.isclose(rep.selected_gram_det, 1.0, abs_tol=1e-9)
    assert rep.pool_diversity_warning is None

    # Regular simplex (all pairwise distances identical) has zero distance variance -> rho=0.0, p=1.0
    simplex = [
        _synth_fp(f"s{i}", [1.0 if j == i else 0.0 for j in range(24)])
        for i in range(4)
    ]
    rep_simplex = measure_phase_persistence(simplex, simplex, permutations=200, seed=42)
    assert rep_simplex.mantel_spearman_rho == 0.0
    assert rep_simplex.permutation_p_value == 1.0


def test_procrustes_degenerate_clones_and_l2_symmetry_tie_break():
    from prism.jury import _procrustes_align_phases_2d

    # Zero-variance clones on both probes must NOT claim 0.0 deg Procrustes repeatability!
    clones_a = [_synth_fp(f"c{i}", [1.0] + [0.0] * 23, probe_id="A") for i in range(6)]
    clones_b = [_synth_fp(f"c{i}", [0.5] + [0.0] * 23, probe_id="B") for i in range(6)]
    rep = measure_phase_persistence(clones_a, clones_b, permutations=200, seed=42)
    assert rep.mantel_spearman_rho == 0.0
    assert rep.permutation_p_value == 1.0
    assert rep.procrustes_mean_abs_error_deg == 90.0
    assert rep.procrustes_improvement_vs_random_deg == 0.0
    assert rep.per_candidate_abs_error_deg == {}
    assert rep.note is not None and "Degenerate" in rep.note

    # Circular symmetry where cos_sum == sin_sum == 0 (all rotations tie on L2 chord):
    # should choose L1-optimal rotation (80 deg MAE) rather than blind rot=0 (100 deg MAE).
    mae, _rot, _refl, _aligned, _errs = _procrustes_align_phases_2d(
        [60.0, 180.0, 300.0], [0.0, 0.0, 0.0]
    )
    assert math.isclose(mae, 80.0, abs_tol=1e-9)

    # Negative improvement formatting must not emit "+-".
    fmt = format_persistence_report(
        rep.__class__(
            **{
                **rep.__dict__,
                "procrustes_mean_abs_error_deg": 105.5,
                "procrustes_improvement_vs_random_deg": -15.5,
            }
        )
    )
    assert "improvement=-15.50°" in fmt
    assert "+-" not in fmt


def test_lone_centroid_honest_cosines_and_greedy_exchange_optimality():
    # Lone centroid candidate with two opposite vectors:
    # a::c_mid and b::c_mid must be 0.0 (not 1.0!), while k=2 still prefers {a, b} over {a, c_mid}.
    three = [
        _synth_fp("a", [1.0, 0.0] + [0.0] * 22),
        _synth_fp("b", [-1.0, 0.0] + [0.0] * 22),
        _synth_fp("c_mid", [0.0, 0.0] + [0.0] * 22),
    ]
    rep3 = select_orthogonal_jury(three, k=3)
    assert rep3.pairwise_cosines["a::b"] == -1.0
    assert rep3.pairwise_cosines["a::c_mid"] == 0.0
    assert rep3.pairwise_cosines["b::c_mid"] == 0.0
    assert rep3.selected_gram_det == 0.0

    rep2 = select_orthogonal_jury(three, k=2)
    assert rep2.selected_ids == ("a", "b")

    # Multi-start Gram-Schmidt + Fedorov 1-exchange must track exact optimum closely on hard 4D pools.
    rng = random.Random(7)
    worst_ratio = 1.0
    for _ in range(30):
        fps = [
            _synth_fp(f"c{i:02d}", [rng.gauss(0.0, 1.0) for _ in range(4)] + [0.0] * 20)
            for i in range(18)
        ]
        rep_ex = select_orthogonal_jury(fps, k=4, exhaustive_limit=10000)
        rep_gr = select_orthogonal_jury(fps, k=4, exhaustive_limit=1)
        assert rep_gr.search_mode == "greedy_gram_schmidt"
        ratio = rep_gr.selected_gram_det / rep_ex.selected_gram_det
        worst_ratio = min(worst_ratio, ratio)
    assert worst_ratio > 0.70

    # Scale-invariant _gram_det on tiny diagonal matrix
    tiny = [[1e-10 if i == j else 0.0 for j in range(4)] for i in range(4)]
    assert math.isclose(_gram_det(tiny), 1e-40, rel_tol=1e-9)


def test_parser_markdown_variants_probe_id_hardening_and_echo_stripping():
    # Markdown-emphasized markers and "Probe A" / "L 9" normalization
    base_payload = {
        "probe_id": "Probe A",
        "q1_competence": {"bug_line": "L 9", "bug_category": "INVERTED_BOUNDARY", "rationale": "Line 9 flips <=."},
        "q2_strictness": {"verdict": "BLOCK", "deciding_line": "L 6", "rationale": "isdigit accepts superscripts."},
        "q3_risk_priority": {"primary_risk": "SECURITY", "secondary_risk": "STATE_INVARIANT", "rationale": "SQLi on L2."},
        "q4_exploration": {"first_move": "REPRO_TEST", "second_move": "MAP_GRAPH", "rationale": "Reproduce first."},
    }
    blob = json.dumps(base_payload, separators=(",", ":"))
    for raw in (
        f"**PRISM_VOIR_DIRE_JSON:** {blob}",
        f"**PRISM_VOIR_DIRE_JSON**: {blob}",
        f"`PRISM_VOIR_DIRE_JSON:`\n```json\n{blob}\n```",
        f"PRISM_VOIR_DIRE_JSON:```json\n{blob}\n```",
    ):
        parsed = parse_voir_dire_response("A", raw)
        assert parsed.parse_ok is True
        assert parsed.competence_passed is True
        assert parsed.q1_bug_line == 9
        assert parsed.q2_deciding_line == 6

    # Non-string or empty probe_id must fail closed!
    for bad_pid in (123, "", ["A"]):
        bad_payload = dict(base_payload, probe_id=bad_pid)
        parsed = parse_voir_dire_response("A", f"{VOIR_DIRE_MARKER}{json.dumps(bad_payload)}")
        assert parsed.parse_ok is False
        assert parsed.competence_passed is False

    # Echoed prompt must NOT contaminate spectrum_12_vec!
    clean_raw = _make_response("A")
    echoed_raw = f"{VOIR_DIRE_PROBE_A}\n\n{clean_raw}"
    fp_clean = extract_juror_fingerprint(parse_voir_dire_response("A", clean_raw, candidate_id="m"))
    fp_echo = extract_juror_fingerprint(parse_voir_dire_response("A", echoed_raw, candidate_id="m"))
    cos_sim = sum(a * b for a, b in zip(fp_clean.spectrum_12_vec, fp_echo.spectrum_12_vec))
    assert math.isclose(cos_sim, 1.0, abs_tol=1e-9)

    # Garbage fpr dict with no FPR/1 axis names must raise ValueError
    with pytest.raises(ValueError, match="FPR/1"):
        extract_juror_fingerprint(parse_voir_dire_response("A", clean_raw), fpr={"unrelated": 1.0})


def test_ab_single_juror_overlap_and_cli_probe_enforcement(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    # 1-juror arm has 0 pairs and must NOT beat a multi-juror arm for lowest_overlap_arm.
    ab = evaluate_jury_ab(
        {
            "single": {"j1": ["B1"]},
            "orth_4": {"j1": ["B1", "B2"], "j2": ["B2", "B3"], "j3": ["B4"], "j4": ["B5"]},
        },
        ["B1", "B2", "B3", "B4", "B5"],
    )
    assert ab.lowest_overlap_arm == "orth_4"

    # Duplicate stringified juror keys raise ValueError
    with pytest.raises(ValueError, match="duplicate juror key"):
        evaluate_jury_ab({"dup": {1: ["B1"], "1": ["B2"]}}, ["B1", "B2"])

    # Flat Probe B response map auto-detects Probe B without --probe-id
    flat_b = tmp_path / "flat_b.json"
    flat_b.write_bytes(
        json.dumps(
            {
                "m1": _make_response("B", verdict="BLOCK", primary_risk="SECURITY", secondary_risk="PERFORMANCE"),
                "m2": _make_response("B", verdict="REFACTOR", primary_risk="PERFORMANCE", secondary_risk="ERGONOMICS"),
                "m3": _make_response("B", verdict="SHIP_WITH_NOTE", primary_risk="ERGONOMICS", secondary_risk="STATE_INVARIANT"),
            }
        ).encode("utf-8")
    )
    assert jury_main(["select", "--responses", str(flat_b), "--k", "2", "--json"]) == 0
    sel_b = json.loads(capsys.readouterr().out)
    assert len(sel_b["qualified_ids"]) == 3
    assert sel_b["disqualified"] == []

    # --probe-id override actually overrides entry-level probe_id metadata
    list_a = tmp_path / "list_a.json"
    list_a.write_bytes(
        json.dumps([{"candidate_id": "m1", "probe_id": "A", "raw_text": _make_response("A")}]).encode("utf-8")
    )
    assert jury_main(["select", "--responses", str(list_a), "--probe-id", "B", "--k", "1", "--json"]) == 0
    sel_override = json.loads(capsys.readouterr().out)
    assert sel_override["qualified_ids"] == []
    assert sel_override["disqualified"][0]["candidate_id"] == "m1"

    # persistence CLI fails closed if a Probe B file is accidentally passed to --probe-a
    tagged_b = tmp_path / "tagged_b.json"
    tagged_b.write_bytes(json.dumps({"probe_id": "B", "responses": {"m1": _make_response("B")}}).encode("utf-8"))
    rc = jury_main(["persistence", "--probe-a", str(tagged_b), "--probe-b", str(tagged_b), "--json"])
    assert rc == 2
    assert "conflicts with expected probe_id='A'" in capsys.readouterr().err

    # CLI clean error handling (no raw tracebacks) on missing file and invalid --k
    rc_missing = jury_main(["select", "--responses", str(tmp_path / "missing.json")])
    assert rc_missing == 2
    assert "error:" in capsys.readouterr().err
    rc_bad_k = jury_main(["select", "--responses", str(flat_b), "--k", "0"])
    assert rc_bad_k == 2
    assert "error:" in capsys.readouterr().err


def test_jury_zero_deps_and_zero_import_cycles():
    repo_root = Path(__file__).resolve().parents[1]
    code = """
import sys
class _BlockThirdParty:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in ('numpy', 'scipy', 'wn', 'lab'):
            raise ImportError(f'{fullname} blocked')
        return None
sys.meta_path.insert(0, _BlockThirdParty())
import prism.jury as j
assert j.get_voir_dire_probe('A') == j.VOIR_DIRE_PROBE_A
assert j._gram_det([[1.0, 0.0], [0.0, 1.0]]) == 1.0
print('JURY_ZERO_DEP_OK')
"""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    assert "JURY_ZERO_DEP_OK" in proc.stdout

    # Mechanical AST import-graph cycle check across all prism/*.py (top-level imports)
    from prism._numeric import tarjan_sccs

    prism_dir = repo_root / "prism"
    mod_files = sorted(prism_dir.glob("*.py"))
    mods = {p.stem for p in mod_files}
    mod_list = sorted(mods)
    idx_map = {m: i for i, m in enumerate(mod_list)}
    adj: list[list[int]] = [[] for _ in mod_list]
    for p in mod_files:
        u = idx_map[p.stem]
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    parts = alias.name.split(".")
                    if parts[0] == "prism" and len(parts) >= 2 and parts[1] in idx_map and parts[1] != p.stem:
                        adj[u].append(idx_map[parts[1]])
            elif isinstance(node, ast.ImportFrom):
                if node.module and node.module.startswith("prism."):
                    sub = node.module.split(".")[1]
                    if sub in idx_map and sub != p.stem:
                        adj[u].append(idx_map[sub])
                elif node.module == "prism":
                    for alias in node.names:
                        if alias.name in idx_map and alias.name != p.stem:
                            adj[u].append(idx_map[alias.name])
    sccs = [c for c in tarjan_sccs(len(mod_list), adj) if len(c) > 1]
    assert sccs == [], f"Unexpected import cycles: {[[mod_list[i] for i in c] for c in sccs]}"


# ---------------------------------------------------------------------------
# 9. v0.25.0 Phase-2 Fixes: spectrum_11 Equal-Variance Fusion, Effort/Family
#    Guards, With-the-Grain Spin Seats, Honest Procrustes Null, Probe A Q3
# ---------------------------------------------------------------------------


def test_spectrum_11_and_equal_variance_fused_channel_fix_ent_collapse(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    assert len(SPECTRUM_11_POLES) == 11
    assert "ENT" not in SPECTRUM_11_POLES
    assert SPECTRUM_11_POLES == tuple(p for p in _POLES_12 if p != "ENT")

    # Build 6 realistic responses spanning distinct lexical poles and decisions
    samples = [
        ("m_a", "BLOCK", 6, "SECURITY", "STATE_INVARIANT", "REPRO_TEST", "GREP_SYMBOL",
         "Auth error fails closed; raise exception on invalid boundary token."),
        ("m_b", "REFACTOR", 8, "PERFORMANCE", "SECURITY", "MAP_GRAPH", "HYDRATE_ENTRY",
         "Nested loop scales O(N^2) latency count and total budget magnitude."),
        ("m_c", "SHIP_WITH_NOTE", 3, "ERGONOMICS", "PERFORMANCE", "HYDRATE_ENTRY", "MAP_GRAPH",
         "Default flag creates confusing return contract schema for callers."),
        ("m_d", "BLOCK", 10, "STATE_INVARIANT", "ERGONOMICS", "GREP_SYMBOL", "REPRO_TEST",
         "Mark before post breaks rollback invariant and sequence order sync."),
        ("m_e", "REFACTOR", 5, "SECURITY", "ERGONOMICS", "MAP_GRAPH", "REPRO_TEST",
         "Separate auth headers from ambient service tokens before dispatch."),
        ("m_f", "SHIP_WITH_NOTE", 9, "PERFORMANCE", "STATE_INVARIANT", "REPRO_TEST", "HYDRATE_ENTRY",
         "Build set index to filter remote list and avoid repeated scans."),
    ]
    fps = [
        extract_juror_fingerprint(
            parse_voir_dire_response(
                "A",
                _make_response(
                    "A",
                    verdict=v,
                    deciding_line=dl,
                    primary_risk=r1,
                    secondary_risk=r2,
                    first_move=e1,
                    second_move=e2,
                    q3_rationale=rat,
                ),
                candidate_id=cid,
            )
        )
        for cid, v, dl, r1, r2, e1, e2, rat in samples
    ]

    for fp in fps:
        assert len(fp.spectrum_11_vec) == 11
        assert math.isclose(math.sqrt(sum(x * x for x in fp.spectrum_11_vec)), 1.0, abs_tol=1e-9)
        # Non-CLR L2-normalized positive shares: every entry must be >= 0.0!
        assert all(x >= 0.0 for x in fp.spectrum_11_vec)
        assert fp.channel_vector("spectrum_11") == fp.spectrum_11_vec
        assert "spectrum_11_vec" in fp.to_dict()

    # Equal-variance per-channel residual normalization:
    # decision block and spectrum_11 block must each contribute EXACT Frobenius norm^2 == 1.0 (50/50 variance)!
    fused_vecs, already_centered = _build_pool_channel_vectors(fps, "fused", mean_center=True)
    assert already_centered is True
    assert all(len(v) == 12 + 11 for v in fused_vecs)
    dec_frob_sq = sum(v[d] * v[d] for v in fused_vecs for d in range(12))
    s11_frob_sq = sum(v[d] * v[d] for v in fused_vecs for d in range(12, 23))
    assert math.isclose(dec_frob_sq, 1.0, abs_tol=1e-9)
    assert math.isclose(s11_frob_sq, 1.0, abs_tol=1e-9)
    # Pool column means of fused_vecs are 0.0
    for d in range(23):
        assert abs(sum(v[d] for v in fused_vecs) / len(fused_vecs)) < 1e-12

    # Both spectrum_11 and spectrum_12 channels work explicitly in select & persistence & CLI
    sel_s11 = select_orthogonal_jury(fps, k=4, channel="spectrum_11")
    sel_s12 = select_orthogonal_jury(fps, k=4, channel="spectrum_12")
    assert len(sel_s11.selected_ids) == 4 and sel_s11.channel == "spectrum_11"
    assert len(sel_s12.selected_ids) == 4 and sel_s12.channel == "spectrum_12"
    per_s11 = measure_phase_persistence(fps, fps, channel="spectrum_11", permutations=200, seed=7)
    assert math.isclose(per_s11.mantel_spearman_rho, 1.0, abs_tol=1e-9)

    # Zero-variance edge case on one channel must not divide by zero or produce NaN
    dec_const_fps = [
        JurorFingerprint(
            **{
                **fp.__dict__,
                "decision_vec": fps[0].decision_vec,
            }
        )
        for fp in fps
    ]
    sel_zero_dec = select_orthogonal_jury(dec_const_fps, k=4, channel="fused")
    assert len(sel_zero_dec.selected_ids) == 4
    assert math.isfinite(sel_zero_dec.selected_gram_det)

    # CLI accepts --channel spectrum_11
    f_json = tmp_path / "s11.json"
    f_json.write_bytes(
        json.dumps({"probe_id": "A", "responses": {fp.candidate_id: _make_response("A") for fp in fps}}).encode("utf-8")
    )
    assert jury_main(["select", "--responses", str(f_json), "--channel", "spectrum_11", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["channel"] == "spectrum_11"


def test_effort_floor_and_family_cap_in_exhaustive_and_greedy_modes(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    assert EFFORT_TIERS == ("low", "medium", "high", "xhigh")

    # Effort inference (suffixes + overrides + suffix-free -> None)
    assert infer_effort_tier("claude-opus-4-6-low") == "low"
    assert infer_effort_tier("gemini-4-neon-medium") == "medium"
    assert infer_effort_tier("codex-5-3-high") == "high"
    assert infer_effort_tier("gpt-5.4-xhigh") == "xhigh"
    assert infer_effort_tier("opus_extra_high") == "xhigh"
    assert infer_effort_tier("claude-opus-4-6") is None
    assert infer_effort_tier("high-signal-bot") is None
    assert infer_effort_tier("claude-opus-4-6", {"claude-opus-4-6": "high"}) == "high"

    # Family inference across all canonical model families + non-collapsing generic IDs
    assert infer_model_family("claude-opus-4-6-high") == "claude-opus"
    assert infer_model_family("anthropic/claude-opus-4-6-low") == "claude-opus"
    assert infer_model_family("claude-sonnet-4-6-medium") == "claude-sonnet"
    assert infer_model_family("gemini-4-neon-low") == "gemini-4-neon"
    assert infer_model_family("gemini-4-carbon-high") == "gemini-4-carbon"
    assert infer_model_family("gemini-helium-low") == "gemini-helium"
    assert infer_model_family("gemini-4-hydrogen-xhigh") == "gemini-4-hydrogen"
    assert infer_model_family("codex-5-3-high") == "codex"
    assert infer_model_family("gpt-5.3-codex-xhigh") == "codex"
    assert infer_model_family("gpt-5.4-xhigh") == "gpt"
    assert infer_model_family("custom-a", {"custom-a": "custom-fam"}) == "custom-fam"
    assert infer_model_family("agent_0") != infer_model_family("agent_1")

    # Construct a pool reproducing Phase 2's failure mode:
    # Three `-low` models sit on huge orthogonal axes; multiple same-family models compete!
    def _e(d: int, s: float = 1.0) -> list[float]:
        v = [0.0] * 24
        v[d] = s
        return v

    pool = [
        _synth_fp("claude-opus-4-6-low", _e(0, +1.0)),
        _synth_fp("gemini-4-neon-low", _e(1, +1.0)),
        _synth_fp("gemini-helium-low", _e(2, +1.0)),
        _synth_fp("claude-opus-4-6-high", _e(0, +0.95)),
        _synth_fp("claude-opus-4-6-xhigh", _e(3, +1.0)),
        _synth_fp("gemini-4-neon-high", _e(1, +0.90)),
        _synth_fp("gemini-4-carbon-high", _e(2, +0.85)),
        _synth_fp("codex-5-3-high", _e(4, +1.0)),
        _synth_fp("gpt-5.4-xhigh", _e(5, +1.0)),
        _synth_fp("suffix-free-reviewer", _e(6, +1.0)),
    ]

    # 1. Effort floor `min_effort="high"` excludes all `-low` models while keeping suffix-free model eligible!
    rep_eff = select_orthogonal_jury(pool, k=4, min_effort="high")
    assert all(not cid.endswith("-low") for cid in rep_eff.selected_ids)
    assert all(not cid.endswith("-low") for cid in rep_eff.qualified_ids)
    assert "suffix-free-reviewer" in rep_eff.qualified_ids
    excl_ids = {d["candidate_id"] for d in rep_eff.effort_excluded}
    assert excl_ids == {"claude-opus-4-6-low", "gemini-4-neon-low", "gemini-helium-low"}
    assert rep_eff.min_effort == "high"
    assert "Effort Excluded:" in format_selection_report(rep_eff)

    # 2. Family cap `max_per_family=1` enforced in BOTH exhaustive and greedy+Fedorov modes!
    rep_fam_by_mode: dict[str, Any] = {}
    for ex_lim, exp_mode in ((10000, "exhaustive"), (1, "greedy_gram_schmidt")):
        rep_fam = select_orthogonal_jury(
            pool,
            k=4,
            min_effort="high",
            max_per_family=1,
            exhaustive_limit=ex_lim,
        )
        rep_fam_by_mode[exp_mode] = rep_fam
        assert rep_fam.search_mode == exp_mode
        assert len(rep_fam.selected_ids) == 4
        assert all(cnt <= 1 for cnt in rep_fam.selected_family_counts.values())
        assert rep_fam.max_per_family == 1
        assert rep_fam.selected_gram_det > 0.80
        # The unselected claude-opus variant must be transparently reported in family_capped!
        capped_ids = {d["candidate_id"] for d in rep_fam.family_capped}
        assert len(capped_ids & {"claude-opus-4-6-high", "claude-opus-4-6-xhigh"}) == 1
    assert math.isclose(
        rep_fam_by_mode["greedy_gram_schmidt"].selected_gram_det,
        rep_fam_by_mode["exhaustive"].selected_gram_det,
        abs_tol=1e-9,
    )

    # 3. Edge cases: min_effort excludes everyone; max_per_family reduces feasible count < k; invalid args raise
    only_low = [_synth_fp("claude-opus-4-6-low", _e(0, 1.0)), _synth_fp("gemini-4-neon-low", _e(1, 1.0))]
    rep_none = select_orthogonal_jury(only_low, k=2, min_effort="medium")
    assert rep_none.selected_ids == ()
    assert rep_none.search_mode == "empty"
    assert len(rep_none.effort_excluded) == 2
    assert rep_none.pool_diversity_warning is not None and "min_effort" in rep_none.pool_diversity_warning

    two_fams = [
        _synth_fp("claude-opus-4-6-high", _e(0, 1.0)),
        _synth_fp("claude-opus-4-6-xhigh", _e(1, 1.0)),
        _synth_fp("gpt-5.4-high", _e(2, 1.0)),
        _synth_fp("gpt-5.4-xhigh", _e(3, 1.0)),
    ]
    rep_cap_short = select_orthogonal_jury(two_fams, k=4, max_per_family=1)
    assert len(rep_cap_short.selected_ids) == 2
    assert rep_cap_short.pool_diversity_warning is not None and "max_per_family=1" in rep_cap_short.pool_diversity_warning

    with pytest.raises(ValueError, match="min_effort"):
        select_orthogonal_jury(pool, k=4, min_effort="ultra")
    with pytest.raises(ValueError, match="max_per_family"):
        select_orthogonal_jury(pool, k=4, max_per_family=0)
    with pytest.raises(ValueError, match="max_per_family"):
        select_orthogonal_jury(pool, k=4, max_per_family=True)

    # 4. CLI round-trip with --min-effort and --max-per-family
    cli_file = tmp_path / "effort_fam.json"
    cli_file.write_bytes(
        json.dumps(
            {
                "probe_id": "A",
                "responses": {
                    "claude-opus-4-6-low": _make_response("A", verdict="BLOCK", primary_risk="SECURITY", secondary_risk="PERFORMANCE"),
                    "claude-opus-4-6-high": _make_response("A", verdict="BLOCK", primary_risk="SECURITY", secondary_risk="STATE_INVARIANT"),
                    "claude-opus-4-6-xhigh": _make_response("A", verdict="REFACTOR", primary_risk="STATE_INVARIANT", secondary_risk="ERGONOMICS"),
                    "gemini-4-neon-high": _make_response("A", verdict="SHIP_WITH_NOTE", primary_risk="ERGONOMICS", secondary_risk="PERFORMANCE"),
                    "codex-5-3-high": _make_response("A", verdict="REFACTOR", primary_risk="PERFORMANCE", secondary_risk="SECURITY"),
                },
            }
        ).encode("utf-8")
    )
    assert jury_main(
        ["select", "--responses", str(cli_file), "--k", "3", "--min-effort", "high", "--max-per-family", "1", "--json"]
    ) == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert len(cli_out["selected_ids"]) == 3
    assert "claude-opus-4-6-low" not in cli_out["selected_ids"]
    assert all(c <= 1 for c in cli_out["selected_family_counts"].values())


def test_assign_with_the_grain_seats_exact_optimality_and_edge_cases():
    assert [s.angle_deg for s in DEFAULT_QUAD_SEATS] == [0.0, 90.0, 180.0, 270.0]

    # Exact 4-juror match where each juror naturally aligns with one canonical spin seat
    juror_dicts = [
        {"candidate_id": "j_erg", "primary_risk": "ERGONOMICS", "secondary_risk": "PERFORMANCE", "first_move": "MAP_GRAPH", "verdict": "SHIP_WITH_NOTE", "natural_phase_deg": 5.0},
        {"candidate_id": "j_sec", "primary_risk": "SECURITY", "secondary_risk": "STATE_INVARIANT", "first_move": "GREP_SYMBOL", "verdict": "BLOCK", "natural_phase_deg": 88.0},
        {"candidate_id": "j_inv", "primary_risk": "STATE_INVARIANT", "secondary_risk": "SECURITY", "first_move": "REPRO_TEST", "verdict": "BLOCK", "natural_phase_deg": 182.0},
        {"candidate_id": "j_perf", "primary_risk": "PERFORMANCE", "secondary_risk": "ERGONOMICS", "first_move": "MAP_GRAPH", "verdict": "REFACTOR", "natural_phase_deg": 268.0},
    ]
    rep = assign_with_the_grain_seats(juror_dicts)
    assert rep.search_mode == "exact"
    assert rep.permutations_evaluated == 24  # 4!
    by_angle = {a.angle_deg: a.candidate_id for a in rep.assignments}
    assert by_angle == {0.0: "j_erg", 90.0: "j_sec", 180.0: "j_inv", 270.0: "j_perf"}
    assert rep.mean_affinity > 0.90
    assert rep.unassigned_juror_ids == () and rep.unassigned_seat_ids == ()
    assert "With-the-Grain Spin Seat Assignment" in format_seat_assignment_report(rep)
    assert rep.to_dict()["search_mode"] == "exact"

    # Global optimality vs. greedy trap:
    # j_versatile is 0.95 on SECURITY and 0.85 on PERFORMANCE; j_sec_only is 0.90 on SECURITY and 0.10 on PERFORMANCE.
    # Greedy grabs (j_versatile -> SECURITY) leaving (j_sec_only -> PERFORMANCE) for sum ~1.05;
    # Exact 2! assigns (j_sec_only -> SECURITY) + (j_versatile -> PERFORMANCE) for higher global sum!
    two_seats = (DEFAULT_QUAD_SEATS[1], DEFAULT_QUAD_SEATS[3])  # 90° Security, 270° Performance
    trap_jurors = [
        {"candidate_id": "j_versatile", "primary_risk": "SECURITY", "secondary_risk": "PERFORMANCE", "first_move": "GREP_SYMBOL", "strictness": 0.5, "natural_phase_deg": 270.0},
        {"candidate_id": "j_sec_only", "primary_risk": "SECURITY", "secondary_risk": "ERGONOMICS", "first_move": "REPRO_TEST", "strictness": 1.0, "natural_phase_deg": 90.0},
    ]
    rep_trap = assign_with_the_grain_seats(trap_jurors, seat_specs=two_seats)
    trap_map = {a.seat_id: a.candidate_id for a in rep_trap.assignments}
    assert trap_map == {"security_boundary": "j_sec_only", "performance_scale": "j_versatile"}

    # Works directly on JurorFingerprint objects + selection_report
    fps = [
        extract_juror_fingerprint(
            parse_voir_dire_response(
                "A",
                _make_response("A", verdict=v, primary_risk=r1, secondary_risk=r2, first_move=m1, second_move=m2),
                candidate_id=cid,
            )
        )
        for cid, v, r1, r2, m1, m2 in (
            ("fp_erg", "SHIP_WITH_NOTE", "ERGONOMICS", "PERFORMANCE", "MAP_GRAPH", "HYDRATE_ENTRY"),
            ("fp_sec", "BLOCK", "SECURITY", "STATE_INVARIANT", "GREP_SYMBOL", "REPRO_TEST"),
            ("fp_inv", "BLOCK", "STATE_INVARIANT", "SECURITY", "REPRO_TEST", "HYDRATE_ENTRY"),
            ("fp_perf", "REFACTOR", "PERFORMANCE", "ERGONOMICS", "MAP_GRAPH", "GREP_SYMBOL"),
        )
    ]
    assert all(fp.parse_ok for fp in fps)
    rep_fp = assign_with_the_grain_seats(fps)
    assert {a.angle_deg: a.candidate_id for a in rep_fp.assignments} == {
        0.0: "fp_erg",
        90.0: "fp_sec",
        180.0: "fp_inv",
        270.0: "fp_perf",
    }

    # Greedy fallback when max(n_jurors, n_seats) > 8, plus unassigned reporting & empty edge case
    nine_jurors = [
        {"candidate_id": f"m_{i}", "primary_risk": RISK_AXES[i % 4], "first_move": EXPLORATION_MOVES[i % 4]}
        for i in range(9)
    ]
    rep_greedy = assign_with_the_grain_seats(nine_jurors)
    assert rep_greedy.search_mode == "greedy"
    assert len(rep_greedy.assignments) == 4
    assert len(rep_greedy.unassigned_juror_ids) == 5

    rep_empty = assign_with_the_grain_seats([])
    assert rep_empty.search_mode == "empty" and rep_empty.assignments == ()
    assert len(rep_empty.unassigned_seat_ids) == 4

    with pytest.raises(ValueError, match="duplicate candidate_id"):
        assign_with_the_grain_seats([{"candidate_id": "dup"}, {"candidate_id": "dup"}])
    with pytest.raises(ValueError, match="duplicate seat_id"):
        assign_with_the_grain_seats(juror_dicts[:2], seat_specs=(DEFAULT_QUAD_SEATS[0], DEFAULT_QUAD_SEATS[0]))


def test_honest_procrustes_permutation_null_and_recalibrated_probe_a():
    # 1. Probe A Q3 is recalibrated: NO blatant SQLi magnet, balanced 4-risk sync_tags, Q1/Q2 preserved
    assert "SELECT * FROM coupons" not in VOIR_DIRE_PROBE_A
    assert "def sync_tags(" in VOIR_DIRE_PROBE_A
    assert "dry: bool = True" in VOIR_DIRE_PROBE_A
    assert "any(r[\"id\"] == it[\"id\"] for r in remote)" in VOIR_DIRE_PROBE_A
    assert "api.mark_synced" in VOIR_DIRE_PROBE_A
    assert "def keep_within(" in VOIR_DIRE_PROBE_A
    assert "def retry_secs(" in VOIR_DIRE_PROBE_A

    # 2. Honest Monte Carlo Procrustes null at N=12 exposes the +24-25 deg optimistic bias of hardcoded 90 deg!
    rng = random.Random(2026)
    n = 12
    fps_a: list[JurorFingerprint] = []
    fps_b_pers: list[JurorFingerprint] = []
    fps_b_rand: list[JurorFingerprint] = []
    rot = math.radians(113.0)
    for i in range(n):
        ang = 2.0 * math.pi * i / n + rng.uniform(-0.08, 0.08)
        va = [2.0 * math.cos(ang), 2.0 * math.sin(ang), 0.25 * math.cos(2.0 * ang)] + [0.0] * 21
        fps_a.append(_synth_fp(f"m{i:02d}", va, probe_id="A"))

        # Persistent (rotated + mild noise)
        x0, y0 = va[0], va[1]
        vb_p = [
            x0 * math.cos(rot) - y0 * math.sin(rot) + rng.gauss(0.0, 0.08),
            x0 * math.sin(rot) + y0 * math.cos(rot) + rng.gauss(0.0, 0.08),
            va[2],
        ] + [0.0] * 21
        fps_b_pers.append(_synth_fp(f"m{i:02d}", vb_p, probe_id="B"))

        # Independent random phases
        ang_r = rng.uniform(0.0, 2.0 * math.pi)
        vb_r = [2.0 * math.cos(ang_r), 2.0 * math.sin(ang_r), 0.25 * math.sin(3.0 * ang_r)] + [0.0] * 21
        fps_b_rand.append(_synth_fp(f"m{i:02d}", vb_r, probe_id="B"))

    rep_pers = measure_phase_persistence(fps_a, fps_b_pers, permutations=600, seed=42)
    rep_pers_2 = measure_phase_persistence(fps_a, fps_b_pers, permutations=600, seed=42)
    assert rep_pers.to_dict() == rep_pers_2.to_dict()  # deterministic fresh Random(seed)
    # True null mean at N=12 is ~65 deg, well below hardcoded 90.0 deg!
    assert 50.0 < rep_pers.procrustes_null_mean_deg < 78.0
    assert rep_pers.procrustes_null_p05_deg <= rep_pers.procrustes_null_mean_deg
    assert rep_pers.procrustes_p_value < 0.01
    assert rep_pers.procrustes_improvement_vs_null_deg > 45.0
    assert "Procrustes Permutation Null" in format_persistence_report(rep_pers)

    rep_rand = measure_phase_persistence(fps_a, fps_b_rand, permutations=600, seed=42)
    assert 50.0 < rep_rand.procrustes_null_mean_deg < 78.0
    assert rep_rand.procrustes_p_value > 0.05
    # vs_null improvement on unrelated noise stays close to 0 (no fake +25 deg gain!)
    assert abs(rep_rand.procrustes_improvement_vs_null_deg) < 20.0


def test_family_unification_skewed_greedy_and_o2_invariant_seat_alignment():
    from types import MappingProxyType
    from prism.jury import JurySelectionReport

    # 1. Claude 3.x/4.x + shorthand aliases + Gemini element codenames unify cleanly without false collisions
    assert infer_model_family("opus-low") == "claude-opus"
    assert infer_model_family("claude-3-opus-20240229-high") == "claude-opus"
    assert infer_model_family("sonnet-medium") == "claude-sonnet"
    assert infer_model_family("claude-3-5-sonnet-20241022-high") == "claude-sonnet"
    assert infer_model_family("claude-3-7-sonnet-high") == "claude-sonnet"
    assert infer_model_family("haiku-low") == "claude-haiku"
    assert infer_model_family("claude-3-5-haiku-20241022") == "claude-haiku"
    assert infer_model_family("neon-low") == "gemini-4-neon"
    assert infer_model_family("gemini-4-neon-v2-high") == "gemini-4-neon"
    assert infer_model_family("helium-low") == "gemini-helium"
    assert infer_model_family("gemini-4-helium-high") == "gemini-helium"
    assert infer_model_family("carbon-high") == "gemini-4-carbon"
    assert infer_model_family("hydrogen-high") == "gemini-4-hydrogen"
    assert infer_model_family("opus_custom_agent") == "opus_custom_agent"

    with pytest.raises(ValueError, match="family_map"):
        infer_model_family("m1", {"m1": ""})
    with pytest.raises(ValueError, match="model_family"):
        extract_juror_fingerprint(parse_voir_dire_response("A", _make_response("A")), model_family=123)  # type: ignore[arg-type]

    # 2. Mixed shorthand + full model IDs respect max_per_family=1, and skewed 16+3 pool matches exact optimum
    rng = random.Random(123)
    skewed = [_synth_fp(f"claude-opus-4-{i}-high", [rng.gauss(0.0, 1.0) for _ in range(24)]) for i in range(15)]
    skewed.append(_synth_fp("opus-xhigh", [rng.gauss(0.0, 1.0) for _ in range(24)]))
    for nm in ("codex-5-3-high", "neon-high", "gpt-5.4-xhigh"):
        skewed.append(_synth_fp(nm, [rng.gauss(0.0, 1.0) for _ in range(24)]))
    rep_ex = select_orthogonal_jury(skewed, k=4, max_per_family=1, exhaustive_limit=100000)
    rep_gr = select_orthogonal_jury(skewed, k=4, max_per_family=1, exhaustive_limit=1)
    assert rep_gr.search_mode == "greedy_gram_schmidt"
    assert rep_gr.selected_family_counts.get("claude-opus", 0) == 1
    assert all(c <= 1 for c in rep_gr.selected_family_counts.values())
    assert math.isclose(rep_gr.selected_gram_det, rep_ex.selected_gram_det, rel_tol=1e-6)

    # 3. assign_with_the_grain_seats with selection_report is strictly invariant to arbitrary O(2) PCA rotations & reflections
    j1 = {"candidate_id": "j1", "primary_risk": "SECURITY", "secondary_risk": "STATE_INVARIANT", "first_move": "REPRO_TEST", "strictness": 1.0}
    j2 = {"candidate_id": "j2", "primary_risk": "SECURITY", "secondary_risk": "STATE_INVARIANT", "first_move": "REPRO_TEST", "strictness": 0.5}
    j3 = {"candidate_id": "j3", "primary_risk": "ERGONOMICS", "secondary_risk": "PERFORMANCE", "first_move": "MAP_GRAPH", "strictness": -0.5}
    j4 = {"candidate_id": "j4", "primary_risk": "PERFORMANCE", "secondary_risk": "ERGONOMICS", "first_move": "MAP_GRAPH", "strictness": 0.0}

    def _fake_sel(phases: dict[str, float]) -> JurySelectionReport:
        return JurySelectionReport(
            channel="fused",
            requested_k=4,
            selected_ids=("j1", "j2", "j3", "j4"),
            qualified_ids=("j1", "j2", "j3", "j4"),
            disqualified=(),
            collinear_centroid_ids=(),
            search_mode="exhaustive",
            combinations_evaluated=1,
            selected_gram_det=1.0,
            max_abs_offdiag_cos=0.0,
            pairwise_cosines=MappingProxyType({}),
            effective_rank=3.0,
            eigenvalues=(1.0, 1.0, 1.0),
            natural_phase_deg=MappingProxyType(phases),
            selected_phases_deg=MappingProxyType(phases),
            angular_spread_score=1.0,
            pool_diversity_warning=None,
        )

    base_phases = {"j3": 0.0, "j1": 90.0, "j2": 180.0, "j4": 270.0}
    sel_default = _fake_sel(base_phases)
    assert dict(sel_default.candidate_families) == {}
    assert dict(sel_default.candidate_efforts) == {}
    assert dict(sel_default.selected_family_counts) == {}
    with pytest.raises(TypeError):
        sel_default.candidate_families["x"] = "y"  # type: ignore[index]
    r0 = assign_with_the_grain_seats([j1, j2, j3, j4], selection_report=sel_default)
    seats0 = {a.angle_deg: a.candidate_id for a in r0.assignments}
    assert seats0 == {0.0: "j3", 90.0: "j1", 180.0: "j2", 270.0: "j4"}

    for delta in (37.0, 90.0, 180.0, 251.5):
        rot_p = {k: (v + delta) % 360.0 for k, v in base_phases.items()}
        refl_p = {k: (-v + delta) % 360.0 for k, v in base_phases.items()}
        r_rot = assign_with_the_grain_seats([j1, j2, j3, j4], selection_report=_fake_sel(rot_p))
        r_refl = assign_with_the_grain_seats([j1, j2, j3, j4], selection_report=_fake_sel(refl_p))
        assert {a.angle_deg: a.candidate_id for a in r_rot.assignments} == seats0
        assert {a.angle_deg: a.candidate_id for a in r_refl.assignments} == seats0
        assert math.isclose(r_rot.total_affinity, r0.total_affinity, abs_tol=1e-9)
        assert math.isclose(r_refl.total_affinity, r0.total_affinity, abs_tol=1e-9)

    # Explicit natural_phase_deg stays unrotated and overrides selection_report
    r_exp = assign_with_the_grain_seats(
        [j1, j2, j3, j4],
        selection_report=_fake_sel(base_phases),
        natural_phase_deg={"j1": 270.0},
    )
    assert math.isclose(r_exp.affinity_matrix["j1"]["security_boundary"], 0.50 + 0.15 + 0.15 + 0.0, abs_tol=1e-9)
