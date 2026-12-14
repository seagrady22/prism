# Note 10 — Reiss & McPherson DSP Signal Chain, 4-Key Transposition, Binary SSA DAG & Hermitian Synergy

**Date:** 2026-12-13  
**Scope:** Complete engineering ledger of the `prism-mcp` v0.3.0 → v0.4.0 architecture (`feat/prism-mcp`, 100% pure Python stdlib, `129/129` pytest passing, `< 1,000` est-token MCP schema) and the verified GEX production benchmarks that falsified or confirmed each primitive.

> **Book Reference:** Joshua D. Reiss & Andrew P. McPherson, *Audio Effects: Theory, Implementation and Application* (CRC Press / Taylor & Francis Group, 2015).

---

## 1. Binary Prism X-Ray, SSA Merkle DAG & Live Silicon Fiber (`prism/binary_xray.py`)

### Map vs. Territory Across ISAs (ARM64 / x86-64 / WASM)
- **Observation:** Naive raw-opcode n-gram hashing works cleanly on `.wasm` (stack machine = flat map) but smears on ARM64/x86-64 because physical register names (`x0`/`w8`/`eax`/`r12`) carry hardware allocation territory rather than logical dataflow.
- **Lifter (`lift_native_dag` & `lift_wasm_dag`):** Lifts basic blocks into alpha-canonical SSA Merkle DAGs (`map_dag`) while measuring the discarded hardware/stack choreography as `territory_residual`.
- **Verified Finding on 5 Real GEX C++20/WASM Native Kernels (`origin/main @ 42bf59670`):**
  - WASM pays a **`36.8%–43.4%` stack-plumbing tax** (`local.get`/`local.set`/`local.tee`).
  - Once lifted to SSA Merkle DAGs, logical topologies converge across ISAs (e.g., `libgex_ap_match`: **`605`** unique ARM64 DAG nodes vs. **`620`** WASM DAG nodes).
  - Real bug caught by Binary Prism X-Ray: `libgex_ap_match` had a hidden UB/layout seam fixed via `union ThreadSlot`, verified ASan/UBSan/TSan + CI `mac-gate` `#49132591486` GREEN.

### Live Apple Silicon `MAP_JIT` Fiber Superoptimizer (Scratch Experiment)
- Tested **`419,044`** live 32-bit ARM64 ALU mutants directly on Apple Silicon (`MAP_JIT`, `1.2s`, `\$0` cost, `0` crashes after tightening `S=0` on `CSEL/CSNEG` and excluding `SP=31` on `ADD/SUB imm`).
- **Discovered fastest `sign(int32)` (`2.04 ns`)** in a C-invisible Carry-Wire mode (`subs wzr, w0, #1; asr w1, w0, #31; adc w0, w1, w1` — `97.7%` invariant core) plus alien neutral single-bit flips (`cmp w0, #0 -> #1` in `abs`, `cset gt -> hi` in `sign`).
- **Takeaway for Prism:** Programming languages inhabit *one* semantic key (band); lifting through the invariant fiber exposes equivalent representations across domains.

---

## 2. Four-Key Transposition (`prism/keys.py`)

Prism no longer treats only source code as structured signal — it auto-detects and transposes across **4 semantic keys** under the same 12-band architecture:

| Key | Targets | Verified Compression | Hard Invariants Preserved |
|---|---|---:|---|
| **1. Code Key** | `.py`, `.c`/`.h`/`.cpp`/`.hpp`, `.ts`/`.tsx`/`.js`, `.rs`, `.sql` | `3×–11×` | Exact AST/symbol line spans, 1-hop call guards, `prism_hydrate` byte-exactness |
| **2. Process / Contract Key** | `AGENTS.md`, ADRs, contracts, specs (`.md` up to `2.5 MB`) | `AGENTS.md` **`2.23×`** (`4,979 -> 2,231`); `agreement.md` **`3.77×`** (`14,944 -> 3,967`); `BACKLOG.md` TOC **`152.7×`** (`600,660 -> 3,934`) | MUST/NEVER rules, scar incidents, obligations, dates, definitions |
| **3. Ledger / Ops Key** | `.jsonl`, `.json`, `.ledger`, `.beancount` | `ap_1000.jsonl` **`29.04×`** (`39,575 -> 1,363`, **`96.6%`** saved) | Exact debit/credit conservation totals + 5 anomaly classes (`UNBALANCED`, `DUPLICATE`, `OUTLIER`, `MISSING_REF`, `NEG_QTY`); **zero bypass** of Blue-Team `.csv`/`.xlsx`/`.db`/`.pdf` peek deny-list |
| **4. Silicon Key** | `.wasm`, `.dylib`, `.so`, `.o` via `prism_binary` | SSA DAG `map_dag` + `territory_residual` | Cross-ISA canonical Merkle DAG + composite/prime entropy |

