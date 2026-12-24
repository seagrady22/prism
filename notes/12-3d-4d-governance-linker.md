# Note 12 — 3D + 4D Linker-Style Typed Governance (`libagreement`)

*Date: 2026-12-11 · Status: Lab prototype / measured on live production governance snapshot · Touches: `lab/libagreement.py`, `lab/tests/test_libagreement.py`, `prism/skeleton.py`.*

> *"Blind-skeletonizing `AGENTS.md` collapsed 141 lines into 8 headings and hid Sean's 2026-12-08 order and all judgment scars. Governance does not need lossy prose compression — it needs a linker."*

---

## 1. Why Governance Needs a Linker, Not Markdown Compression

Flat governance docs (`AGENTS.md`, `CLAUDE.md`, `docs/codebase/agreement.md`, `docs/codebase/pitfalls.md`) fail in two opposite directions:
1. **Unlinked raw reads burn Turn-1 context on dead weight:** every agent seat pays for rules meant for other seats, rules already enforced by `pytest` or hooks, rules retired by newer orders, and long historical stories that only matter on demand.
2. **Naive prose skeletonization destroys invariants:** stripping bullets down to headings strips the *why* (`JUDGMENT_SCAR`) and the exact command flags (`CLI_RECIPE`), producing hallucinated compliance.

