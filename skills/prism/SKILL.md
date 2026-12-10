---
name: prism
description: "Pre-LLM token compression (Multiband + Sidechain Token Skeletons, lossless span hydration, 12-band SE EQ) and minimal-node dispatch via Prism Hub. Activate when the user mentions prism, asks to compress/skeletonize files before reading, benchmark token savings, or dispatch minimal Claude/Antigravity nodes."
---

# `/prism` — Token Skeletons, Sidechain Focus & Minimal-Node Dispatch

Keep every prompt lean: **reason on the Token Skeleton first, hydrate exact spans only when editing, and treat user visual/positional pointers as bias-free focus coordinates.**

## 1. Pre-Compress Before Reading Raw Files

When given code (`.py`, `.ts`/`.tsx`/`.js`/`.jsx`, `.rs`, `.sql`) or Markdown files for a task, compress them locally (zero LLM tokens, pure Python stdlib) before opening full file bodies:

- **CLI Quick Skeleton:** `python3 -m prism <files or folders> [--task "..."] [--key <event_id>] [--focus <event_id>]`.
- **Frozen-Prefix KV-Cache Session:** Use `prism.FrozenPrefixSession(events, sources, sidechain_key_ids=..., task=...)` → `turn_one()` → `append_delta(hydrate_ids=..., focus_cue_ids=..., note=...)` so Turn-1 bytes stay 100% cache-intact (`0.10×` read) and 1-hop call-graph neighbors stay protected at `[stub]`. Call `reset_prefix(...)` only across phase/model switches.
- **Sidechain Ducking (Focus Pointer):** Pass `sidechain_key_ids=[event_id]` so that key stays `[full]` while surrounding bands duck to 1-line addresses.
  - Treat positional cues as **bias-free spatial impulses**: focus full attention at that coordinate without inventing or confirming unverified hypotheses.
- **Exact Lossless Hydration:** Before editing any stubbed symbol, call `prism.skeleton.hydrate_spans(events, sources, [event_id])` to pull the exact raw lines—never guess missing lines from a stub.

## 1a. Live Agent Knobs & Optimization Telemetry (`lab.knobs`)

You have direct access to Prism's 12-band EQ, ADSR phase, U-curve tier routing, mechanical gates, sidechain ducking, and hydration knobs—and every adjustment is logged (metadata only, zero raw source, `0600` private permissions) so we can mine what optimization patterns actually win:

- `python3 -m lab.knobs turn --session <ID> --agent claude|ag --files ... [--problem "..."] [--phase attack|decay|sustain|release] [--risk-preset auto|lean_pocket|seam_shield|decompressed_focus|surgical_duck] [--tier high|mid|fast] [--eq DEVOPS=0.0 UNIT=1.5] [--duck <event_id>] [--escalate <failure_id>] [--cue <event_id> --intuition "..."]`
- `python3 -m lab.knobs risk --files ... [--rework-mult 6.0] [--ringing]` *(12-pole rework risk check + compares `lean_pocket`, `seam_shield`, `decompressed_focus`, and `surgical_duck` before compressing blindly)*
- `python3 -m lab.knobs hydrate --session <ID> --agent claude|ag --files ... --ids <event_id>` *(logs exact band over-compression misses)*
- `python3 -m lab.knobs gate --session <ID> --agent claude|ag -- pytest -q` *(runs real local mechanical gate and records verdict)*
- `python3 -m lab.knobs outcome --session <ID> --agent claude|ag --status done|error|waiting_input --solution "..." [--intuition "..."]`
- `python3 -m lab.knobs analyze` / `review --sort saved|ratio|compute|intuition|hydrations|moves|recent [--only-human]` *(mines band tuning, U-curve compute units, over-compression tax, and sortable Problem/Solution/Intuition history)*

## 2. Minimal-Node Orchestration (`prism.hub`)

Use the local HTTP/JSON broker (`python3 -m prism.hub`) when coordinating multi-step or cross-agent slices:

- `python3 -m prism.hub hyper --repo <repo> --out <repo>/.prism_hub/launch_hyper.sh` — generate the mouse-enabled Hyper/tmux Control Deck.
- `add <ID> "<title>" --agent claude|ag|ag-sdk --files ...` — pre-compresses files and attaches 1-hop `--links-to` neighbor `found` notes.
- `duck <ID> <event_id>` — fire sidechain ducking on a live node.
- `dispatch <ID> [--pane | --dry-run]` — wake a fresh ephemeral worker context (`<= 350k` lifetime).
- `ASK: <question>` — if blocked on a human call, emit one crisp `ASK:` line and stop; `answer <ID> "<reply>"` injects the decision with sidechain priority.

## 3. Clean Consumer Boundary & Model Compatibility

- **Harness & model agnostic:** Works identically in Claude Code (Opus / Sonnet / Haiku—never hardcode model version strings so upgrades like newer Opus releases drop in automatically) and Google Antigravity (Desktop & `agy` CLI).
- Consuming repositories import `prism` as an external library/CLI (`prism-tokens` or `PRISM_ROOT`)—never copy-paste Prism's compression engine into downstream repos.
- Report real measured compression numbers (`raw -> pkt`, ratio, hydrated spans); never extrapolate unmeasured token savings.
