---
name: prism-xray
description: "Run zero-dependency static codebase and AI-stack X-Rays on CPU: measure token compression, find import dependency cycles and weakest cut edges, flag untested high-degree hubs, detect LLM eval/dataset pipeline scars, and catch lying or drifted function names via Name-vs-Prime Phase Delta. Use when onboarding onto a repo, auditing architecture or CI health, reviewing AI/LLM eval or data code, or running bias-free blind code reviews."
license: MIT
compatibility: "Python 3.10+ (zero core dependencies). Works with Claude Code, Cursor, Codex, Antigravity, Windsurf, and any MCP or SKILL.md agent."
metadata:
  author: "Sean Grady"
  version: "0.21.0b11"
  homepage: "https://prismhz.dev"
  repository: "https://github.com/seagrady22/prism"
---

# Prism X-Ray — Repo Architecture, AI-Stack Scars & Phase-Delta Audits

Run deterministic, zero-dependency static audits locally on CPU (no LLM calls, no code leaves your machine). Treat every heuristic finding as a high-signal lead—always read or hydrate the exact lines before declaring a confirmed bug.

## 1. Core Audit Workflows

### A. 60-Second Repo X-Ray (`prism xray`)
Profile token compressibility, dependency cycles (with weakest edge to cut), untested architectural hubs, and risky code patterns:

```bash
prism xray .                          # Default 400-file sample
prism xray . --max-files 1000 --json  # Deeper machine-readable scan
prism xray . --fail-on-critical       # CI gate (exits 1 on critical scar)
```

### B. LLM Eval & Dataset Pipeline Audit (`prism xray --llm`)
Force specialized AI-stack scanners (unsafe `eval()`/`exec()` graders, saturated benchmark configs, PII regex bugs, provenance gaps):

```bash
prism xray . --llm
prism xray . --llm --json --fail-on-critical
```

### C. Name-vs-Prime Phase Delta (`prism phase-delta`)
Compare each symbol's name prior against its alpha-normalized blind body (`0-90 deg` phase delta) to surface lying, misleading, or stale function names:

```bash
prism phase-delta src/ --top 25
prism phase-delta src/ --min-delta 45 --json
prism phase-delta src/ --fail-on-lie
```

### D. Bias-Free Blind Code Review (`prism skeleton --blind`)
Strip file and symbol names into address-only form (`@F0`, `L1-L12`, `f0`, `v0`) so audits evaluate control flow cold without confirmation bias:

```bash
prism skeleton src/ --blind
```

### E. Cold Task File Focus (`prism focus`)
Rank the top-K files for a bug report or feature query using BM25 + import graph + sibling + git co-change signals:

```bash
prism focus . --task "fix token cache invalidation on partial write" --top-k 8
```

## 2. MCP Equivalent (`prism_spectrum` & `prism_skeleton`)

If `prism-mcp` is connected, run the same audits directly via tool calls:
- `prism_spectrum(paths=["."], audit="xray")` — repo compression, cycles, untested hubs, scars.
- `prism_spectrum(paths=["."], audit="llm")` — AI/LLM eval & dataset scar scan.
- `prism_spectrum(paths=["src/"], audit="phase_delta")` — lying/drifted name audit.
- `prism_skeleton(paths=["src/"], blind=true)` — address-only blind code map.
- Always follow any finding with `prism_hydrate(path=..., lines=[...])` (or ranged `Read`) to verify exact code before filing an issue or writing a fix.

## 3. Install & Verification Rules

- **Install:** `pip install "prism-tokens @ git+https://github.com/seagrady22/prism.git"` (or `uvx --from "git+https://github.com/seagrady22/prism.git" prism xray .`). Once published on PyPI: `uvx --from prism-tokens prism xray .`.
- **Verification discipline:** See `references/XRAY_WORKFLOWS.md` for triage checklists, CI recipes, and false-positive filtering steps. Never report an X-Ray heuristic as a confirmed vulnerability without reading the cited file and line range first.
