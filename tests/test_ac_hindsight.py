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
    _compute_scar_sha256,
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
    for x in [1, 2, 3]
    for k in [1, 2]
    expect y = (1/2) * x + k
"""


# ---------------------------------------------------------------------------
# 1. Built-in Scar Catalog Self-Verification
# ---------------------------------------------------------------------------

def test_all_builtin_scars_pass_verify_scar_and_have_unique_ids_and_hashes():
    assert len(BUILTIN_SCARS) == 20
    ids = [sc["id"] for sc in BUILTIN_SCARS]
    shas = [sc["sha256"] for sc in BUILTIN_SCARS]
    assert len(ids) == len(set(ids))
    assert len(shas) == len(set(shas))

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
    assert mechanizable == 13
    assert epistemic == 7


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
    assert math.ceil(len(r1["card_text"]) / 4.0) == r1["est_tokens"]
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

    # Duplicate record is idempotent and does NOT touch disk mtime
    mtime_before = ledger.stat().st_mtime_ns
    content_before = ledger.read_bytes()
    res2 = record_scar(
        before_text=BAD_INERT,
        after_text=GOOD_INERT,
        title="Custom dead flag in access gate",
        preflight_rule="Drop dead flags or branch on every declared input axis before merging.",
        ledger_path=ledger,
        tags=["access-gate", "inert"],
        provenance="different/provenance-wording",
    )
    assert res2["recorded"] is False
    assert res2["duplicate"] is True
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

    # Fixing a syntax FAIL into a numeric law (with frontier probes) succeeds and verifies cleanly
    res_syn = record_scar(
        before_text=BAD_SYNTAX,
        after_text=GOOD_SYNTAX,
        title="Replace float 0.5 with exact rational",
        preflight_rule="Use exact rational ratios like (1/2) instead of float literals.",
        ledger_path=ledger,
    )
    assert res_syn["recorded"] is True
    assert res_syn["scar"]["doctor_code"] == "SYNTAX_FIX"
    assert verify_scar(res_syn["scar"])["ok"] is True


def test_hindsight_verify_cli_exits_1_on_failing_ledger_and_strict_header_budget(tmp_path, capsys):
    # Ledger containing a valid-schema scar whose bad_ac does NOT trigger its claimed doctor_code -> exit 1
    bad_scar = dict(BUILTIN_SCARS[0], id="stale_custom_scar", doctor_code="HEADROOM_WARNING")
    bad_scar["sha256"] = _compute_scar_sha256(bad_scar)
    bad_ledger = tmp_path / "stale.jsonl"
    bad_ledger.write_text(json.dumps(bad_scar, sort_keys=True) + "\n", encoding="utf-8")
    assert cli.main(["hindsight", "verify", "--ledger", str(bad_ledger)]) == 1
    out = capsys.readouterr().out
    assert "ok=False" in out and "stale_custom_scar" in out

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