---

## 3. Recursive `12×12` Hermitian Prism, Synergy Bus & Additive Duality (`prism/recursive.py`)

### Depth-2 `12×12` Recursive Matrix & Hermitian Jacobi Solver
- `prism_spectrum(..., depth=2)` decomposes each of the 12 Prism bands into a `12×12` directed transition matrix $M \in \mathbb{R}^{12 \times 12}$ (with fixed-point halting at `<= 400` tok floor OR `>= 85%` concentration).
- Splits $M$ into Symmetric + Skew-Symmetric components ($S = \frac{M + M^T}{2}$, $A = \frac{M - M^T}{2}$) to form the **Hermitian operator** $H = S + iA$, solved with **zero external dependencies** via a pure-stdlib `24×24` real-symmetric cyclic Jacobi eigensolver on the block embedding:
  $$\tilde{H} = \begin{bmatrix} S & -A \\ A & S \end{bmatrix}$$
- **Prime Purity:** Top-3 eigenvalue energy share $P_3 = \sum_{k=1}^3 |\lambda_k| / \sum_{k=1}^{12} |\lambda_k|$.

### Whole-Repo GEX Sweep (`2,474` Files, `8,459` Linked Pairs)
- `71/2,474` files (`2.9%`) hit `100%` top-3 prime energy (`29` single-cell crystals); `300/2,474` (`12.1%`) hit `>= 95%`.
- Refactored C++20 `native_cpp`: **`60.0%` at `>= 95%` purity** (`avg 94.5%`) vs. **`10.9%`** in `api/` (`avg 83.2%`).
- **Split Primes (`+Δ > +0.5%`, "4 + 9 = 13"):** `225/8,459` pairs (`2.7%`) + `121` 3-file triangles **gain** purity when fused (e.g., `machine_burn + machine_hours`, `locate + stops + presence`, `hours_recon + names`) → **Auto-Fuse (`synergy_fuse`)**.
- **Orthogonal Noise (`−Δ < −5.0%`):** **`4,038/8,459` pairs (`47.7%`)** drop purity sharply (orthogonal utility imports like `tl_row.py`, `tz/wire.py`, `forms/model.py`) → **Auto-Duck (`synergy_duck`)**.
- **Controlled A/B (12 targeted GEX clusters, `268,603` raw tok):** `prism_skeleton` cut **`-73.6%`** orthogonal noise (`10/12 -> 0/12` leaks sealed, `-9.6%` net tokens, `-2.0 ms` warm latency); `prism_packet` cut **`-27.2%`** orthogonal noise.
- **Unbiased Repo-Wide A/B (30 clusters, `748,481` raw tok):** `prism_skeleton` **`-39.0%`** orthogonal noise (`-1.8%` net, `-2.0 ms` warm); `prism_packet` **`-14.6%`** orthogonal noise.

### Additive Duality (`prism_spectrum(..., closure=True)`)
- **Subtractive Prism** removes irrelevant noise; **Additive Prism** measures what is *missing*:
  1. `open_gaps`: 12-band Major ↔ Minor closure gaps (e.g., implementation without `TESTS` or `CONTRACT`, or `prism-mcp` missing `DEVOPS`).
  2. `extraction_seams`: leave-one-out intra-file purity lifts — raised purity on `10/10` top GEX monoliths (`74.7% -> 76.7%`, flagging `double_pay.py::store_clear`, `financial_health.py::LineSpan/Window`, `job_ledger.py::_knobs/_fuel`).
