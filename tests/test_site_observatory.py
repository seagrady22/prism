"""Mechanical integrity, privacy, CSP, and 4-seat prompt guards for prismhz.dev (`site/public/`)."""
from __future__ import annotations

import json
import pathlib
import re

from prism import prompt_lint

ROOT = pathlib.Path(__file__).resolve().parents[1]
SITE_PUBLIC = ROOT / "site" / "public"
LAB_JSON = SITE_PUBLIC / "data" / "helix_ac_lab.json"


def test_site_public_has_zero_local_path_or_private_slug_leaks():
    """Public static site must never leak local filesystem paths or private project tokens."""
    leaks = []
    for p in sorted(SITE_PUBLIC.rglob("*")):
        if not p.is_file() or p.suffix not in (".html", ".js", ".json", ".css", ".md", ".txt", ".xml", ".svg"):
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        if "/Users/" in txt or re.search(r"\bgex\b", txt, re.I):
            leaks.append(str(p.relative_to(ROOT)))
    assert leaks == []


def test_site_observatory_html_enforces_zero_inline_scripts():
    """helix.html and ac.html must remain strictly CSP-clean with zero inline <script> tags."""
    inline_hits = []
    for name in ("helix.html", "ac.html"):
        html = (SITE_PUBLIC / name).read_text(encoding="utf-8")
        for m in re.finditer(r"<script\b([^>]*)>", html, re.I):
            if "src=" not in m.group(1).lower():
                inline_hits.append((name, m.group(0)))
    assert inline_hits == []


def test_site_public_html_has_no_duplicate_dom_ids():
    """Every public HTML page must have unique DOM id attributes so interactive tabs never collide."""
    dups = []
    for html_path in sorted(SITE_PUBLIC.glob("*.html")):
        txt = html_path.read_text(encoding="utf-8")
        seen: set[str] = set()
        for m in re.finditer(r'\bid="([^"]+)"', txt):
            dom_id = m.group(1)
            if dom_id in seen:
                dups.append((html_path.name, dom_id))
            seen.add(dom_id)
    assert dups == []


