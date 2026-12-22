"""Tests for Prism Structural Isomers, 1-WL Gauge Symmetry, Chiral Commutators & Counterpoint."""
from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

import prism
from prism.cli import main as cli_main
from prism.isomers import (
    COMMUTATOR_PAIRS,
    ChiralInversion,
    CounterpointComparison,
    FunctionFingerprint,
    IsomerGroup,
    IsomerReport,
    WLSignature,
    analyze_paths_isomers,
    audit_chiral_commutators,
    classify_counterpoint_pair,
    detect_structural_isomers,
    fingerprint_function_structure,
    format_isomer_report,
    wl_graph_hash,
)
from prism.mcp_server import PrismMCPServer
from prism.skeleton import estimate_tokens, extract_skeleton
from prism.tag_team import TagTeamPlan, plan_tag_team
from prism.thermo import compute_js_divergence


# ---------------------------------------------------------------------------
# 1. Exact 1-WL Weisfeiler-Leman Color Refinement (Gauge / Relabel Invariance)
# ---------------------------------------------------------------------------


def test_wl_graph_hash_gauge_invariance_and_separation() -> None:
    # Relabeling vertices arbitrarily must produce the EXACT same 1-WL graph hash
    g1 = {"a": ["b", "c"], "b": ["d"], "c": ["d"], "d": []}
    perm = {"a": "x9", "b": "q1", "c": "m7", "d": "z0"}
    g2 = {perm[k]: [perm[v] for v in vs] for k, vs in g1.items()}
    s1 = wl_graph_hash(g1, directed=True)
    s2 = wl_graph_hash(g2, directed=True)
    assert isinstance(s1, WLSignature)
    assert s1.graph_hash == s2.graph_hash
    assert s1.vertices == 4 and s1.edges == 4

    # Directed reversal changes 1-WL hash on non-self-converse DAG (out-star vs in-star)
    out_star = {"a": ["b", "c"], "b": [], "c": []}
    in_star = {"b": ["a"], "c": ["a"], "a": []}
    assert wl_graph_hash(out_star, directed=True).graph_hash != wl_graph_hash(in_star, directed=True).graph_hash

    # Non-isomorphic 4-vertex trees: star K_{1,3} vs path P_4 separate cleanly
    star = {"c": ["l1", "l2", "l3"]}
    path = {"n0": ["n1"], "n1": ["n2"], "n2": ["n3"]}
    assert wl_graph_hash(star, directed=False).graph_hash != wl_graph_hash(path, directed=False).graph_hash

    # Node labels break symmetry & remain relabel-invariant when labels move with vertices
    l1 = {"a": "GUARD", "b": "WORK", "c": "WORK", "d": "SINK"}
    l2 = {perm[k]: v for k, v in l1.items()}
    assert wl_graph_hash(g1, node_labels=l1).graph_hash == wl_graph_hash(g2, node_labels=l2).graph_hash
    l_flip = {"a": "SINK", "b": "WORK", "c": "WORK", "d": "GUARD"}
    assert wl_graph_hash(g1, node_labels=l1).graph_hash != wl_graph_hash(g1, node_labels=l_flip).graph_hash

    # Iterator-safe & validation
    assert wl_graph_hash({"a": iter(["b"])}).edges == 1
    assert wl_graph_hash({}).vertices == 0
    with pytest.raises(ValueError):
        wl_graph_hash({"a": "bc"})  # type: ignore[dict-item]
    with pytest.raises(ValueError):
        wl_graph_hash({}, iterations=-1)
    with pytest.raises(ValueError):
        wl_graph_hash({}, iterations=True)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 2. Gauge-Invariant Fingerprinting & Contrapuntal Classification
# ---------------------------------------------------------------------------


