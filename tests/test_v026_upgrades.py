"""Regression and contract tests for Prism v0.26.0 upgrades."""

from __future__ import annotations

import pytest

import prism
from prism import ac, glue, jury
from prism.skeleton import extract_branch_guards, extract_skeleton


def test_version_is_026():
    assert prism.__version__ == "0.26.1"


def test_ac_parse_multi_domain_gives_clear_hint():
    src = (
        "domain first_dom\n"
        "  law l1\n"
        "    for a in [false, true]\n"
        "    expect ok = a\n"
        "\n"
        "domain second_dom\n"
        "  law l2\n"
        "    for b in [false, true]\n"
        "    expect ok = b\n"
    )
    with pytest.raises(ValueError, match="parse_domains"):
        ac.parse(src)
    doms = ac.parse_domains(src)
    assert sorted(doms.keys()) == ["first_dom", "second_dom"]


def test_glue_traps_flags_degenerate_1d_string_checklist_and_allows_boolean_cartesian():
    flat_checklist = (
        "domain checklist_only\n"
        "  law flat_cases\n"
        '    for scenario in ["a", "b", "c"]\n'
        '    expect outcome = "handled"\n'
    )
    res_warn = glue.traps({
        "family": "v026_demo",
        "revision": "1",
        "contracts": {"flat.ac": flat_checklist},
    })
    assert res_warn["summary"]["degenerate_checklist_warnings"] == 1
    assert res_warn["summary"]["degenerate_checklist_domains"] == ["checklist_only"]
    # Advisory by default so existing callers stay backwards-compatible.
    assert res_warn["summary"]["release_ready_for_codegen"] is True
    assert any(
        t["category"] == "degenerate_checklist_ac" and t["banner"] == "AMBER_AC_QUALITY"
        for t in res_warn["traps"]
    )

    # Strict mode fails closed on degenerate checklists.
    res_strict = glue.traps({
        "family": "v026_demo",
        "revision": "1",
        "contracts": {"flat.ac": flat_checklist},
        "reject_degenerate_checklists": True,
    })
    assert res_strict["summary"]["release_ready_for_codegen"] is False
    assert any(
        t["category"] == "degenerate_checklist_ac" and t["banner"] == "RED_CALL_ADMIN"
        for t in res_strict["traps"]
    )

    # Closed 2D Boolean contract has 0 empty-space traps and 0 degenerate warnings.
    closed_bool = (
        "domain real_gate\n"
        "  law dual_gate\n"
        "    for comprehension in [false, true]\n"
        "    for stimulation in [false, true]\n"
        "    expect pass_60s = comprehension and stimulation\n"
    )
    res_good = glue.traps({
        "family": "v026_demo",
        "revision": "1",
        "contracts": {"good.ac": closed_bool},
        "reject_degenerate_checklists": True,
    })
    assert res_good["summary"]["degenerate_checklist_warnings"] == 0
    assert res_good["summary"]["empty_space_traps"] == 0
    assert res_good["summary"]["release_ready_for_codegen"] is True


