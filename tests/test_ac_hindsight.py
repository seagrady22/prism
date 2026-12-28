"""Tests for Slice 2: compounding hindsight scar ledger, pre-flight advisor & harvester."""
from __future__ import annotations

import ast
import json
import math
import os
from pathlib import Path
import stat
import pytest

from prism.ac import (
    BUILTIN_SCARS,
    advise_ac,
    cli,
    format_harvest_report,
    harvest_patterns,
    load_ledger,
    record_scar,
    verify_scar,
)
from prism.ac.hindsight import (
    ADVICE_SCHEMA,
    MAX_LEDGER_BYTES,
    MAX_LEDGER_SCARS,
    MAX_RECORD_BYTES,
    SCAR_SCHEMA,
    VALID_DOCTOR_CODES,
    _compute_scar_sha256,
    _est_tokens,
)


BAD_INERT = """\
domain demo_inert
  law check
    for a in [false, true]
    for dead_flag in [false, true]
    expect out = a
"""

GOOD_INERT = """\
domain demo_inert
  law check
    for a in [false, true]
    for b in [false, true]
    expect out = "both" if (a and b) else ("a_only" if a else ("b_only" if b else "none"))
"""

BAD_SYNTAX = """\
domain demo_float
  law check
    for x in [1, 2]
    expect y = 0.5
"""

GOOD_SYNTAX = """\
domain demo_float
  law check
    for a in [false, true]
    for b in [false, true]
    expect y = "both" if (a and b) else ("a_only" if a else ("b_only" if b else "none"))
"""


# ---------------------------------------------------------------------------
# 1. Built-in Scar Catalog Self-Verification
# ---------------------------------------------------------------------------

def test_all_builtin_scars_pass_verify_scar_and_have_unique_ids_and_hashes():
    assert len(BUILTIN_SCARS) == 32
    ids = [sc["id"] for sc in BUILTIN_SCARS]
    shas = [sc["sha256"] for sc in BUILTIN_SCARS]
    assert len(ids) == len(set(ids))
    assert len(shas) == len(set(shas))
    assert "DISJOINT_GRAB_BAG_DOMAIN" in VALID_DOCTOR_CODES

    mechanizable = 0
    epistemic = 0
    for sc in BUILTIN_SCARS:
        res = verify_scar(sc)
        assert res["ok"] is True, f"Built-in scar {sc['id']} failed verify_scar: {res['errors']}"
        if sc["doctor_code"] is not None:
            mechanizable += 1
            assert sc["doctor_code"] in res["bad_codes"]
            assert sc["doctor_code"] not in res["good_codes"]
        else:
            epistemic += 1
    assert mechanizable == 14
    assert epistemic == 18
    gb_sc = next(sc for sc in BUILTIN_SCARS if sc["id"] == "disjoint_grab_bag_domain")
    assert gb_sc["doctor_code"] == "DISJOINT_GRAB_BAG_DOMAIN"
    wave2_ids = {
        "conference_flip_unsat_and_zero_ttl_clause",
        "tutorial_subset_class_drop_and_mnar_missingness",
        "initial_ramp_min_trap_and_stale_prose",
        "five_digit_catalog_wall_and_silent_zero_fallback",
        "ieee754_ulp_swallowed_slope_and_spice_unit_trap",
        "omitted_zero_divisor_and_unfloored_quota_bug",
        "inline_markers_headerless_nan_csvs_and_silent_graph_drops",
    }
    assert wave2_ids.issubset(set(ids))
    wave3_ids = {
        "pbdb_taxonomic_tree_split_and_stage_straddle",
        "raw_vs_canonical_and_antipodal_serial_order",
        "silent_api_query_drop_and_page1_relevance_inversion",
        "existential_import_empty_term_collapse",
        "geodesy_elevation_drop_int32_epoch_and_antimeridian",
    }
    assert wave3_ids.issubset(set(ids))
    from prism.ac.hindsight import VALID_TOPOLOGIES

    for topo in sorted(VALID_TOPOLOGIES):
        adv = advise_ac(topology=topo)
        assert adv["est_tokens"] <= 450, f"advise_ac({topo}) exceeded 450 tokens: {adv['est_tokens']}"


def test_verify_scar_catches_broken_and_tampered_scars():
    sample = dict(BUILTIN_SCARS[0])
    # Tampered sha256 fails closed
    bad_sha = dict(sample, sha256="0" * 64)
    r_sha = verify_scar(bad_sha)
    assert r_sha["ok"] is False and any("sha256 mismatch" in e for e in r_sha["errors"])

    # Extra disallowed key fails closed
    extra_key = dict(sample, unexpected="boom")
    r_extra = verify_scar(extra_key)
    assert r_extra["ok"] is False and any("extra key" in e for e in r_extra["errors"])

    # Bad snippet that does NOT trigger claimed doctor_code fails closed
    wrong_code = dict(sample, doctor_code="HEADROOM_WARNING")
    wrong_code["sha256"] = _compute_scar_sha256(wrong_code)
    r_wrong = verify_scar(wrong_code)
    assert r_wrong["ok"] is False and any("did not trigger" in e for e in r_wrong["errors"])

    # Good snippet with FAIL finding fails closed
    broken_good = dict(sample, good_ac=BAD_SYNTAX)
    broken_good["sha256"] = _compute_scar_sha256(broken_good)
    r_good = verify_scar(broken_good)
    assert r_good["ok"] is False and any("FAIL finding" in e for e in r_good["errors"])

    # doctor_code set without bad_ac/good_ac fails closed
    no_snips = dict(sample, bad_ac=None, good_ac=None)
    no_snips["sha256"] = _compute_scar_sha256(no_snips)
    r_ns = verify_scar(no_snips)
    assert r_ns["ok"] is False


# ---------------------------------------------------------------------------
# 2. Pre-Flight Advisor (`advise_ac`) + Token Budget + Live Draft Ranking
# ---------------------------------------------------------------------------

def test_advise_ac_default_token_budget_and_determinism():
    r1 = advise_ac()
    r2 = advise_ac()
    assert r1 == r2
    assert r1["schema"] == ADVICE_SCHEMA
    assert r1["est_tokens"] <= 450
    assert r1["est_tokens"] == _est_tokens(r1["card_text"])
    assert r1["est_tokens"] >= math.ceil(len(r1["card_text"].encode("utf-8")) / 4.0)
    assert 1 <= len(r1["scars"]) <= 7
    assert "PRISM AC HINDSIGHT" in r1["card_text"]

    # Tight budget never exceeds max_tokens and never cuts mid-line
    tight = advise_ac(max_tokens=90)
    assert tight["est_tokens"] <= 90
    assert tight["card_text"].endswith("\n")

    # Hyphen and short topology aliases normalize cleanly
    assert advise_ac(topology="bool-cube")["inferred_topology"] == "bool_cube"
    assert advise_ac(topology="knowledge")["inferred_topology"] == "knowledge_contract"
    assert advise_ac(topology="dispatch")["inferred_topology"] == "categorical_dispatch"

    with pytest.raises(ValueError, match="unknown topology"):
        advise_ac(topology="nonexistent_topo")


def test_advise_ac_ranks_live_draft_catches_first_and_scopes_domain():
    rep = advise_ac(text=BAD_INERT)
    assert "INERT_AXIS" in rep["active_codes"]
    assert rep["scars"][0]["doctor_code"] == "INERT_AXIS"

    # Multi-domain draft with --domain selects that domain's topology, not multi_domain
    multi = (
        "domain knowledge_part\n"
        "  law k\n"
        "    for a in [false, true]\n"
        "    for b in [false, true]\n"
        '    expect out = "historical_yes" if (a and b) else "counterfactual_no"\n'
        "\n"
        "domain math_part\n"
        "  law m\n"
        "    for x in [1, 2, 3, 4]\n"
        "    expect y = x * 2\n"
    )
    rep_k = advise_ac(text=multi)
    assert rep_k["inferred_topology"] == "knowledge_contract"
    rep_m = advise_ac(text=multi, domain="math_part")
    assert rep_m["inferred_topology"] == "numeric_law"


# ---------------------------------------------------------------------------
# 3. Round-Trip `record_scar` -> `load_ledger` -> `advise_ac` + Idempotency
# ---------------------------------------------------------------------------

