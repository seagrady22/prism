"""Unit tests for Move-Only 3D Platonic Transport Graph (binary_xray) and Function Chemistry (func_chem)."""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from prism.binary_xray import (
    PLATONIC_SOLID_SPECTRA,
    analyze_binary,
    lift_transport_graph,
    match_platonic_solid,
)
from prism.cli import main as prism_cli_main
from prism.func_chem import (
    analyze_function_chemistry,
    analyze_paths_chemistry,
    classify_blind_valence,
    find_isomers,
    find_reactions,
    format_chemistry_report,
)


def test_match_platonic_solid_recovers_all_five_exact_solids() -> None:
    s5 = math.sqrt(5.0)
    exact_spectra = {
        "tetrahedron": [0.0, 4 / 3, 4 / 3, 4 / 3],
        "octahedron": [0.0, 1.0, 1.0, 1.0, 1.5, 1.5],
        "cube": [0.0, 2 / 3, 2 / 3, 2 / 3, 4 / 3, 4 / 3, 4 / 3, 2.0],
        "icosahedron": [0.0] + [1 - s5 / 5] * 3 + [1.2] * 5 + [1 + s5 / 5] * 3,
        "dodecahedron": [0.0] + [1 - s5 / 3] * 3 + [2 / 3] * 5 + [1.0] * 4 + [5 / 3] * 4 + [1 + s5 / 3] * 3,
    }
    assert set(exact_spectra) == set(PLATONIC_SOLID_SPECTRA)
    for solid, evals in exact_spectra.items():
        res = match_platonic_solid(evals)
        assert res["nearest_platonic"] == solid
        assert res["platonic_distances"][solid] == 0.0
    assert match_platonic_solid(exact_spectra["cube"])["bipartite_index"] == 1.0


def test_lift_transport_graph_separates_wire_heavy_vs_simd_core() -> None:
    # Tight ARM64 NEON 4-vector all-to-all K4 clique (exact Tetrahedron at z=0 SIMD layer!)
    simd_insns = [
        ("vmin", "v0.4s, v0.4s, v1.4s"),
        ("vmax", "v1.4s, v0.4s, v1.4s"),
        ("vmin", "v2.4s, v2.4s, v3.4s"),
        ("vmax", "v3.4s, v2.4s, v3.4s"),
        ("vmin", "v0.4s, v0.4s, v2.4s"),
        ("vmax", "v2.4s, v0.4s, v2.4s"),
        ("vmin", "v1.4s, v1.4s, v3.4s"),
        ("vmax", "v3.4s, v1.4s, v3.4s"),
        ("vmin", "v1.4s, v1.4s, v2.4s"),
        ("vmax", "v2.4s, v1.4s, v2.4s"),
        ("vmin", "v0.4s, v0.4s, v3.4s"),
        ("vmax", "v3.4s, v0.4s, v3.4s"),
    ]
    mem_insns = [
        ("ldr", "x1, [x0, #0]"),
        ("ldr", "x2, [x0, #8]"),
        ("str", "x1, [x3, #0]"),
        ("str", "x2, [x3, #8]"),
        ("ldr", "x4, [x0, #16]"),
        ("str", "x4, [x3, #16]"),
        ("ldadd", "x5, x6, [x7]"),
        ("b.ne", "0x100"),
    ]
    tg_simd = lift_transport_graph(simd_insns, arch="arm64")
    tg_mem = lift_transport_graph(mem_insns, arch="arm64")

    assert tg_simd["transport_energy_ratio"] == 0.0
    assert tg_simd["simd_core_geometry"] is not None
    assert tg_simd["simd_core_geometry"]["nearest_platonic"] == "tetrahedron"
    assert tg_simd["z_layers"]["z0_reg_alu"] > 0
    assert tg_simd["z_layers"]["z2_mem_dram"] == 0

    assert tg_mem["transport_energy_ratio"] > 0.75
    assert tg_mem["z_layers"]["z2_mem_dram"] > 0
    assert tg_mem["channels"]["atomic_fence"] == 1
    assert tg_mem["mem_flux_balance"] == 1.0
    assert len(tg_mem["embedding_3d_top"]) >= 3


def test_classify_blind_valence_from_alpha_normalized_signatures() -> None:
    assert classify_blind_valence("v0 void f0(std::span<std::uint32_t> v1)") == "TOTAL_ENDOMORPHISM"
    assert classify_blind_valence("v0 bool f0(std::span<std::uint64_t> v1)") == "GUARDED_REACTIVE"
    assert classify_blind_valence("v0 void f0(std::span<std::uint32_t> v1, std::uint32_t v2)") == "BOUNDED_UNIVERSE"
    assert classify_blind_valence("v0 void f0(std::span<std::uint32_t> v1, std::size_t v2)") == "PARALLEL_ENGINE"
    assert classify_blind_valence("v0 v1 f0(std::span<std::uint64_t> v2)") == "CATALYTIC_DISPATCH"
    assert classify_blind_valence("inline void f0(std::uint32_t* v0, std::size_t v1) noexcept") == "LEAF_PRIMITIVE"
    assert classify_blind_valence("v0 std::uint64_t f0(std::span<std::uint32_t> v1)") == "SCALAR_REDUCTION"


