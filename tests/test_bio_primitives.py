"""Tests for all 6 bio-borrowed Prism primitives and their live core/MCP integrations."""
from __future__ import annotations

import subprocess
from pathlib import Path

from prism.bio_primitives import (
    apply_stop_brake_pinning,
    audit_stop_brake_survival,
    blind_laplacian_poles,
    check_diff_touches_heme_core,
    classify_line_blast_slot,
    compute_3d_contact_12x12,
    compute_git_evolutionary_ms,
    extract_stop_brakes,
    find_fiedler_hinge_scissors,
    score_diff_blast_radius,
    splice_interleaved_log,
    splice_mixed_source,
)
from prism.dsp_fx import measure_event_slew
from prism.eidophone import compute_graph_spectrum
from prism.log_filter import compress_log
from prism.mcp_server import PrismMCPServer
from prism.prompt_lint import format_lint_report, lint_prompt
from prism.recursive import recursive_prism
from prism.skeleton import compress_skeleton, extract_file_skeleton
from prism.tag_team import plan_tag_team


# ---------------------------------------------------------------------------
# 1. Stop-Brake Survival Gate ("Moderna Trap" Guard)
# ---------------------------------------------------------------------------


def test_stop_brake_survival_detects_over_compression_loss() -> None:
    raw_prompt = (
        "Edit prism/billing.py::compute_total.\n"
        "Never mutate historical invoice rows.\n"
        "Preserve every debit/credit zero-sum invariant (delta == 0).\n"
        "Do not touch files outside prism/billing.py.\n"
        "Done when: pytest -q tests/test_billing.py passes with 0 failures.\n"
    )
    # Aggressive telegraphic compression that strips 3 of 4 stop-brakes (Moderna trap!)
    over_compressed = "Edit prism/billing.py::compute_total and run pytest."
    res_bad = audit_stop_brake_survival(raw_prompt, over_compressed, mode="prose")
    assert res_bad["raw_brakes"] >= 4
    assert res_bad["dropped_brakes"] >= 3
    assert res_bad["survival_pct"] < 50.0
    assert res_bad["watchdog_alert"] is True
    assert res_bad["dropped_lines"]

    # Lossless brake-preserving compression keeps all brakes intact
    good_compressed = (
        "Edit prism/billing.py::compute_total. Never mutate historical invoice rows. "
        "Preserve debit/credit zero-sum invariant (delta == 0). "
        "Do not touch files outside prism/billing.py. Done when: pytest -q passes 0 failures."
    )
    res_good = audit_stop_brake_survival(raw_prompt, good_compressed, mode="prose")
    assert res_good["survival_pct"] >= 80.0
    assert res_good["watchdog_alert"] is False

    # Wired directly into prompt_lint
    lint_res = lint_prompt(raw_prompt, compressed_prompt=over_compressed)
    assert lint_res["stop_brake_survival"]["watchdog_alert"] is True
    assert any("Stop-brake compression loss" in w for w in lint_res["warnings"])
    assert "Stop-brake survival:" in format_lint_report(lint_res)


def test_apply_stop_brake_pinning_promotes_guarded_stub_inside_headroom() -> None:
    src = (
        "def safe_divide(a: float, b: float) -> float:\n"
        "    if b == 0:\n"
        "        raise ValueError('zero')\n"
        "    assert a >= 0\n"
        "    return a / b\n\n"
        "def helper_banner(name: str) -> str:\n"
        "    # pure formatting helper\n"
        "    return f'hello {name}'\n"
    )
    evs = extract_file_skeleton(src, "calc.py")
    # Force everything into compact addr/stub first via tight task on unrelated symbol
    comp = compress_skeleton(evs, task="unrelated_xyz", sidechain_key_ids=("calc.py::helper_banner",))
    # Ensure safe_divide is currently stub/addr
    by_id = {ce.event.event_id: ce for ce in comp.events}
    assert by_id["calc.py::safe_divide"].mode != "full"

    pinned, info = apply_stop_brake_pinning(comp, {"calc.py": src}, max_pins=2, headroom_tokens=300)
    assert "calc.py::safe_divide" in info["pinned_events"]
    assert info["survival_pct"] == 100.0
    pinned_by_id = {ce.event.event_id: ce for ce in pinned.events}
    assert pinned_by_id["calc.py::safe_divide"].mode == "full"
    assert pinned_by_id["calc.py::safe_divide"].reason == "stop_brake_pin"


# ---------------------------------------------------------------------------
# 2. 3-Slot Blast-Radius Slew ("Slot-2 Oil-vs-Water vs. Slot-3 Wobble")
# ---------------------------------------------------------------------------


