# Prism 21z (0.21.0b10)

**Capped Glue: Unified Height-2 Envelope (`prism.glue.step`), Explicit Assumption Ledger, and Static AC → Requirements Trap Registry (`prism.glue.traps`).**

> **Release status:** `v0.21.0b10` (`Prism 21z`) caps the `0.21` Glue beta research series (`21b`–`21j`) into a single terminating Height-2 interface. Stable `v0.21.0` remains held until Windows qualification is completed.

## Why 21z caps the beta series

Across `21b` through `21j`, each release closed an assumption exposed by the prior release (`counts` → `finite memory` → `sequence horizon` → `source-routed cutoff` → `two-field delegation` → `joint gaps under 0 local errors` → `event alignment` → `shared witness origins`). Continuing to recurse meta-verifiers upward has no mathematical ceiling: every new parent layer introduces a slightly weaker framing prior.

Prism `21z` freezes the `21b`–`21j` primitive basis and wraps all nine engines behind a **terminating Height-2 contract**:

1. **Tier 1 (`prism.glue.step`) — Capped deterministic verifier:** Accepts any of the nine Glue methods (`plan`, `refine`, `memory`, `adapt`, `bridge`, `align`, `corroborate`, `recursive`, `delegate`) and always returns one of three verdicts:
   - `RESOLVED`: proved inside the returned **Assumption Ledger** (`assumptions`).
   - `ASK`: exact minimal next question with named source and scope.
   - `ESCALATE`: flat Height-2 jump branch naming `broken_axiom`, `witness`, `synthesis_allowed`, `halt_to_human`, and `banner` (`AMBER_REFRAME_OR_ESCALATE` or `RED_CALL_ADMIN`).
2. **Hard termination:** Authoritative contradictions (`contradiction`), fault-budget violations (`corroboration_fault_budget`), and unobservable cutoffs (`unobservable`) set `synthesis_allowed = false` and `halt_to_human = true` immediately — no agent can paper over them. Reframable gaps (`vocabulary`, `alignment`, `unconfirmed_joint_gap`, `budget`) are capped at `max_synthesis` (default `2`, max `8`), after which execution halts directly to the named human authority.
3. **Static AC → Requirements Trap Registry (`prism.glue.traps`):** Compiles 1–32 `.ac` contracts plus optional declared open decisions and intentional human-escalation outputs into a deterministic SHA-256-scoped registry lighting up every jump branch before code generation:
   - `unsettled_ac_stub` (`RED_CALL_ADMIN`): empty-space probes and declared open AC decisions (`release_ready_for_codegen = false` until zero).
   - `contradiction_guard` (`RED_CALL_ADMIN`): permanent fail-closed runtime guard per domain with a PII-safe diagnostic dump schema (`trap_id`, `domain`, `scope`, `inputs`, `broken_axiom`, `event_ids`).
   - `named_operational_escalation` (`AMBER_HUMAN_WORKFLOW`): verified intentional human workflows settled in AC.

## New surfaces

- **Python:** `prism.glue.step(request, *, peers=None, advisers=None)` and `prism.glue.traps(request)`.
- **CLI:** `prism glue step request.json` and `prism glue traps request.json`.
- **SPL Guest Toolbox:** `SPLGuestToolbox.execute("prism_glue", {"action": "step" | "traps", "request": ...})`.
- **Zero changes to `prism/ac/*`:** All prior `0.21.0a1`–`0.21.0b9` AC compilation, probing, diffing, codegen, and Double Helix behaviors remain byte-compatible.
