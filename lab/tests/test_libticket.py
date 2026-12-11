"""Unit, invariant/property, and Prism roadmap fixture tests for lab.libticket."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path
import random
import pytest

from lab.libticket import (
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
    WaitsOnOwner,
    add_ticket,
    affected_subgraph,
    claim,
    drop,
    from_json,
    land,
    park_on_owner,
    ready_queue,
    recharter,
    record_build,
    record_read,
    resolve_wait,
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
