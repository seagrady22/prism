"""Tests for Wave 3 Slice 5B: Vol. 064 Path-Length Stub Tax Elimination."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from prism.bands import BandCompressorSpec
from prism.bio_primitives import apply_stop_brake_pinning
from prism.dsp_fx import (
    apply_anti_alias_oversample,
    apply_cross_adaptive_unmask,
    apply_lookahead_soft_knee,
    apply_split_band_deesser,
    compute_frame_stats,
    compute_token_ledger,
)
from prism.mcp_server import PrismMCPServer, _clip_utf8_bytes, _demote_compressed_to_budget, _rebuild_compressed
from prism.skeleton import (
    CompressedEvent,
    CompressedSkeleton,
    _compact_event_id,
    _file_header_tokens,
    amortized_event_tokens,
    compress_skeleton,
    estimate_tokens,
    event_mode_tokens,
    extract_skeleton,
    header_tokens_by_band,
    hydrate_spans,
    main as skeleton_cli_main,
    render_skeleton,
)
from prism.skeleton_types import SkeletonEvent
from prism.synth import apply_reverb_halo, phaser_order_events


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


# ---------------------------------------------------------------------------
# 6. Round-2 Regressions (H1, H2a/H2b, M1-M9)
# ---------------------------------------------------------------------------

def test_h1_deep_path_packet_and_deesser_zero_spurious_gating(tmp_path: Path):
    src20 = "".join(f"def fn{i}(): return {i}\n" for i in range(20))
    short_f = tmp_path / "a.py"
    deep_rel = ("d/" * 50) + "a.py"
    deep_f = tmp_path / deep_rel
    deep_f.parent.mkdir(parents=True)
    short_f.write_text(src20, encoding="utf-8")
    deep_f.write_text(src20, encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    pkt_s = srv.tool_prism_packet({
        "paths": ["a.py"], "budget_tokens": 1000, "task": "unrelated",
        "passthrough_below_tokens": 0, "focus_top_k": 0,
    })
    pkt_d = srv.tool_prism_packet({
        "paths": [deep_rel], "budget_tokens": 1000, "task": "unrelated",
        "passthrough_below_tokens": 0, "focus_top_k": 0,
    })
    assert pkt_s["ok"] is True and pkt_d["ok"] is True
    assert pkt_s["frame_stats"]["gated_count"] == 0
    assert pkt_d["frame_stats"]["gated_count"] == 0
    assert pkt_s["included_events"] == pkt_d["included_events"] == 20
    # FrameStats and zero-sum Token Ledger include amortized ## path header tokens consistently
    hdr_delta = _file_header_tokens(deep_rel) - _file_header_tokens("a.py")
    assert 0 <= pkt_d["frame_stats"]["compressed_tokens"] - pkt_s["frame_stats"]["compressed_tokens"] <= hdr_delta
    assert pkt_d["frame_stats"]["compressed_tokens"] == pkt_d["token_ledger"]["accounted_tokens"]
    assert pkt_s["frame_stats"]["compressed_tokens"] == pkt_s["token_ledger"]["accounted_tokens"]
    assert pkt_d["token_ledger"]["balanced"] is True
    assert pkt_d["token_ledger"]["sum_signed_tokens"] == 0
    hdr_rows = [e for e in pkt_d["token_ledger"]["entries"] if e["account"] == "headers"]
    assert hdr_rows == [{"account": "headers", "signed_tokens": -_file_header_tokens(deep_rel)}]

    # Default compute_token_ledger without header_tokens stays 6-entry backward compatible
    legacy_led = compute_token_ledger(100, full_tokens=20, stub_tokens=10, addr_tokens=5)
    assert all(e["account"] != "headers" for e in legacy_led["entries"])
    assert legacy_led["balanced"] is True


def test_h2a_skeleton_hard_utf8_budget_and_passthrough_newline(tmp_path: Path):
    cjk_f = tmp_path / "cjk.py"
    cjk_f.write_text('def foo():\n    return "' + ("界" * 80) + '"\n', encoding="utf-8")
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    # Pin foo as sidechain key so it stays full and hits the UTF-8 emergency clip at max_tokens=64
    sk = srv.tool_prism_skeleton({
        "paths": ["cjk.py"], "max_tokens": 64, "passthrough_below_tokens": 0,
        "sidechain_key_ids": ["cjk.py::foo"],
    })
    assert sk["ok"] is True
    assert sk["truncated"] is True
    assert sk["skeleton_tokens"] <= 64
    assert estimate_tokens(sk["skeleton"]) == sk["skeleton_tokens"] <= 64

    # Single giant CJK line pinned full at 64 tok refuses header-only clip (M11) & succeeds on retry #1;
    # _clip_text_to_token_budget clips a single giant CJK line on a clean UTF-8 boundary <= 64 tok
    from prism.mcp_server import _clip_text_to_token_budget

    one_ln = tmp_path / "one_cjk.py"
    one_cjk_src = 'X = "' + ("界" * 120) + '"\n'
    one_ln.write_text(one_cjk_src, encoding="utf-8")
    sk1 = srv.tool_prism_skeleton({
        "paths": ["one_cjk.py"], "max_tokens": 64, "passthrough_below_tokens": 0,
        "sidechain_key_ids": ["one_cjk.py::X"],
    })
    assert sk1["ok"] is False and sk1["min_budget_tokens"] > 64
    sk1_retry = srv.tool_prism_skeleton({
        "paths": ["one_cjk.py"], "max_tokens": sk1["min_budget_tokens"], "passthrough_below_tokens": 0,
        "sidechain_key_ids": ["one_cjk.py::X"],
    })
    assert sk1_retry["ok"] is True and sk1_retry["skeleton_tokens"] <= sk1["min_budget_tokens"]
    clipped_cjk = _clip_text_to_token_budget(one_cjk_src, 64)
    assert "[clipped to budget]" in clipped_cjk and estimate_tokens(clipped_cjk) <= 64
    clipped_cjk.encode("utf-8")  # valid UTF-8 boundary

    # Passthrough trailing newline boundary (258B block + '\n' = 259B = 65 tok > 64) never overflows
    for n in range(130, 210):
        pf = tmp_path / f"pt_{n}.py"
        pf.write_text('x = "' + ("a" * n) + '"\n', encoding="utf-8")
        res = srv.tool_prism_skeleton({"paths": [f"pt_{n}.py"], "max_tokens": 64, "passthrough_below_tokens": 1000})
        assert res["ok"] is True
        assert res["skeleton_tokens"] <= 64 and estimate_tokens(res["skeleton"]) <= 64


def test_h2b_packet_hard_utf8_budget_pinned_long_task_and_deep_path(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    # Case 1: min_check passes <= 128, pinned body pushes past 128 -> clips cleanly to <= 128
    pin_f = tmp_path / "s.py"
    pin_f.write_text("def a():\n" + "    x = 1\n" * 20 + "    return x\n", encoding="utf-8")
    r_clip = srv.tool_prism_packet({
        "paths": ["s.py"], "task": "a " + ("z" * 100),
        "sidechain_key_ids": ["s.py::a"], "budget_tokens": 128, "passthrough_below_tokens": 0,
    })
    assert r_clip["ok"] is True
    assert r_clip["truncated"] is True
    assert r_clip["packet_tokens"] == estimate_tokens(r_clip["packet"]) <= 128

    # Case 2: pinned key + 185-char task AND deep path at budget_tokens=128 NEVER silently exceed 128
    r_long = srv.tool_prism_packet({
        "paths": ["s.py"], "task": "z" * 185,
        "sidechain_key_ids": ["s.py::a"], "budget_tokens": 128, "passthrough_below_tokens": 0,
    })
    if r_long["ok"]:
        assert r_long["packet_tokens"] == estimate_tokens(r_long["packet"]) <= 128
    else:
        assert r_long["min_budget_tokens"] > 128

    deep_rel = ("d/" * 50) + "a.py"
    deep_f = tmp_path / deep_rel
    deep_f.parent.mkdir(parents=True)
    deep_f.write_text("def fn0(): return 0\n", encoding="utf-8")
    r_deep = srv.tool_prism_packet({
        "paths": [deep_rel], "task": "fn0", "budget_tokens": 128, "passthrough_below_tokens": 0,
    })
    if r_deep["ok"]:
        assert r_deep["packet_tokens"] == estimate_tokens(r_deep["packet"]) <= 128
    else:
        assert r_deep["min_budget_tokens"] > 128

    # Case 3: unparsed file whose header + footer alone exceed budget_tokens=128 -> clean budget error
    huge_bin_rel = ("very_long_segment/" * 15) + "blob.bin"
    huge_bin = tmp_path / huge_bin_rel
    huge_bin.parent.mkdir(parents=True)
    huge_bin.write_text("opaque data\n", encoding="utf-8")
    r_hdr = srv.tool_prism_packet({
        "paths": [huge_bin_rel], "task": "t" * 180, "budget_tokens": 128, "passthrough_below_tokens": 0,
    })
    assert r_hdr["ok"] is False and r_hdr["min_budget_tokens"] > 128


def test_m1_m8_amortized_full_ceil_and_synthetic_ordering_and_prefilter():
    # M1: def a(x:int):pass -> amortized full=11 > stub=10, never falsely triggers full_cheaper_than_stub
    evs = extract_skeleton("def a(x:int):pass\n", "a.py")
    assert amortized_event_tokens(evs[0], "full") == 11
    assert amortized_event_tokens(evs[0], "stub") == 10
    pad = SkeletonEvent("a.py::pad", "a.py", 2, 10, "const", "MODEL", "X = 1", 20, 12, 8, 0.0, 0.5, 25)
    comp = compress_skeleton([evs[0], pad], rack={"MODEL": BandCompressorSpec(20, 8, 20)}, amortize_paths=True)
    assert comp.events[0].mode == "stub"
    assert comp.events[0].reason == "multiband_limit"

    # M8a: synthetic full < stub ordering never inverts under deep path
    p_long = ("d/" * 30) + "m.py"
    syn = SkeletonEvent(
        event_id=f"{p_long}::f", path=p_long, start_line=1, end_line=1, kind="func", band="MODEL",
        signature="def f():", raw_tokens=20, stub_tokens=51, addr_tokens=40,
        novelty_crest=0.5, section_progress=0.0, full_tokens=50,
    )
    assert amortized_event_tokens(syn, "full") < amortized_event_tokens(syn, "stub")

    # M8b: synthetic stub_tokens=900 does not poison _fits prefilter on valid <= 65 candidate
    src = "def alpha():\n" + "    x = 1\n" * 20 + "    return x\n\ndef beta():\n    return 2\n"
    evs2 = extract_skeleton(src, "m8.py")
    bad_stub = SkeletonEvent(
        event_id=evs2[1].event_id, path="m8.py", start_line=evs2[1].start_line, end_line=evs2[1].end_line,
        kind="func", band="MODEL", signature=evs2[1].signature,
        raw_tokens=evs2[1].raw_tokens, stub_tokens=900, addr_tokens=evs2[1].addr_tokens,
        novelty_crest=0.5, section_progress=0.5, full_tokens=evs2[1].full_tokens,
    )
    comp_syn = CompressedSkeleton(
        events=(
            CompressedEvent(evs2[0], "full", evs2[0].full_tokens, "multiband_fit"),
            CompressedEvent(bad_stub, "stub", 900, "multiband_limit"),
        ),
        raw_total_tokens=evs2[0].raw_tokens + bad_stub.raw_tokens,
        compressed_total_tokens=evs2[0].full_tokens + 900,
        compression_ratio=1.0, per_band_raw={}, per_band_compressed={}, sidechain_active=False,
    )
    dem, om, trunc = _demote_compressed_to_budget(comp_syn, {"m8.py": src}, max_tokens=65)
    assert not om and not trunc and len(dem.events) == 2
    assert estimate_tokens(render_skeleton(dem, {"m8.py": src})) <= 65


def test_m2_m3_contiguous_run_headers_and_noop_rebuild_identity():
    # M2: interleaved [a[0], b[0], a[1]] emits 3 headers -> charges 3 headers
    ea = extract_skeleton("def a1(): return 1\ndef a2(): return 2\n", "pkg/a.py")
    eb = extract_skeleton("def b1(): return 1\n", "pkg/b.py")
    inter = [ea[0], eb[0], ea[1]]
    hdrs = header_tokens_by_band(inter, amortize_paths=True)
    expected_hdr = 2 * _file_header_tokens("pkg/a.py") + _file_header_tokens("pkg/b.py")
    assert sum(hdrs.values()) == expected_hdr
    ci = compress_skeleton(inter, amortize_paths=True)
    assert ci.compressed_total_tokens == expected_hdr + sum(ce.tokens_used for ce in ci.events)
    rend = render_skeleton(ci, {"pkg/a.py": "def a1(): return 1\ndef a2(): return 2\n", "pkg/b.py": "def b1(): return 1\n"})
    assert rend.count("## pkg/a.py") == 2 and rend.count("## pkg/b.py") == 1

    # M3: no-op _rebuild_compressed preserves per_band_compressed identically even across bands
    e_m = SkeletonEvent("p/a.py::m", "p/a.py", 1, 2, "func", "MODEL", "def m():", 5, 10, 6, 0.1, 0.0, 12, frozenset({"m"}))
    e_c = SkeletonEvent("p/a.py::c", "p/a.py", 3, 4, "func", "CONTRACT", "def c():", 5, 10, 6, 0.9, 0.5, 12, frozenset({"c"}))
    c3 = compress_skeleton([e_m, e_c], sidechain_key_ids=("p/a.py::c",), amortize_paths=True)
    r3 = _rebuild_compressed(c3, c3.events, amortize_paths=True)
    assert c3.per_band_compressed == r3.per_band_compressed
    assert c3.compressed_total_tokens == r3.compressed_total_tokens


def test_m4_demote_explicit_and_inferred_accounting_mode():
    deep_p = ("d/" * 25) + "mod.py"
    src = "".join(f"def fn_{i}(x):\n    return x + {i}\n" for i in range(12))
    evs = extract_skeleton(src, deep_p)

    # Legacy flat compress_skeleton(evs) stays flat on both large AND tight budgets when amortize_paths=None
    flat_c = compress_skeleton(evs, amortize_paths=False)
    for budget in (500, 80):
        dem_flat, _, _ = _demote_compressed_to_budget(flat_c, {deep_p: src}, max_tokens=budget)
        assert dem_flat.compressed_total_tokens == sum(ce.tokens_used for ce in dem_flat.events)
        assert all(ce.tokens_used == event_mode_tokens(ce.event, ce.mode, amortize_paths=False) for ce in dem_flat.events)

    # Amortized comp passed with blind=True stays amortized (never mixes conventions)
    amort_c = compress_skeleton(evs, amortize_paths=True)
    dem_ab, _, _ = _demote_compressed_to_budget(amort_c, {deep_p: src}, max_tokens=70, blind=True)
    expected_hdr = sum(header_tokens_by_band(dem_ab.events, amortize_paths=True).values())
    assert dem_ab.compressed_total_tokens == expected_hdr + sum(ce.tokens_used for ce in dem_ab.events)
    assert all(ce.tokens_used == amortized_event_tokens(ce.event, ce.mode) for ce in dem_ab.events)

    # Explicit amortize_paths=True overrides flat input cleanly when demoting
    dem_exp, _, _ = _demote_compressed_to_budget(flat_c, {deep_p: src}, max_tokens=80, amortize_paths=True)
    exp_hdr = sum(header_tokens_by_band(dem_exp.events, amortize_paths=True).values())
    assert dem_exp.compressed_total_tokens == exp_hdr + sum(ce.tokens_used for ce in dem_exp.events)
    assert all(ce.tokens_used == amortized_event_tokens(ce.event, ce.mode) for ce in dem_exp.events)


def test_m5_demote_pass1a_non_inflation_with_pi_and_call_edges():
    src = (
        "def aaa(): return 1\n"
        "def long_callee_alpha_name():\n    x = 1\n    y = 2\n    return x + y\n"
        "def long_callee_beta_name():\n    x = 3\n    y = 4\n    return x + y\n"
        "def long_callee_gamma_name():\n    x = 5\n    y = 6\n    return x + y\n"
    )
    evs = extract_skeleton(src, "p.py")
    full_c = _rebuild_compressed(
        compress_skeleton(evs, amortize_paths=True),
        [CompressedEvent(e, "full", amortized_event_tokens(e, "full"), "multiband_fit") for e in evs],
        amortize_paths=True,
    )
    edges = {"p.py::aaa": ("p.py::long_callee_alpha_name", "p.py::long_callee_beta_name", "p.py::long_callee_gamma_name")}
    target_c = _rebuild_compressed(
        full_c,
        [full_c.events[0], *(CompressedEvent(e, "stub", amortized_event_tokens(e, "stub"), "multiband_fit") for e in evs[1:])],
        amortize_paths=True,
    )
    target_tok = estimate_tokens(render_skeleton(target_c, {"p.py": src}, call_edges=edges, position_independent=True))
    dem, om, _ = _demote_compressed_to_budget(
        full_c, {"p.py": src}, max_tokens=target_tok + 2, call_edges=edges, position_independent=True, amortize_paths=True
    )
    aaa_ce = next(ce for ce in dem.events if ce.event.event_id == "p.py::aaa")
    assert aaa_ce.mode == "full" and not om


def test_m6_reverb_halo_dsp_fx_and_phaser_amortized_parity():
    src = "def root():\n    return leaf()\n\ndef leaf():\n    return 1\n"
    short_p = "r.py"
    deep_p = ("d/" * 40) + "r.py"
    for p in (short_p, deep_p):
        evs = extract_skeleton(src, p)
        base = compress_skeleton(evs, sidechain_key_ids=(evs[0].event_id,), amortize_paths=True)
        seeded = _rebuild_compressed(
            base,
            [base.events[0], CompressedEvent(evs[1], "addr", amortized_event_tokens(evs[1], "addr"), "sidechain_ducked")],
            amortize_paths=True,
        )
        out, meta = apply_reverb_halo(
            seeded, evs, {p: src}, seed_ids=[evs[0].event_id], max_added_tokens=8, amortize_paths=True
        )
        assert meta["promoted_hop1"] == 1
        assert out.events[1].mode == "stub"
        assert out.compressed_total_tokens == _file_header_tokens(p) + sum(ce.tokens_used for ce in out.events)
        fstats = compute_frame_stats(out, {p: src}, amortize_paths=True)
        assert fstats["compressed_tokens"] == out.compressed_total_tokens

    # Phaser reorder recomputes contiguous-run headers accurately when amortize_paths=True
    sa = "def k(): return 1\ndef a(): return 2\n"
    sb = "def b(): return 3\n"
    ea = extract_skeleton(sa, "x/a.py")
    eb = extract_skeleton(sb, "x/b.py")
    mixed = _rebuild_compressed(
        compress_skeleton(ea + eb, amortize_paths=True),
        [
            CompressedEvent(ea[0], "addr", amortized_event_tokens(ea[0], "addr"), "multiband_limit"),
            CompressedEvent(eb[0], "stub", amortized_event_tokens(eb[0], "stub"), "task"),
            CompressedEvent(ea[1], "full", amortized_event_tokens(ea[1], "full"), "sidechain_key"),
        ],
        amortize_paths=True,
    )
    phased = phaser_order_events(mixed, amortize_paths=True)
    exp_ph_hdr = sum(header_tokens_by_band(phased.events, amortize_paths=True).values())
    assert phased.compressed_total_tokens == exp_ph_hdr + sum(ce.tokens_used for ce in phased.events)

    # Split-band deesser, unmask, soft-knee, anti-alias all keep amortized header accounting
    src_multi_a = "".join(f"CONST_{i} = {i}\n" for i in range(6)) + "def work_a(x):\n    if x < 0:\n        raise ValueError()\n    if x == 0:\n        return 0\n    return x * 2\n"
    src_multi_b = "".join(f"def helper_b_{i}(x):\n    return x + {i}\n" for i in range(10))
    pa = ("deep/" * 20) + "a.py"
    pb = ("deep/" * 20) + "b.py"
    evs_ab = extract_skeleton(src_multi_a, pa) + extract_skeleton(src_multi_b, pb)
    c_ab = compress_skeleton(evs_ab, amortize_paths=True)
    c_de, _, _ = apply_split_band_deesser(c_ab, 200, task="work_a", amortize_paths=True)
    assert c_de.compressed_total_tokens == sum(header_tokens_by_band(c_de.events, amortize_paths=True).values()) + sum(ce.tokens_used for ce in c_de.events)
    c_sk, _ = apply_lookahead_soft_knee(c_de, 180, task="work_a", amortize_paths=True)
    assert c_sk.compressed_total_tokens == sum(header_tokens_by_band(c_sk.events, amortize_paths=True).values()) + sum(ce.tokens_used for ce in c_sk.events)
    c_un, _ = apply_cross_adaptive_unmask(c_sk, anchor_path=pa, task="work_a", collision_floor_tokens=20, amortize_paths=True)
    assert c_un.compressed_total_tokens == sum(header_tokens_by_band(c_un.events, amortize_paths=True).values()) + sum(ce.tokens_used for ce in c_un.events)
    c_aa, _ = apply_anti_alias_oversample(c_un, {pa: src_multi_a, pb: src_multi_b}, task="work_a", headroom_tokens=100, amortize_paths=True)
    assert c_aa.compressed_total_tokens == sum(header_tokens_by_band(c_aa.events, amortize_paths=True).values()) + sum(ce.tokens_used for ce in c_aa.events)


def test_m7_min_check_byte_ranking_and_position_independent(tmp_path: Path):
    paths = []
    for k in range(5):
        f = tmp_path / f"f{k}.py"
        f.write_text(
            ("\n" * 1200)
            + f"def a{k}():\n    return {k}\n\n"
            + f"def a{k}_x():\n    return {k}\n",
            encoding="utf-8",
        )
        paths.append(f"f{k}.py")
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    r_no = srv.tool_prism_packet({
        "paths": paths, "task": "t", "budget_tokens": 128,
        "passthrough_below_tokens": 0, "position_independent": False,
    })
    r_pi = srv.tool_prism_packet({
        "paths": paths, "task": "t", "budget_tokens": 128,
        "passthrough_below_tokens": 0, "position_independent": True,
    })
    assert r_no["ok"] is False and r_no["min_budget_tokens"] > 128
    assert r_pi["ok"] is True and r_pi["packet_tokens"] <= 128


def test_m9_demote_collapse_gaps_orphan_header_and_interleaved_drop():
    pa = ("alpha_dir/" * 12) + "a.py"
    pb = ("beta_dir/" * 12) + "b.py"
    sa = "def keep_a():\n    return 1\n"
    sb = "".join(f"def drop_b_{i}():\n    return {i}\n" for i in range(6))
    ea = extract_skeleton(sa, pa)
    eb = extract_skeleton(sb, pb)
    c9 = compress_skeleton(ea + eb, sidechain_key_ids=(ea[0].event_id,), amortize_paths=True)
    rend_orphan = render_skeleton(
        _rebuild_compressed(c9, [c9.events[0]], amortize_paths=True),
        {pa: sa, pb: sb},
        collapse_gaps=True,
        all_events_by_path={pa: ea, pb: eb},
    )
    assert f"## {pb}" in rend_orphan
    orphan_tok = estimate_tokens(rend_orphan)
    full_tok = estimate_tokens(
        render_skeleton(c9, {pa: sa, pb: sb}, collapse_gaps=True, all_events_by_path={pa: ea, pb: eb})
    )
    assert full_tok > orphan_tok
    dem, om, trunc = _demote_compressed_to_budget(
        c9, {pa: sa, pb: sb}, max_tokens=orphan_tok + 1,
        collapse_gaps=True, all_events_by_path={pa: ea, pb: eb}, amortize_paths=True,
    )
    assert trunc is True and all(e.event_id in om for e in eb)
    actual = estimate_tokens(
        render_skeleton(dem, {pa: sa, pb: sb}, collapse_gaps=True, all_events_by_path={pa: ea, pb: eb})
    )
    assert actual <= orphan_tok + 1

    # Interleaved [a[0], b[0], a[1]] dropping b[0] merges the two a runs -> only 1 ## a header
    sa2 = "def a1():\n    return 1\n\ndef a2():\n    return 2\n"
    ea2 = extract_skeleton(sa2, pa)
    sb1 = "def drop_b():\n    return 2\n"
    eb1 = extract_skeleton(sb1, pb)
    inter_c = compress_skeleton([ea2[0], eb1[0], ea2[1]], sidechain_key_ids=(ea2[0].event_id, ea2[1].event_id), amortize_paths=True)
    rend_merged = render_skeleton(
        _rebuild_compressed(inter_c, [inter_c.events[0], inter_c.events[2]], amortize_paths=True),
        {pa: sa2, pb: sb1},
    )
    assert rend_merged.count(f"## {pa}") == 1 and f"## {pb}" not in rend_merged
    dem_i, om_i, trunc_i = _demote_compressed_to_budget(
        inter_c, {pa: sa2, pb: sb1}, max_tokens=estimate_tokens(rend_merged) + 2, amortize_paths=True,
    )
    assert trunc_i is True and eb1[0].event_id in om_i
    assert dem_i.compressed_total_tokens == _file_header_tokens(pa) + sum(ce.tokens_used for ce in dem_i.events)


# ---------------------------------------------------------------------------
# 7. Round-3 Regressions (H-1, H-2, _clip_utf8_bytes, M-1..M-7)
# ---------------------------------------------------------------------------

def test_r3_h1_packet_cache_never_bypasses_hard_budget(tmp_path: Path):
    cf = tmp_path / "conftest.py"
    cf.write_text(
        "".join(f"def fixture_{i}(request):\n    return request.param + {i}\n\n" for i in range(15)),
        encoding="utf-8",
    )
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    p256 = srv.tool_prism_packet({
        "paths": ["conftest.py"], "task": "fixture", "budget_tokens": 256, "passthrough_below_tokens": 0,
    })
    assert p256["ok"] is True and p256["packet_tokens"] <= 256
    # Smaller budget must NOT reuse oversized 256-budget cached packet (must build fresh <= 128)
    p128 = srv.tool_prism_packet({
        "paths": ["conftest.py"], "task": "fixture", "budget_tokens": 128, "passthrough_below_tokens": 0,
    })
    if p128["ok"]:
        assert p128["packet_tokens"] == estimate_tokens(p128["packet"]) <= 128
        assert not p128.get("packet_cache", {}).get("hit")
    else:
        assert p128["min_budget_tokens"] > 128


def test_r3_h2_clip_utf8_bytes_and_alt_modes_hard_budget(tmp_path: Path):
    # Exact UTF-8 codepoint boundary preservation
    assert _clip_utf8_bytes("界a", 3) == "界"
    assert _clip_utf8_bytes("界a", 2) == ""
    assert _clip_utf8_bytes("界a", 1) == ""
    assert _clip_utf8_bytes("a界b", 4) == "a界"
    assert _clip_utf8_bytes("a界b", 3) == "a"
    assert _clip_utf8_bytes("😀x", 4) == "😀"
    assert _clip_utf8_bytes("😀x", 3) == ""

    cf = tmp_path / "conftest.py"
    cf.write_text(
        "".join(f"def fixture_{i}(request):\n    return request.param + {i}\n\n" for i in range(10)),
        encoding="utf-8",
    )
    dp1 = ("deep_dir/" * 15) + "f1.py"
    dp2 = ("deep_dir/" * 15) + "f2.py"
    (tmp_path / dp1).parent.mkdir(parents=True)
    (tmp_path / dp1).write_text("def alpha(x):\n    return x + 1\n", encoding="utf-8")
    (tmp_path / dp2).write_text("def beta(y):\n    return y + 2\n", encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    for mode in ("granular", "mid_side", "ambisonic", "vocoder"):
        paths_cjk = ["conftest.py", dp2] if mode == "mid_side" else ["conftest.py"]
        r_cjk = srv.tool_prism_packet({"paths": paths_cjk, "task": "界" * 160, "mode": mode, "budget_tokens": 128})
        assert (not r_cjk["ok"]) or (r_cjk["packet_tokens"] == estimate_tokens(r_cjk["packet"]) <= 128)
        r_dp = srv.tool_prism_packet({"paths": [dp1, dp2], "task": "alpha beta", "mode": mode, "budget_tokens": 128})
        assert (not r_dp["ok"]) or (r_dp["packet_tokens"] == estimate_tokens(r_dp["packet"]) <= 128)
        s_dp = srv.tool_prism_skeleton({"paths": [dp1, dp2], "task": "alpha beta", "mode": mode, "max_tokens": 128})
        assert (not s_dp["ok"]) or (s_dp["packet_tokens"] == estimate_tokens(s_dp["packet"]) <= 128)


def test_r3_m1_m2_m3_explicit_flat_override_synthetic_order_and_missing_source():
    # M-1: explicit amortize_paths=False on amortized input normalizes all items cleanly
    p_m1 = ("d/" * 25) + "m1.py"
    src_m1 = "def foo(x):\n" + "    x += 1\n" * 20 + "    return x\n"
    evs_m1 = extract_skeleton(src_m1, p_m1)
    c_m1 = compress_skeleton(evs_m1, focus_ids=[evs_m1[0].event_id], amortize_paths=True)
    dem_m1, om_m1, _ = _demote_compressed_to_budget(c_m1, {p_m1: src_m1}, 65, amortize_paths=False)
    assert len(dem_m1.events) == 1 and dem_m1.events[0].mode == "stub" and not om_m1
    assert dem_m1.events[0].tokens_used == evs_m1[0].stub_tokens
    assert dem_m1.compressed_total_tokens == evs_m1[0].stub_tokens
    # Also normalizes before early return when already under budget
    dem_early, _, _ = _demote_compressed_to_budget(c_m1, {p_m1: src_m1}, 500, amortize_paths=False)
    assert dem_early.events[0].tokens_used == evs_m1[0].full_tokens
    assert dem_early.compressed_total_tokens == evs_m1[0].full_tokens

    # M-2: non-extracted synthetic full=8 < stub=10 preserves strict full < stub ordering
    e_m2 = SkeletonEvent("a.py::a", "a.py", 1, 1, "func", "MODEL", "def a():", 2, 10, 7, 0.5, 0.0, 8)
    assert amortized_event_tokens(e_m2, "full") < amortized_event_tokens(e_m2, "stub")

    # M-3: missing path in sources_by_path renders header-only (no phantom raw_tokens in pre-estimate)
    ea = SkeletonEvent("x.py::a", "x.py", 1, 50, "func", "MODEL", "def a():", 500, 10, 6, 0.5, 0.0, 510)
    sy = "def b():\n" + "    x = 1\n" * 20 + "    return x\n"
    eb = extract_skeleton(sy, "y.py")[0]
    c_m3 = CompressedSkeleton(
        events=(
            CompressedEvent(ea, "full", amortized_event_tokens(ea, "full"), "sidechain_key"),
            CompressedEvent(eb, "full", amortized_event_tokens(eb, "full"), "multiband_fit"),
        ),
        raw_total_tokens=500 + eb.raw_tokens, compressed_total_tokens=600, compression_ratio=1.0,
        per_band_raw={}, per_band_compressed={}, sidechain_active=True,
    )
    dem_m3, om_m3, _ = _demote_compressed_to_budget(c_m3, {"y.py": sy}, 65, amortize_paths=True)
    assert len(dem_m3.events) == 2 and not om_m3


def test_r3_m4_stop_brake_amortized_headroom_and_honest_final_survival(tmp_path: Path):
    src = "".join(f"def check_{i}(x):\n    assert True\n    return x + {i}\n\n" for i in range(4))
    evs = extract_skeleton(src, "brakes.py")
    base = _rebuild_compressed(
        compress_skeleton(evs, amortize_paths=True),
        [CompressedEvent(e, "addr", amortized_event_tokens(e, "addr"), "multiband_limit") for e in evs],
        amortize_paths=True,
    )
    # Tight headroom (15 tok) must respect true amortized full-addr delta (~6 tok each -> at most 2 pinned, not 4!)
    pinned_c, pin_meta = apply_stop_brake_pinning(
        base, {"brakes.py": src}, max_pins=4, headroom_tokens=15, amortize_paths=True
    )
    assert pin_meta["added_tokens"] <= 15
    assert len(pin_meta["pinned_events"]) < 4
    assert pinned_c.compressed_total_tokens == _file_header_tokens("brakes.py") + sum(ce.tokens_used for ce in pinned_c.events)

    # End-to-end packet at budget_tokens=128 reports true post-demotion/post-clip brake survival
    bf = tmp_path / "brakes.py"
    bf.write_text(src, encoding="utf-8")
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    res = srv.tool_prism_packet({
        "paths": ["brakes.py"], "task": "check", "budget_tokens": 128, "passthrough_below_tokens": 0,
    })
    assert res["ok"] is True and res["packet_tokens"] <= 128
    assert res["stop_brake_gate"]["survived_brakes"] == res["packet"].count("assert True")


def test_r3_m5_deesser_interleaved_header_elimination_avoids_overgating():
    pa = ("a" * 195) + "/a.py"
    pb = ("b" * 195) + "/b.py"
    sa = "".join(f"def a{i}(): return {i}\n" for i in range(4))
    sb = "".join(f"def b{i}(): return {i}\n" for i in range(4))
    ea = extract_skeleton(sa, pa)
    eb = extract_skeleton(sb, pb)
    inter = [ea[0], eb[0], *ea[1:], *eb[1:]]
    c_in = _rebuild_compressed(
        compress_skeleton(inter, amortize_paths=True),
        [CompressedEvent(e, "addr", amortized_event_tokens(e, "addr"), "multiband_limit") for e in inter],
        amortize_paths=True,
    )
    assert c_in.compressed_total_tokens > 240
    rebuilt, gated, meta = apply_split_band_deesser(
        c_in, budget_tokens=500, addr_floor_cap_min=240, addr_floor_cap_ratio=0.45, amortize_paths=True
    )
    # Dropping a[0] eliminates a 51-tok singleton header run -> floor drops <= 240 after 1 drop (not 3!)
    assert len(gated) == 1
    assert rebuilt.compressed_total_tokens <= 240
    assert meta["tokens_saved"] >= _file_header_tokens(pa)


def test_r3_m6_m7_orphan_gap_ledger_and_hard_clip_metadata_refresh(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    # M-6: orphan gap header + marker accounted in frame_stats and token_ledger under collapse_gaps=True
    (tmp_path / "a6.py").write_text("def a():\n" + "    value = 123456\n" * 10 + "    return value\n", encoding="utf-8")
    (tmp_path / "b6.py").write_text("".join(f"def b{i}():\n    return {i}\n" for i in range(6)), encoding="utf-8")
    r6 = srv.tool_prism_packet({
        "paths": ["a6.py", "b6.py"], "task": "a", "sidechain_key_ids": ["a6.py::a"],
        "budget_tokens": 144, "passthrough_below_tokens": 0, "collapse_gaps": True,
    })
    assert r6["ok"] is True and "## b6.py" in r6["packet"] and r6["included_events"] == 1
    hdr_row = next(e for e in r6["token_ledger"]["entries"] if e["account"] == "headers")
    assert -hdr_row["signed_tokens"] > _file_header_tokens("a6.py") + _file_header_tokens("b6.py")
    assert r6["token_ledger"]["balanced"] is True
    assert r6["frame_stats"]["compressed_tokens"] == r6["token_ledger"]["accounted_tokens"]

    # M-7: hard clip drops pinned b7.py::b -> event_ids, included/omitted counts, footer & anchors_preserved stay honest
    (tmp_path / "a7.py").write_text("def a():\n" + "    v = 1\n" * 18 + "    return v\n", encoding="utf-8")
    (tmp_path / "b7.py").write_text("def b():\n" + "    w = 2\n" * 18 + "    return w\n", encoding="utf-8")
    r7 = srv.tool_prism_packet({
        "paths": ["a7.py", "b7.py"], "task": "t",
        "sidechain_key_ids": ["a7.py::a", "b7.py::b"],
        "budget_tokens": 128, "passthrough_below_tokens": 0, "include_event_ids": True,
    })
    assert r7["ok"] is True and r7["packet_tokens"] == estimate_tokens(r7["packet"]) <= 128
    assert r7["event_ids"] == ["a7.py::a"]
    assert r7["included_events"] == 1
    assert r7["omitted_events"] == 1 and "b7.py::b" in r7["omitted_event_ids"]
    assert r7["frame_stats"]["anchors_preserved"] is False
    assert r7["frame_stats"]["full_kept"] == 1
    assert f"omitted={r7['omitted_events']})" in r7["packet"]


# ---------------------------------------------------------------------------
# 8. Round-4 Regressions (H-01, H-02a/b/c, M-01..M-11)
# ---------------------------------------------------------------------------

def test_r4_h01_m01_cache_footer_rpartition_and_oscillation_fixed_point(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    # H-01 + M-01 cache: matching footer literals in source body are NEVER mutated on cache hit
    literal = "-> packet=100 tok"
    src_h1 = 'def a():\n    return "' + ("a" * 26) + (literal * 2) + '"\n'
    (tmp_path / "h1.py").write_text(src_h1, encoding="utf-8")
    r1000 = srv.tool_prism_packet({
        "paths": ["h1.py"], "task": "a", "sidechain_key_ids": ["h1.py::a"],
        "budget_tokens": 1000, "passthrough_below_tokens": 0,
    })
    r999 = srv.tool_prism_packet({
        "paths": ["h1.py"], "task": "a", "sidechain_key_ids": ["h1.py::a"],
        "budget_tokens": 999, "passthrough_below_tokens": 0,
    })
    assert r1000["ok"] is True and r999["ok"] is True
    body999, sep999, ftr999 = r999["packet"].rpartition("\n# PRISM PACKET FOOTER | ")
    assert sep999 and src_h1.strip() in body999 and body999.count(literal) == 2
    assert r999["packet_tokens"] == estimate_tokens(r999["packet"]) <= 999
    m_ftr = re.search(r"-> packet=([\d,]+) tok", ftr999)
    assert m_ftr is not None and int(m_ftr.group(1).replace(",", "")) == r999["packet_tokens"]
    assert r999["compression_ratio"] == round(r999["raw_tokens"] / max(1, r999["packet_tokens"]), 2)

    # M-01: 2-cycle oscillation repro resolves to exact fixed point (footer == packet_tokens == estimate_tokens)
    (tmp_path / "osc.py").write_text('def a(): return "' + ("a" * 3217) + '"\n', encoding="utf-8")
    r_osc = srv.tool_prism_packet({
        "paths": ["osc.py"], "task": "ttt", "budget_tokens": 256, "passthrough_below_tokens": 0,
    })
    assert r_osc["ok"] is True and r_osc["packet_tokens"] == estimate_tokens(r_osc["packet"]) <= 256
    ftr_osc = r_osc["packet"].rpartition("\n# PRISM PACKET FOOTER | ")[2]
    m_osc = re.search(r"-> packet=([\d,]+) tok", ftr_osc)
    assert m_osc is not None and int(m_osc.group(1).replace(",", "")) == r_osc["packet_tokens"]


def test_r4_h02_blind_mode_scrub_min_budget_alt_skeleton_and_cache_node_delta(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    # H-02a: min-budget rejection scrubs files in blind mode
    b_paths = []
    for i in range(6):
        fn = f"secret_mod_{i}.py"
        (tmp_path / fn).write_text(f"def secret_fn_{i}(alpha, beta):\n    return alpha + beta + {i}\n", encoding="utf-8")
        b_paths.append(fn)
    r_min = srv.tool_prism_packet({
        "paths": b_paths, "task": "audit", "budget_tokens": 128,
        "passthrough_below_tokens": 0, "blind": True,
    })
    assert r_min["ok"] is False
    assert all("secret_mod_" not in f for f in r_min["files"])

    # H-02b: all 4 alternate modes in tool_prism_skeleton scrub files when blind=True
    p20 = []
    for i in range(20):
        fn = f"private{i}.py"
        (tmp_path / fn).write_text(f"def priv_fn_{i}(x):\n    return x + {i}\n", encoding="utf-8")
        p20.append(fn)
    for mode in ("granular", "mid_side", "ambisonic", "vocoder"):
        res = srv.tool_prism_skeleton({
            "paths": p20, "task": "audit", "mode": mode, "max_tokens": 64, "blind": True,
        })
        assert all("private" not in f for f in res.get("files", []))

    # H-02c: blind cache hit scrubs node_delta symbol/path names
    priv_f = tmp_path / "private_nd.py"
    priv_f.write_text("def privateFunc(x):\n    return x + 1\n", encoding="utf-8")
    _ = srv.tool_prism_packet({"paths": ["private_nd.py"], "task": "audit", "budget_tokens": 500, "passthrough_below_tokens": 0, "blind": True})
    priv_f.write_text("def privateOther(x):\n    return x + 2\n", encoding="utf-8")
    _ = srv.tool_prism_packet({"paths": ["private_nd.py"], "task": "audit", "budget_tokens": 500, "passthrough_below_tokens": 0, "blind": True})
    priv_f.write_text("def privateFunc(x):\n    return x + 1\n", encoding="utf-8")
    r_hit = srv.tool_prism_packet({"paths": ["private_nd.py"], "task": "audit", "budget_tokens": 500, "passthrough_below_tokens": 0, "blind": True})
    assert r_hit.get("packet_cache", {}).get("hit") is True
    nd_txt = json.dumps(r_hit.get("node_delta", {}))
    assert "privateFunc" not in nd_txt and "privateOther" not in nd_txt and "private_nd.py" not in nd_txt


def test_r4_m02_m03_m04_alt_mode_metadata_u2028_and_amortization_invariants(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    # M-02: granular CJK framing overflow refuses cleanly instead of returning stale grains_included=1
    (tmp_path / "g_a.py").write_text("def target_fn():\n    return 42\n", encoding="utf-8")
    r_g = srv.tool_prism_packet({
        "paths": ["g_a.py"], "task": "target " + ("界" * 153), "mode": "granular", "budget_tokens": 128,
    })
    assert r_g["ok"] is False or ("## GRAIN " in r_g["packet"] and r_g["grains_included"] >= 1)

    # M-03: U+2028 inside valid Python string literal stays intact when hard-clipped
    (tmp_path / "u2028.py").write_text(
        'def a():\n    value = "hello\u2028world"\n' + ("    x = 1\n" * 50),
        encoding="utf-8",
    )
    r_u = srv.tool_prism_packet({
        "paths": ["u2028.py"], "task": "a", "sidechain_key_ids": ["u2028.py::a"],
        "budget_tokens": 128, "passthrough_below_tokens": 0,
    })
    assert r_u["ok"] is True and '"hello\u2028world"' in r_u["packet"]

    # M-04: synthetic full > stub, deep-path synthetic non-collapse, and C path-length invariance
    s_gt = SkeletonEvent("a.py::a", "a.py", 1, 1, "func", "MODEL", "def a(yy)", 2, 10, 7, 0.5, 0.0, 11)
    assert amortized_event_tokens(s_gt, "full") > amortized_event_tokens(s_gt, "stub")
    dp = ("d/" * 24) + "a.py"
    s_lt_dp = SkeletonEvent(f"{dp}::a", dp, 1, 1, "func", "MODEL", "def a():", 2, 10, 7, 0.5, 0.0, 9)
    s_gt_dp = SkeletonEvent(f"{dp}::a", dp, 1, 1, "func", "MODEL", "def a():", 2, 10, 7, 0.5, 0.0, 11)
    assert amortized_event_tokens(s_lt_dp, "full") < amortized_event_tokens(s_lt_dp, "stub")
    assert amortized_event_tokens(s_gt_dp, "full") > amortized_event_tokens(s_gt_dp, "stub")
    c_src = "int xxxxxxxx(){return 123456;}\n"
    assert amortized_event_tokens(extract_skeleton(c_src, "a.c")[0], "full") == amortized_event_tokens(
        extract_skeleton(c_src, "aa.c")[0], "full"
    )


def test_r4_m05_m06_stop_brake_precision_and_deesser_event_noise_budget(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    # M-05a/b: assert x > 1 does NOT substring-match assert x > 100; blind 1 assert != 2 asserts
    (tmp_path / "m5.py").write_text(
        "def f(x):\n    assert x > 100\n" + ("    x += 1\n" * 35) + "    assert x > 1\n    return x\n",
        encoding="utf-8",
    )
    r5a = srv.tool_prism_packet({
        "paths": ["m5.py"], "task": "f", "sidechain_key_ids": ["m5.py::f"],
        "budget_tokens": 128, "passthrough_below_tokens": 0,
    })
    assert r5a["stop_brake_gate"]["raw_brakes"] == 2 and r5a["stop_brake_gate"]["survived_brakes"] == 1
    r5b = srv.tool_prism_packet({
        "paths": ["m5.py"], "task": "f", "sidechain_key_ids": ["m5.py::f"],
        "budget_tokens": 128, "passthrough_below_tokens": 0, "blind": True,
    })
    assert r5b["stop_brake_gate"]["raw_brakes"] == 2 and r5b["stop_brake_gate"]["survived_brakes"] == 1

    # M-05c: single-line stub whose signature dropped `return x is None` reports 0/1 survived
    src_5c = "def check(x): return x is None\n"
    ev_5c = extract_skeleton(src_5c, "c5.py")[0]
    stub_5c = _rebuild_compressed(
        compress_skeleton([ev_5c], amortize_paths=True),
        [CompressedEvent(ev_5c, "stub", amortized_event_tokens(ev_5c, "stub"), "multiband_limit")],
        amortize_paths=True,
    )
    _, sb_5c = apply_stop_brake_pinning(stub_5c, {"c5.py": src_5c}, max_pins=0, headroom_tokens=0, amortize_paths=True)
    assert sb_5c["raw_brakes"] == 1 and sb_5c["survived_brakes"] == 0

    # M-06: de-esser checks freed_event_tok (without hdr_freed) against event noise_ceiling
    p6a = ("x" * 75) + "/a.py"
    p6b = ("y" * 75) + "/b.py"
    e6a = extract_skeleton("".join(f"def fa_{i}(): return {i}\n" for i in range(6)), p6a)
    e6b = extract_skeleton("".join(f"def fb_{i}(): return {i}\n" for i in range(6)), p6b)
    inter6 = [e6a[0], e6b[0], *e6a[1:], *e6b[1:]]
    c6 = _rebuild_compressed(
        compress_skeleton(inter6, amortize_paths=True),
        [CompressedEvent(e, "addr", 28, "multiband_limit") for e in inter6],
        amortize_paths=True,
    )
    reb6, g6, _ = apply_split_band_deesser(c6, budget_tokens=400, addr_floor_cap_min=9999, amortize_paths=True)
    assert sum(ce.tokens_used for ce in reb6.events) <= 240 and len(g6) >= 4


def test_r4_m07_m08_m09_m10_m11_gap_markers_md_clip_cap_and_skeleton_clip(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    # M-07: clipped orphan file with identical gap marker is NOT double-charged
    (tmp_path / "m7a.py").write_text("def a():\n" + "    x = 1\n" * 16 + "    return x\n", encoding="utf-8")
    same_bc = "".join(f"def f{i}():\n    return {i}\n" for i in range(6))
    (tmp_path / "m7b.py").write_text(same_bc, encoding="utf-8")
    (tmp_path / "m7c.py").write_text(same_bc, encoding="utf-8")
    r7 = srv.tool_prism_packet({
        "paths": ["m7a.py", "m7b.py", "m7c.py"], "task": "a", "sidechain_key_ids": ["m7a.py::a"],
        "budget_tokens": 144, "passthrough_below_tokens": 0, "collapse_gaps": True,
    })
    hdr7 = next(e for e in r7["token_ledger"]["entries"] if e["account"] == "headers")
    exp7 = _file_header_tokens("m7a.py")
    if "## m7b.py" in r7["packet"]:
        exp7 += _file_header_tokens("m7b.py")
    if "## m7c.py" in r7["packet"]:
        exp7 += _file_header_tokens("m7c.py")
    exp7 += sum(estimate_tokens(ln) for ln in r7["packet"].splitlines() if ln.startswith("# [-"))
    assert -hdr7["signed_tokens"] == exp7

    # M-08: live-file gap marker is charged in frame_stats & token_ledger
    (tmp_path / "live8.py").write_text("".join(f"def fn_{i}():\n    return {i}\n" for i in range(20)), encoding="utf-8")
    r8 = srv.tool_prism_packet({
        "paths": ["live8.py"], "task": "fn_0", "budget_tokens": 144,
        "passthrough_below_tokens": 0, "collapse_gaps": True,
    })
    assert "elided]" in r8["packet"]
    hdr8 = next(e for e in r8["token_ledger"]["entries"] if e["account"] == "headers")
    assert -hdr8["signed_tokens"] > _file_header_tokens("live8.py")
    assert r8["frame_stats"]["compressed_tokens"] == r8["token_ledger"]["accounted_tokens"]

    # M-09: Markdown ## headings inside a.md do NOT confuse _surviving_events_after_clip
    (tmp_path / "m9.md").write_text(
        "## Intro\n" + "Alpha word " * 3 + "\n## Body\n" + "Beta word " * 3 + "\n## End\n" + "Gamma word " * 80 + "\n",
        encoding="utf-8",
    )
    md_evs = extract_skeleton((tmp_path / "m9.md").read_text(encoding="utf-8"), "m9.md")
    r9 = srv.tool_prism_packet({
        "paths": ["m9.md"], "task": "intro body end",
        "sidechain_key_ids": [e.event_id for e in md_evs],
        "budget_tokens": 160, "passthrough_below_tokens": 0, "include_event_ids": True,
    })
    assert r9["ok"] is True and len(r9["event_ids"]) == 3 and r9["omitted_events"] == 0

    # M-10: partially clipped full event caps tokens_used to surviving clipped tokens
    (tmp_path / "m10.py").write_text('def a():\n    return "' + ("界" * 1000) + '"\n', encoding="utf-8")
    r10 = srv.tool_prism_packet({
        "paths": ["m10.py"], "task": "a", "sidechain_key_ids": ["m10.py::a"],
        "budget_tokens": 128, "passthrough_below_tokens": 0,
    })
    assert r10["ok"] is True and r10["packet_tokens"] <= 128
    assert r10["frame_stats"]["compressed_tokens"] <= 128
    assert r10["token_ledger"]["overflow_tokens"] == 0 and r10["token_ledger"]["balanced"] is True

    # M-11: tool_prism_skeleton hard-clip refreshes event_ids, omitted_events & events_summary
    (tmp_path / "m11.py").write_text(
        "def a():\n" + "    x = 1\n" * 40 + "    return x\n\ndef b():\n    return 2\n",
        encoding="utf-8",
    )
    r11 = srv.tool_prism_skeleton({
        "paths": ["m11.py"], "max_tokens": 64, "passthrough_below_tokens": 0,
        "sidechain_key_ids": ["m11.py::a", "m11.py::b"], "include_event_ids": True,
    })
    assert r11["ok"] is True and r11["skeleton_tokens"] <= 64
    assert r11["event_ids"] == ["m11.py::a"] and r11["omitted_events"] == 1
    assert r11["events_summary"] == {"total": 1, "full": 1, "stub": 0, "addr": 0}


# ---------------------------------------------------------------------------
# 9. Round-5 Regressions (H1, H2, M1..M13, Structured Provenance & Blind Hygiene)
# ---------------------------------------------------------------------------

def test_r5_h1_h2_m1_blind_hygiene_schema_keys_vocoder_fm_and_skeleton(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    def _assert_no_leak(payload: dict, secrets: list[str]) -> None:
        cp = dict(payload)
        cp.pop("blind_file_map", None)
        cp.pop("blind_ident_map", None)
        cp.pop("task", None)
        blob = json.dumps(cp)
        for sec in secrets:
            assert sec not in blob

    # M1: extensionless files named "packet", "ok", "mode", "skeleton" NEVER mangle schema keys
    for fname in ("packet", "ok", "mode", "skeleton"):
        (tmp_path / fname).write_text("def alpha_fn(x):\n    return x + 1\n", encoding="utf-8")
    for m in ("skeleton", "granular", "mid_side", "ambisonic", "vocoder"):
        ps = ["packet", "ok"] if m in ("mid_side", "vocoder") else ["packet"]
        r = srv.tool_prism_packet({"paths": ps, "task": "alpha_fn", "mode": m, "budget_tokens": 500, "blind": True})
        assert "ok" in r and r["ok"] is True and "packet" in r and "@F0" not in r
        assert r["files"] == [f"@F{i}" for i in range(len(ps))]
        rs = srv.tool_prism_skeleton({"paths": ps, "task": "alpha_fn", "mode": m, "max_tokens": 500, "blind": True})
        assert "ok" in rs and rs["ok"] is True and "@F0" not in rs
        assert ("skeleton" in rs if m == "skeleton" else "packet" in rs)

    # H1: vocoder prose_audit prompt_blind_spots anonymized in blind mode across both tools
    (tmp_path / "diff_mod.diff").write_text(
        "diff --git a/private.py b/private.py\n--- a/private.py\n+++ b/private.py\n"
        "@@ -1,2 +1,3 @@\n+def hiddenfn(secret_arg):\n+    return secret_arg\n",
        encoding="utf-8",
    )
    (tmp_path / "prompt.md").write_text("# Task\nUpdate billing.\n\n## Rules\nStay concise.\n", encoding="utf-8")
    rv_p = srv.tool_prism_packet({
        "paths": ["diff_mod.diff", "prompt.md"], "task": "audit", "mode": "vocoder", "budget_tokens": 800, "blind": True,
    })
    rv_s = srv.tool_prism_skeleton({
        "paths": ["diff_mod.diff", "prompt.md"], "task": "audit", "mode": "vocoder", "max_tokens": 800, "blind": True,
    })
    assert rv_p["ok"] is True and "prose_audit" in rv_p and rv_s["ok"] is True and "prose_audit" in rv_s
    _assert_no_leak(rv_p, ["private.py", "hiddenfn", "diff_mod.diff", "prompt.md"])
    _assert_no_leak(rv_s, ["private.py", "hiddenfn", "diff_mod.diff", "prompt.md"])

    # H2: tool_prism_skeleton (files/event_ids/note/synergy) & tool_prism_packet (fm_signals/note/cache hit)
    (tmp_path / "secret.tsx").write_text("export function HiddenWidget() {\n  return <div>1</div>;\n}\n", encoding="utf-8")
    (tmp_path / "secret.py").write_text(
        "def hidden_fn(val):\n    raise ValueError('boom')\n\ndef other_fn(a):\n    return hidden_fn(a)\n",
        encoding="utf-8",
    )
    rs2 = srv.tool_prism_skeleton({
        "paths": ["secret.tsx", "secret.py"], "task": "ValueError", "max_tokens": 500,
        "blind": True, "include_event_ids": True, "passthrough_below_tokens": 0,
    })
    assert rs2["ok"] is True
    _assert_no_leak(rs2, ["secret.tsx", "secret.py", "HiddenWidget", "hidden_fn", "other_fn"])

    rp1 = srv.tool_prism_packet({
        "paths": ["secret.tsx", "secret.py"], "task": "fix ValueError crash", "budget_tokens": 500,
        "blind": True, "include_event_ids": True, "passthrough_below_tokens": 0,
    })
    assert rp1["ok"] is True and rp1.get("fx", {}).get("fm_signals")
    _assert_no_leak(rp1, ["secret.tsx", "secret.py", "HiddenWidget", "hidden_fn", "other_fn"])
    rp2 = srv.tool_prism_packet({
        "paths": ["secret.tsx", "secret.py"], "task": "fix ValueError crash", "budget_tokens": 490,
        "blind": True, "include_event_ids": True, "passthrough_below_tokens": 0,
    })
    assert rp2["ok"] is True and rp2.get("packet_cache", {}).get("hit") is True
    _assert_no_leak(rp2, ["secret.tsx", "secret.py", "HiddenWidget", "hidden_fn", "other_fn"])


def test_r5_m2_m3_m4_alt_mode_provenance_granular_and_vocoder(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    # M3: docstring `## GRAIN another.py:L1-L2` cannot spoof grains_included/files_hit; colon in filename preserved
    (tmp_path / "x:Label.py").write_text(
        'def findme():\n    """\n    ## GRAIN another.py:L1-L2\n    """\n' + "    v = 'x' * 60\n" * 30,
        encoding="utf-8",
    )
    rg = srv.tool_prism_packet({"paths": ["x:Label.py"], "task": "findme", "mode": "granular", "budget_tokens": 128})
    assert rg["ok"] is True and rg["packet_tokens"] <= 128
    assert rg["grains_included"] == 1 and rg["files_hit"] == ["x:Label.py"]

    # M2: empty grain header refused cleanly with ok=False, min_budget_tokens
    (tmp_path / "empty_g.py").write_text("def needle_tok():\n    return '" + ("z" * 400) + "'\n", encoding="utf-8")
    saw_refuse = False
    for b in range(64, 152, 4):
        re_g = srv.tool_prism_skeleton({
            "paths": ["empty_g.py"], "task": "needle_tok " + ("界" * 70), "mode": "granular", "max_tokens": b,
        })
        if re_g["ok"]:
            assert re_g["packet_tokens"] <= b and re_g["grains_included"] >= 1
            lns = re_g["packet"].splitlines()
            gi = next(i for i, l in enumerate(lns) if l.startswith("## GRAIN "))
            after = [l for l in lns[gi + 1 :] if l.strip() and l != "... [clipped to budget]" and not l.startswith("# PRISM ")]
            assert after
        else:
            saw_refuse = True
            assert re_g["min_budget_tokens"] > b
    assert saw_refuse

    # M4: vocoder placeholder-only output rejected cleanly with ok=False, min_budget_tokens
    dp_mod = ("very_long_dir_name/" * 16) + "mod_v.py"
    dp_car = ("very_long_dir_name/" * 16) + "carr_v.py"
    (tmp_path / dp_mod).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / dp_mod).write_text("def mod_fn():\n    return calc_v(1)\n", encoding="utf-8")
    (tmp_path / dp_car).write_text("def calc_v(x):\n    return x * 2\n", encoding="utf-8")
    rv_p = srv.tool_prism_packet({"paths": [dp_mod, dp_car], "task": "calc_v", "mode": "vocoder", "budget_tokens": 128})
    assert rv_p["ok"] is False and rv_p["min_budget_tokens"] > 128
    rv_s = srv.tool_prism_skeleton({"paths": [dp_mod, dp_car], "task": "calc_v", "mode": "vocoder", "max_tokens": 128})
    assert rv_s["ok"] is False and rv_s["min_budget_tokens"] > 128