`lab/libagreement.py` models repository governance as an immutable, typed **3D + 4D Governance Graph** (pure Python stdlib, matching `lab/libticket.py`'s frozen-dataclass functional core) compiled per seat via **link-time garbage collection (`--gc-sections`)** and an **`O(1)` virtual address space (`rule::<id>`)**.

---

## 2. 3D Space × 4D Lifecycle Architecture

```mermaid
flowchart LR
    G["GovernanceGraph<br/>3D: Seat × Enforcement × Path Globs<br/>4D: Active | GraduatedToMechanical | Superseded | ModeGated"]
    L["link_seat(graph, seat, paths, active_modes)<br/>Link-Time GC (--gc-sections)"]
    GC["GC'd (0 Turn-1 tok)<br/>Superseded · Inactive Mode<br/>Graduated/Mechanical · Other Seat/Path"]
    IMG["LinkedImage<br/>prompt_text + symtab[rule::id]"]
    D["deref(graph, rule::id)<br/>O(1) dict lookup -> full scar, cmd, verified_by, story_ref"]

    G --> L
    L --> GC
    L --> IMG
    IMG -. on demand .-> D
    G --> D
```

### Algebraic Invariants (Enforced via `Refusal`)
- **3D axes:** `Seat` (`BUILDER`, `CLAIM_OWNER`, `COORDINATOR`, `OWNER_INTERFACE`, `NON_CLAUDE`, `REVIEWER`), `Enforcement` (`JUDGMENT_SCAR`, `CLI_RECIPE`, `MECHANICAL_HOOK`, `MECHANICAL_TEST`), and optional `paths` globs.
- **4D lifecycle sum type:** `Active(born_on, incident_scar)` | `GraduatedToMechanical(promoted_on, test_or_hook)` | `Superseded(retired_on, superseded_by, reason)` | `ModeGated(mode_key, active_values)`.
- **Refusal guards (`validate_rule`, `add_rule`, transitions):**
  - `JUDGMENT_SCAR` refuses empty `because` (prevents stripping the *why*).
  - `CLI_RECIPE` refuses empty `command` (prevents flag hallucination).
  - `MECHANICAL_*` / `GraduatedToMechanical` refuses missing `verified_by` / `test_or_hook` pointer.
  - Rejects duplicate rule IDs, `Superseded` cycles (1-, 2-, and N-node), and graduating/re-superseding retired rules.
- **Telemetry → Graduation loop:** `record_telemetry` tracks `(triggers, violations)` per rule; `promotion_candidates(graph, min_violations=2)` surfaces high-violation scars ready to become tests/hooks; `graduate_to_mechanical` promotes a scar and drops its Turn-1 linked tokens strictly to **0**.

---

## 3. Measured Read-Only Benchmark on a Live Multi-Doc Governance Repo

Measured via `python -m lab.libagreement --repo-root <repo-checkout> --seat <seat>` (read-only; `tests/rule_registry.py::RULES` is AST-parsed with zero code execution):

- **Raw governance docs:** `AGENTS.md` **4,667 tok** (Part 1 alone: 2,120 tok), `CLAUDE.md` **4,094 tok** (`AGENTS.md + CLAUDE.md` = **8,761 tok**), `docs/codebase/agreement.md` **12,847 tok**, `docs/codebase/pitfalls.md` **22,252 tok** (4-doc total: **43,860 tok**).
- **Imported `GovernanceGraph`:** **213 typed rules** (`64 agents`, `44 claude`, `105 pitfall`; raw rendered graph: **38,336 tok**; deterministic `graph_sha256: d680dd17e6b05799`):
  - **114 `GraduatedToMechanical` (`MECHANICAL_TEST`)** — every 100% test-held rule (`no_test == ""`) in `tests/rule_registry.py`.
  - **98 `Active`** (`80 JUDGMENT_SCAR`, `18 CLI_RECIPE`) — intentionally keeps **24 partially-tested rules** (`tests` + non-empty `no_test`) live so untested human-judgment halves are never silently GC'd.
  - **1 `Superseded`** — `claude::keep-the-backlog-moving`, automatically caught as live stale drift in `CLAUDE.md` against `docs/codebase/agreement.md`'s 2026-12-11 `What this replaces` record.

| Target Seat / Path Slice | Linked / 213 | GC'd | Linked Tok | vs. Full Graph (38,336 tok) | vs. `AGENTS+CLAUDE` (8,761 tok) |
|---|---:|---:|---:|---:|---:|
| `BUILDER` (mechanical GC **off**) | 165 | 48 | 9,164 | 76.1% (4.18×) | −4.6% (0.96×) |
| **`BUILDER` (default GC)** | **51** | **162** | **3,166** | **91.7% (12.11×)** | **63.9% (2.77×)** |
| `BUILDER` @ `ui/app/page.tsx` | 41 | 172 | 2,525 | 93.4% (15.18×) | 71.2% (3.47×) |
| `BUILDER` @ `app/billing/usage.py` | 44 | 169 | 2,692 | 93.0% (14.24×) | 69.3% (3.25×) |
| `BUILDER` @ `api/routers/rows.py` | 46 | 167 | 2,862 | 92.5% (13.39×) | 67.3% (3.06×) |
| `REVIEWER` | 41 | 172 | 2,576 | 93.3% (14.88×) | 70.6% (3.40×) |
| `OWNER_INTERFACE` | 66 | 147 | 3,630 | 90.5% (10.56×) | 58.6% (2.41×) |
| `COORDINATOR` | 75 | 138 | 4,124 | 89.2% (9.30×) | 52.9% (2.12×) |
| `CLAIM_OWNER` | 71 | 142 | 4,187 | 89.1% (9.16×) | 52.2% (2.09×) |
| `NON_CLAUDE` | 98 | 115 | 5,603 | 85.4% (6.84×) | 36.0% (1.56×) |

- **Mechanical GC contribution:** on `Seat.BUILDER`, eliminating the 114 test-held rules alone cuts **5,998 tok (65.5%)** (`9,164 → 3,166 tok`) while leaving every rule `O(1)` dereferenceable via `deref(graph, "rule::<id>")`.
- **Self-compression via `prism.skeleton` (`lab/libagreement.py`, 429 lines, 61 events):**
  - Default multiband rack: **7,323 → 2,224 tok (3.29×)**.
  - Sidechain ducking (`sidechain_key_ids=["lab/libagreement.py::link_seat"]`): **7,323 → 1,668 tok (4.39×)** with lossless span hydration.

---

## 4. Open Leads & Falsification

1. **Over-GC falsification:** If a `GraduatedToMechanical` rule's pytest scan has an unpinned gap, hiding it on Turn 1 relies on `no_test` being faithfully recorded in `rule_registry.py`. *Mitigation:* partial rules (`no_test != ""`) stay `Active`, and `record_telemetry` + `promotion_candidates` close the loop on real violations.
2. **MCP integration lead:** Exposing `prism_agreement_link(seat, paths)` + `prism_agreement_deref(addr)` behind `prism.mcp_server` would let Turn-1 builders pull a ~2.5k–3.2k-token compiled seat image and `O(1)` deref stories on demand without touching `AGENTS.md` or `docs/codebase/agreement.md` raw.
