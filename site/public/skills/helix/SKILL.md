---
name: helix
description: "Rotate chronologically around a git tree, diffing code creation against dynamic Prism acceptance criteria (.ac) with 1 additional Prism Tag-Team model in conjunction with Sealed-Programmable Linux (SPL). Use to measure burn-down against moving AC, separate code progress from scope expansion or goalpost loosening, and gate reviews behind airgapped SPL execution."
license: MIT
compatibility: "Python 3.10+ (zero core dependencies). Works with Claude Code, Cursor, Codex, Antigravity, and Sealed-Programmable Linux (SPL)."
metadata:
  author: "Sean Grady"
  version: "0.21.0b11"
  homepage: "https://prismhz.dev"
  repository: "https://github.com/seagrady22/prism"
---

# Helix — Git-Tree Rotation, Dynamic AC Burn-Down & SPL Tag-Team

Rotate across a git tree (`HEAD~N..HEAD`, tag series, commit list, or working tree) with **1 additional Prism Tag-Team model** (`claude`, `codex`, or `gemini` over `prism-mcp`) in conjunction with **Sealed-Programmable Linux (`SPL`)** to prove whether **code is burning down dynamic acceptance criteria (`.ac`)** or **AC is moving / loosening**.

For **2 additional models** inspecting Code, Prompt, AC, and local datasets together, use the companion **`double-helix`** skill (`prism double-helix`).

## 1. The Core Question: Is AC Moving or Is Code Being Created?

Every turn `r_{i-1} -> r_i` around the git tree separates two orthogonal motion vectors and scores each revision against BOTH its own contemporaneous AC and the latest `HEAD` AC ceiling:

| Quadrant | Code Motion | AC Motion | Meaning (Burn-Down Read) |
|---|---|---|---|
| `CODE_BURN_DOWN` | Changed (`+LOC` / `+symbols` / tests) | Frozen (`0` AC record delta) | Genuine implementation output burning down fixed AC. |
| `CODE_PRE_AC` | Changed | No `.ac` files yet (`NO_AC`) | Pre-contract code work before any `.ac` support exists on the branch. |
| `AC_EXPANDING` | Static (`0` code/test files) | Additive (`+laws`, `+records`, or backward-compatible `+default`) | Dynamic AC ceiling grew; branch support reinforced without dropping prior expectations. |
| `CO_EVOLVING` | Changed | Additive | Code and AC evolved together; verify via Tag-Team + SPL. |
| `AC_GOALPOST_SHIFT` | Static | Removed or altered expectations/defaults | **Warning:** AC loosened or rewrote earlier expectations. |
| `CO_EVOLVING_GOALPOST_RISK` | Changed | Removed or altered expectations/defaults | **High risk:** Code and AC shifted together while dropping/rewriting prior cases; inspect for goalpost moving. |
| `CODE_CHURN_NO_BURN` | Changed (no net creation/burn) | Frozen | Refactors/deletions without advancing AC burn-down. |
| `IDLE` | Static | Frozen | Docs/assets/chore/metadata turn. |

## 2. Helix Geometry: 180° Circling, 90° Corners, Shot Angle & `±1°` Stepping

To guarantee a real helix (and prevent two models from collapsing onto shared blind spots):
- **2-Model Circling (`180°` antipodal):** Places models at `theta` and `theta + 180°` (`Kuramoto R = 0.0`), advancing axially `--direction up` (`merge-base -> HEAD`) or `--direction down` (`HEAD -> merge-base`) with pitch `--pitch-deg` per turn.
- **4-Model Corners (`90°` quadrature):** `prism quad-helix` (or `prism double-helix --models 4`) places 4 models at `0°, 90°, 180°, 270°`, exposing Prism's `X = 0` lateral terminator (`±90°` VBAP cone lift) and enabling full `I/Q` quadrature shot demodulation `atan2(S(90)-S(270), S(0)-S(180))`.
- **Shot Angle & `±1°` Micro-Iteration:** Extracts the branch shot angle from Prism B-Format `(W, X, Y, Z)` + 4-surface `(I, Q)` compass + 90° quadrature, then probes `-1°` back and `+1°` forward (`--step-deg 1 --iterate-steps 4`) on CPU for all models together (rigid rotation preserving `180°`/`90°` + exact 1° VBAP cone boundary cliffs + differential trim if observed shots drift).

## 3. Primary Command (`prism helix`) in Conjunction with SPL

Default runs are **read-only and dry-run** (zero remote model subprocesses or SPL VMs launched until `--exec-spl` / `--exec` is set):

