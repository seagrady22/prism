"""Unit, invariant, synthetic repo importer, and Prism skeleton tests for lab.libagreement."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import inspect
import json
from pathlib import Path
import random
import subprocess
import sys
import pytest

from lab.libagreement import (
    Active,
    Enforcement,
    GovernanceGraph,
    GraduatedToMechanical,
    LinkedImage,
    ModeGated,
    Refusal,
    Rule,
    Seat,
    Superseded,
    add_rule,
    deref,
    estimate_tokens,
    from_json,
    graduate_to_mechanical,
    import_repo_governance,
    link_seat,
    main,
    promotion_candidates,
    record_telemetry,
    supersede_rule,
    to_json,
    validate_rule,
)
from prism.skeleton import compress_skeleton, extract_skeleton, hydrate_spans, render_skeleton

LAB_ROOT = Path(__file__).resolve().parents[1]


def _scar(
    rid: str,
    *,
    seats: tuple[Seat, ...] = (Seat.BUILDER,),
    because: str = "Real incident scar from production.",
    lifecycle=None,
    paths: tuple[str, ...] = (),
    verified_by: tuple[str, ...] = (),
    story_ref: str | None = "docs/codebase/agreement.md#L10",
    triggers: int = 0,
    violations: int = 0,
) -> Rule:
    return Rule(
        id=rid,
        title=f"Rule {rid}",
        directive=f"Always uphold invariant for {rid}.",
        seats=seats,
        enforcement=Enforcement.JUDGMENT_SCAR,
        lifecycle=lifecycle or Active(born_on="2026-10-01", incident_scar=because),
        because=because,
        paths=paths,
        verified_by=verified_by,
        story_ref=story_ref,
        triggers=triggers,
        violations=violations,
    )


def _ok(res: GovernanceGraph | Refusal) -> GovernanceGraph:
    assert isinstance(res, GovernanceGraph), f"expected GovernanceGraph, got {res!r}"
    return res


def _refused(res: GovernanceGraph | Rule | Refusal, prefix: str = "") -> Refusal:
    assert isinstance(res, Refusal), f"expected Refusal, got {res!r}"
    if prefix:
        assert res.reason.startswith(prefix), f"expected {prefix!r}, got {res.reason!r}"
    return res


# ---------------------------------------------------------------------------
# 1. Algebraic Types, Structural Validation & Immutability
# ---------------------------------------------------------------------------


def test_closed_algebraic_types_and_immutability():
    assert {s.value for s in Seat} == {
        "BUILDER", "CLAIM_OWNER", "COORDINATOR", "OWNER_INTERFACE", "NON_CLAUDE", "REVIEWER",
    }
    assert {e.value for e in Enforcement} == {
        "JUDGMENT_SCAR", "CLI_RECIPE", "MECHANICAL_HOOK", "MECHANICAL_TEST",
    }

    r = _scar("r-1")
    assert r.address == "rule::r-1"
    with pytest.raises(FrozenInstanceError):
        r.title = "mutated"  # type: ignore[misc]

    g = _ok(add_rule(GovernanceGraph(), r))
    with pytest.raises(TypeError):
        g.rules["r-1"] = r  # type: ignore[index]

    # Structural validation rejects invalid primitives, bool-as-int, duplicate seats, empty ModeGated
    with pytest.raises(ValueError):
        Active("", "scar")
    with pytest.raises(ValueError):
        Superseded("2026-12-08", "", "reason")
    with pytest.raises(ValueError):
        ModeGated("workflow", ())
    with pytest.raises(ValueError):
        ModeGated("workflow", ("   ",))
    with pytest.raises(ValueError):
        _scar("dup-seat", seats=(Seat.BUILDER, Seat.BUILDER))
    with pytest.raises(ValueError):
        _scar("bool-trig", triggers=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        _scar("neg-viol", violations=-1)

    # Direct GovernanceGraph construction refuses semantically invalid rules & cycles
    bad_scar = _scar("no-scar", because="   ")
    with pytest.raises(ValueError, match="MISSING_SCAR"):
        GovernanceGraph({"no-scar": bad_scar})
    self_sup = _scar("loop", lifecycle=Superseded("2026-12-11", "loop", "self"))
    with pytest.raises(ValueError, match="SUPERSESSION_CYCLE"):
        GovernanceGraph({"loop": self_sup})


# ---------------------------------------------------------------------------
# 2. Semantic Invariant Refusal Guards & Supersession Cycle Rejection
# ---------------------------------------------------------------------------


def test_refusal_guards_for_missing_scar_command_verified_by_and_duplicates():
    g = GovernanceGraph()

    # JUDGMENT_SCAR requires non-empty `because`
    _refused(add_rule(g, _scar("no-scar", because="")), "MISSING_SCAR:")
    _refused(add_rule(g, _scar("ws-scar", because="   \n\t ")), "MISSING_SCAR:")

    # CLI_RECIPE requires non-empty `command`
    bad_cli = Rule(
        id="no-cmd", title="Run gate", directive="Run pre-gate first.",
        seats=(Seat.BUILDER,), enforcement=Enforcement.CLI_RECIPE,
        lifecycle=Active("2026-11-09", "20-min Mac queue wasted"), because="Cost 20m queue", command=None,
    )
    _refused(add_rule(g, bad_cli), "MISSING_COMMAND:")
    _refused(add_rule(g, Rule(**{**bad_cli.__dict__, "command": "   "})), "MISSING_COMMAND:")

    # MECHANICAL_TEST / MECHANICAL_HOOK / GraduatedToMechanical require verified_by or test_or_hook
    for enf in (Enforcement.MECHANICAL_TEST, Enforcement.MECHANICAL_HOOK):
        mech_no_ptr = Rule(
            id=f"no-ptr-{enf.value}", title="Guard", directive="Must hold.",
            seats=(Seat.BUILDER,), enforcement=enf,
            lifecycle=Active("2026-10-30", "scar"), because="scar", verified_by=(),
        )
        _refused(add_rule(g, mech_no_ptr), "MISSING_VERIFIED_BY:")

    grad_no_ptr = Rule(
        id="grad-empty", title="Grad", directive="Held.", seats=(Seat.BUILDER,),
        enforcement=Enforcement.JUDGMENT_SCAR, lifecycle=GraduatedToMechanical("2026-12-01", "  "),
        because="scar", verified_by=(),
    )
    _refused(add_rule(g, grad_no_ptr), "MISSING_VERIFIED_BY:")

    # Empty seats refused
    _refused(add_rule(g, _scar("no-seats", seats=())), "MISSING_SEATS:")

    # Valid rule adds cleanly; duplicate ID refused
    g = _ok(add_rule(g, _scar("r-1")))
    _refused(add_rule(g, _scar("r-1")), "DUPLICATE_ID:")
    assert validate_rule(g.rules["r-1"]) is None

    # Transition refusal guards
    _refused(graduate_to_mechanical(g, "MISSING", "2026-12-11", "tests/t.py::t"), "UNKNOWN_RULE:")
    _refused(graduate_to_mechanical(g, "r-1", "", "tests/t.py::t"), "INVALID_DATE:")
    _refused(graduate_to_mechanical(g, "r-1", "2026-12-11", "  "), "MISSING_VERIFIED_BY:")
    _refused(
        graduate_to_mechanical(g, "r-1", "2026-12-11", "tests/t.py::t", enforcement=Enforcement.JUDGMENT_SCAR),
        "INVALID_ENFORCEMENT:",
    )
    _refused(record_telemetry(g, "MISSING", triggered=1), "UNKNOWN_RULE:")
    _refused(record_telemetry(g, "r-1", triggered=-1), "INVALID_TELEMETRY:")
    _refused(record_telemetry(g, "r-1", violated=True), "INVALID_TELEMETRY:")  # type: ignore[arg-type]


def test_supersession_cycles_refused_and_acyclic_chains_allowed():
    # Self-loop on add_rule and supersede_rule
    _refused(add_rule(GovernanceGraph(), _scar("A", lifecycle=Superseded("2026-12-11", "A", "self"))), "SUPERSESSION_CYCLE:")
    g = _ok(add_rule(GovernanceGraph(), _scar("A")))
    _refused(supersede_rule(g, "A", "2026-12-11", "A", "self"), "SUPERSESSION_CYCLE:")

    # 2-node cycle (forward ref A -> B, then B -> A)
    g2 = _ok(add_rule(GovernanceGraph(), _scar("A", lifecycle=Superseded("2026-12-10", "B", "replaced"))))
    _refused(add_rule(g2, _scar("B", lifecycle=Superseded("2026-12-11", "A", "back-edge"))), "SUPERSESSION_CYCLE:")
    g2 = _ok(add_rule(g2, _scar("B")))
    _refused(supersede_rule(g2, "B", "2026-12-11", "A", "closes 2-cycle"), "SUPERSESSION_CYCLE:")

    # 3-node cycle A -> B -> C -> A
    g3 = _ok(add_rule(GovernanceGraph(), _scar("A", lifecycle=Superseded("2026-12-09", "B", "step 1"))))
    g3 = _ok(add_rule(g3, _scar("B", lifecycle=Superseded("2026-12-10", "C", "step 2"))))
    _refused(add_rule(g3, _scar("C", lifecycle=Superseded("2026-12-11", "A", "step 3"))), "SUPERSESSION_CYCLE:")

    # Valid acyclic chain A -> B -> C succeeds; re-superseding or graduating Superseded refused
    g3 = _ok(add_rule(g3, _scar("C")))
    assert isinstance(g3.rules["A"].lifecycle, Superseded)
    assert isinstance(g3.rules["C"].lifecycle, Active)
    _refused(supersede_rule(g3, "A", "2026-12-11", "C", "again"), "ILLEGAL_TRANSITION:")
    _refused(graduate_to_mechanical(g3, "A", "2026-12-11", "tests/t.py::t"), "ILLEGAL_TRANSITION:")


# ---------------------------------------------------------------------------
# 3. 4D Transitions & Link-Time GC (--gc-sections)
# ---------------------------------------------------------------------------


def test_graduate_to_mechanical_drops_turn1_linked_tokens_to_zero():
    g0 = _ok(add_rule(GovernanceGraph(), _scar("archive-ro", because="Writing to shared archive corrupts exported files.")))
    img0 = link_seat(g0, Seat.BUILDER)
    assert isinstance(img0, LinkedImage)
    assert len(img0.linked_rules) == 1
    assert img0.linked_tokens > 0
    assert "rule::archive-ro" in img0.symtab
    assert img0.gc_eliminated == {}

    g1 = _ok(graduate_to_mechanical(g0, "archive-ro", "2026-10-30", "tests/test_rules_bounds.py::test_no_archive_write"))
    # Pure immutability: g0 unchanged
    assert isinstance(g0.rules["archive-ro"].lifecycle, Active)
    assert isinstance(g1.rules["archive-ro"].lifecycle, GraduatedToMechanical)
    assert g1.rules["archive-ro"].enforcement is Enforcement.MECHANICAL_TEST
    assert g1.rules["archive-ro"].verified_by == ("tests/test_rules_bounds.py::test_no_archive_write",)

    # Turn-1 linked tokens drop strictly to 0!
    img1 = link_seat(g1, Seat.BUILDER)
    assert img1.linked_rules == ()
    assert img1.symtab == {}
    assert img1.prompt_text == ""
    assert img1.linked_tokens == 0
    assert img1.raw_graph_tokens > 0
    assert img1.reduction_ratio == 1.0
    assert img1.gc_eliminated["archive-ro"] == "mechanical_gc:tests/test_rules_bounds.py::test_no_archive_write"

    # include_mechanical=True surfaces it cleanly
    img_all = link_seat(g1, Seat.BUILDER, include_mechanical=True)
    assert len(img_all.linked_rules) == 1
    assert "[MECH]" in img_all.symtab["rule::archive-ro"]


def test_supersede_rule_gcs_dead_rules_immediately_while_preserving_o1_deref():
    g0 = _ok(add_rule(GovernanceGraph(), _scar("old-churn", because="Pre-12/08 autonomous churn rule.")))
    g0 = _ok(add_rule(g0, _scar("owner-order", because="2026-12-08: no work without owner approval.")))
    assert len(link_seat(g0, Seat.BUILDER).linked_rules) == 2

    g1 = _ok(supersede_rule(g0, "old-churn", "2026-12-08", "owner-order", "Replaced by owner approval order"))
    img = link_seat(g1, Seat.BUILDER)
    assert [r.id for r in img.linked_rules] == ["owner-order"]
    assert img.gc_eliminated["old-churn"] == "superseded_by:owner-order"
    # Dead rules stay GC'd even when include_mechanical=True
    assert "old-churn" in link_seat(g1, Seat.BUILDER, include_mechanical=True).gc_eliminated

    # O(1) deref still resolves full historical record by address or bare id
    retired = deref(g1, "rule::old-churn")
    assert isinstance(retired, Rule) and retired == deref(g1, "old-churn")
    assert retired.lifecycle == Superseded("2026-12-08", "owner-order", "Replaced by owner approval order")
    _refused(deref(g1, "rule::nonexistent"), "UNKNOWN_RULE:")


def test_mode_gated_switching_owner_go_vs_churn_and_path_seat_scoping():
    g = GovernanceGraph()
    g = _ok(add_rule(g, _scar("always-on", seats=(Seat.BUILDER, Seat.COORDINATOR))))
    g = _ok(add_rule(g, _scar("owner-go-only", seats=(Seat.BUILDER,), lifecycle=ModeGated("workflow", ("OWNER_GO",)))))
    g = _ok(add_rule(g, _scar("churn-only", seats=(Seat.BUILDER,), lifecycle=ModeGated("workflow", ("CHURN",)))))
    g = _ok(add_rule(g, _scar("api-only", seats=(Seat.BUILDER,), paths=("api/**/*.py",))))
    g = _ok(add_rule(g, _scar("coord-only", seats=(Seat.COORDINATOR,))))

    # OWNER_GO mode
    img_go = link_seat(g, Seat.BUILDER, active_modes={"workflow": "OWNER_GO"})
    assert {r.id for r in img_go.linked_rules} == {"always-on", "owner-go-only", "api-only"}
    assert img_go.gc_eliminated["churn-only"].startswith("mode_inactive:workflow=")
    assert img_go.gc_eliminated["coord-only"] == "seat_mismatch:builder"

    # CHURN mode
    img_ch = link_seat(g, Seat.BUILDER, active_modes={"workflow": "CHURN"})
    assert {r.id for r in img_ch.linked_rules} == {"always-on", "churn-only", "api-only"}
    assert img_ch.gc_eliminated["owner-go-only"].startswith("mode_inactive:workflow=")

    # No active mode -> both ModeGated rules eliminated
    img_none = link_seat(g, Seat.BUILDER)
    assert {r.id for r in img_none.linked_rules} == {"always-on", "api-only"}

    # Path glob scoping: UI path drops api-only, API path keeps api-only (even top-level api/main.py!)
    img_ui = link_seat(g, Seat.BUILDER, paths=("ui/app/page.tsx",), active_modes={"workflow": "OWNER_GO"})
    assert {r.id for r in img_ui.linked_rules} == {"always-on", "owner-go-only"}
    assert img_ui.gc_eliminated["api-only"] == "path_mismatch"

    img_api = link_seat(g, Seat.BUILDER, paths=("api/main.py",), active_modes={"workflow": "OWNER_GO"})
    assert "api-only" in {r.id for r in img_api.linked_rules}


# ---------------------------------------------------------------------------
# 4. Telemetry, Promotion Candidates & Content-Hash Isolation
# ---------------------------------------------------------------------------


def test_telemetry_promotion_candidates_and_content_hash_invariance():
    g = GovernanceGraph()
    g = _ok(add_rule(g, _scar("low-viol")))
    g = _ok(add_rule(g, _scar("mid-viol")))
    g = _ok(add_rule(g, _scar("high-viol")))
    g = _ok(add_rule(g, _scar("already-mech", lifecycle=GraduatedToMechanical("2026-11-01", "tests/t.py::t"), verified_by=("tests/t.py::t",))))
    g = _ok(add_rule(g, _scar("retired", lifecycle=Superseded("2026-12-01", "high-viol", "old"))))

    h_low = g.rules["low-viol"].content_hash()
    g = _ok(record_telemetry(g, "low-viol", triggered=5, violated=1))
    assert g.rules["low-viol"].content_hash() != h_low
    h_low_after = g.rules["low-viol"].content_hash()

    g = _ok(record_telemetry(g, "mid-viol", triggered=4, violated=2))
    g = _ok(record_telemetry(g, "high-viol", triggered=6, violated=5))
    g = _ok(record_telemetry(g, "already-mech", triggered=10, violated=4))
    g = _ok(record_telemetry(g, "retired", triggered=10, violated=4))
    assert g.rules["low-viol"].content_hash() == h_low_after  # untouched node hash invariant

    cands = promotion_candidates(g, min_violations=2)
    assert [r.id for r in cands] == ["high-viol", "mid-viol"]

    # Graduating high-viol removes it from promotion_candidates AND Turn-1 linked image
    g_grad = _ok(graduate_to_mechanical(g, "high-viol", "2026-12-11", "bin/bounds_guard.py", Enforcement.MECHANICAL_HOOK))
    assert [r.id for r in promotion_candidates(g_grad, min_violations=2)] == ["mid-viol"]
    assert "high-viol" in link_seat(g_grad, Seat.BUILDER).gc_eliminated


# ---------------------------------------------------------------------------
# 5. Deterministic JSON Round-Trip & Tamper Rejection
# ---------------------------------------------------------------------------


def test_json_round_trip_determinism_and_tamper_rejection():
    rng = random.Random(20261211)
    all_seats = tuple(Seat)
    for trial in range(30):
        g = GovernanceGraph()
        ids = [f"rule-{trial}-{i}" for i in range(rng.randint(3, 8))]
        for idx, rid in enumerate(ids):
            seats = tuple(sorted(rng.sample(all_seats, k=rng.randint(1, 3)), key=lambda s: s.value))
            roll = rng.random()
            if roll < 0.25 and idx > 0:
                enf = Enforcement.JUDGMENT_SCAR
                lc = Superseded("2026-12-10", ids[idx - 1], f"replaced by {ids[idx - 1]}")
                cmd, vby = None, ()
            elif roll < 0.50:
                enf = rng.choice((Enforcement.MECHANICAL_TEST, Enforcement.MECHANICAL_HOOK))
                ptr = f"tests/test_r{trial}.py::test_{idx}"
                lc = GraduatedToMechanical("2026-11-15", ptr)
                cmd, vby = None, (ptr,)
            elif roll < 0.70:
                enf = Enforcement.CLI_RECIPE
                lc = ModeGated("workflow", tuple(rng.sample(("OWNER_GO", "CHURN", "AUDIT"), k=rng.randint(1, 2))))
                cmd, vby = f"bin/tool_{idx}.py --check", ()
            else:
                enf = Enforcement.JUDGMENT_SCAR
                lc = Active("2026-10-05", f"incident-{trial}-{idx}")
                cmd, vby = None, ()
            r = Rule(
                id=rid, title=f"Title {rid}", directive=f"Directive {rid}", seats=seats, enforcement=enf,
                lifecycle=lc, because=f"Scar {rid}", command=cmd, paths=(f"pkg/{idx}/*.py",) if idx % 2 else (),
                verified_by=vby, story_ref=f"docs/story.md#L{idx + 1}",
                triggers=rng.randint(0, 10), violations=rng.randint(0, 4),
            )
            g = _ok(add_rule(g, r))

        raw = to_json(g)
        restored = from_json(raw)
        assert restored == g
        assert to_json(restored) == raw
        assert restored.content_hash() == g.content_hash()
        assert {k: v.content_hash() for k, v in restored.rules.items()} == {k: v.content_hash() for k, v in g.rules.items()}

    # Malformed / tampered JSON rejected
    for bad in (
        '{"schema_version": 99, "rules": []}',
        '{"schema_version": 1, "rules": [{"id": "x", "seats": "not-list"}]}',
        '{"schema_version": 1, "rules": [{"id": "x", "title": "X", "directive": "D", "seats": ["BUILDER"], "enforcement": "JUDGMENT_SCAR", "lifecycle": {"kind": "Active", "born_on": "2026-12-01", "incident_scar": "s"}, "because": "", "command": null, "paths": [], "verified_by": []}]}',
        '{"schema_version": 1, "rules": [{"id": "a", "title": "A", "directive": "D", "seats": ["BUILDER"], "enforcement": "JUDGMENT_SCAR", "lifecycle": {"kind": "Superseded", "retired_on": "2026-12-11", "superseded_by": "a", "reason": "loop"}, "because": "s", "command": null, "paths": [], "verified_by": []}]}',
    ):
        with pytest.raises(ValueError):
            from_json(bad)


# ---------------------------------------------------------------------------
# 6. Synthetic Repo Governance Importer & CLI (Zero Execution, Zero Host Paths)
# ---------------------------------------------------------------------------


def test_import_repo_governance_on_synthetic_fixture_and_cli(tmp_path: Path, capsys):
    (tmp_path / "AGENTS.md").write_text(
        "# Working together\n\n"
        "## Standing order of 2026-12-08\n\n"
        "**Standing order of 2026-12-08 stands above every rule below: no work without owner approval, no loop\n"
        "at a gate.** Read its story first.\n\n"
        "## 1. Every agent that changes a file\n\n"
        "- **Get your own worktree.** `bin/agent-worktree.sh new <name>` makes one named for its branch.\n"
        "- **Fail toward the visible error.** Choose the outcome reconciliation shows.\n\n"
        "## 2. A session with a claim of its own\n\n"
        "- **Claim it before you type.** Push a backlog claim before code edits.\n\n"
        "## 5. If you are not Claude Code\n\n"
        "- **Hold the bounds by hand.** No Claude hook protects your shell.\n",
        encoding="utf-8",
    )
    (tmp_path / "CLAUDE.md").write_text(
        "# Codebase Knowledge\n\n"
        "## Start here\n\n"
        "- **Keep the backlog moving** (Owner, 2026-09-24). Pick up adjacent entries.\n\n"
        "## Data boundaries\n\n"
        "- **Archive mirror is read-only.** Never write inside the shared archive mirror.\n"
        "- **ERP ledger system: no writes of any kind** (2026-09-24). Ask the maintainer before writing locally.\n\n"
        "## Scanned forms\n\n"
        "No OCR on handwritten scanned forms; null below 50% confidence.\n",
        encoding="utf-8",
    )
    (tmp_path / "docs" / "codebase").mkdir(parents=True)
    (tmp_path / "docs" / "codebase" / "agreement.md").write_text(
        "# Stories\n\n"
        "### Standing order of 2026-12-08 stands above every rule below: no work without owner approval, no loop at a gate\n\n"
        "2026-12-08: runaway token burn polling a gate.\n\n"
        "**What this replaces.** On 2026-12-11 retired *Keep the backlog moving*.\n\n"
        "### Fail toward the visible error\n\n"
        "**Fail toward the visible error.** An over-report gets caught in reconciliation; a silent omission does not.\n",
        encoding="utf-8",
    )
    (tmp_path / "tests").mkdir()
    # Poison top-level raise proves AST parsing NEVER executes target repo code!
    (tmp_path / "tests" / "rule_registry.py").write_text(
        "raise RuntimeError('import_repo_governance MUST NOT execute rule_registry.py!')\n"
        "RULES: dict[str, Held] = {\n"
        "    'Archive mirror is read-only.': Held(tests=('tests/test_bounds.py::test_no_archive_write',)),\n"
        "    'ERP ledger system: no writes of any kind': Held(\n"
        "        tests=('tests/test_bounds.py::test_only_select',),\n"
        "        no_test='Partly. Asking maintainer before local writes is human judgment.',\n"
        "    ),\n"
        "    'Scanned forms': Held(\n"
        "        tests=('tests/test_forms.py::test_no_ocr',),\n"
        "        no_test='50% confidence call is reader judgment.',\n"
        "    ),\n"
        "    'SQLite ignores varchar width': Held(tests=('tests/test_rules_db.py::test_clamp',)),\n"
        "}\n",
        encoding="utf-8",
    )

    graph = import_repo_governance(tmp_path)
    # 1 standing order + 4 AGENTS bullets + 4 CLAUDE entries + 1 extra pitfall = 10 rules
    assert len(graph.rules) == 10

    # Verify classifications
    order = deref(graph, "rule::agents::standing-order-2026-12-08")
    assert isinstance(order, Rule) and "\n" not in order.title and set(order.seats) == set(Seat)

    wt = deref(graph, "agents::get-your-own-worktree")
    assert isinstance(wt, Rule) and wt.enforcement is Enforcement.CLI_RECIPE and wt.command == "bin/agent-worktree.sh new <name>"

    archive = deref(graph, "claude::archive-mirror-is-read-only")
    assert isinstance(archive, Rule) and isinstance(archive.lifecycle, GraduatedToMechanical)
    assert archive.verified_by == ("tests/test_bounds.py::test_no_archive_write",)

    erp = deref(graph, "claude::erp-ledger-system-no-writes-of-a")
    assert isinstance(erp, Rule) and isinstance(erp.lifecycle, Active)
    assert erp.verified_by == ("tests/test_bounds.py::test_only_select",)
    assert "human judgment" in erp.because

    retired = deref(graph, "claude::keep-the-backlog-moving")
    assert isinstance(retired, Rule) and isinstance(retired.lifecycle, Superseded)

    # Link Seat.BUILDER: GCs mechanical (archive + pitfall), superseded (keep-the-backlog-moving), and non-builder seats (Parts 2, 5)
    img = link_seat(graph, Seat.BUILDER)
    linked_ids = {r.id for r in img.linked_rules}
    assert "agents::standing-order-2026-12-08" in linked_ids
    assert "agents::get-your-own-worktree" in linked_ids
    assert "claude::erp-ledger-system-no-writes-of-a" in linked_ids
    assert "claude::archive-mirror-is-read-only" in img.gc_eliminated
    assert "claude::keep-the-backlog-moving" in img.gc_eliminated
    assert "agents::claim-it-before-you-type" in img.gc_eliminated
    assert "agents::hold-the-bounds-by-hand" in img.gc_eliminated
    assert "pitfall::sqlite-ignores-varchar-width" in img.gc_eliminated

    # CLI --json and --deref work cleanly
    assert main(["--repo-root", str(tmp_path), "--seat", "builder", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["total_rules"] == 10 and payload["linked_rules"] == len(img.linked_rules)
    assert payload["gc_by_reason"]["mechanical_gc"] == 2
    assert payload["gc_by_reason"]["superseded_by"] == 1

    assert main(["--repo-root", str(tmp_path), "--deref", "rule::claude::archive-mirror-is-read-only"]) == 0
    deref_json = json.loads(capsys.readouterr().out)
    assert deref_json["verified_by"] == ["tests/test_bounds.py::test_no_archive_write"]
    assert main(["--repo-root", str(tmp_path), "--deref", "rule::does-not-exist"]) == 1


# ---------------------------------------------------------------------------
# 7. Prism Skeleton Self-Compression & Pure-Stdlib Zero-Dep Verification
# ---------------------------------------------------------------------------


def test_prism_skeleton_compresses_libagreement_natively():
    lib_path = LAB_ROOT / "libagreement.py"
    src = lib_path.read_text(encoding="utf-8")
    rel = "lab/libagreement.py"

    events = extract_skeleton(src, rel)
    assert any(ev.event_id == f"{rel}::link_seat" for ev in events)
    assert any(ev.event_id == f"{rel}::GovernanceGraph" for ev in events)

    comp = compress_skeleton(events)
    assert comp.compression_ratio >= 2.5
    assert comp.compressed_total_tokens < comp.raw_total_tokens

    ducked = compress_skeleton(events, sidechain_key_ids=[f"{rel}::link_seat"])
    assert ducked.compressed_total_tokens < comp.compressed_total_tokens
    rendered = render_skeleton(ducked, {rel: src})
    assert f"## {rel}" in rendered and "::link_seat" in rendered
    if "group_by_path" in inspect.signature(render_skeleton).parameters:
        ungrouped = render_skeleton(ducked, {rel: src}, group_by_path=False)
    else:
        ungrouped = render_skeleton(ducked, {rel: src}, suppress_repeat_headers=False)
    assert f"{rel}::link_seat" in ungrouped
    assert estimate_tokens(rendered) < comp.raw_total_tokens

    # Exact lossless span hydration on link_seat
    spans = hydrate_spans(events, {rel: src}, [f"{rel}::link_seat"])
    assert len(spans) == 1 and "def link_seat(" in spans[0].source


def test_libagreement_zero_third_party_deps():
    code = (
        "import sys\n"
        "class _Block:\n"
        "    def find_spec(self, fullname, path=None, target=None):\n"
        "        if fullname.split('.')[0] in ('numpy', 'scipy', 'wn'):\n"
        "            raise ImportError(f'blocked: {fullname}')\n"
        "        return None\n"
        "sys.meta_path.insert(0, _Block())\n"
        "from lab.libagreement import GovernanceGraph, Seat, link_seat\n"
        "assert link_seat(GovernanceGraph(), Seat.BUILDER).linked_tokens == 0\n"
        "print('STDLIB_ONLY_OK')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=LAB_ROOT.parent,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "STDLIB_ONLY_OK" in proc.stdout
