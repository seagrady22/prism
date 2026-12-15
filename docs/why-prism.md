# Why Use Prism? Evidence From 170 Refactored Libraries & Production Telemetry

> **Navigation:** [Docs Hub](README.md) · [How Prism Works](how-prism-works.md) · [Running & Working With Prism](running-and-working-with-prism.md) · [Why C++20 & Benchmarks](cpp-and-benchmarks.md) · [Math & Binning](binning-and-mathematics.md) · [Hypotheses Ledger](hypotheses-ledger.md) · [Roadmap](ROADMAP.md)

*Snapshot date: 2026-12-12 · Grounded in **170 verified `libgex_*` pilot reports** (`167` full Prism 3-space spectroscopy + 4-engine latency builds across `39` domains + `3` Dec 12 FFI-verdict builds, covering `205` unique `gex/*.py` modules), **6 logged `lab.knobs` refactoring sessions**, a **207-ticket 7-day production git replay**, a **150-ticket multi-language benchmark**, and an **8,570-file repo stress sweep**.*

---

## Start With the Skeptic's Question

Before looking at a single leaderboard table, a fair question any senior engineer should ask is:

> *"If a C++20 port runs `480×` faster than Python, isn't that C++20 and WebAssembly doing the work — not Prism? Why would I adopt **Prism**?"*

**Yes — C++20 and WebAssembly deliver the runtime speedup.** Prism is not a compiler and does not pretend to make your CPU execute Python faster.

**Prism is the pre-LLM compression layer, KV-cache stabilizer, 3-space diagnostic oscilloscope, and rework-risk governor** that made it practical to analyze, refactor, verify, and audit **170+ production libraries** across multiple coding agents (Claude and Gemini) without blowing up context windows, corrupting prompt caches, missing edge-case bugs, or wasting engineering time on negative-ROI rewrites.

```mermaid
flowchart LR
    A["Large Production Repo (100k+ tok)"] -->|"Prism Core (CPU, 0 deps, ~2 ms/file)"| B["Compressed Skeleton + Guard Contours + Frozen KV Prefix"]
    B -->|"4x-24x fewer tokens, cache intact"| C["Coding Agent (Claude / Gemini / GPT)"]
    C -->|"Closed-World Types + Batch Seams"| D["Refactored Library (C++20 / WASM / Typed Python)"]
    D -->|"Prism Lab (3-Space FFT + Rework Risk + Gates)"| E["Verified Verdict: Ship Batch Seam, Keep WASM, or Reject FFI Loss"]
    E -->|"lab.knobs Telemetry (Compute-Units-to-Green)"| B
```

Every claim below separates **what Prism itself directly saves and measures** from **what the Prism-guided refactoring workflow produced**, including every negative result and failure mode Prism caught along the way.

---

## The Leaderboard at a Glance

### Track A — Direct Prism Context, Cache & Scaling Telemetry

These numbers measure **Prism itself** running locally on CPU with zero external core dependencies and zero extra LLM calls:

| Benchmark / Corpus | Scope | Raw Volume | Prism Output | Measured Win | Honesty / Verification Gate |
| :--- | :--- | ---: | ---: | ---: | :--- |
| **Live Refactoring Sessions** (`lab.knobs`) | `6` logged pilot sessions | `126,119` tok | `29,190` tok | **`4.32×` aggregate** (`8.03×` unweighted mean, up to **`23.79×`**) | `66.7%` cache hits · **`1` `OVER_COMP_TAX!` caught** on `PILOT3-HOURS` |
| **7-Day Production Git Replay** (`knobs_gex_replay`) | `207` merged tickets (`718` files) | `8,936,319` tok | `1,815,903` skel / `3,068,165` adaptive | **`4.92×`** skel / **`2.91×`** adaptive | Saved `5.87M–7.12M` tok · high-$R_{\text{rework}}$ bounced **`+8.1 pt`** more |
| **Wide Multi-Language Benchmark** (`GEX-5078`) | `150` shipped tickets + boot docs | `16,555,505` tok | `1.45M` sidechain / `4.42M` full-diff | **`11.40×`** sc / **`4.58×`** med full-diff | **`150/150` lossless** · **`150/150` KV prefix intact** (`4.54×` vs raw-cached) |
| **Full-Repo Parser Stress Sweep** | `8,570` multi-language files | Entire repo | `38.69 s` total (`p50 = 1.93 ms/file`) | `p95 = 16.10 ms/file` | **`0` parse errors** · `977/977` lossless spans checked across `300` files |
| **Prism on Its Own Repo** | `44` tracked `.py` + `.md` files | `143,281` tok | `18,400–33,028` tok (`233 ms` CPU) | **`4.34×–7.79×`** | Turn-2 `FrozenPrefixSession`: **`9.67×`** cached-equiv win vs naive re-send |
| **Zero-Dep C++20 Header Skeletonizer** | `7` real `libgex_*` headers (`137` syms) | `25,467` tok | `5,023` tok | **`5.07×`** (up to **`9.05×`**) | **`100%` lossless** span hydration across all `7` headers |

