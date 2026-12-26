# Why We Are Building With C++20 (and Standalone WASM) — Plus Complete Verified Benchmarks

> **Navigation:** [Docs Hub](README.md) · [How Prism Works](how-prism-works.md) · [Operator Runbook](running-and-working-with-prism.md) · [Agents & MCP](agents-and-mcp-architecture.md) · [Math & Binning](binning-and-mathematics.md) · [ASCII Fluid Lab](ascii-fluid-generator.md) · [Glossary](glossary.md) · [Roadmap](ROADMAP.md)

A reasonable question for any Python-first codebase is: *why invest in C++20 and standalone WebAssembly when Prism itself is written in Python?*

The short answer is that **Prism's compression thesis and Modern C++20's type system are the same mathematical idea applied at two ends of the stack** — and our empirical measurements across both [`lab/cpp_study.py`](../lab/cpp_study.py) and **5 production C++20 + Standalone WASM pilots** proved exactly where bare-metal compilation wins by `100×–2,130×` (and where profiling proves you should leave Python alone).

---

## Part I — Five Reasons We Build Compute Kernels in Modern C++20 + Standalone WASM

### 1. Closed-World Types Expose Rabbit Holes & Dark-Matter Parameters in Space 1

Dynamic scripting languages (`Python`, untyped `JS`, raw `C` void pointers) are **open-world primitive environments**: any function can quietly accept an unbounded set of types, `None`, malformed strings, or out-of-range scalars ("dark-matter parameters"). That unboundedness is what sends both humans and LLMs down expensive **rabbit holes** — writing branches to defend against infinite input spaces that never exist in production ([Note 11](../notes/11-rhd-dataset-latex-and-domain-ratcheting.md)).

Modern C++20 forces **domain ratcheting** up front:
- Every integer width (`int32_t`, `uint64_t`) has compiler-enforced finite bounds (`INT_MIN`..`INT_MAX`).
- Tagged enums (`enum class UnitCode`), `std::variant`, `std::optional`, `std::span<const double>`, and C++20 `concepts` bound the problem domain to a finite closed set in **Space 1 (Source)** *before* a single line of code executes.
- When an exception parameter shows up in real data, you consciously expand the tagged type — never speculatively beforehand.

### 2. Modern C++ `std::` Vocabulary Is Lossless Compression (`C → C++` ≈ `Raw Repo → Prism`)

When we ran [`lab/cpp_study.py`](../lab/cpp_study.py) across **8 Old C-style vs. Modern C++20 standard-library pairs** ([Note 13](../notes/13-cpp-asm-binary-case-study.md)), Prism discovered something remarkable:
- At **`-O0`**, Modern C++ templates emit a large, highly crystalline abstraction tower (`1,826 B`, $P_4 = 46.96\times$, $H = 4.90$ bits/byte).
- At **`-O2`**, the optimizing compiler **melts the entire abstraction tower away**, shrinking Modern C++ to **`288 B`** — **`16%` smaller than Old C-style loops (`342 B`)** — while raising Shannon entropy to **`5.57` bits/byte** and dropping $P_4$ to **`3.74×`**.

In other words, **Modern C++ `std::` is the zero-overhead compression vocabulary**, and **C is the uncompressed open-world primitive stream**. That exact relationship mirrors Prism: high-level typed contracts (`TYPES`, `CONTRACT`, `UNIT`) compress away thousands of tokens of repetitive boilerplate while compiling down to tighter, cleaner machine behavior.

### 3. The Three-Space Laws Make Undefined Behavior & Boilerplate Measurable

Studying code simultaneously across **Space 1 (OOP/Source)** → **Space 2 (Assembly)** → **Space 3 (Binary Machine Code)** revealed two empirical laws ([Note 13](../notes/13-cpp-asm-binary-case-study.md)):

```mermaid
flowchart LR
    S1["Space 1: Source / OOP<br/>High BND (12.9% -> 23.7%)<br/>Human & LLM Contracts"] -->|"Compiler (-O2)<br/>Shannon Compression"| S2["Space 2: Assembly<br/>BND drops to 0.1%<br/>Explicit Registers & Jumps"]
    S2 -->|"Assembler & Linker"| S3["Space 3: Binary (.dylib / .wasm)<br/>BND = 0.0% · High Entropy H<br/>ARM64 P4=60-138x vs WASM P4=0.76-0.98x"]
```

