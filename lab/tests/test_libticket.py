"""Unit, invariant/property, and Prism roadmap fixture tests for lab.libticket."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import random
import pytest

from lab.libticket import (
    ExecutionRef,
    Fault,
    FaultTier,
    MAX_ROUNDS,
    ProblemClass,
    ReadVerdict,
    Ready,
    Refusal,
    Ticket,
    TicketCharter,
    TicketGraph,
    TicketStatus,
    WaitsOnDep,
    WaitsOnDeploy,
    WaitsOnGate,
    WaitsOnOwner,
    add_ticket,
    affected_subgraph,
    approve,
    claim,
    drop,
    from_json,
    land,
    park_on_gate,
    park_on_owner,
    ready_queue,
    recharter,
    record_build,
    record_read,
    refine,
    reject,
    resolve_wait,
    set_execution,
    to_json,
)


def _charter(tag: str = "core") -> TicketCharter:
    return TicketCharter(
        domain=f"bounded domain for {tag}",
        finite_oracle=f"pytest verifies {tag} transitions",
        out_of_scope=f"no CLI or prose parser for {tag}",
    )


def _ticket(
    tid: str,
    *,
    priority: int = 1,
    problem_class: ProblemClass = ProblemClass.BOUNDED_BUILD,
    deps: tuple[str, ...] = (),
    wait=Ready(),
    status: TicketStatus = TicketStatus.OPEN,
    charter: TicketCharter | None = None,
    owner_resolved: bool = False,
) -> Ticket:
    return Ticket(
        id=tid,
        title=f"Ticket {tid}",
        priority=priority,
        problem_class=problem_class,
        charter=charter or _charter(tid),
        deps=deps,
        wait=wait,
        status=status,
        owner_resolved=owner_resolved,
    )


def _ok(res: TicketGraph | Refusal) -> TicketGraph:
    assert isinstance(res, TicketGraph), f"expected TicketGraph, got {res!r}"
    return res


def _refused(res: TicketGraph | Refusal, prefix: str = "") -> Refusal:
    assert isinstance(res, Refusal), f"expected Refusal, got {res!r}"
    if prefix:
        assert res.reason.startswith(prefix), f"expected prefix {prefix!r}, got {res.reason!r}"
    return res


# ---------------------------------------------------------------------------
# 1. Closed Algebraic Types, Charter Validation & Immutability
# ---------------------------------------------------------------------------


def test_closed_algebraic_types_and_charter_validation():
    assert {c.value for c in ProblemClass} == {
        "CLOSED",
        "UNDECIDABLE_BOUNDED",
        "POLICY_UNRULED",
        "BOUNDED_BUILD",
    }
    assert {s.value for s in TicketStatus} == {"OPEN", "CLAIMED", "PARKED", "LANDED", "DROPPED"}
    assert {f.value for f in FaultTier} == {"P0_BLOCKER", "P1_OUT_OF_SCOPE", "P2_PROSE"}
    assert {v.value for v in ReadVerdict} == {"HOLDS", "MAY_LAND", "FAULT"}

    # Empty, whitespace, and unbounded sentinel placeholders are rejected
    for bad in ("", "   ", "TBD", "todo", "unbounded", "ANY", "anything", "*", "...", "N/A", "none"):
        with pytest.raises(ValueError):
            TicketCharter(domain=bad, finite_oracle="pytest", out_of_scope="no cli")
        with pytest.raises(ValueError):
            TicketCharter(domain="dag", finite_oracle=bad, out_of_scope="no cli")
        with pytest.raises(ValueError):
            TicketCharter(domain="dag", finite_oracle="pytest", out_of_scope=bad)

    for wait_cls in (WaitsOnDep, WaitsOnDeploy, WaitsOnOwner):
        with pytest.raises(ValueError):
            wait_cls("")
        with pytest.raises(ValueError):
            wait_cls("   ")

    with pytest.raises(ValueError):
        Fault(FaultTier.P0_BLOCKER, "  ")
    with pytest.raises(ValueError):
        Fault("P0_BLOCKER", "raw string tier rejected")  # type: ignore[arg-type]


def test_immutability_and_ticket_construction_invariants():
    t = _ticket("T-1")
    with pytest.raises(FrozenInstanceError):
        t.status = TicketStatus.CLAIMED  # type: ignore[misc]

    g = _ok(add_ticket(TicketGraph(), t))
    with pytest.raises(TypeError):
        g.tickets["T-1"] = t  # type: ignore[index]

    # bool must not sneak in as int priority/reads/builds
    with pytest.raises(ValueError):
        _ticket("T-bool", priority=True)  # type: ignore[arg-type]
    # duplicate deps rejected
    with pytest.raises(ValueError):
        _ticket("T-dup", deps=("A", "A"))
    # P0 blocker cannot coexist with approved verdict or LANDED status
    p0 = (Fault(FaultTier.P0_BLOCKER, "crash"),)
    with pytest.raises(ValueError):
        Ticket(
            id="T-bad",
            title="Bad",
            priority=1,
            problem_class=ProblemClass.CLOSED,
            charter=_charter(),
            verdict=ReadVerdict.MAY_LAND,
            blockers=p0,
        )
    # POLICY_UNRULED cannot be constructed already CLAIMED without owner_resolved=True
    with pytest.raises(ValueError):
        _ticket("T-pol", problem_class=ProblemClass.POLICY_UNRULED, status=TicketStatus.CLAIMED)


# ---------------------------------------------------------------------------
# 2. Core Transitions, Refusals, Cycle Rejection, Priority Queue & Subgraph
# ---------------------------------------------------------------------------


def test_happy_path_and_multi_round_p0_recovery():
    g0 = _ok(add_ticket(TicketGraph(), _ticket("T-1")))
    g1 = _ok(claim(g0, "T-1"))
    assert g0.tickets["T-1"].status is TicketStatus.OPEN  # original graph untouched
    assert g1.tickets["T-1"].status is TicketStatus.CLAIMED

    # Cannot land before read
    _refused(land(g1, "T-1"), "UNVERIFIED:")

    # Round 1 build + P0 fault blocks landing, while P1/P2 record as notes
    g2 = _ok(record_build(g1, "T-1"))
    assert g2.tickets["T-1"].builds == 1
    p0 = Fault(FaultTier.P0_BLOCKER, "cycle check missed 3-node loop")
    p1 = Fault(FaultTier.P1_OUT_OF_SCOPE, "add CLI flag")
    p2 = Fault(FaultTier.P2_PROSE, "tighten docstring")
    g3 = _ok(record_read(g2, "T-1", ReadVerdict.FAULT, (p0, p1, p2)))
    assert g3.tickets["T-1"].verdict is ReadVerdict.FAULT
    assert g3.tickets["T-1"].blockers == (p0,)
    assert g3.tickets["T-1"].notes == (p1, p2)
    _refused(land(g3, "T-1"), "BLOCKED_BY_FAULTS:")

    # Round 2 build clears stale blockers & verdict, keeps notes; Read 2 approves -> land!
    g4 = _ok(record_build(g3, "T-1"))
    assert g4.tickets["T-1"].builds == 2
    assert g4.tickets["T-1"].blockers == ()
    assert g4.tickets["T-1"].verdict is None
    assert g4.tickets["T-1"].notes == (p1, p2)

    g5 = _ok(record_read(g4, "T-1", ReadVerdict.HOLDS))
    assert g5.tickets["T-1"].reads == 2
    assert g5.tickets["T-1"].verdict is ReadVerdict.HOLDS
    g6 = _ok(land(g5, "T-1"))
    assert g6.tickets["T-1"].status is TicketStatus.LANDED


def test_illegal_transitions_and_unknown_ticket_refusals():
    g = TicketGraph()
    for res in (
        claim(g, "MISSING"),
        record_build(g, "MISSING"),
        record_read(g, "MISSING", ReadVerdict.HOLDS),
        land(g, "MISSING"),
        park_on_owner(g, "MISSING", "call-1"),
        resolve_wait(g, "MISSING"),
        drop(g, "MISSING"),
        recharter(g, "MISSING", _charter("new")),
    ):
        _refused(res, "UNKNOWN_TICKET:")

    g = _ok(add_ticket(g, _ticket("T-1")))
    _refused(add_ticket(g, _ticket("T-1")), "DUPLICATE_ID:")
    _refused(record_build(g, "T-1"), "ILLEGAL_TRANSITION:")
    _refused(record_read(g, "T-1", ReadVerdict.HOLDS), "ILLEGAL_TRANSITION:")
    _refused(land(g, "T-1"), "ILLEGAL_TRANSITION:")
    _refused(resolve_wait(g, "T-1"), "NO_ACTIVE_WAIT:")

    # Claimed -> cannot re-claim; P0 cannot accompany HOLDS/MAY_LAND
    g_c = _ok(claim(g, "T-1"))
    _refused(claim(g_c, "T-1"), "ILLEGAL_TRANSITION:")
    _refused(
        record_read(g_c, "T-1", ReadVerdict.HOLDS, (Fault(FaultTier.P0_BLOCKER, "bad"),)),
        "INVALID_VERDICT:",
    )
    _refused(
        record_read(g_c, "T-1", ReadVerdict.MAY_LAND, (Fault(FaultTier.P0_BLOCKER, "bad"),)),
        "INVALID_VERDICT:",
    )
    _refused(park_on_owner(g_c, "T-1", "   "), "INVALID_WAIT:")

    # Landed & Dropped are terminal
    g_l = _ok(land(_ok(record_read(g_c, "T-1", ReadVerdict.HOLDS)), "T-1"))
    for res in (
        claim(g_l, "T-1"),
        record_build(g_l, "T-1"),
        record_read(g_l, "T-1", ReadVerdict.HOLDS),
        land(g_l, "T-1"),
        park_on_owner(g_l, "T-1", "call-9"),
        resolve_wait(g_l, "T-1"),
        drop(g_l, "T-1"),
        recharter(g_l, "T-1", _charter("v2")),
    ):
        _refused(res, "ILLEGAL_TRANSITION:")

    g_d = _ok(drop(g, "T-1"))
    assert g_d.tickets["T-1"].status is TicketStatus.DROPPED
    _refused(drop(g_d, "T-1"), "ILLEGAL_TRANSITION:")
    _refused(claim(g_d, "T-1"), "ILLEGAL_TRANSITION:")
    _refused(park_on_owner(g_d, "T-1", "call-2"), "ILLEGAL_TRANSITION:")


def test_wait_state_transitions_dep_deploy_owner():
    g = TicketGraph()
    g = _ok(add_ticket(g, _ticket("A")))
    g = _ok(add_ticket(g, _ticket("B", wait=WaitsOnDep("A"))))
    g = _ok(add_ticket(g, _ticket("C", wait=WaitsOnDeploy("v1.2.0"))))
    g = _ok(add_ticket(g, _ticket("D", wait=WaitsOnOwner("call-42"))))

    # None of B, C, D can be claimed while waiting
    for tid in ("B", "C", "D"):
        _refused(claim(g, tid), "WAIT_BLOCKED:")

    # WaitsOnDep refuses resolution until dep A is LANDED
    _refused(resolve_wait(g, "B"), "WAIT_UNMET:")
    g = _ok(land(_ok(record_read(_ok(claim(g, "A")), "A", ReadVerdict.HOLDS)), "A"))
    g = _ok(resolve_wait(g, "B"))
    assert g.tickets["B"].wait == Ready()
    assert _ok(claim(g, "B")).tickets["B"].status is TicketStatus.CLAIMED

    # WaitsOnDeploy resolves cleanly to Ready
    g = _ok(resolve_wait(g, "C"))
    assert g.tickets["C"].wait == Ready()
    assert _ok(claim(g, "C")).tickets["C"].status is TicketStatus.CLAIMED

    # park_on_owner parks CLAIMED ticket -> resolves back to OPEN + owner_resolved=True
    g_c = _ok(claim(g, "C"))
    g_p = _ok(park_on_owner(g_c, "C", "call-99"))
    assert g_p.tickets["C"].status is TicketStatus.PARKED
    assert g_p.tickets["C"].wait == WaitsOnOwner("call-99")
    _refused(claim(g_p, "C"), "ILLEGAL_TRANSITION:")
    g_u = _ok(resolve_wait(g_p, "C"))
    assert g_u.tickets["C"].status is TicketStatus.OPEN
    assert g_u.tickets["C"].wait == Ready()
    assert g_u.tickets["C"].owner_resolved is True


def test_cycle_rejection_on_add_ticket():
    # 1-node self-loop
    _refused(add_ticket(TicketGraph(), _ticket("A", deps=("A",))), "CYCLE:")
    _refused(add_ticket(TicketGraph(), _ticket("A", wait=WaitsOnDep("A"))), "CYCLE:")

    # 2-node cycle (forward ref B -> A, then A -> B)
    g2 = _ok(add_ticket(TicketGraph(), _ticket("B", deps=("A",))))
    _refused(add_ticket(g2, _ticket("A", deps=("B",))), "CYCLE:")

    # 3-node cycle A -> B -> C -> A
    g3 = _ok(add_ticket(TicketGraph(), _ticket("A", deps=("C",))))
    g3 = _ok(add_ticket(g3, _ticket("B", deps=("A",))))
    _refused(add_ticket(g3, _ticket("C", deps=("B",))), "CYCLE:")

    # Cycle via WaitsOnDep
    gw = _ok(add_ticket(TicketGraph(), _ticket("X", wait=WaitsOnDep("Y"))))
    _refused(add_ticket(gw, _ticket("Y", deps=("X",))), "CYCLE:")


def test_rhd_tripwire_on_third_build_or_read_and_recharter_reset():
    g = _ok(claim(_ok(add_ticket(TicketGraph(), _ticket("R-1"))), "R-1"))
    p0 = (Fault(FaultTier.P0_BLOCKER, "oracle mismatch"),)

    # 2 builds + 2 reads succeed; 3rd build AND 3rd read both trip RHD_TRIPWIRE
    for _ in range(MAX_ROUNDS):
        g = _ok(record_build(g, "R-1"))
        g = _ok(record_read(g, "R-1", ReadVerdict.FAULT, p0))

    _refused(record_build(g, "R-1"), "RHD_TRIPWIRE:")
    _refused(record_read(g, "R-1", ReadVerdict.HOLDS), "RHD_TRIPWIRE:")

    # Re-charter refuses identical charter, resets counters on distinct charter
    _refused(recharter(g, "R-1", g.tickets["R-1"].charter), "UNCHANGED_CHARTER:")
    h_before = g.tickets["R-1"].content_hash()
    g_rc = _ok(recharter(g, "R-1", _charter("R-1-narrowed-v2")))
    t_rc = g_rc.tickets["R-1"]
    assert t_rc.reads == 0 and t_rc.builds == 0 and t_rc.verdict is None and t_rc.blockers == ()
    assert t_rc.content_hash() != h_before

    # Fresh round succeeds and lands
    g_done = _ok(land(_ok(record_read(_ok(record_build(g_rc, "R-1")), "R-1", ReadVerdict.HOLDS)), "R-1"))
    assert g_done.tickets["R-1"].status is TicketStatus.LANDED


def test_deterministic_topological_ready_queue():
    g = TicketGraph()
    for t in (
        _ticket("T-b", priority=2),
        _ticket("T-a", priority=2),
        _ticket("T-hi", priority=1),
        _ticket("T-dep", priority=0, deps=("T-hi",)),
        _ticket("T-wait", priority=0, wait=WaitsOnDeploy("rel-1")),
        _ticket("T-pol", priority=0, problem_class=ProblemClass.POLICY_UNRULED),
        _ticket("T-fwd", priority=0, deps=("NOT-YET-ADDED",)),
    ):
        g = _ok(add_ticket(g, t))

    assert [t.id for t in ready_queue(g)] == ["T-hi", "T-a", "T-b"]

    # Landing T-hi unlocks priority-0 T-dep at the head of the queue
    g = _ok(land(_ok(record_read(_ok(claim(g, "T-hi")), "T-hi", ReadVerdict.HOLDS)), "T-hi"))
    assert [t.id for t in ready_queue(g)] == ["T-dep", "T-a", "T-b"]


def test_content_hash_invariance_on_untouched_nodes():
    g = TicketGraph()
    for t in (_ticket("A"), _ticket("B"), _ticket("C", deps=("A",))):
        g = _ok(add_ticket(g, t))

    h_b = g.tickets["B"].content_hash()
    h_c = g.tickets["C"].content_hash()
    h_a0 = g.tickets["A"].content_hash()

    g1 = _ok(claim(g, "A"))
    g2 = _ok(record_build(g1, "A"))
    g3 = _ok(record_read(g2, "A", ReadVerdict.MAY_LAND, (Fault(FaultTier.P2_PROSE, "nit"),)))
    g4 = _ok(land(g3, "A"))

    # A's hash changes at every step, while untouched B and C never change
    hashes_a = [h_a0, g1.tickets["A"].content_hash(), g2.tickets["A"].content_hash(), g3.tickets["A"].content_hash(), g4.tickets["A"].content_hash()]
    assert len(set(hashes_a)) == 5
    for step in (g1, g2, g3, g4):
        assert step.tickets["B"].content_hash() == h_b
        assert step.tickets["C"].content_hash() == h_c


def test_affected_subgraph_recall_accuracy():
    # Diamond + tail + WaitsOnDep + disconnected island
    #   A -> B, A -> C, B -> D, C -> D, D -> E; F waits on B; Z independent
    g = TicketGraph()
    for t in (
        _ticket("A"),
        _ticket("B", deps=("A",)),
        _ticket("C", deps=("A",)),
        _ticket("D", deps=("B", "C")),
        _ticket("E", deps=("D",)),
        _ticket("F", wait=WaitsOnDep("B")),
        _ticket("Z"),
    ):
        g = _ok(add_ticket(g, t))

    assert affected_subgraph(g, "A") == frozenset({"B", "C", "D", "E", "F"})
    assert affected_subgraph(g, "B") == frozenset({"D", "E", "F"})
    assert affected_subgraph(g, "C") == frozenset({"D", "E"})
    assert affected_subgraph(g, "D") == frozenset({"E"})
    assert affected_subgraph(g, "E") == frozenset()
    assert affected_subgraph(g, "Z") == frozenset()
    assert affected_subgraph(g, "UNKNOWN") == frozenset()


# ---------------------------------------------------------------------------
# 3. Property / Invariant Tests (a) through (e)
# ---------------------------------------------------------------------------


def test_invariant_a_p1_p2_only_findings_always_land():
    rng = random.Random(20261210)
    non_p0_tiers = (FaultTier.P1_OUT_OF_SCOPE, FaultTier.P2_PROSE)

    for trial in range(60):
        verdict = rng.choice(tuple(ReadVerdict))
        k = rng.randint(1, 5)
        findings = tuple(Fault(rng.choice(non_p0_tiers), f"note-{trial}-{i}") for i in range(k))

        g = _ok(add_ticket(TicketGraph(), _ticket(f"P-{trial}")))
        g = _ok(claim(g, f"P-{trial}"))
        g = _ok(record_build(g, f"P-{trial}"))
        g = _ok(record_read(g, f"P-{trial}", verdict, findings))

        t = g.tickets[f"P-{trial}"]
        assert t.blockers == ()
        assert t.notes == findings
        assert t.verdict in (ReadVerdict.HOLDS, ReadVerdict.MAY_LAND)
        landed = _ok(land(g, f"P-{trial}"))
        assert landed.tickets[f"P-{trial}"].status is TicketStatus.LANDED


def test_invariant_b_may_land_and_holds_always_refuse_round_n_plus_1():
    for pre_builds in (0, 1, 2):
        for approved_path in (
            (ReadVerdict.MAY_LAND, ()),
            (ReadVerdict.MAY_LAND, (Fault(FaultTier.P1_OUT_OF_SCOPE, "later"),)),
            (ReadVerdict.FAULT, (Fault(FaultTier.P2_PROSE, "prose nit only"),)),
            (ReadVerdict.HOLDS, ()),
        ):
            verdict, faults = approved_path
            g = _ok(claim(_ok(add_ticket(TicketGraph(), _ticket("M-1"))), "M-1"))
            for _ in range(pre_builds):
                g = _ok(record_build(g, "M-1"))
            g = _ok(record_read(g, "M-1", verdict, faults))
            snap = g.tickets["M-1"].content_hash()

            _refused(record_build(g, "M-1"), "APPROVED_STOP:")
            assert g.tickets["M-1"].content_hash() == snap


def test_invariant_c_policy_unruled_never_claimed_without_owner_resolution():
    # Every non-owner wait state (including Ready, resolved WaitsOnDep, resolved WaitsOnDeploy)
    # must STILL refuse claim for POLICY_UNRULED until WaitsOnOwner is resolved.
    base = _ok(land(_ok(record_read(_ok(claim(_ok(add_ticket(TicketGraph(), _ticket("DEP"))), "DEP")), "DEP", ReadVerdict.HOLDS)), "DEP"))

    for tid, wait in (
        ("POL-ready", Ready()),
        ("POL-dep", WaitsOnDep("DEP")),
        ("POL-deploy", WaitsOnDeploy("v2")),
        ("POL-owner", WaitsOnOwner("call-1")),
    ):
        g = _ok(add_ticket(base, _ticket(tid, problem_class=ProblemClass.POLICY_UNRULED, wait=wait)))
        assert all(t.id != tid for t in ready_queue(g))
        _refused(claim(g, tid), "POLICY_UNRULED:")

        if isinstance(wait, (WaitsOnDep, WaitsOnDeploy)):
            g = _ok(resolve_wait(g, tid))
            # Wait is Ready, yet owner has STILL not resolved -> claim MUST still refuse!
            assert g.tickets[tid].wait == Ready()
            assert all(t.id != tid for t in ready_queue(g))
            _refused(claim(g, tid), "POLICY_UNRULED:")

        # Parking on owner + resolving unlocks claim
        if isinstance(g.tickets[tid].wait, Ready):
            g = _ok(park_on_owner(g, tid, f"call-for-{tid}"))
            _refused(claim(g, tid), "ILLEGAL_TRANSITION:")
        g = _ok(resolve_wait(g, tid))
        assert tid in {t.id for t in ready_queue(g)}
        g_claimed = _ok(claim(g, tid))
        assert g_claimed.tickets[tid].status is TicketStatus.CLAIMED

        # Re-parking on a new owner call re-locks it until resolved again
        g_reparked = _ok(park_on_owner(g_claimed, tid, "call-followup"))
        assert g_reparked.tickets[tid].owner_resolved is False
        _refused(claim(g_reparked, tid), "ILLEGAL_TRANSITION:")


def test_invariant_d_ready_queue_never_returns_unlanded_dep_across_random_dags():
    rng = random.Random(314159)
    for seed_idx in range(100):
        n = rng.randint(4, 14)
        ids = [f"N-{seed_idx}-{i:02d}" for i in range(n)]
        g = TicketGraph()

        # Build random acyclic graph (edges only point to earlier indices -> guaranteed DAG)
        for i, tid in enumerate(ids):
            cand_deps = ids[:i]
            deps = tuple(rng.sample(cand_deps, k=rng.randint(0, min(3, len(cand_deps)))))
            pclass = rng.choice(tuple(ProblemClass))
            wait_roll = rng.random()
            if pclass is ProblemClass.POLICY_UNRULED and wait_roll < 0.7:
                wait = WaitsOnOwner(f"call-{i}")
            elif wait_roll < 0.15 and deps:
                wait = WaitsOnDep(deps[0])
            elif wait_roll < 0.25:
                wait = WaitsOnDeploy(f"tag-{i}")
            else:
                wait = Ready()
            t = _ticket(tid, priority=rng.randint(-2, 5), problem_class=pclass, deps=deps, wait=wait)
            g = _ok(add_ticket(g, t))

        # Walk random legal transitions and assert ready_queue invariants at every step
        for _ in range(n * 2):
            rq = ready_queue(g)
            rq_ids = {t.id for t in rq}
            assert [t.id for t in rq] == [t.id for t in sorted(rq, key=lambda x: (x.priority, x.id))]
            for t in rq:
                assert t.status is TicketStatus.OPEN
                assert isinstance(t.wait, Ready)
                assert t.problem_class is not ProblemClass.POLICY_UNRULED or t.owner_resolved
                for dep_id in t.deps:
                    assert dep_id in g.tickets
                    assert g.tickets[dep_id].status is TicketStatus.LANDED
                    assert dep_id not in rq_ids  # strict topological frontier

            # Advance state randomly: resolve a wait, or claim+read+land a ready ticket, or drop one
            waiting = [t.id for t in g.tickets.values() if not isinstance(t.wait, Ready) and t.status in (TicketStatus.OPEN, TicketStatus.PARKED)]
            if waiting and rng.random() < 0.4:
                res = resolve_wait(g, rng.choice(waiting))
                if isinstance(res, TicketGraph):
                    g = res
            elif rq:
                pick = rq[0].id
                if rng.random() < 0.15:
                    g = _ok(drop(g, pick))
                else:
                    g = _ok(land(_ok(record_read(_ok(record_build(_ok(claim(g, pick)), pick)), pick, ReadVerdict.HOLDS)), pick))
            else:
                break


def test_invariant_e_json_round_trip_preserves_exact_content_hash():
    rng = random.Random(271828)
    for trial in range(60):
        g = TicketGraph()
        n = rng.randint(3, 10)
        ids = [f"J-{trial}-{i}" for i in range(n)]
        for i, tid in enumerate(ids):
            deps = tuple(rng.sample(ids[:i], k=rng.randint(0, min(2, i))))
            pclass = rng.choice(tuple(ProblemClass))
            owner_res = pclass is ProblemClass.POLICY_UNRULED and rng.random() < 0.5
            wait = rng.choice((Ready(), WaitsOnDeploy(f"v{i}"), WaitsOnOwner(f"c{i}"), WaitsOnDep(deps[0]) if deps else Ready()))
            status = TicketStatus.OPEN
            reads = rng.randint(0, 2)
            builds = rng.randint(0, 2)
            verdict = rng.choice((None, ReadVerdict.HOLDS, ReadVerdict.MAY_LAND, ReadVerdict.FAULT))
            blockers = (Fault(FaultTier.P0_BLOCKER, f"p0-{i}"),) if verdict is ReadVerdict.FAULT else ()
            notes = tuple(Fault(rng.choice((FaultTier.P1_OUT_OF_SCOPE, FaultTier.P2_PROSE)), f"n-{i}-{k}") for k in range(rng.randint(0, 3)))
            t = Ticket(
                id=tid,
                title=f"Node {tid}",
                priority=rng.randint(-5, 10),
                problem_class=pclass,
                charter=_charter(tid),
                deps=deps,
                wait=wait,
                status=status,
                reads=reads,
                builds=builds,
                verdict=verdict,
                owner_resolved=owner_res,
                blockers=blockers,
                notes=notes,
            )
            g = _ok(add_ticket(g, t))

        serialized = to_json(g)
        restored = from_json(serialized)

        assert restored == g
        assert to_json(restored) == serialized
        assert {k: v.content_hash() for k, v in restored.tickets.items()} == {
            k: v.content_hash() for k, v in g.tickets.items()
        }

    # Malformed / tampered JSON fails loudly
    for bad_json in (
        '{"schema_version": 99, "tickets": []}',
        '{"schema_version": 1, "tickets": [{"id": "A", "deps": "not-a-list"}]}',
        '{"schema_version": 1, "tickets": [{"id": "A", "title": "A", "priority": 1, "problem_class": "CLOSED", "charter": {"domain": "d", "finite_oracle": "o", "out_of_scope": "s"}, "deps": ["A"], "wait": {"kind": "Ready"}, "status": "OPEN", "reads": 0, "builds": 0, "verdict": null, "owner_resolved": false, "blockers": [], "notes": []}]}',
    ):
        with pytest.raises(ValueError):
            from_json(bad_json)


# ---------------------------------------------------------------------------
# 4. Real Fixture Test: Prism docs/ROADMAP.md (PRISM-001 through PRISM-004)
# ---------------------------------------------------------------------------


def test_prism_roadmap_fixture_ready_queue_and_affected_subgraph():
    roadmap_path = Path(__file__).resolve().parents[2] / "docs" / "ROADMAP.md"
    roadmap_text = roadmap_path.read_text(encoding="utf-8")
    for expected_id in ("PRISM-001", "PRISM-002", "PRISM-003", "PRISM-004"):
        assert expected_id in roadmap_text

    # Encode PRISM-001..PRISM-004 faithfully from docs/ROADMAP.md
    prism_tickets = (
        Ticket(
            id="PRISM-001",
            title="2-Pane Split Screen & Live ASCII Monitoring UI",
            priority=1,  # High
            problem_class=ProblemClass.BOUNDED_BUILD,
            charter=TicketCharter(
                domain="prism/hub.py and stdlib ANSI/ASCII prism/monitor.py 2-pane layout",
                finite_oracle="python3 -m prism.hub monitor --once aligns at 80x24 & 120x36 in tests/test_monitor.py",
                out_of_scope="external TUI dependencies or 4-pane grid",
            ),
            deps=(),
            wait=Ready(),
            status=TicketStatus.OPEN,
        ),
        Ticket(
            id="PRISM-002",
            title="Rust Node Broker (prism-hub-rs): archived",
            priority=2,
            problem_class=ProblemClass.CLOSED,
            charter=TicketCharter(
                domain="archived hub-rs crate on archive/hub-rs",
                finite_oracle="passes tests/test_hub_security.py before revival",
                out_of_scope="restoring hub-rs onto main without static binary or PTY need",
            ),
            deps=(),
            wait=Ready(),
            status=TicketStatus.DROPPED,
        ),
        Ticket(
            id="PRISM-003",
            title="Bi-Directional Visual Cueing (POST /cue Reverse-Prism Protocol)",
            priority=1,  # High; bridges PRISM-001 Monitor into prism.hub
            problem_class=ProblemClass.BOUNDED_BUILD,
            charter=TicketCharter(
                domain="POST /cue typed VisualCue and SSE /events telemetry across prism/hub.py and lab/envelope.py",
                finite_oracle="contract tests verify phase-coherent spawn_node and flux-spike hydrate cues",
                out_of_scope="prose translation layer or external shader runtime",
            ),
            deps=("PRISM-001",),
            wait=Ready(),
            status=TicketStatus.OPEN,
        ),
        Ticket(
            id="PRISM-004",
            title="Adaptive Tempo & Anti-Rush Governor",
            priority=2,  # Medium
            problem_class=ProblemClass.UNDECIDABLE_BOUNDED,
            charter=TicketCharter(
                domain="3-state tempo readout (pocket/rushing/dragging) in lab/knobs.py and prism/hub.py",
                finite_oracle="deterministic tempo readout plus replay benchmark over recorded knobs.jsonl sessions",
                out_of_scope="modifying prism/ core skeleton compression",
            ),
            deps=(),
            wait=Ready(),
            status=TicketStatus.OPEN,
        ),
    )

    g = TicketGraph()
    for t in prism_tickets:
        g = _ok(add_ticket(g, t))

    # Ready queue: PRISM-001 (High) before PRISM-004 (Medium); PRISM-002 DROPPED, PRISM-003 waits on PRISM-001
    assert [t.id for t in ready_queue(g)] == ["PRISM-001", "PRISM-004"]

    # Affected subgraph: changing PRISM-001 recalls PRISM-003; others have no dependents
    assert affected_subgraph(g, "PRISM-001") == frozenset({"PRISM-003"})
    assert affected_subgraph(g, "PRISM-002") == frozenset()
    assert affected_subgraph(g, "PRISM-003") == frozenset()
    assert affected_subgraph(g, "PRISM-004") == frozenset()

    # PRISM-003 cannot be claimed before PRISM-001 lands
    _refused(claim(g, "PRISM-003"), "UNLANDED_DEP:")

    # Land PRISM-001 -> untouched hashes hold, and PRISM-003 jumps ahead of PRISM-004 in ready_queue
    h_002 = g.tickets["PRISM-002"].content_hash()
    h_003 = g.tickets["PRISM-003"].content_hash()
    h_004 = g.tickets["PRISM-004"].content_hash()

    g = _ok(claim(g, "PRISM-001"))
    g = _ok(record_build(g, "PRISM-001"))
    g = _ok(record_read(g, "PRISM-001", ReadVerdict.MAY_LAND, (Fault(FaultTier.P2_PROSE, "polish help text"),)))
    g = _ok(land(g, "PRISM-001"))

    assert g.tickets["PRISM-002"].content_hash() == h_002
    assert g.tickets["PRISM-003"].content_hash() == h_003
    assert g.tickets["PRISM-004"].content_hash() == h_004
    assert [t.id for t in ready_queue(g)] == ["PRISM-003", "PRISM-004"]

    # Full JSON round-trip preserves every node's content_hash
    reloaded = from_json(to_json(g))
    assert {k: v.content_hash() for k, v in reloaded.tickets.items()} == {
        k: v.content_hash() for k, v in g.tickets.items()
    }


# ---------------------------------------------------------------------------
# 5. Standing Order (2026-12-08): Universal Owner Approval, Gate Waits & ExecutionRef
# ---------------------------------------------------------------------------


def _exec_ref(tag: str = "1", sha: str = "8dbf3b0") -> ExecutionRef:
    return ExecutionRef(
        agent=f"worker-{tag}",
        branch=f"feat/t-{tag}",
        worktree=f"/tmp/wt-{tag}",
        head_sha=sha,
    )


def test_universal_owner_approval_enforced_across_all_problem_classes():
    # Non-bool require_owner_approval rejected
    with pytest.raises(ValueError):
        TicketGraph(require_owner_approval=1)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        TicketGraph(
            {"BAD": _ticket("BAD", status=TicketStatus.CLAIMED)},
            require_owner_approval=True,
        )
    with pytest.raises(ValueError):
        TicketGraph(
            {"BAD": _ticket("BAD", status=TicketStatus.LANDED)},
            require_owner_approval=True,
        )

    g = TicketGraph(require_owner_approval=True)
    _refused(add_ticket(g, _ticket("BAD-C", status=TicketStatus.CLAIMED)), "OWNER_APPROVAL_REQUIRED:")
    _refused(add_ticket(g, _ticket("BAD-L", status=TicketStatus.LANDED)), "OWNER_APPROVAL_REQUIRED:")
    # DROPPED without approval is permitted
    g = _ok(add_ticket(g, _ticket("DROP-0", status=TicketStatus.DROPPED)))

    class_ids: list[str] = []
    for idx, pclass in enumerate(ProblemClass):
        tid = f"CLS-{idx}-{pclass.value}"
        class_ids.append(tid)
        g = _ok(add_ticket(g, _ticket(tid, priority=idx, problem_class=pclass)))

    g = _ok(add_ticket(g, _ticket("OWN-WAIT", priority=10, wait=WaitsOnOwner("call-1"))))
    g = _ok(add_ticket(g, _ticket("DEP-WAIT", priority=11, wait=WaitsOnDeploy("v2.0"))))

    # Nothing is ready before explicit owner approval
    assert ready_queue(g) == ()
    for tid in class_ids:
        _refused(claim(g, tid), "OWNER_APPROVAL_REQUIRED:")

    # Resolving WaitsOnOwner alone sets owner_resolved=True, NOT owner_approved=True
    g_res = _ok(resolve_wait(g, "OWN-WAIT"))
    assert g_res.tickets["OWN-WAIT"].owner_resolved is True
    assert g_res.tickets["OWN-WAIT"].owner_approved is False
    assert ready_queue(g_res) == ()
    _refused(claim(g_res, "OWN-WAIT"), "OWNER_APPROVAL_REQUIRED:")

    # Approving a WaitsOnDeploy ticket approves owner flags but preserves the deploy wait
    g = _ok(approve(g, "DEP-WAIT"))
    assert g.tickets["DEP-WAIT"].owner_approved is True
    assert g.tickets["DEP-WAIT"].owner_resolved is True
    assert g.tickets["DEP-WAIT"].wait == WaitsOnDeploy("v2.0")
    _refused(claim(g, "DEP-WAIT"), "WAIT_BLOCKED:")
    g = _ok(resolve_wait(g, "DEP-WAIT"))
    assert [t.id for t in ready_queue(g)] == ["DEP-WAIT"]

    # Approving a PARKED + WaitsOnOwner ticket unparks to OPEN + Ready()
    g = _ok(park_on_owner(g, "DEP-WAIT", "call-recheck"))
    assert g.tickets["DEP-WAIT"].status is TicketStatus.PARKED
    g = _ok(approve(g, "DEP-WAIT"))
    assert g.tickets["DEP-WAIT"].status is TicketStatus.OPEN
    assert g.tickets["DEP-WAIT"].wait == Ready()
    assert g.tickets["DEP-WAIT"].owner_approved is True
    assert g.tickets["DEP-WAIT"].owner_resolved is True

    # Approving OWN-WAIT resolves WaitsOnOwner -> Ready() and unlocks claim
    g = _ok(approve(g, "OWN-WAIT"))
    assert g.tickets["OWN-WAIT"].wait == Ready()
    assert g.tickets["OWN-WAIT"].owner_approved is True

    # Approve, claim, build, read, and land EVERY ProblemClass cleanly while preserving graph policy
    for tid in class_ids:
        g = _ok(approve(g, tid))
        assert g.require_owner_approval is True
        assert tid in {t.id for t in ready_queue(g)}
        g = _ok(claim(g, tid))
        g = _ok(record_build(g, tid))
        g = _ok(record_read(g, tid, ReadVerdict.HOLDS))
        g = _ok(land(g, tid))
        assert g.tickets[tid].status is TicketStatus.LANDED
        assert g.require_owner_approval is True

    # Unknown and terminal approvals are refused
    _refused(approve(g, "MISSING"), "UNKNOWN_TICKET:")
    _refused(approve(g, class_ids[0]), "ILLEGAL_TRANSITION:")
    _refused(approve(g, "DROP-0"), "ILLEGAL_TRANSITION:")


def test_reject_and_refine_transitions_and_guards():
    g = TicketGraph(require_owner_approval=True)
    g = _ok(add_ticket(g, _ticket("R-OPEN")))
    g = _ok(add_ticket(g, _ticket("R-CLAIMED")))
    g = _ok(add_ticket(g, _ticket("R-REFINE")))
    g = _ok(add_ticket(g, _ticket("R-UNTOUCHED")))
    h_untouched = g.tickets["R-UNTOUCHED"].content_hash()

    # Reject guards: unknown, blank/whitespace/non-str reason
    _refused(reject(g, "MISSING", "nope"), "UNKNOWN_TICKET:")
    for bad_reason in ("", "   ", None, 123):
        _refused(reject(g, "R-OPEN", bad_reason), "INVALID_REASON:")  # type: ignore[arg-type]

    # Reject OPEN -> DROPPED with P1_OUT_OF_SCOPE note
    g = _ok(reject(g, "R-OPEN", "  duplicate of another train  "))
    t_open = g.tickets["R-OPEN"]
    assert t_open.status is TicketStatus.DROPPED
    assert t_open.owner_approved is False
    assert len(t_open.notes) == 1
    assert t_open.notes[0].tier is FaultTier.P1_OUT_OF_SCOPE
    assert "duplicate of another train" in t_open.notes[0].detail
    _refused(reject(g, "R-OPEN", "again"), "ILLEGAL_TRANSITION:")

    # Approve + claim R-CLAIMED, accumulate a P2 note and P0 blocker, then reject cleanly
    g = _ok(claim(_ok(approve(g, "R-CLAIMED")), "R-CLAIMED"))
    g = _ok(record_build(g, "R-CLAIMED"))
    p0 = Fault(FaultTier.P0_BLOCKER, "broken invariant")
    p2 = Fault(FaultTier.P2_PROSE, "nit")
    g = _ok(record_read(g, "R-CLAIMED", ReadVerdict.FAULT, (p0, p2)))
    g = _ok(reject(g, "R-CLAIMED", "abandoned after discovery"))
    t_cl = g.tickets["R-CLAIMED"]
    assert t_cl.status is TicketStatus.DROPPED
    assert t_cl.owner_approved is False
    assert t_cl.notes[0] == p2
    assert t_cl.notes[1].tier is FaultTier.P1_OUT_OF_SCOPE
    assert "abandoned after discovery" in t_cl.notes[1].detail

    # Refine guards: unknown, blank call_id, invalid charter, unchanged charter
    _refused(refine(g, "MISSING", "call-1"), "UNKNOWN_TICKET:")
    _refused(refine(g, "R-OPEN", "call-1"), "ILLEGAL_TRANSITION:")
    _refused(refine(g, "R-REFINE", "   "), "INVALID_WAIT:")
    _refused(refine(g, "R-REFINE", "call-1", "not-a-charter"), "INVALID_CHARTER:")  # type: ignore[arg-type]
    _refused(refine(g, "R-REFINE", "call-1", g.tickets["R-REFINE"].charter), "UNCHANGED_CHARTER:")

    # Approve, claim, hit RHD 2 builds + 2 reads + attach ExecutionRef, then refine WITHOUT charter
    ref = _exec_ref("refine")
    g = _ok(claim(_ok(approve(g, "R-REFINE")), "R-REFINE", execution=ref))
    for _ in range(MAX_ROUNDS):
        g = _ok(record_build(g, "R-REFINE"))
        g = _ok(record_read(g, "R-REFINE", ReadVerdict.FAULT, (p0, p2)))
    _refused(record_build(g, "R-REFINE"), "RHD_TRIPWIRE:")

    g_ref1 = _ok(refine(g, "R-REFINE", "call-r1"))
    t_r1 = g_ref1.tickets["R-REFINE"]
    assert t_r1.status is TicketStatus.PARKED
    assert t_r1.wait == WaitsOnOwner("call-r1")
    assert t_r1.owner_approved is False
    assert t_r1.owner_resolved is False
    assert t_r1.builds == MAX_ROUNDS and t_r1.reads == MAX_ROUNDS
    assert t_r1.blockers == (p0,)
    assert t_r1.execution == ref
    assert ready_queue(g_ref1) == ()

    # Second refine from PARKED WITH distinct charter resets builds/reads/verdict/blockers
    new_charter = _charter("R-REFINE-v2")
    g_ref2 = _ok(refine(g_ref1, "R-REFINE", "call-r2", charter=new_charter))
    t_r2 = g_ref2.tickets["R-REFINE"]
    assert t_r2.status is TicketStatus.PARKED
    assert t_r2.wait == WaitsOnOwner("call-r2")
    assert t_r2.owner_approved is False
    assert t_r2.owner_resolved is False
    assert t_r2.charter == new_charter
    assert t_r2.builds == 0 and t_r2.reads == 0 and t_r2.verdict is None and t_r2.blockers == ()
    assert t_r2.notes == (p2, p2)
    assert t_r2.execution == ref

    # Approve unparks and lets the re-chartered ticket land
    g_done = _ok(approve(g_ref2, "R-REFINE"))
    assert g_done.tickets["R-REFINE"].status is TicketStatus.OPEN
    assert g_done.tickets["R-REFINE"].wait == Ready()
    g_done = _ok(land(_ok(record_read(_ok(record_build(_ok(claim(g_done, "R-REFINE")), "R-REFINE")), "R-REFINE", ReadVerdict.HOLDS)), "R-REFINE"))
    assert g_done.tickets["R-REFINE"].status is TicketStatus.LANDED
    _refused(refine(g_done, "R-REFINE", "call-late"), "ILLEGAL_TRANSITION:")

    # Untouched sibling hash never changed
    assert g_done.tickets["R-UNTOUCHED"].content_hash() == h_untouched


def test_waits_on_gate_and_park_on_gate_blocking_lifecycle():
    # WaitsOnGate construction validation & immutability
    w = WaitsOnGate("run-1", "feat/x", "abc1234")
    with pytest.raises(FrozenInstanceError):
        w.run_id = "run-2"  # type: ignore[misc]
    for args in (
        ("", "feat/x", "abc"),
        ("run-1", "   ", "abc"),
        ("run-1", "feat/x", ""),
        (123, "feat/x", "abc"),
    ):
        with pytest.raises(ValueError):
            WaitsOnGate(*args)  # type: ignore[arg-type]

    g = TicketGraph()
    g = _ok(add_ticket(g, _ticket("G-1")))
    g = _ok(add_ticket(g, _ticket("G-SIB")))
    h_sib = g.tickets["G-SIB"].content_hash()

    # park_on_gate guards
    _refused(park_on_gate(g, "MISSING", "r1", "b1", "sha1"), "UNKNOWN_TICKET:")
    _refused(park_on_gate(g, "G-1", "r1", "b1", "sha1"), "ILLEGAL_TRANSITION:")  # OPEN

    g = _ok(claim(g, "G-1"))
    _refused(park_on_gate(g, "G-1", "  ", "b1", "sha1"), "INVALID_WAIT:")
    _refused(park_on_gate(g, "G-1", "r1", "", "sha1"), "INVALID_WAIT:")
    _refused(park_on_gate(g, "G-1", "r1", "b1", "   "), "INVALID_WAIT:")

    # Park CLAIMED ticket on gate BEFORE build/read
    g_gate = _ok(park_on_gate(g, "G-1", "gh-9001", "feat/libticket-pilot", "8dbf3b0"))
    t_gate = g_gate.tickets["G-1"]
    assert t_gate.status is TicketStatus.CLAIMED
    assert t_gate.wait == WaitsOnGate("gh-9001", "feat/libticket-pilot", "8dbf3b0")
    assert g_gate.tickets["G-SIB"].content_hash() == h_sib

    # While WaitsOnGate is active, build, read, and land ALL refuse with WAIT_BLOCKED:
    _refused(record_build(g_gate, "G-1"), "WAIT_BLOCKED:")
    _refused(record_read(g_gate, "G-1", ReadVerdict.HOLDS), "WAIT_BLOCKED:")
    _refused(land(g_gate, "G-1"), "WAIT_BLOCKED:")

    # resolve_wait returns to Ready() while staying CLAIMED and NOT setting owner_resolved
    g_ready = _ok(resolve_wait(g_gate, "G-1"))
    t_ready = g_ready.tickets["G-1"]
    assert t_ready.status is TicketStatus.CLAIMED
    assert t_ready.wait == Ready()
    assert t_ready.owner_resolved is False
    assert g_ready.tickets["G-SIB"].content_hash() == h_sib

    # Build + HOLDS read succeeds, then park on a post-read CI gate -> land MUST still refuse WAIT_BLOCKED:
    g_verified = _ok(record_read(_ok(record_build(g_ready, "G-1")), "G-1", ReadVerdict.HOLDS))
    g_gate2 = _ok(park_on_gate(g_verified, "G-1", "gh-9002", "feat/libticket-pilot", "deadbee"))
    _refused(record_build(g_gate2, "G-1"), "WAIT_BLOCKED:")
    _refused(record_read(g_gate2, "G-1", ReadVerdict.HOLDS), "WAIT_BLOCKED:")
    _refused(land(g_gate2, "G-1"), "WAIT_BLOCKED:")

    # Resolve second gate -> land succeeds!
    g_landed = _ok(land(_ok(resolve_wait(g_gate2, "G-1")), "G-1"))
    assert g_landed.tickets["G-1"].status is TicketStatus.LANDED
    assert g_landed.tickets["G-SIB"].content_hash() == h_sib

    # PARKED, LANDED, DROPPED all refuse park_on_gate
    _refused(park_on_gate(g_landed, "G-1", "r", "b", "s"), "ILLEGAL_TRANSITION:")
    g_parked = _ok(park_on_owner(g_landed, "G-SIB", "call-sib"))
    _refused(park_on_gate(g_parked, "G-SIB", "r", "b", "s"), "ILLEGAL_TRANSITION:")
    g_dropped = _ok(drop(g_parked, "G-SIB"))
    _refused(park_on_gate(g_dropped, "G-SIB", "r", "b", "s"), "ILLEGAL_TRANSITION:")


def test_execution_ref_claim_and_set_execution():
    ref1 = _exec_ref("a", sha="1111111")
    ref2 = _exec_ref("a", sha="2222222")
    with pytest.raises(FrozenInstanceError):
        ref1.head_sha = "3333333"  # type: ignore[misc]
    for args in (
        ("", "b", "/w", "sha"),
        ("a", " ", "/w", "sha"),
        ("a", "b", "", "sha"),
        ("a", "b", "/w", "   "),
        ("a", "b", "/w", 999),
    ):
        with pytest.raises(ValueError):
            ExecutionRef(*args)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Ticket(
            id="E-BAD",
            title="Bad",
            priority=1,
            problem_class=ProblemClass.CLOSED,
            charter=_charter("bad"),
            execution="not-an-exec-ref",  # type: ignore[arg-type]
        )

    g = TicketGraph()
    g = _ok(add_ticket(g, _ticket("E-1")))
    g = _ok(add_ticket(g, _ticket("E-2")))
    h_e2 = g.tickets["E-2"].content_hash()

    # claim with invalid execution refused; valid execution attached
    _refused(claim(g, "E-1", execution="bad"), "INVALID_EXECUTION:")  # type: ignore[arg-type]
    g = _ok(claim(g, "E-1", execution=ref1))
    assert g.tickets["E-1"].execution == ref1
    h_e1_v1 = g.tickets["E-1"].content_hash()
    assert g.tickets["E-2"].content_hash() == h_e2

    # set_execution updates head_sha cleanly and changes only E-1's content_hash
    _refused(set_execution(g, "MISSING", ref2), "UNKNOWN_TICKET:")
    _refused(set_execution(g, "E-1", None), "INVALID_EXECUTION:")  # type: ignore[arg-type]
    g = _ok(set_execution(g, "E-1", ref2))
    assert g.tickets["E-1"].execution == ref2
    assert g.tickets["E-1"].content_hash() != h_e1_v1
    assert g.tickets["E-2"].content_hash() == h_e2

    # Pre-attaching execution on OPEN is preserved when claim() omits execution
    ref_e2 = _exec_ref("b", sha="aaaaaaa")
    g = _ok(set_execution(g, "E-2", ref_e2))
    g = _ok(claim(g, "E-2"))
    assert g.tickets["E-2"].execution == ref_e2

    # Terminal states refuse set_execution
    g = _ok(land(_ok(record_read(g, "E-1", ReadVerdict.HOLDS)), "E-1"))
    _refused(set_execution(g, "E-1", ref1), "ILLEGAL_TRANSITION:")
    g = _ok(drop(g, "E-2"))
    _refused(set_execution(g, "E-2", ref1), "ILLEGAL_TRANSITION:")


def test_property_universal_approval_and_gate_invariants_across_random_dags():
    rng = random.Random(20261208)
    for seed_idx in range(60):
        n = rng.randint(4, 10)
        ids = [f"SO-{seed_idx}-{i:02d}" for i in range(n)]
        g = TicketGraph(require_owner_approval=True)
        for i, tid in enumerate(ids):
            deps = tuple(rng.sample(ids[:i], k=rng.randint(0, min(2, i))))
            pclass = rng.choice(tuple(ProblemClass))
            wait = rng.choice((
                Ready(),
                WaitsOnOwner(f"call-{i}"),
                WaitsOnDeploy(f"tag-{i}"),
                WaitsOnDep(deps[0]) if deps else Ready(),
            ))
            g = _ok(add_ticket(g, _ticket(tid, priority=rng.randint(0, 4), problem_class=pclass, deps=deps, wait=wait)))

        for step in range(n * 3):
            assert g.require_owner_approval is True
            rq = ready_queue(g)
            # Invariant 1: ready_queue only ever yields approved, open, Ready, dep-landed tickets
            for t in rq:
                assert t.owner_approved is True
                assert t.status is TicketStatus.OPEN
                assert isinstance(t.wait, Ready)
                assert t.problem_class is not ProblemClass.POLICY_UNRULED or t.owner_resolved
                assert all(g.tickets[d].status is TicketStatus.LANDED for d in t.deps)

            # Invariant 2: no CLAIMED/LANDED ticket is ever unapproved; unapproved OPEN refuses claim;
            # CLAIMED + WaitsOnGate refuses build/read/land
            for t in g.tickets.values():
                if t.status in (TicketStatus.CLAIMED, TicketStatus.LANDED):
                    assert t.owner_approved is True
                if t.status is TicketStatus.OPEN and not t.owner_approved:
                    _refused(claim(g, t.id), "OWNER_APPROVAL_REQUIRED:")
                if t.status is TicketStatus.CLAIMED and isinstance(t.wait, WaitsOnGate):
                    _refused(record_build(g, t.id), "WAIT_BLOCKED:")
                    _refused(record_read(g, t.id, ReadVerdict.HOLDS), "WAIT_BLOCKED:")
                    _refused(land(g, t.id), "WAIT_BLOCKED:")

            # Pick one active ticket to advance and assert all OTHER tickets keep exact content_hash
            active = [t for t in g.tickets.values() if t.status in (TicketStatus.OPEN, TicketStatus.CLAIMED, TicketStatus.PARKED)]
            if not active:
                break
            target = rng.choice(active)
            before_hashes = {k: v.content_hash() for k, v in g.tickets.items() if k != target.id}

            if target.status is TicketStatus.CLAIMED:
                if isinstance(target.wait, WaitsOnGate):
                    res = resolve_wait(g, target.id)
                elif target.verdict in (ReadVerdict.HOLDS, ReadVerdict.MAY_LAND):
                    res = land(g, target.id)
                elif rng.random() < 0.3:
                    res = park_on_gate(g, target.id, f"run-{step}", f"feat/{target.id}", f"sha{step:04x}")
                elif rng.random() < 0.15:
                    res = refine(g, target.id, f"ref-{step}", _charter(f"{target.id}-r{step}"))
                else:
                    res = record_read(g, target.id, ReadVerdict.HOLDS)
            elif not target.owner_approved:
                roll = rng.random()
                if roll < 0.75:
                    res = approve(g, target.id)
                elif roll < 0.9:
                    res = refine(g, target.id, f"ref-{step}")
                else:
                    res = reject(g, target.id, f"not approved at step {step}")
            elif not isinstance(target.wait, Ready):
                res = resolve_wait(g, target.id)
            else:
                res = claim(g, target.id, execution=_exec_ref(target.id, sha=f"c{step:06x}"))

            if isinstance(res, TicketGraph):
                g = res
                for k, h in before_hashes.items():
                    assert g.tickets[k].content_hash() == h


def test_json_v1_backwards_compat_and_v2_round_trip_hash_invariance():
    # Legacy schema_version=1 JSON without require_owner_approval / owner_approved / execution loads cleanly
    v1_payload = json.dumps({
        "schema_version": 1,
        "tickets": [
            {
                "id": "LEG-1",
                "title": "Legacy ticket",
                "priority": 1,
                "problem_class": "BOUNDED_BUILD",
                "charter": {"domain": "legacy", "finite_oracle": "pytest", "out_of_scope": "cli"},
                "deps": [],
                "wait": {"kind": "Ready"},
                "status": "OPEN",
                "reads": 0,
                "builds": 0,
                "verdict": None,
                "owner_resolved": False,
                "blockers": [],
                "notes": [],
            }
        ],
    })
    loaded_v1 = from_json(v1_payload)
    expected_v1 = _ok(add_ticket(
        TicketGraph(),
        Ticket(
            id="LEG-1",
            title="Legacy ticket",
            priority=1,
            problem_class=ProblemClass.BOUNDED_BUILD,
            charter=TicketCharter("legacy", "pytest", "cli"),
        ),
    ))
    assert loaded_v1 == expected_v1
    assert loaded_v1.require_owner_approval is False
    assert loaded_v1.tickets["LEG-1"].owner_approved is False
    assert loaded_v1.tickets["LEG-1"].execution is None
    assert loaded_v1.tickets["LEG-1"].content_hash() == expected_v1.tickets["LEG-1"].content_hash()

    # 60-trial randomized v2 round-trip across require_owner_approval, owner_approved, WaitsOnGate, ExecutionRef
    rng = random.Random(20261211)
    for trial in range(60):
        req_app = bool(trial % 2)
        g = TicketGraph(require_owner_approval=req_app)
        n = rng.randint(3, 8)
        ids = [f"V2-{trial}-{i}" for i in range(n)]
        for i, tid in enumerate(ids):
            deps = tuple(rng.sample(ids[:i], k=rng.randint(0, min(2, i))))
            pclass = rng.choice(tuple(ProblemClass))
            status = rng.choice((TicketStatus.OPEN, TicketStatus.CLAIMED, TicketStatus.PARKED, TicketStatus.DROPPED))
            owner_app = True if (req_app and status is TicketStatus.CLAIMED) else (rng.random() < 0.5)
            owner_res = True if (pclass is ProblemClass.POLICY_UNRULED and status is TicketStatus.CLAIMED) else (owner_app or rng.random() < 0.4)
            wait = rng.choice((
                Ready(),
                WaitsOnDeploy(f"v{i}"),
                WaitsOnOwner(f"c{i}"),
                WaitsOnGate(f"run-{trial}-{i}", f"feat/{tid}", f"sha{trial:02x}{i:02x}"),
                WaitsOnDep(deps[0]) if deps else Ready(),
            ))
            execution = _exec_ref(f"{trial}-{i}", sha=f"e{trial:02x}{i:02x}") if rng.random() < 0.6 else None
            t = Ticket(
                id=tid,
                title=f"Node {tid}",
                priority=rng.randint(-2, 5),
                problem_class=pclass,
                charter=_charter(tid),
                deps=deps,
                wait=wait,
                status=status,
                reads=rng.randint(0, 2),
                builds=rng.randint(0, 2),
                owner_resolved=owner_res,
                owner_approved=owner_app,
                execution=execution,
            )
            g = _ok(add_ticket(g, t))

        serialized = to_json(g)
        restored = from_json(serialized)
        assert restored == g
        assert restored.require_owner_approval is req_app
        assert to_json(restored) == serialized
        assert {k: v.content_hash() for k, v in restored.tickets.items()} == {
            k: v.content_hash() for k, v in g.tickets.items()
        }

    # Malformed v2 payloads fail loudly with ValueError
    base_ticket = {
        "id": "A", "title": "A", "priority": 1, "problem_class": "CLOSED",
        "charter": {"domain": "d", "finite_oracle": "o", "out_of_scope": "s"},
        "deps": [], "wait": {"kind": "Ready"}, "status": "OPEN",
        "reads": 0, "builds": 0, "verdict": None, "owner_resolved": False,
        "owner_approved": False, "execution": None, "blockers": [], "notes": [],
    }
    bad_payloads = (
        {"schema_version": True, "tickets": []},
        {"schema_version": 2, "require_owner_approval": "yes", "tickets": []},
        {"schema_version": 2, "tickets": [{**base_ticket, "owner_approved": 1}]},
        {"schema_version": 2, "tickets": [{**base_ticket, "wait": {"kind": "WaitsOnGate", "run_id": "r1"}}]},
        {"schema_version": 2, "tickets": [{**base_ticket, "wait": {"kind": "WaitsOnGate", "run_id": "r1", "branch": "b1", "sha": "   "}}]},
        {"schema_version": 2, "tickets": [{**base_ticket, "execution": "bad"}]},
        {"schema_version": 2, "tickets": [{**base_ticket, "execution": {"agent": "a", "branch": "b", "worktree": "/w"}}]},
        {"schema_version": 2, "tickets": [{**base_ticket, "execution": {"agent": "a", "branch": "b", "worktree": "/w", "head_sha": ""}}]},
        {"schema_version": 2, "require_owner_approval": True, "tickets": [{**base_ticket, "status": "CLAIMED", "owner_approved": False}]},
    )
    for bad in bad_payloads:
        with pytest.raises(ValueError):
            from_json(json.dumps(bad))