### Track B — Fleet Outcome Across 170 Refactored Libraries (`205` Modules, `39` Domains)

These numbers summarize the **167 Prism 3-space batch pilots** (`155` Claude + `12` Gemini) plus **`3` Dec 12 FFI-verdict pilots** built using Prism's 3-space spectroscopy and mechanical-gate recipe:

| Metric (`n=167` Prism 3-Space Pilots) | Min | P25 | **Median** | P75 | Max | Fleet Total / Coverage |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| **Native ARM64 8-Thread Speedup** | `35.7×` | `325.0×` | **`480.3×`** | `939.0×` | **`32,677×`** *(or `50,176×`)* | `163/167` ≥ `100×` · `78/167` ≥ `500×` · `34/167` ≥ `1,000×` |
| **Native ARM64 1-Thread Speedup** | `16.9×` | `64.5×` | **`97.8×`** | `209.3×` | `7,503×` | Single zero-copy `std::span` batch FFI call (`4.76×` med 1T→8T scaling) |
| **Standalone WASM 1T (Node V8)** | `9.4×` | `46.3×` | **`73.7×`** | `141.9×` | `4,429×` | `63/167` ≥ `100×` · **`0` host imports** (browser / edge ready) |
| **Compiled Footprint (`.text` / `.wasm`)** | `2.2 KB` / `3.8 KB` | `24.9 KB` / `24.6 KB` | **`39.9 KB` / `41.0 KB`** | `55.5 KB` / `60.2 KB` | `247.1 KB` / `332.3 KB` | `4.82 MB` Py S1 → `7.19 MB` ARM64 `.text` & `7.63 MB` `.wasm` |
| **Space-3 ARM64 `P4` → WASM Code `P4`** | `13.2×` → `0.65×` | `120.2×` → `0.89×` | **`192.4×` → `1.11×`** | `280.3×` → `1.33×` | `1,445.9×` → `14.42×` | Median **`167.9×` crystal collapse** (peak **`1,643.0×`**) |
| **Space-3 Shannon Entropy (`H_byte`)** | `6.33 b/B` | `6.62 b/B` | **`6.70 b/B`** | `6.75 b/B` | `7.02 b/B` | ARM64 `6.70 b/B` (`11.60 b/word`) vs WASM Code `5.42` vs `.pyc` `5.27` |
| **Differential Fuzzing & Sanitizers** | `1,413` | `28,512` | **`30,001` checks** | `34,000` | `276,535` | **`4.81M+` checks (`n=140` explicit), `0` drift** · `170/170` ASan/UBSan & TSan clean |

---

## Five Reasons to Use Prism

### 1. Cut Context Bills by `4×–24×` Without Hiding Rework Tax

Naive context compressors optimize a single vanity metric — **Turn-1 input token reduction** — and stay silent when over-compression causes an agent to miss an edge case, hallucinate a signature, bust the provider prompt cache, and burn four repair turns fixing its own mistake.

Prism treats context like a studio multiband rack (`prism/bands.py`) paired with a byte-locked KV-cache prefix (`FrozenPrefixSession`) and an honest total-cost ledger (`lab/knobs.py`):