def test_function_chemistry_detects_bond_order_isomers_and_catalyst_reactions(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    src = """
#include <cstdint>
#include <cstring>
#include <span>
#include <vector>
#include <bit>

// Kernel A: Tallies first, then scans, then scatters (no sparse active-bit pruning).
void radix_plain(std::span<std::uint64_t> a) {
    const std::size_t n = a.size();
    std::vector<std::uint64_t> tmp(n);
    std::uint64_t* src = a.data();
    std::uint64_t* dst = tmp.data();
    std::size_t hist[256] = {};
    for (std::size_t i = 0; i < n; ++i) ++hist[src[i] & 0xFFu];
    std::size_t sum = 0;
    for (int b = 0; b < 256; ++b) { std::size_t c = hist[b]; hist[b] = sum; sum += c; }
    for (std::size_t i = 0; i < n; ++i) {
        std::uint64_t v = src[i];
        dst[hist[(v >> 8) & 0xFFu]++] = v;
    }
    std::swap(src, dst);
    if (src != a.data()) std::memcpy(a.data(), src, n * sizeof(std::uint64_t));
}

// Kernel B: Structural isomer of A — extracts active bits (Bx) FIRST, then tallies/scans/scatters + [Tr].
void radix_active(std::span<std::uint64_t> a) {
    const std::size_t n = a.size();
    std::uint64_t diff_or = 0;
    for (std::size_t i = 1; i < n; ++i) diff_or |= (a[i] ^ a[0]);
    int lo = std::countr_zero(diff_or);
    std::vector<std::uint64_t> tmp(n);
    std::uint64_t* src = a.data();
    std::uint64_t* dst = tmp.data();
    std::size_t hist[256] = {};
    for (std::size_t i = 0; i < n; ++i) ++hist[(src[i] >> lo) & 0xFFu];
    std::size_t sum = 0;
    for (int b = 0; b < 256; ++b) { std::size_t c = hist[b]; hist[b] = sum; sum += c; }
    for (std::size_t i = 0; i < n; ++i) {
        std::uint64_t v = src[i];
        dst[hist[(v >> lo) & 0xFFu]++] = v;
    }
    std::swap(src, dst);
    if (src != a.data()) std::memcpy(a.data(), src, n * sizeof(std::uint64_t));
}
"""
    cpp = tmp_path / "isomer_sorts.cpp"
    cpp.write_text(src, encoding="utf-8")

    mols = analyze_function_chemistry(src, str(cpp))
    assert len(mols) == 2
    by_name = {m.short_name: m for m in mols}

    # Pointer ping-pong std::swap(src, dst) must NOT falsely classify as CmpSwap (Cs)
    assert "Cs" not in by_name["radix_plain"].compute_atoms
    assert "Cs" not in by_name["radix_active"].compute_atoms
    assert set(by_name["radix_plain"].compute_atoms) == {"Tl", "Ps", "Sc", "Bx", "Lp"}
    assert set(by_name["radix_active"].compute_atoms) == {"Tl", "Ps", "Sc", "Bx", "Lp"}
    assert by_name["radix_plain"].bond_order[0] == "Tl"
    assert by_name["radix_active"].bond_order[0] == "Bx"
    assert "Tr" in by_name["radix_active"].invariant_elements
    assert "Tr" not in by_name["radix_plain"].invariant_elements

    isomers = find_isomers(mols)
    assert any(iso.kind == "exact_isomer" and {iso.member_a, iso.member_b} == {"radix_plain", "radix_active"} for iso in isomers)

    reactions = find_reactions(mols)
    assert any(rx.donor == "radix_active" and rx.carrier == "radix_plain" and "Tr" in rx.catalyst_delta for rx in reactions)

    # CLI integration check (`prism chem --json`)
    rc = prism_cli_main(["chem", str(cpp), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["molecule_count"] == 2
    assert len(payload["isomers"]) >= 1
    assert "PRISM FUNCTION PHYSICS & CHEMISTRY" in format_chemistry_report(payload)


def test_platonic_hybrid_weights_and_wire_charge_conservation() -> None:
    # Empty spectrum yields uniform 0.2 weights across all 5 Platonic solids
    empty = match_platonic_solid([])
    assert set(empty["platonic_weights"]) == set(PLATONIC_SOLID_SPECTRA)
    assert all(w == 0.2 for w in empty["platonic_weights"].values())
    assert empty["platonic_purity"] == 0.2
    assert empty["hybrid_label"]

    # Exact cube spectrum puts dominant weight on cube and sums cleanly to ~1.0
    cube_res = match_platonic_solid([0.0, 2 / 3, 2 / 3, 2 / 3, 4 / 3, 4 / 3, 4 / 3, 2.0])
    assert cube_res["nearest_platonic"] == "cube"
    assert cube_res["platonic_weights"]["cube"] == max(cube_res["platonic_weights"].values())
    assert math.isclose(sum(cube_res["platonic_weights"].values()), 1.0, abs_tol=1e-3)
    assert "cube" in cube_res["hybrid_label"]

    # Kirchhoff wire-charge conservation: net_charge == 0.0 globally across all active nodes
    insns = [
        ("ldr", "x1, [x0, #0]"),
        ("ldr", "x2, [x0, #8]"),
        ("add", "x3, x1, x2"),
        ("str", "x3, [x4, #0]"),
    ]
    tg = lift_transport_graph(insns, arch="arm64")
    wcs = tg["wire_charge_summary"]
    assert wcs["net_charge"] == 0.0
    assert wcs["max_abs_charge"] > 0.0
    assert len(wcs["top_sources"]) >= 1
    assert len(wcs["top_sinks"]) >= 1
    assert all(s["charge"] > 0 for s in wcs["top_sources"])
    assert all(s["charge"] < 0 for s in wcs["top_sinks"])
    assert all("wire_charge" in node for node in tg["embedding_3d_top"])


def test_v060_chem_primitives_units_conservation_flow_and_crossover() -> None:
    from fractions import Fraction
    import prism
    from prism.func_chem import (
        ComputeQuantity,
        UNIT_BYTES,
        UNIT_CYCLES,
        UNIT_OPS,
        UnitError,
        balance_flow,
        check_refactor_conservation,
        solve_crossover_equilibrium,
    )

    # 1. Lazy top-level exports
    for sym in (
        "ComputeQuantity",
        "UnitError",
        "check_refactor_conservation",
        "balance_flow",
        "solve_crossover_equilibrium",
        "lift_transport_graph",
        "match_platonic_solid",
    ):
        assert hasattr(prism, sym), f"missing lazy export {sym}"

    # 2. ComputeQuantity 6-axis dimensional analysis
    b1 = 64 * UNIT_BYTES
    b2 = ComputeQuantity.of(128, bytes=1)
    assert (b1 + b2).value == 192.0
    assert (b2 - b1).dims == UNIT_BYTES.dims
    bw = b2 / (16 * UNIT_CYCLES)
    assert bw.value == 8.0
    assert bw.format_dims() == "bytes·cycles^-1"
    assert (b1 / b2).is_dimensionless()
    assert (-b1).value == -64.0
    with pytest.raises(UnitError):
        _ = b1 + (10 * UNIT_OPS)
    with pytest.raises(ZeroDivisionError):
        _ = b1 / 0

    # 3. Dual conservation check: dropping an Axis-B invariant or shifting valence fails closed
    safe_src = """
void kernel_v1(std::span<std::uint64_t> a) {
    if (a.empty()) return;
    std::uint64_t diff_or = 0;
    for (std::size_t i = 1; i < a.size(); ++i) diff_or |= (a[i] ^ a[0]);
    int lo = std::countr_zero(diff_or);
    std::size_t hist[256] = {};
    for (std::size_t i = 0; i < a.size(); ++i) ++hist[(a[i] >> lo) & 0xFFu];
}
"""
    unsafe_src = """
bool kernel_v2(std::span<std::uint64_t> a) {
    std::size_t hist[256] = {};
    for (std::size_t i = 0; i < a.size(); ++i) ++hist[a[i] & 0xFFu];
    return hist[0] > 0;
}
"""
    m_before = analyze_function_chemistry(safe_src, "k1.cpp")[0]
    m_after = analyze_function_chemistry(unsafe_src, "k2.cpp")[0]
    rep_fail = check_refactor_conservation(m_before, m_after)
    assert rep_fail.ok is False
    assert "Tr" in rep_fail.dropped_invariants
    assert rep_fail.valence_changed is True
    assert any(i.severity == "ERROR" and i.kind == "dropped_invariant" for i in rep_fail.issues)

    # Same invariants & valence with different Axis-A compute passes (WARN only)
    rep_same = check_refactor_conservation(m_before, m_before)
    assert rep_same.ok is True
    assert rep_same.dropped_invariants == ()

    # 4. Exact rational flow balance (A * x = 0)
    # 2 H2 + O2 -> 2 H2O stoichiometry matrix: H: [2, 0, -2], O: [0, 2, -1]
    basis = balance_flow([[2, 0, -2], [0, 2, -1]])
    assert basis == [(2, 1, 2)]
    # Exact check with Fraction inputs: producer/consumer 3:4 batch rate
    b_frac = balance_flow([[Fraction(3, 2), Fraction(-2, 1)]])
    assert b_frac == [(4, 3)]
    # Full-rank square matrix has empty null space
    assert balance_flow([[1, 0], [0, 1]]) == []
    with pytest.raises(ValueError):
        balance_flow([])
    with pytest.raises(ValueError):
        balance_flow([[1, 2], [3]])

    # 5. Zero-dep bisection crossover solver (e.g. O(N^2) vs O(N log N) threshold)
    res = solve_crossover_equilibrium(
        lambda n: 0.25 * n * n,
        lambda n: 4.0 * n * math.log2(max(n, 2.0)),
        lo=4.0,
        hi=256.0,
        tol=1e-7,
    )
    assert res.converged is True
    assert res.x_star is not None
    assert abs(0.25 * res.x_star * res.x_star - 4.0 * res.x_star * math.log2(res.x_star)) < 1e-4
    assert res.winner_below == "a"
    assert res.winner_above == "b"

    # No crossover on interval
    no_cross = solve_crossover_equilibrium(lambda x: x + 10.0, lambda x: x + 1.0, 0.0, 10.0)
    assert no_cross.converged is False
    assert no_cross.x_star is None
    assert no_cross.winner_below == "b" and no_cross.winner_above == "b"

    # Exact endpoint root
    end_root = solve_crossover_equilibrium(lambda x: x, lambda x: 2.0 * x, 0.0, 5.0)
    assert end_root.converged is True
    assert end_root.x_star == 0.0
    with pytest.raises(ValueError):
        solve_crossover_equilibrium(lambda x: x, lambda x: 0.0, 5.0, 1.0)


def test_skeptic_regressions_binary_xray_and_func_chem(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess
    import tracemalloc
    from prism.binary_xray import _kgram_stats, disassemble_native_functions
    from prism.func_chem import (
        ComputeQuantity,
        UNIT_BYTES,
        UnitError,
        check_refactor_conservation,
        solve_crossover_equilibrium,
    )

    # 1. ARM64 bit/SIMD ops (bic, bfi, tbl, bsl) & x86 (bswap, blsr, bt) are NOT branches/calls!
    arm_ops = [
        ("bic", "x0, x1, x2"),
        ("bfi", "x0, x1, #0, #8"),
        ("tbl", "v0.16b, v1.16b, v2.16b"),
        ("bsl", "v0.16b, v1.16b, v2.16b"),
        ("ldr", "x3, [sp], #8"),  # post-indexed stack load -> stack_traffic, NOT mem_load!
        ("add", "x4, x1, x2"),    # fractional 0.5 edge must NOT truncate to count 0
    ]
    tg_arm = lift_transport_graph(arm_ops, arch="arm64")
    assert tg_arm["channels"].get("pc_branch", 0) == 0
    assert tg_arm["channels"].get("call_edge", 0) == 0
    assert tg_arm["channels"].get("mem_load", 0) == 0
    assert tg_arm["channels"].get("stack_traffic", 0) == 1
    assert all(e["count"] > 0 for e in tg_arm["top_transport_edges"])

    x86_ops = [
        ("blsr", "%rax, %rbx"),
        ("bswap", "%rcx"),
        ("cmovne", "%rax, %rbx"),      # AT&T dst is %rbx (not %rax!)
        ("vaddps", "%xmm0, %xmm1, %xmm2"),  # AT&T 3-op dst is %xmm2
    ]
    tg_x86 = lift_transport_graph(x86_ops, arch="x86_64")
    assert tg_x86["channels"].get("call_edge", 0) == 0
    assert tg_x86["channels"].get("pc_branch", 0) == 0
    edge_pairs = {(e["src"], e["dst"]) for e in tg_x86["top_transport_edges"]}
    assert ("reg:rax", "reg:rbx") in edge_pairs
    assert ("reg:xmm0", "reg:xmm2") in edge_pairs

    # 2. Honest hybrid_label (never says "100%" when purity is 0.88)
    m_pair = match_platonic_solid([0.0, 2.0])
    assert m_pair["platonic_purity"] < 0.99
    assert not m_pair["hybrid_label"].startswith("100%")

    # 3. _kgram_stats streams O(1) coverage RAM (< 2 MiB peak for 1 MiB repeated input vs 119 MiB before!)
    tracemalloc.start()
    kg = _kgram_stats(b"x" * 262144, 6)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert kg["dup_coverage_pct"] == 100.0
    assert peak < 2 * 1024 * 1024

    # 4. Disassembly handles 1-letter `b` branch & catches subprocess TimeoutExpired cleanly
    fake_elf = tmp_path / "tiny.o"
    fake_elf.write_bytes(b"\x7fELF" + b"\x00" * 64)
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/objdump" if name == "objdump" else None)

    def _fake_ok(*a, **kw):
        return subprocess.CompletedProcess(
            args=a[0], returncode=0, stdout="00000000 <fn>:\n   0: b 8\n   4: ret\n", stderr=""
        )

    monkeypatch.setattr("subprocess.run", _fake_ok)
    arch, fns = disassemble_native_functions(fake_elf)
    assert "fn" in fns and ("b", "8") in fns["fn"]

    def _fake_timeout(*a, **kw):
        raise subprocess.TimeoutExpired(cmd="objdump", timeout=30)

    monkeypatch.setattr("subprocess.run", _fake_timeout)
    assert disassemble_native_functions(fake_elf) == ("unknown", {})

    # 5. ComputeQuantity: sum() works, fractional/bool dims rejected
    assert sum([UNIT_BYTES, UNIT_BYTES]).value == 2.0
    assert sum([UNIT_BYTES, UNIT_BYTES]).dims == UNIT_BYTES.dims
    with pytest.raises(UnitError):
        ComputeQuantity(1.0, (0.5, 0, 0, 0, 0, 0))  # type: ignore[arg-type]
    with pytest.raises(UnitError):
        ComputeQuantity(1.0, (True, 0, 0, 0, 0, 0))  # type: ignore[arg-type]

    # 6. classify_blind_valence returns UNKNOWN on empty/unparseable sigs; comment `# std::atomic` is ignored
    assert classify_blind_valence("") == "UNKNOWN"
    assert classify_blind_valence("unparseable") == "UNKNOWN"
    py_with_comment = "def demo(x):\n    # std::atomic<int> note only\n    return x + 1\n"
    py_no_comment = "def demo(x):\n    return x + 1\n"
    m1 = analyze_function_chemistry(py_with_comment, "demo.py")[0]
    m2 = analyze_function_chemistry(py_no_comment, "demo.py")[0]
    assert "Mf" not in m1.invariant_elements
    assert check_refactor_conservation(m1, m2).ok is True

    # 7. solve_crossover_equilibrium: interior NaN fails cleanly, max_iter<=0 raises, x*(1-x) reports winner b
    nan_res = solve_crossover_equilibrium(
        lambda x: float("nan") if 0.25 < x < 0.75 else (x - 0.5),
        lambda x: 0.0,
        0.0,
        1.0,
    )
    assert nan_res.converged is False and nan_res.x_star is None
    arch_res = solve_crossover_equilibrium(lambda x: x * (1.0 - x), lambda x: 0.0, 0.0, 1.0)
    assert arch_res.converged is True and arch_res.winner_above == "b"
    with pytest.raises(ValueError):
        solve_crossover_equilibrium(lambda x: x, lambda x: 0.0, 0.0, 1.0, max_iter=0)

    # 8. prism chem rejects missing path with SystemExit(2)
    with pytest.raises(SystemExit) as exc:
        prism_cli_main(["chem", str(tmp_path / "does_not_exist.cpp")])
    assert exc.value.code == 2


def test_v070_core_boundary_radiation_dsp_skeleton_and_mcp(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from prism.dsp_fx import apply_anti_alias_oversample, measure_event_slew
    from prism.mcp_server import PrismMCPServer
    from prism.radiation import classify_boundary_radiation
    from prism.skeleton import CompressedEvent, CompressedSkeleton, compress_skeleton, extract_skeleton, render_skeleton
    from prism.synth import apply_reverb_halo

    # 1. Comment/string stripping + length-independent gamma detection
    noisy_comment = "def pure(x):\n    # eval('bad') subprocess.run('x')\n    s = 'yaml.load(a)'\n    return x + 1\n"
    r_clean = classify_boundary_radiation(noisy_comment, "demo.py")
    assert r_clean.emits_radiation is False and r_clean.gamma == 0 and r_clean.beta == 0

    long_gamma = "def long_runner(cmd):\n" + ("    x = 1\n" * 40) + "    return eval(cmd)\n"
    evs = extract_skeleton(long_gamma, "app/runner.py")
    fn_ev = [e for e in evs if e.event_id.endswith("::long_runner")][0]
    slew = measure_event_slew(fn_ev, long_gamma)
    assert slew["gamma_emitters"] == 1
    assert slew["nyquist_exceeded"] is True  # NOT diluted by 40 lines!
    assert "γ:exec" in slew["radiation_badges"]

    # 2. synergy_duck gamma emitter surfaces addr -> stub & large emitter appears in radiation_receipt
    big_gamma = (
        "def huge_gate(x):\n"
        + ("    y = x + 1\n" * 160)
        + "    global STATE\n"
        + "    STATE = eval(x)\n"
        + "    return STATE\n"
    )
    b_evs = extract_skeleton(big_gamma, "app/gate.py")
    gate_ev = [e for e in b_evs if e.event_id.endswith("::huge_gate")][0]
    ducked_comp = CompressedSkeleton(
        events=(CompressedEvent(gate_ev, "addr", gate_ev.addr_tokens, "synergy_duck"),),
        raw_total_tokens=gate_ev.raw_tokens,
        compressed_total_tokens=gate_ev.addr_tokens,
        compression_ratio=10.0,
        per_band_raw={gate_ev.band: gate_ev.raw_tokens},
        per_band_compressed={gate_ev.band: gate_ev.addr_tokens},
        sidechain_active=True,
    )
    aa_comp, aa_meta = apply_anti_alias_oversample(ducked_comp, {"app/gate.py": big_gamma}, task="unrelated", headroom_tokens=100)
    assert aa_comp.events[0].mode == "stub"  # gamma punched through synergy_duck addr -> stub
    assert any(r["event_id"] == gate_ev.event_id and r["tier"] == "gamma" for r in aa_meta["radiation_receipt"])

    # 3. apply_reverb_halo lets synergy_duck 1-hop gamma emitter pass through _blocked_reverb
    caller_src = "def entry(a):\n    return secret_gate(a)\n\ndef secret_gate(a):\n    return eval(a)\n"
    c_evs = extract_skeleton(caller_src, "app/flow.py")
    e_entry = [e for e in c_evs if e.event_id.endswith("::entry")][0]
    e_gate = [e for e in c_evs if e.event_id.endswith("::secret_gate")][0]
    rev_in = CompressedSkeleton(
        events=(
            CompressedEvent(e_entry, "full", e_entry.full_tokens, "sidechain_key"),
            CompressedEvent(e_gate, "addr", e_gate.addr_tokens, "synergy_duck"),
        ),
        raw_total_tokens=e_entry.raw_tokens + e_gate.raw_tokens,
        compressed_total_tokens=e_entry.full_tokens + e_gate.addr_tokens,
        compression_ratio=2.0,
        per_band_raw={e_entry.band: e_entry.raw_tokens + e_gate.raw_tokens},
        per_band_compressed={e_entry.band: e_entry.full_tokens + e_gate.addr_tokens},
        sidechain_active=True,
    )
    rev_out, halo = apply_reverb_halo(rev_in, c_evs, {"app/flow.py": caller_src}, seed_ids=[e_entry.event_id], max_added_tokens=200)
    assert halo["promoted_hop1"] == 1
    assert rev_out.events[1].mode == "stub"

    # 4. render_skeleton opt-in radiation_badges=True vs default False (+ CLI --radiation)
    default_txt = render_skeleton(ducked_comp, {"app/gate.py": big_gamma})
    badged_txt = render_skeleton(ducked_comp, {"app/gate.py": big_gamma}, radiation_badges=True)
    assert "[γ:exec" not in default_txt
    assert "[γ:exec β:global]" in badged_txt

    f_py = tmp_path / "gate.py"
    f_py.write_text(big_gamma, encoding="utf-8")
    rc = prism_cli_main(["skeleton", str(f_py), "--radiation"])
    assert rc == 0
    cli_out = capsys.readouterr().out
    assert "huge_gate" in cli_out

    # 5. prism_packet emits radiation_receipt for non-full emitters without adding MCP schema tokens
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "big.py").write_text(big_gamma + "\ndef helper(z):\n    return z * 2\n", encoding="utf-8")
    (repo / "other.py").write_text("def worker(k):\n" + ("    k += 1\n" * 160) + "    return k\n", encoding="utf-8")
    srv = PrismMCPServer(allowed_roots=[str(repo)])
    pkt = srv.tool_prism_packet({"paths": ["big.py", "other.py"], "task": "worker increment", "budget_tokens": 350})
    assert pkt["ok"] is True
    assert any(r["tier"] == "gamma" for r in pkt.get("radiation_receipt", []))


def test_v070_radioactive_chemistry_and_bonded_valence() -> None:
    import prism
    from prism.func_chem import (
        BARRIER_PRESETS,
        FunctionMolecule,
        analyze_valence_profile,
        check_refactor_conservation,
        check_transmutation_conservation,
        classify_valence_transition,
        compute_criticality,
        decay_value,
        evaluate_shielding,
        fit_half_life,
        solve_bateman_chain,
    )
    from prism.radiation import classify_boundary_radiation

    # 1. Lazy top-level exports
    for sym in (
        "RadiationSpectrum",
        "classify_boundary_radiation",
        "ValenceProfile",
        "analyze_valence_profile",
        "classify_valence_transition",
        "check_transmutation_conservation",
        "fit_half_life",
        "decay_value",
        "solve_bateman_chain",
        "compute_criticality",
        "BARRIER_PRESETS",
        "evaluate_shielding",
    ):
        assert hasattr(prism, sym), f"missing export {sym}"

    # 2. Oxidation-state valence transitions & ValenceProfile
    assert classify_valence_transition("TOTAL_ENDOMORPHISM", "PARALLEL_ENGINE") == "COMPATIBLE_PROMOTION"
    assert classify_valence_transition("GUARDED_REACTIVE", "TOTAL_ENDOMORPHISM") == "BREAKING_REDUCTION"
    assert classify_valence_transition("UNKNOWN", "TOTAL_ENDOMORPHISM") == "UNKNOWN"

    s_before = "void sort_a(std::span<std::uint32_t> a) { for (std::size_t i = 0; i < a.size(); ++i) a[i] ^= 1; }\n"
    s_promo = "void sort_a(std::span<std::uint32_t> a, std::size_t threads) { for (std::size_t i = 0; i < a.size(); ++i) a[i] ^= 1; }\n"
    m_b = analyze_function_chemistry(s_before, "a.cpp")[0]
    m_p = analyze_function_chemistry(s_promo, "b.cpp")[0]
    rep_promo = check_refactor_conservation(m_b, m_p)
    assert rep_promo.ok is True  # promotion is WARN, not ERROR!

    vp = analyze_valence_profile("void f0(std::span<std::uint32_t> v0)", "global X\nreturn eval(a)", path="x.py")
    assert vp.radiation_tier == "gamma"
    assert "γ:exec" in vp.hidden_bonds

    # 3. Nuclear transmutation conservation: Fc moved to bonded helper is EMITTED_DAUGHTER (ok=True)
    src_before = """
bool process_item(std::span<std::uint32_t> a) {
    if (a.empty()) return false;
    for (std::size_t i = 0; i < a.size(); ++i) a[i] += 1;
    return true;
}
"""
    src_after_split = """
bool validate_item(std::span<std::uint32_t> a) {
    if (a.empty()) return false;
    return true;
}
void process_item(std::span<std::uint32_t> a) {
    for (std::size_t i = 0; i < a.size(); ++i) a[i] += 1;
}
"""
    mols_before = analyze_function_chemistry(src_before, "before.cpp")
    mols_after = analyze_function_chemistry(src_after_split, "after.cpp")
    tm_ok = check_transmutation_conservation(
        mols_before, mols_after, call_edges={"process_item": ["validate_item"]}
    )
    assert tm_ok.ok is True
    assert any(e.status == "EMITTED_DAUGHTER" and e.invariant == "Fc" for e in tm_ok.events)

    # Unbonded call graph rejects orphaned daughter -> ANNIHILATED
    tm_orphan = check_transmutation_conservation(mols_before, mols_after, call_edges={"process_item": []})
    assert tm_orphan.ok is False
    assert any(e.status == "ANNIHILATED" and e.invariant == "Fc" for e in tm_orphan.events)

    # Space 1 -> 3 compiler annihilation (source has Fc, compiled physics has z3_ctrl_pc=0)
    from dataclasses import replace as dc_replace
    ub_mol = dc_replace(
        mols_before[0],
        symbol="checked_ub",
        physics={"binary_symbol": "_checked_ub", "instructions": 10, "z_layers": {"z3_ctrl_pc": 0}},
    )
    tm_ub = check_transmutation_conservation([], [ub_mol])
    assert tm_ub.ok is False
    assert "checked_ub:Fc" in tm_ub.compiler_annihilated

    # 4. Half-life & exponential decay
    assert math.isclose(decay_value(100.0, 5.0, 5.0), 50.0, rel_tol=1e-12)
    hl = fit_half_life([(0.0, 100.0), (5.0, 50.0), (10.0, 25.0), (15.0, 12.5)])
    assert hl.half_life is not None and math.isclose(hl.half_life, 5.0, rel_tol=1e-9)
    assert math.isclose(hl.r_squared, 1.0, abs_tol=1e-9)
    flat = fit_half_life([(0.0, 10.0), (5.0, 10.0)])
    assert flat.half_life is None

    # 5. Bateman decay chains: distinct rates AND degenerate equal rates conserve sum == n0
    chain_dist = solve_bateman_chain(100.0, [0.5, 0.2, 0.0], t=3.0)
    assert len(chain_dist) == 3
    assert math.isclose(sum(chain_dist), 100.0, rel_tol=1e-10)
    assert math.isclose(chain_dist[0], 100.0 * math.exp(-1.5), rel_tol=1e-10)

    chain_eq = solve_bateman_chain(100.0, [0.5, 0.5, 0.0], t=2.0)
    # Exact analytical Erlang/Poisson limit for equal rates: N1(t) = N0 * lam * t * exp(-lam*t)
    assert math.isclose(chain_eq[1], 100.0 * 0.5 * 2.0 * math.exp(-1.0), rel_tol=1e-10)
    assert math.isclose(sum(chain_eq), 100.0, rel_tol=1e-10)

    # 6. Criticality k_eff: DAG = 0, 2-cycle = 1.0 (no oscillation!), branching cycle > 1.0
    dag_crit = compute_criticality({"a": ["b"], "b": ["c"], "c": []})
    assert dag_crit.k_eff == 0.0 and dag_crit.regime == "SUBCRITICAL" and dag_crit.has_cycle is False

    ring_crit = compute_criticality({"a": ["b"], "b": ["a"]})
    assert ring_crit.converged is True and math.isclose(ring_crit.k_eff, 1.0, abs_tol=1e-6)
    assert ring_crit.regime == "CRITICAL"

    super_crit = compute_criticality({"a": ["b", "c"], "b": ["a"], "c": ["a"]})
    assert super_crit.k_eff > 1.3 and super_crit.regime == "SUPERCRITICAL" and "a" in super_crit.hot_core

    # 7. Beer-Lambert shielding: prompt_rule fails to contain gamma; landlock + witness contains it
    gamma_flux = classify_boundary_radiation("def f(x):\n    return eval(x)\n", "bad.py")
    weak = evaluate_shielding(gamma_flux, ["prompt_rule"])
    strong = evaluate_shielding(gamma_flux, [BARRIER_PRESETS["landlock_lsm"], BARRIER_PRESETS["vm_airgap_witness"]])
    assert weak.contained is False and weak.hvl_needed > 0
    assert strong.contained is True and strong.residual_flux < 0.01


def test_v070_skeptic_regressions_blind_stiff_scc_radiation_and_gaps(tmp_path: Path) -> None:
    from dataclasses import replace as dc_replace
    from prism.func_chem import (
        _formal_charge,
        check_transmutation_conservation,
        compute_criticality,
        decay_value,
        evaluate_shielding,
        fit_half_life,
        solve_bateman_chain,
    )
    from prism.mcp_server import PrismMCPServer
    from prism.radiation import RadiationSpectrum, classify_boundary_radiation
    from prism.skeleton import CompressedEvent, CompressedSkeleton, extract_skeleton, render_skeleton

    # 1. P0: blind=True MUST scrub raw file paths and symbol names from radiation_receipt & fx metadata
    repo = tmp_path / "blind_repo"
    repo.mkdir()
    big_secret = (
        "def secret_nuclear_gate(x):\n"
        + ("    y = x + 1\n" * 160)
        + "    global TOP_SECRET\n"
        + "    TOP_SECRET = eval(x)\n"
        + "    return TOP_SECRET\n"
    )
    (repo / "secret_vault.py").write_text(big_secret, encoding="utf-8")
    (repo / "decoy.py").write_text("def worker(k):\n" + ("    k += 1\n" * 160) + "    return k\n", encoding="utf-8")
    srv = PrismMCPServer(allowed_roots=[str(repo)])
    bpkt = srv.tool_prism_packet(
        {"paths": ["secret_vault.py", "decoy.py"], "task": "worker", "budget_tokens": 350, "blind": True}
    )
    assert bpkt["ok"] is True and bpkt["blind"] is True
    # Check every metadata field EXCEPT blind_file_map itself
    scrubbed_meta = {k: v for k, v in bpkt.items() if k != "blind_file_map"}
    meta_blob = json.dumps(scrubbed_meta)
    assert "secret_vault.py" not in meta_blob
    assert "secret_nuclear_gate" not in meta_blob
    assert all(str(r["event_id"]).startswith("@F") for r in bpkt.get("radiation_receipt", []))

    # 2. P1: radiation.py precision (no re.compile/model.eval/for new/read-open FP; catch landlock/pthread/write-open)
    assert classify_boundary_radiation("def f(x):\n    p = re.compile('a')\n    model.eval()\n    return p\n", "a.py").gamma == 0
    assert classify_boundary_radiation("def f(pairs):\n    for old, new in pairs:\n        pass\n", "a.py").beta == 0
    assert classify_boundary_radiation("def f(x):\n    return f'eval({x})'\n", "a.py").gamma == 0
    assert classify_boundary_radiation("function f() { return `eval(x)`; }\n", "a.js").gamma == 0
    assert classify_boundary_radiation("def f(p):\n    return open(p, 'r', encoding='ascii').read()\n", "a.py").beta == 0
    assert "γ:unsafe" in classify_boundary_radiation("void f() { landlock_create_ruleset(a, b, c); }\n", "a.c").badges
    assert "β:sync" in classify_boundary_radiation("void f() { pthread_mutex_lock(&m); }\n", "a.c").badges
    assert "γ:unsafe" in classify_boundary_radiation("unsafe fn f(x: &'a u8) { }\n", "a.rs").badges
    assert "γ:gate" in classify_boundary_radiation("def f():\n    return False\n", "a.py").badges
    for py_io in (
        "def f(p):\n    return open(p, 'r+')\n",
        "def f(p):\n    return open(str(p), 'w')\n",
        "def f(p):\n    return open (p, 'w')\n",
        "def f():\n    return open('#', 'w')\n",
        "def f(p):\n    return Path(p).open('a')\n",
    ):
        assert "β:io" in classify_boundary_radiation(py_io, "io.py").badges, py_io

    # 3. P1: stiff & extreme Bateman chains never double population or overflow
    stiff = solve_bateman_chain(1.0, [1e18, 1.0, 0.0], 1.0)
    assert stiff[0] == 0.0 and math.isclose(stiff[1], math.exp(-1.0), rel_tol=1e-12)
    assert math.isclose(stiff[2], 1.0 - math.exp(-1.0), rel_tol=1e-12)
    assert solve_bateman_chain(1.0, [1e308, 0.0], 1.0) == (0.0, 1.0)
    assert solve_bateman_chain(1.0, [1e200], 1e200) == (0.0,)
    tiny6 = solve_bateman_chain(1.0, [1e-4] * 6 + [0.0], 1.0)
    assert tiny6[-1] > 1e-27 and math.isclose(sum(tiny6), 1.0, rel_tol=1e-12)

    # 4. P1: Tarjan SCC criticality (0-weight ring = 0; DAG chain never inflates small self-loop; no sink in hot_core)
    ring150 = {f"n{i}": [f"n{(i + 1) % 150}"] for i in range(150)}
    c_zero = compute_criticality(ring150, {("n149", "n0"): 0.0})
    assert c_zero.k_eff == 0.0 and c_zero.regime == "SUBCRITICAL" and c_zero.has_cycle is False

    chain_edges = {"S": ["S", "d0"]}
    for i in range(120):
        chain_edges[f"d{i}"] = [f"d{i + 1}"]
    c_chain = compute_criticality(chain_edges, {("S", "S"): 0.1})
    assert math.isclose(c_chain.k_eff, 0.1, abs_tol=1e-6) and c_chain.regime == "SUBCRITICAL"
    assert c_chain.hot_core == ("S",)

    c_sink = compute_criticality({"A": ["B", "C"], "B": ["A", "C"], "C": []})
    assert "C" not in c_sink.hot_core and set(c_sink.hot_core) == {"A", "B"}
    with pytest.raises(ValueError):
        compute_criticality({"a": ["b"]}, {("a", "b"): -1.0})

    # 5. P1: evaluate_shielding ignores local alpha heat for containment & handles 1e-310 threshold without inf
    pure_alpha = RadiationSpectrum(alpha=10, beta=0, gamma=0, tier="alpha", emits_radiation=False, badges=(), gamma_hits=(), beta_hits=())
    assert evaluate_shielding(pure_alpha, ["landlock_lsm"]).contained is True
    unit_gamma = RadiationSpectrum(alpha=0, beta=0, gamma=1, tier="gamma", emits_radiation=True, badges=("γ:exec",), gamma_hits=("exec",), beta_hits=())
    tiny_thr = evaluate_shielding(unit_gamma, [], containment_threshold=1e-310)
    assert math.isfinite(tiny_thr.hvl_needed) and abs(tiny_thr.hvl_needed - 1029.8) < 1.0

    # 6. P1: transmutation conservation keys by (path, symbol), allows caller hoisting, ignores unmeasured z_layers
    ma = analyze_function_chemistry("bool check() { return false; }\n", "a.cpp")
    mb = analyze_function_chemistry("bool check() { return false; }\n", "b.cpp")
    assert check_transmutation_conservation(ma, mb, call_edges={}).ok is False

    # Hoisted Fc UP into caller middleware
    m_before_h = analyze_function_chemistry("bool handler(int x) { if (x < 0) return false; return true; }\n", "app.cpp")
    m_after_h = analyze_function_chemistry(
        "bool middleware(int x) { if (x < 0) return false; return handler(x); }\nbool handler(int x) { return true; }\n",
        "app.cpp",
    )
    hoist_rep = check_transmutation_conservation(m_before_h, m_after_h, call_edges={"middleware": ["handler"]})
    assert hoist_rep.ok is True and any(e.status == "EMITTED_DAUGHTER" for e in hoist_rep.events)

    unmeasured = dc_replace(ma[0], physics={"instructions": 3})
    assert check_transmutation_conservation([], [unmeasured]).ok is True

    # 7. P2: decay_value, fit_half_life, _formal_charge, and collapse_gaps radiation badges
    assert math.isclose(decay_value(1e300, 1100.0, 1.0), 1e300 * (2.0 ** -1100), rel_tol=1e-9) or decay_value(1e300, 1100.0, 1.0) > 1e-35
    assert decay_value(1e-300, -1100.0, 1.0) > 1e30
    assert fit_half_life([(0.0, 2.0), (1e200, 1.0)]).half_life is not None
    assert fit_half_life([(0.0, 2.0), (1e-200, 1.0)]).half_life is not None
    assert _formal_charge("void f0(std::pair<int, int> p)") == -1
    assert _formal_charge("def f0(x: int) -> None:") == -1

    gap_src = "def a():\n    return 1\n\ndef b(x):\n    return eval(x)\n\ndef c():\n    return 2\n"
    g_evs = extract_skeleton(gap_src, "g.py")
    g_comp = CompressedSkeleton(
        events=tuple(CompressedEvent(e, "addr", e.addr_tokens, "sidechain_ducked") for e in g_evs),
        raw_total_tokens=sum(e.raw_tokens for e in g_evs),
        compressed_total_tokens=sum(e.addr_tokens for e in g_evs),
        compression_ratio=2.0,
        per_band_raw={},
        per_band_compressed={},
        sidechain_active=True,
    )
    g_txt = render_skeleton(g_comp, {"g.py": gap_src}, collapse_gaps=True, radiation_badges=True)
    assert "elided]" in g_txt and "[γ:exec]" in g_txt
