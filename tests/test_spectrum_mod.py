"""Core unit tests for prism.spectrum_mod (O(1) passive stamper & AC / zero-.ac modulator)."""
from __future__ import annotations

import json
from pathlib import Path

from prism import cli as prism_cli
from prism.spectrum_mod import (
    _json_safe_result,
    audit_modulated_spectrum,
    build_modulation_prompt,
    extract_ac_skeleton,
    extract_implicit_skeleton,
    format_modulation_report,
    modulate_from_basis,
    parse_modulation_json,
    stamp_text,
)


def test_stamp_text_classifies_all_four_lenses_deterministically() -> None:
    blue = stamp_text("Measure real-world latency logs and verify empirical error bars before changing defaults.")
    amber = stamp_text("Ship a minimal, reversible thin slice right now so a stranger gets a clean workflow.")
    violet = stamp_text("Fail closed: enforce mandatory contract invariants, refuse silent assumptions, and check jurisdiction.")
    magenta = stamp_text("Step up one level to reframe the mental model and unify competing stakeholder trees.")

    assert (blue.dominant_lens, blue.color) == ("science", "Blue")
    assert (amber.dominant_lens, amber.color) == ("craft", "Amber")
    assert (violet.dominant_lens, violet.color) == ("law", "Violet")
    assert (magenta.dominant_lens, magenta.color) == ("art", "Magenta")


def test_extract_implicit_skeleton_lifts_valence0_gaps_without_ac_file() -> None:
    skel = extract_implicit_skeleton(
        "You are a 1-minute walk or a 10-minute drive from the carwash. Should you walk or drive?",
        basis_answer="Drive. The car needs to get there too.",
    )
    assert skel["mode"] == "implicit_valence0"
    assert "who" in skel["missing_axes"]
    assert "why" in skel["missing_axes"]
    assert "authority" in skel["missing_axes"]
    assert any("1-minute" in c or "10-minute" in c for c in skel["concrete_constraints"])
    assert "UNSTATED Valence-0 axes" in skel["summary_text"]


def test_zero_ac_modulation_achieves_full_spectrum_and_surfaces_inferred_ac(monkeypatch) -> None:
    import prism.spectrum_mod as sm

    basis = "Drive. The car needs to get there to be washed."

    def _fake_mod(spec: str, prompt: str, *, timeout_s: int = 90):
        assert "ZERO-.AC MODE" in prompt and "inferred_ac" in prompt
        return "agy", "gemini-4-neon-medium", json.dumps({
            "inferred_ac": "Stakeholders: customer vs employee | Invariant: match transit to goal | Unstated: why you are going",
            "science": "Check the unstated premise empirically first: verify whether you are washing a car or clocking in for a shift.",
            "law": "Fail closed and refuse the silent assumption of purpose: never mandate driving when no vehicle precondition holds.",
            "craft": "Pick the 1-minute walk immediately if you only need your body there; grab the keys only if the car itself needs washing.",
            "art": "Step up one level and dissolve the false either/or: the travel mode is governed by the unstated role frame, not distance.",
            "white_light": "Clarify who you are and why you are going before choosing drive vs walk.",
        })

    monkeypatch.setattr(sm, "invoke_cold_prompt", _fake_mod)
    res = modulate_from_basis(
        "1-minute walk or 10-minute drive to the carwash. Walk or drive?",
        basis,
        ac_source=None,
        basis_agent="codex",
        basis_model="gpt-6.3-astra",
    )
    assert res["ac_skeleton"]["mode"] == "implicit_valence0"
    assert "employee" in res["inferred_ac"].lower()
    assert res["pool_spectrum"]["verdict"] == "FULL_SPECTRUM"
    assert res["pool_spectrum"]["blind_spots"] == []
    assert "AUTO-LIFTED IMPLICIT AC" in format_modulation_report(res)


def test_prism_ac_mode_preserves_verbatim_equations(tmp_path: Path) -> None:
    ac_file = tmp_path / "split.ac"
    ac_file.write_text(
        "domain panel\nlaw split\n    for kept in [1, 2]\n    for back in [1, 2]\n    expect total = kept + back\n",
        encoding="utf-8",
    )
    skel = extract_ac_skeleton(ac_file, basis_answer="Check kept and total.")
    assert skel["mode"] == "prism_ac"
    assert "expect total = kept + back" in skel["summary_text"]
    assert "back" in skel["untouched_vocab"]

    prompt, missing = build_modulation_prompt("Allow kept=0?", "Measure kept and total.", stamp_text("Measure kept and total."), skel)
    assert "expect total = kept + back" in prompt
    assert len(missing) == 3
    audit = audit_modulated_spectrum(
        "Allow kept=0?",
        "Measure kept and total.",
        stamp_text("Measure kept and total."),
        skel,
        {
            "craft": "Ship a reversible empty-state slice quickly without ceremony.",
            "law": "Fail closed on kept=0: enforce binding contract invariants and require owner sign-off.",
            "art": "Reframe the mental model to unify active splits and empty states.",
        },
    )
    assert audit["pool_spectrum"]["verdict"] == "FULL_SPECTRUM"