def test_counterpoint_exact_canon_retrograde_isomer_and_augmentation() -> None:
    # Exact Canon: alpha-renamed variables/names + docstring difference -> identical 1-WL hash
    fn_a = (
        "def compute_total(items, tax_rate):\n"
        '    """Compute grand total."""\n'
        "    acc = 0\n"
        "    for it in items:\n"
        "        if it > 0:\n"
        "            acc += it * tax_rate\n"
        "    return acc\n"
    )
    fn_b = (
        "def sum_scaled(xs, factor):\n"
        "    out = 0\n"
        "    for v in xs:\n"
        "        if v > 0:\n"
        "            out += v * factor\n"
        "    return out\n"
    )
    fp_a = fingerprint_function_structure(fn_a, event_id="a.py::compute_total", path="a.py")
    fp_b = fingerprint_function_structure(fn_b, event_id="b.py::sum_scaled", path="b.py")
    assert isinstance(fp_a, FunctionFingerprint)
    assert fp_a.wl_hash == fp_b.wl_hash
    assert fp_a.molecular_formula == fp_b.molecular_formula
    cmp_canon = classify_counterpoint_pair(fn_a, fn_b)
    assert isinstance(cmp_canon, CounterpointComparison)
    assert cmp_canon.classification == "EXACT_CANON"
    assert cmp_canon.gauge_equivalent is True

    # Chiral Retrograde: identical bag-of-tokens (D_JS == 0.0!) yet mirror-reversed guard/sink order!
    safe = "def load_mod(p):\n    verify_sha256(p)\n    import_module(p)\n"
    unsafe = "def load_mod(p):\n    import_module(p)\n    verify_sha256(p)\n"
    assert compute_js_divergence(safe, unsafe).js_divergence_bits == 0.0
    cmp_chiral = classify_counterpoint_pair(safe, unsafe)
    assert cmp_chiral.same_formula is True
    assert cmp_chiral.gauge_equivalent is False
    assert cmp_chiral.kendall_inversion_rate == 1.0
    assert cmp_chiral.classification == "RETROGRADE_CHIRAL"

    # Augmentation: motif padded with extra logging call
    base = "def f(x):\n    if x > 0:\n        y = x + 1\n        return y\n    return 0\n"
    aug = "def g(x):\n    log(x)\n    if x > 0:\n        y = x + 1\n        return y\n    return 0\n"
    cmp_aug = classify_counterpoint_pair(base, aug)
    assert cmp_aug.classification == "AUGMENTATION"

    # Polyglot Rust alpha-renaming invariance
    rs1 = "pub fn calc(a: u64, b: u64) -> u64 { if a > b { return a - b; } return b - a; }\n"
    rs2 = "pub fn diff(x: u64, y: u64) -> u64 { if x > y { return x - y; } return y - x; }\n"
    assert classify_counterpoint_pair(rs1, rs2, path_a="a.rs", path_b="b.rs").classification == "EXACT_CANON"


# ---------------------------------------------------------------------------
# 3. Non-Commuting Operator Commutator Audit (Chiral Parity Inversions)
# ---------------------------------------------------------------------------


def test_chiral_commutators_detect_inversions_and_ignore_comments_and_safe_order() -> None:
    assert len(COMMUTATOR_PAIRS) == 4

    safe_py = (
        "def run_plugin(p):\n"
        "    # Never call import_module before verify_sha256!\n"
        "    verify_sha256(p)\n"
        "    return import_module(p)\n"
    )
    assert audit_chiral_commutators(safe_py, event_id="m.py::run_plugin", path="m.py") == ()

    bad_py = (
        "def run_plugin(p):\n"
        "    mod = import_module(p)\n"
        "    verify_sha256(p)\n"
        "    return mod\n"
    )
    invs = audit_chiral_commutators(bad_py, event_id="m.py::run_plugin", path="m.py", base_line=10)
    assert len(invs) == 1
    assert isinstance(invs[0], ChiralInversion)
    assert invs[0].rule_id == "verify_before_import"
    assert invs[0].sink_line == 11
    assert invs[0].guard_line == 12

    # Comment-only or string-only mention of sink must NOT trigger false positive
    comment_only = (
        "def check(p):\n"
        '    msg = "eval(x) subprocess.run(y)"\n'
        "    # os.system(z)\n"
        "    return check_auth(p)\n"
    )
    assert audit_chiral_commutators(comment_only) == ()

    # SPL kill-before-collect inversion
    bad_spl = "def finish(pid):\n    publish_atomic('/out')\n    killpg(pid, SIGKILL)\n"
    invs_spl = audit_chiral_commutators(bad_spl)
    assert len(invs_spl) == 1 and invs_spl[0].rule_id == "kill_before_collect"


# ---------------------------------------------------------------------------
# 4. Cross-File Isomers, MCP Integration, Tag-Team Sync Guards & CLI
# ---------------------------------------------------------------------------