def test_r5_m5_true_md_path_invariance_and_soft_knee_non_inflation():
    # M5: 100 Markdown headings have 100% path-length-invariant amortized_event_tokens across all modes
    md_src = "".join(f"## XX{i:03d}\nxx\n" for i in range(100))
    for mode in ("full", "stub", "addr"):
        totals = {
            mp: sum(amortized_event_tokens(e, mode) for e in extract_skeleton(md_src, mp))
            for mp in ("a.md", "aa.md", "aaaa.md", "deep/nested/dir/doc.md")
        }
        assert len(set(totals.values())) == 1
    c_src = "int xxxxxxxx(){return 123456;}\n"
    assert amortized_event_tokens(extract_skeleton(c_src, "a.c")[0], "full") == amortized_event_tokens(
        extract_skeleton(c_src, "aa.c")[0], "full"
    )
    # Soft-knee compressor never inflates full -> stub when stub_t >= tokens_used
    sk_ev = extract_skeleton("def a(): return 1\n", "sk.py")[0]
    sk_comp = CompressedSkeleton(
        events=(CompressedEvent(sk_ev, "full", 5, "multiband_fit"),),
        raw_total_tokens=sk_ev.raw_tokens, compressed_total_tokens=5, compression_ratio=1.0,
        per_band_raw={}, per_band_compressed={}, sidechain_active=False,
    )
    sk_out, _ = apply_lookahead_soft_knee(sk_comp, budget_tokens=4, amortize_paths=True)
    assert sk_out.events[0].tokens_used <= 5


