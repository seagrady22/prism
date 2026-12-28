"""Tests for Wave 3 Slice 5B: Vol. 064 Path-Length Stub Tax Elimination."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from prism.bands import BandCompressorSpec
from prism.mcp_server import PrismMCPServer, _demote_compressed_to_budget
from prism.skeleton import (
    CompressedEvent,
    CompressedSkeleton,
    _compact_event_id,
    _file_header_tokens,
    amortized_event_tokens,
    compress_skeleton,
    estimate_tokens,
    extract_skeleton,
    hydrate_spans,
    main as skeleton_cli_main,
    render_skeleton,
)
from prism.skeleton_types import SkeletonEvent


# ---------------------------------------------------------------------------
# 1. Pure Helpers: _compact_event_id, _file_header_tokens, amortized_event_tokens
# ---------------------------------------------------------------------------

def test_compact_helpers_and_path_length_invariance():
    src = (
        "== Intro ==\n"
        "Alpha section text with enough content to stand cleanly.\n"
        "== Methods ==\n"
        "Beta section text with enough content to stand cleanly.\n"
        "== Results ==\n"
        "Gamma section text with enough content to stand cleanly.\n"
    )
    short_p = "article.wikitext"
    long_p = "/very/deep/nested/archive/research/workspace/corpus/books/064-archaeopteryx/sources/article.wikitext"
    assert len(long_p) >= 100

    evs_s = extract_skeleton(src, short_p)
    evs_l = extract_skeleton(src, long_p)
    assert len(evs_s) == len(evs_l) >= 3

    for es, el in zip(evs_s, evs_l):
        assert _compact_event_id(es) == _compact_event_id(el)
        assert not _compact_event_id(el).startswith(long_p)
        for mode in ("addr", "stub", "full"):
            # Amortized per-event cost is strictly invariant to path depth and never exceeds unamortized cost
            a_s = amortized_event_tokens(es, mode)
            a_l = amortized_event_tokens(el, mode)
            assert a_s == a_l
            orig_l = {"addr": el.addr_tokens, "stub": el.stub_tokens, "full": el.full_tokens}[mode]
            assert 1 <= a_l <= orig_l

    assert _file_header_tokens("") == 0
    assert _file_header_tokens(long_p) == estimate_tokens(f"## {long_p}")

    # Invalid mode fails loudly
    with pytest.raises(ValueError, match="unknown mode"):
        amortized_event_tokens(evs_s[0], "invalid")

    # Event whose event_id does not start with path keeps original costs verbatim
    orphan = SkeletonEvent(
        event_id="custom::sym",
        path="other.py",
        start_line=1,
        end_line=2,
        kind="func",
        band="MODEL",
        signature="def sym():",
        raw_tokens=5,
        stub_tokens=12,
        addr_tokens=6,
        novelty_crest=0.5,
        section_progress=0.0,
        full_tokens=15,
        body_terms=frozenset({"sym"}),
    )
    assert _compact_event_id(orphan) == "custom::sym"
    assert amortized_event_tokens(orphan, "addr") == 6
    assert amortized_event_tokens(orphan, "stub") == 12
    assert amortized_event_tokens(orphan, "full") == 15


# ---------------------------------------------------------------------------
# 2. compress_skeleton(..., amortize_paths=False vs True) & Header-Once Billing
# ---------------------------------------------------------------------------

def test_compress_skeleton_amortize_paths_eliminates_per_event_path_tax():
    # 30 sections so an unamortized 120-char path adds ~30 * 26 = ~780 phantom tokens!
    sections = []
    for i in range(30):
        sections.append(f"== Section {i:02d} ==\n" + f"Body sentence {i} with fossil specimen details and measurements.\n" * 6)
    src = "".join(sections)

    p_base = "fossil.wikitext"
    p_rel = "books/064-archaeopteryx/sources/fossil.wikitext"
    p_abs = "/very/deep/nested/archive/research/workspace/corpus/books/064-archaeopteryx/sources/fossil.wikitext"

    # Default amortize_paths=False preserves legacy flat-path billing
    c_false_base = compress_skeleton(extract_skeleton(src, p_base))
    c_false_abs = compress_skeleton(extract_skeleton(src, p_abs))
    assert c_false_abs.compressed_total_tokens - c_false_base.compressed_total_tokens > 400

    # amortize_paths=True charges ## path ONCE -> delta from basename to 100+ char abspath <= +25 tok!
    evs_base = extract_skeleton(src, p_base)
    evs_rel = extract_skeleton(src, p_rel)
    evs_abs = extract_skeleton(src, p_abs)

    c_base = compress_skeleton(evs_base, amortize_paths=True)
    c_rel = compress_skeleton(evs_rel, amortize_paths=True)
    c_abs = compress_skeleton(evs_abs, amortize_paths=True)

    delta_rel = c_rel.compressed_total_tokens - c_base.compressed_total_tokens
    delta_abs = c_abs.compressed_total_tokens - c_base.compressed_total_tokens
    expected_hdr_delta = _file_header_tokens(p_abs) - _file_header_tokens(p_base)
    assert 0 <= delta_rel <= 15
    assert 0 <= delta_abs <= 25
    assert abs(delta_abs - expected_hdr_delta) <= 2

    # Modes are consistent and event_id stays canonical for 100% lossless hydration (both full and short IDs)
    full_ids = [ce.event.event_id for ce in c_abs.events]
    short_ids = [_compact_event_id(ce.event) for ce in c_abs.events]
    assert all(eid.startswith(p_abs) for eid in full_ids)
    assert len(hydrate_spans(evs_abs, {p_abs: src}, full_ids)) == len(evs_abs)
    assert len(hydrate_spans(evs_abs, {p_abs: src}, short_ids)) == len(evs_abs)


def test_compress_skeleton_tight_budget_non_negative_and_empty_events_no_phantom_header():
    # Empty events -> 0 compressed tokens, 0 phantom headers
    c_empty = compress_skeleton([], amortize_paths=True)
    assert c_empty.compressed_total_tokens == 0
    assert c_empty.per_band_compressed == {}

    # Tight ceiling smaller than header + event never produces negative tokens or crashes
    src = "def alpha(x):\n    return x + 1\n\ndef beta(y):\n    return y * 2\n"
    long_p = "/" + ("dir/" * 30) + "mod.py"
    evs = extract_skeleton(src, long_p)
    tight_rack = {"MODEL": BandCompressorSpec(threshold_tokens=10, ratio=10.0, ceiling_tokens=10)}
    comp = compress_skeleton(evs, rack=tight_rack, amortize_paths=True)
    assert comp.compressed_total_tokens >= _file_header_tokens(long_p)
    assert all(v >= 0 for v in comp.per_band_compressed.values())
    assert all(ce.tokens_used >= 1 for ce in comp.events)


# ---------------------------------------------------------------------------
# 3. _demote_compressed_to_budget: Non-Inflation + Header Refund on File Drop
# ---------------------------------------------------------------------------

def test_demote_compressed_non_inflation_and_header_refund_when_file_dropped():
    p_a = "/" + ("alpha_pkg/" * 10) + "a.py"
    p_b = "/" + ("beta_pkg/" * 10) + "b.py"
    src_a = "def keep_target(x):\n    return x + 1\n"
    src_b = "def drop_other(y):\n    return y * 2\n"
    evs_a = extract_skeleton(src_a, p_a)
    evs_b = extract_skeleton(src_b, p_b)
    comp = compress_skeleton(evs_a + evs_b, sidechain_key_ids=(evs_a[0].event_id,), amortize_paths=True)
    assert comp.compressed_total_tokens == (
        _file_header_tokens(p_a) + _file_header_tokens(p_b) + sum(ce.tokens_used for ce in comp.events)
    )

    # Tight budget that fits file A (pinned key) + its header, forcing Pass 3 to drop all of file B
    hdr_a_and_ev = estimate_tokens(
        render_skeleton(
            compress_skeleton(evs_a, sidechain_key_ids=(evs_a[0].event_id,), amortize_paths=True),
            {p_a: src_a},
        )
    )
    demoted, omitted, trunc = _demote_compressed_to_budget(
        comp,
        {p_a: src_a, p_b: src_b},
        max_tokens=hdr_a_and_ev + 4,
        preserve_per_file=False,
    )
    assert trunc is True
    assert evs_b[0].event_id in omitted
    rem_paths = {ce.event.path for ce in demoted.events}
    assert rem_paths == {p_a}
    # Header token budget for dropped file B was refunded (zero phantom header for p_b!)
    expected_after = _file_header_tokens(p_a) + sum(ce.tokens_used for ce in demoted.events)
    assert demoted.compressed_total_tokens == expected_after

    # Non-inflation: long-path full event cheaper than stub never demotes to costlier stub
    long_m = "/" + ("module_path/" * 10) + "m.py"
    cheap_full = SkeletonEvent(
        event_id=f"{long_m}::tiny_fn",
        path=long_m,
        start_line=1,
        end_line=1,
        kind="func",
        band="MODEL",
        signature="def tiny_fn(very_long_param_alpha, very_long_param_beta, very_long_param_gamma) -> int",
        raw_tokens=6,
        stub_tokens=60,
        addr_tokens=40,
        novelty_crest=0.3,
        section_progress=0.0,
        full_tokens=42,
        body_terms=frozenset({"tiny_fn"}),
    )
    big_fn = SkeletonEvent(
        event_id=f"{long_m}::big_fn",
        path=long_m,
        start_line=2,
        end_line=25,
        kind="func",
        band="MODEL",
        signature="def big_fn():",
        raw_tokens=120,
        stub_tokens=45,
        addr_tokens=40,
        novelty_crest=0.3,
        section_progress=0.5,
        full_tokens=160,
        body_terms=frozenset({"big_fn"}),
    )
    src_m = "def tiny_fn(): return 1\n" + ("def big_fn():\n" + "    x = 1\n" * 23)
    comp_ni = CompressedSkeleton(
        events=(
            CompressedEvent(cheap_full, "full", amortized_event_tokens(cheap_full, "full"), "full_cheaper_than_stub"),
            CompressedEvent(big_fn, "full", amortized_event_tokens(big_fn, "full"), "multiband_fit"),
        ),
        raw_total_tokens=126,
        compressed_total_tokens=200,
        compression_ratio=1.0,
        per_band_raw={"MODEL": 126},
        per_band_compressed={"MODEL": 200},
        sidechain_active=False,
    )
    dem_ni, _, _ = _demote_compressed_to_budget(comp_ni, {long_m: src_m}, max_tokens=75)
    tiny_ce = next((ce for ce in dem_ni.events if ce.event.event_id == f"{long_m}::tiny_fn"), None)
    assert tiny_ce is None or tiny_ce.mode != "stub"


# ---------------------------------------------------------------------------
# 4. CLI (--flat / --blind safety) & MCP tool_prism_skeleton / packet / CLM-02
# ---------------------------------------------------------------------------

def test_cli_flat_and_blind_safety_and_mcp_path_invariance_clm02(tmp_path: Path, capsys):
    sections = "".join(
        f"== Heading {i:02d} ==\n" + f"Detail line {i} describing stratigraphy and wing anatomy.\n" * 5
        for i in range(25)
    )
    shallow = tmp_path / "shallow.wikitext"
    deep_dir = tmp_path / "a" / "very" / "deeply" / "nested" / "research" / "archive" / "folder" / "vol064"
    deep_dir.mkdir(parents=True)
    deep = deep_dir / "shallow.wikitext"
    shallow.write_text(sections, encoding="utf-8")
    deep.write_text(sections, encoding="utf-8")

    # CLI default, --flat, and --blind all succeed cleanly
    assert skeleton_cli_main([str(deep)]) == 0
    out_def = capsys.readouterr().out
    assert f"## {deep.as_posix()}" in out_def

    assert skeleton_cli_main(["--flat", str(deep)]) == 0
    out_flat = capsys.readouterr().out
    assert f"## {deep.as_posix()}" not in out_flat

    assert skeleton_cli_main(["--blind", str(deep)]) == 0
    out_blind = capsys.readouterr().out
    assert "vol064" not in out_blind and "@F0" in out_blind

    # MCP tool_prism_skeleton & tool_prism_packet + CLM-02 budget intact
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    resp = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert resp is not None
    assert len(resp["result"]["tools"]) == 7
    assert len(json.dumps(resp, separators=(",", ":"))) / 4.0 < 1000

    sk_s = srv.tool_prism_skeleton({"paths": ["shallow.wikitext"], "passthrough_below_tokens": 0})
    sk_d = srv.tool_prism_skeleton({"paths": [deep.relative_to(tmp_path).as_posix()], "passthrough_below_tokens": 0})
    assert sk_s["ok"] is True and sk_d["ok"] is True
    assert abs(sk_d["skeleton_tokens"] - sk_s["skeleton_tokens"]) <= 25
    assert sk_s["events_summary"] == sk_d["events_summary"]

    pkt_s = srv.tool_prism_packet({"paths": ["shallow.wikitext"], "task": "wing anatomy", "budget_tokens": 2000})
    pkt_d = srv.tool_prism_packet({"paths": [deep.relative_to(tmp_path).as_posix()], "task": "wing anatomy", "budget_tokens": 2000})
    assert pkt_s["ok"] is True and pkt_d["ok"] is True
    assert abs(pkt_d["packet_tokens"] - pkt_s["packet_tokens"]) <= 35


# ---------------------------------------------------------------------------
# 5. Guarded Live Vol. 064 Benchmark (skipped if prism-library absent in SPL)
# ---------------------------------------------------------------------------

def test_live_vol064_archaeopteryx_path_length_invariance_if_mounted():
    vol64 = Path("/Users/seangrady/prism-library/books/064-archaeopteryx/sources")
    wiki_fp = vol64 / "archaeopteryx_fa_1391665370.wikitext"
    md_fp = vol64 / "archaeopteryx_fa_1391665370.md"
    if not (wiki_fp.is_file() and md_fp.is_file()):
        pytest.skip("external prism-library Vol. 064 sources not mounted")

    wiki_src = wiki_fp.read_text(encoding="utf-8", errors="replace")
    md_src = md_fp.read_text(encoding="utf-8", errors="replace")

    prefix_rel = "books/064-archaeopteryx/sources/"
    prefix_abs = "/very/deep/nested/archive/research/workspace/corpus/books/064-archaeopteryx/sources/"

    results: dict[str, dict[str, int]] = {"wikitext": {}, "md": {}}
    for fmt, fname, src in (("wikitext", wiki_fp.name, wiki_src), ("md", md_fp.name, md_src)):
        for label, p in (
            ("basename", fname),
            ("relpath", prefix_rel + fname),
            ("abspath", prefix_abs + fname),
        ):
            evs = extract_skeleton(src, p)
            comp = compress_skeleton(evs, amortize_paths=True)
            rend = render_skeleton(comp, {p: src})
            results[fmt][label] = comp.compressed_total_tokens
            # Lossless hydration for every emitted full and short ID
            full_ids = [ce.event.event_id for ce in comp.events]
            short_ids = [_compact_event_id(ce.event) for ce in comp.events]
            assert len(hydrate_spans(evs, {p: src}, full_ids)) == len(evs)
            assert len(hydrate_spans(evs, {p: src}, short_ids)) == len(evs)
            assert estimate_tokens(rend) < estimate_tokens(src)

    # Path depth delta from basename -> ~120-char abspath must be <= +25 tok (single ## header only)
    assert 0 <= results["wikitext"]["abspath"] - results["wikitext"]["basename"] <= 25
    assert 0 <= results["md"]["abspath"] - results["md"]["basename"] <= 25

    # Winner invariance: .wikitext beats .md across ALL 3 path depths (never flips!)
    for label in ("basename", "relpath", "abspath"):
        assert results["wikitext"][label] < results["md"][label], f"Winner flipped at {label}: {results}"
