---
name: double-helix
description: "Run a dual-strand Prism audit requiring strictly 2 additional models (e.g., Claude + Codex via prism-mcp) to jointly inspect Code, Prompt, dynamic Acceptance Criteria (.ac), and local SHA-256-pinned datasets in conjunction with SPL. Use for high-stakes burn-down verification, prompt-to-diff blind-spot audits, and offline/SPL-ready dataset-backed reviews."
license: MIT
compatibility: "Python 3.10+ (zero core dependencies). Works with Claude Code, Cursor, Codex, Antigravity, and Sealed-Programmable Linux (SPL)."
metadata:
  author: "Sean Grady"
  version: "0.21.0b11"
  homepage: "https://prismhz.dev"
  repository: "https://github.com/seagrady22/prism"
---

# Double Helix — 2-Model Dual-Strand Audit (Code, Prompt, AC & Local Datasets)

Double Helix requires **strictly 2 distinct additional models** using **`prism-mcp`** (default: `claude` + `codex`, via `prism.tag_team --runner triad`), inspecting four coupled surfaces across the git tree in conjunction with **Sealed-Programmable Linux (`SPL`)**:

1. **Code** — git-tree orbit diff, Prism skeletons, symbol deltas, AST defect scan, and SPL execution receipts.
2. **Prompt** — 4-part Signal-Dense Prompt Contract (`prism.prompt_lint`), `--diff` vocoder excitation / unexcited waste / diff blind spots, plus optional `prism.watchdog` trajectory health.
3. **AC** — `.ac` laws, positional observations (`prism ac observations`), cross-revision burn-down matrix, and goalpost-drift detection.
4. **Local Datasets** — SHA-256-pinned local dataset caches (`.prism_hub/datasets/`) and Prism-readable JSON summaries pulled/indexed locally for fast, repeatable, airgapped SPL access.

## 1. Dual-Strand (180°) & Quad-Corner (90°) Architecture

| Mode | Models & Spacing | Primary Surfaces | Audit Question |
|---|---|---|---|
| **Double Helix (`--models 2`)** | 2 peer models circling **`180°` apart** (`0°` / `180°`, `Kuramoto R = 0`) | **Strand A (0°):** Code + AC + SPL · **Strand B (180°):** Prompt + Local Datasets + AC | Is code burning down verified AC support while antipodal skepticism checks prompt blind spots & datasets? |
| **Quad Helix (`--models 4` / `prism quad-helix`)** | 4 peer models at **`90°` corners** (`0°, 90°, 180°, 270°`, `Kuramoto R = 0`) | **0° (+X):** Code-Forward · **90° (+Y):** Prompt/Divergence · **180° (-X):** Antipode/Defects · **270° (-Y):** AC/Dataset Support | Full `I/Q` quadrature (`atan2(Q, I)`), exposing `X = 0` lateral-terminator files missed by `0°/180°` alone. |
| **Staggered Double Helix (`--stagger 1` / `prism staggered-helix`)** | **4 SPL-isolated agents** across `t-1` & `t` at **`90°` corners** (`R = 0`) | **`A0` (0°, `t-1`, blind):** M1 Before · **`B0` (90°, `t-1`, blind):** M2 Before · **`A1` (180°, `t`):** M1 After · **`B1` (270°, `t`):** M2 After | Measures 2×2 Cross-Release AC Matrix, angular precession `theta(t)-theta(t-1)`, `helical_twist`, and sliding-window reuse (`A1/B1 -> next A0/B0`). |

### Shot Angle, `±1°` Micro-Iteration & Self-Healing 90° Corridors (`--self-heal`)
- **Shot angle extraction:** Prism computes `bformat_azimuth_deg = atan2(Y, X)`, 4-surface `compass_shot_angle_deg`, and 90° `quadrature_shot_angle_deg = atan2(S(90)-S(270), S(0)-S(180))`.
- **`±1°` forward/back stepping (`--step-deg 1 --iterate-steps 4`):** Probes `-1°` back and `+1°` forward for all circling models together (rigid rotation preserving `180°`/`90°` spacing), detects exact 1° VBAP cone boundary cliffs, and applies differential `±1°` trim (`+1°` / `-1°`) if observed model shots collapse away from `180°`/`90°`.
- **Self-Healing 90° Corridors (`--self-heal --corridor-margin 5`):** Allows every agent to move **freely inside its fixed `90°` interval** (`[origin+90k, origin+90(k+1))`) to lock onto the highest-signal, lowest-overlap VBAP peak (`FREE_CORRIDOR_SEEK`), migrates colliding peers into vacant quadrants (`QUADRANT_MIGRATE`), and recovers dead/blocked slots via cross-family respawn (`RESPAWN_CROSS_FAMILY`) or dynamic aperture rebalancing (`4 -> 3` at `120°`, `3 -> 2` at `180°`).

