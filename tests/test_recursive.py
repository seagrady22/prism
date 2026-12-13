"""Unit tests for memoized recursive depth-2 12x12 Prism decomposition."""
from __future__ import annotations

from pathlib import Path

import pytest

from prism.mcp_server import PrismMCPServer
from prism.recursive import (
    analyze_additive_duality,
    analyze_batch_synergy,
    clear_recursive_cache,
    compute_file_12x12_matrix,
    hermitian_purity,
    recursive_prism,
)


def test_recursive_12x12_splits_fat_bins_stops_at_atomic_floor_and_memoizes() -> None:
    clear_recursive_cache()
    blocks: list[str] = []
    # Fat BND block (> 400 tok) where BND dominates every line while targeting 4 distinct poles (MAG, SEP, END, TRU)
    for i in range(20):
        blocks.append(f"rule_{i}: must never exceed threshold limit cap guard max_file_bytes={1000 + i} budget")
        blocks.append(f"rule_sep_{i}: must never refuse limit wall guard scope confine isolate path_{i}")
        blocks.append(f"rule_end_{i}: must never refuse limit wall guard policy delete shared_{i}")
        blocks.append(f"rule_tru_{i}: must never refuse limit wall guard contract verify test_guard_{i}")
    # Tiny ORD block (<= 400 tok) -> should stop at atomic_floor!
    blocks.append("timeline step order before after sequence date schedule")
    doc = "\n".join(blocks)

    r1 = recursive_prism(doc, max_depth=2)
    assert r1["memo_hit"] is False
    assert r1["max_depth"] == 2
    assert "BND" in r1["d2_split_bins"]
    assert r1["bins"]["BND"]["status"] == "split_12"
    bnd_subs = r1["bins"]["BND"]["sub_bins"]
    assert any(k in bnd_subs for k in ("BND.MAG", "BND.SEP", "BND.END", "BND.TRU"))
    assert "ORD" in r1["d2_atomic_bins"]
    assert r1["bins"]["ORD"]["status"] == "atomic_floor"

    # Second identical call hits content-addressed O(1) memo cache!
    r2 = recursive_prism(doc, max_depth=2)
    assert r2["memo_hit"] is True
    assert r2["content_sha"] == r1["content_sha"]
    assert r2["top_144_cells"] == r1["top_144_cells"]


def test_recursive_fixed_point_halts_crystallized_bin() -> None:
    clear_recursive_cache()
    # > 400 tok of pure ERR+MAG repetition -> concentrates >= 85% into ERR.MAG fixed point!
    lines = [
        f"error fail mismatch drift overflow anomaly unbalanced fault cost={i} total=200"
        for i in range(60)
    ]
    res = recursive_prism("\n".join(lines), max_depth=2, fixed_point_pct=85.0)
    assert "ERR" in res["d2_atomic_bins"]
    assert res["bins"]["ERR"]["status"].startswith("atomic_fixed_point(ERR.MAG=")


def test_mcp_prism_spectrum_depth_2_and_validation(tmp_path: Path) -> None:
    clear_recursive_cache()
    repo = tmp_path / "repo"
    repo.mkdir()
    src = "\n".join(
        [
            f"def check_limit_{i}(cost: float, budget: float) -> bool:\n"
            f"    assert cost <= budget, 'overflow error mismatch'\n"
            f"    return cost + {i} < budget\n"
            for i in range(40)
        ]
    )
    (repo / "guards.py").write_text(src, encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(repo)])
    d1 = srv.tool_prism_spectrum({"paths": ["guards.py"]})
    assert d1["ok"] is True and "recursive_12x12" not in d1["files"][0]

    d2_a = srv.tool_prism_spectrum({"paths": ["guards.py"], "depth": 2})
    assert d2_a["ok"] is True
    rec_a = d2_a["files"][0]["recursive_12x12"]
    assert rec_a["memo_hit"] is False
    assert rec_a["d2_active_cells"] >= 1

    d2_b = srv.tool_prism_spectrum({"paths": ["guards.py"], "depth": 2})
    assert d2_b["files"][0]["recursive_12x12"]["memo_hit"] is True

    with pytest.raises(ValueError, match="depth"):
        srv.tool_prism_spectrum({"paths": ["guards.py"], "depth": 3})


