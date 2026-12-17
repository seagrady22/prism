# Architecture Between Agents and MCP

> **Navigation:** [Docs Hub](README.md) · [How Prism Works](how-prism-works.md) · [Operator Runbook](running-and-working-with-prism.md) · [SPL Dual-Kernel Integration](SPL_INTEGRATION.md) · [Math & Binning](binning-and-mathematics.md) · [ASCII Fluid Lab](ascii-fluid-generator.md) · [Why C++ & Benchmarks](cpp-and-benchmarks.md) · [Glossary](glossary.md) · [Roadmap](ROADMAP.md)

Prism sits **in front of** your LLM coding agents (Claude Code, Antigravity/Gemini, Codex, Cursor, or custom SDK workers) on the local CPU. Its job is to turn giant repositories, multi-turn transcripts, and multi-agent handoffs into **compact, verifiable, cache-stable packets** without locking you into a single model vendor or exposing an insecure local daemon.

> **Execution Sandbox Companion:** When agents execute untrusted repositories, tests, or generated patches, Prism pairs with **[Sealed-Programmable Linux (`SPL`)](SPL_INTEGRATION.md)** (`prism-linux-test`) — airgapped dual-kernel ARM64 microVMs (`spl-linux` Kernel A + `#![no_std]` Rust `spl-witness` Kernel B + 9-page `Live Prism` physical DRAM checks + zero guest API keys) gated by default `--runner triad` (Gemini + Claude + GPT-6.3 Astra) reviews.

This document explains how the layers fit together — clearly separating **what is shipped today** from **the planned native MCP transport (`LEARN-03` & `LEARN-12`)**.

---

## 1. The Clean Split: Zero-Dependency Core vs. Research Lab

Prism deliberately enforces a one-way dependency boundary: `lab/` may import from `prism/`, but **`prism/` may never import from `lab/` or any third-party package**. CI enforces this via [`tests/test_zero_deps.py`](../tests/test_zero_deps.py).

```mermaid
flowchart TD
    subgraph CORE["prism/ — Zero-Dependency Product Core (Python 3.10+ Stdlib Only)"]
        BN["prism/bands.py<br/>12-Band SE Rack & Multiband Formula"]
        SK["prism/skeleton.py<br/>Polyglot AST/Regex Extractors, Warm Contours,<br/>1-Hop Call Guards & FrozenPrefixSession"]
        HB["prism/hub.py<br/>Hardened Loopback HTTP Broker<br/>& Hyper/tmux Control Deck"]
        MCP["prism/mcp.py [PLANNED: LEARN-03]<br/>Pure-Stdlib JSON-RPC 2.0 Stdio MCP<br/>(locate / core profiles + SHA-256 dedup)"]
        BN --> SK --> HB
        SK -. "Wave 1" .-> MCP
    end

    subgraph LAB["lab/ — Optional Research & Telemetry Sandbox (NumPy)"]
        SP["lab/spectrum.py<br/>4/7/12-Band FFT & R_rework Risk"]
        EN["lab/envelope.py<br/>ADSR, Sidechain, Soft-Knee & Pump Grooves"]
        KN["lab/knobs.py<br/>Knob Deck, U-Curve Routing & JSONL Leaderboard"]
        FL["lab/fluid.py<br/>Truecolor Navier-Stokes ASCII Fluid Lab"]
        SP --> KN
        EN --> KN
        SP --> FL
        EN --> FL
    end

    SK -. "Read-only input to" .-> KN
    SK -. "Visualized by" .-> FL
```

Why this split matters for agent tooling:
- Any agent host (local laptop, CI runner, isolated container, fresh worktree) can run `prism/` with **bare Python 3.10+** — zero `pip` wheel compilation, zero native binary mismatch, and minimal supply-chain surface.
- Signal-processing experiments (FFT spectroscopy, fluid physics, WordNet Laplacians) iterate fast inside `lab/` without bloating the core tool agents call every turn.

---

## 2. Shipped Today: How Agents Talk to Prism

Today, agents work with Prism through three complementary, production-tested surfaces:

### Surface A: Direct CLI + `/prism` Skill ([`skills/prism/SKILL.md`](../skills/prism/SKILL.md))