def test_slot2_sickle_cell_diff_vs_slot3_wobble() -> None:
    assert classify_line_blast_slot("    # pure comment wobble")[0] == 3
    assert classify_line_blast_slot("    if qty <= 0:")[0] == 2
    assert classify_line_blast_slot("    x = compute_step(a)")[0] == 1

    # High-blast 1-char Slot-2 polarity flips ('Sickle Cell' diffs)
    risky_diff = (
        "diff --git a/billing.py b/billing.py\n"
        "--- a/billing.py\n"
        "+++ b/billing.py\n"
        "@@ -10,6 +10,6 @@ def authorize(qty, allow):\n"
        " # unchanged context\n"
        "-    if qty <= 0:\n"
        "+    if qty < 0:\n"
        "-    return allow\n"
        "+    return deny\n"
        "-    # old comment\n"
        "+    # new comment\n"
    )
    blast = score_diff_blast_radius(risky_diff)
    assert blast["blast_risk"] == "high"
    assert len(blast["sickle_cell_alerts"]) >= 2
    reasons_flat = [r for al in blast["sickle_cell_alerts"] for r in al["reasons"]]
    assert any("boundary_op_flip" in r for r in reasons_flat)
    assert any("polarity_inversion(allow<->deny)" in r for r in reasons_flat)

    # Pure Slot-3 wobble diff (comments/logs only) stays low blast
    wobble_diff = (
        "diff --git a/billing.py b/billing.py\n"
        "--- a/billing.py\n"
        "+++ b/billing.py\n"
        "@@ -1,3 +1,3 @@\n"
        "-# old doc note\n"
        "+# updated doc note\n"
        "-print('debug 1')\n"
        "+print('debug 2')\n"
    )
    w_blast = score_diff_blast_radius(wobble_diff)
    assert w_blast["blast_risk"] == "low"
    assert w_blast["wobble_ratio_pct"] == 100.0
    assert not w_blast["sickle_cell_alerts"]

    # Wired into prism_log (`compress_log`) and `measure_event_slew`
    log_res = compress_log(risky_diff, kind="diff")
    assert "@slot2_blast (high)" in log_res["output"]
    assert log_res["blast_radius"]["blast_risk"] == "high"

    src = "def guard_fn(x):\n    # wobble\n    if x <= 0:\n        raise ValueError('bad')\n    return x\n"
    ev = extract_file_skeleton(src, "g.py")[0]
    slew = measure_event_slew(ev, src)
    assert slew["slot2_switches"] >= 2
    assert slew["slot3_wobble"] >= 1


# ---------------------------------------------------------------------------
# 3. Blind Co-Occurrence Graph Laplacian (Zero-Dictionary H-13 Multilingual Fix)
# ---------------------------------------------------------------------------


def test_blind_laplacian_recovers_structure_in_japanese_and_latin_without_english_dict() -> None:
    # Exact Japanese scientific rule sentences (where English-hardcoded lexicons hit BND = 0.00%!)
    ja_text = (
        "すべてのタンパク質はアミノ酸の配列から折りたたまれ、疎水性の残基は内部に集まる。"
        "すべての酵素は基質と結合し、活性部位の残基は反応を触媒する。"
        "すべての遺伝子はDNAの配列に記録され、転写の過程でmRNAに変換される。"
        "すべての細胞はエネルギーを代謝し、膜の境界で物質の移動を制御する。"
    )
    la_text = (
        "Omnis motus corporis per vim externam mutatur et legibus naturae regitur. "
        "Omnis energia in systemate clauso conservatur et ex una forma in aliam vertitur. "
        "Omnis cellula ex cellula oritur et per codicem geneticum proteina format. "
        "Omnis numerus primus per se ipsum et per unitatem solum dividitur."
    )
    ja_res = blind_laplacian_poles(ja_text)
    la_res = blind_laplacian_poles(la_text)

    assert ja_res["script_profile"] == "cjk_mixed"
    assert ja_res["blind_bnd_pct"] > 15.0
    ja_struct_toks = {r["token"] for r in ja_res["structural_tokens"]}
    # Japanese grammatical particles (`は`, `の`, `、`, `。`) must surface blindly!
    assert ja_struct_toks & {"は", "の", "を", "に", "、", "。"}

    assert la_res["blind_bnd_pct"] > 10.0
    la_struct_toks = {r["token"] for r in la_res["structural_tokens"]}
    assert la_struct_toks & {"et", "per", "omnis", "."}

    # Wired automatically into recursive_prism on non-ASCII text
    rec = recursive_prism(ja_text, max_depth=1)
    assert "blind_laplacian" in rec
    assert rec["blind_laplacian"]["blind_bnd_pct"] > 15.0


