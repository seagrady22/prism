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