1. **The BND Evaporation Law:** Explicit semantic boundaries (`BND`) evaporate from **`12.9%`** (Space 1 C++20) → **`0.1%`** (Space 2 Assembly) → **`0.0%`** (Space 3 Binary). Because Space 3 has zero runtime knowledge of Space 1's types, dynamic casts, out-of-bounds indices, and signed overflows become **[Undefined Behavior (UB)](https://en.wikipedia.org/wiki/Undefined_behavior)** — demonstrated live in `08_overflow_ub`, where `-O2` legally deletes all `14` signed-overflow guard branches down to `0` (`16 B`)!
2. **The Optimization–Linkability Conservation Law:** You *can* hot-swap or recall compiled functions without recompiling *only* across explicit, un-inlined Space-1 ABI seams (`extern "C"`, typed `std::span` batch structs). Once `-O2` inlines across a boundary, the seam disappears from Space 3 — proving why **strict C ABI + shared `abi.h` boundaries** are mandatory for safe native integration.

### 4. One C++20 Source Compiles to Both Multi-Core Bare Metal and Zero-Glue Standalone `.wasm`

Every production native kernel builds from the **same single C++20 core header** into two targets:
- **Native Shared Library (`.dylib` / `.so`):** Full ARM64/x86 SIMD + `std::thread` multi-core parallelism (`100×–2,130×` over Python), hardened in CI with **ASan + UBSan + TSan** (`-fsanitize=address,undefined` and `-fsanitize=thread`).
- **Standalone Zero-Import WebAssembly (`.wasm`):** `13.6–31.5 KB` self-contained binaries with **zero WASI/host imports**, deterministic linear-memory scratch (guarded strictly under `#if defined(__wasm__)` so native multi-threaded servers like `uvicorn` never hit static global data races), ready to run identically in browsers, Cloudflare Workers, or sandboxed runners.

### 5. Zero-Copy Batch `std::span` Seams + Automatic Fallback Beat Per-Scalar FFI

Our very first pilot (`libkern_rates`) proved an essential architectural lesson:
- Calling C++ **one scalar at a time** over Python `ctypes` only gained **`1.39×`** (`248.0 ms → 178.2 ms`) because FFI marshalling dominated the actual math.
- Crossing the ABI boundary **once per batch** using flat typed buffers (`array('d')` + compact `UnitCode` enums → `std::span<const double>`) jumped to **`461×` single-threaded** (`0.538 ms`) and **`1,378×` on 8 threads** (`0.180 ms`)!
- Every wrapper uses a shared loader (`app/_native_loader.py`) supporting **`APP_DISABLE_NATIVE=1`** for automatic, bit-identical pure-Python fallback — verified by running the entire **`2,898`-test suite** both Native ON and Native OFF.

> **Discipline gate (Profile before rewriting):** We **never** rewrite a module to C++ on intuition alone. On one candidate parser module, `cProfile` proved `notation.py` was already `87.8%` LRU-cached with `73%` of remaining runtime spent inside CPython's C-level `re.Pattern.search`. We **dropped** `libkern_notation` immediately and promoted `libkern_route` instead — turning wasted engineering into a verified `6.0×` drop-in win (`0.714 ms` 50k-point WASM RDP thinning).

---

## Part II — Complete Verified Benchmark Suite

Every figure below comes directly from reproducible local runs across Prism (`v0.22.0`–`v0.25.0` shipped native engine plus earlier foundation and pilot studies). Nothing is extrapolated or synthetic-marketing fluff; caveats are listed beside every table.

### 0. Shipped Prism Native C++20 + 0-Import `.wasm` Engine (`v0.22.0–v0.25.0`, `native/`)

Shipped live inside Tier B PyPI wheels (`prism-tokens`: `macosx_11_0_arm64` linking strictly `/usr/lib/libSystem.B.dylib`; `manylinux_2_28_{x86_64,aarch64}` linking strictly `GLIBC <= 2.28`; plus 100% pure-Python `py3-none-any` fallback and `1,502,656 B` / `1.43 MiB` 0-import standalone `.wasm`).