### Hard Model-Count & Branch-Support Invariants
- Double Helix **fails closed** if fewer than **2 distinct additional models** are configured (`--partners claude,codex`, `claude,gemini`, or `codex,gemini`); Quad Helix requires 4 slots spanning `>=2` distinct model families.
- Uses **AC 0.20 `prism.ac.assess`** to separate **verified** AC support from **predicted** extrapolation, anchors branches at `git merge-base`, treats backward-compatible `default` additions as `EXPANDED_ADDITIVE`, and skips binary/oversized (`>900 KB`) assets safely.

## 2. Local Dataset Constraint (Pull Once, Access Locally & Offline)

Repeated remote dataset fetches add latency, break reproducibility, and fail inside airgapped `-nic none` SPL microVMs. Materialize and pin local datasets under `.prism_hub/datasets/` first:

```bash
# List built-in local & opt-in HTTPS presets plus materialized datasets
prism helix dataset list .

# Index zero-network local datasets (repo *.ac observations, H-16 acceptance tables, local studies)
prism helix dataset index .

# Add an explicit local reference file to the SHA-256 manifest
prism helix dataset index . --file path/to/observations.json

# Opt-in pull of public HTTPS reference datasets for fast repeated local access
prism helix dataset pull . --preset codata-2022 --preset pubchem-famous

# Custom HTTPS pull (enforces https:// only, blocks private/loopback IPs, byte cap + SHA-256)
prism helix dataset pull . --url my_cases=https://example.org/reference_cases.json

# Verify SHA-256 digests of every cached local dataset before a Double-Helix run
prism helix dataset verify .
```

- Every indexed or pulled dataset emits a **Prism-readable JSON summary** (`index.json`, `*.summary.json`, `*.observations.json`) so both peer models can inspect datasets through `prism-mcp` without violating `prism/security_gate.py` (which intentionally blocks raw `.csv`, `.parquet`, `.pdf`, `.sqlite*`, and `.env*`).

## 3. Running Double Helix (`prism double-helix`)

Default runs are **dry-run** for SPL and remote model subprocesses until `--exec-spl` / `--exec` is set:

```bash
# 1. Dry-run Double Helix across Code, Prompt, AC, and verified local datasets
prism double-helix . \
  --partners claude,codex \
  --prompt-file task_brief.md \
  --require-local-datasets \
  --spl-host "$SPL_HOST"

# 2. Pull presets on demand and run live SPL gate -> 2-model Prism Tag-Team audit
prism double-helix . \
  --partners claude,codex \
  --ac lab/cartography/laws/motion.ac \
  --prompt-file task_brief.md \
  --dataset-preset prism-ac-laws --dataset-preset codata-2022 --pull-datasets \
  --spl-host "$SPL_HOST" \
  --spl-flavor python-dev \
  --pkg-lock /path/to/host_locks/prism.lock.json \
  --exec-spl --exec

# 3. Quad Helix (4 models at 90° corners, descending down the branch, ±1° micro-iteration)
prism quad-helix . --partners claude,codex --direction down --step-deg 1 --iterate-steps 5 --prompt-file task_brief.md

# 4. Staggered Double Helix (4 dedicated SPL microVMs: A0/B0 @ t-1 0°/90° blind + A1/B1 @ t 180°/270°)
prism staggered-helix . --partners claude,codex --cpu-slots 4 --materialize-snapshots --spl-host "$SPL_HOST"

# 5. Option-A In-VM SPL Agents (zero API keys in guest RAM, virtio-serial relay to host spl_secret_proxy)
prism staggered-helix . --partners claude,codex --in-vm-agent --materialize-snapshots --pkg-lock /path/to/host_locks/prism.lock.json --spl-host "$SPL_HOST"

# 6. Retrograde Recursive Fixed-Point Helix (randomized pool: astra,sol,opus,sonnet,neon,carbon,helium)
prism recursive-helix . --pool all --max-rounds 4 --max-backtrack-depth 3 --in-vm-agent --spl-host "$SPL_HOST"

# 7. Strict CI gate + JSON output (exits 2 on goalpost drift or historical AC regressions)
prism double-helix . --prompt-file task_brief.md --require-local-datasets --strict --json
```

See `references/LOCAL_DATASETS_AND_TRIAD.md` for dataset manifest schemas, security rules, and cross-strand reconciliation checklists.
