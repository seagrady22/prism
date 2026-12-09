---
name: prism
description: "Pre-LLM token compression (Multiband + Sidechain Token Skeletons, lossless span hydration, 12-band SE EQ) and minimal-node dispatch via Prism Hub. Activate when the user mentions prism, asks to compress/skeletonize files before reading, benchmark token savings, or dispatch minimal Claude/Antigravity nodes."
---

# `/prism` — Token Skeletons, Sidechain Focus & Minimal-Node Dispatch

Keep every prompt lean: **reason on the Token Skeleton first, hydrate exact spans only when editing, and treat user visual/positional pointers as bias-free focus coordinates.**

## 1. Pre-Compress Before Reading Raw Files

When given a set of Python or Markdown files for a task, compress them locally (zero LLM tokens) before opening full file bodies:

- **Multiband Skeleton:** `prism.skeleton.extract_python_skeleton` / `extract_markdown_skeleton` → `compress_skeleton(events)` → `render_skeleton(comp, sources)`.
- **Sidechain Ducking (Focus Pointer):** When the user points at a specific symbol, error, or visual anomaly, pass `sidechain_key_ids=[event_id]` so that key stays `[full]` while surrounding bands duck to 1-line addresses.
  - Treat positional cues as **bias-free spatial impulses**: focus full attention at that coordinate without inventing or confirming unverified hypotheses.
- **Exact Lossless Hydration:** Before editing any stubbed symbol, call `prism.skeleton.hydrate_spans(events, sources, [event_id])` to pull the exact raw lines—never guess missing lines from a stub.

## 1a. Live Agent Knobs & Optimization Telemetry (`prism.knobs`)

You have direct access to Prism's 12-band EQ, ADSR phase, sidechain ducking, and hydration knobs—and every adjustment is logged (metadata only, zero raw source) so we can mine what optimization patterns actually win:

- `python3 -m prism.knobs turn --session <ID> --agent claude|ag --files ... [--problem "..."] [--phase attack|decay|sustain|release] [--tier high|mid|fast] [--eq DEVOPS=0.0 UNIT=1.5] [--duck <event_id>] [--escalate <failure_id>] [--cue <event_id> --intuition "..."]`
- `python3 -m prism.knobs hydrate --session <ID> --agent claude|ag --files ... --ids <event_id>` *(logs exact band over-compression misses)*
- `python3 -m prism.knobs outcome --session <ID> --agent claude|ag --status done|error|waiting_input --solution "..." [--intuition "..."]`
- `python3 -m prism.knobs analyze` / `review --sort saved|ratio|compute|intuition|hydrations|moves|recent [--only-human]` *(mines band tuning, U-curve `high -> fast -> high` compute units, cross-family skeptic coverage, and sortable Problem/Solution/Intuition history)*

## 2. Minimal-Node Orchestration (`prism.hub`)

Use the local HTTP/JSON broker (`python3 -m prism.hub`) when coordinating multi-step or cross-agent slices:

- `python3 -m prism.hub hyper --repo <repo> --out <repo>/.prism_hub/launch_hyper.sh` — generate the mouse-enabled Hyper/tmux Control Deck (auto-selects Rust `hub-rs` or Python backend via `--backend auto`).
- `add <ID> "<title>" --agent claude|ag|ag-sdk --files ...` — pre-compresses files and attaches 1-hop `--links-to` neighbor `found` notes.
- `duck <ID> <event_id>` — fire sidechain ducking on a live node.
- `dispatch <ID> [--pane | --dry-run]` — wake a fresh ephemeral worker context (`<= 350k` lifetime).
- `ASK: <question>` — if blocked on a human call, emit one crisp `ASK:` line and stop; `answer <ID> "<reply>"` injects the decision with sidechain priority.

## 3. Clean Consumer Boundary & Model Compatibility

- **Harness & model agnostic:** Works identically in Claude Code (Opus / Sonnet / Haiku—never hardcode model version strings so upgrades like newer Opus releases drop in automatically) and Google Antigravity (Desktop & `agy` CLI).
- Consuming repositories import `prism` as an external library/CLI (`prism-tokens` or `PRISM_ROOT`)—never copy-paste Prism's compression engine into downstream repos.
- Report real measured compression numbers (`raw -> pkt`, ratio, hydrated spans); never extrapolate unmeasured token savings.