# ---------------------------------------------------------------------------
# 4. 3D Call-Contact Hermitian Matrix & Blind Fiedler "Active-Site Scissors"
# ---------------------------------------------------------------------------


def test_3d_contacts_and_fiedler_hinge_scissors_split_two_module_bridge() -> None:
    # Two cohesive lobes (alpha_* and beta_*) joined by a single hinge pair (alpha_bridge <-> beta_bridge)
    src_a = (
        "from mod_b import beta_bridge\n\n"
        "def alpha_a(x):\n    return alpha_b(x) + alpha_c(x)\n\n"
        "def alpha_b(x):\n    return alpha_a(x) + alpha_bridge(x)\n\n"
        "def alpha_c(x):\n    return alpha_a(x) + alpha_bridge(x)\n\n"
        "def alpha_bridge(x):\n    if x <= 0:\n        raise ValueError('neg')\n    return beta_bridge(x)\n"
    )
    src_b = (
        "def beta_bridge(x):\n    assert x >= 0\n    return beta_a(x) + beta_b(x)\n\n"
        "def beta_a(x):\n    return beta_b(x) + beta_c(x)\n\n"
        "def beta_b(x):\n    return beta_a(x) + beta_c(x)\n\n"
        "def beta_c(x):\n    return beta_a(x) + beta_bridge(x)\n"
    )
    srcs = {"mod_a.py": src_a, "mod_b.py": src_b}
    evs = {p: extract_file_skeleton(s, p) for p, s in srcs.items()}

    c3d = compute_3d_contact_12x12(srcs, evs, min_line_sep=4)
    assert c3d["long_range_contacts"] >= 4
    assert c3d["cross_file_contacts"] >= 1
    assert 0.0 < c3d["purity_3d_pct"] <= 100.0

    hinges = find_fiedler_hinge_scissors(srcs, evs, top_k=4)
    assert hinges["lcc_size"] == 8
    top_ids = [h["event_id"] for h in hinges["hinge_scissors"][:2]]
    assert set(top_ids) == {"mod_a.py::alpha_bridge", "mod_b.py::beta_bridge"}

    # Also exposed inside compute_graph_spectrum
    gs = compute_graph_spectrum(srcs, events_by_path=evs)
    assert any("bridge" in h["event_id"] for h in gs["hinge_scissors"])


# ---------------------------------------------------------------------------
# 5. Git-History Evolutionary Mid/Side ("Heme Core" vs. "Outer Shell")
# ---------------------------------------------------------------------------