def test_r5_m7_m8_m9_m10_stop_brake_provenance_and_u2028(tmp_path: Path):
    from prism.bio_primitives import extract_stop_brakes
    from prism.synth import granular_cloud

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    # M7: clipped packet with surviving stub `[MODEL:stub] ::assert@L1: assert flag` reports 1/1 survived
    (tmp_path / "m7_x.py").write_text(
        "assert flag\n\ndef k():\n    return 1\n\n"
        + "".join(f"def s{i}(p1, p2):\n    return p1 + {i}\n\n" for i in range(4)),
        encoding="utf-8",
    )
    r7 = srv.tool_prism_packet({
        "paths": ["m7_x.py"], "task": "flag k " + ("界" * 30),
        "sidechain_key_ids": ["m7_x.py::k"], "budget_tokens": 128,
        "passthrough_below_tokens": 0, "collapse_gaps": False, "position_independent": True,
    })
    assert r7["ok"] is True and "[clipped to budget]" in r7["packet"]
    assert "[MODEL:stub] ::assert@L1: assert flag" in r7["packet"]
    assert r7["stop_brake_gate"]["raw_brakes"] == 1 and r7["stop_brake_gate"]["survived_brakes"] == 1

    # M8: blind clipped conditional guard `if x == 0: return 0` -> `if v0 == 0: return 0` survives via orig_lineno
    (tmp_path / "m8_blind.py").write_text(
        'def guard_it(x):\n    """multi\n    line doc"""\n    # comment\n    if x == 0: return 0\n'
        + "    x += 1\n" * 45 + "    assert x > 0\n    return x\n",
        encoding="utf-8",
    )
    r8 = srv.tool_prism_packet({
        "paths": ["m8_blind.py"], "task": "guard_it", "sidechain_key_ids": ["m8_blind.py::guard_it"],
        "budget_tokens": 128, "passthrough_below_tokens": 0, "blind": True,
    })
    assert r8["ok"] is True and "if v0 == 0: return 0" in r8["packet"]
    assert r8["stop_brake_gate"]["raw_brakes"] == 2 and r8["stop_brake_gate"]["survived_brakes"] == 1

    # M9: distinct identical `assert x` lines are kept with dedup=False (pinning/gate); default dedup=True matches 1ae41bb
    assert len(extract_stop_brakes("def f(x):\n    assert x\n    assert x\n", mode="code")) == 1
    assert len(extract_stop_brakes("def f(x):\n    assert x\n    assert x\n", mode="code", dedup=False)) == 2
    (tmp_path / "m9_dup.py").write_text(
        "def dup_f(x):\n    assert x\n" + "    x += 1\n" * 40 + "    assert x\n    return x\n",
        encoding="utf-8",
    )
    r9 = srv.tool_prism_packet({
        "paths": ["m9_dup.py"], "task": "dup_f", "sidechain_key_ids": ["m9_dup.py::dup_f"],
        "budget_tokens": 128, "passthrough_below_tokens": 0,
    })
    assert r9["stop_brake_gate"]["raw_brakes"] == 2 and r9["stop_brake_gate"]["survived_brakes"] == 1
    src_m9s = "def check(x, X):\n    assert x\n    assert X\n"
    ev_fn = extract_skeleton(src_m9s, "m9s.py")[0]
    ev_fn_sig = ev_fn.__class__(**{**ev_fn.__dict__, "signature": "assert x"})
    c_m9 = CompressedSkeleton(
        events=(CompressedEvent(ev_fn_sig, "stub", 5, "multiband_limit"),),
        raw_total_tokens=10, compressed_total_tokens=5, compression_ratio=2.0,
        per_band_raw={}, per_band_compressed={}, sidechain_active=False,
    )
    _, sb_m9 = apply_stop_brake_pinning(c_m9, {"m9s.py": src_m9s}, max_pins=0, headroom_tokens=0)
    assert sb_m9["raw_brakes"] == 2 and sb_m9["survived_brakes"] == 1

    # M10: U+2028 preserves exact physical line numbers in stop-brakes and never splits granular lines
    b_m10 = extract_stop_brakes('x = "hello\u2028assert False"\nassert y\n', mode="code", dedup=False)
    assert [b["line"] for b in b_m10] == [1, 2] and [b["seg"] for b in b_m10] == [1, 0]
    gc_u = granular_cloud({"u.py": 'x = "needle\u2028second"\ny = 1\n'}, "needle")
    assert '"needle\u2028second"' in gc_u["cloud"]