Unprofiled 3-run median wall times (`0` parity diffs vs. `PRISM_DISABLE_NATIVE=1` across Python 3.10 and Python 3.15; `3,353` unique injected OOM sites / `6,706` Release + ASan+UBSan checks with `0` leaks):

| Target | Pre-Opt Baseline | Opt-A Pure-Py (`P`) | Native C++20 (`libprism_native`) | Speedup vs. `P` | Speedup vs. Baseline |
|---|---:|---:|---:|---:|---:|
| **`prism-30f`** (`30` files) | `13,722.7 ms` | `1,199.1 ms` | **`105.6 ms`** | **`11.09×`** | **`~130×`** |
| **`prism-full`** (`319` files) | `~77,731 ms` *(485f)* | `4,825.9 ms` | **`531.0 ms`** | **`9.31×`** | — |
| **`pip-200f`** (`200` files) | — | `1,521.5 ms` | **`248.4 ms`** | **`5.96×`** | — |
| **`pip-700f`** (`700` files) | — | `4,433.7 ms` | **`634.7 ms`** | **`6.89×`** | — |
| **`fmt-5f`** (C++20, `103` total) | `3,895.3 ms` | `561.8 ms` | **`107.9 ms`** | **`4.98×`** | **`~36×`** |

*Controls:* `PRISM_DISABLE_NATIVE=1` forces 100% pure-Python stdlib execution; `PRISM_REQUIRE_NATIVE=1` fails closed if no native shared library loads. See [`docs/release-0.22.0.md`](release-0.22.0.md) and [`docs/WHITEPAPER.md`](WHITEPAPER.md) §6 for full C++20 module inventory.

---

### 1. Prism Core on Its Own Unified Repository

**Scope:** All **44 tracked `.py` + `.md` files** in `/path/to/prism` (`143,281` estimated raw tokens, `676` extracted events). CPU time: **`228 ms`** extraction + **`4.7 ms`** compression, **0 LLM calls**, **0 external deps**.

| Workflow Mode | Prompt Tokens | Ratio vs. Raw | Reduction | Detail |
|---|---:|---:|---:|---|
| **Raw repo dump** (44 files) | `143,281` | `1.00×` | `0.0%` | Every byte of every file |
| **Default Multiband Skeleton** | `33,028` | **`4.34×`** | **`76.9%`** | 86 full, 540 stubs, 50 addresses |
| **Task-Filtered (`--task`)** | `30,217` | **`4.74×`** | **`78.9%`** | Top 5 task hits full, 661 stubs, 10 addresses |
| **Sidechain Duck + 41 1-Hop Call Guards** | `18,400` | **`7.79×`** | **`87.2%`** | Key lossless + 41 immediate callers/callees at `[stub]` |
| **FrozenPrefix Turn 2 (+2 Hydrated Spans)** | `19,016` *(+617)* | **`7.53×`** | **`86.7%`** | `prefix_intact=True`: `2,457` cached-equiv vs. `23,770` naive (**`9.67×` cache win**) |
| **5-File Feature Node (`prism.hub`, ducked)** | `5,580` *(from 29,425)* | **`5.27×`** | **`81.0%`** | Minimal node packet + 1-hop neighbor notes |

---

### 2. Peer-Learning Dogfooding & Zero-Dep C++20 Skeletonizer

| Corpus | Raw Tokens | Compressed Tokens | Ratio | Verification |
|---|---:|---:|---:|---|
| **Prism Spec Corpus** (8 core files) | `77,827` | `18,297` | **`4.25×`** | Used to audit Prism itself (`LEARN-01..12`) |
| **10 Open-Source Peer READMEs** (`rtk`, `headroom`, `claw-compactor`, `tokenfold`, `sqz`, `sigmap`, `Baize`, `TOMC`, `engram`, `claude-context-optimizer`) | `71,877` | `10,898` | **`6.60×`** | Exposed 6 concrete dogfooding bugs promoted to `LEARN-01`/`LEARN-02` |
| **7 Production C++20 Headers** (`extract_cpp_skeleton`, `137` extracted symbols) | `25,467` | `5,023` | **`5.07×`** *(up to **`9.05×`** on `reconcile_core.hpp`)* | **`100%` lossless** span hydration verified across all 7 headers |

