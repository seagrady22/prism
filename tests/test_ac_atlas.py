"""Tests for Slice 6 Track B: prism.ac.atlas, doctor Fraction JSON fix, CLI, and opt-in MCP ops."""
from __future__ import annotations

import ast
import json
import math
from pathlib import Path

import pytest

from prism import mcp_server
from prism.ac import (
    AC_CONCEPTS,
    EXPLAIN_CATEGORIES,
    HEALTH_BINS,
    SHAPE_BINS,
    TOPOLOGIES,
    advise_ac,
    build_ac_map,
    diagnose_ac,
    explain_ac_concept,
    explain_term,
    format_ac_explain,
    format_ac_map,
    format_advise_spotlight,
    format_doctor_spotlight,
    format_explain,
    format_map_report,
    list_concepts,
    map_ac,
)
from prism.ac import cli as ac_cli
from prism.ac.hindsight import VALID_DOCTOR_CODES
from prism.security_gate import SecurityError


def _tok(text: str) -> int:
    return math.ceil(len(text) / 4)


# ---------------------------------------------------------------------------
# 1. Doctor Fraction JSON Serialization Fix
# ---------------------------------------------------------------------------


def test_diagnose_ac_output_is_plain_json_serializable() -> None:
    src = (
        "domain numeric_gate\n"
        "  law contrast_rule\n"
        "    for contrast in [1, 4, 9/2, 21]\n"
        "    for px in [12, 18]\n"
        "    expect ok = (contrast >= 9/2) and (px >= 14)\n"
    )
    rep = diagnose_ac(src)
    # Plain json.dumps without custom default= must succeed cleanly (no Fraction TypeError)
    dumped = json.dumps(rep)
    loaded = json.loads(dumped)
    assert loaded["verdict"] == "WARN"
    assert loaded["domains"]["numeric_gate"]["probes"]
    assert loaded["hole_stubs"]
    # Stub text still renders exact rational literals cleanly
    assert "9/2" in src
    assert all("$rational" not in st["stub"] for st in loaded["hole_stubs"])


# ---------------------------------------------------------------------------
# 2. Glossary Integrity & Mechanical bad_ac / good_ac Verification
# ---------------------------------------------------------------------------


def test_glossary_covers_all_doctor_codes_topologies_spectrum_and_verifies_examples() -> None:
    # 4 coarse root categories
    idx = explain_term(None)
    assert idx["ok"] is True and idx["mode"] == "index"
    assert tuple(idx["categories"].keys()) == EXPLAIN_CATEGORIES
    idx_txt = format_explain(idx)
    assert _tok(idx_txt) <= 200

    # Every VALID_DOCTOR_CODES entry resolves via both UPPER_SNAKE and kebab-case
    for code in sorted(VALID_DOCTOR_CODES):
        res_upper = explain_term(code)
        res_kebab = explain_ac_concept(code.lower().replace("_", "-"))
        assert res_upper["ok"] is True and res_upper["mode"] == "term", code
        assert res_kebab["ok"] is True and res_kebab["entry"]["key"] == res_upper["entry"]["key"]

    # Every TOPOLOGIES entry resolves
    for topo in TOPOLOGIES:
        res = explain_term(topo)
        assert res["ok"] is True and res["mode"] == "term", topo

    # Full-spectrum concepts resolve
    for term in ("spectrum", "modulation", "stamp", "zero-ac", "lenses", "lwr"):
        res = explain_term(term)
        assert res["ok"] is True and res["mode"] == "term", term

    # Category unpacking works
    for cat in EXPLAIN_CATEGORIES:
        cat_res = list_concepts(cat)
        assert cat_res["ok"] is True and cat_res["count"] >= 4
        assert f"bin={cat}" in format_ac_explain(cat_res)

    # Every see_also link resolves, every card <= 160 tok, and every bad_ac/good_ac pair verifies mechanically
    verified_pairs = 0
    for key, entry in AC_CONCEPTS.items():
        assert entry["category"] in EXPLAIN_CATEGORIES
        assert len(entry["see_also"]) <= 4
        for ref in entry["see_also"]:
            assert ref in AC_CONCEPTS, f"broken see_also {key} -> {ref}"
        card = format_explain(explain_term(key))
        assert _tok(card) <= 160, f"card {key} exceeded 160 tok ({_tok(card)})"
        if entry["bad_ac"] is not None:
            assert entry["good_ac"] is not None
            bd = diagnose_ac(entry["bad_ac"])
            gd = diagnose_ac(entry["good_ac"])
            code = key.upper().replace("-", "_")
            assert code in {f["code"] for f in bd["findings"]}, f"{key}: bad_ac missed {code}"
            assert gd["verdict"] != "FAIL", f"{key}: good_ac failed"
            assert code not in {f["code"] for f in gd["findings"]}, f"{key}: good_ac still fires {code}"
            verified_pairs += 1
    assert verified_pairs >= 12

    # Forgiving alias + fail-closed unknown with difflib suggestions
    assert explain_term("holes")["entry"]["key"] == "empty-space-holes"
    assert explain_term("reason")["entry"]["key"] == "lwr"
    unk = explain_term("inert-axiz")
    assert unk["ok"] is False and unk["mode"] == "unknown"
    assert "inert-axis" in unk["suggestions"]
    assert "Did you mean" in format_explain(unk)