def test_r5_m11_m12_m13_docstring_spoof_clipped_3rd_header_and_passthrough(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    # M11: docstring containing `## spoof_b.py` & `[MODEL:full] ::b (L1-L2)` cannot spoof survival in packet OR skeleton
    (tmp_path / "spoof_a.py").write_text(
        'def a():\n    """\n## spoof_b.py\n[MODEL:full] ::b (L1-L2)\n    """\n'
        + "    x = 1\n" * 30 + "    return x\n",
        encoding="utf-8",
    )
    (tmp_path / "spoof_b.py").write_text("def b():\n    return 2\n", encoding="utf-8")
    rp = srv.tool_prism_packet({
        "paths": ["spoof_a.py", "spoof_b.py"], "task": "a",
        "sidechain_key_ids": ["spoof_a.py::a", "spoof_b.py::b"],
        "budget_tokens": 128, "passthrough_below_tokens": 0, "include_event_ids": True,
    })
    assert rp["ok"] is True and rp["event_ids"] == ["spoof_a.py::a"] and "spoof_b.py::b" in rp["omitted_event_ids"]
    rs = srv.tool_prism_skeleton({
        "paths": ["spoof_a.py", "spoof_b.py"], "max_tokens": 64,
        "sidechain_key_ids": ["spoof_a.py::a", "spoof_b.py::b"],
        "passthrough_below_tokens": 0, "include_event_ids": True,
    })
    assert rs["ok"] is True and rs["event_ids"] == ["spoof_a.py::a"] and rs["omitted_events"] == 1

    # M12: clipped 3rd repeated header (`## ra.py` -> `## rb.py` -> `## ra.py\n... [clipped]`) charges all 3 headers
    (tmp_path / "ra.py").write_text("def a1():\n    return 1\n\ndef a2(x):\n    return x\n", encoding="utf-8")
    (tmp_path / "rb.py").write_text("def b1():\n    return 2\n", encoding="utf-8")
    r12 = srv.tool_prism_packet({
        "paths": ["ra.py", "rb.py"], "task": "a1 b1 a2 " + ("界" * 22),
        "sidechain_key_ids": ["ra.py::a1", "rb.py::b1"],
        "budget_tokens": 128, "passthrough_below_tokens": 0, "collapse_gaps": False,
    })
    assert r12["ok"] is True and r12["packet"].count("## ra.py") == 2 and r12["included_events"] == 2
    hdr_r = next(e for e in r12["token_ledger"]["entries"] if e["account"] == "headers")
    assert -hdr_r["signed_tokens"] == 2 * _file_header_tokens("ra.py") + _file_header_tokens("rb.py")
    assert r12["frame_stats"]["compressed_tokens"] == r12["token_ledger"]["accounted_tokens"]

    # M13: hard-clipped raw passthrough with zero surviving source lines returns ok=False, min_budget_tokens
    (tmp_path / "pt_x.py").write_text("def abc():\n    return 1\n\ndef xyz():\n    return 2\n", encoding="utf-8")
    r13 = srv.tool_prism_packet({
        "paths": ["pt_x.py"], "task": "界" * 85, "budget_tokens": 128, "passthrough_below_tokens": 400,
    })
    assert r13["ok"] is False and r13["min_budget_tokens"] > 128


# ---------------------------------------------------------------------------
# 10. Round-6 Regressions (M1..M7)
# ---------------------------------------------------------------------------

def test_r6_m2_blind_comment_brake(tmp_path: Path):
    # M2: blind mode comment stripping does NOT credit blank lines as surviving brakes (clipped & unclipped)
    (tmp_path / "m2_c.py").write_text(
        "def needle(x):\n    # invariant: never skip\n" + "    x += 1\n" * 40 + "    return x\n",
        encoding="utf-8",
    )
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    for budget in (128, 600):
        r2 = srv.tool_prism_packet({
            "paths": ["m2_c.py"], "task": "needle", "sidechain_key_ids": ["m2_c.py::needle"],
            "budget_tokens": budget, "passthrough_below_tokens": 0, "blind": True,
        })
        assert r2["ok"] is True
        assert r2["stop_brake_gate"]["raw_brakes"] == 1 and r2["stop_brake_gate"]["survived_brakes"] == 0


def test_r6_m3_m4_skeleton_zero_events_and_blank_passthrough(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    # M3: tool_prism_skeleton refuses when zero events survive under tight max_tokens (both demoted & clipped)
    deep_p = ("abc/" * 52) + "a.py"
    (tmp_path / deep_p).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / deep_p).write_text("def alpha():\n    return 1\n", encoding="utf-8")
    r3 = srv.tool_prism_skeleton({"paths": [deep_p], "max_tokens": 64, "passthrough_below_tokens": 0})
    assert r3["ok"] is False and r3["min_budget_tokens"] > 64
    r3_pin = srv.tool_prism_skeleton({
        "paths": [deep_p], "max_tokens": 64, "passthrough_below_tokens": 0,
        "sidechain_key_ids": [f"{deep_p}::alpha"],
    })
    assert r3_pin["ok"] is False and r3_pin["min_budget_tokens"] > 64

    # M4: raw passthrough clipped to only a leading blank line refuses cleanly
    (tmp_path / "m4_pt.py").write_text("\ndef long_func_name_here(alpha, beta, gamma, delta):\n    return 1234\n", encoding="utf-8")
    r4 = srv.tool_prism_packet({
        "paths": ["m4_pt.py"], "task": "界" * 65, "budget_tokens": 128, "passthrough_below_tokens": 400,
    })
    assert r4["ok"] is False and r4["min_budget_tokens"] > 128


def test_r6_m5_m6_m7_alt_mode_block_spans_vocoder_stubs_and_blind_empty_grain(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    repo_root = Path(__file__).resolve().parent.parent
    srv_repo = PrismMCPServer(allowed_roots=[str(repo_root)])

    # M5: ambisonic and mid_side framing-only clips return ok=False, min_budget_tokens
    r_amb = srv_repo.tool_prism_skeleton({
        "paths": ["prism/skeleton_types.py"], "task": "skeleton", "mode": "ambisonic", "max_tokens": 128,
    })
    assert r_amb["ok"] is False and r_amb["min_budget_tokens"] > 128
    r_ms = srv_repo.tool_prism_skeleton({
        "paths": ["prism/skeleton_types.py", "prism/bands.py"], "task": "bands", "mode": "mid_side", "max_tokens": 85,
    })
    assert r_ms["ok"] is False and r_ms["min_budget_tokens"] > 85

    # M6a: mid-stub truncated vocoder entry rejected; M6b: complete vocoder stub accepted
    r_v_trunc = srv_repo.tool_prism_skeleton({
        "paths": ["prism/skeleton_types.py"], "task": "split_source_lines", "mode": "vocoder", "max_tokens": 75,
    })
    assert r_v_trunc["ok"] is False and r_v_trunc["min_budget_tokens"] > 75
    (tmp_path / "m6b.py").write_text("def needle(x='" + ("界" * 71) + "'):\n    return x + 1\n", encoding="utf-8")
    r_v_ok = srv.tool_prism_packet({
        "paths": ["m6b.py"], "task": "needle", "mode": "vocoder", "budget_tokens": 128,
    })
    assert r_v_ok["ok"] is True and r_v_ok["excited_stub"] == 1 and r_v_ok["packet_tokens"] <= 128

    # M7: blind comment-only granular grains are skipped instead of emitting empty grains or bogus min_budget_tokens
    (tmp_path / "first.py").write_text("# needle\n", encoding="utf-8")
    (tmp_path / "second.py").write_text("def needle():\n    return 1\n", encoding="utf-8")
    r_pair = srv.tool_prism_packet({
        "paths": ["first.py", "second.py"], "task": "needle", "mode": "granular", "budget_tokens": 500, "blind": True,
    })
    assert r_pair["ok"] is True and r_pair["grains_included"] == 1 and r_pair["files_hit"] == ["@F1"]
    r_solo = srv.tool_prism_packet({
        "paths": ["first.py"], "task": "needle", "mode": "granular", "budget_tokens": 5000, "blind": True,
    })
    assert r_solo["ok"] is True and r_solo["grains_included"] == 0 and r_solo["files_hit"] == []


# ---------------------------------------------------------------------------
# 11. Round-7 Regressions (M1..M6 Edge Cases)
# ---------------------------------------------------------------------------

def test_r7_m2_blind_inline_doc_brakes(tmp_path: Path):
    # M2: blind inline comments & docstring invariants report 0/2 (clipped & unclipped); real code guards survive 1/1
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    (tmp_path / "m2_in.py").write_text(
        'def needle(x):\n    """invariant: never skip"""\n    x += 1  # invariant: never skip\n'
        + "    x += 2\n" * 40 + "    return x\n",
        encoding="utf-8",
    )
    for budget in (128, 600):
        r2 = srv.tool_prism_packet({
            "paths": ["m2_in.py"], "task": "needle", "sidechain_key_ids": ["m2_in.py::needle"],
            "budget_tokens": budget, "passthrough_below_tokens": 0, "blind": True,
        })
        assert r2["ok"] is True
        assert r2["stop_brake_gate"]["raw_brakes"] == 2 and r2["stop_brake_gate"]["survived_brakes"] == 0
    (tmp_path / "m2_ok.py").write_text(
        "def guard(x):\n    if x == 0: return 0\n" + "    x += 1\n" * 40 + "    return x\n",
        encoding="utf-8",
    )
    for budget in (128, 600):
        r2o = srv.tool_prism_packet({
            "paths": ["m2_ok.py"], "task": "guard", "sidechain_key_ids": ["m2_ok.py::guard"],
            "budget_tokens": budget, "passthrough_below_tokens": 0, "blind": True,
        })
        assert r2o["stop_brake_gate"]["raw_brakes"] == 1 and r2o["stop_brake_gate"]["survived_brakes"] == 1


def test_r7_m3_m5_m6_empty_passthrough_placeholders_and_exact_vocoder_boundary(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    # M3: empty passthrough file in mixed skeleton does NOT mask zero surviving skeleton events
    deep_p = ("abc/" * 120) + "a.py"
    (tmp_path / deep_p).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / deep_p).write_text("def alpha():\n    return 1\n", encoding="utf-8")
    (tmp_path / "empty.py").write_text("", encoding="utf-8")
    r3 = srv.tool_prism_skeleton({"paths": [deep_p, "empty.py"], "max_tokens": 150, "passthrough_below_tokens": 2})
    assert r3["ok"] is False and r3["min_budget_tokens"] > 150

    # M5a: mid_side zero-delta placeholder does NOT count as substantive surviving block
    (tmp_path / "ms_empty.py").write_text("", encoding="utf-8")
    (tmp_path / "ms_real.py").write_text("def needle():\n    return True\n", encoding="utf-8")
    r5a = srv.tool_prism_skeleton({
        "paths": ["ms_empty.py", "ms_real.py"], "task": "needle", "mode": "mid_side", "max_tokens": 102,
    })
    assert r5a["ok"] is False and r5a["min_budget_tokens"] > 102

    # M5b: ambisonic empty-span placeholder when input had events refuses cleanly
    (tmp_path / "amb_big.py").write_text(f"def needle{'x' * 135}(n):\n    return n\n", encoding="utf-8")
    r5b = srv.tool_prism_skeleton({
        "paths": ["amb_big.py"], "task": "needle", "mode": "ambisonic", "max_tokens": 94,
    })
    assert r5b["ok"] is False and r5b["min_budget_tokens"] > 94

    # M6: exact-boundary complete vocoder stub (len == max_c) accepted cleanly without false mid-clip
    (tmp_path / "abc.py").write_text("def needle(x='" + ("界" * 25) + ("a" * 133) + "'):\n    return x + 1\n", encoding="utf-8")
    r6 = srv.tool_prism_packet({
        "paths": ["abc.py"], "task": "needle", "mode": "vocoder", "budget_tokens": 128,
    })
    assert r6["ok"] is True and r6["excited_stub"] == 1 and r6["packet_tokens"] <= 128


# ---------------------------------------------------------------------------
# 12. Round-8 Regressions
# ---------------------------------------------------------------------------

def test_r8_blind_stub_docstring_alignment_and_alt_mode_contracts(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # #3: mid_side blind empty spans clipped under tight budget refused cleanly
    (tmp_path / "a.py").write_text("import a\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("import b\n", encoding="utf-8")
    r3 = srv.tool_prism_skeleton({
        "paths": ["a.py", "b.py"], "task": "compare", "mode": "mid_side", "blind": True, "max_tokens": 80,
    })
    assert r3["ok"] is False and r3["min_budget_tokens"] > 80

    # #4: ambisonic const-only (0 eligible channel candidates) succeeds at generous budget
    (tmp_path / "c.py").write_text("x = 1\n", encoding="utf-8")
    r4 = srv.tool_prism_skeleton({
        "paths": ["c.py"], "task": "x", "mode": "ambisonic", "max_tokens": 128000,
    })
    assert r4["ok"] is True and r4["channel_tokens"] == {"W": 0, "X": 0, "Y": 0, "Z": 0}

    # #6: blind stub with stripped inline comment invariant reports 0/1 (clipped & unclipped)
    (tmp_path / "stub_b.py").write_text("check(flag)  # invariant: never skip\n\ndef k():\n    return 1\n", encoding="utf-8")
    for budget in (128, 500):
        r6 = srv.tool_prism_packet({
            "paths": ["stub_b.py"], "task": "k flag", "sidechain_key_ids": ["stub_b.py::k"],
            "budget_tokens": budget, "passthrough_below_tokens": 0, "blind": True,
        })
        assert r6["ok"] is True
        assert r6["stop_brake_gate"]["raw_brakes"] == 1 and r6["stop_brake_gate"]["survived_brakes"] == 0

    # #7: docstring `assert False` (L3) dropped while executable `assert False` (L5) survives
    (tmp_path / "doc_dup.py").write_text(
        'def needle(x):\n    """\n    assert False\n    """\n    assert False\n'
        + "    x += 1\n" * 40 + "    return x\n",
        encoding="utf-8",
    )
    for budget in (128, 600):
        r7 = srv.tool_prism_packet({
            "paths": ["doc_dup.py"], "task": "needle", "sidechain_key_ids": ["doc_dup.py::needle"],
            "budget_tokens": budget, "passthrough_below_tokens": 0, "blind": True,
        })
        gate7 = r7["stop_brake_gate"]
        assert gate7["raw_brakes"] == 2 and gate7["survived_brakes"] == 1
        assert [d["line"] for d in gate7["dropped_brake_snippets"]] == [3]

    # #8: complete unclipped 122-tok vocoder packet accepted cleanly at budget=128 without pre-clipping
    (tmp_path / "abc8.py").write_text("def needle(x='" + ("界" * 25) + ("a" * 134) + "'):\n    return x + 1\n", encoding="utf-8")
    r8 = srv.tool_prism_packet({
        "paths": ["abc8.py"], "task": "needle", "mode": "vocoder", "budget_tokens": 128,
    })
    assert r8["ok"] is True and r8["excited_stub"] == 1 and r8["packet_tokens"] <= 128 and r8["truncated"] is False


# ---------------------------------------------------------------------------
# 13. Round-9 Regressions (M6..M9)
# ---------------------------------------------------------------------------

def test_r9_m6_to_m8_blind_method_docstring_inline_semi_and_bad_indent(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M6: class method with unindented docstring line (`Example`) reports docstring L5 dropped, real L7 survived
    (tmp_path / "m6.py").write_text(
        'class Box:\n    def needle(self):\n        """\nExample\n        assert False\n        """\n        assert False\n'
        + "        x = 1\n" * 40 + "        return x\n",
        encoding="utf-8",
    )
    for b in (128, 600):
        r6 = srv.tool_prism_packet({
            "paths": ["m6.py"], "task": "needle", "sidechain_key_ids": ["m6.py::Box.needle"],
            "budget_tokens": b, "passthrough_below_tokens": 0, "blind": True,
        })
        assert r6["ok"] is True
        g6 = r6["stop_brake_gate"]
        assert g6["raw_brakes"] == 2 and g6["survived_brakes"] == 1
        assert [d["line"] for d in g6["dropped_brake_snippets"]] == [5]

    # M6b: block-level docstring inside `if` matches blind_prime stripping 1-to-1 (L4 dropped, L6 survived)
    (tmp_path / "m6b.py").write_text(
        'def needle(x):\n    if x:\n        """\n        assert False\n        """\n        assert False\n'
        + "    x += 1\n" * 40 + "    return x\n",
        encoding="utf-8",
    )
    for b in (128, 600):
        r6b = srv.tool_prism_packet({
            "paths": ["m6b.py"], "task": "needle", "sidechain_key_ids": ["m6b.py::needle"],
            "budget_tokens": b, "passthrough_below_tokens": 0, "blind": True,
        })
        g6b = r6b["stop_brake_gate"]
        assert g6b["raw_brakes"] == 2 and g6b["survived_brakes"] == 1
        assert [d["line"] for d in g6b["dropped_brake_snippets"]] == [4]

    # M7: single-line `"""doc"""; assert x is not None` retains executable brake in blind mode (1/1)
    (tmp_path / "m7.py").write_text(
        'def needle(x):\n    """doc"""; assert x is not None\n'
        + "    x += 1\n" * 40 + "    return x\n",
        encoding="utf-8",
    )
    for b in (128, 600):
        r7 = srv.tool_prism_packet({
            "paths": ["m7.py"], "task": "needle", "sidechain_key_ids": ["m7.py::needle"],
            "budget_tokens": b, "passthrough_below_tokens": 0, "blind": True,
        })
        assert r7["ok"] is True
        assert r7["stop_brake_gate"]["raw_brakes"] == 1 and r7["stop_brake_gate"]["survived_brakes"] == 1

    # M8: malformed indentation in Python source never crashes blind line mapping with IndentationError
    from prism.blind_prime import alpha_normalize_source
    from prism.mcp_server import _map_blind_lines_to_raw, _stripped_blind_raw_lines

    src_m8 = 'def needle(x):\n    """\n    assert False\n    """\n    assert x\n  return x\n' + "    x += 1\n" * 40
    raw_m8 = src_m8.splitlines()
    assert _stripped_blind_raw_lines(raw_m8, "m8.py") == {2, 3, 4}
    bl_m8 = alpha_normalize_source(src_m8, path="m8.py", defined_names=("needle",)).blind_source.splitlines()
    mp_m8 = _map_blind_lines_to_raw(raw_m8, bl_m8, path="m8.py", leaf="needle", fn_idx=0)
    assert mp_m8[:4] == [1, 0, 5, 6]
    (tmp_path / "m8.py").write_text(src_m8, encoding="utf-8")
    for b in (128, 600):
        r8 = srv.tool_prism_packet({
            "paths": ["m8.py"], "task": "needle",
            "sidechain_key_ids": ["m8.py::__file__"],
            "budget_tokens": b, "passthrough_below_tokens": 0, "blind": True,
        })
        assert r8["ok"] is True and "[MODEL:full]" in r8["packet"] and "assert v0" in r8["packet"]


def test_r9_m9_alt_mode_min_budget_tokens_succeeds_on_first_retry(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M9a: vocoder oversized stub -> exact min_budget_tokens=214, first retry succeeds
    (tmp_path / "abc.py").write_text(
        "def needle(x='" + ("界" * 25) + ("a" * 500) + "'):\n    return x + 1\n",
        encoding="utf-8",
    )
    rv1 = srv.tool_prism_packet({"paths": ["abc.py"], "task": "needle", "mode": "vocoder", "budget_tokens": 128})
    assert rv1["ok"] is False and rv1["min_budget_tokens"] == 214
    rv2 = srv.tool_prism_packet({"paths": ["abc.py"], "task": "needle", "mode": "vocoder", "budget_tokens": rv1["min_budget_tokens"]})
    assert rv2["ok"] is True and rv2["packet_tokens"] <= rv1["min_budget_tokens"]

    # M9b: mid_side blind empty-span refusal -> exact min_budget_tokens=112, first retry succeeds
    (tmp_path / "a.py").write_text("import a\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("import b\n", encoding="utf-8")
    rm1 = srv.tool_prism_skeleton({"paths": ["a.py", "b.py"], "task": "compare", "mode": "mid_side", "blind": True, "max_tokens": 80})
    assert rm1["ok"] is False and rm1["min_budget_tokens"] == 112
    rm2 = srv.tool_prism_skeleton({"paths": ["a.py", "b.py"], "task": "compare", "mode": "mid_side", "blind": True, "max_tokens": rm1["min_budget_tokens"]})
    assert rm2["ok"] is True and rm2["packet_tokens"] <= rm1["min_budget_tokens"]

    # M9c: ambisonic oversized stub refusal -> first retry at min_budget_tokens succeeds
    (tmp_path / "amb_big.py").write_text(f"def needle{'x' * 135}(n):\n    return n\n", encoding="utf-8")
    ra1 = srv.tool_prism_skeleton({"paths": ["amb_big.py"], "task": "needle", "mode": "ambisonic", "max_tokens": 94})
    assert ra1["ok"] is False and ra1["min_budget_tokens"] > 94
    ra2 = srv.tool_prism_skeleton({"paths": ["amb_big.py"], "task": "needle", "mode": "ambisonic", "max_tokens": ra1["min_budget_tokens"]})
    assert ra2["ok"] is True and ra2["packet_tokens"] <= ra1["min_budget_tokens"]

    # M9d: granular tight-budget refusal -> first retry at min_budget_tokens succeeds
    repo_root = Path(__file__).resolve().parent.parent
    srv_repo = PrismMCPServer(allowed_roots=[str(repo_root)])
    rg1 = srv_repo.tool_prism_skeleton({
        "paths": ["prism/skeleton.py"], "task": "estimate_tokens " + ("界" * 50), "mode": "granular", "max_tokens": 64,
    })
    assert rg1["ok"] is False and rg1["min_budget_tokens"] > 64
    rg2 = srv_repo.tool_prism_skeleton({
        "paths": ["prism/skeleton.py"], "task": "estimate_tokens " + ("界" * 50), "mode": "granular", "max_tokens": rg1["min_budget_tokens"],
    })
    assert rg2["ok"] is True and rg2["packet_tokens"] <= rg1["min_budget_tokens"]


# ---------------------------------------------------------------------------
# 14. Round-10 & Round-11 Regressions (Blind Provenance, Header-Only Full, Exact Retries)
# ---------------------------------------------------------------------------

def test_r10_6_to_8_parenthesized_docstrings_empty_blind_ms_and_granular_fixed_point(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # #6: parenthesized and implicitly concatenated multiline docstrings map `assert` to exact line (1/1)
    (tmp_path / "pdoc.py").write_text(
        'def needle(x):\n    ("""\n    Example\n    """)\n    assert x\n'
        + "    x += 1\n" * 40 + "    return x\n",
        encoding="utf-8",
    )
    for b in (128, 600):
        r6 = srv.tool_prism_packet({
            "paths": ["pdoc.py"], "task": "needle", "sidechain_key_ids": ["pdoc.py::needle"],
            "budget_tokens": b, "passthrough_below_tokens": 0, "blind": True,
        })
        assert r6["ok"] is True
        assert r6["stop_brake_gate"]["raw_brakes"] == 1 and r6["stop_brake_gate"]["survived_brakes"] == 1

    (tmp_path / "pdoc_bs.py").write_text(
        'def needle(x):\n    """\n    assert False\n    """ \\\n    "more"\n    assert False\n'
        + "    x += 1\n" * 40 + "    return x\n",
        encoding="utf-8",
    )
    for b in (128, 600):
        r6b = srv.tool_prism_packet({
            "paths": ["pdoc_bs.py"], "task": "needle", "sidechain_key_ids": ["pdoc_bs.py::needle"],
            "budget_tokens": b, "passthrough_below_tokens": 0, "blind": True,
        })
        g6b = r6b["stop_brake_gate"]
        assert g6b["raw_brakes"] == 2 and g6b["survived_brakes"] == 1
        assert [d["line"] for d in g6b["dropped_brake_snippets"]] == [3]

    # #7: mid_side blind comment-only empty block skipped in min_budget_tokens -> exact 104, first retry succeeds
    (tmp_path / "a.py").write_text("# needle\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("def other():\n    return 1\n", encoding="utf-8")
    r7_1 = srv.tool_prism_skeleton({
        "paths": ["a.py", "b.py"], "task": "needle", "mode": "mid_side", "blind": True, "max_tokens": 80,
    })
    assert r7_1["ok"] is False and r7_1["min_budget_tokens"] == 104
    r7_2 = srv.tool_prism_skeleton({
        "paths": ["a.py", "b.py"], "task": "needle", "mode": "mid_side", "blind": True, "max_tokens": r7_1["min_budget_tokens"],
    })
    assert r7_2["ok"] is True and r7_2["packet_tokens"] <= r7_1["min_budget_tokens"]

    # #8: granular deep-path fixed-point min_budget_tokens succeeds on retry #1 (ASCII 500/5000 & CJK 1000)
    for tag, src_body in (
        ("a500.py", "needle = '" + "x" * 500 + "'\n"),
        ("a5000.py", "needle = '" + "x" * 5000 + "'\n"),
        ("cjk1000.py", "needle = '" + "界" * 1000 + "'\n"),
    ):
        dp = ("deep/" * 44) + tag
        (tmp_path / dp).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / dp).write_text(src_body, encoding="utf-8")
        r8_1 = srv.tool_prism_skeleton({"paths": [dp], "task": "needle", "mode": "granular", "max_tokens": 64})
        assert r8_1["ok"] is False and r8_1["min_budget_tokens"] > 64
        r8_2 = srv.tool_prism_skeleton({
            "paths": [dp], "task": "needle", "mode": "granular", "max_tokens": r8_1["min_budget_tokens"],
        })
        assert r8_2["ok"] is True and r8_2["packet_tokens"] <= r8_1["min_budget_tokens"]


def test_r11_m6_m8_m9_m10_m11_js_block_comment_header_only_full_and_exact_retries(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M6: granular shallow + deep file skips overflowing deep path to fit shallow grain at 64,
    # and two overflowing deep paths refuse at 64 & succeed on exact retry #1
    dp6 = ("deep/" * 44) + "b.py"
    dp6_2 = ("deep/" * 44) + "c.py"
    (tmp_path / "a6.py").write_text("needle=1\n", encoding="utf-8")
    (tmp_path / dp6).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / dp6).write_text("needle=2\n", encoding="utf-8")
    (tmp_path / dp6_2).write_text("needle=3\n", encoding="utf-8")
    r6_fit = srv.tool_prism_skeleton({"paths": ["a6.py", dp6], "task": "needle", "mode": "granular", "max_tokens": 64})
    assert r6_fit["ok"] is True and r6_fit["packet_tokens"] <= 64 and r6_fit["files_hit"] == ["a6.py"]
    r6_1 = srv.tool_prism_skeleton({"paths": [dp6, dp6_2], "task": "needle", "mode": "granular", "max_tokens": 64})
    assert r6_1["ok"] is False and r6_1["min_budget_tokens"] > 64
    r6_2 = srv.tool_prism_skeleton({"paths": [dp6, dp6_2], "task": "needle", "mode": "granular", "max_tokens": r6_1["min_budget_tokens"]})
    assert r6_2["ok"] is True and r6_2["packet_tokens"] <= r6_1["min_budget_tokens"]

    # M8: granular leading-spaces body exact retry #1
    (tmp_path / "a8.py").write_text(" " * 80 + "\nneedle=1\n", encoding="utf-8")
    r8_1 = srv.tool_prism_skeleton({"paths": ["a8.py"], "task": "needle", "mode": "granular", "max_tokens": 64})
    assert r8_1["ok"] is False and r8_1["min_budget_tokens"] > 64
    r8_2 = srv.tool_prism_skeleton({"paths": ["a8.py"], "task": "needle", "mode": "granular", "max_tokens": r8_1["min_budget_tokens"]})
    assert r8_2["ok"] is True and r8_2["packet_tokens"] <= r8_1["min_budget_tokens"]

    # M9: JS inline block comment `/* check */ if (x == 0) return 1;` retains 1/1 in blind mode (clipped & unclipped)
    (tmp_path / "m9.js").write_text(
        "function needle(x) {\n  /* check */ if (x == 0) return 1;\n"
        + "  x += 1;\n" * 40 + "  return 2;\n}\n",
        encoding="utf-8",
    )
    for b in (128, 600):
        r9 = srv.tool_prism_packet({
            "paths": ["m9.js"], "task": "needle", "sidechain_key_ids": ["m9.js::needle"],
            "budget_tokens": b, "passthrough_below_tokens": 0, "blind": True,
        })
        assert r9["ok"] is True
        assert r9["stop_brake_gate"]["raw_brakes"] == 1 and r9["stop_brake_gate"]["survived_brakes"] == 1

    # M10: pinned deep-path skeleton refusal recommends exact retry #1 budget for pinned full event
    dp10 = ("deep/" * 44) + "a10.py"
    (tmp_path / dp10).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / dp10).write_text("def needle():\n    return 1\n", encoding="utf-8")
    r10_1 = srv.tool_prism_skeleton({
        "paths": [dp10], "sidechain_key_ids": [f"{dp10}::needle"], "max_tokens": 64, "passthrough_below_tokens": 0,
    })
    assert r10_1["ok"] is False and r10_1["min_budget_tokens"] > 64
    r10_2 = srv.tool_prism_skeleton({
        "paths": [dp10], "sidechain_key_ids": [f"{dp10}::needle"],
        "max_tokens": r10_1["min_budget_tokens"], "passthrough_below_tokens": 0,
    })
    assert r10_2["ok"] is True and r10_2["skeleton_tokens"] <= r10_1["min_budget_tokens"]
    assert r10_2["events_summary"]["full"] == 1

    # M11: header-only clipped full event is NOT counted as surviving; refused cleanly and succeeds on retry #1 (plain & blind)
    (tmp_path / "m11.py").write_text("def needle(x='" + ("x" * 500) + "'):\n    assert x\n    return x\n", encoding="utf-8")
    (tmp_path / "m11b.py").write_text(
        "def needle(x='" + ("x" * 500) + "'):\n    assert x\n    return x\n\ndef z():\n    return 0\n",
        encoding="utf-8",
    )
    for fname in ("m11.py", "m11b.py"):
        for blind in (False, True):
            rp1 = srv.tool_prism_packet({
                "paths": [fname], "task": "needle", "sidechain_key_ids": [f"{fname}::needle"],
                "budget_tokens": 128, "passthrough_below_tokens": 0, "blind": blind, "include_event_ids": True,
            })
            assert rp1["ok"] is False and rp1["min_budget_tokens"] > 128
            rp2 = srv.tool_prism_packet({
                "paths": [fname], "task": "needle", "sidechain_key_ids": [f"{fname}::needle"],
                "budget_tokens": rp1["min_budget_tokens"], "passthrough_below_tokens": 0, "blind": blind, "include_event_ids": True,
            })
            assert rp2["ok"] is True and rp2["packet_tokens"] <= rp1["min_budget_tokens"]

            rs1 = srv.tool_prism_skeleton({
                "paths": [fname], "sidechain_key_ids": [f"{fname}::needle"],
                "max_tokens": 128, "passthrough_below_tokens": 0, "blind": blind, "include_event_ids": True,
            })
            assert rs1["ok"] is False and rs1["min_budget_tokens"] > 128
            rs2 = srv.tool_prism_skeleton({
                "paths": [fname], "sidechain_key_ids": [f"{fname}::needle"],
                "max_tokens": rs1["min_budget_tokens"], "passthrough_below_tokens": 0, "blind": blind, "include_event_ids": True,
            })
            assert rs2["ok"] is True and rs2["skeleton_tokens"] <= rs1["min_budget_tokens"]


def test_r12_m1_to_m5_prose_u2028_real_packet_retries_and_long_blind_if_guard(tmp_path: Path):
    from prism.bio_primitives import audit_stop_brake_survival, extract_stop_brakes
    from prism.mcp_server import MAX_BUDGET_TOKENS

    # M1: prose preserves 1ae41bb U+2028 line splitting and code preserves physical lineno across U+2028
    r1a = audit_stop_brake_survival("Never remove validation.", "Never remove logging.\u2028Keep validation.", mode="prose")
    assert r1a["raw_brakes"] == 1 and r1a["survived_brakes"] == 0 and r1a["watchdog_alert"] is True
    r1b = audit_stop_brake_survival("Never remove validation.\u2028Never remove authorization.", "Never remove validation.", mode="prose")
    assert r1b["raw_brakes"] == 2 and r1b["survived_brakes"] == 1 and r1b["watchdog_alert"] is True
    b1c = extract_stop_brakes('x = "hello\u2028assert False"\nassert y\n', mode="code", dedup=False)
    assert [b["line"] for b in b1c] == [1, 2]

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M2: deep path with pinned long needle + short helper recommends real first-retry budget
    dp2 = ("deep/" * 44) + "a.py"
    (tmp_path / dp2).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / dp2).write_text("def needle(x='" + ("x" * 500) + "'):\n    assert x\n    return x\n\ndef z():\n    return 0\n", encoding="utf-8")
    r2_1 = srv.tool_prism_packet({
        "paths": [dp2], "task": "needle", "sidechain_key_ids": [f"{dp2}::needle"],
        "budget_tokens": 128, "passthrough_below_tokens": 0,
    })
    assert r2_1["ok"] is False and r2_1["min_budget_tokens"] > 128
    r2_2 = srv.tool_prism_packet({
        "paths": [dp2], "task": "needle", "sidechain_key_ids": [f"{dp2}::needle"],
        "budget_tokens": r2_1["min_budget_tokens"], "passthrough_below_tokens": 0,
    })
    assert r2_2["ok"] is True and r2_2["packet_tokens"] <= r2_1["min_budget_tokens"]

    # M3: 1-byte footer boundary (`'x' * 3504`) passes cleanly on retry #1
    (tmp_path / "a.py").write_text("def needle(x='" + ("x" * 3504) + "'):\n    assert x\n    return x\n", encoding="utf-8")
    r3_1 = srv.tool_prism_packet({
        "paths": ["a.py"], "task": "needle", "sidechain_key_ids": ["a.py::needle"],
        "budget_tokens": 128, "passthrough_below_tokens": 0,
    })
    assert r3_1["ok"] is False
    r3_2 = srv.tool_prism_packet({
        "paths": ["a.py"], "task": "needle", "sidechain_key_ids": ["a.py::needle"],
        "budget_tokens": r3_1["min_budget_tokens"], "passthrough_below_tokens": 0,
    })
    assert r3_2["ok"] is True and r3_2["packet_tokens"] <= r3_1["min_budget_tokens"]

    # M4: huge pinned function (>128k tok) returns min_budget_tokens <= MAX_BUDGET_TOKENS that succeeds on retry #1
    dp4 = ("deep/" * 44) + "a4.py"
    (tmp_path / dp4).write_text("def needle(x):\n    assert x\n    return '" + ("x" * 520000) + "'\n", encoding="utf-8")
    r4_1 = srv.tool_prism_packet({
        "paths": [dp4], "task": "needle", "sidechain_key_ids": [f"{dp4}::needle"],
        "budget_tokens": 201, "passthrough_below_tokens": 0,
    })
    assert r4_1["ok"] is False and r4_1["min_budget_tokens"] <= MAX_BUDGET_TOKENS
    r4_2 = srv.tool_prism_packet({
        "paths": [dp4], "task": "needle", "sidechain_key_ids": [f"{dp4}::needle"],
        "budget_tokens": r4_1["min_budget_tokens"], "passthrough_below_tokens": 0,
    })
    assert r4_2["ok"] is True and r4_2["packet_tokens"] <= r4_1["min_budget_tokens"]

    # M5: blind alpha-renaming expanding `if` guard past 120 chars still reports 1/1 (clipped & unclipped)
    (tmp_path / "m5.py").write_text(
        "def needle(x):\n    if " + " and ".join(["x"] * 19) + ": return 0\n"
        + "    x += 1\n" * 40 + "    return x\n",
        encoding="utf-8",
    )
    for b in (145, 600):
        r5 = srv.tool_prism_packet({
            "paths": ["m5.py"], "task": "needle", "sidechain_key_ids": ["m5.py::needle"],
            "budget_tokens": b, "passthrough_below_tokens": 0, "blind": True,
        })
        assert r5["ok"] is True
        assert r5["stop_brake_gate"]["raw_brakes"] == 1 and r5["stop_brake_gate"]["survived_brakes"] == 1


def test_r13_2_to_5_phaser_early_retry_decimal_footer_cap_and_if_paren(tmp_path: Path):
    from prism.mcp_server import MAX_BUDGET_TOKENS

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # #2: caller-first phaser_order_events matches early refusal prediction (retry #1 succeeds)
    dp2 = ("deep/" * 44) + "a2.py"
    (tmp_path / dp2).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / dp2).write_text(
        "def z():\n    return 0\n\ndef needle(x='" + ("x" * 500) + "'):\n    assert x\n    return z()\n",
        encoding="utf-8",
    )
    for blind in (False, True):
        r2_1 = srv.tool_prism_packet({
            "paths": [dp2], "task": "needle", "sidechain_key_ids": [f"{dp2}::z", f"{dp2}::needle"],
            "budget_tokens": 128, "passthrough_below_tokens": 0, "blind": blind,
        })
        assert r2_1["ok"] is False and r2_1["min_budget_tokens"] > 128
        r2_2 = srv.tool_prism_packet({
            "paths": [dp2], "task": "needle", "sidechain_key_ids": [f"{dp2}::z", f"{dp2}::needle"],
            "budget_tokens": r2_1["min_budget_tokens"], "passthrough_below_tokens": 0, "blind": blind,
        })
        assert r2_2["ok"] is True and r2_2["packet_tokens"] <= r2_1["min_budget_tokens"]

    # #3: decimal boundary 128 -> 1,000 re-settles unclipped footer width with cand_b (retry #1 succeeds)
    (tmp_path / "a.py").write_text(
        "def needle(x='" + ("x" * 3622) + "'):\n    return x\n\ndef z():\n    return 0\n",
        encoding="utf-8",
    )
    r3_1 = srv.tool_prism_packet({
        "paths": ["a.py"], "task": "needle", "sidechain_key_ids": ["a.py::needle"],
        "budget_tokens": 128, "passthrough_below_tokens": 0,
    })
    assert r3_1["ok"] is False
    r3_2 = srv.tool_prism_packet({
        "paths": ["a.py"], "task": "needle", "sidechain_key_ids": ["a.py::needle"],
        "budget_tokens": r3_1["min_budget_tokens"], "passthrough_below_tokens": 0,
    })
    assert r3_2["ok"] is True and r3_2["packet_tokens"] <= r3_1["min_budget_tokens"]

    # #4: infeasible >MAX_BUDGET_TOKENS single-line signature omits min_budget_tokens & names MAX_BUDGET_TOKENS
    (tmp_path / "huge.py").write_text("def needle(x='" + ("x" * 520000) + "'):\n    assert x\n    return x\n", encoding="utf-8")
    r4_p = srv.tool_prism_packet({
        "paths": ["huge.py"], "task": "needle", "sidechain_key_ids": ["huge.py::needle"],
        "budget_tokens": MAX_BUDGET_TOKENS, "passthrough_below_tokens": 0,
    })
    assert r4_p["ok"] is False and "min_budget_tokens" not in r4_p and "MAX_BUDGET_TOKENS" in r4_p["error"]
    r4_s = srv.tool_prism_skeleton({
        "paths": ["huge.py"], "sidechain_key_ids": ["huge.py::needle"],
        "max_tokens": MAX_BUDGET_TOKENS, "passthrough_below_tokens": 0,
    })
    assert r4_s["ok"] is False and "min_budget_tokens" not in r4_s and "MAX_BUDGET_TOKENS" in r4_s["error"]

    # #5: `if(` without space after `if` in blind mode > 120 chars reports 1/1 at 145 & 600
    (tmp_path / "ifp.py").write_text(
        "def needle(x):\n    if(" + " and ".join(["x"] * 19) + "): return 0\n"
        + "    x += 1\n" * 40 + "    return x\n",
        encoding="utf-8",
    )
    for b in (145, 600):
        r5 = srv.tool_prism_packet({
            "paths": ["ifp.py"], "task": "needle", "sidechain_key_ids": ["ifp.py::needle"],
            "budget_tokens": b, "passthrough_below_tokens": 0, "blind": True,
        })
        assert r5["ok"] is True
        assert r5["stop_brake_gate"]["raw_brakes"] == 1 and r5["stop_brake_gate"]["survived_brakes"] == 1


def test_r14_m1_to_m4_auto_fm_cjk_512k_granular_cap_and_if_boundary(tmp_path: Path):
    from prism.mcp_server import MAX_BUDGET_TOKENS

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M1: auto-FM `needle()` demotion + pinned `z` predicts exact retry #1 budget via real pipeline
    dp1 = ("deep/" * 44) + "a.py"
    (tmp_path / dp1).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / dp1).write_text(
        "def z():\n    return 0\n\ndef needle(x='" + ("x" * 500) + "'):\n    assert x\n    return z()\n",
        encoding="utf-8",
    )
    r1_1 = srv.tool_prism_packet({
        "paths": [dp1], "task": "needle()", "sidechain_key_ids": [f"{dp1}::z"],
        "budget_tokens": 128, "passthrough_below_tokens": 0,
    })
    assert r1_1["ok"] is False and r1_1["min_budget_tokens"] > 128
    r1_2 = srv.tool_prism_packet({
        "paths": [dp1], "task": "needle()", "sidechain_key_ids": [f"{dp1}::z"],
        "budget_tokens": r1_1["min_budget_tokens"], "passthrough_below_tokens": 0,
    })
    assert r1_2["ok"] is True and r1_2["packet_tokens"] <= r1_1["min_budget_tokens"]

    # M2: vocoder/mid_side/ambisonic return exact uninflated min_budget_tokens (even near 128k CJK boundary!)
    (tmp_path / "a.py").write_text("def needle(x='" + ("界" * 170580) + "'):\n    return x\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("def other():\n    return 1\n", encoding="utf-8")
    rv1 = srv.tool_prism_packet({"paths": ["a.py"], "task": "needle", "mode": "vocoder", "budget_tokens": 128})
    assert rv1["ok"] is False and rv1["min_budget_tokens"] <= MAX_BUDGET_TOKENS
    rv2 = srv.tool_prism_packet({"paths": ["a.py"], "task": "needle", "mode": "vocoder", "budget_tokens": rv1["min_budget_tokens"]})
    assert rv2["ok"] is True and rv2["packet_tokens"] <= rv1["min_budget_tokens"]

    rm1 = srv.tool_prism_packet({"paths": ["a.py", "b.py"], "task": "needle", "mode": "mid_side", "budget_tokens": 128})
    assert rm1["ok"] is False and rm1["min_budget_tokens"] <= MAX_BUDGET_TOKENS
    rm2 = srv.tool_prism_packet({"paths": ["a.py", "b.py"], "task": "needle", "mode": "mid_side", "budget_tokens": rm1["min_budget_tokens"]})
    assert rm2["ok"] is True and rm2["packet_tokens"] <= rm1["min_budget_tokens"]

    (tmp_path / "c125.py").write_text("def needle(x='" + ("界" * 125) + "'):\n    return x\n", encoding="utf-8")
    rc1 = srv.tool_prism_packet({"paths": ["c125.py"], "task": "needle", "mode": "vocoder", "budget_tokens": 128})
    rc2 = srv.tool_prism_packet({"paths": ["c125.py"], "task": "needle", "mode": "vocoder", "budget_tokens": rc1["min_budget_tokens"]})
    assert rc1["ok"] is False and rc1["min_budget_tokens"] <= 145 and rc2["ok"] is True

    # M3: granular infeasible >128k spaces omits min_budget_tokens at budget=128 immediately
    (tmp_path / "sp520k.py").write_text(" " * 520000 + "\nneedle=1\n", encoding="utf-8")
    rg = srv.tool_prism_packet({"paths": ["sp520k.py"], "task": "needle", "mode": "granular", "budget_tokens": 128})
    assert rg["ok"] is False and "min_budget_tokens" not in rg and "MAX_BUDGET_TOKENS" in rg["error"]

    # M4: `if'x' in x and ...` (>120 chars in blind mode) reports 1/1 at 145 & 600
    (tmp_path / "ifq.py").write_text(
        "def needle(x):\n    if'x' in x and " + " and ".join(["x"] * 17) + ": return 0\n"
        + "    x += 1\n" * 40 + "    return x\n",
        encoding="utf-8",
    )
    for b in (145, 600):
        r4 = srv.tool_prism_packet({
            "paths": ["ifq.py"], "task": "needle", "sidechain_key_ids": ["ifq.py::needle"],
            "budget_tokens": b, "passthrough_below_tokens": 0, "blind": True,
        })
        assert r4["ok"] is True and r4["stop_brake_gate"]["raw_brakes"] == 1 and r4["stop_brake_gate"]["survived_brakes"] == 1


def test_r15_m1_to_m6_alt_retry_zero_demotion_utf8_granular_skel_pt_blind_hdr_and_node_delta(tmp_path: Path):
    from prism.mcp_server import MAX_BUDGET_TOKENS

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M1: ambisonic channel-eligibility jump recommends exact verified retry #1 budget (packet + skeleton)
    imp = "import " + "a" * 1200 + "\n"
    (tmp_path / "m1_a.py").write_text(imp + "def needle(x='" + ("界" * 130) + "'):\n    return x\n", encoding="utf-8")
    (tmp_path / "m1_b.py").write_text(imp, encoding="utf-8")
    for fn, bk in ((srv.tool_prism_packet, "budget_tokens"), (srv.tool_prism_skeleton, "max_tokens")):
        r1 = fn({"paths": ["m1_a.py", "m1_b.py"], "mode": "ambisonic", "task": "needle", bk: 128})
        assert r1["ok"] is False and 128 < r1["min_budget_tokens"] <= MAX_BUDGET_TOKENS
        mb1 = r1["min_budget_tokens"]
        r1_ok = fn({"paths": ["m1_a.py", "m1_b.py"], "mode": "ambisonic", "task": "needle", bk: mb1})
        assert r1_ok["ok"] is True and r1_ok["packet_tokens"] <= mb1 and estimate_tokens(r1_ok["packet"]) <= mb1
        assert fn({"paths": ["m1_a.py", "m1_b.py"], "mode": "ambisonic", "task": "needle", bk: mb1 - 1})["ok"] is False

    # M2: ordinary demotion leaving 0 skeleton events is refused (not ok=True with included_events=0)
    dp2 = ("deep/" * 30) + "a.py"
    (tmp_path / dp2).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / dp2).write_text("def z(): pass\n#" + ("x" * 19) + "\ndef y(): pass\n", encoding="utf-8")
    for pt_fl in (400, 0):
        s2 = PrismMCPServer(allowed_roots=[str(tmp_path)])
        args2 = {"paths": [dp2], "task": "needle", "budget_tokens": 128, "passthrough_below_tokens": pt_fl}
        r2 = s2.tool_prism_packet(args2)
        assert r2["ok"] is False and r2["min_budget_tokens"] > 128
        mb2 = r2["min_budget_tokens"]
        r2_ok = PrismMCPServer(allowed_roots=[str(tmp_path)]).tool_prism_packet({**args2, "budget_tokens": mb2})
        assert r2_ok["ok"] is True and r2_ok["included_events"] >= 1 and estimate_tokens(r2_ok["packet"]) <= mb2
        assert PrismMCPServer(allowed_roots=[str(tmp_path)]).tool_prism_packet({**args2, "budget_tokens": mb2 - 1})["ok"] is False

    # M3: granular UTF-8 byte clipping handles oversized multi-byte grain cleanly at both 128 and 128,000
    (tmp_path / "m3_cjk.py").write_text("needle=1 #" + ("界" * 150) + ("x" * 150) + ("界" * 260000) + "\n", encoding="utf-8")
    r3_hi = srv.tool_prism_packet({"paths": ["m3_cjk.py"], "mode": "granular", "task": "needle", "budget_tokens": MAX_BUDGET_TOKENS})
    assert r3_hi["ok"] is True and r3_hi["grains_included"] >= 1 and estimate_tokens(r3_hi["packet"]) <= MAX_BUDGET_TOKENS
    r3_lo = srv.tool_prism_packet({"paths": ["m3_cjk.py"], "mode": "granular", "task": "needle", "budget_tokens": 128})
    if r3_lo["ok"]:
        assert r3_lo["grains_included"] >= 1 and estimate_tokens(r3_lo["packet"]) <= 128
    else:
        mb3 = r3_lo["min_budget_tokens"]
        assert 128 < mb3 <= MAX_BUDGET_TOKENS
        r3_ok = srv.tool_prism_packet({"paths": ["m3_cjk.py"], "mode": "granular", "task": "needle", "budget_tokens": mb3})
        assert r3_ok["ok"] is True and r3_ok["grains_included"] >= 1 and estimate_tokens(r3_ok["packet"]) <= mb3

    # M4: prism_skeleton mixed-passthrough eligibility jump recommends exact passing max_tokens
    dp4 = ("deep/" * 100) + "a.py"
    (tmp_path / dp4).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / dp4).write_text("def alpha():\n    return 1\n", encoding="utf-8")
    (tmp_path / "e.py").write_text("", encoding="utf-8")
    r4 = srv.tool_prism_skeleton({"paths": [dp4, "e.py"], "passthrough_below_tokens": 2, "max_tokens": 64})
    assert r4["ok"] is False and r4["min_budget_tokens"] > 64
    mb4 = r4["min_budget_tokens"]
    r4_ok = srv.tool_prism_skeleton({"paths": [dp4, "e.py"], "passthrough_below_tokens": 2, "max_tokens": mb4})
    assert r4_ok["ok"] is True and r4_ok["events_summary"]["total"] >= 1 and estimate_tokens(r4_ok["skeleton"]) <= mb4
    assert srv.tool_prism_skeleton({"paths": [dp4, "e.py"], "passthrough_below_tokens": 2, "max_tokens": mb4 - 1})["ok"] is False

    # M5: blind 1-line Shared Imports headings never count as substantive content in mid_side or ambisonic
    (tmp_path / "m5_a.py").write_text("import os\ndef f():\n    return '" + ("z" * 400) + "'\n", encoding="utf-8")
    (tmp_path / "m5_b.py").write_text("import os\ndef g():\n    return '" + ("w" * 400) + "'\n", encoding="utf-8")
    (tmp_path / "m5_sa.py").write_text("import os\ndef same_big(a, b):\n    return '" + ("q" * 900) + "'\n", encoding="utf-8")
    (tmp_path / "m5_sb.py").write_text("import os\ndef same_big(a, b):\n    return '" + ("q" * 900) + "'\n", encoding="utf-8")
    for pair in (["m5_a.py", "m5_b.py"], ["m5_sa.py", "m5_sb.py"]):
        for md in ("mid_side", "ambisonic"):
            r5 = srv.tool_prism_skeleton({"paths": pair, "mode": md, "blind": True, "task": "audit", "max_tokens": 64})
            assert r5["ok"] is False and r5["min_budget_tokens"] > 64
            mb5 = r5["min_budget_tokens"]
            r5_ok = srv.tool_prism_skeleton({"paths": pair, "mode": md, "blind": True, "task": "audit", "max_tokens": mb5})
            assert r5_ok["ok"] is True and "def " in r5_ok["packet"] and estimate_tokens(r5_ok["packet"]) <= mb5
            assert srv.tool_prism_skeleton({"paths": pair, "mode": md, "blind": True, "task": "audit", "max_tokens": mb5 - 1})["ok"] is False
    # Truly imports-only blind files still succeed when unclipped
    (tmp_path / "imp_only_a.py").write_text("import os\n", encoding="utf-8")
    (tmp_path / "imp_only_b.py").write_text("import os\n", encoding="utf-8")
    for md in ("mid_side", "ambisonic"):
        assert srv.tool_prism_packet({"paths": ["imp_only_a.py", "imp_only_b.py"], "mode": md, "blind": True, "task": "audit", "budget_tokens": 4000})["ok"] is True

    # M6: refused prism_packet (even post-node_id demotion refusal) never mutates _last_node_ids before retry
    srv6 = PrismMCPServer(allowed_roots=[str(tmp_path)])
    assert srv6.tool_prism_packet({"paths": [dp2], "task": "needle", "passthrough_below_tokens": 0, "budget_tokens": 4000})["ok"] is True
    (tmp_path / dp2).write_text("def z(): pass\n#" + ("x" * 19) + "\ndef y(): return 42\n", encoding="utf-8")
    r6_ref = srv6.tool_prism_packet({"paths": [dp2], "task": "needle", "passthrough_below_tokens": 0, "budget_tokens": 160})
    assert r6_ref["ok"] is False and "any skeleton event" in r6_ref["error"]
    r6_ok = srv6.tool_prism_packet({"paths": [dp2], "task": "needle", "passthrough_below_tokens": 0, "budget_tokens": r6_ref["min_budget_tokens"]})
    assert r6_ok["ok"] is True
    nd6 = r6_ok.get("node_delta")
    assert nd6 is not None and nd6["changed_count"] == 1 and nd6["warm_hit_ratio"] < 1.0


def test_r16_m1_to_m5_atomic_node_delta_empty_grain_128k_floor_unparsed_clip_and_motif_meta(tmp_path: Path):
    import threading
    from prism.mcp_server import MAX_BUDGET_TOKENS
    from prism.synth import granular_cloud

    # M1: concurrent successful tool_prism_packet calls serialize node_delta atomically (no duplicate deltas)
    srv1 = PrismMCPServer(allowed_roots=[str(tmp_path)])
    (tmp_path / "c1.py").write_text("def needle(x):\n    return x + 1\n\ndef removed():\n    return 0\n", encoding="utf-8")
    assert srv1.tool_prism_packet({"paths": ["c1.py"], "task": "needle", "passthrough_below_tokens": 0, "budget_tokens": 4000})["ok"] is True
    for trial in range(8):
        (tmp_path / "c1.py").write_text(f"def needle(x):\n    return x + {trial + 10}\n", encoding="utf-8")
        bar = threading.Barrier(2)
        outs: list[dict | None] = [None, None]

        def _worker(idx: int, bud: int) -> None:
            bar.wait()
            outs[idx] = srv1.tool_prism_packet({
                "paths": ["c1.py"], "task": "needle", "passthrough_below_tokens": 0, "budget_tokens": bud,
            })

        t0 = threading.Thread(target=_worker, args=(0, 3000 + trial * 10))
        t1 = threading.Thread(target=_worker, args=(1, 5000 + trial * 10))
        t0.start()
        t1.start()
        t0.join()
        t1.join()
        assert outs[0] is not None and outs[1] is not None and outs[0]["ok"] and outs[1]["ok"]
        deltas = sorted(
            (o["node_delta"]["changed_count"], o["node_delta"]["removed_count"])
            for o in (outs[0], outs[1])
        )
        assert deltas[0] == (0, 0) and deltas[1][0] == 1

    # M2: whitespace-only clipped first grain is omitted instead of emitting a hollow ghost grain beside later grains
    (tmp_path / "a.txt").write_text("\u3000" * 100 + "\nneedle=1\n", encoding="utf-8")
    (tmp_path / "b.txt").write_text("needle=2\n", encoding="utf-8")
    srv2 = PrismMCPServer(allowed_roots=[str(tmp_path)])
    r2 = srv2.tool_prism_packet({"paths": ["a.txt", "b.txt"], "mode": "granular", "task": "needle", "budget_tokens": 128})
    assert r2["ok"] is True and r2["grains_included"] == 1 and r2["files_hit"] == ["b.txt"]
    assert "a.txt" not in r2["packet"] and "needle=2" in r2["packet"]
    gc2 = granular_cloud({"a.txt": "\u3000" * 100 + "\nneedle=1\n", "b.txt": "needle=2\n"}, "needle", budget_tokens=128)
    assert gc2["grains_included"] == 1 and gc2["omitted_grains"] == 1 and gc2["files_hit"] == ["b.txt"]
    r2_only = srv2.tool_prism_packet({"paths": ["a.txt"], "mode": "granular", "task": "needle", "budget_tokens": 128})
    assert r2_only["ok"] is False and r2_only["min_budget_tokens"] > 128
    r2_only_ok = srv2.tool_prism_packet({"paths": ["a.txt"], "mode": "granular", "task": "needle", "budget_tokens": r2_only["min_budget_tokens"]})
    assert r2_only_ok["ok"] is True and "needle=1" in r2_only_ok["packet"]

    # M3: _search_min_pkt_budget probes MAX_BUDGET_TOKENS even when estimated floor_b > 128,000
    (tmp_path / "a.py").write_text("def " + ("f" * 60) + "(x='" + ("x" * 511596) + "'): pass\n", encoding="utf-8")
    r3 = PrismMCPServer(allowed_roots=[str(tmp_path)]).tool_prism_packet({
        "paths": ["a.py"], "task": "audit", "passthrough_below_tokens": MAX_BUDGET_TOKENS, "budget_tokens": MAX_BUDGET_TOKENS - 1,
    })
    assert r3["ok"] is False and r3.get("min_budget_tokens") == MAX_BUDGET_TOKENS
    r3_ok = PrismMCPServer(allowed_roots=[str(tmp_path)]).tool_prism_packet({
        "paths": ["a.py"], "task": "audit", "passthrough_below_tokens": MAX_BUDGET_TOKENS, "budget_tokens": MAX_BUDGET_TOKENS,
    })
    assert r3_ok["ok"] is True and r3_ok["mode"] == "raw_passthrough" and r3_ok["packet_tokens"] <= MAX_BUDGET_TOKENS

    # M4: unparsed placeholder is never accepted clipped mid-word (e.g. "(No")
    dp4 = ("deep/" * 65) + "a.txt"
    (tmp_path / dp4).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / dp4).write_text("opaque data\n" * 20, encoding="utf-8")
    r4 = PrismMCPServer(allowed_roots=[str(tmp_path)]).tool_prism_packet({"paths": [dp4], "task": "audit", "budget_tokens": 128})
    assert r4["ok"] is False and r4["min_budget_tokens"] > 128
    mb4 = r4["min_budget_tokens"]
    r4_ok = PrismMCPServer(allowed_roots=[str(tmp_path)]).tool_prism_packet({"paths": [dp4], "task": "audit", "budget_tokens": mb4})
    assert r4_ok["ok"] is True and estimate_tokens(r4_ok["packet"]) <= mb4
    assert "(No supported skeleton entries found in the provided files.)" in r4_ok["packet"] or r4_ok["mode"] == "raw_passthrough"
    assert PrismMCPServer(allowed_roots=[str(tmp_path)]).tool_prism_packet({"paths": [dp4], "task": "audit", "budget_tokens": mb4 - 1})["ok"] is False

    # M5: blind mid_side never counts Cross-Language Spectral & Motif Contrast metadata as substantive when code exists
    (tmp_path / "m5_a.py").write_text("import os\ndef read(timeout):\n    return timeout\n", encoding="utf-8")
    (tmp_path / "m5_b.py").write_text("import os\ndef write(timeout):\n    return timeout+1\n", encoding="utf-8")
    r5 = srv2.tool_prism_skeleton({"paths": ["m5_a.py", "m5_b.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": 64})
    assert r5["ok"] is False and r5["min_budget_tokens"] > 64
    mb5 = r5["min_budget_tokens"]
    r5_ok = srv2.tool_prism_skeleton({"paths": ["m5_a.py", "m5_b.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": mb5})
    assert r5_ok["ok"] is True and "def " in r5_ok["packet"] and estimate_tokens(r5_ok["packet"]) <= mb5
    assert srv2.tool_prism_skeleton({"paths": ["m5_a.py", "m5_b.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": mb5 - 1})["ok"] is False


def test_r17_m1_to_m4_exact_block_lines_side_addr_granular_overflow_retry_and_literal_clip_line(tmp_path: Path):
    from prism.mcp_server import MAX_BUDGET_TOKENS

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M1 + M2: trailing-\n blind empty body in mid_side never shifts subsequent line indices,
    # and [SIDE addr] comment never passes as substantive when real non-addr Side code exists
    (tmp_path / "a.py").write_text("# needle\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("def other(timeout='" + ("x" * 220) + "'):\n    return timeout\n", encoding="utf-8")
    for task_q, fn, bk, b0 in (
        ("needle", srv.tool_prism_skeleton, "max_tokens", 64),
        ("audit", srv.tool_prism_skeleton, "max_tokens", 64),
        ("audit", srv.tool_prism_packet, "budget_tokens", 128),
    ):
        r = fn({"paths": ["a.py", "b.py"], "mode": "mid_side", "blind": True, "task": task_q, bk: b0})
        assert r["ok"] is False and r["min_budget_tokens"] > b0
        mb = r["min_budget_tokens"]
        r_ok = fn({"paths": ["a.py", "b.py"], "mode": "mid_side", "blind": True, "task": task_q, bk: mb})
        assert r_ok["ok"] is True and "def " in r_ok["packet"] and estimate_tokens(r_ok["packet"]) <= mb
        assert fn({"paths": ["a.py", "b.py"], "mode": "mid_side", "blind": True, "task": task_q, bk: mb - 1})["ok"] is False
    # Comment-only blind mid_side files (no non-addr content anywhere) still succeed cleanly
    (tmp_path / "c1.py").write_text("# comment one\n", encoding="utf-8")
    (tmp_path / "c2.py").write_text("# comment two\n", encoding="utf-8")
    assert srv.tool_prism_packet({"paths": ["c1.py", "c2.py"], "mode": "mid_side", "blind": True, "task": "audit", "budget_tokens": 4000})["ok"] is True

    # M3: granular single-grain overflow trim emptying a.txt at 128,000 retries remaining grains (b.txt)
    dp3 = ("deep/" * 55) + "a.txt"
    (tmp_path / dp3).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / dp3).write_text((" " * 511600) + "\nneedle=1\n" + ("x" * 5000), encoding="utf-8")
    (tmp_path / "b.txt").write_text((" " * 300000) + "\nneedle=2\n", encoding="utf-8")
    r3_80k = srv.tool_prism_packet({"paths": [dp3, "b.txt"], "mode": "granular", "task": "needle", "budget_tokens": 80000})
    assert r3_80k["ok"] is True and r3_80k["files_hit"] == ["b.txt"] and "needle=2" in r3_80k["packet"]
    r3_128k = srv.tool_prism_packet({"paths": [dp3, "b.txt"], "mode": "granular", "task": "needle", "budget_tokens": MAX_BUDGET_TOKENS})
    assert r3_128k["ok"] is True and r3_128k["files_hit"] == ["b.txt"] and "needle=2" in r3_128k["packet"]
    r3_128 = srv.tool_prism_packet({"paths": [dp3, "b.txt"], "mode": "granular", "task": "needle", "budget_tokens": 128})
    assert r3_128["ok"] is False and 128 < r3_128["min_budget_tokens"] <= 80000
    mb3 = r3_128["min_budget_tokens"]
    r3_ok = srv.tool_prism_packet({"paths": [dp3, "b.txt"], "mode": "granular", "task": "needle", "budget_tokens": mb3})
    assert r3_ok["ok"] is True and "needle=2" in r3_ok["packet"] and estimate_tokens(r3_ok["packet"]) <= mb3
    assert srv.tool_prism_packet({"paths": [dp3, "b.txt"], "mode": "granular", "task": "needle", "budget_tokens": mb3 - 1})["ok"] is False

    # M4: literal "... [clipped to budget]" source line is preserved when grain was not clipped
    (tmp_path / "log.txt").write_text("header\n... [clipped to budget]\ntrailer\n", encoding="utf-8")
    for b4 in (128, MAX_BUDGET_TOKENS):
        r4 = srv.tool_prism_packet({"paths": ["log.txt"], "mode": "granular", "task": "clipped", "window": 0, "budget_tokens": b4})
        assert r4["ok"] is True and r4["grains_included"] == 1 and "... [clipped to budget]" in r4["packet"]


def test_r18_m1_to_m4_candidate_mid_cap_granular_repack_empty_notice_and_blind_vocoder_empty_full(tmp_path: Path):
    from prism.synth import granular_cloud

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M1: has_non_addr_ms accounts for shared Mid code even when mid_cap drops it at small budget
    src1 = "import os\ndef other(x='" + ("x" * 110) + "'):\n    return x\n"
    (tmp_path / "a.py").write_text("# comment\n", encoding="utf-8")
    (tmp_path / "b.py").write_text(src1, encoding="utf-8")
    (tmp_path / "c.py").write_text(src1, encoding="utf-8")
    r1 = srv.tool_prism_skeleton({"paths": ["a.py", "b.py", "c.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": 64})
    assert r1["ok"] is False and r1["min_budget_tokens"] > 64
    mb1 = r1["min_budget_tokens"]
    r1_ok = srv.tool_prism_skeleton({"paths": ["a.py", "b.py", "c.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": mb1})
    assert r1_ok["ok"] is True and "def " in r1_ok["packet"] and estimate_tokens(r1_ok["packet"]) <= mb1
    assert srv.tool_prism_skeleton({"paths": ["a.py", "b.py", "c.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": mb1 - 1})["ok"] is False

    # M2: direct granular_cloud skips overflowing replacement grain to pick fitting third grain <= budget_tokens
    gc2 = granular_cloud(
        {
            "aaaa/" * 26 + "a.txt": (" " * 148) + "\nneedle=1\n" + ("x" * 5000),
            "bbbb/" * 80 + "b.txt": "needle=2\n",
            "c.txt": "# needle=3\n",
        },
        "needle",
        budget_tokens=128,
    )
    assert gc2["cloud_tokens"] <= 128 and gc2["files_hit"] == ["c.txt"] and "needle=3" in gc2["cloud"]

    # M3: granular no-match notice never accepted clipped to heading-only; retry preserves full notice
    (tmp_path / "m3.py").write_text("def foo(): pass\n", encoding="utf-8")
    r3 = srv.tool_prism_packet({"paths": ["m3.py"], "mode": "granular", "task": "界" * 150, "budget_tokens": 128})
    assert r3["ok"] is False and r3["min_budget_tokens"] > 128
    mb3 = r3["min_budget_tokens"]
    r3_ok = srv.tool_prism_packet({"paths": ["m3.py"], "mode": "granular", "task": "界" * 150, "budget_tokens": mb3})
    assert r3_ok["ok"] is True and "(No matching granular micro-spans found.)" in r3_ok["packet"] and estimate_tokens(r3_ok["packet"]) <= mb3
    assert srv.tool_prism_packet({"paths": ["m3.py"], "mode": "granular", "task": "界" * 150, "budget_tokens": mb3 - 1})["ok"] is False

    # M4: blind vocoder rejects unclipped all-empty [full] comment blocks when substantive carrier exists
    v_paths = []
    for i in range(8):
        (tmp_path / f"v{i}.py").write_text("# needle_fn alpha_beta\n", encoding="utf-8")
        v_paths.append(f"v{i}.py")
    (tmp_path / "vb.py").write_text("alpha_beta = '" + ("q" * 1500) + "'\n", encoding="utf-8")
    v_paths.append("vb.py")
    r4 = srv.tool_prism_packet({"paths": v_paths, "mode": "vocoder", "task": "audit", "blind": True, "budget_tokens": 128})
    assert r4["ok"] is False and r4["min_budget_tokens"] > 128
    mb4 = r4["min_budget_tokens"]
    r4_ok = srv.tool_prism_packet({"paths": v_paths, "mode": "vocoder", "task": "audit", "blind": True, "budget_tokens": mb4})
    assert r4_ok["ok"] is True and "@F8:L1-L1" in r4_ok["packet"] and estimate_tokens(r4_ok["packet"]) <= mb4
    assert srv.tool_prism_packet({"paths": v_paths, "mode": "vocoder", "task": "audit", "blind": True, "budget_tokens": mb4 - 1})["ok"] is False
    # All-comment blind vocoder (no substantive carrier anywhere) still succeeds cleanly at large budget
    assert srv.tool_prism_packet({"paths": v_paths[:4], "mode": "vocoder", "task": "audit", "blind": True, "budget_tokens": 4000})["ok"] is True


def test_r19_m1_to_m6_ms_cand_exact_trim_blind_doc_placeholders_voc_notice_and_diff_hdrs(tmp_path: Path):
    from prism.mcp_server import MAX_BUDGET_TOKENS
    from prism.synth import granular_cloud

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M1A: literal "[SIDE addr]" inside source body does not misclassify line-0 header
    (tmp_path / "m1a_a.py").write_text("# comment\n", encoding="utf-8")
    (tmp_path / "m1a_b.py").write_text("def other(x='[SIDE addr]'):\n    return x\n", encoding="utf-8")
    r1a = srv.tool_prism_skeleton({"paths": ["m1a_a.py", "m1a_b.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": 64})
    assert r1a["ok"] is False and r1a["min_budget_tokens"] > 64
    mb1a = r1a["min_budget_tokens"]
    r1a_ok = srv.tool_prism_skeleton({"paths": ["m1a_a.py", "m1a_b.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": mb1a})
    assert r1a_ok["ok"] is True and "def " in r1a_ok["packet"] and estimate_tokens(r1a_ok["packet"]) <= mb1a
    assert srv.tool_prism_skeleton({"paths": ["m1a_a.py", "m1a_b.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": mb1a - 1})["ok"] is False

    # M1B: empty [SIDE full] + [SIDE addr] still succeeds at 4000 & 128000 (not falsely refused)
    (tmp_path / "m1b_a.py").write_text("# needle\n", encoding="utf-8")
    (tmp_path / "m1b_b.py").write_text("# comment\n", encoding="utf-8")
    for b1b in (4000, MAX_BUDGET_TOKENS):
        assert srv.tool_prism_packet({"paths": ["m1b_a.py", "m1b_b.py"], "mode": "mid_side", "blind": True, "task": "needle", "budget_tokens": b1b})["ok"] is True

    # M2: granular single-grain exact UTF-8 byte trim fits <= 128 with truncated=True
    gc2 = granular_cloud({"deep/" * 31 + "a.txt": "needle=1 " + ("x" * 150) + "\n"}, "needle", budget_tokens=128)
    assert gc2["cloud_tokens"] <= 128 and gc2["truncated"] is True and "needle=1" in gc2["cloud"]

    # M3: blind granular skips docstring-only "" placeholder when real grain exists (still allows all-doc alone)
    (tmp_path / "m3_a.py").write_text('"""needle"""\n', encoding="utf-8")
    (tmp_path / "m3_b.py").write_text("def foo():\n    return 'needle " + ("x" * 500) + "'\n", encoding="utf-8")
    r3 = srv.tool_prism_skeleton({"paths": ["m3_a.py", "m3_b.py"], "mode": "granular", "blind": True, "task": "needle", "max_tokens": 64})
    assert r3["ok"] is True and "def f0()" in r3["packet"] and estimate_tokens(r3["packet"]) <= 64
    assert srv.tool_prism_skeleton({"paths": ["m3_a.py"], "mode": "granular", "blind": True, "task": "needle", "max_tokens": 4000})["ok"] is True

    # M4: vocoder zero-match pre-clipping refuses chopped "(No carrier symbols excited by m"
    (tmp_path / "m4.py").write_text(
        "def totally_unrelated(x):\n    if x: return 1\n    if x: return 2\n    if x: return 3\n    raise Exception()\n",
        encoding="utf-8",
    )
    r4 = srv.tool_prism_skeleton({"paths": ["m4.py"], "mode": "vocoder", "task": "audit", "max_tokens": 64})
    assert r4["ok"] is False and r4["min_budget_tokens"] > 64
    mb4 = r4["min_budget_tokens"]
    r4_ok = srv.tool_prism_skeleton({"paths": ["m4.py"], "mode": "vocoder", "task": "audit", "max_tokens": mb4})
    assert r4_ok["ok"] is True and "(No carrier symbols excited by modulator.)" in r4_ok["packet"] and estimate_tokens(r4_ok["packet"]) <= mb4
    assert srv.tool_prism_skeleton({"paths": ["m4.py"], "mode": "vocoder", "task": "audit", "max_tokens": mb4 - 1})["ok"] is False

    # M5: blind vocoder ignores docstring-only "" [full] blocks when substantive carrier exists
    v5_paths = []
    for i in range(8):
        (tmp_path / f"d{i}.py").write_text('"""needle_fn alpha_beta"""\n', encoding="utf-8")
        v5_paths.append(f"d{i}.py")
    (tmp_path / "db.py").write_text("alpha_beta = '" + ("q" * 1500) + "'\n", encoding="utf-8")
    v5_paths.append("db.py")
    r5 = srv.tool_prism_skeleton({"paths": v5_paths, "mode": "vocoder", "blind": True, "task": "audit", "max_tokens": 64})
    assert r5["ok"] is False and r5["min_budget_tokens"] > 64
    mb5 = r5["min_budget_tokens"]
    r5_ok = srv.tool_prism_skeleton({"paths": v5_paths, "mode": "vocoder", "blind": True, "task": "audit", "max_tokens": mb5})
    assert r5_ok["ok"] is True and "@F8:L1-L1" in r5_ok["packet"] and estimate_tokens(r5_ok["packet"]) <= mb5
    assert srv.tool_prism_skeleton({"paths": v5_paths, "mode": "vocoder", "blind": True, "task": "audit", "max_tokens": mb5 - 1})["ok"] is False
    # All-docstring-only files in blind vocoder / mid_side / ambisonic still succeed at 4000
    for md in ("vocoder", "mid_side", "ambisonic"):
        assert srv.tool_prism_skeleton({"paths": v5_paths[:2], "mode": md, "blind": True, "task": "audit", "max_tokens": 4000})["ok"] is True

    # M6: Mid/Side unified-diff framing headers (+++/@@) never count as surviving diff content
    words = " ".join(f"word{i}" for i in range(20))
    (tmp_path / "m6_a.py").write_text(f"import os\nmsg = '{words} 0'\n", encoding="utf-8")
    (tmp_path / "m6_b.py").write_text(f"import os\nmsg = '{words} 1'\n", encoding="utf-8")
    r6 = srv.tool_prism_skeleton({"paths": ["m6_a.py", "m6_b.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": 64})
    assert r6["ok"] is False and r6["min_budget_tokens"] > 64
    mb6 = r6["min_budget_tokens"]
    r6_ok = srv.tool_prism_skeleton({"paths": ["m6_a.py", "m6_b.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": mb6})
    assert r6_ok["ok"] is True and estimate_tokens(r6_ok["packet"]) <= mb6
    diff_body_lns = [ln for ln in r6_ok["packet"].splitlines() if (ln.startswith(("-", "+")) and not ln.startswith(("--- ", "+++ "))) or "= " in ln]
    assert diff_body_lns
    assert srv.tool_prism_skeleton({"paths": ["m6_a.py", "m6_b.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": mb6 - 1})["ok"] is False


def test_r20_m1_to_m4_blind_placeholder_closure_structured_ms_blocks_and_empty_blind_stub(tmp_path: Path):
    from prism.mcp_server import MAX_BUDGET_TOKENS

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M1: blind granular partial quote clip at max_tokens=67 never accepts bare quote '"'
    (tmp_path / "m1.py").write_text('"""needle"""\ndef foo():\n    return "zzzzzzz"\n', encoding="utf-8")
    r1 = srv.tool_prism_skeleton({"paths": ["m1.py"], "mode": "granular", "blind": True, "task": "needle", "max_tokens": 67})
    if r1["ok"]:
        assert "def " in r1["packet"] and estimate_tokens(r1["packet"]) <= 67
    else:
        mb1 = r1["min_budget_tokens"]
        r1_ok = srv.tool_prism_skeleton({"paths": ["m1.py"], "mode": "granular", "blind": True, "task": "needle", "max_tokens": mb1})
        assert r1_ok["ok"] is True and "def " in r1_ok["packet"] and estimate_tokens(r1_ok["packet"]) <= mb1
        assert srv.tool_prism_skeleton({"paths": ["m1.py"], "mode": "granular", "blind": True, "task": "needle", "max_tokens": mb1 - 1})["ok"] is False

    # M2: literal Markdown "# [SIDE addr] ..." headings never spoof Mid/Side block boundaries
    (tmp_path / "a.md").write_text("# [SIDE addr] reference\n", encoding="utf-8")
    (tmp_path / "b.md").write_text("# [SIDE addr] example\n", encoding="utf-8")
    for b2 in (4000, MAX_BUDGET_TOKENS):
        r2 = srv.tool_prism_packet({"paths": ["a.md", "b.md"], "mode": "mid_side", "task": "audit", "budget_tokens": b2})
        assert r2["ok"] is True and "# [SIDE addr] reference" in r2["packet"] and "# [SIDE addr] example" in r2["packet"]

    # M3: parenthesized & concatenated blind docstring placeholders rejected across granular/mid_side/ambisonic/vocoder
    (tmp_path / "m3_a.py").write_text('("""needle""")\n', encoding="utf-8")
    (tmp_path / "m3_b.py").write_text("def foo():\n    return 'needle " + ("x" * 500) + "'\n", encoding="utf-8")
    r3_g = srv.tool_prism_skeleton({"paths": ["m3_a.py", "m3_b.py"], "mode": "granular", "blind": True, "task": "needle", "max_tokens": 64})
    assert r3_g["ok"] is True and "def f0()" in r3_g["packet"]
    r3_ms = srv.tool_prism_skeleton({"paths": ["m3_a.py", "m3_b.py"], "mode": "mid_side", "blind": True, "task": "needle", "max_tokens": 64})
    assert r3_ms["ok"] is False
    r3_ms_ok = srv.tool_prism_skeleton({"paths": ["m3_a.py", "m3_b.py"], "mode": "mid_side", "blind": True, "task": "needle", "max_tokens": r3_ms["min_budget_tokens"]})
    assert r3_ms_ok["ok"] is True and "def f0()" in r3_ms_ok["packet"]
    doc = "(" + " ".join(['"needle"'] * 12) + ")\n"
    (tmp_path / "m3_amb_a.py").write_text(doc + "def real_fn(x='" + ("z" * 200) + "'):\n    return x\n", encoding="utf-8")
    (tmp_path / "m3_amb_b.py").write_text(doc, encoding="utf-8")
    r3_amb = srv.tool_prism_skeleton({"paths": ["m3_amb_a.py", "m3_amb_b.py"], "mode": "ambisonic", "blind": True, "task": "needle", "max_tokens": 64})
    assert r3_amb["ok"] is False
    r3_amb_ok = srv.tool_prism_skeleton({"paths": ["m3_amb_a.py", "m3_amb_b.py"], "mode": "ambisonic", "blind": True, "task": "needle", "max_tokens": r3_amb["min_budget_tokens"]})
    assert r3_amb_ok["ok"] is True and "def " in r3_amb_ok["packet"]

    # M4: blind vocoder rejects stub with placeholder normalized sig `:: ""` when real carrier exists
    (tmp_path / "m.py").write_text("# needle result cloud\n", encoding="utf-8")
    (tmp_path / "v_a.py").write_text('"""   """ # needle\n', encoding="utf-8")
    (tmp_path / "v_b.py").write_text('result = "cloud ' + ("0" * 100) + '"\n', encoding="utf-8")
    r4 = srv.tool_prism_skeleton({"paths": ["m.py", "v_a.py", "v_b.py"], "mode": "vocoder", "blind": True, "task": "audit", "max_tokens": 64})
    assert r4["ok"] is False and r4["min_budget_tokens"] > 64
    mb4 = r4["min_budget_tokens"]
    r4_ok = srv.tool_prism_skeleton({"paths": ["m.py", "v_a.py", "v_b.py"], "mode": "vocoder", "blind": True, "task": "audit", "max_tokens": mb4})
    assert r4_ok["ok"] is True and "@F2:L1-L1" in r4_ok["packet"] and estimate_tokens(r4_ok["packet"]) <= mb4
    assert srv.tool_prism_skeleton({"paths": ["m.py", "v_a.py", "v_b.py"], "mode": "vocoder", "blind": True, "task": "audit", "max_tokens": mb4 - 1})["ok"] is False


def test_r21_m1_m2_diff_prefix_stripping_and_unicode_line_separator_blind_map(tmp_path: Path):
    from prism.blind_prime import alpha_normalize_source
    from prism.mcp_server import _map_blind_lines_to_raw
    from prism.skeleton_types import split_source_lines

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M1: unified-diff 1-char prefix (`-`, `+`, ` `) stripped before substantive check (`-    ""` rejected)
    words = " ".join(f"word{i}" for i in range(20))
    (tmp_path / "a.py").write_text('import os\nif True:\n\n    """needle"""\n    msg = "' + words + ' 0"\n', encoding="utf-8")
    (tmp_path / "b.py").write_text('import os\nif True:\n\n    msg = "' + words + ' 1"\n', encoding="utf-8")
    r1 = srv.tool_prism_skeleton({"paths": ["a.py", "b.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": 64})
    assert r1["ok"] is False and r1["min_budget_tokens"] > 64
    mb1 = r1["min_budget_tokens"]
    r1_ok = srv.tool_prism_skeleton({"paths": ["a.py", "b.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": mb1})
    assert r1_ok["ok"] is True and "= " in r1_ok["packet"] and estimate_tokens(r1_ok["packet"]) <= mb1
    assert srv.tool_prism_skeleton({"paths": ["a.py", "b.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": mb1 - 1})["ok"] is False

    # M2: Unicode line separators (`\u2028`, `\u2029`, `\x85`, `\x0c`) preserve exact blind stop-brake provenance
    for fname, src in (
        ("u1.py", 'def foo():\n    x="a\u2028b"\n    assert False\n'),
        ("u2.py", 'def foo():\n    x="a\u2029b"\n    assert False\n'),
        ("u3.js", 'function foo() {\n    const x = "a\u2028b";\n    if (!x) return 0;\n}\n'),
    ):
        (tmp_path / fname).write_text(src, encoding="utf-8")
        bl_lns = alpha_normalize_source(src, path=fname, defined_names=("foo",)).blind_source.splitlines()
        mp = _map_blind_lines_to_raw(split_source_lines(src), bl_lns, path=fname, leaf="foo", fn_idx=0)
        assert mp[:4] == [1, 2, 2, 3]
        r2 = srv.tool_prism_packet({
            "paths": [fname], "task": "audit", "blind": True,
            "sidechain_key_ids": [f"{fname}::foo"], "budget_tokens": 500,
        })
        assert r2["ok"] is True
        assert r2["stop_brake_gate"]["raw_brakes"] == 1 and r2["stop_brake_gate"]["survived_brakes"] == 1


def test_r22_m1_m2_diff_truncation_notice_and_multiline_unicode_brake_accum(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M1: unprefixed unified-diff truncation notice "... (+N diff lines; hydrate ...)" is not substantive
    words = " ".join(f"word{i}" for i in range(20))
    (tmp_path / "a.py").write_text(
        'import os\nif True:\n\n    (\n' + ('        "needle"\n' * 14) + '    )\n    msg = "' + words + ' 0"\n',
        encoding="utf-8",
    )
    (tmp_path / "b.py").write_text('import os\nif True:\n\n    msg = "' + words + ' 1"\n', encoding="utf-8")
    r1 = srv.tool_prism_skeleton({"paths": ["a.py", "b.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": 64})
    assert r1["ok"] is False and r1["min_budget_tokens"] > 64
    mb1 = r1["min_budget_tokens"]
    r1_ok = srv.tool_prism_skeleton({"paths": ["a.py", "b.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": mb1})
    assert r1_ok["ok"] is True and "= " in r1_ok["packet"] and estimate_tokens(r1_ok["packet"]) <= mb1
    assert srv.tool_prism_skeleton({"paths": ["a.py", "b.py"], "mode": "mid_side", "blind": True, "task": "audit", "max_tokens": mb1 - 1})["ok"] is False

    # M2: Unicode line-separator fragments on the same raw line accumulate instead of overwriting the brake
    (tmp_path / "u_unclip.py").write_text('def foo():\n    assert False, "a\u2028b"\n', encoding="utf-8")
    (tmp_path / "u_clip.py").write_text('def foo():\n    assert False, "a\u2028b"\n' + ("    pass\n" * 45), encoding="utf-8")
    for fname, bud in (("u_unclip.py", 500), ("u_clip.py", 128), ("u_clip.py", 500)):
        r2 = srv.tool_prism_packet({
            "paths": [fname], "task": "audit", "blind": True,
            "sidechain_key_ids": [f"{fname}::foo"], "passthrough_below_tokens": 0, "budget_tokens": bud,
        })
        assert r2["ok"] is True
        g2 = r2["stop_brake_gate"]
        assert g2["raw_brakes"] == 1 and g2["survived_brakes"] == 1 and g2["survival_pct"] == 100.0


def test_r23_m1_to_m4_js_unicode_ls_stub_ellipsis_blind_ident_brakes_and_multiline_filenames(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M1: JS U+2028/U+2029 outside strings (and after // comments) trigger stop-brake extraction & pinning
    (tmp_path / "m1_ls.js").write_text(
        'function foo(x) {\n  let y = x;\u2028  if (!y) throw new Error("bad");\n  return y;\n}\n',
        encoding="utf-8",
    )
    (tmp_path / "m1_ps.js").write_text(
        'function bar(x) {\n  let y = x;\u2029  if (!y) throw new Error("bad2");\n  return y;\n}\n',
        encoding="utf-8",
    )
    (tmp_path / "m1_cmt.js").write_text(
        'function qux(x) {\n  // don\'t panic\u2028  if (!x) throw new Error("bad3");\n  return x;\n}\n',
        encoding="utf-8",
    )
    (tmp_path / "m1_blk.js").write_text(
        'function noop(x) {\n  /* ignored \u2028 if (!x) throw new Error("nope"); */\n  return x;\n}\n',
        encoding="utf-8",
    )
    for fn, bl in (("m1_ls.js", False), ("m1_ls.js", True), ("m1_ps.js", False), ("m1_cmt.js", False)):
        r1 = srv.tool_prism_packet(
            {"paths": [fn], "task": "audit", "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
        )
        assert r1["ok"] is True
        g1 = r1["stop_brake_gate"]
        assert g1["raw_brakes"] == 1 and g1["survived_brakes"] == 1 and g1["survival_pct"] == 100.0
    r1_blk = srv.tool_prism_packet(
        {"paths": ["m1_blk.js"], "task": "audit", "blind": True, "sidechain_key_ids": ["m1_blk.js::noop"], "passthrough_below_tokens": 0, "budget_tokens": 500}
    )
    assert r1_blk["ok"] is True and r1_blk["stop_brake_gate"]["survived_brakes"] == 0

    # M2: synthetic stub " ..." continuation suffix stripped before stop-brake check (blind & non-blind)
    (tmp_path / "m2.py").write_text(
        "if flag is None:\n" + ("    print(1)\n" * 70) + "\ndef foo():\n    return 1\n",
        encoding="utf-8",
    )
    (tmp_path / "m2_real.py").write_text(
        "if flag is None: ...\n" + ("x = 1\n" * 70) + "\ndef foo():\n    return 1\n",
        encoding="utf-8",
    )
    for fn, bl in (("m2.py", False), ("m2.py", True), ("m2_real.py", False)):
        r2 = srv.tool_prism_packet(
            {
                "paths": [fn],
                "task": "flag foo",
                "sidechain_key_ids": [f"{fn}::foo"],
                "blind": bl,
                "passthrough_below_tokens": 0,
                "budget_tokens": 500,
            }
        )
        assert r2["ok"] is True
        g2 = r2["stop_brake_gate"]
        assert g2["raw_brakes"] == 1 and g2["survived_brakes"] == 1 and g2["survival_pct"] == 100.0

    # M3: blind alpha-renamed identifier brakes (panic!/require/fail_closed) credited; comment brakes stay dropped
    (tmp_path / "m3.rs").write_text(
        'fn foo() {\n    panic!("bad");\n' + ("    let x = 1;\n" * 45) + "}\n",
        encoding="utf-8",
    )
    (tmp_path / "m3.sol").write_text(
        'contract C {\n  function f(uint x) public {\n    require(x > 0, "pos");\n'
        + ("    x = x + 1;\n" * 45)
        + "  }\n}\n",
        encoding="utf-8",
    )
    (tmp_path / "m3_fc.py").write_text(
        "def f(x):\n    fail_closed(x)\n" + ("    y = 1\n" * 45) + "    return y\n",
        encoding="utf-8",
    )
    for fn, keys, bud in (
        ("m3.rs", ["m3.rs::foo"], 500),
        ("m3.rs", ["m3.rs::foo"], 128),
        ("m3.sol", [], 500),
        ("m3_fc.py", ["m3_fc.py::f"], 500),
    ):
        args3: dict[str, object] = {
            "paths": [fn],
            "task": "audit",
            "blind": True,
            "passthrough_below_tokens": 0,
            "budget_tokens": bud,
        }
        if keys:
            args3["sidechain_key_ids"] = keys
        r3 = srv.tool_prism_packet(args3)
        assert r3["ok"] is True
        g3 = r3["stop_brake_gate"]
        assert g3["raw_brakes"] == 1 and g3["survived_brakes"] == 1 and g3["survival_pct"] == 100.0

    # Inline & block comment brakes in blind mode MUST stay 0/1; mixed exec + comment stays 1/2
    (tmp_path / "m3_cmt.py").write_text(
        "def f(x):\n    y = x + 1  # invariant: positive\n" + ("    z = 2\n" * 45) + "    return y\n",
        encoding="utf-8",
    )
    (tmp_path / "m3_cmt.js").write_text(
        "function f(x) {\n  let y = x + 1; /* invariant: positive */\n" + ("  let z = 2;\n" * 45) + "  return y;\n}\n",
        encoding="utf-8",
    )
    (tmp_path / "m3_mix.js").write_text(
        "function f(a) {\n  fail_closed(a);\u2028  // invariant: x\n" + ("  let z = 1;\n" * 45) + "  return a;\n}\n",
        encoding="utf-8",
    )
    for fn, exp_raw, exp_surv in (("m3_cmt.py", 1, 0), ("m3_cmt.js", 1, 0), ("m3_mix.js", 2, 1)):
        r3c = srv.tool_prism_packet(
            {
                "paths": [fn],
                "task": "audit",
                "sidechain_key_ids": [f"{fn}::f"],
                "blind": True,
                "passthrough_below_tokens": 0,
                "budget_tokens": 500,
            }
        )
        assert r3c["ok"] is True
        g3c = r3c["stop_brake_gate"]
        assert g3c["raw_brakes"] == exp_raw and g3c["survived_brakes"] == exp_surv

    # M4: multiline POSIX filenames ("\n" in filename) never shift header height across all 4 alternate modes
    src_m4 = "def needle(x='" + ("z" * 200) + "'):\n    return 1\n"
    m4_cases = [
        ("m4_gran", "granular", {"a" * 128 + "\nb.py": src_m4}),
        ("m4_ms", "mid_side", {"a\nb.py": src_m4, "c.py": "def other():\n    return 2\n"}),
        (
            "m4_ms_div",
            "mid_side",
            {
                "a\nb.py": "def needle(x='" + ("z" * 100) + "'):\n    return 1\n",
                "c\nd.py": "def needle(y='" + ("q" * 100) + "'):\n    return 2\n",
            },
        ),
        ("m4_voc", "vocoder", {"a\nb.py": src_m4}),
        ("m4_amb", "ambisonic", {"a\nb\nc.py": src_m4}),
        ("m4_amb_div", "ambisonic", {"a\n+b.py": src_m4, "c\n+d.py": src_m4.replace("return 1", "return 2")}),
    ]
    for sub_nm, mode_nm, fdict in m4_cases:
        sub_d = tmp_path / sub_nm
        sub_d.mkdir()
        rel_ps = []
        for fn, txt in fdict.items():
            (sub_d / fn).write_text(txt, encoding="utf-8")
            rel_ps.append(f"{sub_nm}/{fn}")
        r4 = srv.tool_prism_skeleton({"paths": rel_ps, "task": "needle", "mode": mode_nm, "max_tokens": 64})
        assert r4["ok"] is False and r4["min_budget_tokens"] > 64
        mb4 = r4["min_budget_tokens"]
        r4_ok = srv.tool_prism_skeleton({"paths": rel_ps, "task": "needle", "mode": mode_nm, "max_tokens": mb4})
        assert r4_ok["ok"] is True and "def needle" in r4_ok["packet"] and estimate_tokens(r4_ok["packet"]) <= mb4
        assert srv.tool_prism_skeleton({"paths": rel_ps, "task": "needle", "mode": mode_nm, "max_tokens": mb4 - 1})["ok"] is False


def test_r24_m1_to_m6_js_regex_u2028_double_ellipsis_blind_stub_frag_list_multiline_cmt_and_passthrough(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M1: regex literal & multiline block comment before U+2028 never suppress stop-brake pinning
    (tmp_path / "m1_rx.js").write_text(
        'function foo(x) {\n  let y = /["]/.test(x);\u2028  if (!y) throw new Error("bad");\n  return y;\n}\n',
        encoding="utf-8",
    )
    (tmp_path / "m1_bc.js").write_text(
        "function foo(x) {\n  /* a\n   * don't */ let y = x;\u2028  if (!y) throw new Error('bad');\n  return y;\n}\n",
        encoding="utf-8",
    )
    for fn, bl in (("m1_rx.js", False), ("m1_bc.js", False), ("m1_bc.js", True)):
        r1 = srv.tool_prism_packet(
            {"paths": [fn], "task": "audit", "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
        )
        assert r1["ok"] is True
        g1 = r1["stop_brake_gate"]
        assert g1["raw_brakes"] == 1 and g1["survived_brakes"] == 1 and g1["survival_pct"] == 100.0

    # M2: genuine trailing "..." + synthetic " ..." ("if flag is None: ... ...") strips ONE " ..." -> 1/1
    (tmp_path / "m2_de.py").write_text(
        "if flag is None: ...\nelse:\n" + ("    print(1)\n" * 70) + "\ndef foo():\n    return 1\n",
        encoding="utf-8",
    )
    for bl in (False, True):
        r2 = srv.tool_prism_packet(
            {
                "paths": ["m2_de.py"],
                "task": "flag foo",
                "sidechain_key_ids": ["m2_de.py::foo"],
                "blind": bl,
                "passthrough_below_tokens": 0,
                "budget_tokens": 500,
            }
        )
        assert r2["ok"] is True
        g2 = r2["stop_brake_gate"]
        assert g2["raw_brakes"] == 1 and g2["survived_brakes"] == 1 and g2["survival_pct"] == 100.0

    # M3: blind stub with executable identifier brake (`if fail_closed(flag):`) -> 1/1; comment-only stays 0/1; L1+L32 stays 1/2
    (tmp_path / "m3_stub.py").write_text(
        "if fail_closed(flag):\n" + ("    print(1)\n" * 70) + "\ndef foo():\n    return 1\n",
        encoding="utf-8",
    )
    (tmp_path / "m3_cmt.py").write_text(
        "if flag:  # invariant: positive\n" + ("    print(1)\n" * 70) + "\ndef foo():\n    return 1\n",
        encoding="utf-8",
    )
    (tmp_path / "m3_two.py").write_text(
        "if flag is None:\n" + ("    print(1)\n" * 30) + "    assert x > 0\n" + ("    print(1)\n" * 40) + "\ndef foo():\n    return 1\n",
        encoding="utf-8",
    )
    for fn, exp_r, exp_s in (("m3_stub.py", 1, 1), ("m3_cmt.py", 1, 0), ("m3_two.py", 2, 1)):
        r3 = srv.tool_prism_packet(
            {
                "paths": [fn],
                "task": "flag foo",
                "sidechain_key_ids": [f"{fn}::foo"],
                "blind": True,
                "passthrough_below_tokens": 0,
                "budget_tokens": 500,
            }
        )
        assert r3["ok"] is True
        g3 = r3["stop_brake_gate"]
        assert g3["raw_brakes"] == exp_r and g3["survived_brakes"] == exp_s

    # M4: two U+2028-separated guards on one line clipped after call #1 reports 1/2 (not 2/2!), unclipped 2/2
    guard = 'fail_closed(x, "' + ("z" * 55) + '");'
    (tmp_path / "m4_dup.js").write_text(
        "function foo(x) {\n  " + guard + "\u2028  " + guard + "\n" + ("  x++;\n" * 45) + "  return x;\n}\n",
        encoding="utf-8",
    )
    r4_clip = srv.tool_prism_packet(
        {"paths": ["m4_dup.js"], "task": "audit", "sidechain_key_ids": ["m4_dup.js::foo"], "blind": True, "passthrough_below_tokens": 0, "budget_tokens": 128}
    )
    assert r4_clip["ok"] is True and r4_clip["stop_brake_gate"]["raw_brakes"] == 2 and r4_clip["stop_brake_gate"]["survived_brakes"] == 1
    r4_full = srv.tool_prism_packet(
        {"paths": ["m4_dup.js"], "task": "audit", "sidechain_key_ids": ["m4_dup.js::foo"], "blind": True, "passthrough_below_tokens": 0, "budget_tokens": 500}
    )
    assert r4_full["ok"] is True and r4_full["stop_brake_gate"]["raw_brakes"] == 2 and r4_full["stop_brake_gate"]["survived_brakes"] == 2

    # M5: multiline block comment containing `https://` or U+2028 before `fail_closed(x);` in blind mode -> 1/1
    (tmp_path / "m5_url.js").write_text(
        "function foo(x) {\n  /* see\n https://example.org */ fail_closed(x);\n" + ("  x++;\n" * 45) + "  return x;\n}\n",
        encoding="utf-8",
    )
    (tmp_path / "m5_ls.js").write_text(
        "function foo(x) {\n  /* a\u2028b */ fail_closed(x);\n" + ("  x++;\n" * 45) + "  return x;\n}\n",
        encoding="utf-8",
    )
    for fn, bud in (("m5_url.js", 500), ("m5_url.js", 128), ("m5_ls.js", 500)):
        r5 = srv.tool_prism_packet(
            {"paths": [fn], "task": "audit", "sidechain_key_ids": [f"{fn}::foo"], "blind": True, "passthrough_below_tokens": 0, "budget_tokens": bud}
        )
        assert r5["ok"] is True
        g5 = r5["stop_brake_gate"]
        assert g5["raw_brakes"] == 1 and g5["survived_brakes"] == 1 and g5["survival_pct"] == 100.0

    # M6: multiline raw-passthrough & skeleton filename "a\nb.py" tags all header lines as framing
    (tmp_path / "a\nb.py").write_text('X = "' + ("z" * 135) + '"\n', encoding="utf-8")
    r6 = srv.tool_prism_packet(
        {"paths": ["a\nb.py"], "task": "界" * 100, "passthrough_below_tokens": 1000, "include_event_ids": True, "budget_tokens": 128}
    )
    assert r6["ok"] is False and r6["min_budget_tokens"] > 128
    mb6 = r6["min_budget_tokens"]
    r6_ok = srv.tool_prism_packet(
        {"paths": ["a\nb.py"], "task": "界" * 100, "passthrough_below_tokens": 1000, "include_event_ids": True, "budget_tokens": mb6}
    )
    assert r6_ok["ok"] is True and 'X = "' in r6_ok["packet"] and r6_ok["event_ids"] == ["a\nb.py::X"] and estimate_tokens(r6_ok["packet"]) <= mb6
    assert srv.tool_prism_packet(
        {"paths": ["a\nb.py"], "task": "界" * 100, "passthrough_below_tokens": 1000, "include_event_ids": True, "budget_tokens": mb6 - 1}
    )["ok"] is False


def test_r25_m1_to_m3_u2028_in_block_cmt_ff_subline_clip_and_ast_colon_stub(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M1: U+2028 inside removed block comment never shifts rendered fragment alignment
    (tmp_path / "m1a.js").write_text(
        "function foo(x) {\n  x++; /* a\u2028b */ fail_closed(x);\n" + ("  x++;\n" * 45) + "  return x;\n}\n",
        encoding="utf-8",
    )
    (tmp_path / "m1b.js").write_text(
        "function foo(x) {\n  fail_closed(x); /* a\u2028b */ fail_closed(x);\n" + ("  x++;\n" * 45) + "  return x;\n}\n",
        encoding="utf-8",
    )
    (tmp_path / "m1c.js").write_text(
        "function foo(x) {\n  x++; /* a\u2028fail_closed(x); */\n" + ("  x++;\n" * 45) + "  return x;\n}\n",
        encoding="utf-8",
    )
    (tmp_path / "m1d.js").write_text(
        "function foo(x) {\n  /* a */ \u2028 let y = x; /* b */ fail_closed(y);\n" + ("  x++;\n" * 45) + "  return x;\n}\n",
        encoding="utf-8",
    )
    for fn, bud, exp_r, exp_s in (
        ("m1a.js", 500, 1, 1),
        ("m1a.js", 128, 1, 1),
        ("m1b.js", 500, 2, 2),
        ("m1b.js", 128, 2, 2),
        ("m1c.js", 500, 1, 0),
        ("m1d.js", 500, 1, 1),
    ):
        r1 = srv.tool_prism_packet(
            {
                "paths": [fn],
                "task": "audit",
                "sidechain_key_ids": [f"{fn}::foo"],
                "blind": True,
                "passthrough_below_tokens": 0,
                "budget_tokens": bud,
            }
        )
        assert r1["ok"] is True
        g1 = r1["stop_brake_gate"]
        assert g1["raw_brakes"] == exp_r and g1["survived_brakes"] == exp_s

    # M2: clipping unrelated trailing \f sub-line preserves surviving earlier brake (and drops clipped later brake)
    (tmp_path / "m2_before.js").write_text(
        'function foo(x) {\n  fail_closed(x);\f  const a="' + ("a" * 180) + '";\n' + ("  x++;\n" * 45) + "  return x;\n}\n",
        encoding="utf-8",
    )
    (tmp_path / "m2_after.js").write_text(
        'function foo(x) {\n  const a="' + ("a" * 180) + '";\f  fail_closed(x);\n' + ("  x++;\n" * 45) + "  return x;\n}\n",
        encoding="utf-8",
    )
    for fn, bud, exp_s in (
        ("m2_before.js", 128, 1),
        ("m2_before.js", 500, 1),
        ("m2_after.js", 128, 0),
        ("m2_after.js", 500, 1),
    ):
        r2 = srv.tool_prism_packet(
            {
                "paths": [fn],
                "task": "audit",
                "sidechain_key_ids": [f"{fn}::foo"],
                "blind": True,
                "passthrough_below_tokens": 0,
                "budget_tokens": bud,
            }
        )
        assert r2["ok"] is True
        g2 = r2["stop_brake_gate"]
        assert g2["raw_brakes"] == 1 and g2["survived_brakes"] == exp_s

    # M3: Python AST function stub signature omitting trailing ":" matches raw line-1 brake (blind & non-blind)
    (tmp_path / "m3_ast.py").write_text(
        "def f(flag=fail_closed()):\n" + ("    print(1)\n" * 90) + "\ndef foo():\n    return 1\n",
        encoding="utf-8",
    )
    for bl in (False, True):
        r3 = srv.tool_prism_packet(
            {
                "paths": ["m3_ast.py"],
                "task": "flag foo",
                "sidechain_key_ids": ["m3_ast.py::foo"],
                "blind": bl,
                "passthrough_below_tokens": 0,
                "budget_tokens": 500,
            }
        )
        assert r3["ok"] is True
        g3 = r3["stop_brake_gate"]
        assert g3["raw_brakes"] == 1 and g3["survived_brakes"] == 1 and g3["survival_pct"] == 100.0


def test_r26_m1_to_m3_shared_frag_comment_brake_all_splitlines_and_ast_punct_ws(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M1: removed comment brake sharing rendered fragment 0 with earlier live guard is never credited
    (tmp_path / "m1a.js").write_text(
        "function foo(x) {\n  if (x == 0) return; /* a\u2028y ==\f0 */ x++;\n" + ("  x++;\n" * 45) + "  return x;\n}\n",
        encoding="utf-8",
    )
    (tmp_path / "m1b.js").write_text(
        "function foo(x) {\n  if (x == 0) return; /* a\u2028y == 0 */ x++;\n" + ("  x++;\n" * 45) + "  return x;\n}\n",
        encoding="utf-8",
    )
    r1a = srv.tool_prism_packet(
        {"paths": ["m1a.js"], "task": "audit", "sidechain_key_ids": ["m1a.js::foo"], "blind": True, "passthrough_below_tokens": 0, "budget_tokens": 500}
    )
    assert r1a["ok"] is True and r1a["stop_brake_gate"]["survived_brakes"] == 1 and r1a["stop_brake_gate"]["raw_brakes"] == 1
    r1b = srv.tool_prism_packet(
        {"paths": ["m1b.js"], "task": "audit", "sidechain_key_ids": ["m1b.js::foo"], "blind": True, "passthrough_below_tokens": 0, "budget_tokens": 500}
    )
    assert r1b["ok"] is True and r1b["stop_brake_gate"]["raw_brakes"] == 2 and r1b["stop_brake_gate"]["survived_brakes"] == 1

    # M2: all non-CR/LF Python splitlines() Unicode separators (\x0b, \x0c/\f, \x1c-\x1e, \x85) extract & pin stop brakes
    (tmp_path / "case.js").write_text(
        "function bar(x) {\n  x++;\f  if (!x) throw new Error();\n" + ("  x++;\n" * 45) + "  return x;\n}\n\n"
        "function foo(x) {\n  return x;\n}\n",
        encoding="utf-8",
    )
    for bl in (False, True):
        r2 = srv.tool_prism_packet(
            {"paths": ["case.js"], "task": "foo", "sidechain_key_ids": ["case.js::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
        )
        assert r2["ok"] is True and r2["stop_brake_gate"]["raw_brakes"] == 1 and r2["stop_brake_gate"]["survived_brakes"] == 1
        assert len(r2["stop_brake_gate"]["pinned_events"]) == 1
    for idx, sep in enumerate(("\x0b", "\x1c", "\x1d", "\x1e", "\x85")):
        fn = f"m2_sep_{idx}.js"
        (tmp_path / fn).write_text(f"function bar(x) {{\n  x++;{sep}  if (!x) throw new Error();\n  return x;\n}}\n", encoding="utf-8")
        rs = srv.tool_prism_packet({"paths": [fn], "task": "audit", "passthrough_below_tokens": 0, "budget_tokens": 500})
        assert rs["ok"] is True and rs["stop_brake_gate"]["raw_brakes"] == 1 and rs["stop_brake_gate"]["survived_brakes"] == 1

    # M3: Python AST stub signature punctuation whitespace (`int = fail_closed()` vs `int=fail_closed()`) matches 1/1 without pinning
    (tmp_path / "m3_ws.py").write_text(
        "def f(flag: int = fail_closed()) -> bool:\n" + ("    print(1)\n" * 90) + "\ndef foo():\n    return 1\n",
        encoding="utf-8",
    )
    for bl in (False, True):
        r3 = srv.tool_prism_packet(
            {"paths": ["m3_ws.py"], "task": "flag foo", "sidechain_key_ids": ["m3_ws.py::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
        )
        assert r3["ok"] is True
        g3 = r3["stop_brake_gate"]
        assert g3["raw_brakes"] == 1 and g3["survived_brakes"] == 1 and g3["pinned_events"] == []


def test_r27_m1_m2_short_live_segment_and_ast_stub_trigger_matching(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M1: 3-char live code segment (`==0`) after block comment with U+2028 is credited via _CODE_BRAKE_RX
    (tmp_path / "m1_eq0.js").write_text(
        "function foo(x) {\n  if (x /* a\u2028b */ ==0\n  ) return;\n" + ("  x++;\n" * 45) + "  return x;\n}\n",
        encoding="utf-8",
    )
    r1 = srv.tool_prism_packet(
        {"paths": ["m1_eq0.js"], "task": "audit", "sidechain_key_ids": ["m1_eq0.js::foo"], "blind": True, "passthrough_below_tokens": 0, "budget_tokens": 500}
    )
    assert r1["ok"] is True and r1["stop_brake_gate"]["raw_brakes"] == 1 and r1["stop_brake_gate"]["survived_brakes"] == 1

    # M2: Python AST quote rewriting, docstring preview, decorators, & multiline def headers match by trigger without displacing real guards
    (tmp_path / "m2_quote.py").write_text(
        'def f(flag: str = fail_closed("foo")) -> bool:\n'
        + ("    print(1)\n" * 90)
        + "\ndef bar(x):\n    assert x\n    return x\n\ndef foo():\n    return 1\n",
        encoding="utf-8",
    )
    (tmp_path / "m2_doc.py").write_text(
        'def f(flag: int = fail_closed()) -> bool:\n    """Return flag."""\n'
        + ("    print(1)\n" * 90)
        + "\ndef bar(x):\n    assert x\n    return x\n\ndef foo():\n    return 1\n",
        encoding="utf-8",
    )
    (tmp_path / "m2_ml.py").write_text(
        '@dec\ndef f(\n    flag: str = fail_closed("foo"),\n) -> bool:\n    """Return \'flag\'."""\n'
        + ("    print(1)\n" * 90)
        + "\ndef bar(x):\n    assert x\n    return x\n\ndef foo():\n    return 1\n",
        encoding="utf-8",
    )
    for fn in ("m2_quote.py", "m2_doc.py", "m2_ml.py"):
        for bl in (False, True):
            r2 = srv.tool_prism_packet(
                {"paths": [fn], "task": "flag foo", "sidechain_key_ids": [f"{fn}::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
            )
            assert r2["ok"] is True
            g2 = r2["stop_brake_gate"]
            assert g2["raw_brakes"] == 2 and g2["survived_brakes"] == 2 and len(g2["pinned_events"]) == 1

    # Docstring containing brake word (`"""must assert x"""`) never falsely credits body `assert x`
    (tmp_path / "m2_fakedoc.py").write_text(
        'def f(x):\n    """must assert x"""\n' + ("    print(1)\n" * 90) + "    assert x\n\ndef foo():\n    return 1\n",
        encoding="utf-8",
    )
    for bl in (False, True):
        rf = srv.tool_prism_packet(
            {"paths": ["m2_fakedoc.py"], "task": "foo", "sidechain_key_ids": ["m2_fakedoc.py::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
        )
        assert rf["ok"] is True and rf["stop_brake_gate"]["raw_brakes"] == 1 and rf["stop_brake_gate"]["survived_brakes"] == 0


def test_r28_m1_to_m3_single_use_stub_trigger_multiset_ast_unparse_and_ws(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    def make_py(hdr: str, n: int, names: list[str]) -> str:
        parts = [hdr + "\n" + ("    print(1)\n" * n)]
        for nm in names:
            parts.append(f"\ndef {nm}(x):\n    assert x\n" + ("    print(1)\n" * 15) + "    return x\n")
        parts.append("\ndef foo():\n    return 1\n")
        return "".join(parts)

    # M1: single stub signature never awards 2 credits or credits dropped leading `# invariant:` header comment
    hdr1 = "# invariant: never accept missing flags\ndef f(flag=invariant() is None):"
    (tmp_path / "m1_90.py").write_text(make_py(hdr1, 90, ["bar"]), encoding="utf-8")
    (tmp_path / "m1_20.py").write_text(make_py(hdr1, 20, ["bar"]), encoding="utf-8")
    for fn, bl, exp_s, exp_pins in (
        ("m1_90.py", False, 2, 1),
        ("m1_90.py", True, 2, 1),
        ("m1_20.py", False, 3, 2),
        ("m1_20.py", True, 2, 2),
    ):
        r1 = srv.tool_prism_packet(
            {"paths": [fn], "task": "flag foo", "sidechain_key_ids": [f"{fn}::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
        )
        assert r1["ok"] is True
        g1 = r1["stop_brake_gate"]
        assert g1["raw_brakes"] == 3 and g1["survived_brakes"] == exp_s and len(g1["pinned_events"]) == exp_pins

    # M2: all triggers in stub signature enter multiset (AST unparse `== (0)` -> `== 0` before `fail_closed()`, plus multiline 2-guard def)
    hdr2 = "def f(flag=x == (0), state=fail_closed()):"
    (tmp_path / "m2_10.py").write_text(make_py(hdr2, 10, ["bar", "baz", "qux"]), encoding="utf-8")
    (tmp_path / "m2_90.py").write_text(make_py(hdr2, 90, ["bar"]), encoding="utf-8")
    for fn, exp_tot in (("m2_10.py", 4), ("m2_90.py", 2)):
        for bl in (False, True):
            r2 = srv.tool_prism_packet(
                {"paths": [fn], "task": "flag foo", "sidechain_key_ids": [f"{fn}::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
            )
            assert r2["ok"] is True
            g2 = r2["stop_brake_gate"]
            assert g2["raw_brakes"] == exp_tot and g2["survived_brakes"] == exp_tot and len(g2["pinned_events"]) == exp_tot - 1

    hdr2b = "def f(\n    flag_a=fail_closed(),\n    flag_b=check() is None,\n):"
    (tmp_path / "m2_ml.py").write_text(make_py(hdr2b, 90, ["bar"]), encoding="utf-8")
    for bl in (False, True):
        r2b = srv.tool_prism_packet(
            {"paths": ["m2_ml.py"], "task": "flag_a flag_b foo", "sidechain_key_ids": ["m2_ml.py::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
        )
        assert r2b["ok"] is True and r2b["stop_brake_gate"]["raw_brakes"] == 3 and r2b["stop_brake_gate"]["survived_brakes"] == 3

    # M3: internal whitespace (`is  None` vs `is None`) + quote rewriting matches cleanly without displacing real guards
    hdr3 = 'def f(flag=check("foo") is  None):'
    (tmp_path / "m3_10.py").write_text(make_py(hdr3, 10, ["bar", "baz", "qux"]), encoding="utf-8")
    (tmp_path / "m3_90.py").write_text(make_py(hdr3, 90, ["bar"]), encoding="utf-8")
    for fn, exp_tot in (("m3_10.py", 4), ("m3_90.py", 2)):
        for bl in (False, True):
            r3 = srv.tool_prism_packet(
                {"paths": [fn], "task": "flag foo", "sidechain_key_ids": [f"{fn}::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
            )
            assert r3["ok"] is True
            g3 = r3["stop_brake_gate"]
            assert g3["raw_brakes"] == exp_tot and g3["survived_brakes"] == exp_tot and len(g3["pinned_events"]) == exp_tot - 1

    # Inline comment brake on multiline def is honestly dropped while surviving default-arg guard is credited
    hdr4 = "def f(\n    flag_a=1,  # invariant: positive\n    flag_b=fail_closed(),\n):"
    (tmp_path / "m4_cmt.py").write_text(make_py(hdr4, 90, ["bar"]), encoding="utf-8")
    for bl in (False, True):
        r4 = srv.tool_prism_packet(
            {"paths": ["m4_cmt.py"], "task": "flag_a flag_b foo", "sidechain_key_ids": ["m4_cmt.py::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
        )
        assert r4["ok"] is True and r4["stop_brake_gate"]["raw_brakes"] == 3 and r4["stop_brake_gate"]["survived_brakes"] == 2


def test_r29_m1_to_m4_py_multiline_str_cmt_non_ast_stub_slice_long_ws_and_u2028_tok_offs(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    def make_py(hdr: str, n: int, names: list[str]) -> str:
        parts = [hdr + "\n" + ("    print(1)\n" * n)]
        for nm in names:
            parts.append(f"\ndef {nm}(x):\n    assert x\n" + ("    print(1)\n" * 15) + "    return x\n")
        parts.append("\ndef foo():\n    return 1\n")
        return "".join(parts)

    # M1: whole-event Python comment stripping handles `# invariant:` after closing triple-quote `more"""),`
    hdr1 = 'def f(\n    flag=check("""example\nmore"""),  # invariant: positive\n    value=invariant() is None,\n):'
    (tmp_path / "m1_90.py").write_text(make_py(hdr1, 90, ["bar"]), encoding="utf-8")
    (tmp_path / "m1_20.py").write_text(make_py(hdr1, 20, ["bar"]), encoding="utf-8")
    for fn, bl, exp_s, exp_pins in (
        ("m1_90.py", False, 2, 1),
        ("m1_90.py", True, 2, 1),
        ("m1_20.py", False, 3, 2),
        ("m1_20.py", True, 2, 2),
    ):
        r1 = srv.tool_prism_packet(
            {"paths": [fn], "task": "flag foo", "sidechain_key_ids": [f"{fn}::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
        )
        assert r1["ok"] is True
        g1 = r1["stop_brake_gate"]
        assert g1["raw_brakes"] == 3 and g1["survived_brakes"] == exp_s and len(g1["pinned_events"]) == exp_pins

    # M2: shortened non-AST stub never credits omitted trailing U+2028 segment; intact JS_ULS stub still credits 2/2
    hdr2 = 'function f(flag = check() == 0, mode = fail_closed()) { log("' + ("x" * 64) + '");\u2028if (!flag) fail_closed();'
    for n, exp_s in ((150, 1), (20, 2)):
        fn = f"m2_{n}.js"
        (tmp_path / fn).write_text(hdr2 + "\n" + ("  flag++;\n" * n) + "}\n\nfunction foo() { return 1; }\n", encoding="utf-8")
        for bl in (False, True):
            r2 = srv.tool_prism_packet(
                {"paths": [fn], "task": "flag foo", "sidechain_key_ids": [f"{fn}::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
            )
            assert r2["ok"] is True and r2["stop_brake_gate"]["raw_brakes"] == 2 and r2["stop_brake_gate"]["survived_brakes"] == exp_s

    (tmp_path / "m2_uls.js").write_text(
        "function big(flag /* a\u2028b */ = fail_closed()) {\n"
        + ("  flag++;\n" * 150)
        + "}\n\nfunction bar(x) {\n  if (!x) throw new Error();\n  return x;\n}\n\nfunction foo() { return 1; }\n",
        encoding="utf-8",
    )
    for bl in (False, True):
        r2u = srv.tool_prism_packet(
            {"paths": ["m2_uls.js"], "task": "flag foo", "sidechain_key_ids": ["m2_uls.js::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
        )
        assert r2u["ok"] is True and r2u["stop_brake_gate"]["raw_brakes"] == 2 and r2u["stop_brake_gate"]["survived_brakes"] == 2

    # M3: 40+ spaces inside `is ... None` collapse before trigger truncation/comparison
    hdr3 = 'def f(flag=check("foo") is' + (" " * 40) + "None):"
    (tmp_path / "m3_90.py").write_text(make_py(hdr3, 90, ["bar"]), encoding="utf-8")
    (tmp_path / "m3_10.py").write_text(make_py(hdr3, 10, ["bar", "baz", "qux"]), encoding="utf-8")
    for fn, exp_tot in (("m3_90.py", 2), ("m3_10.py", 4)):
        for bl in (False, True):
            r3 = srv.tool_prism_packet(
                {"paths": [fn], "task": "flag foo", "sidechain_key_ids": [f"{fn}::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
            )
            assert r3["ok"] is True
            g3 = r3["stop_brake_gate"]
            assert g3["raw_brakes"] == exp_tot and g3["survived_brakes"] == exp_tot and len(g3["pinned_events"]) == exp_tot - 1

    # M4: U+2028 inside Python string never drifts `_py_blind_comment_doc_edits` line offsets before `# invariant`
    hdr4 = 'def f(value=check() is None or invariant(),\n    note="a\u2028example string",\n    flag=1,  # invariant\n):'
    (tmp_path / "m4_u2028.py").write_text(make_py(hdr4, 90, ["bar"]), encoding="utf-8")
    for bl in (False, True):
        r4 = srv.tool_prism_packet(
            {"paths": ["m4_u2028.py"], "task": "flag foo", "sidechain_key_ids": ["m4_u2028.py::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
        )
        assert r4["ok"] is True and r4["stop_brake_gate"]["raw_brakes"] == 3 and r4["stop_brake_gate"]["survived_brakes"] == 2


def test_r30_m1_m2_cpp_ws_template_and_mid_ident_stub_clip(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M1: whitespace-insensitive prefix alignment handles C++ `f( bool` -> `f(bool` and templated C++ line 2
    (tmp_path / "t90.cpp").write_text(
        "void f( bool flag = fail_closed()) {\n" + ("    flag = !flag;\n" * 90) + "}\n\nvoid foo() { return; }\n",
        encoding="utf-8",
    )
    (tmp_path / "ttpl.cpp").write_text(
        "template<class T>\nvoid f( bool flag = fail_closed()) {\n" + ("    flag = !flag;\n" * 90) + "}\n\nvoid foo() { return; }\n",
        encoding="utf-8",
    )
    for fn in ("t90.cpp", "ttpl.cpp"):
        for bl in (False, True):
            r1 = srv.tool_prism_packet(
                {"paths": [fn], "task": "flag foo", "sidechain_key_ids": [f"{fn}::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
            )
            assert r1["ok"] is True
            g1 = r1["stop_brake_gate"]
            assert g1["raw_brakes"] == 1 and g1["survived_brakes"] == 1 and g1["pinned_events"] == []

    cpp7 = "void f( bool flag = fail_closed()) {\n" + ("    flag = !flag;\n" * 7) + "}\n"
    for nm in ("bar", "baz", "qux"):
        cpp7 += f"\nvoid {nm}(int x) {{\n    assert(x);\n" + ("    x++;\n" * 15) + "}\n"
    cpp7 += "\nvoid foo() { return; }\n"
    (tmp_path / "t7.cpp").write_text(cpp7, encoding="utf-8")
    for bl in (False, True):
        r1b = srv.tool_prism_packet(
            {"paths": ["t7.cpp"], "task": "flag foo", "sidechain_key_ids": ["t7.cpp::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
        )
        assert r1b["ok"] is True
        g1b = r1b["stop_brake_gate"]
        assert g1b["raw_brakes"] == 4 and g1b["survived_brakes"] == 4 and len(g1b["pinned_events"]) == 3

    # M2: mid-identifier truncation (`fail_closed_count` -> `fail_closed...`) never fabricates a word boundary
    hdr_js = 'function f(flag) {\u2028log("' + ("x" * 50) + '"); let n = fail_closed_count; if (!flag) fail_closed();'
    for n, exp_s in ((150, 0), (20, 1)):
        fn = f"m2_{n}.js"
        (tmp_path / fn).write_text(hdr_js + "\n" + ("  flag++;\n" * n) + "}\n\nfunction foo() { return 1; }\n", encoding="utf-8")
        for bl in (False, True):
            r2 = srv.tool_prism_packet(
                {"paths": [fn], "task": "flag foo", "sidechain_key_ids": [f"{fn}::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
            )
            assert r2["ok"] is True and r2["stop_brake_gate"]["raw_brakes"] == 1 and r2["stop_brake_gate"]["survived_brakes"] == exp_s

    hdr_py = 'if flag and ("' + ("x" * 65) + '") and fail_closed_count and fail_closed():'
    (tmp_path / "m2_blk.py").write_text(hdr_py + "\n" + ("    print(1)\n" * 90) + "\ndef foo():\n    return 1\n", encoding="utf-8")
    for bl in (False, True):
        r2p = srv.tool_prism_packet(
            {"paths": ["m2_blk.py"], "task": "flag foo", "sidechain_key_ids": ["m2_blk.py::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
        )
        assert r2p["ok"] is True and r2p["stop_brake_gate"]["raw_brakes"] == 1 and r2p["stop_brake_gate"]["survived_brakes"] == 0


def test_r31_m1_to_m3_blind_comment_stripped_hdr_spans_and_py_hdr_colon_pos(tmp_path: Path):
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # M1: joined C++ header with `// default\n bool z = other() == 0)` in blind mode (1/2 at n=90, promotes f to 2/2 at n=20)
    for n, exp_s, exp_pins in ((90, 1, 0), (20, 2, 1)):
        fn = f"m1_{n}.cpp"
        (tmp_path / fn).write_text(
            "void f(bool flag = fail_closed() == 0, // default\n"
            "       bool z = other() == 0) {\n"
            + ("    flag = !flag;\n" * n)
            + "}\n\nvoid foo() { return; }\n",
            encoding="utf-8",
        )
        r1 = srv.tool_prism_packet(
            {"paths": [fn], "task": "flag foo", "sidechain_key_ids": [f"{fn}::foo"], "blind": True, "passthrough_below_tokens": 0, "budget_tokens": 500}
        )
        assert r1["ok"] is True
        g1 = r1["stop_brake_gate"]
        assert g1["raw_brakes"] == 2 and g1["survived_brakes"] == exp_s and len(g1["pinned_events"]) == exp_pins

    # M2: inline `/* fail_closed */` + `fail_closed_count` -> `fail_closed...` in blind mode (C++ & JS: 0/1 at n=90, promotes to 1/1 at n=20)
    for n, exp_s, exp_pins in ((90, 0, 0), (20, 1, 1)):
        fn_c = f"m2_{n}.cpp"
        (tmp_path / fn_c).write_text(
            "template<class T>\n"
            "void f( bool flag /* fail_closed */ = "
            + ("x" * 27)
            + " && fail_closed_count, bool z=fail_closed()) {\n"
            + ("    flag = !flag;\n" * n)
            + "}\n\nvoid foo() { return; }\n",
            encoding="utf-8",
        )
        fn_j = f"m2_{n}.js"
        (tmp_path / fn_j).write_text(
            "function f(flag /* fail_closed */ = "
            + ("x" * 43)
            + " && fail_closed_count, z = fail_closed()) {\n"
            + ("  flag++;\n" * n)
            + "}\n\nfunction foo() { return 1; }\n",
            encoding="utf-8",
        )
        for fn in (fn_c, fn_j):
            r2 = srv.tool_prism_packet(
                {"paths": [fn], "task": "flag foo", "sidechain_key_ids": [f"{fn}::foo"], "blind": True, "passthrough_below_tokens": 0, "budget_tokens": 500}
            )
            assert r2["ok"] is True
            g2 = r2["stop_brake_gate"]
            assert g2["raw_brakes"] == 1 and g2["survived_brakes"] == exp_s and len(g2["pinned_events"]) == exp_pins

    # M3: Python AST header slices at terminating `:` so omitted inline body (`): return unsafe is None`) never steals triggers
    (tmp_path / "m3_pin.py").write_text(
        "def f(\n    flag=fail_closed() is None,\n): return unsafe is None\n\n"
        "def bar(x):\n    assert x\n" + ("    print(1)\n" * 15) + "    return x\n\n"
        "def foo():\n    return 1\n",
        encoding="utf-8",
    )
    (tmp_path / "m3_stub.py").write_text(
        "def f(\n    flag=fail_closed() is None,\n): return unsafe is None; " + ("x = 1; " * 120) + "\n\n"
        "def bar(x):\n    assert x\n" + ("    print(1)\n" * 15) + "    return x\n\n"
        "def foo():\n    return 1\n",
        encoding="utf-8",
    )
    (tmp_path / "m3_one.py").write_text(
        "def f(x): return unsafe is None; " + ("x = 1; " * 120) + "\n\ndef foo():\n    return 1\n",
        encoding="utf-8",
    )
    for bl in (False, True):
        rp = srv.tool_prism_packet(
            {"paths": ["m3_pin.py"], "task": "flag foo", "sidechain_key_ids": ["m3_pin.py::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
        )
        assert rp["ok"] is True and rp["stop_brake_gate"]["raw_brakes"] == 3 and rp["stop_brake_gate"]["survived_brakes"] == 3 and len(rp["stop_brake_gate"]["pinned_events"]) == 2
        rs = srv.tool_prism_packet(
            {"paths": ["m3_stub.py"], "task": "flag foo", "sidechain_key_ids": ["m3_stub.py::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
        )
        assert rs["ok"] is True and rs["stop_brake_gate"]["raw_brakes"] == 3 and rs["stop_brake_gate"]["survived_brakes"] == 2 and len(rs["stop_brake_gate"]["pinned_events"]) == 1
        ro = srv.tool_prism_packet(
            {"paths": ["m3_one.py"], "task": "x foo", "sidechain_key_ids": ["m3_one.py::foo"], "blind": bl, "passthrough_below_tokens": 0, "budget_tokens": 500}
        )
        assert ro["ok"] is True and ro["stop_brake_gate"]["raw_brakes"] == 1 and ro["stop_brake_gate"]["survived_brakes"] == 0