def test_record_scar_roundtrip_idempotent_dedup_and_surfaces_in_advise(tmp_path):
    ledger = tmp_path / "team_scars.jsonl"
    res1 = record_scar(
        before_text=BAD_INERT,
        after_text=GOOD_INERT,
        title="Custom dead flag in access gate",
        preflight_rule="Drop dead flags or branch on every declared input axis before merging.",
        ledger_path=ledger,
        tags=["access-gate", "inert"],
        provenance="local/test-run",
    )
    assert res1["recorded"] is True
    assert res1["duplicate"] is False
    assert res1["scar"]["schema"] == SCAR_SCHEMA
    assert res1["scar"]["doctor_code"] == "INERT_AXIS"
    assert "INERT_AXIS" in res1["delta"]["cleared_codes"]
    assert "### Prism `.ac` Hindsight Scar" in res1["pr_snippet"]
    assert ledger.exists()
    if os.name == "posix":
        assert stat.S_IMODE(ledger.stat().st_mode) == 0o600

    # Duplicate record is idempotent, does NOT touch disk mtime, and returns persisted metadata (#50 #8)
    mtime_before = ledger.stat().st_mtime_ns
    content_before = ledger.read_bytes()
    res2 = record_scar(
        before_text=BAD_INERT,
        after_text=GOOD_INERT,
        scar_id=res1["scar"]["id"],
        title="Different caller title should not override persisted",
        preflight_rule="Drop dead flags or branch on every declared input axis before merging.",
        ledger_path=ledger,
        tags=["other-tag"],
        provenance="different/provenance-wording",
    )
    assert res2["recorded"] is False
    assert res2["duplicate"] is True
    assert res2["scar"]["title"] == "Custom dead flag in access gate"
    assert res2["scar"]["provenance"] == "local/test-run"
    assert res2["scar"]["tags"] == ["access-gate", "inert"]
    assert "local/test-run" in res2["pr_snippet"]
    assert ledger.read_bytes() == content_before
    assert ledger.stat().st_mtime_ns == mtime_before

    # Load ledger and verify the recorded scar passes verify_scar()
    loaded = load_ledger(ledger)
    assert len(loaded) == 1
    assert verify_scar(loaded[0])["ok"] is True

    # Advise with --ledger surfaces the new team scar AHEAD of built-ins on tie!
    adv = advise_ac(text=BAD_INERT, ledger_path=ledger)
    assert adv["scars"][0]["id"] == res1["scar"]["id"]


def test_record_scar_invariants_gained_passes_verify_and_epistemic_allow_unverified(tmp_path):
    ledger = tmp_path / "inv_scars.jsonl"
    before_inv = """\
domain balance
  law conserve
    for a in [1, 2, 3, 4]
    for b in [1, 2, 3]
    expect left = a + b
"""
    after_inv = """\
domain balance
  law conserve
    for a in [1, 2, 3, 4]
    for b in [1, 2, 3]
    expect left = a + b
    expect right = 10 - (a + b)
"""
    res = record_scar(
        before_text=before_inv,
        after_text=after_inv,
        title="Add conserved complement output",
        preflight_rule="Emit both sides of a conserved quantity so Prism verifies the affine conservation invariant.",
        ledger_path=ledger,
    )
    assert res["recorded"] is True
    assert res["delta"]["invariants_gained"]
    assert verify_scar(res["scar"])["ok"] is True

    # Epistemic catch with allow_unverified=True stores null snippets and verifies cleanly
    before_ep = """\
domain hist
  law l1
    for a in [false, true]
    for b in [false, true]
    expect out = "yes" if (a and b) else "no"
"""
    after_ep = """\
domain hist
  law l1
    for a in [false, true]
    for b in [false, true]
    expect out = "historical_yes" if (a and b) else "counterfactual_no"
"""
    with pytest.raises(ValueError, match="no measurable improvement"):
        record_scar(
            before_text=before_ep,
            after_text=after_ep,
            title="Prefix counterfactual cells",
            preflight_rule="Prefix non-attested cells counterfactual_.",
            ledger_path=ledger,
        )
    res_ep = record_scar(
        before_text=before_ep,
        after_text=after_ep,
        title="Prefix counterfactual cells",
        preflight_rule="Prefix non-attested cells counterfactual_.",
        ledger_path=ledger,
        allow_unverified=True,
    )
    assert res_ep["recorded"] is True
    assert res_ep["scar"]["bad_ac"] is None
    assert verify_scar(res_ep["scar"])["ok"] is True

    # Fixing a syntax FAIL into a clean closed contract succeeds and verifies cleanly
    res_syn = record_scar(
        before_text=BAD_SYNTAX,
        after_text=GOOD_SYNTAX,
        title="Replace float 0.5 with clean closed gate",
        preflight_rule="Avoid float literals and keep discrete domains closed.",
        ledger_path=ledger,
    )
    assert res_syn["recorded"] is True
    assert res_syn["scar"]["doctor_code"] == "SYNTAX_FIX"
    assert verify_scar(res_syn["scar"])["ok"] is True


def test_slice2_round1_dhspl_regressions(tmp_path, capsys):
    # #50 #1: Concurrent writers to the same ledger lose zero scars under directory flock
    from concurrent.futures import ThreadPoolExecutor

    conc_ledger = tmp_path / "concurrent.jsonl"

    def _write_idx(i: int):
        b = f"domain d_{i}\n  law l\n    for a in [false, true]\n    for dead_{i} in [false, true]\n    expect out = a\n"
        g = f'domain d_{i}\n  law l\n    for a in [false, true]\n    for b in [false, true]\n    expect out = "ab" if (a and b) else ("a" if a else ("b" if b else "n"))\n'
        return record_scar(
            before_text=b,
            after_text=g,
            scar_id=f"conc_scar_{i}",
            title=f"Concurrent scar {i}",
            preflight_rule=f"Check axis {i} flips outputs.",
            ledger_path=conc_ledger,
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_write_idx, range(12)))
    assert all(r["recorded"] is True for r in results)
    assert len(load_ledger(conc_ledger)) == 12

    # #50 #2: SYNTAX_FIX replacement that introduces WARN/empty-space holes fails closed in record_scar & verify_scar
    holey_after = (
        "domain demo_float\n"
        "  law a\n    for x in [true]\n    for y in [false, true]\n    expect out = \"yes\"\n"
        "  law b\n    for x in [false]\n    for y in [false]\n    expect out = \"no\"\n"
    )
    with pytest.raises(ValueError, match="0 discrete/structural WARNs"):
        record_scar(
            before_text=BAD_SYNTAX,
            after_text=holey_after,
            title="Bad syntax fix with holes",
            preflight_rule="Fix floats without leaving holes.",
            ledger_path=tmp_path / "rej.jsonl",
        )
    bad_syn_scar = dict(BUILTIN_SCARS[8], bad_ac=BAD_SYNTAX, good_ac=holey_after)
    bad_syn_scar["sha256"] = _compute_scar_sha256(bad_syn_scar)
    assert verify_scar(bad_syn_scar)["ok"] is False

    # #50 #3: Ledger scar ranks #1 ahead of built-ins even when failing draft yields inferred_topology == "all"
    float_ledger = tmp_path / "float_scar.jsonl"
    record_scar(
        before_text=BAD_SYNTAX,
        after_text=GOOD_SYNTAX,
        scar_id="no_floats",
        topology="numeric_law",
        title="No floats in .ac",
        preflight_rule="Never write decimal floats in .ac expressions.",
        ledger_path=float_ledger,
    )
    adv_f = advise_ac(text=BAD_SYNTAX, ledger_path=float_ledger)
    assert adv_f["inferred_topology"] == "all"
    assert adv_f["scars"][0]["id"] == "no_floats"

    # #50 #4: Deleting a broken domain does NOT count as repairing it
    two_dom_bad = GOOD_INERT + "\n" + BAD_INERT.replace("domain demo_inert", "domain broken_second")
    with pytest.raises(ValueError, match="dropped domain"):
        record_scar(
            before_text=two_dom_bad,
            after_text=GOOD_INERT,
            title="Delete broken domain",
            preflight_rule="Fix domains rather than deleting them.",
            ledger_path=tmp_path / "drop.jsonl",
        )

    # #50 #5: advise_ac(text=..., domain="nonexistent") fails closed (and CLI exits 1)
    with pytest.raises(ValueError, match="not found"):
        advise_ac(text=GOOD_INERT, domain="nonexistent")
    good_f = tmp_path / "g.ac"
    good_f.write_text(GOOD_INERT, encoding="utf-8")
    assert cli.main(["advise", "--file", str(good_f), "--domain", "nonexistent"]) == 1
    assert "not found" in capsys.readouterr().err

    # #50 #6: ASCII control / ANSI ESC injection fails closed in load_ledger & verify_scar
    ansi_scar = dict(BUILTIN_SCARS[-1], id="ansi_evil", title="Evil \x1b[31mRED\x1b[0m")
    ansi_scar["sha256"] = _compute_scar_sha256(ansi_scar)
    assert verify_scar(ansi_scar)["ok"] is False
    ansi_file = tmp_path / "ansi.jsonl"
    ansi_file.write_text(json.dumps(ansi_scar) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="title"):
        load_ledger(ansi_file)

    # #50 #7: CRLF / BOM inside ledger bad_ac/good_ac fails closed
    crlf_scar = dict(BUILTIN_SCARS[0], bad_ac=BUILTIN_SCARS[0]["bad_ac"].replace("\n", "\r\n"))
    crlf_scar["sha256"] = _compute_scar_sha256(crlf_scar)
    assert verify_scar(crlf_scar)["ok"] is False
    bom_scar = dict(BUILTIN_SCARS[0], good_ac="\ufeff" + BUILTIN_SCARS[0]["good_ac"])
    bom_scar["sha256"] = _compute_scar_sha256(bom_scar)
    assert verify_scar(bom_scar)["ok"] is False

    # #50 #9: UTF-8 byte token ceiling prevents multi-byte emoji from bypassing max_tokens
    emoji_ledger = tmp_path / "emoji.jsonl"
    emoji_scar = dict(
        BUILTIN_SCARS[-1],
        id="emoji_rule",
        topology="all",
        preflight_rule="😀" * 80,  # 80 code points = 320 UTF-8 bytes (80 tokens > 64)
    )
    emoji_scar["sha256"] = _compute_scar_sha256(emoji_scar)
    emoji_ledger.write_text(json.dumps(emoji_scar, ensure_ascii=True) + "\n", encoding="utf-8")
    adv_em = advise_ac(ledger_path=emoji_ledger, max_tokens=64)
    assert adv_em["est_tokens"] <= 64
    assert math.ceil(len(adv_em["card_text"].encode("utf-8")) / 4.0) <= 64
    assert all(s["id"] != "emoji_rule" for s in adv_em["scars"])


