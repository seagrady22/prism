# Prism Driver Notation (`PDN/1`) & Auditable Agent Fingerprints (`FPR/1`)

> **Mental model:** Prism is the **vehicle** (7 read-only MCP controls + knob deck); the LLM agent is the **driver**.
> Every time a model chooses a control, tunes a knob, overrides a guardrail, or bypasses Prism for raw reads, it leaves a measurable, tamper-evident driving signature.
>
> **Reproduce anytime:**
> ```bash
> prism fingerprint scan <paths...> --loocv --drift-mode halves
> prism fingerprint cluster <paths...> --road code_map
> prism fingerprint verify <audit.jsonl>
> prism fingerprint identify <trip.jsonl> --against <corpus...>
> prism fingerprint decode "SKL[f3 +task b6000]->ok(7060>3752t 1.88x 12ms)"
> ```

---

## 1. Prism Driver Notation (`PDN/1`) — Formal Action Language

Every maneuver is a compact, deterministic, **round-trip parseable** sentence (`encode_maneuver` ↔ `parse_maneuver` in [`prism/driver_lang.py`](../prism/driver_lang.py)):

```text
<VERB>[<MODIFIERS>]-><OUTCOME>(<TELEMETRY>)
```

### 1.1 Control Verbs

| Group | Verb | Control / Meaning |
|---|---|---|
| **Prism Vehicle (7)** | `SKL` | `prism_skeleton` — map files into addressed token skeletons |
| | `HYD` | `prism_hydrate` — lossless source pull (`event_ids`, `lines`, or `include_constants`) |
| | `SES` | `prism_session` — frozen-prefix KV-cache cruise (`start` · `delta` · `status` · `close`) |
| | `SPC` | `prism_spectrum` — token/risk/closure recon (`depth=2`, `closure`, `audit=xray\|llm`) |
| | `PKT` | `prism_packet` — DSP gearbox (`skeleton` · `granular` · `mid_side` · `vocoder` · `ambisonic`) |
| | `LOG` | `prism_log` — log/test/compiler/diff compressor (`auto` · `pytest` · `compiler` · `diff` · `bash`) |
| | `BIN` | `prism_binary` — binary SSA DAG & register-masked motif X-Ray (`k`, `top_n`) |
| **Knob Deck** | `KNB` | `lab.knobs` — explicit EQ / ADSR phase / risk preset / visual cue move |
| **Host Bypass** | `DSC` · `RD` · `GRP` · `SH` · `EDT` · `WRT` · `OTH` | ToolSearch, raw Read, Grep/Glob, Bash/Shell, Edit, Write, Other |

### 1.2 Explicit Choice Modifiers (`[...]`)

Only what the driver **explicitly chose** (absent modifiers = accepted vehicle defaults):

- **Scope:** `f<N>` (file batch size; `f0` = inline text)
- **Mode / Op:** `@start`, `@delta`, `@mid_side`, `@vocoder`, `@compiler`, `@xray`, `@risk_preset`, ...
- **Addressing:** `#evt` (`event_ids`), `#ln` (`lines`), `#mix`, `#const` (`include_constants`), `#hyd`, `#cue`, `#note`, `#d2`, `#cls`, `#path`, `#text`
- **Steering:** `+task`, `+sc` (`sidechain_key_ids`), `+eq` (`band_gains`), `+pi` (`position_independent`), `+pt<N>` (`passthrough_below_tokens`)
- **Explicit Knobs:** `b<N>` (`max_tokens`/`budget_tokens`), `k<N>`, `n<N>`
- **Overrides & Contextual Flags:** `!large` (`allow_large=True`), `!full` (`include_full_prompt=True`), `!blind` (`HYD` called with no prior `SKL`/`PKT`/`SES`/`SPC` map), `!bypass` (raw `RD` called without a prior Prism map when Prism is attached)

### 1.3 Vehicle Outcomes (`->...`) & Telemetry (`(...)`)

- **Outcomes:** `ok` · `pt` (raw passthrough) · `hit` (cache/prefix hit) · `trunc` (truncated/omitted) · `miss` (missing/ambiguous `event_ids`) · `stale` (on-disk change) · `deny` (Blue-Team confinement/deny-list) · `err` (not found / bad args / error) · `unk` (unobserved)
- **Telemetry:** `(<raw>><out>t <ratio>x <ms>ms)` or `(<out>t)`
- **Trip Sentence (with RLE `×N`):**
  ```text
  PDN/1[model=claude-fable-5-2 vis=transcript_jsonl | SKL[f3 +task b6000]->ok -> HYD[f1 #ln !large]->ok×3 -> BIN[f1 n5]->ok×3]
  ```