Both **Claude Code** and **Antigravity** load the model-agnostic `/prism` skill. Before pulling raw folders into context, an agent runs:
1. `python3 -m prism <paths> --task "<goal>" [--warmth 0.55]` to build a compressed map (`4×–8×` smaller).
2. `lab.knobs risk --files ...` (when `lab/` is installed) to check $R_{\text{rework}}$ before choosing aggressive compression.
3. Exact-span hydration (reading only `start_line..end_line` of the 1–3 symbols it actually needs to edit).

### Surface B: Byte-Locked Multi-Turn Context (`FrozenPrefixSession`)

```mermaid
sequenceDiagram
    participant Repo as Local Repo Files
    participant Prism as Prism Core (CPU, 0 LLM cost)
    participant Agent as Coding Agent / LLM
    participant Cache as Provider KV Prompt Cache

    Repo->>Prism: Extract polyglot SkeletonEvents + 1-hop call edges
    Prism->>Agent: Turn 1: Byte-Frozen Skeleton Prefix (prefix_sha256 locked)
    Agent->>Cache: Cache Write (1.25x once)
    Agent-->>Prism: Request exact event_ids to edit
    Prism->>Agent: Turn 2: Append-Only +HYDRATE exact lines at tail
    Note over Agent,Cache: Bytes 0..len(prefix) identical -> 0.10x KV Cache Read!
    Agent->>Repo: Edit code & run mechanical gate (pytest / compiler)
```

Because `FrozenPrefixSession` locks bytes `0..len(prefix)` and appends deduplicated `+HYDRATE`, `+FOCUS_CUE`, and `+DELTA_NOTE` blocks strictly to the tail, provider KV caches stay warm across turns (measured **`9.67×`** cached-equivalent cost win on Turn 2 over naive skeleton re-rendering).

### Surface C: Local Node Broker (`prism/hub.py`) & Blue-Team Security Model

When coordinating multiple local workers (`claude`, `ag`, `ag-sdk`) on a workstation, [`prism/hub.py`](../prism/hub.py) acts as a **local loopback broker** with a single `prism>` Control Deck:

```mermaid
flowchart LR
    OP["Human Operator<br/>prism> Control Deck / Hyper"] <--> HUB["prism.hub (127.0.0.1)<br/>0600 Bearer Token"]
    HUB -- "Minimal Node Packet<br/>(Sidechain Ducked)" --> W1["Worker 1<br/>(Claude Code CLI)"]
    HUB -- "Minimal Node Packet<br/>(Sidechain Ducked)" --> W2["Worker 2<br/>(Antigravity / agy)"]
    W1 -- "POST /asks (ASK: ...)" --> HUB
    W2 -- "POST /hydrate /complete" --> HUB
    HUB -- "GET /status" --> MON["ASCII Monitor<br/>(lab.fluid / PRISM-001)"]
```