def test_detect_isomers_mcp_blind_safe_tag_team_and_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clone_body_a = (
        "def process_alpha(records, threshold):\n"
        "    total = 0\n"
        "    for rec in records:\n"
        "        if rec > threshold:\n"
        "            total += rec * 2\n"
        "    return total\n\n"
        "def unsafe_loader(mod_path):\n"
        "    mod = import_module(mod_path)\n"
        "    verify_sha256(mod_path)\n"
        "    return mod\n"
    )
    clone_body_b = (
        "def process_beta(values, limit):\n"
        "    acc = 0\n"
        "    for item in values:\n"
        "        if item > limit:\n"
        "            acc += item * 2\n"
        "    return acc\n"
    )
    fa = tmp_path / "alpha.py"
    fb = tmp_path / "beta.py"
    fa.write_text(clone_body_a, encoding="utf-8")
    fb.write_text(clone_body_b, encoding="utf-8")

    evs = extract_skeleton(clone_body_a, "alpha.py") + extract_skeleton(clone_body_b, "beta.py")
    rep = detect_structural_isomers(evs, {"alpha.py": clone_body_a, "beta.py": clone_body_b}, min_ops=5)
    assert isinstance(rep, IsomerReport)
    assert len(rep.gauge_clone_groups) == 1
    assert isinstance(rep.gauge_clone_groups[0], IsomerGroup)
    assert rep.gauge_clone_groups[0].members == ("alpha.py::process_alpha", "beta.py::process_beta")
    assert len(rep.chiral_inversions) == 1
    assert rep.chiral_inversions[0].rule_id == "verify_before_import"

    # MCP prism_packet emits strictly numeric fx.isomers and leaks ZERO names under blind=True
    pad = "\n".join(f"    acc += (item ^ {i})" for i in range(18))
    big_a = f"def alpha_fn(items):\n    acc = 0\n    for item in items:\n        if item > 0:\n{pad}\n    return acc\n"
    big_b = f"def beta_fn(vals):\n    tot = 0\n    for v in vals:\n        if v > 0:\n" + pad.replace("acc", "tot").replace("item", "v") + "\n    return tot\n"
    fp1 = tmp_path / "m1.py"
    fp2 = tmp_path / "m2.py"
    fp1.write_text(big_a, encoding="utf-8")
    fp2.write_text(big_b, encoding="utf-8")

    srv = PrismMCPServer([str(tmp_path)])
    res = srv.tool_prism_packet(
        {"paths": [str(fp1), str(fp2)], "task": "audit clones", "mode": "skeleton", "budget_tokens": 1200}
    )
    assert res["ok"] is True
    assert "isomers" in res.get("fx", {})
    assert set(res["fx"]["isomers"].keys()) == {"clone_groups", "clone_members", "isomer_groups", "chiral_inversions"}
    assert res["fx"]["isomers"]["clone_groups"] == 1
    assert res["fx"]["isomers"]["clone_members"] == 2

    blind_res = srv.tool_prism_packet(
        {"paths": [str(fp1), str(fp2)], "task": "audit clones", "mode": "skeleton", "budget_tokens": 1200, "blind": True}
    )
    assert blind_res["ok"] is True
    assert "isomers" in blind_res.get("fx", {})
    scrubbed = {k: v for k, v in blind_res.items() if k not in ("blind_file_map", "blind_ident_map")}
    blob = json.dumps(scrubbed)
    for secret in ("m1.py", "m2.py", "alpha_fn", "beta_fn"):
        assert secret not in blob

    # Tag-team plan populates plan.isomers & injects ISOMER_CLONE + CHIRAL_ORDER guards with exact brief_tokens
    plan = plan_tag_team(tmp_path, ["alpha.py", "beta.py"], "audit clones and order", workers=2, budget_per_worker=1500)
    assert plan.isomers["clone_group_count"] == 1
    assert plan.isomers["chiral_inversion_count"] == 1
    assert plan.to_dict()["isomers"] == plan.isomers
    all_briefs = "\n".join(w.brief_text for w in plan.workers)
    assert "CHIRAL_ORDER(verify_before_import)" in all_briefs
    if len(plan.workers) >= 2:
        assert "ISOMER_CLONE(sync)" in all_briefs
    for w in plan.workers:
        assert w.brief_tokens == estimate_tokens(w.brief_text)

    # Positional TagTeamPlan compatibility preserved (isomers comes after thermo)
    pos_plan = TagTeamPlan(
        "r", ".", "t", 1, 1, 1, 256, 1, 1, 1.0, 0.0, 0, {}, {}, [], [], {}, {"sel": 1}, {"b0": 1}, {"gibbs": {}}
    )
    assert pos_plan.thermo == {"gibbs": {}}
    assert pos_plan.isomers == {}

    # CLI `prism isomers` / `prism symmetry` / missing path exit 2 / unreadable exit 1
    rc = cli_main(["isomers", str(fa), str(fb), "--json"])
    assert rc == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert cli_out["ok"] is True
    assert cli_out["clone_group_count"] == 1
    assert cli_out["chiral_inversion_count"] == 1

    rc_alias = cli_main(["symmetry", str(fa), str(fb)])
    assert rc_alias == 0
    assert "PRISM STRUCTURAL ISOMERS" in capsys.readouterr().out

    with pytest.raises(SystemExit) as exc:
        cli_main(["isomers", str(tmp_path / "missing.py")])
    assert exc.value.code == 2

    with patch("os.open", side_effect=PermissionError("denied")):
        rc_err = cli_main(["isomers", str(fa)])
    assert rc_err == 1
    assert "unreadable" in capsys.readouterr().err.lower()

    # Lazy exports on prism package
    for sym in (
        "COMMUTATOR_PAIRS",
        "WLSignature",
        "FunctionFingerprint",
        "ChiralInversion",
        "CounterpointComparison",
        "IsomerGroup",
        "IsomerReport",
        "wl_graph_hash",
        "fingerprint_function_structure",
        "audit_chiral_commutators",
        "classify_counterpoint_pair",
        "detect_structural_isomers",
        "analyze_paths_isomers",
        "format_isomer_report",
    ):
        assert hasattr(prism, sym)