---

## 2. Audit Enhancements Built (Closing 4 Real Historical Blind Spots)

Inspecting all historical logs on disk revealed **four concrete audit gaps** — all now closed with pure-stdlib, zero-dependency code:

| # | Historical Blind Spot Found | Enhancement Shipped |
|---|---|---|
| **1** | `PrismMCPServer` (`prism/mcp_server.py`) logged **zero** audit records; every `tools/call` and `initialize.clientInfo` vanished on return. | **Black-Box SHA-256 Audit Ledger (`prism/audit_ledger.py` + `PrismMCPServer --audit-log` / `PRISM_AUDIT_LOG`):** Appends `0600`, symlink-refusing, `flock`-locked `prism.audit.v1` JSONL frames with monotonic `seq`, `prev_sha256 -> entry_sha256` chain, canonical `PDN/1`, latency, and **zero raw source/prose/secrets** (paths & tasks stored only as counts, extensions, lengths, and 8-hex hashes). Verified via `prism fingerprint verify`. |
| **2** | `prism/tag_team.py` launched Claude with `--output-format json` (final summary only — **0/22** historical runs preserved tool calls, and `parse_claude_json_output` even discarded `modelUsage` model IDs!); Codex reduced MCP calls to a bare integer. | **Automatic Per-Worker Black-Box Wiring (`prism/tag_team.py`):** Every Claude & Codex Tag-Team worker now receives `PRISM_AUDIT_LOG=<state_dir>/<worker>.prism_audit.jsonl`, `PRISM_AUDIT_MODEL`, `PRISM_AUDIT_AGENT`, and `PRISM_AUDIT_SESSION`. Worker summaries attach verified `prism_audit` (`prism_pdn_trip`, `control_mix`, `head_sha256`) to `board.jsonl`; `parse_claude_json_output` preserves `model`/`models`; `parse_codex_jsonl_output` preserves ordered `mcp_tool_events`. |
| **3** | `prism/replay.py` discarded per-turn tool choices after feeding text to `TrajectoryWatchdog`, leaving only aggregate counts on `ReplayResult`. | **3-Backend Choice Trace Capture (`prism/replay.py`):** `_parse_claude_stream_line`, `_parse_agy_stream_line`, and `_parse_codex_stream_line` now record ordered `driver_trace` maneuvers + `driver_trip_pdn` on `ReplayResult`. |
| **4** | No unified cross-source ingester or honest visibility grading existed; summary-only logs risked being conflated with turn-level logs, and task shifts looked like model drift. | **5-Source Ingester + Road-Stratified Fingerprinting (`prism/fingerprints.py`):** Unifies `mcp_blackbox`, `transcript_jsonl`, `replay_stream`, `knobs_ledger`, and `tag_team_summary` (strictly refusing `~/.claude/projects`), never fakes `prism_adoption` when host reads are unobserved, classifies each trip's **road** (`code_map` · `binary_audit` · `knob_deck` · `host_only` · `summary_only`), and separates `ROAD_SHIFT` from genuine model drift (`STABLE` · `SHIFTING` · `DRIFTED`). |

---

## 3. Empirical Review of Real Historical Model Data (2026-12-13 – 2026-12-15)

Audited directly across **271 real sessions** spanning `prism-package/.prism-cache/logs/workers/` (36 active worker transcripts), `prism-linux-test/.prism_tag_team/` + `prism-mcp/.prism_tag_team/` (22 Tag-Team runs), `.prism_hub/telemetry/knobs*.jsonl` (213 knob sessions), plus the 9-run 3-family Evolution Matrix ([`PRISM_EVOLUTION_MATRIX.md`](PRISM_EVOLUTION_MATRIX.md) §4):

### 3.1 Observed Model Fingerprints (Turn-Level Transcript Corpus, $n=36$ Workers, `184` Prism MCP Calls)

| Model | Trips | Prism Calls | Road Mix | Adopt | Map Discipline | Symbol Precision | Knob Tuning | Batch (`f>=2`) | KV Cruise | Edit Surgicality | Reliability | Top Controls |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `claude-fable-5-2` | 28 *(+16 Tag-Team)* | **160** | `14 code_map, 13 binary_audit, 1 host_only` | **51%** | **96%** (`65/68`) | `0%` (`0/68`) | **54%** | **64%** | `0%` | `28%` *(Write-heavy)* | **97%** (`5` errs, `1` deny) | `HYD:42%, SKL:29%, BIN:24%, LOG:4%` |
| `claude-opus-5-5` | 6 | **22** | `2 code_map, 3 binary_audit, 1 host_only` | `27%` | **0%** (`0/11`) | `0%` (`0/11`) | `14%` | — | `0%` | **77%** *(Edit-heavy)* | **100%** (`0` errs) | `HYD:50%, BIN:45%, LOG:5%` |
| `claude-opus-4-8` | 2 | **2** | `1 binary_audit, 1 host_only` | `12%` | — | — | `0%` | — | `0%` | `17%` | `50%` (`1` err) | `BIN:100%` |
| `claude-sonnet-5-5` | 6 *(Tag-Team)* | `unobserved` | `6 summary_only` | — | — | — | — | — | — | — | — | *(pre-blackbox `--output-format json`)* |

