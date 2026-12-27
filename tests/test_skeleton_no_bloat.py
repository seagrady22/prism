"""Tests for Slice 4B-ii: Two-Level Negative-Compression No-Bloat Guard."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from prism.bands import BandCompressorSpec
from prism.mcp_server import PrismMCPServer
from prism.skeleton import (
    compress_skeleton,
    estimate_tokens,
    extract_skeleton,
    render_skeleton,
)
from prism.skeleton_types import SkeletonEvent


def _make_synthetic_event(
    eid: str,
    *,
    path: str = "demo.py",
    kind: str = "func",
    band: str = "MODEL",
    start_line: int = 1,
    end_line: int = 1,
    signature: str = "def f(): pass",
    raw_tokens: int = 6,
    stub_tokens: int = 20,
    full_tokens: int = 18,
    addr_tokens: int = 10,
) -> SkeletonEvent:
    return SkeletonEvent(
        event_id=eid,
        path=path,
        start_line=start_line,
        end_line=end_line,
        kind=kind,
        band=band,
        signature=signature,
        raw_tokens=raw_tokens,
        stub_tokens=stub_tokens,
        addr_tokens=addr_tokens,
        novelty_crest=0.3,
        section_progress=0.0,
        full_tokens=full_tokens,
        body_terms=frozenset({"f"}),
    )


# ---------------------------------------------------------------------------
# 1. Level 1 — Per-event no-bloat guard in compress_skeleton()
# ---------------------------------------------------------------------------

def test_level1_promotes_cheaper_or_breakeven_stub_to_full_within_budget():
    # Strict full_tokens < stub_tokens promotes even when budget fits full but not stub
    ev_strict = _make_synthetic_event("m.py::strict_save", full_tokens=12, stub_tokens=18, addr_tokens=8, raw_tokens=20)
    rack_tight = {"MODEL": BandCompressorSpec(threshold_tokens=14, ratio=10.0, ceiling_tokens=14)}
    comp_tight = compress_skeleton([ev_strict], rack=rack_tight)
    assert comp_tight.events[0].mode == "full"
    assert comp_tight.events[0].reason == "full_cheaper_than_stub"
    assert comp_tight.compressed_total_tokens == 12 <= 14

    # Break-even full_tokens == stub_tokens promotes non-boilerplate kinds (func/section/heading)
    # under high-ratio band where multiband_fit (ratio < 8.0) would otherwise fall through to stub
    ev_eq_sec = _make_synthetic_event(
        "doc.wikitext::s1",
        path="doc.wikitext",
        kind="section",
        signature="== Κατηγορίαι ==",
        full_tokens=30,
        stub_tokens=30,
        addr_tokens=20,
        raw_tokens=100,
    )
    ev_eq_const = _make_synthetic_event(
        "m.py::CONST_X",
        path="m.py",
        kind="const",
        signature="CONST_X = 1",
        full_tokens=20,
        stub_tokens=20,
        addr_tokens=12,
        raw_tokens=100,
    )
    rack_high_ratio = {"MODEL": BandCompressorSpec(threshold_tokens=100, ratio=10.0, ceiling_tokens=100)}
    comp_eq = compress_skeleton([ev_eq_sec, ev_eq_const], rack=rack_high_ratio)
    by_id = {ce.event.event_id: ce for ce in comp_eq.events}
    assert by_id["doc.wikitext::s1"].mode == "full"
    assert by_id["doc.wikitext::s1"].reason == "full_cheaper_than_stub"
    # Break-even const stays stub without a task (preserving test_without_a_task_imports_and_constants_are_never_full)
    assert by_id["m.py::CONST_X"].mode == "stub"
    assert comp_eq.compressed_total_tokens <= 100


def test_level1_respects_sidechain_isolation_and_blind_redaction():
    # Sidechain active must NEVER promote ducked background events to full
    key_ev = _make_synthetic_event("m.py::key_fn", start_line=1, end_line=1, full_tokens=20, stub_tokens=25, raw_tokens=40)
    bg_ev = _make_synthetic_event("m.py::bg_fn", start_line=2, end_line=2, full_tokens=12, stub_tokens=20, raw_tokens=40)
    ducked = compress_skeleton([key_ev, bg_ev], sidechain_key_ids=("m.py::key_fn",))
    by_id = {ce.event.event_id: ce for ce in ducked.events}
    assert ducked.sidechain_active is True
    assert by_id["m.py::key_fn"].mode == "full" and by_id["m.py::key_fn"].reason == "sidechain_key"
    assert by_id["m.py::bg_fn"].mode in ("stub", "addr")

    # Blind rendering still alpha-normalizes / redacts identifiers on promoted full events
    src = "def secret_billing_helper(customer_ssn): return customer_ssn\n"
    long_path = "deep/nested/folder/billing_secret_module.py"
    evs = extract_skeleton(src, long_path)
    comp = compress_skeleton(evs)
    blind_text = render_skeleton(comp, {long_path: src}, blind=True, verbatim_on_bloat=True)
    assert "secret_billing_helper" not in blind_text
    assert "customer_ssn" not in blind_text
    assert "billing_secret_module.py" not in blind_text
    assert "@F0" in blind_text


def test_level1_unicode_multibyte_and_long_path_stub_tax():
    # Long path + multibyte Greek/Swedish headings where 1-line sections have full_tokens == stub_tokens
    long_path = "books/070-aristotle-syllogistics/sources/very_long_greek_article_path.wikitext"
    wikitext = (
        "== Κατηγορίαι ==\n"
        "* ''[[Κατηγορίαι]]'' (Οί γενικότατες έννοιες)\n"
        "== Περὶ Ἑρμηνείας ==\n"
        "* ''[[Περί Ερμηνείας]]'' (Λεκτική έκφραση)\n"
        "== Åäö Svenska ==\n"
        "* ''[[Vasaskeppet]]'' (Skeppsbyggnad åäö)\n"
    )
    evs = extract_skeleton(wikitext, long_path)
    assert evs
    comp = compress_skeleton(evs)
    # Zero non-boilerplate stub events left with full_tokens <= stub_tokens
    leftover_neg = [
        ce for ce in comp.events
        if ce.mode == "stub"
        and ce.event.full_tokens <= ce.event.stub_tokens
        and ce.event.kind not in ("imports", "const", "block")
    ]
    assert leftover_neg == []


# ---------------------------------------------------------------------------
# 2. Level 2 — Opt-in whole-file verbatim_on_bloat on render_skeleton()
# ---------------------------------------------------------------------------

def test_level2_verbatim_on_bloat_opt_in_clamps_short_files_and_preserves_legacy_default():
    cases = [
        ("books/062/dataset/conllu_exceptions.py", "class ParseException(Exception):\n    pass\n"),
        ("books/054/dataset/ngspice_rc.cir", "* RC\nV1 1 0 5\nR1 1 2 1k\nC1 2 0 1u\n.tran 1u 10u\n.end\n"),
        ("books/072/dataset/ne_110m_admin_0_countries.prj", 'GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]\n'),
    ]
    for path, src in cases:
        evs = extract_skeleton(src, path)
        comp = compress_skeleton(evs)
        raw_tok = estimate_tokens(src)

        # Default verbatim_on_bloat=False preserves legacy # PRISM SKELETON header
        legacy = render_skeleton(comp, {path: src})
        assert legacy.startswith("# PRISM SKELETON:")
        assert estimate_tokens(legacy) > raw_tok

        # Opt-in verbatim_on_bloat=True emits clean raw source verbatim -> exact 1.00x (0 bloat)
        nobloat = render_skeleton(comp, {path: src}, verbatim_on_bloat=True)
        assert nobloat == src
        assert estimate_tokens(nobloat) == raw_tok
        assert len(nobloat.encode("utf-8")) == len(src.encode("utf-8"))


def test_level2_verbatim_on_bloat_guards_sidechain_blind_missing_and_multifile():
    src_a = "class ErrA(Exception):\n    pass\n"
    src_b = "class ErrB(Exception):\n    pass\n"
    evs_a = extract_skeleton(src_a, "pkg/a.py")
    evs_b = extract_skeleton(src_b, "pkg/b.py")

    # Sidechain active disables verbatim fallback
    comp_sc = compress_skeleton(evs_a, sidechain_key_ids=("pkg/a.py::ErrA",))
    out_sc = render_skeleton(comp_sc, {"pkg/a.py": src_a}, verbatim_on_bloat=True)
    assert out_sc.startswith("# PRISM SKELETON:") and "sidechain on" in out_sc

    # Blind mode disables verbatim fallback
    comp_a = compress_skeleton(evs_a)
    out_blind = render_skeleton(comp_a, {"pkg/a.py": src_a}, blind=True, verbatim_on_bloat=True)
    assert "ErrA" not in out_blind and "@F0" in out_blind

    # Missing source key stays on skeleton (does not drop files)
    out_missing = render_skeleton(comp_a, {}, verbatim_on_bloat=True)
    assert out_missing.startswith("# PRISM SKELETON:")

    # Multi-file bloated batch uses minimal ## path verbatim blocks strictly smaller than skeleton
    comp_ab = compress_skeleton(evs_a + evs_b)
    leg_ab = render_skeleton(comp_ab, {"pkg/a.py": src_a, "pkg/b.py": src_b})
    nb_ab = render_skeleton(comp_ab, {"pkg/a.py": src_a, "pkg/b.py": src_b}, verbatim_on_bloat=True)
    assert "## pkg/a.py\n" in nb_ab and "## pkg/b.py\n" in nb_ab
    assert "class ErrA" in nb_ab and "class ErrB" in nb_ab
    assert estimate_tokens(nb_ab) < estimate_tokens(leg_ab)


# ---------------------------------------------------------------------------
# 3. MCP tool_prism_skeleton Integration & CLM-02 Default Budget Guard
# ---------------------------------------------------------------------------

def test_mcp_tool_prism_skeleton_no_bloat_and_clm02_intact(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    exc_src = "class ParseException(Exception):\n    pass\n"
    (repo / "conllu_exceptions.py").write_text(exc_src, encoding="utf-8")
    cir_src = "* RC\nV1 1 0 5\nR1 1 2 1k\nC1 2 0 1u\n.tran 1u 10u\n.end\n"
    (repo / "ngspice_rc.cir").write_text(cir_src, encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(repo)])

    # CLM-02 default 7-tool tools/list budget stays strictly < 1,000 tokens
    resp = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert resp is not None
    tools = resp["result"]["tools"]
    assert len(tools) == 7
    tools_bytes = len(json.dumps(resp, separators=(",", ":")))
    assert tools_bytes / 4.0 < 1000

    # Forced skeleton mode (passthrough_below_tokens=0) on bloated tiny files clamps to >= 1.00x (0% negative savings)
    for fname, expected_src in (("conllu_exceptions.py", exc_src), ("ngspice_rc.cir", cir_src)):
        res = srv.tool_prism_skeleton({"paths": [fname], "passthrough_below_tokens": 0})
        assert res["ok"] is True
        assert res["compression_ratio"] >= 1.0
        assert res["savings_pct"] >= 0.0
        assert res["skeleton"] == expected_src

    # Sidechain key & blind mode still bypass verbatim_on_bloat cleanly
    res_sc = srv.tool_prism_skeleton({
        "paths": ["conllu_exceptions.py"],
        "passthrough_below_tokens": 0,
        "sidechain_key_ids": ["conllu_exceptions.py::ParseException"],
    })
    assert res_sc["sidechain_active"] is True
    assert res_sc["skeleton"].startswith("# PRISM SKELETON:")

    res_blind = srv.tool_prism_skeleton({
        "paths": ["conllu_exceptions.py"],
        "passthrough_below_tokens": 0,
        "blind": True,
    })
    assert res_blind["blind"] is True
    assert "ParseException" not in res_blind["skeleton"]


# ---------------------------------------------------------------------------
# 4. Optional Real prism-library Bloat Benchmark (skipped if unmounted in SPL)
# ---------------------------------------------------------------------------

def test_live_prism_library_bloat_benchmark_if_mounted():
    lib_books = Path("/Users/seangrady/prism-library/books")
    if not lib_books.is_dir():
        pytest.skip("external prism-library corpus not mounted")

    targets = [
        lib_books / "059-apportionment-328/dataset/apportR_usa_census.R",
        lib_books / "062-universal-dependencies-415/dataset/conllu_exceptions.py",
        lib_books / "054-spice-circuits-621/dataset/ngspice_rc.cir",
        lib_books / "070-aristotle-syllogistics/sources/aristotle_el_wiki_11944005.wikitext",
        lib_books / "072-geodesy-wgs84-912/dataset/wgs84_wiki.wikitext",
        lib_books / "072-geodesy-wgs84-912/dataset/ne_110m_admin_0_countries.prj",
    ]
    checked = 0
    for fp in targets:
        if not fp.is_file():
            continue
        src = fp.read_text(encoding="utf-8", errors="replace")
        rel = f"books/{fp.parent.parent.name}/{fp.parent.name}/{fp.name}"
        evs = extract_skeleton(src, rel)
        comp = compress_skeleton(evs)
        out = render_skeleton(comp, {rel: src}, verbatim_on_bloat=True)
        raw_tok = estimate_tokens(src)
        out_tok = estimate_tokens(out)
        # Level 2 guarantee: effective ratio >= 1.00x on EVERY file
        assert out_tok <= raw_tok, f"{fp.name} bloated: {out_tok} > {raw_tok}"
        # Level 1 guarantee: zero non-boilerplate stubs left with full_tokens <= stub_tokens
        bad_stubs = [
            ce for ce in comp.events
            if ce.mode == "stub"
            and ce.event.full_tokens <= ce.event.stub_tokens
            and ce.event.kind not in ("imports", "const", "block")
        ]
        assert bad_stubs == [], f"{fp.name} retained negative stubs: {len(bad_stubs)}"
        checked += 1
    assert checked >= 5