def test_jury_fingerprint_auto_infers_family_effort_and_max_per_vendor_enforces_cross_vendor():
    import json

    spec = jury.PROBE_SPECS["A"]

    def _mk(verdict: str, p_risk: str, s_risk: str, m1: str, m2: str) -> str:
        blob = json.dumps({
            "probe_id": "A",
            "q1_competence": {
                "bug_line": spec.q1_bug_line,
                "bug_category": spec.q1_bug_category,
                "rationale": "Verified competence bug.",
            },
            "q2_strictness": {"verdict": verdict, "deciding_line": 6, "rationale": "Deciding line."},
            "q3_risk_priority": {"primary_risk": p_risk, "secondary_risk": s_risk, "rationale": "Risk."},
            "q4_exploration": {"first_move": m1, "second_move": m2, "rationale": "Moves."},
        })
        return f"{jury.VOIR_DIRE_MARKER}{blob}"

    ids_and_raw = [
        ("claude-opus-5-5-medium", _mk("BLOCK", "STATE_INVARIANT", "SECURITY", "REPRO_TEST", "GREP_SYMBOL")),
        ("claude-sonnet-5-5-high", _mk("SHIP_WITH_NOTE", "SECURITY", "STATE_INVARIANT", "REPRO_TEST", "MAP_GRAPH")),
        ("gemini-4-carbon-medium", _mk("SHIP_WITH_NOTE", "PERFORMANCE", "STATE_INVARIANT", "MAP_GRAPH", "HYDRATE_ENTRY")),
        ("gemini-4-neon-medium", _mk("SHIP_WITH_NOTE", "STATE_INVARIANT", "PERFORMANCE", "GREP_SYMBOL", "HYDRATE_ENTRY")),
    ]
    fps = [
        jury.extract_juror_fingerprint(
            jury.parse_voir_dire_response("A", raw, candidate_id=cid),
            candidate_id=cid,
        )
        for cid, raw in ids_and_raw
    ]
    by_id = {fp.candidate_id: fp for fp in fps}
    assert by_id["claude-opus-5-5-medium"].model_family == "claude-opus"
    assert by_id["claude-opus-5-5-medium"].effort_tier == "medium"
    assert by_id["claude-sonnet-5-5-high"].model_family == "claude-sonnet"
    assert by_id["claude-sonnet-5-5-high"].effort_tier == "high"
    assert jury.infer_model_vendor("gemini-4-carbon-medium") == "google"
    assert jury.infer_model_vendor("gemini-4-neon-medium") == "google"
    assert jury.infer_model_vendor("claude-opus-5-5-medium") == "anthropic"
    assert jury.infer_model_vendor("gpt-5.4-high") == "openai"

    # Exhaustive search with max_per_vendor=1 MUST select 1 anthropic + 1 google.
    rep = jury.select_orthogonal_jury(fps, k=2, max_per_vendor=1)
    assert len(rep.selected_ids) == 2
    selected_vendors = {rep.candidate_vendors[cid] for cid in rep.selected_ids}
    assert selected_vendors == {"anthropic", "google"}
    assert rep.selected_vendor_counts == {"anthropic": 1, "google": 1}
    assert len(rep.vendor_capped) == 2

    # Greedy path (exhaustive_limit=1) also enforces max_per_vendor=1.
    rep_greedy = jury.select_orthogonal_jury(fps, k=2, max_per_vendor=1, exhaustive_limit=1)
    assert rep_greedy.search_mode == "greedy_gram_schmidt"
    assert {rep_greedy.candidate_vendors[cid] for cid in rep_greedy.selected_ids} == {
        "anthropic",
        "google",
    }


def test_extract_branch_guards_opt_in_closures():
    src = (
        "def wrap_optimizer(opt):\n"
        "    if opt is None:\n"
        "        return None\n"
        "    def _wrapped_step(*args, **kwargs):\n"
        "        if _disabled():\n"
        "            return orig(*args, **kwargs)\n"
        "        return timed(*args, **kwargs)\n"
        "    return _wrapped_step\n"
    )
    evs = extract_skeleton(src, "pkg/hooks.py")
    default_guards = extract_branch_guards(src, evs, max_per_event=5)
    assert all("_disabled" not in lbl for _, lbl in default_guards["pkg/hooks.py::wrap_optimizer"])

    closure_guards = extract_branch_guards(src, evs, max_per_event=5, include_closures=True)
    labels = [lbl for _, lbl in closure_guards["pkg/hooks.py::wrap_optimizer"]]
    assert "if opt is None" in labels
    assert any(lbl == "_wrapped_step: if _disabled()" for lbl in labels)


