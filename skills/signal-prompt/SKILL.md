---
name: signal-prompt
description: "Write, tighten, and lint coding-agent prompts, ticket briefs, subagent handoffs, and compact decision cards using the 4-part Signal-Dense Prompt Contract (Anchor, Passband, Boundary Invariants, De-Esser), backed by Prism's zero-dependency prompt linter (`python3 -m prism.prompt_lint`) and trajectory watchdog (`python3 -m prism.watchdog`). Use when drafting or rewriting task prompts, tightening ticket specs, preventing agent rabbit holes, or auditing prompt-to-diff truth."
license: MIT
compatibility: "Python 3.10+ (zero core dependencies) for optional CLI linting/watchdog; the 4-part contract works in any LLM or coding agent with zero tooling."
metadata:
  author: "Sean Grady"
  version: "0.21.0b10"
  homepage: "https://prismhz.dev"
  repository: "https://github.com/seagrady22/prism"
---

# Signal-Prompt — 4-Part Signal-Dense Prompt Contract & Pre-Flight Linter

Cut prompt bloat and multi-turn cache waste while raising patch accuracy. Backed by Prism's zero-dependency `prism.prompt_lint` and `prism.watchdog` tools (and validated on `82,745` public rows across SWE-bench, SWE-smith, WildChat-1M, and LMArena-140k; see `references/CONTRACT_BENCHMARKS.md`).

## 1. The 4-Part Signal-Dense Prompt Contract

Before sending a non-trivial task prompt, ticket brief, or subagent delegation, fill all four slots:

| Slot | Role | Target Budget | Required Signal |
|---|---|---:|---|
| **1. Surface & Anchor** | Sidechain Key | `10-25` tok | Exact repo/tool surface + `1-5` file paths and public `` `symbol` `` / interface names |
| **2. Outcome + Check** | Passband | `20-60` tok | Verifiable `Done when:` condition on real data or an exact test/gate command |
| **3. Boundary Invariants** | Stopband | `20-50` tok | Explicit edge-case & scope bounds (positive or negative: `Preserve ...`, `Count each ... once`, `Only touch ...`, `Never ...`) |
| **4. Output / Escalation Cap** | De-Esser | `5-10` tok | Reply length cap (e.g., `<= 6 lines`) or escalation format (`3 options + recommended pick`) |

### Four Empirically Proven Rules
- **Explicit semantics beat negative syntax:** Stating exact accounting/state boundaries clearly in positive phrasing matches or beats `"Never ..."` lists in turns and cache reads.
- **Respect the Kolmogorov clarity floor:** Never compress multi-file coupled invariants into telegraphic shorthand. Target `~50-80` tokens for 1-file tasks and `~240-330` tokens for 5-file coupled specs—over-compressing destroys clarity and triggers massive extra read turns.
- **Name public interface Anchors:** Explicitly naming public functions, CLI flags, or schema keys preserves contract compliance across turns and model families.
- **Cap reply verbosity (De-Esser):** An explicit output cap curtails boilerplate expansion without hurting solution depth.

## 2. Deterministic Pre-Flight Linter (`prism.prompt_lint`)

Install Prism (`pip install "prism-tokens @ git+https://github.com/seagrady22/prism.git"`) or run from a local checkout:

```bash
# Lint an inline prompt
python3 -m prism.prompt_lint "<prompt text>"

# Lint a ticket brief or prompt file (--strict exits 2 if score < 65)
python3 -m prism.prompt_lint --file task.md --strict

# Post-mortem truth audit comparing a prompt against its landed git diff
python3 -m prism.prompt_lint --file task.md --diff landed.diff

# Audit stop-invariant survival after compressing a prompt
python3 -m prism.prompt_lint --file task.md --compressed task_short.md

# Lint a compact <=55-token 3-option human decision card
python3 -m prism.prompt_lint --file decision.md --card --max-card-tokens 55
```

## 3. Agent -> Human Decision Call Contract (`<= 55` Tokens)

When blocked on a genuine owner decision (not reversible implementation forks):
1. Batch related decisions rather than flooding binary yes/no interrupts.
2. Present **3 options (`Approve / Reject / Refine`)** instead of open-ended ambiguity.
3. Lead with your **recommended pick + 1-line rationale (`<= 15` tok)**.
4. Keep the full decision card `<= 55` tokens with zero secrets or sensitive data.

## 4. Rabbit-Hole Watchdog & 6-Line State-Packet Reset

Detect stuck loops in saved agent trajectories (`[{role, content}, ...]`) with `prism.watchdog`:

```bash
python3 -m prism.watchdog trajectory.json --max-turns 30 --max-stuck 2 --min-novelty 0.22 --json
```

- **Checkpoint gate:** Never force-reset during a healthy zero-diff read phase (`git diff == 0` and rolling novelty healthy). Trigger a reset only after edits exist (`diff != 0`), a real stall fires (`stuck >= 2` or novelty drops), or a hard ceiling (`1.5x` turn cap) hits.
- **6-line State-Packet Reset:** When resetting a stuck session, hand off exactly 6 concrete lines (`Goal`, `Verified` edits/findings, `Files`, `Blocker`, `Bounds`, `Next`) alongside a proportional Prism skeleton (`8x-30x` compression, `1,400-5,000` tokens—never linear `<1,000`-token truncation on multi-file clusters).
- **Delta memory updates:** Keep one frozen baseline and append delta-only lines (`NEW`, `CHANGED`, `CLOSED`) rather than rewriting unchanged lists every turn.
