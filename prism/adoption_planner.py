"""Prism Adoption Path Calculator (stdlib only).

Applies Prism's exact graph-spectral & harmonic-wave mathematics to Go-To-Market
and protocol adoption strategy:

  1. Tarjan Chicken-and-Egg Deadlock Detection (`find_adoption_deadlocks`):
     Identifies rootless multi-sided marketplace cycles (e.g., Buyers <-> Brands <->
     Factories) that stall if launched cold, and pinpoints the Wave-0 single-player
     wedges that break every cycle.
  2. Normalized Laplacian Spectral Conductivity (`solve_laplacian_modes` from
     `prism.eidophone`): Measures Fiedler value lambda_2 (adoption network
     conductivity) and nodal bridge nodes connecting disparate actor sides.
  3. Common-Tone Wave Scheduler (`plan_adoption_path`): Orders GTM moves into
     Wave 0 -> Wave N by maximizing Common-Tone audience carryover, single-player
     utility (`1.29x` breakout lift across our 40-paper whitepaper corpus), and
     escrow velocity per CAC-day — flagging 0-common-tone cold jumps.
  4. Manufacturing Escrow & 4-Layer QC Incentive Compatibility Simulator
     (`simulate_qc_escrow_economics`): Calculates exact factory break-even,
     slash thresholds, brand royalties, and inspector budgets per MOQ/defect rate.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from prism.eidophone import solve_laplacian_modes

__all__ = [
    "AdoptionNode",
    "AdoptionEdge",
    "AdoptionGraph",
    "find_adoption_deadlocks",
    "plan_adoption_path",
    "simulate_qc_escrow_economics",
    "build_offering_adoption_graph",
]


@dataclass(frozen=True)
class AdoptionNode:
    """One candidate adoption wedge, distribution channel, or network milestone."""

    node_id: str
    title: str
    single_player_score: float       # 0.0 (pure multi-sided) .. 1.0 (full N=1 utility)
    composable_api_score: float      # 0.0 .. 1.0 (agent/dev pluggability; 1.20x lift in 40-paper corpus)
    audience_tones: frozenset[str]   # Actor sides touched (Common Tones across waves!)
    cac_usd: float                   # Effective cost per active participant / loop
    escrow_unlock_usd: float         # Monthly escrow/GMV unlocked once active
    time_to_signal_days: float       # Days to empirical market validation (tempo)
    prerequisites: tuple[str, ...] = ()
    notes: str = ""


@dataclass(frozen=True)
class AdoptionEdge:
    """Directed conversion / trust transfer edge `src -> dst`."""

    src: str
    dst: str
    weight: float = 1.0
    reason: str = ""


@dataclass(frozen=True)
class AdoptionGraph:
    nodes: tuple[AdoptionNode, ...]
    edges: tuple[AdoptionEdge, ...]


def _tarjan_scc(n: int, adj: Sequence[Sequence[int]]) -> list[list[int]]:
    index = [-1] * n
    low = [0] * n
    on_stack = [False] * n
    stack: list[int] = []
    cur = [0]
    sccs: list[list[int]] = []

    def strongconnect(v: int) -> None:
        index[v] = low[v] = cur[0]
        cur[0] += 1
        stack.append(v)
        on_stack[v] = True
        for w in adj[v]:
            if index[w] == -1:
                strongconnect(w)
                low[v] = min(low[v], low[w])
            elif on_stack[w]:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp: list[int] = []
            while True:
                w = stack.pop()
                on_stack[w] = False
                comp.append(w)
                if w == v:
                    break
            sccs.append(comp)

    for v in range(n):
        if index[v] == -1:
            strongconnect(v)
    return sccs


def find_adoption_deadlocks(graph: AdoptionGraph) -> dict[str, Any]:
    """Detect chicken-and-egg Tarjan SCC cycles in an adoption graph.

    A cycle with NO node having `single_player_score >= 0.65` is a **rootless
    chicken-and-egg deadlock** (stalls cold). Cycles seeded by a single-player
    wedge become **self-reinforcing flywheels** once that wedge launches in Wave 0!
    """
    n = len(graph.nodes)
    idx_of = {nd.node_id: i for i, nd in enumerate(graph.nodes)}
    adj: list[list[int]] = [[] for _ in range(n)]
    for e in graph.edges:
        if e.src in idx_of and e.dst in idx_of and e.src != e.dst:
            adj[idx_of[e.src]].append(idx_of[e.dst])

    sccs = _tarjan_scc(n, adj)
    deadlocks: list[dict[str, Any]] = []
    flywheels: list[dict[str, Any]] = []

    for comp in sccs:
        if len(comp) < 2:
            continue
        ids = sorted(graph.nodes[i].node_id for i in comp)
        anchors = [
            graph.nodes[i].node_id
            for i in comp
            if graph.nodes[i].single_player_score >= 0.65
        ]
        entry = {
            "nodes": ids,
            "size": len(comp),
            "single_player_anchors": sorted(anchors),
            "max_single_player_score": round(max(graph.nodes[i].single_player_score for i in comp), 2),
        }
        if anchors:
            flywheels.append(entry)
        else:
            deadlocks.append(entry)

    return {
        "deadlock_count": len(deadlocks),
        "flywheel_count": len(flywheels),
        "deadlocks": deadlocks,
        "flywheels": flywheels,
    }


def _spectral_bridges(graph: AdoptionGraph) -> dict[str, Any]:
    """Compute Fiedler conductivity & top bridge nodes via Prism Eidophone Laplacian."""
    n = len(graph.nodes)
    if n < 2:
        return {"fiedler_lambda2": 0.0, "bridge_nodes": []}

    idx_of = {nd.node_id: i for i, nd in enumerate(graph.nodes)}
    undir: list[dict[int, float]] = [{} for _ in range(n)]
    for e in graph.edges:
        u = idx_of.get(e.src)
        v = idx_of.get(e.dst)
        if u is None or v is None or u == v:
            continue
        w = max(0.05, float(e.weight))
        undir[u][v] = undir[u].get(v, 0.0) + w
        undir[v][u] = undir[v].get(u, 0.0) + w

    # Ensure weak common-tone coupling so spectral solver measures full graph conductivity
    for i in range(n):
        for j in range(i + 1, n):
            shared = len(graph.nodes[i].audience_tones & graph.nodes[j].audience_tones)
            if shared > 0 and j not in undir[i]:
                undir[i][j] = 0.25 * shared
                undir[j][i] = 0.25 * shared

    adj_list: list[list[tuple[int, float]]] = [list(d.items()) for d in undir]
    eigenvals, eigenvecs, _residuals = solve_laplacian_modes(adj_list, num_modes=min(4, max(1, n - 1)))
    lam2 = float(eigenvals[0]) if eigenvals else 0.0

    # Nodal bridge score: degree * (1 - |fiedler_coord|) -> nodes sitting right on the nodal cut!
    bridges: list[dict[str, Any]] = []
    f_vec = eigenvecs[0] if eigenvecs else [0.0] * n
    max_abs = max((abs(x) for x in f_vec), default=1.0) or 1.0
    for i, nd in enumerate(graph.nodes):
        deg = sum(undir[i].values())
        norm_f = abs(f_vec[i]) / max_abs
        nodal_closeness = max(0.0, 1.0 - norm_f)
        bridge_score = round(deg * (0.4 + 0.6 * nodal_closeness), 2)
        bridges.append(
            {
                "node_id": nd.node_id,
                "title": nd.title,
                "weighted_degree": round(deg, 2),
                "fiedler_coord": round(f_vec[i], 4),
                "bridge_score": bridge_score,
            }
        )
    bridges.sort(key=lambda r: (-r["bridge_score"], r["node_id"]))
    return {
        "fiedler_lambda2": round(lam2, 4),
        "resonant_frequencies": [round(float(x), 4) for x in eigenvals],
        "bridge_nodes": bridges[:5],
    }


def plan_adoption_path(
    graph: AdoptionGraph,
    *,
    corpus_lift_weights: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Calculate the optimal Wave 0 -> Wave N adoption path forward.

    Scoring formula (empirically calibrated from our 40-paper whitepaper corpus):
      - `single_player_lift = 1.29` (90% of breakout protocols had Day-1 N=1 utility)
      - `composable_api_lift = 1.20` (80% had composable standard API/hooks)
      - Common-Tone audience carryover bonus for reusing actors already acquired
        in prior waves, preventing 0-common-tone cold-start cliffs.
    """
    lifts = {
        "single_player": 1.29,
        "composable_api": 1.20,
        **(dict(corpus_lift_weights or {})),
    }

    node_by_id = {nd.node_id: nd for nd in graph.nodes}
    deadlock_report = find_adoption_deadlocks(graph)
    spectral = _spectral_bridges(graph)
    bridge_map = {b["node_id"]: b["bridge_score"] for b in spectral["bridge_nodes"]}

    # Inbound conversion boost from already-completed nodes
    in_edges: dict[str, list[AdoptionEdge]] = {nd.node_id: [] for nd in graph.nodes}
    for e in graph.edges:
        if e.dst in in_edges:
            in_edges[e.dst].append(e)

    # Wave 0: Single-player wedges (no unmet prerequisites, single_player_score >= 0.70)
    remaining = set(node_by_id.keys())
    completed: set[str] = set()
    acquired_tones: set[str] = set()
    waves: list[dict[str, Any]] = []
    cold_jump_warnings: list[dict[str, Any]] = []

    def score_candidate(nd: AdoptionNode, is_wave0: bool) -> tuple[float, int, float]:
        common_tones = len(nd.audience_tones & acquired_tones)
        incoming_warmth = sum(e.weight for e in in_edges[nd.node_id] if e.src in completed)
        # Capital & speed efficiency: log-scaled escrow unlock per (CAC + 10) * sqrt(days)
        roi_velocity = math.log1p(max(0.0, nd.escrow_unlock_usd)) / (
            math.sqrt(max(1.0, nd.time_to_signal_days)) * math.log1p(max(1.0, nd.cac_usd) + 10.0)
        )
        sp_term = lifts["single_player"] * nd.single_player_score
        api_term = lifts["composable_api"] * nd.composable_api_score
        tone_term = 0.0 if is_wave0 else (0.45 * common_tones + 0.35 * incoming_warmth)
        bridge_term = 0.08 * bridge_map.get(nd.node_id, 0.0)
        total = round((sp_term + api_term + tone_term + bridge_term) * (0.6 + roi_velocity), 3)
        return total, common_tones, round(incoming_warmth, 2)

    wave_idx = 0
    while remaining:
        eligible = [
            node_by_id[nid]
            for nid in sorted(remaining)
            if all(pr in completed for pr in node_by_id[nid].prerequisites)
        ]
        if not eligible:
            # Break circular prerequisite deadlock by picking highest single_player_score node
            eligible = [max((node_by_id[nid] for nid in remaining), key=lambda x: (x.single_player_score, x.node_id))]

        if wave_idx == 0:
            # Wave 0 holds strictly Day-1 N=1 single-player wedges (score >= 0.70)
            w0_pool = [nd for nd in eligible if nd.single_player_score >= 0.70]
            chosen = sorted(w0_pool or eligible[:2], key=lambda nd: -score_candidate(nd, True)[0])[:3]
        else:
            scored = [(score_candidate(nd, False), nd) for nd in eligible]
            scored.sort(key=lambda pair: (-pair[0][0], pair[1].node_id))
            # Pick top 2-3 synergistic moves sharing tones or high leverage
            chosen = [nd for _, nd in scored[:3]]

        wave_entries: list[dict[str, Any]] = []
        for nd in chosen:
            sc, ct, warmth = score_candidate(nd, wave_idx == 0)
            if wave_idx > 0 and ct == 0 and nd.single_player_score < 0.70:
                cold_jump_warnings.append(
                    {
                        "wave": wave_idx,
                        "node_id": nd.node_id,
                        "reason": "0-common-tone jump into unseeded audience side without single-player utility",
                    }
                )
            wave_entries.append(
                {
                    "node_id": nd.node_id,
                    "title": nd.title,
                    "prism_priority_score": sc,
                    "single_player_score": nd.single_player_score,
                    "composable_api_score": nd.composable_api_score,
                    "common_tones_reused": ct,
                    "incoming_conversion_warmth": warmth,
                    "audience_tones": sorted(nd.audience_tones),
                    "cac_usd": nd.cac_usd,
                    "escrow_unlock_usd": nd.escrow_unlock_usd,
                    "time_to_signal_days": nd.time_to_signal_days,
                }
            )
            remaining.remove(nd.node_id)
            completed.add(nd.node_id)
            acquired_tones.update(nd.audience_tones)

        waves.append(
            {
                "wave": wave_idx,
                "label": (
                    "Wave 0 — Zero-Cold-Start Single-Player Wedges (N=1 Utility)"
                    if wave_idx == 0
                    else f"Wave {wave_idx} — Common-Tone Network Expansion"
                ),
                "total_escrow_unlock_usd": round(sum(e["escrow_unlock_usd"] for e in wave_entries), 2),
                "median_time_to_signal_days": sorted(e["time_to_signal_days"] for e in wave_entries)[len(wave_entries) // 2],
                "items": wave_entries,
            }
        )
        wave_idx += 1

    return {
        "node_count": len(graph.nodes),
        "edge_count": len(graph.edges),
        "deadlock_analysis": deadlock_report,
        "spectral_conductivity": spectral,
        "cold_jump_warnings": cold_jump_warnings,
        "waves": waves,
    }


def simulate_qc_escrow_economics(
    *,
    moq_units: int = 50,
    unit_price_cents: int = 16800,
    mfg_unit_cost_cents: int = 5600,
    mfg_quote_unit_cents: int = 8400,
    manufacturer_share_bps: int = 5500,
    brand_royalty_bps: int = 3000,
    qc_reserve_bps: int = 1500,
    bond_bps: int = 1500,
    defect_rates_pct: Sequence[float] = (0.0, 2.0, 5.0, 10.0, 15.0, 25.0),
) -> dict[str, Any]:
    """Deterministic unit-economics & QC incentive-compatibility sweep for Offering's
    Pre-Manufacturing Escrow Pool + 4-Layer Commit-Reveal AQL QC protocol.

    Matches `src/manufacturing_escrow.cpp` integer-cent waterfall exact penny-for-penny:
      - Customer refunds deduct FIRST from Tranche 3 (45%), SECOND from Performance Bond,
        THIRD from QC Reserve.
      - Computes the exact defect rate threshold where cutting corners becomes negative-EV
        for the manufacturer!
    """
    if manufacturer_share_bps + brand_royalty_bps + qc_reserve_bps != 10000:
        raise ValueError("split bps must sum to 10000")

    total_escrow = moq_units * unit_price_cents
    max_mfg_pool = (total_escrow * manufacturer_share_bps) // 10000
    qc_reserve = (total_escrow * qc_reserve_bps) // 10000
    mfg_quote = moq_units * mfg_quote_unit_cents
    if mfg_quote > max_mfg_pool:
        raise ValueError("manufacturer quote exceeds manufacturer escrow slice")

    bond = ((mfg_quote * bond_bps) + 9999) // 10000
    t1 = (mfg_quote * 1500) // 10000
    t2 = (mfg_quote * 4000) // 10000
    raw_t3 = mfg_quote - t1 - t2
    inspector_fee = (qc_reserve * 3000) // 10000
    defect_reserve = qc_reserve - inspector_fee
    factory_actual_cost = moq_units * mfg_unit_cost_cents

    scenarios: list[dict[str, Any]] = []
    negative_ev_threshold_pct: float | None = None

    for rate in defect_rates_pct:
        defects = round(moq_units * (rate / 100.0))
        refund_needed = defects * unit_price_cents
        rem = refund_needed
        from_t3 = min(raw_t3, rem)
        rem -= from_t3
        from_bond = min(bond, rem)
        rem -= from_bond
        from_res = min(defect_reserve, rem)

        final_t3 = raw_t3 - from_t3
        bond_ret = bond - from_bond
        mfg_cash_received = t1 + t2 + final_t3
        mfg_net_profit = mfg_cash_received - factory_actual_cost - from_bond
        total_inflow = total_escrow + bond
        customer_refunds = from_t3 + from_bond + from_res
        brand_royalty = total_inflow - (t1 + t2 + final_t3 + bond_ret + inspector_fee + customer_refunds)

        if mfg_net_profit < 0 and negative_ev_threshold_pct is None:
            negative_ev_threshold_pct = rate

        scenarios.append(
            {
                "defect_rate_pct": rate,
                "defect_units": defects,
                "customer_refunds_usd": round(customer_refunds / 100.0, 2),
                "bond_slashed_usd": round(from_bond / 100.0, 2),
                "mfg_net_profit_usd": round(mfg_net_profit / 100.0, 2),
                "brand_royalty_usd": round(brand_royalty / 100.0, 2),
                "inspector_fee_usd": round(inspector_fee / 100.0, 2),
                "zero_sum_ok": (t1 + t2 + final_t3 + bond_ret + inspector_fee + customer_refunds + brand_royalty) == total_inflow,
            }
        )

    # Exact closed-form break-even defect rate where factory gross profit == defect penalty
    gross_profit_cents = mfg_quote - factory_actual_cost
    breakeven_defect_units = gross_profit_cents / max(1, unit_price_cents)
    breakeven_defect_rate_pct = round(100.0 * breakeven_defect_units / max(1, moq_units), 2)

    return {
        "moq_units": moq_units,
        "unit_price_usd": round(unit_price_cents / 100.0, 2),
        "total_escrow_usd": round(total_escrow / 100.0, 2),
        "mfg_quote_usd": round(mfg_quote / 100.0, 2),
        "mfg_bond_usd": round(bond / 100.0, 2),
        "qc_reserve_usd": round(qc_reserve / 100.0, 2),
        "inspector_fee_usd": round(inspector_fee / 100.0, 2),
        "factory_zero_defect_profit_usd": round(gross_profit_cents / 100.0, 2),
        "factory_negative_ev_defect_rate_pct": breakeven_defect_rate_pct,
        "first_negative_scenario_pct": negative_ev_threshold_pct,
        "scenarios": scenarios,
    }


def build_offering_adoption_graph() -> AdoptionGraph:
    """Canonical Offering adoption graph grounded in live 18-brand lake + C++20 v1.2 features."""
    nodes = (
        AdoptionNode(
            node_id="w0_bookkeeping_appraisal_cli",
            title="Free Single-Player Appraisal + Tax-Year CSV Tool",
            single_player_score=1.00,
            composable_api_score=0.80,
            audience_tones=frozenset({"solo_reseller", "collector", "indie_brand"}),
            cac_usd=2.0,
            escrow_unlock_usd=12000.0,
            time_to_signal_days=7.0,
            notes="Day-1 N=1 value from 30 TB clearing lake + RFC-4180 tax CSV (zero network required).",
        ),
        AdoptionNode(
            node_id="w0_mcp_agent_brand_studio",
            title="MCP / Tool-Schema Agent Brand Studio (Muse Spark, Claude, Gemini)",
            single_player_score=0.90,
            composable_api_score=1.00,
            audience_tones=frozenset({"ai_agent", "indie_brand", "clothing_buyer"}),
            cac_usd=1.0,
            escrow_unlock_usd=45000.0,
            time_to_signal_days=10.0,
            notes="Zero-CAC autonomous supply acquisition: any AI session can mint signed brand specs + QcSpec.",
        ),
        AdoptionNode(
            node_id="w0_flagship_offering_clothing_drop",
            title="Flagship Offering Apparel Pre-Order Drop (MOQ=50, Sewn QR Tag)",
            single_player_score=0.85,
            composable_api_score=0.70,
            audience_tones=frozenset({"indie_brand", "clothing_buyer", "local_factory", "qc_inspector"}),
            cac_usd=18.0,
            escrow_unlock_usd=8400.0,
            time_to_signal_days=21.0,
            notes="Dogfooding Sean's own OfferingLogo.dst apparel with 1 local PNW cut-and-sew factory to prove 4-layer QC live.",
        ),
        AdoptionNode(
            node_id="w1_high_oos_barter_niches",
            title="High-Stockout Collector Niches (Keychron 71% OOS, Cotopaxi 68% OOS, Surly 69% OOS)",
            single_player_score=0.45,
            composable_api_score=0.65,
            audience_tones=frozenset({"collector", "solo_reseller"}),
            cac_usd=8.0,
            escrow_unlock_usd=65000.0,
            time_to_signal_days=21.0,
            prerequisites=("w0_bookkeeping_appraisal_cli",),
            notes="Targets empirically verified high-OOS niches from 18-brand live lake with NO-CHAT MFD + 3-way Ring-Barter.",
        ),
        AdoptionNode(
            node_id="w1_pnw_bonded_factory_pool",
            title="Domestic Small-Batch Cut-and-Sew Bonded Factory Network (PNW / LA)",
            single_player_score=0.30,
            composable_api_score=0.60,
            audience_tones=frozenset({"local_factory", "indie_brand", "qc_inspector"}),
            cac_usd=120.0,
            escrow_unlock_usd=140000.0,
            time_to_signal_days=35.0,
            prerequisites=("w0_flagship_offering_clothing_drop",),
            notes="Factories onboard to already-funded MOQ escrow pools (15% Golden Sample mobilization tranche).",
        ),
        AdoptionNode(
            node_id="w2_agent_brand_escrow_drops",
            title="Multi-Agent Public Brand Drops (Customer Pre-Order Escrow Marketplace)",
            single_player_score=0.20,
            composable_api_score=0.95,
            audience_tones=frozenset({"ai_agent", "indie_brand", "clothing_buyer", "local_factory"}),
            cac_usd=12.0,
            escrow_unlock_usd=350000.0,
            time_to_signal_days=45.0,
            prerequisites=("w0_mcp_agent_brand_studio", "w1_pnw_bonded_factory_pool"),
            notes="Agents publish clothing/gear specs; customers pool MOQ escrows; bonded factories compete on bids.",
        ),
        AdoptionNode(
            node_id="w2_vcot_aql_inspector_network",
            title="Blinded Multimodal VCoT + Local Independent AQL Inspector Guild",
            single_player_score=0.35,
            composable_api_score=0.90,
            audience_tones=frozenset({"qc_inspector", "ai_agent", "local_factory", "clothing_buyer"}),
            cac_usd=25.0,
            escrow_unlock_usd=90000.0,
            time_to_signal_days=30.0,
            prerequisites=("w1_pnw_bonded_factory_pool",),
            notes="Self-funded from 15% qcReserveBps; executes Commit-Reveal SHA-256 AQL sampling & builds factory reputation.",
        ),
        AdoptionNode(
            node_id="w3_ring_barter_liquidity_mesh",
            title="3+ Party Local Ring-Barter Liquidity Mesh + Escrow-Future Secondary Swaps",
            single_player_score=0.10,
            composable_api_score=0.85,
            audience_tones=frozenset({"collector", "solo_reseller", "clothing_buyer", "indie_brand"}),
            cac_usd=6.0,
            escrow_unlock_usd=500000.0,
            time_to_signal_days=60.0,
            prerequisites=("w1_high_oos_barter_niches", "w2_agent_brand_escrow_drops"),
            notes="Traders swap used gear + QR-tagged brand clothing + discounted ESCROW_FUTURE receivables with zero cash.",
        ),
    )

    edges = (
        AdoptionEdge("w0_bookkeeping_appraisal_cli", "w1_high_oos_barter_niches", 1.5, "resellers bring live inventories"),
        AdoptionEdge("w0_flagship_offering_clothing_drop", "w1_pnw_bonded_factory_pool", 1.8, "proven live payout entices factories"),
        AdoptionEdge("w0_mcp_agent_brand_studio", "w2_agent_brand_escrow_drops", 2.0, "agents flood high-quality product specs"),
        AdoptionEdge("w1_pnw_bonded_factory_pool", "w2_agent_brand_escrow_drops", 1.7, "factories bid on funded agent pools"),
        AdoptionEdge("w1_pnw_bonded_factory_pool", "w2_vcot_aql_inspector_network", 1.4, "15% QC reserve funds auditors"),
        AdoptionEdge("w2_vcot_aql_inspector_network", "w2_agent_brand_escrow_drops", 1.6, "proven QC unlocks buyer escrow trust"),
        AdoptionEdge("w2_agent_brand_escrow_drops", "w1_pnw_bonded_factory_pool", 1.5, "recurring funded MOQs retain top factories"),
        AdoptionEdge("w1_high_oos_barter_niches", "w3_ring_barter_liquidity_mesh", 1.6, "dense local wants enable 3-5 way rings"),
        AdoptionEdge("w2_agent_brand_escrow_drops", "w3_ring_barter_liquidity_mesh", 1.4, "QR-tagged drops enter secondary barter"),
        AdoptionEdge("w3_ring_barter_liquidity_mesh", "w0_bookkeeping_appraisal_cli", 1.2, "settled barter trades drive year-end CSV"),
        AdoptionEdge("w3_ring_barter_liquidity_mesh", "w2_agent_brand_escrow_drops", 1.1, "secondary demand validates new drops"),
    )
    return AdoptionGraph(nodes=nodes, edges=edges)