- **Honest Boundary:** Extracting top-3 orthogonal seams raises purity, *but* passing **both** `[core.py, extracted.py]` back into a single high-ceiling call increased tokens `+53.4%`. Splitting only saves tokens when edits to `core.py` stop loading `extracted.py`.

---

## 4. Reiss & McPherson Digital Audio Effects Chain (`prism/synth.py` + `prism/dsp_fx.py`)

Every primitive maps 1:1 from *Audio Effects: Theory, Implementation and Application* to a real, measurable context-engineering mechanism:

| Reiss & McPherson Ch. | DSP Primitive | Prism Implementation | Verified Real-GEX Measurement |
|---|---|---|---|
| **Ch. 2–3** | Delay Line (`D=4`) & IIR Comb Notch (`1 - z^-D`) | `format_delay_tap` (`prism/synth.py`) + `comb_notch_note` (`prism/dsp_fx.py`) inside `prism_session(op="delta")` | Turn-1 invariant echo `<= 25` tok every 4 turns; cancels repeated cross-turn boilerplate lines while keeping `prefix_intact=True` (`100%` KV-cache hit) |
| **Ch. 4** | 12-Band EQ, All-Pass Phaser & **Cross-Adaptive Unmasking EQ** | `phaser_order_events` + `apply_cross_adaptive_unmask` in `prism_packet` | Causal attention sort at `0` extra tok; on 4 GEX billing files notched `4` colliding `MODEL` events on companion tracks (`78` tok unmasked) while preserving non-colliding bands |
| **Ch. 5** | **Lookahead Soft-Knee Compressor** (Eq. 5.6–5.8, `R=4:1`, `W=0.25`) | `apply_lookahead_soft_knee` in `prism_packet` | On 4 GEX billing files (`17,920 -> 1,575` tok, `11.38×`): `6.22 dB` smooth gain reduction across bloated files (`az_import` `8.11 dB`, `bid_control` `6.25 dB`, `bid_pins` `6.08 dB`), **lean `az_tap_rows.py` held at `0.0 dB` (zero starvation!)** |
| **Ch. 6** | **Anti-Aliasing Oversampling Filter** (Nyquist Slew Law) | `measure_event_slew` + `apply_anti_alias_oversample` in `prism_packet` & `prism_spectrum` | **Explains over-compression 4× rework:** branch/guard/FFI-dense spans exceed Nyquist (`slew >= 0.30, transients >= 3`) → auto-oversampled (`BidControl.on_hand_qty` `slew=1.00`, `remaining_qty` `slew=0.60`, `untapped_pit_exits`) |
| **Ch. 7** | **FM Traceback Modulator** & **Ring-Mod Difference Sideband** ($f_c - f_m$) | `extract_fm_modulator` + `ring_diff_untested` inside `vocoder_cross_synth` | Pilot #3 `hours.py:220` traceback locked `job_time`/`snapped_hours` to Phaser #1–2 (`4.26×`); `test_clock_change_hours.py` → `hours.py` flagged `4` untested high-slew functions (`_merge_roster` `0.684`, `_span_hours` `0.571`, `round_quarter` `0.571`, `_roster_disagrees` `0.333`) |
| **Ch. 8–9** | **Channel Vocoder Cross-Synthesis** & **Granular Cloud** | `prism_packet(mode="vocoder")` + `prism_packet(mode="granular")` | **Vocoder:** `test_double_pay.py` → `double_pay.py` `60,700 -> 1,744` tok (**`34.81×`**, `97.1%` saved, `191.7 ms`); `test_clock_change_hours.py` → `hours.py` `7,035 -> 1,604` tok (`4.39×`, `77.2%`). **Granular:** 50 GEX files `171,556 -> 2,062` tok (**`83.2×`**, `98.8%` saved, `0.71s`) |
| **Ch. 10** | **Mid/Side (`M/S`) Matrix** ($M=\frac{L+R}{2}, S=\frac{L-R}{2}$) & **Spatial Doppler Shift** ($f'=\frac{f}{1 - v_r/c}$) | `prism_packet(mode="mid_side")` + `doppler_trajectory_shift` in `prism_session(op="delta")` | **Mid/Side:** 4 GEX native shims `17,063 -> 1,502` tok (**`11.36×`**, `91.2%` saved, `59.9 ms`, `Mid=517`, `Side=889`, `W=0.632`, `5` shared imports, `6` identical blocks once, `3` divergent diffs). **Doppler:** `snapped_hours` blue-shifted `2.0×`, untouched `job_time` red-shifted `0.667×` |
| **Ch. 11** | **2-Hop Reverb Halo** & **Convolution Repo IR** | `apply_reverb_halo` + `build_repo_ir` in `prism_spectrum(closure=True)` | 4 GEX billing files compressed into a **`56`-token** `@repo_ir` cold-start architectural fingerprint (room modes, anti-alias walls, cavities, recommended FX) |
| **Ch. 12** | **Anti-Zipper Control Smoothing** | Frozen-prefix invariance (`prefix_intact=True`) across all `prism_session` deltas | Zero mid-session prefix mutation; all modulation appends strictly to tail |

---

## 5. Production MCP Surface & Hard Invariants (`prism/mcp_server.py`)

- **7 Read-Only Tools** (live in Claude Code via `~/.claude.json`):
  1. `prism_skeleton` — Code/Process/Ledger token skeleton + Hermitian shared-bus ducking (`<= 400` tok unity passthrough).
  2. `prism_hydrate` — Exact byte-lossless hydration by `event_ids`, `lines` (`["10-45"]`), or `include_constants`.
  3. `prism_session` — Stateful KV-cache `FrozenPrefixSession` (`start|delta|status|close`) + Delay Taps (`D=4`), IIR Comb Notch, and Doppler trajectory shift.
  4. `prism_spectrum` — Tokens, BND%, $H_{\text{lex}}$, rework risk $R$; `depth=2` (`12×12` Hermitian), `closure=true` (Additive Duality + Ch. 11 `@repo_ir` + Ch. 6 slew hotspots).
  5. `prism_packet` — Bounded task packet with 4 modes: `skeleton` (full FM + Synergy + Reverb + Unmask + Anti-Alias + Soft-Knee + Phaser chain), `granular`, `mid_side`, `vocoder` (+ Ring-Mod untested sideband).
  6. `prism_log` — `10×–40×` pytest/compiler/diff/bash log filter preserving all `*Error`/`*Exception` lines (CLI pipe: `python3 -m prism.log_filter`).
  7. `prism_binary` — Binary Prism X-Ray (`.wasm`/`.dylib`/`.so`/`.o`): SSA Merkle DAG + `territory_residual` + composites.
- **Hard Guardrails (All CI-Tested):**
  - **Zero third-party runtime dependencies:** `tests/test_zero_deps.py` PASS (`100%` stdlib).
  - **Schema BND Cap:** `tools/list` = **`3,860 B` (`965.0` est tok `< 1,000` tok limit)**.
  - **Blue-Team Confinement:** Root path jail, symlink escape refusal, sensitive deny-list (`.env`, `.secrets`, `.csv`, `.xlsx`, `.pdf`, `.db`, `.sqlite` never bypassed).
  - **Test Suite:** **`129/129` pytest passing**.

---

## 6. Verified Reiss & McPherson Book Pass (`pp. 190–211`, `220–221`, `254–263`, `292–305`)

Direct audit & implementation against photographed pages of Reiss & McPherson (CRC Press, 2015):

1. **Ch. 12 Audio Effect Ordering & Combinations (`pp. 293–304`):**
   - **Canonical Chain Reorder (`p. 298` Order Summary):** `Shared Bus/Synergy -> [Front] Ch. 7 Anti-Alias Slew Pinning -> Ch. 12 Pre-Compression Noise Gate & Split-Band De-Esser (Fig. 12.10, 12.14a) -> Ch. 4/12 Dynamic Unmasking EQ H(w, L) (pp. 302–303) -> Ch. 6/12 Water-Filled Soft-Knee + Sidechain HPF + Parallel Upward Boost (pp. 298–301, Fig. 12.12) -> Budget Ceiling -> [End] Ch. 11/12 Envelope-Ducked Moorer Reverb Halo (p. 303) -> All-Pass Phaser`.
   - **Empirical Pestana (`p. 304`) A/B Benchmark on Real GEX Production Sets:**
     - `double_pay.py + _native_ap_match.py + _native_loader.py` (`44,487 -> 1,730` tok, `25.72×`, `96.1%` saved): baseline `b3e105e` had **0 full, 0 stub** across all 3 files and crushed `_native_loader.py` by **`11.34 dB`** after pre-compression reverb expanded 83 hop1 stubs; Ch. 12 chain dropped `_native_loader.py` GR to **`0.0 dB`**, gated `145` noise + `15` sibilant events (`4,170` tok), ducked reverb (`duck_gain=0.0`), and preserved **`23` typed stubs** (`10` `double_pay`, `11` `_native_ap_match`, `2` `_native_loader`) in `61` fewer tokens!
     - `4 GEX billing files` tight (`1,600` tok): readable stubs rose `7 -> 30` (`4.3×`), Soft-Knee GR fell `6.12 -> 5.50 dB` (`46 -> 19` demotions). Generous (`3,600` tok): full bodies rose `0 -> 7`.
     - `4 GEX GPS files` (`1,800` tok): Dynamic EQ fired (`dynamic_depth={'CONTRACT': 0.9}`), Soft-Knee GR fell `5.66 -> 5.09 dB`, Parallel Upward boosted lean companion (`parallel_boosted=1`), `polygon.py` & `_native_loader.py` held `0.0 dB` GR.
2. **Ch. 8 Phase Vocoder (`pp. 190–211`):**
   - **Hann Window Taper (`Eq. 8.2, pp. 192–193`):** Wired into `granular_cloud` (`prism/synth.py`) to suppress rectangular sidelobes on centered vs edge hits.
   - **Theory Mapping Locked:** `COLA` (`p. 197`, $H \le N/2$), Robotization (`p. 200`, $\phi=0$ formants = pure `[stub]` skeleton), Whisperization (`p. 204`), and Phase Vocoder Artifacts (`p. 211`: transient smearing -> `anti_alias` lock; vertical harmonic coherence -> Hermitian `synergy_fuse`; chirp bin-crossing -> `doppler` tracking).
3. **Ch. 9 Ambisonics B-Format (`pp. 220–221`, Eq. 9.13–9.16, `mode="ambisonic"`):**
   - Implemented `ambisonic_bformat_encode` in `prism/dsp_fx.py` + wired into `prism_packet(mode="ambisonic")` (`tools/list` shrank to `3,860 B` = `965.0` est tok!).
   - Encodes arbitrary $N$-file swarms into Order-0 omnidirectional `W` (rotation-invariant shared imports, identical blocks, shared contract formants) + Order-1 3D dipoles `X` (front task focus), `Y` (lateral cross-file diffs/siblings), `Z` (vertical abstraction: `+Z` contracts/tests vs `-Z` FFI/C++/storage) with acoustic diffuseness $D$ and automatic virtual-cardioid steering $(\psi, \theta)$.
   - **Live GEX Benchmarks:**
     - **6-file Native Shim Swarm** (`21,157 -> 1,785` tok, **`11.85×`**, `91.6%` saved, `80.2 ms`, `diff=0.095`, `Z=-823.8`, `W=410 X=368 Y=612 Z=245`).
     - **5-file Vertical Stack** (`test_clock_change_hours` + `hours.py` + `_native_hours.py` + `_native_loader.py` + `hours_cabi.h`, `10,817` raw, `~35 ms`): `W=105` tok stays **strictly rotation-invariant** while virtual cardioid rotates between `+Z` (`1,284` tok, `8.42×`, `Z=448t`), `-Z` (`1,299` tok, `8.33×`, `Z=476t`), and `+X` (`1,305` tok, `8.29×`, `X=570t`).
   - **Ch. 9 3D VBAP (`pp. 216–219`, Eq. 9.8–9.12):** Implemented pure-stdlib analytical 3×3 `solve_vbap_3d` ($\mathbf{g} = \mathbf{L}^{-1}\mathbf{p}$, normalized to exact constant power $\sum g_i^2 = 1.0000$, eliminating linear cross-fade "hole in the middle"). On 6-file GEX swarm (`52,417 -> ~1,400` tok, **`36×–38×`**): `+Z` locks `test_clock_change_hours.py` (`67.7%`), `-Z` locks `_native_loader.py` (`73.5%`), `Y` locks `double_pay.py` (`42.3%`) + `test_clock_change_hours` (`32.9%`) + `_native_hours` (`24.8%`).
   - **Ch. 7 Intermodulation Distortion Guard (`pp. 176–177, 180–181`, Eq. 7.12–7.15, Fig. 7.9):** Implemented `measure_imd_crosstalk` flagging non-harmonic cross-file high-slew pairs ($f_1 \pm f_2$ rule bleed) in `prism_spectrum(closure=True)` & `prism_packet`; live GEX check on `hours.py + route.py + double_pay.py` surfaced **`high` IMD risk (`8.465`, `11` pairs)** led by `double_pay::_first_paid × route::encode (1.227)`.
   - **Ch. 6 Return-to-Threshold Detector (`pp. 154–155`, Eq. 6.18, Fig. 6.9b):** Wired threshold-biased log-domain detector (`_return_to_threshold_excess_db`, `detector_mode="return_to_threshold_eq6_18"`).
   - **Ch. 8 Complete (`100%`, `pp. 190–211`):** `pp. 198–199` Complex Baseband Filterbank (`Eq. 8.12`) & Conjugate Symmetry (`Eq. 8.15–8.16`) documented as the mathematical basis for Prism's 4-Key unified baseband architecture.
   - **Ch. 6 Complete Dynamics (`pp. 145–155`, Eq. 6.1–6.18, Fig. 6.4–6.9):** Implemented `update_session_envelope` (`Eq. 6.7` step-invariant $\alpha=e^{-1/\tau}$, `Eq. 6.14` level-corrected branching peak detector, `p. 149` SSL dual auto-release `3.0 -> 6.0` turns, `Eq. 6.4/6.16/6.18` threshold-biased feedforward soft-knee) live in `prism_session(op="delta"|"status")`.
   - **Tag-Team CLI (`prism/tag_team.py`, `bin/tag-team`, `tag-team` / `prism-tag-team` entry points):**
     - Coordinates Gemini ↔ Claude Tag-Team workflows over **`prism-mcp`** (`--mcp-config <worker.mcp.json> --strict-mcp-config --output-format json --exclude-dynamic-system-prompt-sections`).
     - Subcommands: `plan` (Ambisonics/VBAP + IMD isolation + `min(M, N)` delay lines), `brief`, `run` (dry-run default; `--exec` captures live Claude `session_id`, token usage, cache hit %, cost, compressed `prism_log` output into `board.jsonl`), `relay` (`<600`-tok `baton.md` + Ch. 10 disjoint-write check), `status`, and `mcp-config`.
     - `prism/swarm.py` kept as a thin one-home re-export shim to `prism.tag_team`.
     - **Live 8-File GEX Tag-Team Benchmark:** `62,971 raw -> 6,259 brief` (**`10.06×`**, `90.1%` saved across 5 workers; `w1-core-domain` `40,858 -> 1,308` = **`31.24×`**; `2` automatic IMD isolation splits; `delay_lines = min(8, 5) = 5`).
   - **Ch. 8 `p. 211` Chirp Bin-Crossing Tracker** wired into `doppler_trajectory_shift` + `prism_session(op="delta")` (`chirp_crossing` flags cross-band focus shifts).
4. **Ch. 11 Reverberation (`pp. 254–263`, Eq. 11.1–11.2, 11.9–11.11, Fig. 11.3–11.6):**
   - **Norris–Eyring `absorption_alpha` & `rt60_hops`** wired into `@repo_ir` (`prism/dsp_fx.py`).
   - **Schroeder Mutually Prime Comb Delays (`p. 260`):** `format_delay_tap` now fires mutually prime secondary taps `D=7p` ($\gcd(4, 7) = 1$) alongside primary `D=4` to prevent periodic flutter echoes.
   - **Moorer's Reverberator (`Fig. 11.5, p. 262`):** Confirmed 1:1 architectural isomorphism: Early FIR taps = `1-hop [stub]`, Low-Pass Late Comb = `2-hop [addr]`, Series All-Pass = `phaser_order_events`.

---

## 7. Live 6-Worker Claude Tag-Team Peer Audit & Hardening (`review-20261213`)

First end-to-end live `--exec` Tag-Team run (`Gemini ↔ 6 parallel Claude Sonnet workers` via `bin/tag-team` over `prism-mcp --strict-mcp-config`):
- **Brief Compression:** `89,845 raw -> 9,848 brief tok` (**`9.12×`**, **`89.0%`** saved), `3` automatic Ch. 7 IMD Stage-2 splits (`0` high-IMD shards), `delay_lines = min(7, 6) = 6`.
- **Live Claude Telemetry:** `6/6 ok=True exit=0` in **`1m 49s`**, `in=46`, `cache_create=158,652`, `cache_read=654,113` (**`80.5%`** true weighted cache hit), `out=31,410`, total **`\$1.0142`**, **`0` P0s**, **`14` P1 findings triaged and fixed** (+ `5` regression tests added, including fixing a real phantom self-declaration edge bug in `prism/skeleton.py::extract_call_edges` caught by the new IMD generic-leaf test):
  - `prism/dsp_fx.py`: Per-file top-4 IMD hotspot selection (prevents single-file domination), generic leaf stoplist (`main`, `run`, `get`, …), explicit `fallback` flag & NaN/zero guard in `solve_vbap_3d`, `threshold > 0` / `c_turns > 0` validation, exact test-file elevation match, normalized full-path Doppler stale match + history pruning.
  - `prism/skeleton.py`: Strip an event's own declared symbol name from its declaration line inside `extract_call_edges` so unrelated same-named functions (`def main()`) never fabricate phantom cross-file edges.
  - `prism/synth.py`: Tiered FM modulator priority (`file:line` > `file::fn` > `fn()` > `err:`), strict `duck_gain <= 0.0` mute & unified blocklist in `apply_reverb_halo`, `delay_turns <= 0` guard in `format_delay_tap`, newline sanitization + strict first-grain budget clipping in `granular_cloud`.
  - `prism/mcp_server.py`: Hardened `serve_stdio` (`MAX_STDIO_LINE_BYTES = 4 MB`, `RecursionError`/`ValueError` -> `-32700`, `BrokenPipeError`, guarded `handle_message`) + expanded Blue-Team deny-list (`.envrc`, `.env-*`, `.env_*`, `.netrc`, `.npmrc`, `.pypirc`, `.htpasswd`, `credentials.json`, `secrets.json`, `.aws/credentials`, `.ssh/config`, `.git/config`, `.claude/settings.local.json`, `.jks`/`.keystore`/`.ppk`/`.p8`/`.gpg`/`.asc`).
  - `prism/tag_team.py`: Headless `--permission-prompts none` + `--allowedTools` + `_ALLOWED_PERMISSION_MODES` (refuses `bypassPermissions`), `max_budget_usd` floor `0.01`, `validate_worktree_base` repo-nesting refusal, symlink-safe `discover_target_paths`, NUL-safe `_git_worktree_changed_files`, true weighted `cache_hit_pct` (including `cache_creation_tokens`), post-run `out_of_scope_writes` check, locked `git worktree add` + `board.jsonl`, `start_new_session=True` + `os.killpg` timeout cleanup, and Stage `N+1` fail-fast gating.

---

## 8. Remaining Unseen Book Spreads (Optional)

1. **Ch. 9 Ambisonics Decoding & VBAP Bridge (`pp. 222–224, 232–234`):** Multi-speaker Ambisonics decode matrix & Ambisonics↔VBAP synthesis.
2. **Ch. 11 Critical Distance & Convolutional Reverb (`pp. 256–257, 267–269`):** Critical distance $D_c$ (direct-to-reverberant crossover) & FFT-partitioned convolutional IR.