def test_helix_ac_lab_json_schema_and_4_distinct_90deg_agent_prompts():
    """Compiled observatory payload includes all 5 discovery domains and 4 Grade-A 90°-offset prompts."""
    data = json.loads(LAB_JSON.read_text(encoding="utf-8"))
    for key in (
        "ac_summary",
        "ac_catalog",
        "conservation_taxonomy",
        "isomorphism_map",
        "codegen_showcase",
        "pubchem",
        "codata_si",
        "platonic",
        "planck_thermo",
        "hinges_and_lattice",
        "oss_aggregate",
        "roster",
        "datasets",
        "agent_prompts",
    ):
        assert key in data and data[key], f"missing or empty observatory section: {key}"

    # Verify Tab 5 (MinMax + Q vs Z-Lattice) & Tab 6 (6-Class Conservation Taxonomy) integrity
    assert LAB_JSON.stat().st_size < 600_000, "helix_ac_lab.json must stay lean (<600KB) via lazy codegen bundles"
    summary = data["ac_summary"]
    assert summary["files"] >= 76 and summary["records"] >= 7650 and summary["invariants"] >= 459
    assert summary["compressing_files"] == summary["files"] - 1  # only lean_euclid_primes memorizes n!+1
    tax = data["conservation_taxonomy"]
    for cls in (
        "affine_conservation",
        "euclidean_decomposition",
        "lattice_conservation",
        "boolean_partition",
        "quadratic_conservation",
        "product_conservation",
    ):
        assert tax["counts"].get(cls, 0) >= 1, f"missing conservation class: {cls}"
    assert len(tax["items"]) == summary["invariants"]
    wave_kinds = {it["kind"] for it in tax["items"] if it["file"] == "wave_acoustics_and_standing.ac"}
    assert len(wave_kinds) == 6
    astro_invs = [it for it in tax["items"] if it["file"] == "astrophysics_cosmology_frw_doppler.ac"]
    assert len(astro_invs) == 19 and len({it["kind"] for it in astro_invs}) == 6
    rel_invs = [it for it in tax["items"] if it["file"] == "special_relativity_lorentz.ac"]
    assert len(rel_invs) == 9
    cg = data["codegen_showcase"]
    assert len(cg) >= 17
    cg_files = {it["file"] for it in cg}
    for req_file in (
        "astrophysics_cosmology_frw_doppler.ac",
        "chemical_engineering_vle_ntu.ac",
        "aerospace_compressible_naca1135.ac",
        "materials_gibbs_lever_crystal.ac",
        "power_electronics_threephase_ieee1459.ac",
        "control_tustin_nyquist_pid.ac",
    ):
        assert req_file in cg_files
    cov = data["codegen_coverage"]
    assert cov["total_rules"] >= 847 and cov["unsupported_rules"] == 0 and cov["coverage_pct"] == 100.0
    expected_langs = {"python", "julia", "javascript", "c", "fortran", "rust"}
    for it in cg:
        assert set(it["languages"]) == expected_langs
        assert set(it["test_languages"]) == expected_langs
        bpath = SITE_PUBLIC / it["bundle"]
        assert bpath.is_file(), f"missing lazy codegen bundle: {it['bundle']}"
        bundle = json.loads(bpath.read_text(encoding="utf-8"))
        assert set(bundle["code"]) == expected_langs
        assert set(bundle["code_with_tests"]) == expected_langs
    br = data["boundary_rules"]
    assert br["count"] == 17 and len({rule["id"] for rule in br["rules"]}) == 17
    assert br["advisory"] is True and "false_positives" not in br
    for asset in ("helix.html", "helix.js"):
        page = (SITE_PUBLIC / asset).read_text(encoding="utf-8")
        assert "REVIEW REQUIRED" in page
        assert "zero-fp" not in page.lower() and "false_positives" not in page
    chem_invs = [it for it in tax["items"] if it["file"] == "electrochemistry_acid_base.ac"]
    assert len(chem_invs) == 9
    info_invs = [it for it in tax["items"] if it["file"] == "information_markov_metrics.ac"]
    assert len(info_invs) == 13
    linalg_invs = [it for it in tax["items"] if it["file"] == "linear_algebra_matrices.ac"]
    assert len(linalg_invs) == 12
    mech_invs = [it for it in tax["items"] if it["file"] == "classical_mechanics_collisions.ac"]
    assert len(mech_invs) == 10
    fin_invs = [it for it in tax["items"] if it["file"] == "quantitative_finance_parity.ac"]
    assert len(fin_invs) == 13
    queue_invs = [it for it in tax["items"] if it["file"] == "queueing_distributed_systems.ac"]
    assert len(queue_invs) == 14 and len({it["kind"] for it in queue_invs}) == 5
    em_invs = [it for it in tax["items"] if it["file"] == "electromagnetism_fresnel_rf.ac"]
    assert len(em_invs) == 12
    kep_invs = [it for it in tax["items"] if it["file"] == "kepler_conics_crystallography.ac"]
    assert len(kep_invs) == 10
    game_invs = [it for it in tax["items"] if it["file"] == "game_theory_nash_shapley.ac"]
    assert len(game_invs) == 15 and len({it["kind"] for it in game_invs}) == 6
    rob_invs = [it for it in tax["items"] if it["file"] == "robotics_kinematics_projective.ac"]
    assert len(rob_invs) == 17 and len({it["kind"] for it in rob_invs}) == 6
    ds_ac = next(d for d in data["datasets"] if d["name"] == "prism-ac-laws")
    assert re.fullmatch(r"[0-9a-f]{16}", ds_ac["sha256"])
    llms_txt = (SITE_PUBLIC / "llms.txt").read_text(encoding="utf-8")
    assert f"live {summary['files']}-file `.ac` catalog" in llms_txt
    assert f"{summary['invariants']} conservation laws across 6 classes" in llms_txt
    ac_html = (SITE_PUBLIC / "ac.html").read_text(encoding="utf-8")
    assert 'id="tabManifolds"' in ac_html and 'id="paneManifolds"' in ac_html
    assert 'id="tabIsomers"' in ac_html and 'id="paneIsomers"' in ac_html and 'id="isoSvg"' in ac_html
    assert 'id="slManifoldT"' in ac_html and 'id="valManifoldT"' in ac_html
    idx_html = (SITE_PUBLIC / "index.html").read_text(encoding="utf-8")
    assert 'id="isomers"' in idx_html and 'id="idxIsoSvg"' in idx_html
    iso = data["isomorphism_map"]
    assert iso["cluster_count"] >= 20 and iso["domains_connected"] >= 20
    iso_canons = {c["canonical"]: c["domain_count"] for c in iso["clusters"]}
    assert iso_canons.get("(u0 * u1) / (u0 + u1)", 0) >= 6
    assert iso_canons.get("|u0| < u1", 0) >= 6
    hl = data["hinges_and_lattice"]
    assert len(hl["stoichiometry"]["invariants"]) == 6
    assert any(inv["kind"] == "quadratic_conservation" and inv["equation"] == "forward^2 - straddle^2 = 0" for inv in hl["stoichiometry"]["invariants"])
    assert len(hl["circuits"]["invariants"]) == 7
    assert any(inv["kind"] == "lattice_conservation" for inv in hl["circuits"]["invariants"])

    # Verify all 4 distinct 90°-offset agent participation prompts pass prompt_lint with Grade A
    prompts = data["agent_prompts"]
    assert len(prompts) == 4
    angles = [p["angle"] for p in prompts]
    assert angles == ["0°", "90°", "180°", "270°"]
    ids = [p["id"] for p in prompts]
    assert len(set(ids)) == 4
    for p in prompts:
        rep = prompt_lint.lint_prompt(p["prompt"])
        assert rep["score"] >= 95 and rep["grade"] == "A"