```bash
# 1. Dry-run git-tree orbit + dynamic AC burn-down + SPL plan + 1-partner Tag-Team plan
prism helix . --partner claude --max-commits 8 --spl-host "$SPL_HOST"

# 2. Pin explicit .ac files, revision range, and host-only /opt/prism-pkg lockfile
prism helix . \
  --ac lab/cartography/laws/pitch.ac \
  --rev-range v0.18.1..HEAD \
  --partner codex \
  --spl-host "$SPL_HOST" \
  --spl-flavor python-dev \
  --pkg-lock /path/to/host_locks/prism.lock.json

# 3. Execute SPL gate first (fail-closed) -> verify-ledger -> dispatch 1 Tag-Team partner
prism helix . --partner claude --spl-host "$SPL_HOST" --exec-spl --exec

# 4. Staggered before/after Single Helix (2 dedicated SPL microVMs: S0 @ t-1 0° blind + S1 @ t 180°)
prism helix . --partner claude --stagger 1 --spl-per-agent --cpu-slots 4 --spl-host "$SPL_HOST"

# 5. Option-A In-VM SPL Agent (python3 -m prism.spl_agent over virtio-serial secret proxy, zero keys in guest RAM)
prism helix . --partner claude --stagger 1 --in-vm-agent --materialize-snapshots --spl-host "$SPL_HOST"

# 6. Retrograde Recursive Fixed-Point Helix (random cross-family pool, blind A/B -> pipe -> t-1 90°/270° causal cone)
prism recursive-helix . --pool all --max-rounds 4 --max-backtrack-depth 3 --spl-host "$SPL_HOST"
prism helix stats .

# 7. CI strict gate (exits 2 on goalpost drift or historical AC regressions)
prism helix . --max-commits 10 --strict --json
```

### Single-Helix Model & Per-Agent SPL Rules
- **Exactly 1 additional model:** `--partner claude | codex | gemini`.
- Passing `triad` or multiple partners is rejected fail-closed; switch to `prism double-helix` or `prism staggered-helix` when 2 additional models are required.
- **`--spl-per-agent` / `--stagger 1`:** spawns **1 isolated SPL microVM per agent slot** in parallel (`--cpu-slots`), exports TarSlip-safe per-revision snapshots (`before_<sha>` / `after_<sha>`), keeps `t-1` slots strictly hindsight-blind, and halts fail-closed (`SPL_POOL_GATE`, `0` LLM tokens) if any slot or `verify-ledger` fails.
- **`--in-vm-agent`:** runs Prism's zero-dep in-VM agent (`python3 -m prism.spl_agent`) inside each `-nic none` microVM using only a revocable `SPL_DUMMY_KEY_DO_NOT_USE_*` token over a `virtio-serial` (`SPL-PROXY-FRAME-V1`) relay to host `spl_secret_proxy.py`.

## 4. Closed-Loop SPL Execution Gate

Helix runs in conjunction with `spl_host_v2.py` (`sealed-programmable-linux`) so untrusted or evolving code never grades its own homework:

1. **Measure the git orbit locally** (`prism helix ...`): compute Code delta (git numstat + Prism skeleton symbol delta + AST defects) vs. Dynamic AC delta (`prism ac parse/combine/compile_release/score`).
2. **Gate inside airgapped SPL** (`run-job` with `--flavor python-dev|oss-untrusted`, `-nic none`, zero API keys in guest RAM, Live Prism DRAM witness + `verify-ledger`). If `--pkg-lock` is set, it **must live strictly outside `--root`**.
3. **Fail closed before spending LLM tokens:** if SPL exits non-zero (`1` security block, `2` workload fail) or `verify-ledger` fails, Helix halts immediately with `0` Tag-Team tokens spent.
4. **Dispatch 1 Tag-Team model over confined `prism-mcp`:** pass the compressed burn-down packet + SPL receipt to the partner model to confirm `motion`, `goalpost_integrity(INTACT|DRIFT)`, `next_distinguishing_case`, and `verdict(HOLDS|FAULT)`.

## 5. Direct AC 0.20 & Recovery Commands

When Helix separates `verified` support from `predicted` extrapolation (`prism.ac.assess`), inspect or recover `.ac` laws directly (see `references/HELIX_SPL_WORKFLOW.md`):

```bash
prism ac check path/to/domain.ac
prism ac observations path/to/domain.ac
prism ac matrix path/to/domain.ac --json
prism ac run path/to/domain.ac '{"step":-13}' --explain
prism ac learn path/to/domain.ac --base 1 --evidence observations.json --output candidate_dir
```