---

### 3. 7-Day Real-World Production Git Replay (`knobs_replay.jsonl`)

**Scope:** **207** real merged production code tickets touching **718** source files over 7 consecutive days of engineering work.

| Metric | Measured Result | Honest Takeaway |
|---|---:|---|
| **Raw Slice Volume** | `8,936,319` tokens | Total raw source across 207 ticket file slices |
| **Default Skeleton Volume** | `1,815,903` tokens (**`4.92×`**, `-7.12M` tok) | Pure multiband skeleton compression |
| **Risk-Adaptive Volume (`R_rework` presets)** | `3,068,165` tokens (**`2.91×`**, `-5.87M` tok) | Automatically loosens elevated/high-risk slices to avoid `OVER_COMP_TAX!` |
| **Follow-up / Bounce Rate by $R_{\text{rework}}$ Tier** | `low`: **`77.6%`** (`59/76`) · `elevated`: **`85.5%`** (`100/117`) · `high`: **`85.7%`** (`12/14`) | Real **`+8.1 pt`** empirical tilt — confirms $R_{\text{rework}}$ is helpful advisory telemetry, *never* a replacement for mechanical gates |

---

### 4. Old C-Style vs. Modern C++20 Three-Space Study (`lab/cpp_study.py`)

Reproduce anytime via `python3 -m lab.cpp_study --opt both` ([Note 13](../notes/13-cpp-asm-binary-case-study.md)):

| Measurement | Old C-Style | Modern C++20 (`std::`) | Meaning |
|---|---:|---:|---|
| **Mean Binary Size at `-O0`** | `582 B` | `1,826 B` (`P4 = 46.96×`, `H = 4.90`) | Unoptimized templates form a large periodic abstraction crystal |
| **Mean Binary Size at `-O2`** | `342 B` | **`288 B`** (`-16%` overall mean; `+3.45%` excluding `07_dispatch`) | `-O2` melts `std::` abstractions; dispatch pair drives the overall mean reduction |
| **Space 1 → 2 → 3 `BND` Density** | — | **`12.9% → 0.1% → 0.0%`** | Semantic boundaries evaporate completely before Space 3 |
| **`08_overflow_ub` Signed Overflow Guard** | — | **`14 → 0` branches (`16 B`)** at `-O2` | Compiler legally deletes UB-guarded branches, proving UB visibility in Space 3 |

---

### 5. Four-Stage Rate-Conversion Micro-Benchmark (`100,000` Evaluations)

| Stage | Runtime (100k) | Speedup vs. Python | Binary Size | $P_4$ Peak | Notes |
|---|---:|---:|---:|---:|---|
| **1. Pure Python** | `665.5 ms` | `1.00×` | — | — | Baseline dynamic interpreter |
| **2. Untyped Cython** | `677.1 ms` | **`0.98×` (slower!)** | `77,960 B` | **`701.8×`** | `93/126` yellow lines; giant `PyObject*` boilerplate crystal |
| **3. Type-Ratcheted Cython** | `1.77 ms` | **`376×`** | `20,804 B` | — | `4/134` yellow lines after static `cdef` ratcheting |
| **4. Native C++20** | — | Bare metal | **`1,020 B`** | **`7.56×`** | `23.7%` Space-1 `BND`, zero Python runtime glue |

---

### 6. Five Production C++20 + Standalone WASM Pilots

All 5 pilots share a unified C ABI header (`native/common/include/abi.h`, `parallel.hpp`) and Python loader (`app/_native_loader.py`), with **`2,898 / 2,898` tests passing Native ON**, **`2,898 / 2,898` passing `APP_DISABLE_NATIVE=1` Fallback**, and **ASan + UBSan + TSan + 0-import Standalone `.wasm` green on all 5**:

| Pilot Library | Workload | Pure Python | Native 1-Thread | Native 8-Thread | Standalone `.wasm` | ARM64 vs. WASM Spectrum | Mechanical Gate |
|---|---|---:|---:|---:|---:|---|---|
| **`libkern_rates`** | Rate/unit conversion batch | `248.0 ms` *(per-scalar ctypes: `178.2 ms` = `1.39×`)* | `0.538 ms` (**`461×`**) | **`0.180 ms` (`1,378×`)** | `14.5 KB` · `16.25 ms` (**`15.3×`**) | ARM64 `P4 = 60.56×` vs. WASM `0.76×` | `135/135` + `19,663` diff pairs |
| **`libkern_shifts`** | 100k shift/DST calculations | `1,006.2 ms` | `10.0 ms` (**`100.6×`**) | **`1.62 ms` (`619.8×`)** | `17.3 KB` (0-import) | Clean DST boundary parity | `194+` tests + DST parity |
| **`libkern_geo`** | 100k fixes × 20 geofences | `2,244.95 ms` | `7.12 ms` (**`315×`**) | **`1.054 ms` (`2,130×`)** | `31.5 KB` · **`6.84 ms` (`328×`)** | ARM64 `P4 = 115.68×` vs. WASM `0.89×` (`H = 6.56`) | `344/344` tests |
| **`libkern_reconcile`** | 5k records (`12.5M`-pair sweep) | `125.8 s` naive / `178.6 ms` bucketed | `16.8 ms` (**`10.6×`** bucketed) | **`2.507 ms` (`71.2×` / `50,176×` all-pairs)** | `22.0 KB` · `28.4 ms` | ARM64 `P4 = 138.21×` (`H = 6.63`) vs. WASM `0.98×` | `368/368`, `1,025` ext, `114,048` fuzz checks (`0` drift) |
| **`libkern_route`** | 50k-point `thin + off_line + encode + decode` | `495.3 ms` | **`82.4 ms` (`6.0×` drop-in)** | — | `13.6 KB` · **`0.714 ms`** 50k RDP `thin` | Promoted after `cProfile` dropped `notation.py` | `158/158` tests |
| *`libkern_notation`* | *Evaluated & DROPPED* | — | — | — | — | *`cProfile`: `87.8%` LRU-cached + `73%` C `re.Pattern.search`* | *Correctly skipped — negative ROI* |

---

## Honest Measurement Boundaries

1. **Token counts use Prism's deterministic `UTF-8 bytes / 4` estimator** — great for apples-to-apples relative comparisons across modes, but always verify actual provider billing tokens (which vary by tokenizer and cache tier).
2. **Input compression ≠ automatic dollar savings.** Without `FrozenPrefixSession` (to keep KV caches at `0.10×`) and mechanical gates (to prevent `OVER_COMP_TAX!` rework loops), naive high compression can cost *more* total tokens than a well-warmed `warm_contour` pass.
3. **Micro-benchmarks measure batch kernels, not full HTTP/DB round-trips.** A `1,378×` rate-conversion kernel only saves wall-clock time on endpoints where math is a meaningful share of request latency — which is why **`cProfile` gating** (`libkern_notation` dropped, `libkern_route` promoted) is mandatory before every native rewrite.
4. **Cross-family second-read lessons (429,653-case differential & repo-rule audit):**
   - **Never wire pure-logic modules silently by default:** Default FFI interception broke pure-logic repo rules (core domain modules do no I/O or env lookup), created a silent shadowing footgun (editing Python constants did nothing while a `.dylib` was loaded), and made 8 of 17 single-call scalar wrappers *slower* than pure Python (`ctypes` FFI tax) while genuine batch calls won (`route.thin` `2.43×`, `route.encode` `3.51×`, `reconcile.keyed_twice` `3.24×`).
   - **Land `native/` unwired first, wire explicitly per measured batch caller:** Keeping `native/` libraries + C++ tests standalone clears every repo purity gate, and an adversarial 429,653-case differential sweep caught real C++ core edge cases (`29` Unicode whitespace code points in `libkern_rates`, `NaN`/`1e300` `double → int64` UB & low-ASCII decoding in `libkern_route`, `-0.0` sign in `libkern_shifts`, ASCII `0x1F` in Python 3 `re \s` for `libkern_reconcile`, and Neumaier `sum()` + CPython `math.hypot` + `**` precedence in `libkern_geo`) that unit tests alone missed.