def test_prism_cli_stamp_json_smoke(capsys) -> None:
    rc = prism_cli.main(["stamp", "Fail closed: never violate contract invariants without owner authority.", "--json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["dominant_lens"] == "law"
    assert out["color"] == "Violet"

    for alias in ("reason", "lwr"):
        try:
            prism_cli.main([alias, "--help"])
        except SystemExit as exc:
            assert exc.code == 0
        help_out = capsys.readouterr().out
        assert "Lost-Wax Reasoning" in help_out or "--ac" in help_out


def test_materialize_git_snapshot_scoped_paths_and_injection_guard(tmp_path: Path) -> None:
    import pytest
    from prism.helix_spl import materialize_git_snapshot
    from prism.security_gate import SecurityError

    src = tmp_path / "repo"
    (src / "a").mkdir(parents=True)
    (src / "b").mkdir(parents=True)
    (src / "a" / "keep.py").write_text("x = 1\n", encoding="utf-8")
    (src / "b" / "skip.py").write_text("y = 2\n", encoding="utf-8")

    out = tmp_path / "snap"
    res = materialize_git_snapshot(src, "WORKTREE", out, paths=["a/keep.py"])
    assert res["ok"] is True
    assert res["truncated"] is False
    assert (out / "a" / "keep.py").is_file()
    assert not (out / "b" / "skip.py").exists()

    with pytest.raises(SecurityError):
        materialize_git_snapshot(src, "WORKTREE", tmp_path / "bad1", paths=["--exec=evil"])
    with pytest.raises(SecurityError):
        materialize_git_snapshot(src, "WORKTREE", tmp_path / "bad2", paths=["../escape.py"])


# ---------------------------------------------------------------------------
# Slice 6 Track A — With-.ac, Zero-.ac, Stamper, Alignment & JSON Hardening
# ---------------------------------------------------------------------------


def test_extract_ac_skeleton_multi_domain_bom_comments_and_fail_closed(tmp_path: Path) -> None:
    import pytest

    multi = (
        "\ufeff# Leading comment block\n"
        "# Second comment line\n\n"
        "domain first_check\n"
        "  # inline domain comment\n"
        "  law gate_a\n"
        "    for alpha in [false, true]\n"
        "    for beta in [false, true]\n"
        "    expect status_a = alpha and beta\n\n"
        "domain second_check\n"
        "  law gate_b\n"
        "    for delta in [1, 2, 3]\n"
        "    for gamma in [1, 2]\n"
        "    expect total_b = delta + gamma\n"
    )
    ac_file = tmp_path / "multi.ac"
    ac_file.write_text(multi, encoding="utf-8")

    skel = extract_ac_skeleton(ac_file, basis_answer="Check status_a and alpha.")
    assert skel["mode"] == "prism_ac"
    assert skel["domains"] == ["first_check", "second_check"]
    assert skel["domain"] == "first_check, second_check"
    assert len(skel["domain_summaries"]) == 2
    assert skel["doctor_summary"]["domains"] == 2
    assert "expect status_a = alpha and beta" in skel["summary_text"]
    assert "expect total_b = delta + gamma" in skel["summary_text"]
    assert "# Leading comment block" not in skel["summary_text"]
    # Structural + frequency vocab priority puts outputs first (total_b=6 cases, status_a=4 cases)
    assert skel["vocab"][:2] == ["total_b", "status_a"]
    assert "alpha" in skel["covered_vocab"]
    assert "gamma" in skel["untouched_vocab"]

    # Fail closed on nonexistent explicit .ac paths (never silently degrade to prose_ac)
    missing = tmp_path / "does_not_exist.ac"
    with pytest.raises(FileNotFoundError):
        extract_ac_skeleton(missing)
    with pytest.raises(FileNotFoundError):
        extract_ac_skeleton(str(missing))

    # allow_file_read=False never touches disk (even for an existing .ac path string)
    with pytest.raises(ValueError):
        extract_ac_skeleton(ac_file, allow_file_read=False)
    inline_only = extract_ac_skeleton(str(ac_file), allow_file_read=False)
    assert inline_only["mode"] == "prose_ac"
    assert "first_check" not in inline_only["summary_text"]

    # Bare prose starting with 'law ' without 'domain ' stays prose_ac cleanly
    prose = extract_ac_skeleton("law requires dual sign-off before deploying to prod.")
    assert prose["mode"] == "prose_ac"


def test_extract_implicit_skeleton_clean_axes_constraints_unicode_and_assumptions() -> None:
    # Interrogative 'Why', min(a,b), and v0.26.0 must not falsely mark why/when stated
    skel = extract_implicit_skeleton(
        "Why does min(a, b) on v0.26.0 reject -40C, 9/2, 90%, 200ms, 1-minute, and 2 and 3 in Python 3.11 reject?",
        basis_answer="Because enterprise customers in production need approval from the owner.",
    )
    assert skel["mode"] == "implicit_valence0"
    assert skel["empty_input"] is False
    assert "why" in skel["missing_axes"]
    assert "who" in skel["missing_axes"]
    assert "authority" in skel["missing_axes"]
    # Basis silently assumed axes that the question left unstated
    assert "who" in skel["basis_assumed_axes"]
    assert "why" in skel["basis_assumed_axes"]
    assert "authority" in skel["basis_assumed_axes"]
    assert "Basis silently assumed axes" in skel["summary_text"]

    cons = skel["concrete_constraints"]
    for expected in ("v0.26.0", "-40C", "9/2", "90%", "200ms", "1-minute", "3.11"):
        assert expected in cons, f"missing {expected!r} in {cons}"
    assert all("3.11 reject" not in c and "2 and" not in c for c in cons)

    # Unicode + 2-char technical terms ranked by frequency + first appearance
    uni = extract_implicit_skeleton(
        "Fix ac db ui io ci drift for 日本語テスト and ac db queries.",
        basis_answer="Checked ac and 日本語テスト.",
    )
    for term in ("ac", "db", "ui", "io", "ci", "日本語テスト"):
        assert term in uni["vocab"]
    assert uni["vocab"][0] == "ac"
    assert "ac" in uni["covered_vocab"]
    assert "日本語テスト" in uni["covered_vocab"]
    assert "ui" in uni["untouched_vocab"]

    # Empty input explicitly flagged
    emp = extract_implicit_skeleton("", basis_answer="")
    assert emp["empty_input"] is True
    assert "empty input" in emp["summary_text"].lower()


def test_stamp_text_convey_plain_english_unmeasured_and_dogfood_replay() -> None:
    convey_cases = {
        "science": "Look at how many people actually try it and count how often it fails.",
        "craft": "Start with one small change you can undo in five minutes.",
        "law": "Write down who gets to say yes and stop anything outside the rules.",
        "art": "Zoom out and see both problems as two sides of the same coin.",
    }
    for want, txt in convey_cases.items():
        fp = stamp_text(txt)
        assert fp.dominant_lens == want, (want, fp.dominant_lens, fp.lens_distribution)
        assert fp.signal_strength == "measured"

    blank = stamp_text("")
    assert blank.purity == 0.0
    assert blank.signal_strength == "unmeasured"

    # Dogfood replay verification
    dogfood_fp = Path(__file__).resolve().parents[1] / "notes" / "dogfood_replay_v026.json"
    if dogfood_fp.is_file():
        cases = json.loads(dogfood_fp.read_text(encoding="utf-8"))
        hits = total = copy_fps = 0
        for case in cases:
            for k, b in case["bands"].items():
                if b["role"] != "modulated":
                    continue
                total += 1
                if stamp_text(b["text"]).dominant_lens == k:
                    hits += 1
            bfp = stamp_text(case["basis_text"])
            mods = {k: b["text"] for k, b in case["bands"].items() if b["role"] == "modulated"}
            aud = audit_modulated_spectrum(
                case["case_id"],
                case["basis_text"],
                bfp,
                extract_implicit_skeleton(case["case_id"], basis_answer=case["basis_text"]),
                mods,
            )
            copy_fps += len(aud["alignment"]["basis_copy_flags"])
        assert total == 18 and hits >= 17, f"expected >=17/18 dogfood accuracy, got {hits}/{total}"
        assert copy_fps == 0


def test_audit_modulated_spectrum_detects_copies_swaps_and_raw_decode_json() -> None:
    from prism.spectrum_mod import parse_modulation_json

    basis = "Measure real-world latency logs and verify empirical error bars across production endpoints before changing defaults."
    bfp = stamp_text(basis)
    assert bfp.dominant_lens == "science"
    skel = extract_implicit_skeleton("Should we raise the cache TTL?", basis_answer=basis)

    # Buzzword-prefixed copy of basis must be flagged and fail verified_full_spectrum
    copy_audit = audit_modulated_spectrum(
        "Should we raise the cache TTL?",
        basis,
        bfp,
        skel,
        {
            "craft": "Quickly ship: " + basis,
            "law": "Fail closed: enforce mandatory contract invariants, check owner authority, and refuse silent TTL assumptions.",
            "art": "Zoom out to see TTL and invalidation as two sides of the same mental model.",
        },
    )
    assert "craft" in copy_audit["alignment"]["basis_copy_flags"]
    assert copy_audit["bands"]["craft"]["took_hold"] is False
    assert copy_audit["alignment"]["verified_full_spectrum"] is False
    assert "WARNING" in format_modulation_report(copy_audit)

    # Swapped bands (law voice put under craft, craft voice put under law) must be flagged
    swap_audit = audit_modulated_spectrum(
        "Should we raise the cache TTL?",
        basis,
        bfp,
        skel,
        {
            "craft": "Fail closed: enforce mandatory contract invariants, refuse silent assumptions, and check jurisdiction.",
            "law": "Ship a tiny reversible one-line config flag right now that you can undo immediately.",
            "art": "Step up one level to reframe the mental model and unify competing stakeholder trees.",
        },
    )
    assert len(swap_audit["alignment"]["swapped_bands"]) >= 2
    assert swap_audit["alignment"]["verified_full_spectrum"] is False

    # Genuine orthogonal stack passes verified_full_spectrum
    good_audit = audit_modulated_spectrum(
        "Should we raise the cache TTL?",
        basis,
        bfp,
        skel,
        {
            "craft": "Ship a tiny reversible one-line config flag right now that you can undo immediately.",
            "law": "Fail closed: enforce mandatory contract invariants, refuse silent assumptions, and check owner authority.",
            "art": "Step up one level to reframe the mental model and unify competing stakeholder trees.",
        },
    )
    assert good_audit["alignment"]["verified_full_spectrum"] is True
    assert good_audit["alignment"]["basis_copy_flags"] == []
    assert good_audit["alignment"]["swapped_bands"] == []
    assert "Align  : VERIFIED" in format_modulation_report(good_audit)

    # parse_modulation_json survives leading {prose}, trailing {key} prose, and multiple blocks
    messy = (
        'Intro note mentioning {not json} and {"unrelated": 1}.\n'
        '```json\n'
        '{"craft": "Ship thin.", "law": "Fail closed.", "art": "Reframe whole.", "white_light": "Balanced."}\n'
        '```\n'
        'Trailing commentary mentioning {key} and {another_brace}.\n'
    )
    parsed = parse_modulation_json(messy, ["craft", "law", "art"])
    assert parsed == {
        "craft": "Ship thin.",
        "law": "Fail closed.",
        "art": "Reframe whole.",
        "white_light": "Balanced.",
    }


def test_live_287_ac_corpus_all_parse_as_prism_ac_if_mounted() -> None:
    import pytest

    books_dir = Path("/Users/seangrady/prism-library/books")
    schema_dir = Path("/Users/seangrady/prism-library/schema")
    oss_dir = Path("/Users/seangrady/oss-prism-lab/ac_index")
    if not (books_dir.is_dir() and schema_dir.is_dir() and oss_dir.is_dir()):
        pytest.skip("external .ac corpora not mounted")

    files = (
        sorted(books_dir.glob("*/contract.ac"))
        + [schema_dir / "visual_cortex.ac", schema_dir / "criteria_60.ac"]
        + sorted(oss_dir.rglob("*.ac"))
    )
    assert len(files) >= 280
    for fp in files:
        sk = extract_ac_skeleton(fp)
        assert sk["mode"] == "prism_ac", f"{fp} fell back to {sk['mode']}"
        if fp.name == "visual_cortex.ac":
            assert len(sk["summary_text"]) // 4 <= 900
            assert len(sk["domains"]) == 6


def test_slice6_r2_m3_to_m8_regressions() -> None:
    import pytest
    from prism.spectrum_mod import parse_modulation_json

    # [M3] Unmeasured basis must NEVER pass verified_full_spectrum=True
    unm_basis = "..."
    unm_fp = stamp_text(unm_basis)
    assert unm_fp.signal_strength == "unmeasured"
    unm_audit = audit_modulated_spectrum(
        "Q?",
        unm_basis,
        unm_fp,
        extract_implicit_skeleton("Q?", basis_answer=unm_basis),
        {
            "craft": "Ship a tiny reversible one-line fix right now.",
            "law": "Fail closed: enforce mandatory contract invariants and check owner authority.",
            "art": "Zoom out and reframe both sides under one mental model.",
        },
    )
    assert unm_fp.dominant_lens in unm_audit["alignment"]["unmeasured_bands"]
    assert unm_audit["alignment"]["verified_full_spectrum"] is False
    assert "unmeasured=" in format_modulation_report(unm_audit)

    # [M4] Short verbatim basis copy prefixed only with lens buzzwords must be caught
    short_basis = "Drive."
    short_fp = stamp_text(short_basis)
    short_audit = audit_modulated_spectrum(
        "Walk or drive?",
        short_basis,
        short_fp,
        extract_implicit_skeleton("Walk or drive?", basis_answer=short_basis),
        {
            "science": "Measure, verify, test: Drive.",
            "craft": "Ship, simplify, fix: Drive.",
            "law": "Fail closed, contract, authority: Drive.",
            "art": "Reframe, unify, zoom out: Drive.",
        },
    )
    for k in short_audit["missing_lenses"]:
        assert k in short_audit["alignment"]["basis_copy_flags"], (k, short_audit["alignment"])
    assert short_audit["alignment"]["verified_full_spectrum"] is False

    # Legitimate short substantive modulation that mentions "drive" is NOT falsely flagged
    legit_audit = audit_modulated_spectrum(
        "Walk or drive?",
        short_basis,
        stamp_text("Fail closed: refuse silent assumptions and check jurisdiction."),
        extract_implicit_skeleton("Walk or drive?", basis_answer=short_basis),
        {
            "science": "Measure whether the car itself needs washing before deciding to drive or walk.",
            "craft": "Walk 1 minute if you only need your body there; drive only if bringing the vehicle.",
            "art": "Zoom out: the role (customer vs employee) decides drive vs walk, not distance.",
        },
    )
    assert legit_audit["alignment"]["basis_copy_flags"] == []

    # [M5] Malformed .ac declarations fail closed instead of silently becoming prose_ac
    with pytest.raises(ValueError, match="Invalid .ac"):
        extract_ac_skeleton("domain bad-name\nlaw x\n  for a in [false, true]\n  expect y = a\n")
    with pytest.raises(ValueError, match="Invalid .ac"):
        extract_ac_skeleton("law orphan\n  for a in [false, true]\n  expect y = a\n")
    with pytest.raises(ValueError, match="Invalid .ac"):
        extract_ac_skeleton("domain bad_float\nlaw x\n  for a in [0.5, 1]\n  expect y = a\n")

    # [M6] 50 small domains stay <= 900 tok, never bloat past raw contract, and retain expect equations
    many_doms = "\n\n".join(
        f"domain d_{i}\nlaw l_{i}\n  for a in [false, true]\n  for b in [false, true]\n  expect allowed = a and b"
        for i in range(50)
    )
    sk50 = extract_ac_skeleton(many_doms, allow_file_read=False)
    assert sk50["mode"] == "prism_ac"
    assert len(sk50["summary_text"]) <= len(many_doms)
    assert len(sk50["summary_text"]) // 4 <= 900
    assert sk50["summary_text"].count("expect allowed = a and b") == 50

    # [M7] parse_modulation_json prefers complete requested lenses over earlier draft with inferred_ac
    draft_and_final = (
        '{"inferred_ac":"x","craft":"draft","law":"draft","white_light":"draft"}\n'
        '{"craft":"final craft","law":"final law","art":"final art","white_light":"final wl"}\n'
    )
    parsed = parse_modulation_json(draft_and_final, ["craft", "law", "art"])
    assert parsed["art"] == "final art"
    assert parsed["craft"] == "final craft"
    assert parsed["white_light"] == "final wl"

    # [M8] Unicode accented words & digit-leading 2D/3D tech terms stay intact in vocab
    uni = extract_implicit_skeleton("café résumé 2D 3D", basis_answer="café résumé 2D 3D")
    assert uni["vocab"] == ["café", "résumé", "2d", "3d"]
    assert uni["covered_vocab"] == ["café", "résumé", "2d", "3d"]
    assert uni["untouched_vocab"] == []


def test_slice6_r3_f1_to_f5_regressions() -> None:
    import pytest
    from prism.spectrum_mod import _is_basis_copy

    # [F1] Compact summaries NEVER separate guarded `expect` from its enclosing `where` guard
    def _guarded_contract(cond: str) -> str:
        return "\n\n".join(
            f"domain d_{i}\n"
            f"law allow\n  for a in [false, true]\n  for b in [false, true]\n  where {cond}\n  expect ok = true\n"
            f"law deny\n  for a in [false, true]\n  for b in [false, true]\n  where not ({cond})\n  expect ok = false"
            for i in range(8)
        )

    sk_and = extract_ac_skeleton(_guarded_contract("a and b"), allow_file_read=False)["summary_text"]
    sk_or = extract_ac_skeleton(_guarded_contract("a or b"), allow_file_read=False)["summary_text"]
    assert sk_and != sk_or
    assert "where a and b => expect ok = true" in sk_and
    assert "where a or b => expect ok = true" in sk_or

    # [F2] Lens-label prefixed copies are caught & fail verified_full_spectrum
    for lbl_copy in (
        "Blue Science: Measure, verify, test: Drive.",
        "Amber Craft: Ship, simplify, fix: Drive.",
        "Magenta Art: Reframe, unify, zoom out: Drive.",
        "Science / Empiricist: Measure, verify, test: Drive.",
    ):
        assert _is_basis_copy("Drive.", lbl_copy) is True, lbl_copy
    lbl_aud = audit_modulated_spectrum(
        "Walk or drive?",
        "Drive.",
        stamp_text("Fail closed: enforce mandatory owner authority."),
        extract_implicit_skeleton("Walk or drive?", basis_answer="Drive."),
        {
            "science": "Blue Science: Measure, verify, test: Drive.",
            "craft": "Amber Craft: Ship, simplify, fix: Drive.",
            "art": "Magenta Art: Reframe, unify, zoom out: Drive.",
        },
    )
    assert set(lbl_aud["alignment"]["basis_copy_flags"]) == {"science", "craft", "art"}
    assert lbl_aud["alignment"]["verified_full_spectrum"] is False

    # [F3] Substantive short modulations & negations are NOT falsely flagged as basis copies
    for real_mod in (
        "Verify the distance before you drive.",
        "Never drive without a license.",
        "Do not drive.",
        "Do not: Drive.",
    ):
        assert _is_basis_copy("Drive.", real_mod) is False, real_mod

    # [F4] Bare `domain` with missing name fails closed with ValueError (never prose_ac)
    with pytest.raises(ValueError, match="Invalid .ac"):
        extract_ac_skeleton("domain\nlaw x\n  for a in [false, true]\n  expect y = a\n", allow_file_read=False)

    # [F5] Single-domain giant axis strings stay <= 900 tok WITH expect preserved; honest omission footer on 50 long domains
    big_s = "x" * 880
    giant = (
        "domain giant\nlaw l\n"
        + "".join(f'  for s{i} in ["{big_s}", "b"]\n' for i in range(5))
        + "  expect ok = true\n"
    )
    sk_giant = extract_ac_skeleton(giant, allow_file_read=False)["summary_text"]
    assert len(sk_giant) // 4 <= 900
    assert "expect ok = true" in sk_giant

    pol50 = "\n\n".join(
        f"domain access_policy_{i:02d}\nlaw check_access_{i:02d}\n"
        f'  for role in ["guest", "admin"]\n  for active in [false, true]\n'
        f'  expect decision_{i:02d} = "allow" if (role == "admin" and active) else "deny"'
        for i in range(50)
    )
    sk_p50 = extract_ac_skeleton(pol50, allow_file_read=False)["summary_text"]
    assert len(sk_p50) // 4 <= 900
    last_ln = sk_p50.splitlines()[-1]
    assert "equation(s)" in last_ln and "auxiliary" not in last_ln


def test_slice6_r4_m1_to_m8_regressions() -> None:
    import pytest
    from prism.spectrum_mod import _is_basis_copy

    # [M1] `where` placed AFTER `expect` stays atomically bound to its law (compact path)
    def _after_where_contract(op: str) -> str:
        return "\n".join(
            f"domain access_gate_policy_{i:02d}\n"
            f"  law allow_request_{i:02d}\n"
            f"    for a in [false, true]\n"
            f"    for b in [false, true]\n"
            f'    for mode in ["standard_lane", "priority_lane", "audit_lane", "emergency_lane", "maintenance_lane"]\n'
            f"    expect ok = a == b\n"
            f"    where a {op} b\n"
            f"  law deny_request_{i:02d}\n"
            f"    for a in [false, true]\n"
            f"    for b in [false, true]\n"
            f'    for mode in ["standard_lane", "priority_lane", "audit_lane", "emergency_lane", "maintenance_lane"]\n'
            f"    expect ok = false\n"
            f"    where not (a {op} b)\n"
            for i in range(8)
        )

    s1_and = extract_ac_skeleton(_after_where_contract("and"), allow_file_read=False)["summary_text"]
    s1_or = extract_ac_skeleton(_after_where_contract("or"), allow_file_read=False)["summary_text"]
    assert "for mode in" not in s1_and
    assert s1_and != s1_or
    assert "where a and b => expect ok = a == b" in s1_and
    assert "where a or b => expect ok = a == b" in s1_or

    # [M2] Multiple `where` clauses are parenthesized to preserve exact operator precedence
    m2_src = "\n".join(
        ["domain precedence_gate"]
        + [
            f"  law rule_{i:02d}\n"
            f"    for a in [false, true]\n"
            f"    for b in [false, true]\n"
            f"    for c in [false, true]\n"
            f'    for tag in ["alpha_sector", "beta_sector", "gamma_sector", "delta_sector"]\n'
            f"    where a or b\n"
            f"    where c\n"
            f"    expect ok_{i:02d} = a and c\n"
            for i in range(18)
        ]
    )
    s2 = extract_ac_skeleton(m2_src, allow_file_read=False)["summary_text"]
    assert "for tag in" not in s2
    assert "where (a or b) and (c) => expect ok_00 = a and c" in s2

    # [M3] `given` bindings stay attached to atomic equation units in compact summaries
    tiers = ", ".join(f'"tier_level_alpha_beta_{j:02d}"' for j in range(10))

    def _role_contract(flip: bool) -> str:
        return "\n".join(
            ["domain role_matrix"]
            + [
                f"  law role_law_{i:02d}\n"
                f'    given role = "r{i}"\n'
                f"    for x in [false, true]\n"
                f"    for tier in [{tiers}]\n"
                f'    expect allow = {"x" if ((i % 2 == 0) ^ flip) else "not x"}\n'
                for i in range(14)
            ]
        )

    s3a = extract_ac_skeleton(_role_contract(False), allow_file_read=False)["summary_text"]
    s3b = extract_ac_skeleton(_role_contract(True), allow_file_read=False)["summary_text"]
    assert "for tier in" not in s3a
    assert s3a != s3b
    assert 'given role = "r0" => expect allow = x' in s3a
    assert 'given role = "r0" => expect allow = not x' in s3b

    # [M4] Hyphenated lens labels (`Blue-Science:`, `Amber-Craft:`, `Magenta-Art:`) are caught as basis copies
    for lbl_copy in (
        "Blue-Science: Measure, verify, test: Drive.",
        "Amber-Craft: Ship, simplify, fix: Drive.",
        "Magenta-Art: Reframe, unify, zoom out: Drive.",
    ):
        assert _is_basis_copy("Drive.", lbl_copy) is True, lbl_copy
    hyph_aud = audit_modulated_spectrum(
        "Walk or drive?",
        "Drive.",
        stamp_text("Fail closed: enforce mandatory owner authority."),
        extract_implicit_skeleton("Walk or drive?", basis_answer="Drive."),
        {
            "science": "Blue-Science: Measure, verify, test: Drive.",
            "craft": "Amber-Craft: Ship, simplify, fix: Drive.",
            "art": "Magenta-Art: Reframe, unify, zoom out: Drive.",
        },
    )
    assert set(hyph_aud["alignment"]["basis_copy_flags"]) == {"science", "craft", "art"}
    assert hyph_aud["alignment"]["verified_full_spectrum"] is False

    # [M5] Label-prefixed negations are NOT falsely flagged as basis copies
    assert _is_basis_copy("Drive.", "Violet Law: Do not: Drive.") is False
    assert _is_basis_copy("Test.", "Violet Law: Never: Test.") is False
    assert _is_basis_copy("Drive.", "Violet Law: Drive.") is True

    # [M6] Explicit `source_name="*.ac"` enforces `.ac` contract intent and fails closed on typos
    with pytest.raises(ValueError, match="Invalid .ac"):
        extract_ac_skeleton(
            "domian payroll\nlaw gate\n  expect ok = true\n",
            allow_file_read=False,
            source_name="draft.ac",
        )

    # [M7A] `conversion.ac` retains ALL 3/3 equations (including incompatible-unit `expect result = null`)
    conv_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "seven" / "conversion.ac"
    conv_sk = extract_ac_skeleton(conv_path)
    assert conv_sk["mode"] == "prism_ac"
    conv_txt = conv_sk["summary_text"]
    assert "expect result = amount" in conv_txt
    assert "expect result = amount * 100" in conv_txt
    assert "expect result = null" in conv_txt

    # [M7B] Giant guards clip ONLY the guard middle, keep complete `expect`, share across domains, and count honestly
    m7b_multi = "\n".join(
        f'domain dom{d}\n  law g{d}\n    for a in ["alpha", "beta"]\n'
        f'    where a != "{"q" * 600}"\n    expect ok_{d} = a == "alpha"\n'
        for d in range(8)
    )
    st7b = extract_ac_skeleton(m7b_multi, allow_file_read=False)["summary_text"]
    assert len(st7b) <= 3600
    for d in range(8):
        assert f'expect ok_{d} = a == "alpha"' in st7b, f"missing dom{d} expect in:\n{st7b}"

    m7b_huge_exp = "\n".join(
        ["domain hugeexp"]
        + [
            f'  law g{i}\n    for a in ["alpha", "beta"]\n'
            f'    expect ok_{i} = "{"e" * 900}" if a == "alpha" else "no"\n'
            for i in range(5)
        ]
    )
    st7be = extract_ac_skeleton(m7b_huge_exp, allow_file_read=False)["summary_text"]
    assert len(st7be) <= 3600
    assert "all 5 equation(s) shown" not in st7be
    assert "omitted" in st7be.splitlines()[-1]

    # [M8] Unbounded 3,700-char domain name stays <= 900 tok with <= 120-char header AND `expect ok = x` intact
    m8_src = "domain " + ("a" * 3700) + "\nlaw l\n  for x in [false, true]\n  expect ok = x\n"
    st8 = extract_ac_skeleton(m8_src, allow_file_read=False)["summary_text"]
    assert len(st8) <= 3600
    assert len(st8.splitlines()[0]) <= 120
    assert "expect ok = x" in st8


def test_slice6_r5_c1_to_c9_regressions(tmp_path: Path) -> None:
    import pytest
    from prism import mcp_server
    from prism.skeleton_types import estimate_tokens, split_source_lines
    from prism.spectrum_mod import _is_basis_copy

    # [#1] Filler word `only` in lens-label copy MUST still be caught in basis_copy_flags
    only_mods = {
        "science": "Blue Science only: Measure, verify, test: Drive.",
        "craft": "Amber Craft only: Ship, simplify, fix: Drive.",
        "art": "Magenta Art only: Reframe, unify, zoom out: Drive.",
    }
    for text in only_mods.values():
        assert _is_basis_copy("Drive.", text) is True, text
    aud1 = audit_modulated_spectrum(
        "Walk or drive?",
        "Drive.",
        stamp_text("Fail closed: enforce mandatory owner authority."),
        extract_implicit_skeleton("Walk or drive?", basis_answer="Drive."),
        only_mods,
    )
    assert set(aud1["alignment"]["basis_copy_flags"]) == {"science", "craft", "art"}
    assert aud1["alignment"]["verified_full_spectrum"] is False

    # [#5] True polarity/negation shift returns False IMMEDIATELY even on longer bases (before substring/overlap)
    assert _is_basis_copy("Ship red cars fast.", "Violet Law: Never: Ship red cars fast.") is False
    assert _is_basis_copy("Send funds via wire.", "Violet Law: Do not: Send funds via wire.") is False
    assert _is_basis_copy(
        "Always deploy straight to production right now.",
        "Violet Law: Never: Always deploy straight to production right now.",
    ) is False
    assert _is_basis_copy("Do not drive.", "Blue Science: Measure, verify, test: Do not drive.") is True
    assert _is_basis_copy("Do not drive.", "Amber Craft: Ship, simplify, fix: Drive.") is False

    # [#6] Empty / whitespace / comment-only explicit `.ac` files fail closed (inline + MCP)
    for empty_ac in ("", "   \n\t\n", "# placeholder only\n"):
        with pytest.raises(ValueError, match="Invalid .ac"):
            extract_ac_skeleton(empty_ac, allow_file_read=False, source_name="draft.ac")
    draft = tmp_path / "draft.ac"
    draft.write_text("# placeholder only\n", encoding="utf-8")
    srv = mcp_server.PrismMCPServer(allowed_roots=[str(tmp_path)], enable_ac_tool=True)
    with pytest.raises(ValueError, match="Invalid .ac"):
        srv.tool_prism_ac(
            {"op": "modulate_prompt", "question": "Q?", "basis_answer": "A.", "ac_path": "draft.ac"}
        )

    # [#7] U+2028 inside string literals and comments is NEVER split/truncated (verbatim + compact)
    u2028_small = (
        "domain u2028_small\n"
        "  # comment with \u2028 line separator\n"
        "law l\n  for x in [false, true]\n"
        '  expect msg = "first\u2028second"\n'
    )
    st7_small = extract_ac_skeleton(u2028_small, allow_file_read=False)["summary_text"]
    assert '"first\u2028second"' in st7_small
    assert "line separator" not in st7_small

    big_axes = ", ".join(f'"padding_axis_value_item_{i:02d}"' for i in range(20))
    u2028_compact = "\n".join(
        f'domain u2028_dom_{d:02d}\nlaw l_{d:02d}\n  for pad in [{big_axes}]\n  expect msg_{d:02d} = "first\u2028second"\n'
        for d in range(8)
    )
    st7_compact = extract_ac_skeleton(u2028_compact, allow_file_read=False)["summary_text"]
    assert "for pad in" not in st7_compact
    assert '"first\u2028second"' in st7_compact
    assert estimate_tokens(st7_compact) <= 900

    # [#9] UTF-8 CJK/Unicode strictly respects estimate_tokens <= 900 AND header <= 120 UTF-8 bytes
    cjk_760 = "界" * 760  # 2,280 UTF-8 bytes each
    cjk_where = "\n".join(
        f'domain cjk_w_{i}\nlaw l\n  for a in ["alpha", "beta"]\n  where a != "{cjk_760}"\n  expect ok_{i} = a == "alpha"\n'
        for i in range(4)
    )
    st9_w = extract_ac_skeleton(
        cjk_where, allow_file_read=False, source_name=("契約_" + "界" * 20 + ".ac")
    )["summary_text"]
    assert len(st9_w.encode("utf-8")) <= 3600
    assert estimate_tokens(st9_w) <= 900
    assert len(split_source_lines(st9_w)[0].encode("utf-8")) <= 120
    for i in range(4):
        assert f'expect ok_{i} = a == "alpha"' in st9_w

    cjk_exp = "domain cjk_e\n" + "\n".join(
        f'law l_{i}\n  for a in [false, true]\n  expect msg_{i} = "{cjk_760}" if a else "no"\n'
        for i in range(4)
    )
    st9_e = extract_ac_skeleton(cjk_exp, allow_file_read=False)["summary_text"]
    assert len(st9_e.encode("utf-8")) <= 3600
    assert estimate_tokens(st9_e) <= 900
    assert "all 4 equation(s) shown" not in st9_e

    # [#3] Long domain names differing at suffix OR only in middle get collision-free labels
    pad_vals = ", ".join(f'"padding_long_value_{k:02d}"' for k in range(25))

    def _dom_pair(d0: str, d1: str, flip: bool) -> str:
        v0, v1 = ("true", "false") if not flip else ("false", "true")
        return (
            f"domain {d0}\n  law check\n    for x in [{pad_vals}]\n    for y in [{pad_vals}]\n    expect allow = {v0}\n"
            f"domain {d1}\n  law check\n    for x in [{pad_vals}]\n    for y in [{pad_vals}]\n    expect allow = {v1}\n"
        )

    s3_sa = extract_ac_skeleton(
        _dom_pair(
            "regional_payments_organization_transfer_policy_0",
            "regional_payments_organization_transfer_policy_1",
            False,
        ),
        allow_file_read=False,
    )["summary_text"]
    s3_sb = extract_ac_skeleton(
        _dom_pair(
            "regional_payments_organization_transfer_policy_0",
            "regional_payments_organization_transfer_policy_1",
            True,
        ),
        allow_file_read=False,
    )["summary_text"]
    assert "for x in" not in s3_sa and s3_sa != s3_sb

    s3_ma = extract_ac_skeleton(
        _dom_pair("a" * 25 + "_alpha_" + "b" * 25, "a" * 25 + "_omega_" + "b" * 25, False),
        allow_file_read=False,
    )["summary_text"]
    s3_mb = extract_ac_skeleton(
        _dom_pair("a" * 25 + "_alpha_" + "b" * 25, "a" * 25 + "_omega_" + "b" * 25, True),
        allow_file_read=False,
    )["summary_text"]
    assert "for x in" not in s3_ma and s3_ma != s3_mb

    # [#2] Unclipped when all equations fit in budget + clause-preserving water-fill when over budget
    pad20 = ", ".join(f'"padding_axis_val_{k:02d}"' for k in range(20))

    def _m2_under(flip: bool) -> str:
        g1, g2 = ("not a or b", "a or not b") if not flip else ("a or not b", "not a or b")
        return (
            f'domain pol_a\n  law l\n    for a in [false, true]\n    for b in [false, true]\n    for tier in ["ok", "no"]\n'
            f'    for pad in [{pad20}]\n    where tier != "{"x" * 360}"\n    where {g1}\n    expect ok = true\n'
            f'domain pol_b\n  law l\n    for a in [false, true]\n    for b in [false, true]\n    for tier in ["ok", "no"]\n'
            f'    for pad in [{pad20}]\n    where tier != "{"y" * 360}"\n    where {g2}\n    expect ok = true\n'
        )

    s2_ua = extract_ac_skeleton(_m2_under(False), allow_file_read=False)["summary_text"]
    s2_ub = extract_ac_skeleton(_m2_under(True), allow_file_read=False)["summary_text"]
    assert "for pad in" not in s2_ua and s2_ua != s2_ub
    assert f'where (tier != "{"x" * 360}") and (not a or b) => expect ok = true' in s2_ua

    def _m2_over(flip: bool) -> str:
        return "\n".join(
            f'domain over_{d}\n  law l\n    for a in [false, true]\n    for b in [false, true]\n    for tier in ["ok", "no"]\n'
            f'    where tier != "{"x" * 600}"\n    where {"not a or b" if ((d % 2 == 0) ^ flip) else "a or not b"}\n'
            f"    expect ok_{d} = true\n"
            for d in range(8)
        )

    s2_oa = extract_ac_skeleton(_m2_over(False), allow_file_read=False)["summary_text"]
    s2_ob = extract_ac_skeleton(_m2_over(True), allow_file_read=False)["summary_text"]
    assert estimate_tokens(s2_oa) <= 900 and s2_oa != s2_ob
    assert "(not a or b) => expect ok_0 = true" in s2_oa
    assert "(a or not b) => expect ok_0 = true" in s2_ob

    # [#4] 16 domains fit ALL 16/16 equations without pessimistic omission-footer reservation dropping #16
    dom16 = "\n".join(
        f"domain d_{i:02d}\nlaw l\n  for a in [false, true]\n  for b in [false, true]\n  expect ok_{i:02d} = a and b"
        for i in range(16)
    )
    s4 = extract_ac_skeleton(dom16, allow_file_read=False)["summary_text"]
    assert len(s4.encode("utf-8")) <= len(dom16.encode("utf-8"))
    for i in range(16):
        assert f"expect ok_{i:02d} = a and b" in s4

    # [#8] Omission footer counts EVERY domain missing >= 1 equation (53/53, not 1/53)
    dom53 = "\n".join(
        f"domain svc_{i:02d}\n"
        f'  law read_{i:02d}\n    for role in ["guest", "admin"]\n    for active in [false, true]\n'
        f'    expect allow_read_{i:02d} = role == "admin" and active\n'
        f'  law write_{i:02d}\n    for role in ["guest", "admin"]\n    for active in [false, true]\n'
        f'    expect allow_write_{i:02d} = role == "admin" and active\n'
        for i in range(53)
    )
    s8 = extract_ac_skeleton(dom53, allow_file_read=False)["summary_text"]
    assert estimate_tokens(s8) <= 900
    assert "across 53 domain(s) omitted" in split_source_lines(s8)[-1]


def test_slice6_r6_m1_to_m4_regressions() -> None:
    import tracemalloc
    from prism.skeleton_types import estimate_tokens
    from prism.spectrum_mod import _fair_budget_ac_equations, _is_basis_copy

    # [M1] Numbering `No. 1` / `No. 2` / `No #3` is NOT grammatical negation and MUST still be caught as basis copy
    basis_long = "Require explicit owner consent."
    no_mods = {
        "science": "Blue Science No. 1: Measure, verify, test: " + basis_long,
        "craft": "Amber Craft No. 2: Ship, simplify, fix: " + basis_long,
        "art": "Magenta Art No. 3: Reframe, unify, zoom out: " + basis_long,
    }
    for v in no_mods.values():
        assert _is_basis_copy(basis_long, v) is True, v
    aud_no = audit_modulated_spectrum(
        "Who approves?",
        basis_long,
        stamp_text("Fail closed: enforce mandatory owner authority."),
        extract_implicit_skeleton("Who approves?", basis_answer=basis_long),
        no_mods,
    )
    assert set(aud_no["alignment"]["basis_copy_flags"]) == {"science", "craft", "art"}
    assert aud_no["alignment"]["verified_full_spectrum"] is False

    for short_v in (
        "Blue Science No. 1: Measure, verify, test: Drive.",
        "Amber Craft No. 2nd: Ship, simplify, fix: Drive.",
        "Magenta Art No #3: Reframe, unify, zoom out: Drive.",
    ):
        assert _is_basis_copy("Drive.", short_v) is True, short_v
    assert _is_basis_copy("Drive.", "Violet Law: No: Drive.") is False
    assert _is_basis_copy("Drive.", "Violet Law: No one should drive.") is False

    # [M2] Guard clipping NEVER erases short distinguishing policy clauses (omits honestly if they cannot fit)
    def _m2_contract(flip: bool) -> str:
        g1, g2 = ("not a or b", "a or not b") if not flip else ("a or not b", "not a or b")
        return (
            'domain d_one\n  law l1\n    given role = "r0"\n    for a in [false, true]\n    for b in [false, true]\n'
            f'    where {g1}\n    where role != "{"v" * 250}"\n    expect msg = "{"x" * 900}"\n'
            'domain d_two\n  law l2\n    given role = "r1"\n    for a in [false, true]\n    for b in [false, true]\n'
            f'    where {g2}\n    where role != "{"w" * 250}"\n    expect msg = "{"y" * 900}"\n'
            'domain d_three\n  law l3\n    given role = "r2"\n    for a in [false, true]\n    for b in [false, true]\n'
            f'    where {g1}\n    where role != "{"z" * 250}"\n    expect msg = "{"q" * 900}"\n'
        )

    s2a = extract_ac_skeleton(_m2_contract(False), allow_file_read=False)["summary_text"]
    s2b = extract_ac_skeleton(_m2_contract(True), allow_file_read=False)["summary_text"]
    assert estimate_tokens(s2a) <= 900 and s2a != s2b
    assert 'given role = "r0"' in s2a and "(not a or b)" in s2a
    assert 'given role = "r0"' in s2b and "(a or not b)" in s2b

    tiny_out = _fair_budget_ac_equations(
        {
            "d": (
                'domain d\n  law l\n    given role = "r0"\n    for a in [false, true]\n    for b in [false, true]\n'
                '    where not a or b\n    where role != "vvvv"\n    expect ok = a and b\n'
            )
        },
        50,
    )
    assert not any("expect ok" in ln and "not a or b" not in ln for ln in tiny_out)

    # [M3] Unicode horizontal whitespace (`\u00a0`) indentation preserves all `where` guards & strips comments
    def _nbsp_contract(op: str) -> str:
        return "\n".join(
            f"domain nbsp_dom_{i:02d}\n"
            f"\u00a0\u00a0# NBSP-indented comment\n"
            f"\u00a0\u00a0law check_{i:02d}\n"
            f"\u00a0\u00a0\u00a0\u00a0for a in [false, true]\n"
            f"\u00a0\u00a0\u00a0\u00a0for b in [false, true]\n"
            f'\u00a0\u00a0\u00a0\u00a0for pad in ["lane_alpha_01", "lane_beta_02", "lane_gamma_03", "lane_delta_04", "lane_eps_05"]\n'
            f"\u00a0\u00a0\u00a0\u00a0where a {op} b\n"
            f"\u00a0\u00a0\u00a0\u00a0expect ok_{i:02d} = a == b\n"
            for i in range(8)
        )

    s3_and = extract_ac_skeleton(_nbsp_contract("and"), allow_file_read=False)["summary_text"]
    s3_or = extract_ac_skeleton(_nbsp_contract("or"), allow_file_read=False)["summary_text"]
    assert "for pad in" not in s3_and and s3_and != s3_or
    assert s3_and.count("where a and b => expect ok_") == 8
    assert s3_or.count("where a or b => expect ok_") == 8
    assert "NBSP-indented comment" not in s3_and

    # [M4] No quadratic memory amplification on 48 guards x 768 expects (~60 KB) + exact N-1 newline byte cap
    mega_src = (
        'domain mega\n  law l\n    for x in ["a", "b"]\n'
        + "\n".join(f'    where x != "{"g" * 800}_{i:02d}"' for i in range(48))
        + "\n"
        + "\n".join(f'    expect e_{i:03d} = x == "a"' for i in range(768))
    )
    tracemalloc.start()
    try:
        eqs_m4 = _fair_budget_ac_equations({"mega": mega_src}, 3480)
        _, peak_b = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak_b < 1 * 1024 * 1024, f"quadratic memory regression: {peak_b} bytes"
    assert sum(len(ln.encode("utf-8")) + 3 for ln in eqs_m4) <= 3480

    # Exact N-1 newline accounting: summary bytes NEVER exceed raw bytes (including tight ~2.1 KB multi-domain fixture)
    tight_multi = "\n".join(
        f'domain t_{i:02d}\nlaw l\n  for a in [false, true]\n  for b in [false, true]\n  expect res_{i:02d} = a and b'
        for i in range(23)
    )
    assert not tight_multi.endswith("\n") and len(tight_multi.encode("utf-8")) >= 2000
    st_tight = extract_ac_skeleton(tight_multi, allow_file_read=False)["summary_text"]
    assert len(st_tight.encode("utf-8")) <= len(tight_multi.encode("utf-8"))


def test_slice6_r7_m1_to_m4_regressions() -> None:
    import time
    from prism.skeleton_types import estimate_tokens
    from prism.spectrum_mod import _is_basis_copy

    # [M1] Genuine numeric negation (`No 30-day...`, `No 1.5%...`, `No 1:1...`, `No 3–5...`, `No 3—5...`, `No 5_000`, `No 2*3`) is NOT a copy
    for num_basis in (
        "30-day extensions are permitted under the contract.",
        "1.5% surcharges are permitted under the contract.",
        "1:1 meetings are permitted under the contract.",
        "1:N fanouts are permitted under the contract.",
        "3–5 day extensions are permitted under the contract.",
        "3—5 day extensions are permitted under the contract.",
        "3-5 day extensions are permitted under the contract.",
        "5_000 row batches are permitted under the contract.",
        "2*3 grid retries are permitted under the contract.",
    ):
        assert (
            _is_basis_copy(
                num_basis,
                "Blue Science: Measure, verify, test: No " + num_basis,
            )
            is False
        ), num_basis
    assert _is_basis_copy("1.5% surcharges are permitted under the contract.", "**No 1.5%:** surcharges are permitted under the contract.") is False
    assert _is_basis_copy("5 retries allowed.", "Violet Law: No 5 retries allowed.") is False
    assert _is_basis_copy("200ms limit applies.", "Violet Law: No 200ms limit applies.") is False
    # Explicit numbering (`No. 1`, `No #2`, plain `No 1:`, Markdown `**No 1:**`/`**No 1**:`/`__No 1:__`/`__No 1__:`, `` `No 1:` ``, `No 1—Measure`) STILL caught
    for num_copy in (
        "Blue Science No. 1: Measure, verify, test: 30-day extensions are permitted under the contract.",
        "Blue Science No 1: Measure, verify, test: 30-day extensions are permitted under the contract.",
        "Amber Craft No 2) Ship, simplify, fix: 30-day extensions are permitted under the contract.",
        "Magenta Art No 3 - Reframe, unify, zoom out: 30-day extensions are permitted under the contract.",
        "**Blue Science No 1:** Measure, verify, test: 30-day extensions are permitted under the contract.",
        "**Blue Science No 1**: Measure, verify, test: 30-day extensions are permitted under the contract.",
        "__Blue Science No 1:__ Measure, verify, test: 30-day extensions are permitted under the contract.",
        "__Blue Science No 1__: Measure, verify, test: 30-day extensions are permitted under the contract.",
        "`Blue Science No 1:` Measure, verify, test: 30-day extensions are permitted under the contract.",
        "Blue Science No 1—Measure, verify, test: 30-day extensions are permitted under the contract.",
    ):
        assert _is_basis_copy("30-day extensions are permitted under the contract.", num_copy) is True, num_copy
    for short_num in (
        "Blue Science No 1: Measure, verify, test: Drive.",
        "Amber Craft No 2) Ship, simplify, fix: Drive.",
        "Magenta Art No 3 — Reframe, unify, zoom out: Drive.",
        "**Blue Science No 1:** Measure, verify, test: Drive.",
        "**Blue Science No 1**: Measure, verify, test: Drive.",
        "__Amber Craft No 2:__ Ship, simplify, fix: Drive.",
        "__Amber Craft No 2__: Ship, simplify, fix: Drive.",
        "`Magenta Art No 3:` Reframe, unify, zoom out: Drive.",
        "Blue Science No 1—Measure, verify, test: Drive.",
    ):
        assert _is_basis_copy("Drive.", short_num) is True, short_num
    b_consent = "Require explicit owner consent."
    for md_mods in (
        {
            "science": "Blue Science No 1: Measure, verify, test: " + b_consent,
            "craft": "Amber Craft No 2: Ship, simplify, fix: " + b_consent,
            "art": "Magenta Art No 3: Reframe, unify, zoom out: " + b_consent,
        },
        {
            "science": "**Blue Science No 1:** Measure, verify, test: " + b_consent,
            "craft": "**Amber Craft No 2**: Ship, simplify, fix: " + b_consent,
            "art": "__Magenta Art No 3:__ Reframe, unify, zoom out: " + b_consent,
        },
        {
            "science": "Blue Science No 1—Measure, verify, test: " + b_consent,
            "craft": "__Amber Craft No 2__: Ship, simplify, fix: " + b_consent,
            "art": "`Magenta Art No 3:` Reframe, unify, zoom out: " + b_consent,
        },
    ):
        aud_md = audit_modulated_spectrum(
            "Who approves?",
            b_consent,
            stamp_text("Fail closed: enforce mandatory owner authority."),
            extract_implicit_skeleton("Who approves?", basis_answer=b_consent),
            md_mods,
        )
        assert set(aud_md["alignment"]["basis_copy_flags"]) == {"science", "craft", "art"}, md_mods
        assert aud_md["alignment"]["verified_full_spectrum"] is False, md_mods

    # End-to-end genuine numeric-negation modulations MUST remain verified_full_spectrum=True (0 copy FPs)
    for num_b, neg_expr in (
        ("1.5% surcharges are permitted under the contract.", "No 1.5% surcharges are permitted under the contract."),
        ("1:1 meetings are permitted under the contract.", "No 1:1 meetings are permitted under the contract."),
        ("3–5 day extensions are permitted under the contract.", "No 3–5 day extensions are permitted under the contract."),
        ("3—5 day extensions are permitted under the contract.", "No 3—5 day extensions are permitted under the contract."),
        ("1:* relationships are permitted under the contract.", "No 1:* relationships are permitted under the contract."),
        ("1.* releases are permitted under the contract.", "No 1.* releases are permitted under the contract."),
        ("3..5 retries are permitted under the contract.", "No 3..5 retries are permitted under the contract."),
        ("3—5 day extensions are permitted under the contract.", "No 3—**5** day extensions are permitted under the contract."),
        ("1:N fanouts are permitted under the contract.", "No 1:**N** fanouts are permitted under the contract."),
        ("1:* relationships are permitted under the contract.", "**No 1:* relationships are permitted under the contract.**"),
    ):
        assert _is_basis_copy(num_b, "Blue Science: Measure, verify, test: " + neg_expr) is False, neg_expr
        aud_neg = audit_modulated_spectrum(
            "Check contract rule?",
            num_b,
            stamp_text("Fail closed: enforce mandatory owner authority."),
            extract_implicit_skeleton("Check contract rule?", basis_answer=num_b),
            {
                "science": "Blue Science: Measure empirical logs, benchmark latency, verify variance, and test evidence first: " + neg_expr,
                "craft": "Amber Craft: Ship a minimal thin slice, simplify, delete bloat, and build a fast reversible patch now: " + neg_expr,
                "art": "Magenta Art: Zoom out to reframe the metaphor, unify the architecture, and synthesize a higher-order mental model: " + neg_expr,
            },
        )
        assert aud_neg["alignment"]["basis_copy_flags"] == [], (neg_expr, aud_neg["alignment"])
        assert aud_neg["alignment"]["verified_full_spectrum"] is True, (neg_expr, aud_neg["alignment"])

    assert _is_basis_copy("1:* and strict rules apply.", "Blue Science: No 1:* and *strict* rules apply.") is False
    # All balanced Markdown + em-dash numbered label variants MUST be caught as copies
    for fmt_copy in (
        "*Blue Science No 1:* Measure, verify, test: Drive.",
        "_Blue Science No 1:_ Measure, verify, test: Drive.",
        "***Blue Science No 1:*** Measure, verify, test: Drive.",
        "~~Blue Science No 1:~~ Measure, verify, test: Drive.",
        "Blue Science No 1—**Measure**, verify, test: Drive.",
        "Blue Science (No 1.): Measure, verify, test: Drive.",
    ):
        assert _is_basis_copy("Drive.", fmt_copy) is True, fmt_copy

    # Linear O(N) runtime on 8,000 repeated Markdown markers in `_is_basis_copy` (no O(N^2) edge-trim ReDoS!)
    for adv_mod in (
        "**Blue Science No 1" + ("*" * 8000) + ": Measure, verify, test: Drive.",
        "**Blue Science No 1:** " + ("*" * 8000) + " Measure, verify, test: Drive.",
        "**Blue Science No 1" + ("~" * 8000) + ": Measure, verify, test: Drive.",
    ):
        t_md = time.perf_counter()
        _is_basis_copy("Drive.", adv_mod)
        dt_md = time.perf_counter() - t_md
        assert dt_md < 0.05, f"_is_basis_copy ReDoS ({dt_md:.3f}s) on {adv_mod[:40]!r}"

    # [M2] Linear O(N) stripping on 8,000-space comment line (no quadratic ReDoS!)
    wide_comment = "# a" + (" " * 8000) + "b\n"
    redos_src = wide_comment + "domain fast_strip\nlaw l\n  for a in [false, true]\n  expect ok = a\n"
    t0 = time.perf_counter()
    sk_fast = extract_ac_skeleton(redos_src, allow_file_read=False)
    elapsed = time.perf_counter() - t0
    assert sk_fast["mode"] == "prism_ac"
    assert elapsed < 0.25, f"stripping too slow ({elapsed:.3f}s)"

    # [M3] Leading `\u2028` indentation on `where` matches `prism.ac.syntax` (preserves guards!) while keeping interior `\u2028` intact
    def _u2028_indent_contract(op: str) -> str:
        return "\n".join(
            f"domain ls_dom_{i:02d}\n"
            f"  law check_{i:02d}\n"
            f"    for a in [false, true]\n"
            f"    for b in [false, true]\n"
            f'    for pad in ["lane_alpha_01", "lane_beta_02", "lane_gamma_03", "lane_delta_04", "lane_eps_05"]\n'
            f"\u2028where a {op} b\n"
            f'    expect ok_{i:02d} = "first\u2028second" if (a == b) else "no"\n'
            for i in range(8)
        )

    s3a = extract_ac_skeleton(_u2028_indent_contract("and"), allow_file_read=False)["summary_text"]
    s3b = extract_ac_skeleton(_u2028_indent_contract("or"), allow_file_read=False)["summary_text"]
    assert "for pad in" not in s3a and s3a != s3b
    assert s3a.count("where a and b => expect ok_") == 8
    assert s3b.count("where a or b => expect ok_") == 8
    assert '"first\u2028second"' in s3a

    # [M4] Multi-guard first domain (`min_needed > per_eq_slot`) caps at `min_needed` and NEVER starves 11 subsequent domains!
    big_guards = "\n".join(f'    where tag != "{"g" * 300}_{j:02d}"' for j in range(12))
    m4_src = (
        'domain first\n  law l\n    for a in [false, true]\n    for tag in ["ok", "no"]\n'
        f"    where a\n{big_guards}\n    expect ok = a\n"
        + "\n".join(
            f"domain d_{i:02d}\n  law l\n    for a in [false, true]\n    expect ok_{i:02d} = a"
            for i in range(11)
        )
    )
    st4 = extract_ac_skeleton(m4_src, allow_file_read=False)["summary_text"]
    assert estimate_tokens(st4) <= 900
    assert "first: where (a) and " in st4 and "expect ok = a" in st4
    for i in range(11):
        assert f"expect ok_{i:02d} = a" in st4, f"domain d_{i:02d} starved!\n{st4}"


def test_membrane_scope_and_boundary_probes_in_modulation_pipeline(monkeypatch, tmp_path: Path) -> None:
    import prism.spectrum_mod as sm

    pkg = tmp_path / "codec"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "base.py").write_text(
        "from abc import ABC, abstractmethod\n"
        "class BaseCodec(ABC):\n"
        "    @abstractmethod\n"
        "    def _decode(self, payload):\n"
        "        raise NotImplementedError\n"
        "    def dispatch(self, payload):\n"
        "        return self._decode(payload)\n",
        encoding="utf-8",
    )
    (pkg / "shared.py").write_text("SHARED_TABLE = {'ok': 1}\n", encoding="utf-8")
    (pkg / "leaf.py").write_text(
        "from codec.base import BaseCodec\n"
        "from codec.shared import SHARED_TABLE\n"
        "class LeafCodec(BaseCodec):\n"
        "    def _decode(self, payload):\n"
        "        return SHARED_TABLE.get(payload)\n",
        encoding="utf-8",
    )

    seen_prompts: list[str] = []

    def _fake_mod(spec: str, prompt: str, *, timeout_s: int = 90):
        seen_prompts.append(prompt)
        return "agy", "gemini-mock", json.dumps({
            "inferred_ac": "Stakeholders: caller & subclass authors | Invariant: preserve BaseCodec._decode | Premise: input types",
            "membrane_partition": "E_M: BaseCodec.dispatch | dM: preserve BaseCodec._decode signature | I_M: guard non-str payload in LeafCodec._decode",
            "craft": "Keep the patch minimal, reversible, and simple inside LeafCodec._decode.",
            "law": "Fail closed: enforce mandatory contract invariants, preserve BaseCodec._decode ABI, and reject invalid payload types.",
            "art": "Step up one level to unify the framing across BaseCodec and sibling codecs as one shared mental model.",
            "white_light": "Guard invalid payload types surgically inside LeafCodec._decode while preserving BaseCodec._decode ABI.",
            "boundary_probes": [
                "LeafCodec()._decode(None) -> reject or return deterministic sentinel",
                "LeafCodec()._decode(True) -> do not confuse bool with int/str key",
            ],
        })

    monkeypatch.setattr(sm, "invoke_cold_prompt", _fake_mod)
    res = modulate_from_basis(
        "Fix LeafCodec._decode crash on invalid payload",
        "Measure real-world payload metrics and check empirical error bars first.",
        repo_path=tmp_path,
        scope="auto",
    )
    assert len(seen_prompts) == 1
    assert "ARCHITECTURAL MEMBRANE MAP" in seen_prompts[0]
    assert "Scope Mode: SURGICAL" in seen_prompts[0]
    assert "Non-Suppression Rule" in seen_prompts[0]
    assert '"membrane_partition"' in seen_prompts[0]
    assert '"boundary_probes"' in seen_prompts[0]

    assert res["scope"]["scope"] == "surgical"
    assert res["membrane"]["abi_contracts"] == ["BaseCodec._decode"]
    assert "E_M: BaseCodec.dispatch" in res["membrane_partition"]
    assert len(res["boundary_probes"]) == 2
    assert res["pool_spectrum"]["verdict"] == "FULL_SPECTRUM"

    report = format_modulation_report(res)
    assert "Scope       : SURGICAL" in report
    assert "=== MEMBRANE PARTITION (E_M / ∂M / I_M) ===" in report
    assert "=== EXECUTABLE BOUNDARY PROBES (I_M & ∂M) ===" in report
    assert json.loads(json.dumps(_json_safe_result(res)))["scope"]["scope"] == "surgical"

    # Also verify bulleted-string fallback for boundary_probes
    parsed_str = parse_modulation_json(
        json.dumps({"craft": "Ship fast.", "boundary_probes": "- probe one\n2. probe two"}),
        ["craft"],
    )
    assert parsed_str["boundary_probes"] == ["probe one", "probe two"]


def test_prism_cli_reason_membrane_and_scope_flags(monkeypatch, capsys) -> None:
    import prism.spectrum_mod as sm

    try:
        prism_cli.main(["reason", "--help"])
    except SystemExit as exc:
        assert exc.code == 0
    help_txt = capsys.readouterr().out
    assert "--membrane" in help_txt
    assert "--repo" in help_txt
    assert "--scope" in help_txt
    assert "--probes" in help_txt

    def _fake_mod(spec: str, prompt: str, *, timeout_s: int = 90):
        assert "Scope Mode: WIDE" in prompt
        return "claude", "claude-mock", json.dumps({
            "inferred_ac": "Wide migration across subclasses.",
            "membrane_partition": "E_M: shared base | dM: explicit deprecation warning | I_M: leaf edge guard",
            "science": "Measure empirical adoption metrics and benchmark error bars before removing legacy API.",
            "craft": "Ship a clean reversible deprecation flag quickly across call sites.",
            "art": "Step up one level to unify the mental model across all sibling adapters.",
            "white_light": "Run a coordinated wide migration with an explicit deprecation boundary.",
            "boundary_probes": ["Deprecated call emits warning without silent data loss"],
        })

    monkeypatch.setattr(sm, "invoke_cold_prompt", _fake_mod)
    rc = prism_cli.main([
        "reason",
        "Refactor shared base across all subclasses",
        "--basis-text",
        "Fail closed: enforce mandatory contract invariants and never silently break callers.",
        "--membrane",
        "--scope",
        "wide",
        "--json",
    ])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["scope"]["scope"] == "wide"
    assert out["scope"]["overridden"] is True
    assert "E_M: shared base" in out["membrane_partition"]
    assert out["boundary_probes"] == ["Deprecated call emits warning without silent data loss"]


def test_v0261_spectrum_mod_basis_copy_nested_quotes_and_backticks() -> None:
    from prism.spectrum_mod import _is_basis_copy

    b_cons = "Require explicit owner consent."
    # Nested Markdown (`**Blue *Science* No 1**:`) caught on both long & short bases
    assert _is_basis_copy(b_cons, "**Blue *Science* No 1**: Measure, verify, test: " + b_cons) is True
    assert _is_basis_copy("Drive.", "**Blue *Science* No 1**: Measure, verify, test: Drive.") is True
    # Quoted & parenthesized numbered labels caught
    for q_lbl in (
        'Blue Science "No 1": Measure, verify, test: ' + b_cons,
        "“Blue Science No 1”: Measure, verify, test: " + b_cons,
        "Blue Science No 1—“Measure”, verify, test: " + b_cons,
        "Blue Science No 1—(Measure), verify, test: " + b_cons,
    ):
        assert _is_basis_copy(b_cons, q_lbl) is True, q_lbl
    # Backtick code spans (`__name__` vs `name`) and identifier-bounded substrings NEVER falsely match
    assert _is_basis_copy("Use `name`.", "Use `__name__`.") is False
    assert _is_basis_copy("Require `owner_access_key`", "Require `owner_access_key_id`") is False
    assert _is_basis_copy("Require owner_access_key", "Require owner_access_key_id") is False
    # Quoted numeric negations remain False (not misread as numbered labels)
    assert _is_basis_copy("3—5 day extensions are permitted under the contract.", "Blue Science: No 3—“5” day extensions are permitted under the contract.") is False
    assert _is_basis_copy("3—5 day extensions are permitted under the contract.", "Blue Science: No 3—(5) day extensions are permitted under the contract.") is False


def test_v0261_spectrum_mod_round2_m1_m2_m7_m9() -> None:
    import time
    from prism.spectrum_mod import (
        _is_basis_copy,
        _normalize_boundary_probes,
        build_modulation_prompt,
        extract_implicit_skeleton,
        parse_modulation_json,
        stamp_text,
    )

    # M1: O(N) KMP performance on BOTH repetitive & overlapping short-word inputs (must stay << 100 ms!)
    for b_rep, m_rep in (
        ("a " * 16000 + "b", "a " * 32000 + "bc"),
        ("ab " * 16000 + "a", "ab " * 32000),
        ("a" * 5000, "a" * 50000),
    ):
        t0 = time.perf_counter()
        assert _is_basis_copy(b_rep, m_rep) is False
        dt_ms = (time.perf_counter() - t0) * 1000
        assert dt_ms < 150.0, f"_is_basis_copy took {dt_ms:.1f} ms (expected O(N+M) KMP < 150 ms)"

    # M2: cosmetic inline, intraword, and nested Markdown emphasis outside backticks IS caught as a copy
    for emph_mod in (
        "Blue Science: Measure, verify, test: Require **approval**.",
        "Blue Science: Measure, verify, test: Require *approval*.",
        "Blue Science: Measure, verify, test: Require ~~approval~~.",
        "Blue Science: Measure, verify, test: Require ap**prov**al.",
        "Blue Science: Measure, verify, test: Require **approv**al.",
        "Blue Science: Measure, verify, test: **Require *approval***.",
        "Blue Science: Measure, verify, test: ***Require* approval**.",
        "Blue Science: Measure, verify, test: ***Require* *approval***.",
        "Blue Science: Measure, verify, test: ***Require** **approval***.",
    ):
        assert _is_basis_copy("Require approval.", emph_mod) is True, emph_mod
    # Round 5 M5: balanced `**...**` adjacent to digits, colons, and dots IS caught as cosmetic copy!
    for base_s, bold_mod in (
        ("Require 2FA.", "Blue Science: Measure, verify, test: Require 2**FA**."),
        ("Use HTTP2.", "Blue Science: Measure, verify, test: Use **HTTP**2."),
        ("Keep 1:1 meetings.", "Blue Science: Measure, verify, test: Keep 1:**1** meetings."),
        ("Check config.json first.", "Blue Science: Measure, verify, test: Check config.**json** first."),
        ("Require Q42026 approval.", "Blue Science: Measure, verify, test: Require **Q4**2026 approval."),
        ("Use SHA256.", "Blue Science: Measure, verify, test: Use **SHA2**56."),
    ):
        assert _is_basis_copy(base_s, bold_mod) is True, (base_s, bold_mod)
    # Round 6/7/8 M5/M7: integer, fractional, and variable exponentiation (`10**-2 + 10**-3`, `2**3 + 4**5`,
    # `2**.5 + 4**5`, `x**2 + 4**5`) MUST NOT be erased as bold emphasis, including end-to-end `audit_modulated_spectrum`!
    for base_e, mod_e in (
        ("Enforce 10-2 + 10-3 seconds.", "Enforce 10**-2 + 10**-3 seconds."),
        ("Compute 23 + 45.", "Compute 2**3 + 4**5."),
        ("Compute 2.5 + 45.", "Compute 2**.5 + 4**5."),
        ("Compute x2 + 45.", "Compute x**2 + 4**5."),
    ):
        assert _is_basis_copy(base_e, mod_e) is False, (base_e, mod_e)
        exp_aud = audit_modulated_spectrum(
            "What numeric formula applies?",
            base_e,
            stamp_text("Fail closed: enforce mandatory formula contract."),
            extract_implicit_skeleton("What numeric formula applies?", basis_answer=base_e),
            {
                "science": "Blue Science: Measure empirical telemetry logs, benchmark latency, verify variance, and test evidence: " + mod_e,
                "craft": "Amber Craft: Ship a minimal reversible thin slice, simplify the handler, and fix configuration right away: " + mod_e,
                "art": "Magenta Art: Zoom out to reframe the metaphor, unify the timing architecture, and synthesize one mental model: " + mod_e,
            },
        )
        assert exp_aud["alignment"]["basis_copy_flags"] == [], (mod_e, exp_aud["alignment"])
        assert exp_aud["alignment"]["verified_full_spectrum"] is True, (mod_e, exp_aud["alignment"])
    # While backtick code spans stay protected verbatim
    assert _is_basis_copy("Use `name`.", "Use `__name__`.") is False
    assert _is_basis_copy("Require `owner_access_key`", "Require `owner_access_key_id`") is False

    # M7: `include_boundary_probes=False` is strictly honored even with `membrane` active
    q = "Fix empty input handling"
    basis = "Measure baseline failure rates first."
    fp = stamp_text(basis)
    skel = extract_implicit_skeleton(q, basis_answer=basis)
    prompt_no_probes, _ = build_modulation_prompt(
        q,
        basis,
        fp,
        skel,
        membrane={"summary_text": "=== ARCHITECTURAL MEMBRANE MAP ==="},
        scope="auto",
        include_boundary_probes=False,
    )
    assert "membrane_partition" in prompt_no_probes
    assert "boundary_probes" not in prompt_no_probes
    assert "Explicitly requested --scope" not in prompt_no_probes

    # M9: `_normalize_boundary_probes` drops non-str entries (never coerces None -> "None")
    assert _normalize_boundary_probes([None]) == []
    assert _normalize_boundary_probes([None, 123, {"k": "v"}, "", "   ", "edge case 1"]) == ["edge case 1"]

    # M9: `parse_modulation_json` evaluates ALL blocks without early-breaking on a leaner fenced block
    # and ignores trailing malformed/5000-digit integer JSON without raising `ValueError`!
    raw_multi = (
        '```json\n'
        '{"craft": "c1", "law": "l1", "art": "a1", "white_light": "wl1"}\n'
        '```\n'
        'Updated complete answer:\n'
        '```json\n'
        '{"craft": "c2", "law": "l2", "art": "a2", "white_light": "wl2", '
        '"membrane_partition": "E_M|dM|I_M", "boundary_probes": ["probe1"]}\n'
        '```\n'
        '{"giant_int": ' + ("9" * 5000) + '}'
    )
    parsed = parse_modulation_json(raw_multi, ["craft", "law", "art"])
    assert parsed["craft"] == "c2"
    assert parsed["membrane_partition"] == "E_M|dM|I_M"
    assert parsed["boundary_probes"] == ["probe1"]


def test_v0261_spectrum_mod_round9_m4_bold_digits_vs_exponentiation() -> None:
    import time
    from prism.spectrum_mod import _is_basis_copy, _unwrap_inline_markdown

    # Bold-wrapped digits inside/after identifiers & numbers MUST unwrap and be caught as cosmetic basis copies
    for base_s, mod_s in (
        ("Use SHA256 digest.", "Blue Science: Measure, verify, test: Use SHA**256** digest."),
        ("Require Q42026 rollout.", "Blue Science: Measure, verify, test: Require Q**4**2026 rollout."),
        ("Require Q42026 rollout.", "Blue Science: Measure, verify, test: Require **Q4**2026 rollout."),
        ("Use SHA256 digest.", "Blue Science: Measure, verify, test: Use **SHA2**56 digest."),
        ("Require 256 bits.", "Blue Science: Measure, verify, test: Require 2**56** bits."),
        ("Compute 2**3+bold.", "Blue Science: Measure, verify, test: Compute 2**3+**bold**."),
        ("Require (x**2) approval.", "Blue Science: Measure, verify, test: **Require (x**2) approval**."),
        ("Compute 2**3 + 4**5.", "Blue Science: Measure, verify, test: *Compute 2**3 + 4**5*."),
        ("Compute 2**3.", "Blue Science: Measure, verify, test: _Compute 2**3_."),
    ):
        assert _is_basis_copy(base_s, mod_s) is True, (base_s, mod_s)

    # Genuine infix exponentiation (integers, negative exponents, fractional, chained, variable, sentence-end,
    # multiplication+power) MUST stay verbatim and NEVER trigger false basis-copy flags!
    for verbatim in (
        "10**-2 + 10**-3",
        "2**3 + 4**5",
        "2**.5 + 4**5",
        "x**2 + 4**5",
        "2**3**4",
        "2*3**4 + 5*6**7",
        "Notice x**2. And y**3.",
        "2**3_foo_",
        "foo_x**2_bar",
    ):
        assert _unwrap_inline_markdown(verbatim) == verbatim, verbatim
    assert _unwrap_inline_markdown("*2**3*") == "2**3"
    assert _unwrap_inline_markdown("has \x00 NUL and 2**3 + **bold**") == "has \x00 NUL and 2**3 + bold"

    # Zero-backtrack O(N) performance on dense `**` chains & 10,000 exponentiation atoms
    t0 = time.perf_counter()
    _ = _unwrap_inline_markdown("2**3**" * 5000)
    assert (time.perf_counter() - t0) * 1000 < 80.0
    t1 = time.perf_counter()
    _ = _unwrap_inline_markdown("2**3 + " * 10000)
    assert (time.perf_counter() - t1) * 1000 < 150.0


def test_v0261_spectrum_mod_round10_m4a_m4b_m4c_unicode_sci_and_bijective_nul() -> None:
    import time
    import tracemalloc
    from prism.spectrum_mod import _is_basis_copy, _unwrap_inline_markdown

    # M4a: Unicode identifiers (`α**2 + β**3`), scientific notation (`1e3**2 + 4e2**5`), signed/fractional
    # identifier chains (`x**2**-3`, `x**2**.5`), and italic-wrapped exponentiation (`_x**2_`, `*α**2 + β**3*`).
    for verbatim in (
        "α**2 + β**3",
        "1e3**2 + 4e2**5",
        "1e-3**2 + 4e+2**5",
        "2**3e2 + 4**5e-1",
        "x**2**-3",
        "x**2**.5",
        "x**2**+3 + y**4**.5",
        "_x**2 + _y**3",
    ):
        assert _unwrap_inline_markdown(verbatim) == verbatim, verbatim
    assert _unwrap_inline_markdown("_x**2_") == "x**2"
    assert _unwrap_inline_markdown("*α**2 + β**3*") == "α**2 + β**3"
    # Documented disambiguation: `<ident>**<unsigned-int>**<unsigned-int>` (`Q**4**2026`) unwraps as CommonMark bold
    assert _is_basis_copy("Require Q42026 rollout.", "Blue Science: Measure, verify, test: Require Q**4**2026 rollout.") is True
    assert _is_basis_copy("Compute x2-3.", "Compute x**2**-3.") is False

    # M4b: Crafted NUL-bearing sentinel forgeries MUST NEVER raise `IndexError` or silently corrupt text!
    for crafted, expected in (
        ("0\x00**\x001\x00**\x000 + 2**3", "0\x00\x001\x00\x000 + 2**3"),
        ("0\x00**\x000\x00**\x000 + 2**3", "0\x00\x000\x00\x000 + 2**3"),
        ("0\x00**M0;0** + 2**3", "0\x00M0;0 + 2**3"),
        ("0\x00**M999;0** + 2**3", "0\x00M999;0 + 2**3"),
        ("P\x00M0;0 + x**2", "P\x00M0;0 + x**2"),
        ("\x000\x00M0;0 + 2**3", "\x000\x00M0;0 + 2**3"),
        ("\x002**3", "\x002**3"),
        ("0\x00*\x00*M0;0 + 2**3", "0\x00\x00M0;0 + 2**3"),
    ):
        assert _unwrap_inline_markdown(crafted) == expected, crafted
    aud_nul = audit_modulated_spectrum(
        "Check formula?",
        "0\x00**\x001\x00**\x000 + 2**3",
        stamp_text("Fail closed: enforce mandatory formula contract."),
        extract_implicit_skeleton("Check formula?", basis_answer="0\x00**\x001\x00**\x000 + 2**3"),
        {"science": "Measure empirical telemetry logs: 0\x00**\x001\x00**\x000 + 2**3"},
    )
    assert "alignment" in aud_nul

    # M4c: Strictly O(N) time & memory on dense NUL + exponentiation inputs (was 3,815 ms / 61.71 MiB at N=4000!)
    tracemalloc.start()
    t0 = time.perf_counter()
    big_nul = "\x00" * 4000 + "2**3 + " * 4000
    assert _unwrap_inline_markdown(big_nul) == big_nul
    dt_nul = (time.perf_counter() - t0) * 1000
    _, peak_nul = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert dt_nul < 150.0 and peak_nul < 5_000_000, (dt_nul, peak_nul)


def test_v0261_spectrum_mod_round11_m4a_linear_underscore_identifiers() -> None:
    import time
    from prism.spectrum_mod import _unwrap_inline_markdown

    # Leading Markdown emphasis underscores unwrap cleanly while internal underscores stay verbatim
    for inp, exp in (
        ("_x**2_", "x**2"),
        ("__x**2__", "x**2"),
        ("___x**2___", "x**2"),
        ("_2**3_", "2**3"),
        ("**_x**2_**", "x**2"),
        ("_SHA**256**_", "SHA256"),
        ("foo_x**2_bar", "foo_x**2_bar"),
        ("2**3_foo_", "2**3_foo_"),
        ("_x**2 + _y**3", "_x**2 + _y**3"),
        ("**x**2", "x2"),
    ):
        assert _unwrap_inline_markdown(inp) == exp, inp

    # Strictly O(N) on underscore-heavy identifiers (`"a_"*4000 + "a + 2**3"`, was 72.7 ms at N=4000 / 281.5 ms at N=8000!)
    txt4k = "a_" * 4000 + "a + 2**3"
    t0 = time.perf_counter()
    assert _unwrap_inline_markdown(txt4k) == txt4k
    dt4k = (time.perf_counter() - t0) * 1000
    assert dt4k < 25.0, dt4k

    # Round 12 M6: Underscore digit separators (`1_000**2 + 2_000**2`, `1_000**2**3`), 4+ leading underscores
    # (`____x**2**-3`), and strictly O(N) performance on `"_"*8000 + "x"` & `"1_"*4000 + "1"`!
    for verbatim in (
        "1_000**2 + 2_000**2",
        "1_000**2**3",
        "1_000.5_0**2_0 + 1e1_0**2",
        "____x**2**-3",
    ):
        assert _unwrap_inline_markdown(verbatim) == verbatim, verbatim
    assert _unwrap_inline_markdown("1_000**2_000**") == "1_0002_000"
    for linear_s in ("_" * 8000 + "x + 2**3", "1_" * 4000 + "1 + 2**3"):
        t_lin = time.perf_counter()
        assert _unwrap_inline_markdown(linear_s) == linear_s
        assert (time.perf_counter() - t_lin) * 1000 < 25.0