# ---------------------------------------------------------------------------
# 3. Top-Down Root-First Map (`map_ac`, `--bin`, `--expand`, `--spotlight`)
# ---------------------------------------------------------------------------


def test_map_ac_four_health_bins_drilldown_and_spotlight_formatters(tmp_path: Path) -> None:
    (tmp_path / "broken.ac").write_text(
        "domain bad_one\nlaw oops\n  for ok in [True, False]\n  expect out = ok\n",
        encoding="utf-8",
    )
    (tmp_path / "smell.ac").write_text(
        "domain inert_dom\nlaw gate\n  for a in [false, true]\n  for dead in [false, true]\n  expect out = a\n",
        encoding="utf-8",
    )
    (tmp_path / "numeric.ac").write_text(
        "domain num_gate\nlaw pace\n  for words in [0, 119, 120, 400]\n  for lag in [0, 100, 101]\n"
        "  expect ok = (words <= 119) and (lag <= 100)\n",
        encoding="utf-8",
    )
    (tmp_path / "clean.ac").write_text(
        "domain clean_tbl\nlaw route\n  for role in [\"user\", \"admin\"]\n  for active in [false, true]\n"
        "  expect allow = (role == \"admin\") and active\n",
        encoding="utf-8",
    )

    # Level 0 root map
    root = map_ac([tmp_path])
    assert root["level"] == 0
    assert root["files_scanned"] == 4
    assert root["health_bins"] == {
        "broken": 1,
        "needs-fix": 1,
        "open-numeric": 1,
        "clean-rules": 1,
    }
    assert root["spotlight"]["health_bin"] == "broken"
    txt0 = format_map_report(root)
    assert _tok(txt0) <= 350
    assert "Health (4 bins):" in txt0
    assert "Shapes (4 bins):" in txt0
    assert "Spotlight [1]" in txt0
    assert "prism ac explain" in txt0

    # Level 1 --bin (health & shape) + fail-closed unknown bin
    lvl1 = map_ac([tmp_path], bin_name="open-numeric")
    assert lvl1["level"] == 1 and lvl1["bin_total"] == 1
    assert lvl1["items"][0]["domain"] == "num_gate"
    assert "num_gate" in format_ac_map(lvl1)

    with pytest.raises(ValueError, match="unknown bin"):
        map_ac([tmp_path], bin_name="not-a-bin")

    # Level 2 --expand + fail-closed unknown/ambiguous
    lvl2 = map_ac([tmp_path], expand="inert_dom")
    assert lvl2["level"] == 2 and lvl2["expanded"]["domain"] == "inert_dom"
    exp_txt = format_map_report(lvl2)
    assert "INERT=[dead]" in exp_txt
    assert "prism ac explain inert-axis" in exp_txt

    with pytest.raises(ValueError, match="unknown --expand"):
        map_ac([tmp_path], expand="no_such_domain")

    # Duplicate domain across two files fails closed on ambiguous --expand
    (tmp_path / "dup.ac").write_text(
        "domain clean_tbl\nlaw r2\n  for a in [false, true]\n  for b in [false, true]\n  expect x = a or b\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="ambiguous domain"):
        map_ac([tmp_path], expand="clean_tbl")
    # Qualified `file::domain` resolves cleanly
    disamb = map_ac([tmp_path], expand="clean.ac::clean_tbl")
    assert disamb["expanded"]["short_file"] == "clean.ac"

    # build_ac_map convenience wrapper & --spotlight pinning
    single_txt = (tmp_path / "numeric.ac").read_text(encoding="utf-8")
    bmap = build_ac_map(single_txt, path="numeric.ac", spotlight="num_gate")
    assert bmap["spotlight"]["domain"] == "num_gate"

    # Spotlight formatters stay under strict token budgets & distinguish open-numeric vs discrete holes
    num_diag = diagnose_ac(single_txt)
    num_spot = format_doctor_spotlight(num_diag, source_label="numeric.ac")
    assert _tok(num_spot) <= 120
    assert "BIN: open-numeric" in num_spot

    mixed_src = (
        single_txt + "\n"
        "domain disc_hole\nlaw half\n  for a in [false, true]\n  for b in [false, true]\n"
        "  where a or b\n  expect y = a and b\n"
    )
    mixed_spot = format_doctor_spotlight(diagnose_ac(mixed_src), source_label="mixed.ac")
    assert _tok(mixed_spot) <= 120
    assert "BIN: needs-fix" in mixed_spot

    adv_spot = format_advise_spotlight(advise_ac(topology="bool_cube"))
    assert _tok(adv_spot) <= 150
    assert "HINDSIGHT SPOTLIGHT" in adv_spot


# ---------------------------------------------------------------------------
# 4. CLI Subcommands (`map`, `explain`, `doctor --spotlight`, `advise --spotlight`)
# ---------------------------------------------------------------------------


def test_ac_cli_map_explain_and_spotlight_flags(tmp_path: Path, capsys) -> None:
    ac_fp = tmp_path / "sample.ac"
    ac_fp.write_text(
        "domain gate\nlaw rule\n  for a in [false, true]\n  for b in [false, true]\n"
        "  expect status = \"ok\" if (a and b) else \"deny\"\n",
        encoding="utf-8",
    )

    assert ac_cli.main(["map", str(ac_fp)]) == 0
    map_out = capsys.readouterr().out
    assert "PRISM AC MAP" in map_out and _tok(map_out) <= 350

    assert ac_cli.main(["map", str(ac_fp), "--json"]) == 0
    map_json = json.loads(capsys.readouterr().out)
    assert map_json["schema"] == "prism-ac-map-1" and map_json["health_bins"]["clean-rules"] == 1

    assert ac_cli.main(["explain"]) == 0
    assert "4 topic bins" in capsys.readouterr().out

    assert ac_cli.main(["explain", "inert-axis"]) == 0
    assert "INERT_AXIS" in capsys.readouterr().out

    assert ac_cli.main(["explain", "definitely_unknown_term_xyz"]) == 1
    assert "Unknown .ac concept" in capsys.readouterr().out

    assert ac_cli.main(["doctor", str(ac_fp), "--spotlight"]) == 0
    doc_spot = capsys.readouterr().out
    assert "BIN: clean-rules" in doc_spot and _tok(doc_spot) <= 120

    assert ac_cli.main(["advise", "--spotlight"]) == 0
    adv_spot = capsys.readouterr().out
    assert "HINDSIGHT SPOTLIGHT" in adv_spot and _tok(adv_spot) <= 150


# ---------------------------------------------------------------------------
# 5. Opt-In MCP `prism_ac` Ops (`map`, `explain`, `stamp`, `modulate_prompt`, `spotlight`) + Confinement
# ---------------------------------------------------------------------------


def test_mcp_prism_ac_slice6_ops_clm02_and_confinement(tmp_path: Path) -> None:
    # CLM-02 default 7-tool budget strictly intact
    wire = json.dumps(mcp_server.TOOL_DEFINITIONS, separators=(",", ":")).encode("utf-8")
    assert mcp_server.SERVER_VERSION == "0.26.1"
    assert len(mcp_server.TOOL_DEFINITIONS) == 7
    assert len(wire) / 4.0 < 1000.0

    root = tmp_path / "workspace"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    outside_ac = outside / "secret.ac"
    outside_ac.write_text(
        "domain secret_dom\nlaw s\n  for a in [false, true]\n  for b in [false, true]\n  expect y = a and b\n",
        encoding="utf-8",
    )
    good_ac = root / "panel.ac"
    good_ac.write_text(
        "# Panel contract\n"
        "domain panel\n"
        "law split\n"
        "  for kept in [1, 2]\n"
        "  for back in [1, 2]\n"
        "  expect total = kept + back\n",
        encoding="utf-8",
    )
    link_escape = root / "escape.ac"
    link_escape.symlink_to(outside_ac)
    (root / ".env").write_text("SECRET=1\n", encoding="utf-8")

    srv = mcp_server.PrismMCPServer(allowed_roots=[str(root)], enable_ac_tool=True)

    # 1. op="map" on confined directory (skips symlink escape cleanly) & inline source
    m_dir = srv.tool_prism_ac({"op": "map", "path": "."})
    assert m_dir["ok"] is True and m_dir["files_scanned"] == 1
    assert "secret_dom" not in m_dir["map_text"]
    assert _tok(m_dir["map_text"]) <= 350

    m_inline = srv.tool_prism_ac({"op": "map", "source": good_ac.read_text(encoding="utf-8"), "expand": "panel"})
    assert m_inline["ok"] is True and m_inline["level"] == 2

    # 2. op="explain" (term + topic + unknown + mutual exclusion)
    ex1 = srv.tool_prism_ac({"op": "explain", "term": "spectrum"})
    assert ex1["ok"] is True and ex1["entry"]["key"] == "spectrum"
    ex2 = srv.tool_prism_ac({"op": "explain", "topic": "INERT_AXIS"})
    assert ex2["ok"] is True and ex2["entry"]["key"] == "inert-axis"
    ex_bad = srv.tool_prism_ac({"op": "explain", "term": "no_such_thing"})
    assert ex_bad["ok"] is False
    with pytest.raises(ValueError, match="at most one"):
        srv.tool_prism_ac({"op": "explain", "term": "law", "topic": "domain"})

    # 3. op="stamp" (inline + confined path)
    st1 = srv.tool_prism_ac({"op": "stamp", "text": "Fail closed: check mandatory owner authority."})
    assert st1["ok"] is True and st1["stamp"]["dominant_lens"] == "law"

    # 4. op="modulate_prompt" WITH .ac (ac_path + ac_source) AND ZERO-.ac + modulated_bands audit
    mp_ac = srv.tool_prism_ac({
        "op": "modulate_prompt",
        "question": "Allow kept=0?",
        "basis_answer": "Measure kept and total against real telemetry logs.",
        "ac_path": "panel.ac",
        "modulated_bands": {
            "craft": "Ship a tiny reversible one-line guard right now.",
            "law": "Fail closed on kept=0: enforce mandatory contract invariants and owner sign-off.",
            "art": "Zoom out and reframe active splits and empty states under one unified mental model.",
        },
    })
    assert mp_ac["ok"] is True and mp_ac["mode"] == "prism_ac"
    assert "expect total = kept + back" in mp_ac["prompt"]
    assert mp_ac["alignment"]["verified_full_spectrum"] is True

    mp_zero = srv.tool_prism_ac({
        "op": "modulate_prompt",
        "question": "1-minute walk or 10-minute drive?",
        "basis_answer": "Drive your car.",
    })
    assert mp_zero["ok"] is True and mp_zero["mode"] == "implicit_valence0"
    assert "ZERO-.AC MODE" in mp_zero["prompt"]

    # ac_source passed an outside path string MUST NEVER read disk (allow_file_read=False)
    mp_no_disk = srv.tool_prism_ac({
        "op": "modulate_prompt",
        "question": "Test?",
        "basis_answer": "Check logs.",
        "ac_source": str(outside_ac),
    })
    assert mp_no_disk["mode"] == "prose_ac"
    assert "secret_dom" not in mp_no_disk["prompt"]

    # 5. op="doctor" and op="advise" with compact spotlight=True
    doc_sp = srv.tool_prism_ac({"op": "doctor", "path": "panel.ac", "spotlight": True})
    assert doc_sp["ok"] is True and doc_sp["spotlight"] is True
    assert "domains" not in doc_sp and "hole_stubs" not in doc_sp
    assert _tok(doc_sp["spotlight_text"]) <= 120

    adv_sp = srv.tool_prism_ac({"op": "advise", "topology": "bool_cube", "spotlight": True})
    assert adv_sp["ok"] is True and adv_sp["spotlight"] is True
    assert _tok(adv_sp["spotlight_text"]) <= 150

    # 6. Strict Security Confinement (symlink, outside-root, deny-list)
    with pytest.raises(SecurityError):
        srv.tool_prism_ac({"op": "map", "path": "escape.ac"})
    with pytest.raises(SecurityError):
        srv.tool_prism_ac({"op": "map", "path": str(outside)})
    with pytest.raises(SecurityError):
        srv.tool_prism_ac({"op": "map", "path": ".env"})
    with pytest.raises(SecurityError):
        srv.tool_prism_ac({"op": "stamp", "path": str(outside_ac)})
    with pytest.raises(SecurityError):
        srv.tool_prism_ac({
            "op": "modulate_prompt",
            "question": "Q?",
            "basis_answer": "A.",
            "ac_path": str(outside_ac),
        })


# ---------------------------------------------------------------------------
# 6. Acyclic DAG Invariant (atlas.py NEVER imports spectrum_mod; 0 Tarjan SCCs)
# ---------------------------------------------------------------------------


def test_atlas_never_imports_spectrum_mod_and_ac_dag_has_zero_cycles() -> None:
    repo = Path(__file__).resolve().parents[1]
    atlas_tree = ast.parse((repo / "prism" / "ac" / "atlas.py").read_text(encoding="utf-8"))
    for node in ast.walk(atlas_tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "spectrum_mod" not in alias.name
        elif isinstance(node, ast.ImportFrom):
            assert "spectrum_mod" not in (node.module or "")
            for alias in node.names:
                assert alias.name != "spectrum_mod"

    # Tarjan SCC across prism/ac/*.py (non-__init__) + prism/spectrum_mod.py
    files = list((repo / "prism" / "ac").glob("*.py")) + [repo / "prism" / "spectrum_mod.py"]
    mods: dict[str, Path] = {}
    for p in files:
        if p.name == "__init__.py":
            continue
        rel = p.relative_to(repo).with_suffix("").as_posix().replace("/", ".")
        mods[rel] = p
    adj: dict[str, set[str]] = {m: set() for m in mods}
    for m, p in mods.items():
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name in mods and a.name != m:
                        adj[m].add(a.name)
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level > 0:
                    parts = m.split(".")[:-1]
                    if node.level > 1:
                        parts = parts[: -(node.level - 1)]
                    pkg = ".".join(parts)
                    target = f"{pkg}.{base}" if base else pkg
                else:
                    target = base
                for a in node.names:
                    cand = f"{target}.{a.name}" if target else a.name
                    if cand in mods and cand != m:
                        adj[m].add(cand)
                if target in mods and target != m:
                    adj[m].add(target)

    idx_box = [0]
    stack: list[str] = []
    on_stack: set[str] = set()
    indices: dict[str, int] = {}
    low: dict[str, int] = {}
    sccs: list[list[str]] = []

    def strongconnect(v: str) -> None:
        indices[v] = low[v] = idx_box[0]
        idx_box[0] += 1
        stack.append(v)
        on_stack.add(v)
        for w in sorted(adj[v]):
            if w not in indices:
                strongconnect(w)
                low[v] = min(low[v], low[w])
            elif w in on_stack:
                low[v] = min(low[v], indices[w])
        if low[v] == indices[v]:
            comp: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                sccs.append(comp)

    for m in sorted(mods):
        if m not in indices:
            strongconnect(m)
    assert sccs == [], f"import cycle detected: {sccs}"


# ---------------------------------------------------------------------------
# 7. Guarded Live Fleet Regression Suite (skipped when external corpora unmounted)
# ---------------------------------------------------------------------------


def test_live_corpora_top_down_budgets_if_mounted() -> None:
    books_dir = Path("/Users/seangrady/prism-library/books")
    vc_path = Path("/Users/seangrady/prism-library/schema/visual_cortex.ac")
    oss_dir = Path("/Users/seangrady/oss-prism-lab/ac_index")
    if not (books_dir.is_dir() and vc_path.is_file() and oss_dir.is_dir()):
        pytest.skip("external .ac corpora not mounted")

    # 1. visual_cortex.ac: plain JSON diagnose_ac + doctor --spotlight <= 120 tok + MCP spotlight <= 120 tok
    vc_diag = diagnose_ac(vc_path.read_text(encoding="utf-8"))
    assert json.dumps(vc_diag)
    vc_spot = format_doctor_spotlight(vc_diag, source_label=str(vc_path))
    assert _tok(vc_spot) <= 120

    srv = mcp_server.PrismMCPServer(allowed_roots=[str(vc_path.parents[1])], enable_ac_tool=True)
    mcp_spot = srv.tool_prism_ac({"op": "doctor", "path": "schema/visual_cortex.ac", "spotlight": True})
    assert _tok(mcp_spot["spotlight_text"]) <= 120
    assert _tok(json.dumps(mcp_spot, separators=(",", ":"))) <= 250

    # 2. prism-library/books (90 vols) Level 0 <= 350 tok
    m_books = map_ac([books_dir])
    assert m_books["files_scanned"] >= 90
    assert _tok(format_map_report(m_books)) <= 350

    # 3. oss-prism-lab/ac_index (195 files) Level 0 <= 350 tok & non-collapsed shape bins
    m_oss = map_ac([oss_dir])
    assert m_oss["files_scanned"] >= 190
    assert _tok(format_map_report(m_oss)) <= 350
    assert m_oss["shape_bins"]["multi"] < m_oss["domains_total"]
    assert m_oss["shape_bins"]["tables"] > 0 and m_oss["shape_bins"]["gates"] > 0


# ---------------------------------------------------------------------------
# 8. Slice 6 R2 Regressions (#326 M9, M10, M11, M12)
# ---------------------------------------------------------------------------


def test_slice6_r2_m9_to_m12_regressions(tmp_path: Path) -> None:
    # [M9] Ambiguous or empty-corpus --spotlight fails closed (matching --expand)
    (tmp_path / "a.ac").write_text(
        "domain sensors\nlaw g1\n  for a in [false, true]\n  for b in [false, true]\n  expect y = a and b\n",
        encoding="utf-8",
    )
    (tmp_path / "b.ac").write_text(
        "domain sensors\nlaw g2\n  for a in [false, true]\n  for b in [false, true]\n  expect y = a or b\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="ambiguous --spotlight"):
        map_ac([tmp_path], spotlight="sensors")
    assert map_ac([tmp_path], spotlight="a.ac::sensors")["spotlight"]["short_file"] == "a.ac"

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    with pytest.raises(ValueError, match="0 domains loaded"):
        map_ac([empty_dir], spotlight="sensors")

    # [M10] Doctor-code --spotlight matches past 6 findings AND displays the requested finding
    many_inert = (
        "domain crowded\nlaw big\n"
        "  for live in [false, true]\n"
        "  for dead1 in [false, true]\n"
        "  for dead2 in [false, true]\n"
        "  for dead3 in [false, true]\n"
        "  for dead4 in [false, true]\n"
        "  for dead5 in [false, true]\n"
        "  for dead6 in [false, true]\n"
        "  where live or dead1\n"
        "  expect ok = live\n"
    )
    m_code = map_ac(text=many_inert, source_label="crowded.ac", spotlight="EMPTY_SPACE_HOLES")
    assert m_code["spotlight"]["top_code"] == "EMPTY_SPACE_HOLES"
    assert m_code["spotlight"]["top_slug"] == "empty-space-holes"
    txt_code = format_map_report(m_code)
    assert "empty-space" in txt_code.lower()
    assert "prism ac explain empty-space-holes" in txt_code

    # [M11 + F6] Isolated mixed numeric + discrete domain (ZERO INERT_AXIS, ZERO DISJOINT_GRAB_BAG, sole WARN = EMPTY_SPACE_HOLES)
    # where >6 higher-priority `interval_wall` probes push `cartesian_swap` completely past `probe_limit=6`
    # MUST STILL classify as `needs-fix` (not `open-numeric`) in both `map_ac` and `format_doctor_spotlight`!
    mixed_hole = "\n".join(
        [
            "domain mixed_dom",
            "  law gate",
            "    for a in [false, true]",
            "    for b in [false, true]",
            "    given n = 0",
            "    where a or b",
            "    expect both = a and b",
            "  law intervals",
            "    for n in [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]",
        ]
        + [f"    expect t{i} = n >= {i} and n <= {i + 2}" for i in range(11, 19)]
    ) + "\n"
    d6 = diagnose_ac(mixed_hole, probe_limit=6)
    d30 = diagnose_ac(mixed_hole, probe_limit=30)
    warn_codes6 = [f["code"] for f in d6["findings"] if f["severity"] in ("FAIL", "WARN")]
    assert warn_codes6 == ["EMPTY_SPACE_HOLES"], warn_codes6
    trunc_kinds6 = [p["kind"] for p in d6["domains"]["mixed_dom"]["probes"]]
    assert "cartesian_swap" not in trunc_kinds6, f"expected cartesian_swap pushed past limit=6, got {trunc_kinds6}"
    assert "cartesian_swap" in d6["domains"]["mixed_dom"]["probe_kinds_all"]
    m_mix = map_ac(text=mixed_hole, source_label="mixed.ac")
    assert m_mix["health_bins"]["needs-fix"] == 1
    assert m_mix["health_bins"]["open-numeric"] == 0
    assert "BIN: needs-fix" in format_doctor_spotlight(d6, source_label="mixed.ac")
    assert "BIN: needs-fix" in format_doctor_spotlight(d30, source_label="mixed.ac")

    # [M12] ALL 5 postures emitted by evidence.py / doctor.py resolve in explain_term with compact cards
    all_postures = (
        "UNDERDETERMINED",
        "MEMORIZING_CHAIN",
        "COMPRESSING_LAW",
        "BOUNDARY_RULE",
        "CLOSED_FINITE_TABLE",
    )
    for posture in all_postures:
        res = explain_term(posture)
        assert res["ok"] is True and res["mode"] == "term", f"missing posture: {posture}"
        assert _tok(format_explain(res)) <= 160
    assert _tok(format_explain(explain_term(None))) <= 200


def test_slice6_r4_m6_and_m9_regressions(tmp_path: Path) -> None:
    # [M6] MCP `op="modulate_prompt"` with `ac_path="draft.ac"` containing malformed `.ac` fails closed (never `prose_ac`)
    bad_ac = tmp_path / "draft.ac"
    bad_ac.write_text("domian payroll\nlaw gate\n  expect ok = true\n", encoding="utf-8")
    srv = mcp_server.PrismMCPServer(allowed_roots=[str(tmp_path)], enable_ac_tool=True)
    with pytest.raises(ValueError, match="Invalid .ac"):
        srv.tool_prism_ac(
            {
                "op": "modulate_prompt",
                "question": "Should payroll run?",
                "basis_answer": "Run payroll.",
                "ac_path": "draft.ac",
            }
        )

    # [M9] `probe_limit <= 0` (or bool) fails closed consistently across Python API, CLI `--limit 0`, and MCP
    valid_ac = tmp_path / "valid.ac"
    valid_ac.write_text(
        "domain gate\nlaw l\n  for a in [false, true]\n  for b in [false, true]\n  where a or b\n  expect ok = a and b\n",
        encoding="utf-8",
    )
    for bad_lim in (0, -1, True, False):
        with pytest.raises(ValueError, match="positive integer"):
            diagnose_ac(valid_ac.read_text(encoding="utf-8"), probe_limit=bad_lim)  # type: ignore[arg-type]

    assert ac_cli.main(["doctor", str(valid_ac), "--spotlight", "--strict", "--limit", "0"]) == 1
    with pytest.raises(ValueError, match="limit"):
        srv.tool_prism_ac({"op": "doctor", "path": "valid.ac", "limit": 0})


def test_v0261_mcp_prism_ac_membrane_and_modulate_prompt_scope(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    pkg = repo / "codec"
    pkg.mkdir(parents=True)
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
    (pkg / "leaf.py").write_text(
        "from codec.base import BaseCodec\n"
        "class LeafCodec(BaseCodec):\n"
        "    def _decode(self, payload):\n"
        "        return str(payload)\n",
        encoding="utf-8",
    )
    outside = tmp_path / "outside_dir"
    outside.mkdir()
    (outside / "secret.py").write_text("SECRET = 1\n", encoding="utf-8")
    (repo / "link_out").symlink_to(outside)

    srv = mcp_server.PrismMCPServer(allowed_roots=[str(repo)], enable_ac_tool=True)

    # 1. Default 7-tool CLM-02 ceiling stays strictly untouched at 3,903 B = 975.75 < 1,000 tok
    default_bytes = len(json.dumps(mcp_server.TOOL_DEFINITIONS, separators=(",", ":")).encode("utf-8"))
    assert len(mcp_server.TOOL_DEFINITIONS) == 7 and default_bytes == 3903

    # 2. Opt-in `op="membrane"` works inside confined root and scrubs host absolute path
    mres = srv.tool_prism_ac({
        "op": "membrane",
        "path": ".",
        "task": "Fix LeafCodec._decode crash on None",
        "scope": "auto",
    })
    assert mres["ok"] is True and mres["op"] == "membrane"
    assert mres["membrane"]["abi_contracts"] == ["BaseCodec._decode"]
    assert mres["scope"]["scope"] == "surgical"
    assert str(repo) not in json.dumps(mres)

    # 3. Symlink & outside-root escapes fail closed with SecurityError; regular file fails with ValueError
    with pytest.raises(SecurityError):
        srv.tool_prism_ac({"op": "membrane", "path": "link_out"})
    with pytest.raises(SecurityError):
        srv.tool_prism_ac({"op": "membrane", "path": "../outside_dir"})
    with pytest.raises(ValueError, match="directory"):
        srv.tool_prism_ac({"op": "membrane", "path": "codec/leaf.py"})

    # 4. `op="modulate_prompt"` with confined `membrane_repo`, `scope`, `include_boundary_probes`, and audit
    pres = srv.tool_prism_ac({
        "op": "modulate_prompt",
        "question": "Fix LeafCodec._decode crash on None",
        "basis_answer": "Measure empirical failure rates and verify logs first.",
        "membrane_repo": ".",
        "scope": "surgical",
        "include_boundary_probes": True,
        "modulated_bands": {
            "craft": "Ship a minimal reversible guard inside LeafCodec._decode right now.",
            "law": "Fail closed: enforce BaseCodec._decode ABI contract invariants and reject None.",
            "art": "Zoom out to unify null handling across sibling codecs in one mental model.",
            "white_light": "Guard None inside LeafCodec._decode while preserving BaseCodec._decode ABI.",
            "membrane_partition": "E_M: BaseCodec.dispatch | dM: BaseCodec._decode | I_M: LeafCodec._decode",
            "boundary_probes": ["LeafCodec()._decode(None) rejects deterministically"],
        },
    })
    assert pres["ok"] is True
    assert pres["scope"]["scope"] == "surgical"
    assert "ARCHITECTURAL MEMBRANE MAP" in pres["prompt"]
    assert "boundary_probes" in pres["prompt"]
    assert pres["membrane"]["abi_contracts"] == ["BaseCodec._decode"]
    assert pres["audit"]["boundary_probes"] == ["LeafCodec()._decode(None) rejects deterministically"]
    assert str(repo) not in json.dumps(pres)

    with pytest.raises(SecurityError):
        srv.tool_prism_ac({
            "op": "modulate_prompt",
            "question": "Q?",
            "basis_answer": "A.",
            "membrane_repo": "link_out",
        })

    # 5. H1/H2/H3: `.env.py` inside confined root MUST NEVER leak via `op="membrane"` or `modulate_prompt`,
    #    and `_open_confined_dir_fd` pins an O_DIRECTORY fd (and blocks sensitive dirs like `.ssh`)
    (pkg / ".env.py").write_text("API_SECRET = 'TOP_SECRET_ENV_PY'\ndef _decode(x): return API_SECRET\n", encoding="utf-8")
    (repo / ".ssh").mkdir()
    (repo / ".ssh" / "id_rsa.py").write_text("KEY = 'PRIVATE'\n", encoding="utf-8")
    mres_env = srv.tool_prism_ac({"op": "membrane", "path": ".", "task": "API_SECRET _decode"})
    assert "TOP_SECRET_ENV_PY" not in json.dumps(mres_env)
    assert all(".env.py" not in fid for fid in mres_env["membrane"]["focus_ids"])
    with pytest.raises(SecurityError):
        srv.tool_prism_ac({"op": "membrane", "path": ".ssh"})
    lbl_fd, _, pinned_fd = srv._open_confined_dir_fd("codec", arg_name="path")
    assert lbl_fd.endswith("codec")
    if pinned_fd is not None:
        import os, stat as _stat
        try:
            assert _stat.S_ISDIR(os.fstat(pinned_fd).st_mode)
        finally:
            os.close(pinned_fd)

    # 6. M7: `op="modulate_prompt"` without `membrane_repo` & default `scope="auto"` MUST NOT force
    #    `membrane_partition`, `boundary_probes`, or `"Explicitly requested --scope surgical"`!
    plain_mod = srv.tool_prism_ac({
        "op": "modulate_prompt",
        "question": "Fix null pointer crash in parser",
        "basis_answer": "Measure empirical crash rate first.",
    })
    assert plain_mod["ok"] is True
    assert "membrane_partition" not in plain_mod["prompt"]
    assert "boundary_probes" not in plain_mod["prompt"]
    assert "Explicitly requested --scope" not in plain_mod["prompt"]
    assert plain_mod["scope"]["overridden"] is False

    # And `include_boundary_probes=False` is strictly honored even when `membrane_repo` IS passed!
    no_probes = srv.tool_prism_ac({
        "op": "modulate_prompt",
        "question": "Fix LeafCodec._decode crash on None",
        "basis_answer": "Measure empirical failure rates first.",
        "membrane_repo": ".",
        "include_boundary_probes": False,
    })
    assert "ARCHITECTURAL MEMBRANE MAP" in no_probes["prompt"]
    assert "membrane_partition" in no_probes["prompt"]
    assert "boundary_probes" not in no_probes["prompt"]
    assert "Explicitly requested --scope" not in no_probes["prompt"]
    assert "TOP_SECRET_ENV_PY" not in json.dumps(no_probes)

    # 7. Round 3 H2: `.ssh` as allowed_root with `path="."` MUST fail with SecurityError,
    #    and `.claude` as scan root preserves parent context to block `.claude/projects/*.py`!
    srv_ssh = mcp_server.PrismMCPServer(allowed_roots=[str(repo / ".ssh")], enable_ac_tool=True)
    with pytest.raises(SecurityError):
        srv_ssh.tool_prism_ac({"op": "membrane", "path": "."})

    claude_root = tmp_path / ".claude"
    (claude_root / "projects").mkdir(parents=True)
    (claude_root / "projects" / "atlas.py").write_text("CLAUDE_SECRET = 'MUST_NOT_LEAK'\n", encoding="utf-8")
    (claude_root / "helper.py").write_text("def ok_fn():\n    return 1\n", encoding="utf-8")
    srv_claude = mcp_server.PrismMCPServer(allowed_roots=[str(claude_root)], enable_ac_tool=True)
    cres = srv_claude.tool_prism_ac({"op": "membrane", "path": ".", "task": "CLAUDE_SECRET ok_fn"})
    assert cres["ok"] is True
    assert cres["membrane"]["scanned_files"] == 1
    assert "MUST_NOT_LEAK" not in json.dumps(cres)
    with pytest.raises(SecurityError):
        srv_claude.tool_prism_ac({"op": "membrane", "path": "projects"})

    # 8. Round 4 H1: non-dir_fd fallback independently lstats matched_root & rejects root symlink swap!
    swap_base = tmp_path / "swap_parent"
    swap_base.mkdir()
    real_target = swap_base / "real_root"
    (real_target / "lib").mkdir(parents=True)
    (real_target / "lib" / "ok.py").write_text("X = 1\n", encoding="utf-8")
    outside_swap = tmp_path / "outside_swap"
    (outside_swap / "lib").mkdir(parents=True)
    (outside_swap / "lib" / "secret.py").write_text("LEAK = 'SWAP'\n", encoding="utf-8")
    srv_fb = mcp_server.PrismMCPServer(allowed_roots=[str(real_target)], enable_ac_tool=True)
    import os as _os
    orig_supports = _os.supports_dir_fd
    try:
        # Simulate platform without dir_fd support (Windows fallback path) and swap root to symlink
        _os.supports_dir_fd = set()
        lbl_ok, r_ok, fd_ok = srv_fb._open_confined_dir_fd("lib", arg_name="path")
        assert fd_ok is None and lbl_ok.endswith("lib") and r_ok.endswith("lib")
        real_target.rename(swap_base / "real_root_moved")
        real_target.symlink_to(outside_swap)
        with pytest.raises(SecurityError):
            srv_fb._open_confined_dir_fd("lib", arg_name="path")
    finally:
        _os.supports_dir_fd = orig_supports
        if real_target.is_symlink():
            real_target.unlink()
        if (swap_base / "real_root_moved").exists():
            (swap_base / "real_root_moved").rename(real_target)