#### Shipped HTTP Endpoints (`prism/hub.py`)

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/health` | Loopback liveness probe (`{"ok": true}`). |
| `GET` | `/status` | Full broker snapshot: nodes, token counts, harness health, open asks. |
| `GET` | `/packet/<node_id>` | Retrieve a node's pre-built minimal packet text & token count. |
| `POST` | `/nodes` | Register a `NodeSpec` (`files`, `links_to`, `focus_ids`, `sidechain_key_ids`, `done_when`, `max_tokens`). |
| `POST` | `/dispatch` | Launch the node via its registered local `AgentAdapter` (supports `dry_run`, optional `tmux_session`). |
| `POST` | `/duck` | Re-duck an existing node around new `sidechain_key_ids` (e.g., after a failing test). |
| `POST` | `/asks` | Worker posts an escalation question (`ASK: ...`) for the operator. |
| `POST` | `/answer` | Operator answers a waiting ask by node ID or ask ID. |
| `POST` | `/hydrate` | Return exact verbatim line spans for requested `event_ids` inside the node's repo slice. |
| `POST` | `/complete` | Mark a node `done` or `error` with its structured `found` summary. |

#### Blue-Team Security Controls (Verified by [`tests/test_hub_security.py`](../tests/test_hub_security.py))

Every local agent daemon is a high-value attack surface (DNS rebinding, cross-site fetch from a browser tab, path traversal, shell injection). Prism Hub defends against all four by default:
1. **Loopback-only binding:** Binds strictly to `127.0.0.1` / `::1` and rejects foreign `Host` headers.
2. **Browser `Origin` refusal:** Rejects any request carrying a browser `Origin` header (prevents localhost CSRF / DNS-rebinding attacks from open browser tabs).
3. **Per-launch `0600` private bearer token:** Generates a 256-bit `secrets.token_urlsafe(32)` token per launch at `.prism_hub/hub-<port>.token` with owner-only `0600` permissions, required in `X-Prism-Token`.
4. **Zero arbitrary command execution over HTTP:** `POST /dispatch` explicitly refuses `cmd_override` with HTTP `400` — nodes run only through pre-configured local `AgentAdapter` definitions.
5. **Repo path confinement & sensitive-file filter:** `_repo_file()` resolves symlinks and refuses any path escaping `--repo`; `_is_sensitive_file()` refuses `.env`, `*.pem`, `*.key`, `id_rsa`, and credential files. *(Note: the earlier Rust hub prototype `PRISM-002` was archived to `archive/hub-rs` specifically so we would not double this security surface.)*

---

## 3. Cross-Family Swarm Pattern & Algebraic Tickets (`libticket`)

In real multi-agent work (such as our GEX C++20/WASM native refactor), single-model self-review has correlated blind spots. Prism's workflow pairs **different model families** across three concrete mechanisms:

1. **U-Curve Cross-Family Routing (`lab/knobs.py`):**
   - **High-reasoning Architect** defines the contract, ABI boundary, and `Done when:` criteria.
   - **Fast Builder** executes inside a sidechain-ducked, warm-contour minimal packet.
   - **Cross-Family Skeptic** (e.g., Claude reviewing Antigravity/Gemini, or vice versa) audits diff seams and edge cases independently.
   - *Real catch:* On our GEX `libgex_hours` pilot, a cross-family Claude Co-Architect audit caught a genuine `NameError` (`job_time` unbound inside the DST fallback branch of `hours.py:218-230`) that passed the initial happy-path tests — fixed before merge and verified across `2,898/2,898` tests.
2. **8-Field Handoff Packets:** Rather than passing chat transcripts between agents, handoffs carry only: branch + HEAD SHA, clean worktree state, exact files changed, mechanical gates run + counts, native vs. fallback parity, known caveats, exact next step, and non-goals.
3. **Algebraic Ticket DAGs (`libticket`):** Tickets are modelled as typed nodes with explicit dependency edges, `owner_approved` gates (`WaitsOnGate`), and `ExecutionRef` provenance — replacing prose-heavy ticket parsing with deterministic scheduling (`22/22` tests passing in the standalone `prism-libticket` C++20/Python pilot).

---

## 4. MCP Architecture (`prism/mcp_server.py` — Shipped; Proxy Planned)

> [!NOTE]
> The 7-tool stdio MCP server (`prism/mcp_server.py`, `prism mcp`, `prism mcp-config`, `<1k` est. token schema) is **shipped in `prism/`**. Optional downstream 3rd-party MCP proxy wrapping (`LEARN-12`) and bidirectional visual cueing (`PRISM-003`) remain planned in [`ROADMAP.md`](ROADMAP.md).

### Why Add MCP When CLI + Hub Already Exist?

Shelling out to `python3 -m prism` works everywhere, but it costs turn ceremony (spawning a shell, formatting arguments, re-reading unchanged files across turns). Meanwhile, bloated MCP servers often inject **3,000–8,000 tokens of tool schemas** into *every single prompt* before the agent reads a single line of code!

Our 10-peer OSS audit (especially `sigmap`, `sqz`, `tokenfold`, and `claude-context-optimizer`) pointed to a clean, zero-bloat design:

```mermaid
flowchart LR
    subgraph AGENTS["MCP-Capable Hosts (Claude Code · Antigravity · Cursor · Codex)"]
        HOST["Agent Runtime"]
    end

    subgraph PLANNED_MCP["Planned: prism-mcp (Pure-Stdlib JSON-RPC 2.0 over Stdio)"]
        PROF["Slim Tool Profile Selector<br/>locate: 2 tools (<= 500 tok)<br/>core: 7 tools · full: all"]
        DEDUP["Session SHA-256 Dedup Cache<br/>unchanged:&lt;hash8&gt; short-circuit"]
        REDACT["LEARN-05 Fail-Closed Redactor<br/>API keys / JWT / PEM / DB URLs"]
        PROXY["LEARN-12 Proxy (--lazy-tools)<br/>Shrinks 3rd-party tools/list >= 70%"]
    end

    subgraph CORE["Existing Prism Core (Zero-Dep Stdlib)"]
        SK["prism/skeleton.py + bands.py"]
        STR["LEARN-04 prism/stream.py<br/>(test/log/diff/JSON Safe-Mode)"]
    end

    HOST <--> |"Stdio JSON-RPC 2.0<br/>(0 open network ports)"| PROF
    PROF --> DEDUP --> REDACT --> SK
    REDACT --> STR
    PROXY -. "Optional downstream wrap" .-> THIRD["3rd-Party MCP Servers<br/>(20+ tool schemas)"]