def test_stdlib_hermitian_jacobi_dipole_and_batch_synergy_auto_fuse_duck(tmp_path: Path) -> None:
    clear_recursive_cache()
    # 1. Exact rank-2 Hermitian dipole check (pure MAG->ORD -> 100.0% top3 & dipole purity, 70.7% chirality!)
    M_dipole = [[0.0] * 12 for _ in range(12)]
    M_dipole[9][8] = 1000.0  # MAG -> ORD
    pur = hermitian_purity(M_dipole)
    assert pur["top3_pct"] == 100.0
    assert pur["dipole_pct"] == 100.0
    assert abs(pur["chirality_pct"] - 70.7) <= 0.2
    assert pur["cells"] == 1

    # 2. Live prism_packet synergy test: anchor + orthogonal anti-synergy sibling auto-ducks!
    repo = tmp_path / "repo"
    repo.mkdir()
    # File A (anchor): pure BND <-> SEP + BND <-> TRU (confinement/contract wall)
    file_a = repo / "schema_wall.py"
    file_a.write_text(
        "\n\n".join(
            [
                f"def validate_wall_{i}(scope: str) -> bool:\n"
                f"    '''Must never refuse rule wall guard contract isolate confine deny split.'''\n"
                f"    return bool(scope) and {i} >= 0\n"
                for i in range(18)
            ]
        ),
        encoding="utf-8",
    )
    # File B (orthogonal): disjoint poles MAG <-> ORD + TRN <-> END (timeline math + teardown)
    file_b = repo / "timeline_math.py"
    file_b.write_text(
        "\n\n".join(
            [
                f"def compute_series_{i}(step: int, total: float) -> float:\n"
                f"    '''Time sequence schedule order date rate cost sum ratio budget.'''\n"
                f"    return (total + step * {i + 1}) * 0.5\n"
                for i in range(9)
            ]
            + [
                f"def drain_stream_{i}(item: int) -> None:\n"
                f"    '''Transform shift convert encode stop close drop remove kill teardown.'''\n"
                f"    return None\n"
                for i in range(9)
            ]
        ),
        encoding="utf-8",
    )

    srv = PrismMCPServer(allowed_roots=[str(repo)])
    pkt = srv.tool_prism_packet(
        {"paths": ["schema_wall.py", "timeline_math.py"], "task": "validate rule wall guard contract confine"}
    )
    assert pkt["ok"] is True
    assert "synergy" in pkt
    syn = pkt["synergy"]
    assert syn["anchor"] == "schema_wall.py"
    assert len(syn["ducked_orthogonal"]) == 1
    assert syn["ducked_orthogonal"][0]["file"] == "timeline_math.py"
    assert syn["ducked_orthogonal"][0]["delta_avg_pct"] < -5.0
    # Verify direct analyze_batch_synergy agrees on pure stdlib matrices
    direct = analyze_batch_synergy(
        {"a": file_a.read_text(encoding="utf-8"), "b": file_b.read_text(encoding="utf-8")},
        {},
        "a",
    )
    assert direct["anchor"] == "a"
    assert len(compute_file_12x12_matrix(file_a.read_text(encoding="utf-8"))) == 12


def test_additive_duality_closure_gaps_and_intra_file_extraction_seams(tmp_path: Path) -> None:
    clear_recursive_cache()
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)

    # Monolith mixing 4 pure BND/SEP guard funcs + 1 orthogonal MAG/ORD timeline func (>100 tok each)
    guard_pad = "    # must never refuse rule threshold wall guard contract isolate confine deny\n" * 6
    math_pad = "    # time date sequence order schedule step rate cost sum total debit credit\n" * 6
    mono = repo / "src" / "engine.py"
    mono.write_text(
        "\n\n".join(
            [
                f"def guard_rule_{i}(scope: str) -> bool:\n{guard_pad}    return bool(scope) and {i} >= 0\n"
                for i in range(4)
            ]
            + [
                f"def orthogonal_ledger_sum(step: int, total: float) -> float:\n{math_pad}    return total + step * 1.5\n"
            ]
        ),
        encoding="utf-8",
    )
    # Add a unit test file (UNIT) but NO TYPES or INTEGRATION -> expect open gaps!
    (repo / "tests" / "test_engine.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(repo)])
    spec = srv.tool_prism_spectrum({"paths": ["src/engine.py", "tests/test_engine.py"], "closure": True})
    assert spec["ok"] is True
    ad = spec["additive_duality"]
    gap_missing = {g["missing"] for g in ad["open_gaps"]}
    assert "TYPES" in gap_missing
    assert "INTEGRATION" in gap_missing
    assert "src/engine.py" in ad["extraction_seams"]
    top_seam = ad["extraction_seams"]["src/engine.py"]["top_seams"][0]
    assert "orthogonal_ledger_sum" in top_seam["event_id"]
    assert top_seam["file_purity_gain_pct"] > 0.0
    assert isinstance(analyze_additive_duality({}, {}), dict)