def test_git_evolutionary_ms_identifies_heme_core_vs_outer_shell(tmp_path: Path) -> None:
    repo = tmp_path / "evo_repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@prism.local"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Prism Test"], cwd=repo, check=True)

    (repo / "engine.py").write_text("def core_calc(x):\n    return x * 2\n", encoding="utf-8")
    (repo / "ui_shell.py").write_text("def render_v0():\n    return 'v0'\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)

    # Mutate ui_shell.py 5 times while leaving engine.py untouched (high fan-in = 4)
    for k in range(1, 6):
        (repo / "ui_shell.py").write_text(f"def render_v{k}():\n    return 'v{k}'\n", encoding="utf-8")
        subprocess.run(["git", "add", "ui_shell.py"], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-q", "-m", f"shell tweak {k}"], cwd=repo, check=True)

    evo = compute_git_evolutionary_ms(
        repo,
        ["engine.py", "ui_shell.py"],
        max_commits=20,
        call_fan_in={"engine.py": 4, "ui_shell.py": 0},
    )
    assert evo["git_available"] is True
    assert [r["file"] for r in evo["heme_core"]] == ["engine.py"]
    assert [r["file"] for r in evo["outer_shell"]] == ["ui_shell.py"]

    diff_touching_core = "diff --git a/engine.py b/engine.py\n--- a/engine.py\n+++ b/engine.py\n@@ -1 +1 @@\n-x\n+y\n"
    alerts = check_diff_touches_heme_core(diff_touching_core, evo)
    assert len(alerts) == 1
    assert alerts[0]["file"] == "engine.py"


# ---------------------------------------------------------------------------
# 6. Splice-Before-Scan Demuxer ("Mitochondrial Phase Cancellation" Fix)
# ---------------------------------------------------------------------------


def test_splice_interleaved_log_and_mixed_source() -> None:
    # Alternating worker lines defeat naive consecutive deduplication (0 runs >= 2 before splicing!)
    interleaved_lines = []
    for _ in range(15):
        interleaved_lines.append("[gw0] heartbeat ok")
        interleaved_lines.append("[gw1] heartbeat ok")
    interleaved_lines.append("[gw1] AssertionError: expected 10 got 9")
    raw = "\n".join(interleaved_lines)

    sp = splice_interleaved_log(raw)
    assert sp["spliced"] is True
    assert sp["track_count"] == 2
    assert "[x15]" in sp["rendered"]
    assert "AssertionError" in sp["rendered"]

    # End-to-end inside compress_log
    comp = compress_log(raw, kind="bash")
    assert comp["spliced_tracks"] == 2
    assert "AssertionError" in comp["output"]
    assert comp["compression_ratio"] > 2.0

    # Mixed .vue file spliced into executable script exon vs template/style introns
    vue = (
        "<template><div class='card'><h1>Hello</h1></div></template>\n"
        "<script>\nexport function computeTotal(a, b) {\n  if (a < 0) throw new Error('neg');\n  return a + b;\n}\n</script>\n"
        "<style>.card { color: red; padding: 12px; }</style>\n"
    )
    ms = splice_mixed_source(vue, "Card.vue")
    assert ms["mixed"] is True
    assert ms["format"] == "vue"
    assert "computeTotal" in ms["exon_code"]
    assert "<div" not in ms["exon_code"]
    assert len(ms["introns"]) == 2

    # Regression: Python file with two short docstrings separated by real code must NOT eat code between them!
    py_multi = (
        'def fn_one(x):\n    """Short doc 1."""\n    return x * 10 + 1\n\n'
        'def fn_two(y):\n    """Short doc 2."""\n    return y * 20 + 2\n'
    )
    ms_py = splice_mixed_source(py_multi, "sample.py")
    assert ms_py["mixed"] is False
    assert "return x * 10 + 1" in ms_py["exon_code"]
    assert "return y * 20 + 2" in ms_py["exon_code"]

    # Regression: comment with `>=` in a multi-line replacement hunk must NEVER trigger false Slot-2 alert!
    comment_hunk = (
        "diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n@@ -1,2 +1,3 @@\n"
        "-x = read_val(buf)\n"
        "+# Guard against len >= 100\n"
        "+x = read_val(buf)\n"
    )
    assert not score_diff_blast_radius(comment_hunk)["sickle_cell_alerts"]


# ---------------------------------------------------------------------------
# End-to-End MCP & Tag-Team Integration Smoke Test
# ---------------------------------------------------------------------------


def test_mcp_spectrum_packet_and_tag_team_bio_hooks(tmp_path: Path) -> None:
    repo = tmp_path / "bio_mcp"
    repo.mkdir()
    (repo / "a.py").write_text(
        "def alpha_one(x):\n    return alpha_two(x) + hinge_a(x)\n\n"
        "def alpha_two(x):\n    return alpha_one(x)\n\n"
        "def hinge_a(x):\n    if x <= 0:\n        raise ValueError('bad')\n    return hinge_b(x)\n",
        encoding="utf-8",
    )
    (repo / "b.py").write_text(
        "def hinge_b(x):\n    assert x >= 0\n    return beta_one(x)\n\n"
        "def beta_one(x):\n    return beta_two(x) + hinge_b(x)\n\n"
        "def beta_two(x):\n    return beta_one(x)\n",
        encoding="utf-8",
    )

    srv = PrismMCPServer(allowed_roots=[str(repo)])
    spec = srv.tool_prism_spectrum({"paths": ["a.py", "b.py"], "closure": True})
    assert spec["ok"] is True
    assert "contacts_3d" in spec
    assert "hinge_scissors" in spec
    assert spec["contacts_3d"]["cross_file_contacts"] >= 1

    pkt = srv.tool_prism_packet({"paths": ["a.py", "b.py"], "task": "audit hinge_a", "budget_tokens": 900, "passthrough_below_tokens": 0})
    assert pkt["ok"] is True
    assert "stop_brake_gate" in pkt
    assert pkt["stop_brake_gate"]["raw_brakes"] >= 2

    plan = plan_tag_team(repo, ["a.py", "b.py"], "audit hinge_a and hinge_b", workers=2, budget_per_worker=900)
    d = plan.to_dict(include_briefs=True)
    assert "hinge_contracts" in d
    assert "evolutionary_ms" in d
    assert any("hinge_" in h["event_id"] for h in d["hinge_contracts"])