```

### The Three Planned MCP Pillars

1. **`LEARN-03` (Wave 1, P0) — Zero-Dep Stdio `prism-mcp` with Slim Tool Profiles:**
   - Pure-stdlib JSON-RPC 2.0 over `stdin`/`stdout` (zero open TCP ports, zero external MCP SDK dependency).
   - **`--profile locate`** (default for lean sessions): exposes only **2 tools** (`prism_skeleton`, `prism_hydrate`) costing **`<= 500` estimated schema tokens**.
   - **`--profile core`** (7 tools) and **`--profile full`**: opt-in when an agent needs band tuning, call-graph queries, or stream compression.
   - **Session SHA-256 unchanged-file dedup:** Re-reading an unmodified file returns a tiny `unchanged:<hash8>` stub instead of re-sending thousands of tokens; any local edit invalidates the hash immediately (`--no-dedup` escape hatch).
   - Inherits `prism.hub`'s strict `_repo_file` confinement + `_is_sensitive_file` filter + `LEARN-05` content redaction.

2. **`LEARN-05` + `LEARN-04` (Wave 2, P0/P1) — Content Redaction & Stream Compression:**
   - Before caching or compressing tool outputs (pytest logs, git diffs, JSON dumps), `prism/redact.py` strips inline secrets (API keys, Bearer/JWTs, DB passwords, PEM blocks) with fail-closed disk writes and 64-bit nonce anti-injection placeholders.
   - `prism/stream.py` compresses verbose tool output with **Safe Mode** (stack traces, SQL DDL, and credentials pass verbatim and never touch disk cache).

3. **`LEARN-12` (Wave 3, P2) — Downstream MCP Schema Proxy (`prism-mcp proxy --lazy-tools`):**
   - Wraps noisy third-party MCP servers (20+ tools) and collapses their `tools/list` schema footprint by **`>= 70%`**, exposing lightweight `prism_tool_help` and `prism_expand` recovery on demand.

4. **`PRISM-003` — Reverse-Prism Bi-Directional Visual Cueing (`POST /cue` + SSE `/events`):**
   - Extends `prism.hub` so human clicks on a spectral spike or phase-coherent pair inside the ASCII Monitor or Canvas visualizer emit a typed `VisualCue` (`sidechain_duck`, `hydrate`, `spawn_node`, `eq_override`) directly into the running broker — zero prose translation needed.

---

## 5. Choosing the Right Transport Layer

| Need | Best Surface | Status | Network Port? | Schema Tax |
|---|---|---|---|---|
| Quick one-off repo/file compression in terminal or scripts | `python3 -m prism` CLI | **Shipped** | None | `0` tok |
| Programmatic multi-turn KV-cache loop in Python | `FrozenPrefixSession` API | **Shipped** | None | `0` tok |
| Multi-agent local orchestration + unified `ASK:` deck | `prism.hub` HTTP Broker | **Shipped** | `127.0.0.1` (`0600` token) | `0` tok |
| Native zero-shell tool calls inside Claude Code / Antigravity / Cursor | `prism-mcp --profile locate` | **Planned (`LEARN-03`)** | None (stdio) | `<= 500` tok |
| Shrinking bloated third-party MCP tool schemas | `prism-mcp proxy --lazy-tools` | **Planned (`LEARN-12`)** | None (stdio) | `-70%+` net |
| Clicking live visual telemetry to duck/hydrate an agent | `prism.hub` `POST /cue` | **Planned (`PRISM-003`)** | `127.0.0.1` (`0600` token) | `0` tok |