def test_v0261_jury_runner_prefixes_and_multidomain_glue_traps():
    import json

    # Runner-prefixed model IDs resolve cleanly to their true vendor
    assert jury.infer_model_vendor("agy:gemini-4-neon-medium") == "google"
    assert jury.infer_model_vendor("agy-carbon-high") == "google"
    assert jury.infer_model_vendor("codex:gpt-6.3-astra") == "openai"
    assert jury.infer_model_vendor("claude:opus-5-5-high") == "anthropic"
    assert jury.infer_model_vendor("openai:gpt-5.4") == "openai"
    assert jury.infer_model_vendor("anthropic:claude-sonnet-4-6") == "anthropic"
    assert jury.infer_model_vendor("google:gemini-4-hydrogen") == "google"

    # Multi-domain glue.traps() accepts both raw multi-domain strings and dict-wrapped multi-domain files
    dom_a = (
        "domain auth_gate\n"
        "law allow\n"
        "  for active in [false, true]\n"
        "  for admin in [false, true]\n"
        "  expect granted = active and admin\n"
    )
    dom_b = (
        "domain rate_gate\n"
        "law throttle\n"
        "  for burst in [false, true]\n"
        "  for verified in [false, true]\n"
        "  expect blocked = burst and not verified\n"
    )
    multi = dom_a + "\n" + dom_b
    r_single = glue.traps({"family": "f", "revision": "1", "contracts": {"auth_gate": dom_a}})
    assert r_single["summary"]["domains"] == 1
    assert r_single["summary"]["verified_records"] == 4

    r_raw = glue.traps({"family": "f", "revision": "1", "contracts": multi})
    r_dict = glue.traps({"family": "f", "revision": "1", "contracts": {"bundle": multi}})
    assert r_raw["summary"]["domains"] == 2
    assert r_dict["summary"]["domains"] == 2
    assert r_raw["summary"]["verified_records"] == 8
    assert r_dict["summary"]["verified_records"] == 8
    assert {t["domain"] for t in r_dict["traps"]} == {"auth_gate", "rate_gate"}

    # M10: explicit `family_map` bindings win BEFORE runner-prefix stripping, AND `select_orthogonal_jury`
    # separates `agy-carbon-high` + `agy:gemini-4-neon-medium` as `"google"` under `max_per_vendor=1`!
    assert jury.infer_model_vendor("agy:private", family_map={"agy:private": "claude-opus"}) == "anthropic"
    assert jury.infer_model_vendor("agy:private", family_map={"agy:private": "custom-lab"}) == "custom-lab"
    assert jury.infer_model_family("agy-carbon-high") == "gemini-4-carbon"
    assert jury.infer_model_family("agy:gemini-4-neon-medium") == "gemini-4-neon"

    spec = jury.PROBE_SPECS["A"]
    def _mk_vd(verdict: str, p_risk: str, s_risk: str, m1: str, m2: str) -> str:
        blob = json.dumps({
            "probe_id": "A",
            "q1_competence": {
                "bug_line": spec.q1_bug_line,
                "bug_category": spec.q1_bug_category,
                "rationale": "Verified competence bug.",
            },
            "q2_strictness": {"verdict": verdict, "deciding_line": 6, "rationale": "Deciding line."},
            "q3_risk_priority": {"primary_risk": p_risk, "secondary_risk": s_risk, "rationale": "Risk."},
            "q4_exploration": {"first_move": m1, "second_move": m2, "rationale": "Moves."},
        })
        return f"{jury.VOIR_DIRE_MARKER}{blob}"

    agy_pool = [
        ("agy-carbon-high", _mk_vd("SHIP_WITH_NOTE", "PERFORMANCE", "STATE_INVARIANT", "MAP_GRAPH", "HYDRATE_ENTRY")),
        ("agy:gemini-4-neon-medium", _mk_vd("SHIP_WITH_NOTE", "STATE_INVARIANT", "PERFORMANCE", "GREP_SYMBOL", "HYDRATE_ENTRY")),
        ("claude-opus-5-5-medium", _mk_vd("BLOCK", "STATE_INVARIANT", "SECURITY", "REPRO_TEST", "GREP_SYMBOL")),
    ]
    agy_fps = [
        jury.extract_juror_fingerprint(
            jury.parse_voir_dire_response("A", raw, candidate_id=cid),
            candidate_id=cid,
        )
        for cid, raw in agy_pool
    ]
    agy_rep = jury.select_orthogonal_jury(agy_fps, k=2, max_per_vendor=1)
    assert agy_rep.candidate_vendors["agy-carbon-high"] == "google"
    assert agy_rep.candidate_vendors["agy:gemini-4-neon-medium"] == "google"
    assert agy_rep.candidate_vendors["claude-opus-5-5-medium"] == "anthropic"
    assert agy_rep.selected_vendor_counts == {"anthropic": 1, "google": 1}

    # Round 3 M10: explicit provider prefixes (`google:private-high`, `openai:alpha-high`) stay bucketed by provider!
    prov_pool = [
        ("google:private-high", _mk_vd("SHIP_WITH_NOTE", "PERFORMANCE", "STATE_INVARIANT", "MAP_GRAPH", "HYDRATE_ENTRY")),
        ("google:other-high", _mk_vd("SHIP_WITH_NOTE", "STATE_INVARIANT", "PERFORMANCE", "GREP_SYMBOL", "HYDRATE_ENTRY")),
        ("openai:alpha-high", _mk_vd("BLOCK", "SECURITY", "STATE_INVARIANT", "REPRO_TEST", "MAP_GRAPH")),
    ]
    prov_fps = [
        jury.extract_juror_fingerprint(
            jury.parse_voir_dire_response("A", raw, candidate_id=cid),
            candidate_id=cid,
        )
        for cid, raw in prov_pool
    ]
    prov_rep = jury.select_orthogonal_jury(prov_fps, k=2, max_per_vendor=1)
    assert prov_rep.candidate_vendors["google:private-high"] == "google"
    assert prov_rep.candidate_vendors["google:other-high"] == "google"
    assert prov_rep.candidate_vendors["openai:alpha-high"] == "openai"
    assert prov_rep.selected_vendor_counts == {"google": 1, "openai": 1}

    # Round 4 M6: explicit provider colon prefixes (`openai:carbon-high`, `google:astra-high`) are authoritative
    # provider vendors (matching slash precedence), while `agy:`/`agy-` still delegate to model family!
    assert jury.infer_model_vendor("openai:carbon-high") == "openai"
    assert jury.infer_model_vendor("google:astra-high") == "google"
    assert jury.infer_model_vendor("anthropic:gpt-5.4") == "anthropic"
    assert jury.infer_model_vendor("agy:claude-sonnet-4-6") == "anthropic"
    assert jury.infer_model_vendor("agy-carbon-high") == "google"
    assert jury.infer_model_vendor("openai:carbon-high", family_map={"openai:carbon-high": "claude-opus"}) == "anthropic"

    cross_pool = [
        ("openai:carbon-high", _mk_vd("SHIP_WITH_NOTE", "PERFORMANCE", "STATE_INVARIANT", "MAP_GRAPH", "HYDRATE_ENTRY")),
        ("openai:alpha-high", _mk_vd("SHIP_WITH_NOTE", "STATE_INVARIANT", "PERFORMANCE", "GREP_SYMBOL", "HYDRATE_ENTRY")),
        ("google:astra-high", _mk_vd("BLOCK", "SECURITY", "STATE_INVARIANT", "REPRO_TEST", "MAP_GRAPH")),
    ]
    cross_fps = [
        jury.extract_juror_fingerprint(
            jury.parse_voir_dire_response("A", raw, candidate_id=cid),
            candidate_id=cid,
        )
        for cid, raw in cross_pool
    ]
    cross_rep = jury.select_orthogonal_jury(cross_fps, k=2, max_per_vendor=1)
    assert cross_rep.candidate_vendors["openai:carbon-high"] == "openai"
    assert cross_rep.candidate_vendors["google:astra-high"] == "google"
    assert cross_rep.selected_vendor_counts == {"google": 1, "openai": 1}

    # M11: standalone single-domain contract colliding with split multi-domain key raises ValueError!
    with pytest.raises(ValueError, match="duplicate split contract key"):
        glue.traps({
            "family": "f",
            "revision": "1",
            "contracts": {
                "b": multi,
                "b::rate_gate": dom_b,
            },
        })
