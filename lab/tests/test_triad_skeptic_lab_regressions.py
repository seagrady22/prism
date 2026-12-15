"""Adversarial regression tests for Triad Skeptic Audit findings in lab/."""
from __future__ import annotations

from lab.libagreement import (
    Active,
    Enforcement,
    GovernanceGraph,
    Refusal as AgRefusal,
    Rule,
    Seat,
    add_rule,
    supersede_rule,
)
from lab.libticket import (
    ExecutionRef,
    ProblemClass,
    ReadVerdict,
    Refusal as TicketRefusal,
    Ticket,
    TicketCharter,
    TicketGraph,
    add_ticket,
    approve,
    claim,
    land,
    record_build,
    record_read,
    set_execution,
)


def _charter(tag: str = "x") -> TicketCharter:
    return TicketCharter(
        domain=f"bounded {tag}",
        finite_oracle=f"pytest {tag}",
        out_of_scope=f"no extras {tag}",
    )


def test_libticket_refuses_empty_fault_and_resets_approval_on_head_sha_change() -> None:
    g = TicketGraph()
    t = Ticket(
        id="T-1",
        title="Audit fix",
        priority=1,
        problem_class=ProblemClass.BOUNDED_BUILD,
        charter=_charter("t1"),
    )
    g = add_ticket(g, t)
    assert isinstance(g, TicketGraph)
    g = claim(g, "T-1", ExecutionRef(agent="builder-a", branch="feat/t1", worktree="/tmp/wt1", head_sha="aaa111"))
    assert isinstance(g, TicketGraph)
    g = record_build(g, "T-1")
    assert isinstance(g, TicketGraph)

    # 1. Recording FAULT with empty faults tuple MUST be refused
    bad_fault = record_read(g, "T-1", ReadVerdict.FAULT, ())
    assert isinstance(bad_fault, TicketRefusal)
    assert bad_fault.reason.startswith("EMPTY_FAULTS:")

    # 2. Record HOLDS + owner approval on head_sha aaa111
    g = record_read(g, "T-1", ReadVerdict.HOLDS, ())
    assert isinstance(g, TicketGraph)
    g = approve(g, "T-1")
    assert isinstance(g, TicketGraph)
    assert g.tickets["T-1"].owner_approved is True
    assert g.tickets["T-1"].verdict == ReadVerdict.HOLDS

    # 3. Changing head_sha MUST reset owner_approved and verdict so stale approval cannot land new code!
    g2 = set_execution(g, "T-1", ExecutionRef(agent="builder-a", branch="feat/t1", worktree="/tmp/wt1", head_sha="bbb222"))
    assert isinstance(g2, TicketGraph)
    assert g2.tickets["T-1"].owner_approved is False
    assert g2.tickets["T-1"].verdict is None
    cannot_land = land(g2, "T-1")
    assert isinstance(cannot_land, TicketRefusal)


def test_libagreement_refuses_supersede_with_unknown_target() -> None:
    g = GovernanceGraph()
    r = Rule(
        id="R-1",
        title="Existing rule",
        directive="Always validate inputs.",
        seats=(Seat.BUILDER,),
        enforcement=Enforcement.JUDGMENT_SCAR,
        lifecycle=Active(born_on="2026-10-01", incident_scar="real scar"),
        because="real scar",
        story_ref="docs/story.md#L1",
    )
    g = add_rule(g, r)
    assert isinstance(g, GovernanceGraph)

    res = supersede_rule(
        g,
        "R-1",
        retired_on="2026-12-15",
        superseded_by="R-DOES-NOT-EXIST",
        reason="testing unknown superseding rule guard",
    )
    assert isinstance(res, AgRefusal)
    assert res.reason.startswith("UNKNOWN_SUPERSEDING_RULE:")
