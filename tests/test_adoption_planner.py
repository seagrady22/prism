"""Tests for Prism's Adoption Path Calculator (`prism.adoption_planner`)."""
from __future__ import annotations

from prism.adoption_planner import (
    AdoptionEdge,
    AdoptionGraph,
    AdoptionNode,
    build_offering_adoption_graph,
    find_adoption_deadlocks,
    plan_adoption_path,
    simulate_qc_escrow_economics,
)


def test_detects_rootless_chicken_and_egg_deadlock_vs_seeded_flywheel() -> None:
    deadlocked = AdoptionGraph(
        nodes=(
            AdoptionNode("buyers", "Buyers", 0.0, 0.2, frozenset({"buyer"}), 20, 10000, 30),
            AdoptionNode("brands", "Brands", 0.1, 0.2, frozenset({"brand"}), 50, 10000, 30),
            AdoptionNode("factories", "Factories", 0.0, 0.2, frozenset({"factory"}), 100, 10000, 30),
        ),
        edges=(
            AdoptionEdge("buyers", "brands"),
            AdoptionEdge("brands", "factories"),
            AdoptionEdge("factories", "buyers"),
        ),
    )
    rep = find_adoption_deadlocks(deadlocked)
    assert rep["deadlock_count"] == 1
    assert rep["flywheel_count"] == 0

    # Adding one single-player wedge (score >= 0.65) turns the deadlock into a flywheel!
    seeded = AdoptionGraph(
        nodes=(
            AdoptionNode("buyers", "Buyers", 0.0, 0.2, frozenset({"buyer"}), 20, 10000, 30),
            AdoptionNode("brands", "Brands (N=1 Tool)", 0.9, 0.9, frozenset({"brand"}), 5, 10000, 7),
            AdoptionNode("factories", "Factories", 0.0, 0.2, frozenset({"factory"}), 100, 10000, 30),
        ),
        edges=deadlocked.edges,
    )
    rep2 = find_adoption_deadlocks(seeded)
    assert rep2["deadlock_count"] == 0
    assert rep2["flywheel_count"] == 1
    assert rep2["flywheels"][0]["single_player_anchors"] == ["brands"]


def test_offering_adoption_path_has_zero_cold_jumps_and_zero_rootless_deadlocks() -> None:
    g = build_offering_adoption_graph()
    plan = plan_adoption_path(g)
    assert plan["deadlock_analysis"]["deadlock_count"] == 0
    assert plan["deadlock_analysis"]["flywheel_count"] >= 1
    assert plan["cold_jump_warnings"] == []
    assert plan["spectral_conductivity"]["fiedler_lambda2"] > 0.0
    assert len(plan["waves"]) >= 3
    # Wave 0 must contain exclusively high single-player utility wedges
    for item in plan["waves"][0]["items"]:
        assert item["single_player_score"] >= 0.70


def test_qc_escrow_economics_is_zero_sum_and_proves_negative_ev_defect_threshold() -> None:
    econ = simulate_qc_escrow_economics(moq_units=50, unit_price_cents=16800, mfg_unit_cost_cents=5600, mfg_quote_unit_cents=8400)
    assert econ["total_escrow_usd"] == 8400.0
    assert econ["factory_zero_defect_profit_usd"] == 1400.0
    assert 10.0 <= econ["factory_negative_ev_defect_rate_pct"] <= 20.0
    assert all(s["zero_sum_ok"] for s in econ["scenarios"])
    assert econ["scenarios"][0]["mfg_net_profit_usd"] > 0
    assert econ["scenarios"][-1]["mfg_net_profit_usd"] < 0