def test_slice2_round2_dhspl_regressions(tmp_path, monkeypatch):
    # #52 #1a: Numeric SYNTAX_FIX (`0.5` -> exact rational `(1/2) * x + z`) IS allowed despite continuous numeric probes
    num_good = (
        "domain demo_float\n"
        "  law check\n"
        "    for x in [1, 2, 3]\n"
        "    for z in [1, 2]\n"
        "    expect y = (1/2) * x + z\n"
    )
    num_ledger = tmp_path / "num_syn.jsonl"
    res_num = record_scar(
        before_text=BAD_SYNTAX,
        after_text=num_good,
        title="Numeric float to rational",
        preflight_rule="Rewrite decimal floats like 0.5 as exact rationals (1/2).",
        ledger_path=num_ledger,
    )
    assert res_num["recorded"] is True
    assert res_num["scar"]["doctor_code"] == "SYNTAX_FIX"
    assert verify_scar(res_num["scar"])["ok"] is True

    # #52 #1b: verify_scar rejects warning/hole regressions when before_fail == 0 AND post-FAIL discrete holes when doctor_code=None
    comp_bad = (
        "domain trade\n"
        "  law c\n    for a_or_b in [false, true]\n    for y in [false, true]\n"
        '    expect out = "ab" if (a_or_b and y) else ("a" if a_or_b else ("b" if y else "n"))\n'
    )
    holey_same = (
        "domain trade\n"
        "  law a\n    for x in [true]\n    for y in [false, true]\n    expect out = \"yes\"\n"
        "  law b\n    for x in [false]\n    for y in [false]\n    expect out = \"no\"\n"
    )
    reg_scar = dict(BUILTIN_SCARS[4], doctor_code="COMPOUND_AXIS_NAME", bad_ac=comp_bad, good_ac=holey_same)
    reg_scar["sha256"] = _compute_scar_sha256(reg_scar)
    assert verify_scar(reg_scar)["ok"] is False

    none_post_fail = dict(BUILTIN_SCARS[-1], id="none_post_fail", doctor_code=None, bad_ac=BAD_SYNTAX, good_ac=holey_same)
    none_post_fail["sha256"] = _compute_scar_sha256(none_post_fail)
    assert verify_scar(none_post_fail)["ok"] is False

    # #52 #3: allow_unverified=True with renamed domain downgrades to epistemic record so hindsight verify stays green
    renamed_good = GOOD_INERT.replace("domain demo_inert", "domain renamed_dom")
    ep_ledger = tmp_path / "allow_unv.jsonl"
    res_unv = record_scar(
        before_text=BAD_INERT,
        after_text=renamed_good,
        title="Renamed domain manual scar",
        preflight_rule="Keep domain names consistent during refactors.",
        ledger_path=ep_ledger,
        allow_unverified=True,
    )
    assert res_unv["recorded"] is True
    assert res_unv["scar"]["doctor_code"] is None and res_unv["scar"]["bad_ac"] is None
    assert res_unv["delta"]["verified"] is False
    assert "Unverified Delta (epistemic)" in res_unv["pr_snippet"]
    assert "Verified Delta" not in res_unv["pr_snippet"]
    assert verify_scar(res_unv["scar"])["ok"] is True

    # #100: allow_unverified=True MUST preserve verifiable snippets when chosen_code is None (e.g. 2->1 HEADROOM_WARNING)
    headroom_sc = next(sc for sc in BUILTIN_SCARS if sc["id"] == "expr_headroom_ternary_bloat")
    hd_bad_a = headroom_sc["bad_ac"]
    hd_good_a = headroom_sc["good_ac"]
    assert hd_bad_a is not None and hd_good_a is not None
    hd_bad_b = hd_bad_a.replace("domain ", "domain second_", 1)
    res_part = record_scar(
        before_text=hd_bad_a + "\n" + hd_bad_b,
        after_text=hd_good_a + "\n" + hd_bad_b,
        scar_id="partial_headroom_fix",
        title="Partial headroom fix across two domains",
        preflight_rule="Split long expect expressions even when fixing one domain at a time.",
        ledger_path=ep_ledger,
        allow_unverified=True,
    )
    assert res_part["recorded"] is True
    assert res_part["scar"]["doctor_code"] is None
    assert res_part["scar"]["bad_ac"] is not None and res_part["scar"]["good_ac"] is not None
    assert res_part["delta"]["verified"] is True
    assert "Verified Delta:" in res_part["pr_snippet"]
    assert verify_scar(res_part["scar"])["ok"] is True
    assert all(verify_scar(sc)["ok"] for sc in load_ledger(ep_ledger))

    # #52 #4: Lone Unicode surrogate fails closed in validation & load_ledger
    surr_scar = dict(BUILTIN_SCARS[-1], id="surr_bad", preflight_rule="bad \ud800 surrogate")
    surr_scar["sha256"] = _compute_scar_sha256(surr_scar)
    assert verify_scar(surr_scar)["ok"] is False
    surr_file = tmp_path / "surr.jsonl"
    surr_file.write_text('{"schema":"prism-ac-scar-v1","preflight_rule":"\\ud800"}\n', encoding="utf-8")
    with pytest.raises(ValueError):
        load_ledger(surr_file)

    # #52 #5: Deeply nested JSON line raises clean ValueError (never uncaught RecursionError on Py 3.10-3.15)
    nest_file = tmp_path / "nested.jsonl"
    nest_file.write_text(("[" * 2000) + ("]" * 2000) + "\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_ledger(nest_file)

    def _raise_rec(_line: str):
        raise RecursionError("maximum recursion depth exceeded")

    monkeypatch.setattr("prism.ac.hindsight._strict_json_loads", _raise_rec)
    with pytest.raises(ValueError, match="invalid JSON"):
        load_ledger(nest_file)


def test_slice2_round3_dhspl_regressions(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import errno
    import threading
    import time
    import prism.ac.hindsight as hs

    # #56 #2: Verify POSIX dir-fd pinning is genuinely active on macOS/Linux (not silently False!)
    if os.name == "posix":
        assert hs._SUPPORTS_DIR_FD is True

    # #66: Zero lockfiles created on POSIX — even while lock is actively held and after writes!
    clean_dir = tmp_path / "zero_lockfiles"
    clean_dir.mkdir()
    if os.name == "posix":
        with hs._ledger_dir_lock(clean_dir):
            assert list(clean_dir.iterdir()) == []
    colliding_name = clean_dir / ".ac_scars.lock"
    res_col = record_scar(
        before_text=BAD_INERT,
        after_text=GOOD_INERT,
        title="Dot-lock ledger filename safe",
        preflight_rule="Use kernel directory locking so zero lockfiles exist on POSIX.",
        ledger_path=colliding_name,
    )
    assert res_col["recorded"] is True
    assert colliding_name.exists() and len(load_ledger(colliding_name)) == 1
    if os.name == "posix":
        assert [p.name for p in clean_dir.iterdir()] == [".ac_scars.lock"]

    # #66: Reserved Windows lock filename (.prism_ac_ledger.ac_lock) rejected case- & Unicode-insensitively
    for bad_name in (
        ".prism_ac_ledger.ac_lock",
        ".PRISM_AC_LEDGER.AC_LOCK",
        ".Prism_Ac_Ledger.ac_lock",
        "..",
    ):
        with pytest.raises(ValueError, match="invalid ledger filename"):
            record_scar(
                before_text=BAD_INERT,
                after_text=GOOD_INERT,
                title="Reserved lock filename",
                preflight_rule="Reject reserved Windows lock filename case-insensitively.",
                ledger_path=tmp_path / bad_name,
            )

    # #66: NFC vs NFD concurrent writes serialize cleanly on macOS APFS (zero lost updates, zero lockfiles)
    unicode_dir = tmp_path / "unicode_race"
    unicode_dir.mkdir()
    nfc_path = unicode_dir / "caf\u00e9.jsonl"
    nfd_path = unicode_dir / "cafe\u0301.jsonl"

    def _unicode_write(i: int):
        b = f"domain ud_{i}\n  law l\n    for a in [false, true]\n    for dead_{i} in [false, true]\n    expect out = a\n"
        g = f'domain ud_{i}\n  law l\n    for a in [false, true]\n    for b in [false, true]\n    expect out = "ab" if (a and b) else ("a" if a else ("b" if b else "n"))\n'
        target = nfc_path if (i % 2 == 0) else nfd_path
        return record_scar(
            before_text=b,
            after_text=g,
            scar_id=f"unicode_scar_{i}",
            title=f"Unicode scar {i}",
            preflight_rule=f"Unicode rule {i}.",
            ledger_path=target,
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        u_results = list(pool.map(_unicode_write, range(8)))
    assert all(r["recorded"] is True for r in u_results)
    if nfc_path.exists() and nfd_path.exists() and os.path.samefile(nfc_path, nfd_path):
        assert len(load_ledger(nfc_path)) == 8
        if os.name == "posix":
            assert len(list(unicode_dir.iterdir())) == 1
    else:
        total_u = len(load_ledger(nfc_path, allow_missing=True)) + len(load_ledger(nfd_path, allow_missing=True))
        assert total_u == 8
        if os.name == "posix":
            assert len(list(unicode_dir.iterdir())) == 2

    # #66 & #69: Real kernel flock(dir_fd) contention + ENOSYS fail-closed default & allow_unlocked=True opt-in
    if os.name == "posix" and hs.fcntl is not None:
        contend_dir = tmp_path / "contend_dir"
        contend_dir.mkdir()
        ext_fd = os.open(
            os.fspath(contend_dir),
            os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_DIRECTORY", 0),
        )
        flocked_ext = False
        try:
            try:
                hs.fcntl.flock(ext_fd, hs.fcntl.LOCK_EX | hs.fcntl.LOCK_NB)
                flocked_ext = True
            except OSError as exc:
                if exc.errno != errno.ENOSYS:
                    raise

            if flocked_ext:
                # Holding kernel lock externally causes _ledger_dir_lock to time out cleanly
                with pytest.raises(ValueError, match="timed out waiting for ledger directory lock"):
                    with hs._ledger_dir_lock(contend_dir, timeout=0.08):
                        pass

                # Releasing external lock from another thread unblocks waiter cleanly
                def _release_soon() -> None:
                    time.sleep(0.04)
                    hs.fcntl.flock(ext_fd, hs.fcntl.LOCK_UN)

                t = threading.Thread(target=_release_soon, daemon=True)
                t.start()
                with hs._ledger_dir_lock(contend_dir, timeout=2.0) as (dfd, pid_pair):
                    assert dfd is not None and pid_pair is not None
                t.join(timeout=2.0)
                flocked_ext = False
        finally:
            if flocked_ext:
                try:
                    hs.fcntl.flock(ext_fd, hs.fcntl.LOCK_UN)
                except OSError:
                    pass
            os.close(ext_fd)

        # #69 #1: ENOSYS fails closed by default; allow_unlocked=True bypasses ONLY ENOSYS (never EOPNOTSUPP)
        mock_dir = tmp_path / "mock_lock"
        mock_dir.mkdir()

        def _raise_enosys(_fd: int, _op: int) -> None:
            raise OSError(errno.ENOSYS, "Function not implemented")

        def _raise_eopnotsupp(_fd: int, _op: int) -> None:
            raise OSError(errno.EOPNOTSUPP, "Operation not supported")

        with monkeypatch.context() as mp:
            mp.setattr(hs.fcntl, "flock", _raise_enosys)
            with pytest.raises(ValueError, match="cannot lock ledger directory"):
                record_scar(
                    before_text=BAD_INERT,
                    after_text=GOOD_INERT,
                    title="ENOSYS default fail closed",
                    preflight_rule="Fail closed on ENOSYS by default.",
                    ledger_path=mock_dir / "enosys_default.jsonl",
                )
            res_unlk = record_scar(
                before_text=BAD_INERT,
                after_text=GOOD_INERT,
                title="ENOSYS explicit opt-in",
                preflight_rule="Allow explicit single-writer opt-in on ENOSYS.",
                ledger_path=mock_dir / "enosys_optin.jsonl",
                allow_unlocked=True,
            )
            assert res_unlk["recorded"] is True
            assert [p.name for p in mock_dir.iterdir()] == ["enosys_optin.jsonl"]

        with monkeypatch.context() as mp:
            mp.setattr(hs.fcntl, "flock", _raise_eopnotsupp)
            with pytest.raises(ValueError, match="cannot lock ledger directory"):
                record_scar(
                    before_text=BAD_INERT,
                    after_text=GOOD_INERT,
                    title="EOPNOTSUPP never bypassed",
                    preflight_rule="Never bypass non-ENOSYS flock errors even with allow_unlocked.",
                    ledger_path=mock_dir / "eopnotsupp.jsonl",
                    allow_unlocked=True,
                )

        with pytest.raises(ValueError, match="allow_unlocked must be a boolean"):
            record_scar(
                before_text=BAD_INERT,
                after_text=GOOD_INERT,
                title="Bad allow_unlocked type",
                preflight_rule="Reject non-bool allow_unlocked.",
                ledger_path=mock_dir / "bad_bool.jsonl",
                allow_unlocked="yes",  # type: ignore[arg-type]
            )

        # #69 #3: os.register_at_fork child handler resets _INPROC_LOCK & closes inherited dir_fd without unlocking parent
        fork_dir = tmp_path / "fork_dir"
        fork_dir.mkdir()
        parent_fd = os.open(
            os.fspath(fork_dir),
            os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_DIRECTORY", 0),
        )
        parent_flocked = False
        try:
            try:
                hs.fcntl.flock(parent_fd, hs.fcntl.LOCK_EX | hs.fcntl.LOCK_NB)
                parent_flocked = True
            except OSError as exc:
                if exc.errno != errno.ENOSYS:
                    raise
            dup_child_fd = os.dup(parent_fd)
            old_inproc = hs._INPROC_LOCK
            assert old_inproc.acquire(blocking=False)
            try:
                hs._ACTIVE_LOCK_FDS.add(dup_child_fd)
                # Parent before/after hooks leave registry and lock intact
                hs._at_fork_before()
                hs._at_fork_parent()
                assert dup_child_fd in hs._ACTIVE_LOCK_FDS

                # Child hook closes inherited dup fd, clears registry, and installs fresh unlocked locks
                hs._at_fork_child()
                assert hs._ACTIVE_LOCK_FDS == set()
                assert hs._INPROC_LOCK is not old_inproc
                assert hs._INPROC_LOCK.acquire(blocking=False)
                hs._INPROC_LOCK.release()
                with pytest.raises(OSError):
                    os.fstat(dup_child_fd)

                # Parent's kernel flock on parent_fd must STILL be held!
                if parent_flocked:
                    probe_fd = os.open(
                        os.fspath(fork_dir),
                        os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_DIRECTORY", 0),
                    )
                    try:
                        with pytest.raises(BlockingIOError):
                            hs.fcntl.flock(probe_fd, hs.fcntl.LOCK_EX | hs.fcntl.LOCK_NB)
                    finally:
                        os.close(probe_fd)
            finally:
                old_inproc.release()
        finally:
            if parent_flocked:
                try:
                    hs.fcntl.flock(parent_fd, hs.fcntl.LOCK_UN)
                except OSError:
                    pass
            os.close(parent_fd)

    # #69 #2: Relative ledger path anchored once at entry resists concurrent os.chdir() without resolving symlinks
    dir_a = tmp_path / "chdir_a"
    dir_b = tmp_path / "chdir_b"
    dir_a.mkdir()
    dir_b.mkdir()
    orig_atomic = hs._atomic_write_ledger
    orig_fsync = os.fsync

    with monkeypatch.context() as mp:
        mp.chdir(dir_a)

        def _chdir_before_write(*args, **kwargs):
            os.chdir(dir_b)
            return orig_atomic(*args, **kwargs)

        mp.setattr(hs, "_atomic_write_ledger", _chdir_before_write)
        res_rel = record_scar(
            before_text=BAD_INERT,
            after_text=GOOD_INERT,
            title="Relative path anchored across chdir",
            preflight_rule="Anchor relative paths once without resolving symlinks.",
            ledger_path="rel_ledger.jsonl",
        )
        assert res_rel["recorded"] is True
        assert (dir_a / "rel_ledger.jsonl").exists()
        assert not (dir_b / "rel_ledger.jsonl").exists()

    # Exercise non-dir_fd (Windows os.replace) branch directly with relative Path + mid-write os.chdir()
    with monkeypatch.context() as mp:
        mp.chdir(dir_a)
        mp.setattr(hs, "_SUPPORTS_DIR_FD", False)

        def _chdir_on_fsync(fd: int) -> None:
            orig_fsync(fd)
            os.chdir(dir_b)

        mp.setattr(hs.os, "fsync", _chdir_on_fsync)
        hs._atomic_write_ledger(Path("direct_rel.jsonl"), [dict(BUILTIN_SCARS[0])])
        assert (dir_a / "direct_rel.jsonl").exists()
        assert not (dir_b / "direct_rel.jsonl").exists()

    # Relative symlink must still be rejected (anchoring must NOT call .resolve())
    with monkeypatch.context() as mp:
        mp.chdir(dir_a)
        (dir_a / "rel_link.jsonl").symlink_to(dir_a / "rel_ledger.jsonl")
        with pytest.raises(ValueError, match="symlink"):
            load_ledger("rel_link.jsonl")

    # #69 #4: Conservative BPE token heuristic blocks short-digit/punctuation rules from bypassing max_tokens=64
    digit_spam_rule = "1 " * 70 + "1"
    assert _est_tokens(digit_spam_rule) == 141 > 64
    digit_ledger = tmp_path / "digit_spam.jsonl"
    digit_scar = dict(
        BUILTIN_SCARS[-1],
        id="digit_spam",
        topology="all",
        preflight_rule=digit_spam_rule,
    )
    digit_scar["sha256"] = _compute_scar_sha256(digit_scar)
    digit_ledger.write_text(json.dumps(digit_scar, ensure_ascii=True) + "\n", encoding="utf-8")
    adv_dig = advise_ac(ledger_path=digit_ledger, max_tokens=64)
    assert adv_dig["est_tokens"] <= 64
    assert all(s["id"] != "digit_spam" for s in adv_dig["scars"])

    # #73 #2: Oversized #1 candidate is skipped (not break) so smaller fitting scars still pack cleanly
    cjk_ledger = tmp_path / "cjk_oversize.jsonl"
    cjk_scar = dict(
        BUILTIN_SCARS[-1],
        id="cjk_oversize",
        topology="all",
        preflight_rule="中" * 150,  # 450 UTF-8 bytes + header > 450 tokens
    )
    cjk_scar["sha256"] = _compute_scar_sha256(cjk_scar)
    cjk_ledger.write_text(json.dumps(cjk_scar, ensure_ascii=True) + "\n", encoding="utf-8")
    adv_cjk = advise_ac(ledger_path=cjk_ledger, max_tokens=450)
    assert adv_cjk["est_tokens"] <= 450
    assert all(s["id"] != "cjk_oversize" for s in adv_cjk["scars"])
    assert len(adv_cjk["scars"]) >= 4

    # #73 #1: importlib.reload() preserves lock state & does not re-register duplicate at-fork hooks
    import importlib

    if hasattr(os, "register_at_fork"):
        assert getattr(hs, "_AT_FORK_REGISTERED", False) is True
        inproc_before = hs._INPROC_LOCK
        reg_before = hs._FD_REGISTRY_LOCK
        fds_before = hs._ACTIVE_LOCK_FDS
        reg_calls: list[object] = []

        def _spy_register_at_fork(**kwargs):
            reg_calls.append(kwargs)

        with monkeypatch.context() as mp:
            mp.setattr(os, "register_at_fork", _spy_register_at_fork)
            reloaded = importlib.reload(hs)
        assert reg_calls == []
        assert reloaded._INPROC_LOCK is inproc_before
        assert reloaded._FD_REGISTRY_LOCK is reg_before
        assert reloaded._ACTIVE_LOCK_FDS is fds_before
        assert reloaded._AT_FORK_REGISTERED is True

    # #73 #3: trivial_conjunction_theater good_ac preserves all 4 axes including aligned
    tct = next(sc for sc in BUILTIN_SCARS if sc["id"] == "trivial_conjunction_theater")
    assert "for aligned in [false, true]" in (tct["good_ac"] or "")
    assert "err_align" in (tct["good_ac"] or "")
    assert verify_scar(tct)["ok"] is True

    # #75 #1: Reloading when pre-existing _FD_REGISTRY_LOCK is a plain threading.Lock upgrades it to RLock
    if hasattr(os, "register_at_fork"):
        plain_lock = threading.Lock()
        with monkeypatch.context() as mp:
            mp.setattr(hs, "_FD_REGISTRY_LOCK", plain_lock)
            mp.setattr(os, "register_at_fork", lambda **_kw: None)
            reloaded2 = importlib.reload(hs)
            assert isinstance(reloaded2._FD_REGISTRY_LOCK, reloaded2._RLOCK_TYPE)
            assert reloaded2._FD_REGISTRY_LOCK is not plain_lock
            # Reentrant acquisition works cleanly (no deadlock even if two before-hooks fire)
            reloaded2._at_fork_before()
            reloaded2._at_fork_before()
            reloaded2._at_fork_parent()
            reloaded2._at_fork_parent()

    # #75 #2 & #79 #1: UTF-8 scar with 2,100 non-ASCII chars stays <= MAX_RECORD_BYTES on append AND in pr_snippet
    utf8_ledger = tmp_path / "utf8_big.jsonl"
    utf8_bad = f"# {'é' * 2100}\n" + BAD_INERT
    utf8_good = GOOD_INERT
    res_utf8_first = record_scar(
        before_text=utf8_bad,
        after_text=utf8_good,
        scar_id="utf8_existing_scar",
        title="UTF-8 comment scar",
        preflight_rule="Keep UTF-8 ledger and pr_snippet JSONL compact without \\uXXXX inflation.",
        ledger_path=utf8_ledger,
    )
    assert res_utf8_first["recorded"] is True
    # Extract JSONL line from pr_snippet and confirm <= MAX_RECORD_BYTES and load_ledger() passes
    snippet_lines = [ln for ln in res_utf8_first["pr_snippet"].splitlines() if ln.startswith("{")]
    assert len(snippet_lines) == 1
    assert len(snippet_lines[0].encode("utf-8")) <= MAX_RECORD_BYTES
    snip_ledger = tmp_path / "from_snippet.jsonl"
    snip_ledger.write_text(snippet_lines[0] + "\n", encoding="utf-8")
    assert load_ledger(snip_ledger)[0]["sha256"] == res_utf8_first["scar"]["sha256"]

    res_utf8 = record_scar(
        before_text=BAD_INERT,
        after_text=GOOD_INERT,
        scar_id="utf8_appended_scar",
        title="Append beside UTF-8 scar",
        preflight_rule="Keep UTF-8 ledger lines compact without \\uXXXX inflation.",
        ledger_path=utf8_ledger,
    )
    assert res_utf8["recorded"] is True
    loaded_utf8 = load_ledger(utf8_ledger)
    assert len(loaded_utf8) == 2
    assert loaded_utf8[0]["sha256"] == res_utf8_first["scar"]["sha256"]

    # #75 #3, #79 #2, #82 #1, #85 #1: streaming os.scandir top-max_files selection is deterministic across FS orders
    many_dir = tmp_path / "many_ac"
    many_dir.mkdir()
    for name in ("z_last.ac", "m_mid.ac", "a_first.ac", "b_second.ac"):
        (many_dir / name).write_text(GOOD_INERT, encoding="utf-8")

    orig_scandir = os.scandir

    class _OrderedScandir:
        def __init__(self, path, *, reverse: bool):
            with orig_scandir(path) as it:
                self._items = sorted(list(it), key=lambda e: e.name, reverse=reverse)
            self._idx = 0

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def __iter__(self):
            return self

        def __next__(self):
            if self._idx >= len(self._items):
                raise StopIteration
            item = self._items[self._idx]
            self._idx += 1
            return item

    with monkeypatch.context() as mp:
        mp.setattr(hs.os, "scandir", lambda p: _OrderedScandir(p, reverse=False))
        rep_fwd = hs.harvest_patterns([many_dir], max_files=1)
    with monkeypatch.context() as mp:
        mp.setattr(hs.os, "scandir", lambda p: _OrderedScandir(p, reverse=True))
        rep_rev = hs.harvest_patterns([many_dir], max_files=1)
    assert rep_fwd == rep_rev
    assert rep_fwd["truncated"] is True
    assert rep_fwd["files_total_found"] == 1
    assert rep_fwd["files_scanned"] == 1
    assert rep_fwd["top_clean_templates"][0]["path"].endswith("a_first.ac")
    assert "files=1/1+" in format_harvest_report(rep_fwd)

    read_calls: list[Path] = []
    orig_safe_read = hs.safe_read_regular_file

    def _spy_read(fp, *args, **kwargs):
        read_calls.append(Path(fp))
        return orig_safe_read(fp, *args, **kwargs)

    with monkeypatch.context() as mp:
        mp.setattr(hs, "safe_read_regular_file", _spy_read)
        h_rep = hs.harvest_patterns([many_dir], max_files=1)
    assert len(read_calls) == 1
    assert h_rep["files_ok"] + h_rep["files_failed"] == 1

    # #85 #2: Explicit symlink root AND explicit venv root are both excluded cleanly
    venv_root = tmp_path / "my_venv"
    venv_root.mkdir()
    (venv_root / "pyvenv.cfg").write_text("home = /usr/bin\n", encoding="utf-8")
    (venv_root / "inside_venv.ac").write_text(GOOD_INERT, encoding="utf-8")
    sym_root = tmp_path / "sym_to_many"
    sym_root.symlink_to(many_dir)
    rep_excl = hs.harvest_patterns([venv_root, sym_root], max_files=16)
    assert rep_excl["files_scanned"] == 0
    assert any("symlink" in u for u in rep_excl["unreadable"])

    # #85 #3: DirEntry.stat() returning st_ino=0 falls back to os.lstat() so hardlinks dedup before max_files
    hl_dir = tmp_path / "hardlink_ino0"
    hl_dir.mkdir()
    hl_a = hl_dir / "a_link1.ac"
    hl_b = hl_dir / "b_link2.ac"
    hl_c = hl_dir / "c_other.ac"
    hl_a.write_text(GOOD_INERT, encoding="utf-8")
    os.link(hl_a, hl_b)
    hl_c.write_text(GOOD_INERT, encoding="utf-8")

    class _ZeroInoStat:
        def __init__(self, real_st: os.stat_result):
            self.st_mode = real_st.st_mode
            self.st_dev = real_st.st_dev
            self.st_ino = 0

    class _ZeroInoEntry:
        def __init__(self, inner):
            self._inner = inner
            self.name = inner.name
            self.path = inner.path

        def is_symlink(self):
            return self._inner.is_symlink()

        def stat(self, *, follow_symlinks=True):
            return _ZeroInoStat(self._inner.stat(follow_symlinks=follow_symlinks))

    class _ZeroInoScandir:
        def __init__(self, path):
            self._inner = orig_scandir(path)

        def __enter__(self):
            self._inner.__enter__()
            return self

        def __exit__(self, *exc):
            return self._inner.__exit__(*exc)

        def __iter__(self):
            return self

        def __next__(self):
            return _ZeroInoEntry(next(self._inner))

    with monkeypatch.context() as mp:
        mp.setattr(hs.os, "scandir", _ZeroInoScandir)
        hl_cands, _, hl_trunc = hs._collect_harvest_candidates([hl_dir], max_files=2)
    assert hl_trunc is False
    assert len(hl_cands) == 2
    assert [Path(k).name for k, _ in hl_cands] == ["a_link1.ac", "c_other.ac"]

    # #82 #2: unreadable list stays capped at _MAX_HARVEST_UNREADABLE across walk + read phases combined
    bad_dir = tmp_path / "bad_unreadable"
    bad_dir.mkdir()
    oversized_bytes = b"x" * (hs.MAX_AC_FILE_BYTES + 8)
    for idx in range(10):
        (bad_dir / f"big_{idx}.ac").write_bytes(oversized_bytes)
    missing_paths = [tmp_path / f"missing_{i}.ac" for i in range(hs._MAX_HARVEST_UNREADABLE + 5)]
    rep_unr = hs.harvest_patterns([*missing_paths, bad_dir], max_files=16)
    assert len(rep_unr["unreadable"]) <= hs._MAX_HARVEST_UNREADABLE

    # #82 #3 & #85 #4: CLI hindsight record --title "Café" under ASCII-strict stdout emits valid RFC 8259 \u00e9 JSON
    import io

    f_bad_u = tmp_path / "u_bad.ac"
    f_good_u = tmp_path / "u_good.ac"
    f_bad_u.write_text(BAD_INERT, encoding="utf-8")
    f_good_u.write_text(GOOD_INERT, encoding="utf-8")
    u_ledger = tmp_path / "ascii_stdout.jsonl"
    raw_buf = io.BytesIO()
    ascii_out = io.TextIOWrapper(raw_buf, encoding="ascii", errors="strict")
    with monkeypatch.context() as mp:
        mp.setattr(cli.sys, "stdout", ascii_out)
        rc = cli.main([
            "hindsight", "record",
            "--before", str(f_bad_u),
            "--after", str(f_good_u),
            "--title", "Café",
            "--rule", "Keep non-ASCII output valid JSON on ASCII stdout.",
            "--ledger", str(u_ledger),
        ])
    ascii_out.flush()
    assert rc == 0
    out_text = raw_buf.getvalue().decode("ascii")
    json_lines = [ln for ln in out_text.splitlines() if ln.startswith("{")]
    assert len(json_lines) == 1
    assert "\\u00e9" in json_lines[0]
    parsed_cli_scar = json.loads(json_lines[0])
    assert parsed_cli_scar["title"] == "Café"
    cli_snip_ledger = tmp_path / "cli_snip.jsonl"
    cli_snip_ledger.write_text(json_lines[0] + "\n", encoding="utf-8")
    assert load_ledger(cli_snip_ledger)[0]["sha256"] == load_ledger(u_ledger)[0]["sha256"]

    # #88 #3: ascii:backslashreplace stdout must NOT emit \xe9 inside JSON; must emit valid \u00e9 JSON!
    raw_buf_br = io.BytesIO()
    ascii_br_out = io.TextIOWrapper(raw_buf_br, encoding="ascii", errors="backslashreplace")
    u_ledger_br = tmp_path / "ascii_br_stdout.jsonl"
    with monkeypatch.context() as mp:
        mp.setattr(cli.sys, "stdout", ascii_br_out)
        rc_br = cli.main([
            "hindsight", "record",
            "--before", str(f_bad_u),
            "--after", str(f_good_u),
            "--title", "Café",
            "--rule", "Pre-check strict encodability so ASCII stdout emits valid JSON.",
            "--ledger", str(u_ledger_br),
        ])
    ascii_br_out.flush()
    assert rc_br == 0
    out_br = raw_buf_br.getvalue().decode("ascii")
    json_lines_br = [ln for ln in out_br.splitlines() if ln.startswith("{")]
    assert len(json_lines_br) == 1
    assert "\\u00e9" in json_lines_br[0] and "\\xe9" not in json_lines_br[0]
    assert json.loads(json_lines_br[0])["title"] == "Café"

    # #88 #1: Bounded sorted directory frontier is invariant to os.scandir order under small _MAX_HARVEST_DIRS cap
    dir_cap_root = tmp_path / "dir_cap_root"
    dir_cap_root.mkdir()
    for sub in ("d_03", "d_01", "d_04", "d_00", "d_02"):
        sd = dir_cap_root / sub
        sd.mkdir()
        (sd / f"{sub}.ac").write_text(GOOD_INERT, encoding="utf-8")
    with monkeypatch.context() as mp:
        mp.setattr(hs, "_MAX_HARVEST_DIRS", 3)  # root + 2 lexicographically smallest subdirs (d_00, d_01)
        mp.setattr(hs.os, "scandir", lambda p: _OrderedScandir(p, reverse=False))
        d_fwd = hs.harvest_patterns([dir_cap_root], max_files=16)
    with monkeypatch.context() as mp:
        mp.setattr(hs, "_MAX_HARVEST_DIRS", 3)
        mp.setattr(hs.os, "scandir", lambda p: _OrderedScandir(p, reverse=True))
        d_rev = hs.harvest_patterns([dir_cap_root], max_files=16)
    assert d_fwd == d_rev
    assert d_fwd["truncated"] is True
    assert d_fwd["files_scanned"] == 2
    assert sorted(Path(t["path"]).name for t in d_fwd["top_clean_templates"]) == ["d_00.ac", "d_01.ac"]

    # #88 #2 & #91 #2: Relative root "." inside node_modules AND case-variant NODE_MODULES are excluded
    nm_dir = tmp_path / "node_modules"
    nm_dir.mkdir()
    (nm_dir / "pkg.ac").write_text(GOOD_INERT, encoding="utf-8")
    nm_upper = tmp_path / "NODE_MODULES"
    if not nm_upper.exists():
        nm_upper.mkdir()
        (nm_upper / "pkg_up.ac").write_text(GOOD_INERT, encoding="utf-8")
    with monkeypatch.context() as mp:
        mp.chdir(nm_dir)
        rep_dot = hs.harvest_patterns(["."], max_files=16)
        rep_cwd = hs.harvest_patterns([Path.cwd()], max_files=16)
    rep_up = hs.harvest_patterns([nm_upper], max_files=16)
    assert rep_dot["files_scanned"] == 0 and rep_cwd["files_scanned"] == 0 and rep_up["files_scanned"] == 0

    # #91 #1: shift_jis stdout (where ¥ maps to 0x5C backslash) emits ensure_ascii=True \u00a5 JSON that round-trips cleanly
    raw_buf_sjis = io.BytesIO()
    sjis_out = io.TextIOWrapper(raw_buf_sjis, encoding="shift_jis", errors="strict")
    u_ledger_sjis = tmp_path / "sjis_stdout.jsonl"
    with monkeypatch.context() as mp:
        mp.setattr(cli.sys, "stdout", sjis_out)
        rc_sjis = cli.main([
            "hindsight", "record",
            "--before", str(f_bad_u),
            "--after", str(f_good_u),
            "--title", "Yen safety",
            "--rule", "Use ¥ amounts as exact integers.",
            "--ledger", str(u_ledger_sjis),
        ])
    sjis_out.flush()
    assert rc_sjis == 0
    out_sjis = raw_buf_sjis.getvalue().decode("shift_jis")
    json_lines_sjis = [ln for ln in out_sjis.splitlines() if ln.startswith("{")]
    assert len(json_lines_sjis) == 1
    assert "\\u00a5" in json_lines_sjis[0]
    assert json.loads(json_lines_sjis[0])["preflight_rule"] == "Use ¥ amounts as exact integers."

    # #96 #1: Stream without .encoding (codecs.getwriter("ascii")(..., errors="backslashreplace")) falls back to \u00e9 JSON
    import codecs

    raw_buf_gw = io.BytesIO()
    gw_out = codecs.getwriter("ascii")(raw_buf_gw, errors="backslashreplace")
    assert not hasattr(gw_out, "encoding")
    u_ledger_gw = tmp_path / "gw_stdout.jsonl"
    with monkeypatch.context() as mp:
        mp.setattr(cli.sys, "stdout", gw_out)
        rc_gw = cli.main([
            "hindsight", "record",
            "--before", str(f_bad_u),
            "--after", str(f_good_u),
            "--title", "Café",
            "--rule", "Streams without encoding attribute must emit ASCII JSON escapes.",
            "--ledger", str(u_ledger_gw),
        ])
    assert rc_gw == 0
    out_gw = raw_buf_gw.getvalue().decode("ascii")
    json_lines_gw = [ln for ln in out_gw.splitlines() if ln.startswith("{")]
    assert len(json_lines_gw) == 1
    assert "\\u00e9" in json_lines_gw[0] and "\\xe9" not in json_lines_gw[0]
    assert json.loads(json_lines_gw[0])["title"] == "Café"

    # #56 #3: Mixed numeric+Boolean domain with discrete cartesian_swap / unknown_holes is REJECTED after FAIL fix
    mixed_holey = (
        "domain demo_float\n"
        "  law num_part\n"
        "    for x in [1, 2, 3]\n"
        "    for z in [1, 2]\n"
        "    expect y = (1/2) * x + z\n"
        "  law disc_hole_a\n"
        "    for flag_a in [true]\n"
        "    for flag_b in [false, true]\n"
        '    expect gate = "yes"\n'
        "  law disc_hole_b\n"
        "    for flag_a in [false]\n"
        "    for flag_b in [false]\n"
        '    expect gate = "no"\n'
    )
    with pytest.raises(ValueError, match="0 discrete/structural WARNs"):
        record_scar(
            before_text=BAD_SYNTAX,
            after_text=mixed_holey,
            title="Mixed numeric plus discrete hole",
            preflight_rule="Do not hide discrete holes behind a numeric output.",
            ledger_path=tmp_path / "mixed_rej.jsonl",
        )

    # #56 #4: verify_scar with doctor_code=None accepts FAIL -> clean continuous numeric law fix
    num_good = (
        "domain demo_float\n"
        "  law check\n"
        "    for x in [1, 2, 3]\n"
        "    for z in [1, 2]\n"
        "    expect y = (1/2) * x + z\n"
    )
    none_num_scar = dict(
        BUILTIN_SCARS[-1],
        id="none_fail_to_num",
        doctor_code=None,
        bad_ac=BAD_SYNTAX,
        good_ac=num_good,
    )
    none_num_scar["sha256"] = _compute_scar_sha256(none_num_scar)
    assert verify_scar(none_num_scar)["ok"] is True




def test_hindsight_verify_cli_exits_1_on_failing_ledger_and_strict_header_budget(tmp_path, capsys):
    # Ledger containing a valid-schema scar whose bad_ac does NOT trigger its claimed doctor_code -> exit 1
    bad_scar = dict(BUILTIN_SCARS[0], id="stale_custom_scar", doctor_code="HEADROOM_WARNING")
    bad_scar["sha256"] = _compute_scar_sha256(bad_scar)
    bad_ledger = tmp_path / "stale.jsonl"
    bad_ledger.write_text(json.dumps(bad_scar, sort_keys=True) + "\n", encoding="utf-8")
    assert cli.main(["hindsight", "verify", "--ledger", str(bad_ledger)]) == 1
    out = capsys.readouterr().out
    assert "ok=False" in out and "stale_custom_scar" in out

    # #103: advise_ac mechanically verifies loaded ledger scars and fails closed on bogus bad_ac == good_ac entries
    bogus_scar = dict(BUILTIN_SCARS[1], id="bogus_same_snippets", bad_ac=BUILTIN_SCARS[1]["good_ac"])
    bogus_scar["sha256"] = _compute_scar_sha256(bogus_scar)
    bogus_ledger = tmp_path / "bogus_advise.jsonl"
    bogus_ledger.write_text(json.dumps(bogus_scar, sort_keys=True) + "\n", encoding="utf-8")
    assert len(load_ledger(bogus_ledger)) == 1
    with pytest.raises(ValueError, match="failed mechanical verification"):
        advise_ac(
            ledger_path=bogus_ledger,
            text=BUILTIN_SCARS[1]["bad_ac"],
            topology="bool_cube",
            limit=1,
        )

    # Even with tight max_tokens=64 and active findings, est_tokens <= max_tokens strictly holds
    adv = advise_ac(text=BAD_INERT, max_tokens=64)
    assert adv["est_tokens"] <= 64


# ---------------------------------------------------------------------------
# 4. Fail-Closed Security, Symlink, Duplicate-Key, NaN, and Cap Guards
# ---------------------------------------------------------------------------

def test_record_scar_and_load_ledger_fail_closed_security_guards(tmp_path):
    # Missing explicit ledger fails closed
    with pytest.raises(ValueError, match="ledger not found"):
        load_ledger(tmp_path / "missing.jsonl")
    assert load_ledger(tmp_path / "missing.jsonl", allow_missing=True) == []

    # Symlink ledger (existing target AND dangling symlink) fails closed on both read and write
    real_ledger = tmp_path / "real.jsonl"
    real_ledger.write_text("", encoding="utf-8")
    link_ledger = tmp_path / "link.jsonl"
    link_ledger.symlink_to(real_ledger)
    with pytest.raises(ValueError, match="symlink"):
        load_ledger(link_ledger)
    with pytest.raises(ValueError, match="symlink"):
        record_scar(
            before_text=BAD_INERT,
            after_text=GOOD_INERT,
            title="Symlink test",
            preflight_rule="Never follow symlinked ledgers.",
            ledger_path=link_ledger,
        )

    dangling = tmp_path / "dangling.jsonl"
    dangling.symlink_to(tmp_path / "does_not_exist.jsonl")
    with pytest.raises(ValueError, match="symlink"):
        load_ledger(dangling, allow_missing=True)

    # Symlinked parent directory fails closed on write
    real_dir = tmp_path / "real_dir"
    real_dir.mkdir()
    link_dir = tmp_path / "link_dir"
    link_dir.symlink_to(real_dir)
    with pytest.raises(ValueError, match="parent directory must not be a symlink"):
        record_scar(
            before_text=BAD_INERT,
            after_text=GOOD_INERT,
            title="Symlink parent test",
            preflight_rule="Reject symlink parent dirs.",
            ledger_path=link_dir / "scars.jsonl",
        )

    # Duplicate JSON key in ledger fails closed
    dup_f = tmp_path / "dup.jsonl"
    dup_f.write_text('{"schema":"prism-ac-scar-v1","schema":"prism-ac-scar-v1"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate JSON key"):
        load_ledger(dup_f)

    # NaN / Infinity constant in ledger fails closed
    nan_f = tmp_path / "nan.jsonl"
    nan_f.write_text('{"schema": NaN}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="non-finite JSON constant"):
        load_ledger(nan_f)

    # Oversized record line (> MAX_RECORD_BYTES) fails closed
    big_line = tmp_path / "bigline.jsonl"
    big_line.write_text('{"x":"' + ("a" * (MAX_RECORD_BYTES + 16)) + '"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="record cap"):
        load_ledger(big_line)

    # Oversized ledger file (> MAX_LEDGER_BYTES) fails closed
    big_file = tmp_path / "bigfile.jsonl"
    big_file.write_bytes(b" " * (MAX_LEDGER_BYTES + 16))
    with pytest.raises(ValueError, match="exceeds"):
        load_ledger(big_file)

    # record_scar fails closed on identical before/after, failing after_text, or regressed warnings
    ok_ledger = tmp_path / "ok.jsonl"
    with pytest.raises(ValueError, match="must differ"):
        record_scar(
            before_text=GOOD_INERT,
            after_text=GOOD_INERT,
            title="Same",
            preflight_rule="Must differ.",
            ledger_path=ok_ledger,
        )
    with pytest.raises(ValueError, match="FAIL findings"):
        record_scar(
            before_text=GOOD_INERT,
            after_text=BAD_SYNTAX,
            title="Broken after",
            preflight_rule="After must parse.",
            ledger_path=ok_ledger,
        )
    with pytest.raises(ValueError, match="non-empty string"):
        record_scar(
            before_text=BAD_INERT,
            after_text=GOOD_INERT,
            title="Bad tags",
            preflight_rule="Reject non-str tags.",
            ledger_path=ok_ledger,
            tags=["ok", 123],  # type: ignore[list-item]
        )


# ---------------------------------------------------------------------------
# 5. Corpus Harvester (`harvest_patterns`) + CLI (`advise` & `hindsight`)
# ---------------------------------------------------------------------------

def test_harvest_patterns_on_temp_corpus_and_conservation_counts(tmp_path):
    (tmp_path / "good.ac").write_text(GOOD_INERT, encoding="utf-8")
    (tmp_path / "bad.ac").write_text(BAD_SYNTAX, encoding="utf-8")
    (tmp_path / "empty.ac").write_text("# comment only\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("ignore me", encoding="utf-8")

    rep = harvest_patterns([tmp_path])
    assert rep["files_scanned"] == 3
    assert rep["files_ok"] + rep["files_failed"] == rep["files_scanned"]
    assert rep["domains_ok"] + rep["domains_failed"] == rep["domains_total"]
    assert rep["files_ok"] == 1 and rep["files_failed"] == 2
    assert rep["top_clean_templates"] and rep["top_clean_templates"][0]["domain"] == "demo_inert"
    txt = format_harvest_report(rep)
    assert "PRISM AC HARVEST" in txt

    # Rejects bare string path (prevents accidental root walk)
    with pytest.raises(ValueError, match="sequence"):
        harvest_patterns(str(tmp_path))  # type: ignore[arg-type]


def test_cli_advise_and_hindsight_subcommands(tmp_path, capsys):
    # advise text + json
    assert cli.main(["advise"]) == 0
    txt = capsys.readouterr().out
    assert "PRISM AC HINDSIGHT" in txt and math.ceil(len(txt) / 4.0) <= 450

    assert cli.main(["advise", "--topology", "knowledge", "--json"]) == 0
    adv_js = json.loads(capsys.readouterr().out)
    assert adv_js["inferred_topology"] == "knowledge_contract"

    # --domain without --file fails closed
    assert cli.main(["advise", "--domain", "foo"]) == 1
    assert "--domain requires --file" in capsys.readouterr().err

    # hindsight verify (built-ins)
    assert cli.main(["hindsight", "verify", "--json"]) == 0
    v_js = json.loads(capsys.readouterr().out)
    assert v_js["ok"] is True and v_js["passed"] == len(BUILTIN_SCARS)

    # hindsight record -> verify --ledger -> advise --ledger -> harvest
    f_bad = tmp_path / "bad.ac"
    f_good = tmp_path / "good.ac"
    ledger = tmp_path / "scars.jsonl"
    f_bad.write_text(BAD_INERT, encoding="utf-8")
    f_good.write_text(GOOD_INERT, encoding="utf-8")

    assert cli.main([
        "hindsight", "record",
        "--before", str(f_bad),
        "--after", str(f_good),
        "--title", "CLI dead axis catch",
        "--rule", "Verify every axis flips at least one output.",
        "--ledger", str(ledger),
        "--tags", "cli,inert",
        "--json",
    ]) == 0
    rec_js = json.loads(capsys.readouterr().out)
    assert rec_js["recorded"] is True

    assert cli.main(["hindsight", "verify", "--ledger", str(ledger)]) == 0
    assert "ok=True" in capsys.readouterr().out

    assert cli.main(["advise", "--file", str(f_bad), "--ledger", str(ledger), "--json"]) == 0
    adv2 = json.loads(capsys.readouterr().out)
    assert adv2["scars"][0]["id"] == rec_js["scar"]["id"]

    assert cli.main(["hindsight", "harvest", str(f_good), "--json"]) == 0
    harv_js = json.loads(capsys.readouterr().out)
    assert harv_js["files_scanned"] == 1 and harv_js["domains_ok"] == 1


def test_hindsight_layering_has_zero_cycles_and_no_learning_import():
    ac_dir = Path(__file__).resolve().parents[1] / "prism" / "ac"
    hs_tree = ast.parse((ac_dir / "hindsight.py").read_text(encoding="utf-8"))
    for node in ast.walk(hs_tree):
        if isinstance(node, ast.ImportFrom) and node.level == 1:
            assert node.module != "learning"
            assert all(alias.name != "learning" for alias in node.names)
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("prism.ac.learning")
                assert not alias.name.startswith("prism.glue")
                assert not alias.name.startswith("prism.skeleton")


def test_slice4a_harvest_skips_dist_and_build_uniformly_and_advise_surfaces_grab_bag(tmp_path):
    (tmp_path / "books" / "001").mkdir(parents=True)
    (tmp_path / "dist" / "books" / "001").mkdir(parents=True)
    (tmp_path / "build" / "books" / "001").mkdir(parents=True)
    (tmp_path / "nested" / "DIST").mkdir(parents=True)
    (tmp_path / "nested" / "Build").mkdir(parents=True)
    (tmp_path / "books" / "001" / "contract.ac").write_text(GOOD_INERT, encoding="utf-8")
    (tmp_path / "dist" / "books" / "001" / "contract.ac").write_text(GOOD_INERT, encoding="utf-8")
    (tmp_path / "build" / "books" / "001" / "contract.ac").write_text(GOOD_INERT, encoding="utf-8")
    (tmp_path / "nested" / "DIST" / "contract.ac").write_text(GOOD_INERT, encoding="utf-8")
    (tmp_path / "nested" / "Build" / "contract.ac").write_text(GOOD_INERT, encoding="utf-8")

    rep_root = harvest_patterns([tmp_path])
    assert rep_root["files_scanned"] == 1 and rep_root["files_ok"] == 1

    # Uniform root+subtree exclusion invariant (#85): explicit dist/build root dirs also skipped
    assert harvest_patterns([tmp_path / "dist"])["files_scanned"] == 0
    assert harvest_patterns([tmp_path / "build"])["files_scanned"] == 0

    # advise_ac surfaces upgraded DISJOINT_GRAB_BAG_DOMAIN scar on grab-bag .ac input & stays in budget
    gb_sc = next(sc for sc in BUILTIN_SCARS if sc["id"] == "disjoint_grab_bag_domain")
    adv = advise_ac(text=gb_sc["bad_ac"])
    assert adv["scars"] and adv["scars"][0]["id"] == "disjoint_grab_bag_domain"
    for topo in ("all", "bool_cube", "numeric_law", "categorical_dispatch", "multi_domain", "knowledge_contract", "state_gate"):
        a = advise_ac(topology=topo)
        assert a["est_tokens"] <= 450 and _est_tokens(a["card_text"]) <= 450, f"topology {topo} exceeded budget: {a['est_tokens']}"