### 3.2 Complementary 3-Family Live Replay Matrix (`claude` vs `codex` vs `agy`, $n=9$ Hermetic Runs)

From [`PRISM_EVOLUTION_MATRIX.md`](PRISM_EVOLUTION_MATRIX.md) §4 (same GEX-parallel billing benchmark across `raw`, `v0_skeleton`, `v9_united`):

- **`codex` (GPT-6.3 Astra):** 2-turn sniper (`91.2–93.1%` cache hit, `971–1,224` output tok, `0.31–0.33×` churn, `3/3 PASS`, `watchdog=ok`); **accelerates** with richer Prism context (`44.7s → 36.3s → 32.3s`).
- **`claude`:** 7-turn steady cruiser (`89.3–89.4%` cache hit, `6,420–7,076` output tok, `0.40–0.44×` churn, `3/3 PASS`, `watchdog=ok`).
- **`agy` (Gemini):** High-output explorer (`6–8` turns, `71.1–80.6%` cache hit, `11,058–14,372` output tok); **fails** on `raw` (`trip (abort)`, `0.00×` churn) and is **rescued to `PASS`** by `v0_skeleton` and `v9_united`.

### 3.3 Four Concrete Fingerprint Discoveries From Real Data

1. **Matched A/B Proof (`fable-sec` vs `fable-sec-opus`, `worker-g-*` vs `worker-g-*-opus`):**
   - `claude-fable-5-2` drives in a rhythmic **`SKL[f2..5 +task b5000..9000] -> HYD[f1 #ln]×k -> BIN[f1 k2 n3]`** loop (`96%` map discipline, `64%` multi-file batching, `54%` explicit knob tuning, `20%` Edit surgicality on `code_map` — prefers `Write`).
   - `claude-opus-5-5` on the exact same repo **never called `prism_skeleton` once (`0/22`)**, jumping straight to **`HYD[f1 #ln !blind] -> BIN[f1]`** (`0%` map discipline, `14%` knob tuning, `87%` Edit surgicality on `code_map` — prefers surgical `Edit`).
   - **Cross-model distance on `code_map`:** `combined_distance = 0.389`, `cosine_similarity = 0.664`, `prism_js = 0.252 bits`.
2. **Road-Stratified Leave-One-Out Attribution (`evaluate_leave_one_out`):**
   - Unstratified mixed-road LOOCV: `18/34` (`52.9%`) because `claude-fable-5-2`'s early `BIN`-only sessions collided with `opus-4-8`'s `BIN`-only sessions.
   - Road-stratified LOOCV: **`23/34` (`67.6%`)** overall, and **`15/16` (`93.8%`)** on `code_map` (`13/14` Fable, `2/2` Opus 5.5). The **single miss** (`worker-g-4.jsonl`) was literally the one Fable session that skipped `prism_skeleton` and drove `HYD[f1 #ln !blind]×3 -> BIN[f1 n10]` — proving the fingerprint tracks actual driving choices rather than superficial metadata.
3. **Temporal Drift vs. Road Shift (`track_fingerprint_drift`):**
   - Across all roads, `claude-fable-5-2` registered **`ROAD_SHIFT`** (`road_mix_js = 0.814`, `max_dist = 0.309`), accurately flagging the Dec 14 `22:01 UTC` transition from `binary_audit` (`worker-b..f`) to `code_map` (`fable/worker-g/auto`).
   - Held constant on the **`code_map`** road alone (14 trips), `claude-fable-5-2` is **`STABLE`** (`max_dist = 0.129`, `road_mix_js = 0.000`).
4. **Three Unused Vehicle Controls & Zero Symbol Addressing Across All 184 Historical Calls:**
   - **`prism_session` (`SES`): `0/184`** · **`prism_packet` (`PKT`): `0/184`** · **`prism_spectrum` (`SPC`): `0/184`**
   - **`prism_hydrate(event_ids=...)` (`#evt`): `0/79`** — 100% of hydrations used raw `lines=[...]` (`#ln`), and `0/47` skeletons used `sidechain_key_ids` or `band_gains`.
   - **`ToolSearch` (`DSC`) preceded Prism in `27/28` Fable sessions and `3/6` Opus 5.5 sessions** — deferred MCP tool discovery is a recurring turn-1 tax across Claude harnesses.