- **Role-aware protection:** Types, contracts, unit definitions, and invariants stay fuller while giant runbooks, boilerplate, and unrelated files compress hard (`12:1`).
- **Warm guard contours (`[contour]`):** Even non-focused symbols retain exact `assert`, `raise`, boundary `if`, SQL `CONSTRAINT`, and `return` lines plus `# glue: <->` caller/callee edges so the agent sees the walls without paying for every function body.
- **Byte-locked prompt caching:** On Turn 2+, exact hydrated line spans append strictly to the tail of the prompt — keeping Turn 1 at cheap **`0.10×`** cache reads instead of **`1.25×`** cache rewrites (`4.54×` cached-cost win across `150` real tickets; `9.67×` on Prism's own repo).
- **Self-auditing `OVER_COMP_TAX!` detection:** Look at the `lab.knobs` session leaderboard from real refactoring pilots:

| Rank | Session | Raw → Compressed | Ratio | Tokens Saved | Compute Units | What Prism Learned |
| ---: | :--- | ---: | ---: | ---: | ---: | :--- |
| 1 | `PILOT5-AP-MATCH` (`libgex_ap_match`) | `37,843 → 1,591` | **`23.79×`** | `36,252` | `1,591.0` | `VERIFIED` · `0` drift across `114,048` fuzz checks |
| 2 | `PILOT2-LIBTICKET` (`lab/libticket.py`) | `26,054 → 3,752` | **`6.94×`** | `22,302` | `3,752.0` | `VERIFIED` · typed algebraic ticketing DAG (`16/16` invariants) |
| 3 | `AGENT5-COARCH` (native swarm recipe) | `21,748 → 1,761` | **`12.35×`** | `19,987` | `1,761.0` | `VERIFIED` · caught `job_time` P0 + `native/common/` ABI layout |
| 4 | `PILOT3-HOURS` (`libgex_hours`) | `18,301 → 8,576` | **`2.13×`** | `9,725` | **`17,485.2`** | **`OVER_COMP_TAX!`** · `4` `MODEL` hydrations triggered `MODEL → loosen_default` |
| 5 | `PILOT1-BILLING` (`libgex_billing`) | `15,902 → 8,734` | **`1.82×`** | `7,168` | `8,734.0` | `VERIFIED` · `135/135` oracle + `19,663` diff pairs, `0` drift |
| 6 | `PILOT4-GPS` (`libgex_gps`) | `6,271 → 4,776` | **`1.31×`** | `1,495` | `2,089.5` | `0` rework hydrations · `344/344` oracle + `31.7 KB` WASM |

`PILOT3-HOURS` is the proof of honesty: squeezing `MODEL` too hard looked like a `2.13×` input win on Turn 1, yet drove `4` rework hydrations and `17,485` compute units (`~11×` more compute than `PILOT5-AP-MATCH`). Prism flagged it automatically instead of burying it, and the 207-ticket historical replay confirmed the underlying signal: tickets scored **high** $R_{\text{rework}}$ bounced **`+8.1` percentage points more often** (`85.7%`) than **low**-risk slices (`77.6%`).

---

### 2. A Zero-LLM 3-Space Oscilloscope Validated Across 167 Real Libraries

Most teams guess whether a refactor is clean, tight, or bloated. Prism's spectroscopy tools (`lab/spectrum.py`, `lab/cpp_study.py`, and `lab/gex_3space.py`) measure code deterministically across **Space 1 (Source)**, **Space 2 (Assembly / WAT)**, and **Space 3 (Binary Machine Code)** — and running them across **167 production libraries** confirmed two structural laws at scale:

| Space & Target (`n=167` Libraries) | Median `BND%` | Median Shannon `H` | Median `P4` Peak | Empirical Meaning |
| :--- | :---: | :---: | :---: | :--- |
| **Space 1 — Pure Python** (`gex/*.py`) | `8.00%` *(mean `8.19%`)* | `7.27 b/tok` *(typical)* | n/a | Open-world dynamic source; rich semantic hints, unguarded runtime types |
| **Space 1 — C++20 Core / Full TU** | `5.70%` / `6.60%` *(peak `18.0%`)* | `6.7–7.2 b/tok` | n/a | Closed-world `enum class`, `std::span`, `constexpr`, and `struct_size` ABI walls |
| **Space 2 — Native ARM64 ASM (`-O2`)** | **`1.60%`** | `5.7 b/tok` | n/a | Compile-time types & concepts evaporate during lowering (`0` RTTI/vtables) |
| **Space 2 — WASM WAT (`-O2`)** | **`0.10%`** | `5.2 b/tok` | n/a | Nearly total semantic boundary evaporation in stack IR |
| **Space 3 — CPython `.pyc` `co_code`** | — | `5.27 b/B` | `1.30×` | 2-byte wordcode baseline |
| **Space 3 — Standalone `.wasm` Code** | **`0.00%`** | `5.42 b/B` *(`5.57` tot)* | **`1.11×`** | Variable-length LEB128 bytecode melts cleanly to permutation noise (`~1.0×`) |
| **Space 3 — Native ARM64 `.text`** | **`0.00%`** | **`6.70 b/B`** *(`11.60` word)* | **`192.4×`** | Dense fixed 32-bit instruction crystal; `167.9×` median collapse into WASM |

Two practical engineering takeaways fall directly out of this table:

1. **Boundaries evaporate to `0.0%` in Space 3 — enforce them at Space 1 and the C ABI:** Because zero compile-time type bits survive into `.text` or `.wasm`, undefined behavior and ABI mismatches are invisible at runtime. That is why every Prism-guided pilot pairs closed-world C++20 types (`enum class`, `std::span`, `-fno-exceptions -fno-rtti`) with explicit `struct_size` / alignment / bounds checks at the C boundary and zero native mutable globals.
2. **Spectroscopy catches abstraction bloat and calibration limits honestly:** Earlier (`docs/cpp-and-benchmarks.md`), untyped Cython produced a **`701.8×`** `P4` boilerplate crystal (`78 KB` `.text`, `0.98×` slower than Python), whereas tight C++20 collapsed it `93×` to **`7.56×`** (`1 KB`). At `n=167` scale, Prism also exposed an honest calibration nuance: while compact contract-heavy kernels like `libgex_billing` hit **`18.0%`** C++ `BND%` (over `3×` Python's `5.5%`), large zero-libc string/date-formatting kernels average **`5.7%`** `BND%` because Prism's default token lexicon was tuned on Python/English contracts rather than bit-level ASCII loops — a real finding guiding future multilingual/polyglot lexicon work (`Note 12`).

---

### 3. Prism Tells You When *Not* to Refactor (Saving You From Negative-ROI Traps)

Any benchmark blog can cherry-pick a `1,000×` loop. What makes Prism valuable in daily engineering is that its **pre-flight profiling + per-call vs. batch FFI benchmarking + automatic fallback discipline** reliably identifies when native code is a **net loss**:

| Library / Case | Per-Call / End-to-End Result | Batched 8T Result | Verdict From Prism Workflow |
| :--- | :---: | :---: | :--- |
| **`libgex_hourly_shift`** *(Dec 12)* | **`0.22×`** (`5.28 µs` vs `1.15 µs` Py — **`4.6×` slower**) | Batch ABI / `1.45 KB` WASM | **Keep Python as default home**; use only via batch ABI or browser WASM |
| **`libgex_billed_rates`** *(Dec 12)* | **`0.30×`** (`0.918 ms` vs `0.271 ms` Py — **`3.4×` slower**) | — | **Do not wire for speed**; `ctypes` marshaling dominates small period lists |
| **`libgex_ap_copies`** | **`0.49×`** per-batch `ctypes` (`2.77 s` vs `1.36 s` Py) | **`85.3×`** 8T / `18.6×` 1T batch | **Batch across the seam** (`38×` jump from per-batch to batched 1T) |
| **`libgex_billing`** | `1.39×` per-scalar `ctypes` (`96%` FFI overhead) | **`1,378×`** 8T / `461×` 1T batch | **Zero-copy typed arrays (`UnitCode` + `array('d')`)** or stay in Python |
| **`libgex_wip_capital`** *(Dec 12)* | `1.32×–1.75×` end-to-end (`75.3 ms` vs `99.1 ms`) | C++ core is `~13 ms`; `~62 ms` is Python attr reads | **Marginal ROI** unless callers pass pre-packed buffers (`2.13 KB` WASM ready) |
| **`libgex_notation`** | *Evaluated via `cProfile` before writing C++* | **DROPPED** | `87.8%` LRU-cached + `73%` C-level `re.Pattern.search`; promoted `libgex_gps_route` instead |

The 429,653-case cross-family audit (`docs/cpp-and-benchmarks.md`) reinforced this exact rule: **never silently wire native FFI into pure-logic Python modules by default** (which risks shadowing edits to Python constants and makes scalar wrappers slower). Land pure kernels unwired first, wire only measured batch callers, and keep `GEX_DISABLE_NATIVE=1` as an always-tested fallback.

---

### 4. Closed-World Ratcheting + Mandatory Mechanical Gates Catch Real Bugs

Token compression alone is never enough — Prism pairs compressed agent context with **mandatory, non-negotiable verification gates** (`pytest` Native ON + Fallback OFF, ASan+UBSan, TSan, zero-import WASM Node verification, and adversarial differential fuzzing against verbatim `origin/main` Python):

- **`4,806,381+` differential fuzz checks** across the `140` reports with explicit fuzzer totals — led by `libgex_resolve_shift` (`276,535` checks), `libgex_resolve_keys` (`114,492`), `libgex_ap_match` (`114,048`), `libgex_cell_parsers` (`95,788`), and `libgex_textsearch` (`66,048`) — with **`0` drift**.
- **`170/170`** libraries pass **ASan + UBSan** and **TSan** with zero leaks, zero undefined behavior, and zero multi-threaded data races (including zero mutable native globals verified via `nm -m` on ARM64; WASM static `.bss` scratch strictly isolated under `#if defined(__wasm__)`).
- **12+ real upstream bugs discovered in mature production Python:** Forcing every function into a closed domain immediately exposed silent dark-matter bugs that unit tests had missed for months — including `GEX-5082` (`_even` 1-ULP overshoot), `GEX-5089`–`5103`, whitespace-only vendor/canonical shadowing in `ap/copies.py`, DST wait and `"bcy"` unit-list drift between `billing/onsite.py` and `load_size.py`, comma-only money / `"²"` / invalid-date `ValueError` crashes in `ar/aged_receivable.py`, and `date.max` `OverflowError` quirks in `schedule/dated.py`.

The same closed-world design discipline applies equally to pure-Python agent infrastructure — demonstrated by sibling Prism libraries **`lab/libticket.py`** (`355L` algebraic ticketing DAG with `WaitState` and `MAX_ROUNDS=2` circuit breakers) and **`lab/libagreement.py`** (`429L` 3D+4D typed governance linker).

---

### 5. Zero Dependencies, Model-Agnostic, Local-First, and Fast

Unlike SaaS context proxies or model-specific wrappers:

- **Pure Python 3.10+ stdlib core (`prism/`):** Enforced in CI by `tests/test_zero_deps.py`. Runs in milliseconds (`p50 = 1.93 ms/file`, `38.69 s` for `8,570` files) with no GPU, no vector database, and no external API calls.
- **Model-agnostic:** Works identically with **Claude, Gemini, GPT, or local models** — zero hardcoded model IDs; the 170-library fleet itself was built across both Claude (`158` pilots) and Gemini (`13` pilots) sharing the same specs and registry.
- **Local-first Blue-Team security (`prism/hub.py`):** Loopback-only (`127.0.0.1`), per-launch `0600` bearer token, refuses foreign `Origin`/`Host` headers and arbitrary HTTP command execution, and logs telemetry metadata only (never source code or secrets).

---

## Leaderboard Highlights Across the 170 Refactored Libraries

### Top 10 by Native ARM64 8-Thread Speedup

| Rank | Library | Domain | ARM64 8T | ARM64 1T | WASM 1T | `.wasm` | Baseline & Parity Note |
| ---: | :--- | :--- | ---: | ---: | ---: | ---: | :--- |
| 1 | `libgex_ap_match` | `ap` | **`50,176×`** *(`71.2×`)* | `7,503×` *(`10.7×`)* | `4,429×` *(`6.3×`)* | `21.5 KB` | `50,176×` vs naive 12.5M all-pairs; `71.2×` vs bucketed exact (`114k` fuzz, `0` drift) |
| 2 | `libgex_gps_stops` | `gps` | **`32,677×`** | `6,435×` | `4,323×` | `22.0 KB` | `origin/main` 50k `stops_for_loads` (`28.49 s → 0.87 ms`; `608×` on 2.5M cycles) |
| 3 | `libgex_schedule_dated` | `schedule` | **`6,854×`** | `1,075×` | `1,026×` | `24.4 KB` | 8,192 multi-year schedules / `385.5k` days (`5.29 s → 0.77 ms`; `31k` fuzz, `0` drift) |
| 4 | `libgex_fuel_odometer` | `fuel` | **`6,467×`** | `877×` | `565×` | `60.5 KB` | 100k fills (`744×` on 1k full scenarios) |
| 5 | `libgex_bid_wsdot` | `bid` | **`5,640×`** | `1,195×` | `872×` | `76.0 KB` | 250k bid-item matches (`82.6×` on 2k full specs) |
| 6 | `libgex_maint_positions` | `maint` | **`3,137×`** | `639×` | `526×` | `19.6 KB` | 250k tire positions (`1,389×` on 25k fleets) |
| 7 | `libgex_notify_approvals` | `notify` | **`2,975×`** | `536×` | `399×` | `32.7 KB` | 5k approval queues (`196×` on 200k replies) |
| 8 | `libgex_ap_split` | `ap` | **`2,798×`** | `656×` | `471×` | `36.1 KB` | 50k rebills (`239×` on 50k splits) |
| 9 | `libgex_cell_parsers` | `model` | **`2,418×`** | `608×` | `544×` | `15.4 KB` | 500k money / Excel serial / date / week parses (`95.8k` fuzz, `0` drift) |
| 10 | `libgex_hours` | `billing` | **`2,197×`** | `329×` | `167×` | `8.5 KB` | 100k overlapping shift/DST calculations (`0` drift) |

### Compact Zero-Import WASM & Spectroscopy Standouts

| Distinction | Leader | Measured Value | Why It Matters |
| :--- | :--- | :--- | :--- |
| **Smallest 0-import `.wasm`** | `libgex_hourly_shift` / `libgex_wip_capital` | **`1.45 KB`** / **`2.13 KB`** | Trivially embeddable in browsers or Cloudflare Workers with zero runtime glue |
| **Smallest High-Speed `.wasm`** | `libgex_pit_witness` / `libgex_schedule_due` | **`3.77 KB`** (`191×` WASM / `1,272×` 8T) · **`4.28 KB`** (`383×` WASM / `1,451×` 8T) | Sub-5 KB standalone binary delivering `>100M` checks/sec in V8 |
| **Largest `P4` Crystal Collapse** | `libgex_bid_invites` | **`1,643.0×`** (`ARM64 1,445.9× → WASM Code 0.88×`) | Dramatic confirmation of fixed-width ARM64 vs. LEB128 WASM spectral physics |
| **Highest Space-3 Entropy** | `libgex_chart_bucket` | **`7.020 b/B`** (`8.6 KB` `.text`) | Approaches dense theoretical information packing in compiled ARM64 machine code |
| **Highest Space-1 C++ `BND%`** | `libgex_billing` | **`18.00%`** (vs `5.50%` Python) | Explicit `UnitCode` enums + Shewchuk exact math lift source contracts `3.3×` |

---

## Honest Boundaries: When to Use Prism (and When to Skip It)

| Situation | Recommendation |
| :--- | :--- |
| **Multi-file feature work, debugging, or refactoring (`15k–250k+` raw tokens)** | **Use Prism.** Skeleton + sidechain focus + `FrozenPrefixSession` delivers `4×–11×` token savings while keeping KV caches intact (`0.10×` read). |
| **Multi-agent / parallel refactoring at scale (Claude + Gemini)** | **Use Prism.** Shared task packets (`prism.hub`), `lab.knobs` telemetry, and `R_rework` risk presets prevent context bloat and over-compression loops. |
| **Evaluating whether to port a Python module to C++20 / WASM** | **Use Prism + `cProfile` first.** Measure batch vs. per-call FFI overhead and run `lab.gex_3space` + differential fuzzing before wiring anything into production. |
| **One isolated `< 200`-line file with no neighbors** | **Skip solo compression** — pass it raw, or pull it in alongside its semantic neighborhood (callers, types, tests) where Prism's multiband rack shines. |
| **Untested code with no compiler, type-checker, or test oracle** | **Add a mechanical gate first.** Compression reduces token cost; it never replaces automated verification. |
| **Exact provider dollar accounting** | **Verify on provider receipts.** Prism's built-in estimator uses deterministic `UTF-8 bytes / 4` (great for relative ratios; exact BPE billing depends on tokenizer and cache tier). |

---

## Try Prism in 60 Seconds

```bash
# 1. Compress a codebase slice for a task while keeping guard & return contours readable
python3 -m prism prism/ --task "keep prompt cache frozen across turns" --warmth 0.55

# 2. Focus verbatim on one target symbol and duck unrelated code around it
python3 -m prism prism/ --key "prism/skeleton.py::compress_skeleton"

# 3. Pre-flight rework-risk check before Turn 1 (optional lab extra)
python3 -m lab.knobs risk --files prism/skeleton.py prism/bands.py

# 4. Inspect your cumulative session leaderboard & OVER_COMP_TAX audit
python3 -m lab.knobs review --sort saved
python3 -m lab.knobs analyze
```