# ---------------------------------------------------------------------------
# 5. Cross-Family Skeptic Regression Suite (Claude Opus + Codex GPT-6.3 Astra)
# ---------------------------------------------------------------------------


def test_skeptic_regressions_deep_ast_rust_lifetimes_eval_order_and_branches(tmp_path: Path) -> None:
    import time
    from prism.isomers import _kendall_inversion_rate

    # P1: 1,500-term deep Python AST must NEVER raise RecursionError in fingerprint, CLI, or MCP
    deep_src = "def deep_fn(x):\n    return " + "+".join(["x"] * 1500) + "\n"
    fp_deep = fingerprint_function_structure(deep_src, event_id="d.py::deep_fn", path="d.py")
    assert fp_deep.op_count > 0
    deep_f = tmp_path / "deep.py"
    deep_f.write_text(deep_src, encoding="utf-8")
    srv = PrismMCPServer([str(tmp_path)])
    pkt = srv.tool_prism_packet({"paths": [str(deep_f)], "task": "check deep", "mode": "skeleton", "budget_tokens": 1200})
    assert pkt["ok"] is True

    # P1: Rust lifetimes `'a` must NOT swallow `eval()` before `check_auth()`
    rs_lt = 'fn f<\'a>() { eval(); let x: &\'a str = ""; check_auth(); }\n'
    invs_rs = audit_chiral_commutators(rs_lt, event_id="r.rs::f", path="r.rs")
    assert len(invs_rs) == 1 and invs_rs[0].rule_id == "auth_before_exec"

    # P1: Python evaluation order — args evaluate BEFORE enclosing call!
    assert len(audit_chiral_commutators("def f(x):\n    check_auth(eval(x))\n")) == 1
    assert audit_chiral_commutators("def f():\n    eval(check_auth())\n") == ()

    # P2: f-string expressions execute `eval(x)` before `check_auth()`
    assert len(audit_chiral_commutators('def f(x):\n    s = f"{eval(x)}"\n    check_auth()\n')) == 1

    # P1: Wrapper named after a sink (`def unlink`) must NOT self-match on its own signature!
    wrapper_py = (
        "def unlink(self, p):\n"
        "    if not is_safe_path(p):\n"
        "        raise ValueError('bad')\n"
        "    os.unlink(p)\n"
    )
    assert audit_chiral_commutators(wrapper_py) == ()

    # P1/P2: Method calls `model.eval()`, `regex.exec()`, JS regex `/eval/`, mutually exclusive branches, nested defs
    assert audit_chiral_commutators("def f(m):\n    m.eval()\n    check_auth()\n") == ()
    assert audit_chiral_commutators("function f(re, s) { re.exec(s); check_auth(); }\n", path="a.js") == ()
    assert audit_chiral_commutators("function f() { const r = /eval/; check_auth(); }\n", path="a.js") == ()
    assert audit_chiral_commutators("def f(x):\n    if x:\n        eval(x)\n    else:\n        check_auth()\n") == ()
    assert audit_chiral_commutators("def f(x):\n    def inner():\n        eval(x)\n    check_auth()\n") == ()

    # P2: Module-level snippets preserve sequential sibling edges -> RETROGRADE_CHIRAL
    assert classify_counterpoint_pair("eval(x); check_auth()", "check_auth(); eval(x)").classification == "RETROGRADE_CHIRAL"

    # P2: Non-commutative subtraction & swapped if/else branches must NOT collapse to EXACT_CANON
    assert (
        classify_counterpoint_pair(
            "def f(a, b, c):\n    return a() - b * c\n",
            "def g(a, b, c):\n    return b * c - a()\n",
        ).gauge_equivalent
        is False
    )
    assert (
        classify_counterpoint_pair(
            "def f(x):\n    if x:\n        return a()\n    else:\n        return b() + 1\n",
            "def g(x):\n    if x:\n        return b() + 1\n    else:\n        return a()\n",
        ).gauge_equivalent
        is False
    )

    # P2: Undirected self-loops separate from edge between distinct nodes
    assert (
        wl_graph_hash({"a": ["a"], "b": ["b"]}, directed=False).graph_hash
        != wl_graph_hash({"a": ["b"]}, directed=False).graph_hash
    )

    # P2: O(M log M) Kendall-tau handles 4,000 operators quickly
    t0 = time.monotonic()
    assert _kendall_inversion_rate(["CALL"] * 4000, ["CALL"] * 4000) == 0.0
    assert (time.monotonic() - t0) < 0.1