---

## 4. Bio-Prism Structural Parallels (`DNA → mRNA → Protein` ↔ `PDN/1 · FPR/1`)

Running Prism's biological toolkit (codon sideband entropy, blind Eidophone Graph Laplacian, Hermitian chirality, and 3D folded contact graphs) directly against the real 36-worker `PDN/1` corpus revealed four mechanics now built directly into `PDN/1` and `FPR/1`:

1. **Stop-Brake-Preserving `encode_trip()` (Anti-"Moderna Trap"):** Just as aggressive vaccine mRNA compression (`GC3 = 95.4%`) deleted `98.6%` of backup `-1/+2` ambush `STOP` brakes (`145 → 2`), naive head/tail truncation of a long PDN trip silently drops mid-trip brakes (`22/44` = `50.0%` survival across the 36-worker corpus at `max_steps=16`, `11` trips losing brakes). `encode_trip(..., preserve_brakes=True)` auto-pins middle `->deny`, `->err`, `->stale`, `->trunc`, `->miss`, `!large`, `!full`, and `!blind` brakes in chronological order (prioritizing `deny > err/stale/override > blind/trunc/miss`), restoring **`44/44` (`100.0%`)** survival (`0` trips losing brakes), verified by `brake_survival_check()`.
2. **Synonymous Driver Sideband Entropy (`sideband_entropy_bits` = \(H(\text{VERB+MODS}) - H(\text{VERB})\)):** Exact twin of \(H_{\text{codon}} - H_{\text{AA}}\) (SARS-CoV-2 WT `1.359` → Pfizer `0.737` → Moderna `0.312` bits/codon). Measured live: **`claude-fable-5-2` = `2.15` bits/call** (`2.07b` on `code_map`, `36` spellings) vs **`claude-opus-5-5` = `0.42` bits/call** (`0.21b` on `code_map`, `5` spellings — `9.9×` tighter on `code_map`) vs **`claude-opus-4-8` = `0.00` bits/call** (`1` spelling).
3. **3D Same-File Folded Contact Graph (`fold_trip_contacts`, privacy-safe `path_hashes_8`):** Just as genomic introns (`70–90%` of DNA) and 1D amino-acid order hide long-range 3D protein contacts, `Bash` (`SH`, `69.1%` of all calls) acts as the genomic intron. Folding trips across shared `path_hashes_8` reveals completely distinct 3D file circuits on `code_map`: **`claude-fable-5-2`** is led by `SKL->HYD×40` (**`11.76×` lift**, median `6` intron turns bridged), whereas **`claude-opus-5-5`** is led by `EDT->EDT×34, RD->EDT×18` (**`1.25×`**, median `14` intron turns bridged).
4. **Blind Eidophone Fiedler Discovery (`prism fingerprint cluster` / `cluster_trips_blind`):** Just as `solve_laplacian_modes` rediscovered Woese polarity (`r = -0.856`) from codon wiring with zero chemistry labels, running it blind over intron-spliced `PDN/1` + 3D contact graphs separated `claude-fable-5-2` (`-0.742 .. +0.590`) from `claude-opus-5-5` (`+0.924, +1.000`) with **`100%` (`16/16`) linear Fiedler separation** on `code_map` (`0` model labels fed in) — and fires `hidden_split_alerts` whenever a single labeled model fractures across a large spectral gap (silent model update or hidden regime detector).

---

## 5. Turning On Always-On Black-Box Auditing

```bash
# 1. Generate audit-wired MCP config for Claude / Codex / Cursor / Antigravity
prism mcp-config --root . --audit-log .prism_hub/telemetry/mcp_audit.jsonl

# 2. Or launch prism-mcp directly with driver attribution env/flags
prism mcp --root . \
  --audit-log .prism_hub/telemetry/mcp_audit.jsonl \
  --audit-agent claude \
  --audit-model claude-fable-5-2

# 3. Verify hash chain integrity at any time (exit 0 = verified, exit 1 = tampered)
prism fingerprint verify .prism_hub/telemetry/mcp_audit.jsonl

# 4. Compare models, detect drift, and discover hidden clusters blind
prism fingerprint scan .prism_hub/telemetry/mcp_audit.jsonl --loocv --drift-mode day
prism fingerprint cluster .prism_hub/telemetry/mcp_audit.jsonl --road code_map
```