def test_skeptic_regressions_physical_lines_untruncated_counts_and_delim_paths(tmp_path: Path) -> None:
    # P1: Physical line splitting matches extract_skeleton even with \x0c and \u2028
    src_ff = 'x = "a\u2028b"\ny = 2\ndef bad(a):\n    eval(a)\n    check_auth()\n'
    evs_ff = extract_skeleton(src_ff, "ff.py")
    rep_ff = detect_structural_isomers(evs_ff, {"ff.py": src_ff}, min_ops=2)
    assert rep_ff.chiral_inversion_count == 1

    # P1/P2: Exact untruncated counts even when top_k < total & no starvation past 64 in tag_team
    funcs_a = []
    for j in range(65):
        funcs_a.append(
            f"def f_{j}(x):\n    cursor.execute(x)\n    sanitize(x)\n    return x + x + x + x + x + x + {j}\n"
        )
    fa = tmp_path / "a.py"
    fz = tmp_path / "z.py"
    fa.write_text("\n".join(funcs_a), encoding="utf-8")
    fz.write_text(
        "def z_bad(x):\n    cursor.execute(x)\n    sanitize(x)\n    return x + x + x + x + x + x + 999\n",
        encoding="utf-8",
    )
    evs_all = extract_skeleton(fa.read_text(), "a.py") + extract_skeleton(fz.read_text(), "z.py")
    rep_cap = detect_structural_isomers(
        evs_all, {"a.py": fa.read_text(), "z.py": fz.read_text()}, min_ops=5, top_k=3
    )
    assert rep_cap.chiral_inversion_count == 66
    assert len(rep_cap.chiral_inversions) == 3

    plan = plan_tag_team(tmp_path, ["a.py", "z.py"], "audit all", workers=2, budget_per_worker=1500)
    assert plan.isomers["chiral_inversion_count"] == 66
    assert len(plan.isomers["chiral_inversions"]) == 6
    # Worker owning z.py must STILL receive its CHIRAL_ORDER guard despite 65 inversions in a.py!
    for w in plan.workers:
        if "z.py" in w.owned_paths:
            assert "CHIRAL_ORDER(sanitize_before_write): z.py:" in w.brief_text

    # P2: Filename containing `::` must still match owning worker for ISOMER_CLONE
    if os.name == "nt":
        return  # no file name there can hold a colon
    d2 = tmp_path / "delim"
    d2.mkdir()
    body = "def calc(x):\n    return x + x + x + x + x + x + x + x\n"
    (d2 / "a::x.py").write_text(body, encoding="utf-8")
    (d2 / "b.py").write_text(body, encoding="utf-8")
    plan_delim = plan_tag_team(d2, ["a::x.py", "b.py"], "sync", workers=2, budget_per_worker=1200)
    assert plan_delim.isomers["clone_group_count"] == 1
    if len(plan_delim.workers) >= 2:
        assert all("ISOMER_CLONE(sync):" in w.brief_text for w in plan_delim.workers)
