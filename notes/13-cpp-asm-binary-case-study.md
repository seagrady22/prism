# Note 10 — Three-Space Case Study: Old vs. Modern C++ → Assembly → Binary

*Date: 2026-12-10 · Status: Measured empirical study (Apple Clang 17.0.0, `arm64-apple-darwin24.6.0`, `-std=c++20`) · Reproducible script: [`lab/cpp_study.py`](../lab/cpp_study.py) · Tests: [`lab/tests/test_cpp_study.py`](../lab/tests/test_cpp_study.py).*

> *"There are 3 major spaces: problem domain OOP, machine code ASM, and binary executable. Though we can bound and compile the first 2 forms into the 3rd, the binary holds the compression — and dynamic casting, raw memory, and undefined behavior leave the 3rd space unbounded."*

---

## 1. Hypothesis & Experimental Setup

Earlier Prism experiments (`Note 00`, `Note 06`, and GEX rabbit-hole analysis) showed that explicit boundary density (`BND`: types, contracts, schemas, limits) strongly stabilizes high-level code. C++ is the cleanest laboratory in computer science for testing what happens to those boundaries as a program lowers through **three distinct physical spaces**:

```mermaid
flowchart LR
    S1["Space 1: Problem Domain (C++)<br/>Classes, Variants, Spans, Concepts<br/>High BND (11% - 22%) · Phase III Cloud"] -->|"Compiler Front/Mid-End<br/>(-O0 vs -O2)"| S2["Space 2: Machine Code (ARM64 ASM)<br/>Registers, Branches, Loads/Stores<br/>BND collapses (0.1% - 0.4%) · Phase II Crystal"]
    S2 -->|"Assembler (32-bit fixed words)"| S3["Space 3: Binary Executable (.text)<br/>Flat Byte Stream · 0 Type Bits<br/>High Shannon Density (5.6 - 6.4 b/B) · P4 Crystal"]
```

To compare **Old C++ (C++98/03 style)** against **Modern C++ (C++17/20 stdlib)** without algorithmic confounding, [`lab/cpp_study.py`](../lab/cpp_study.py) compiles **8 paired programs** doing the exact same computational work at both `-O0` (unoptimized) and `-O2` (optimized), then runs Prism's zero-LLM spectroscopy (`lab.spectrum`) across all three spaces:

| Pair | Task | Old C++ (`old`) | Modern C++ (`new`) |
| :--- | :--- | :--- | :--- |
| `01_dispatch` | 3-unit dispatch (`GAL`/`MGAL`/`TON`) | `virtual` + `dynamic_cast` + `new`/`delete` | `std::variant` + `std::visit` + `overloaded` |
| `02_bounds` | Clamped slice sum | raw `const int*`, `size_t` ptr arithmetic | `std::span<const int>` + `std::clamp` |
| `03_ownership` | Transform temp buffer | raw `new[]` / `delete[]` + early-return cleanup | `std::make_unique<int[]>` RAII |
| `04_optional` | Lookup + safe integer divide | sentinel `-1` / `bool*` out-parameter | `std::optional<int>` |
| `05_concepts` | Bounded generic accumulate | unconstrained C++98 template duck-typing | C++20 `std::integral` concept + `constexpr` |
| `06_algorithms` | Filter positive, square, sum | manual iterator loop + functor `struct` | `std::accumulate` + inline lambda |
| `07_strings` | Classify unit tag (`GAL`/`MGAL`/`TON`) | `const char*` + `strlen`/`strncmp` | `std::string_view` (`constexpr`) |
| `08_overflow_ub` | Scale `qty * 1000 + bonus` with overflow check | signed `int` UB check (`scaled < 0`, `total < scaled`) | `__builtin_mul_overflow` / `__builtin_add_overflow` + `numeric_limits` |

Reproduce locally:
```bash
python -m lab.cpp_study --opt both
```

---

## 2. Measured Results Across All Three Spaces

### A. Unoptimized (`-O0`) — The Template Boilerplate Crystal

| Pair | Var | C++ Bytes | C++ `BND%` | `H_cpp` | ASM Insns | Branches | ASM `BND%` | `.o` Bytes | `.text` Bytes | `H_byte` | `P4` Peak | Src/Bin |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `01_dispatch` | old | 1309 | 16.0% | 5.42 | 459 | 57 | 4.3% | 6168 | 1836 | 4.98 | 35.65× | 0.71× |
| `01_dispatch` | **new** | **770** | **21.7%** | 5.34 | **1408** | 20 | 5.2% | **32488** | **5632** | 4.61 | **171.30×** | 0.14× |
| `02_bounds` | old | 566 | 9.3% | 5.17 | 104 | 34 | 5.0% | 1032 | 416 | 5.01 | 9.38× | 1.36× |
| `02_bounds` | new | 474 | 14.7% | 5.08 | 388 | 34 | 4.4% | 5152 | 1552 | 4.95 | 34.13× | 0.31× |
| `03_ownership` | old | 424 | 9.7% | 5.08 | 90 | 28 | 3.2% | 952 | 360 | 5.10 | 7.50× | 1.18× |
| `03_ownership` | new | 425 | 7.8% | 5.05 | 274 | 32 | 4.5% | 4096 | 1096 | 5.08 | 20.75× | 0.39× |
| `04_optional` | old | 760 | 16.0% | 5.33 | 130 | 36 | 4.4% | 1224 | 520 | 4.94 | 11.36× | 1.46× |
| `04_optional` | new | 706 | 14.7% | 5.18 | 498 | 28 | 5.7% | 7344 | 1992 | 4.88 | 50.53× | 0.35× |
| `05_concepts` | old | 480 | 8.2% | 5.11 | 99 | 20 | 6.3% | 1200 | 396 | 4.89 | 9.96× | 1.21× |
| `05_concepts` | new | 512 | 8.3% | 5.04 | 331 | 20 | 4.4% | 4648 | 1324 | 4.90 | 30.32× | 0.39× |
| `06_algorithms` | old | 429 | 13.2% | 4.94 | 174 | 10 | 4.6% | 2736 | 696 | 4.71 | 19.55× | 0.62× |
| `06_algorithms` | new | 287 | 4.9% | 4.90 | 182 | 12 | 4.5% | 3184 | 728 | 4.81 | 18.48× | 0.39× |
| `07_strings` | old | 358 | 1.8% | 4.96 | 60 | 22 | 3.9% | 1080 | 240 | 4.50 | 6.06× | 1.49× |
| `07_strings` | new | 304 | 14.3% | 4.60 | 321 | 34 | 5.7% | 4528 | 1284 | 5.11 | 23.85× | 0.24× |
| `08_overflow_ub` | old | 527 | 14.9% | 5.55 | 48 | 14 | 5.0% | 712 | 192 | 4.56 | 7.11× | 2.74× |
| `08_overflow_ub` | new | 610 | 16.9% | 5.44 | 251 | 16 | 5.4% | 4488 | 1004 | 4.83 | 26.35× | 0.61× |
| **MEAN OLD** | | **607** | **11.1%** | **5.19** | **145.5** | **27.6** | **4.6%** | **1888** | **582** | **4.84** | **13.32×** | **1.35×** |
| **MEAN NEW** | | **511** | **12.9%** | **5.08** | **456.6** | **24.5** | **5.0%** | **8241** | **1826** | **4.90** | **46.96×** | **0.35×** |

### B. Optimized (`-O2`) — Complete Inversion & Semantic Compression

| Pair | Var | C++ Bytes | C++ `BND%` | `H_cpp` | ASM Insns | Branches | RTTI | ASM `BND%` | `.o` Bytes | `.text` Bytes | `H_byte` | `P4` Peak | Src/Bin |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `01_dispatch` | old | 1309 | 16.0% | 5.42 | 191 | 21 | **2** | 0.6% | 3744 | 764 | 5.16 | 9.78× | 1.71× |
| `01_dispatch` | **new** | **770** | **21.7%** | 5.34 | **67** | **7** | 1 | 0.8% | 3112 | **268** | **5.41** | **3.69×** | **2.87×** |
| `02_bounds` | old | 566 | 9.3% | 5.17 | 175 | 52 | 0 | 0.0% | 1312 | 700 | 6.13 | 6.45× | 0.81× |
| `02_bounds` | new | 474 | 14.7% | 5.08 | 180 | 52 | 0 | 0.0% | 1400 | 720 | 6.22 | 6.17× | 0.66× |
| `03_ownership` | old | 424 | 9.7% | 5.08 | 85 | 25 | 0 | 0.3% | 928 | 340 | 5.86 | 3.63× | 1.25× |
| `03_ownership` | new | 425 | 7.8% | 5.05 | 92 | 25 | 0 | 0.3% | 1024 | 368 | 5.90 | 4.00× | 1.15× |
| `04_optional` | old | 760 | 16.0% | 5.33 | 46 | 20 | 0 | 0.8% | 872 | 184 | 4.75 | 4.57× | 4.13× |
| `04_optional` | new | 706 | 14.7% | 5.18 | **41** | **19** | 0 | 0.0% | 920 | **164** | **5.08** | 3.56× | **4.30×** |
| `05_concepts` | old | 480 | 8.2% | 5.11 | 23 | 10 | 0 | 0.0% | 696 | 92 | 5.04 | 2.24× | 5.22× |
| `05_concepts` | new | 512 | 8.3% | 5.04 | 25 | 10 | 0 | 0.0% | 776 | 100 | 5.28 | 2.22× | 5.12× |
| `06_algorithms` | old | 429 | 13.2% | 4.94 | 117 | 23 | 0 | 0.0% | 1024 | 468 | 6.36 | 4.70× | 0.92× |
| `06_algorithms` | new | 287 | 4.9% | 4.90 | 118 | 22 | 0 | 0.0% | 1024 | 472 | 6.36 | 4.91× | 0.61× |
| `07_strings` | old | 358 | 1.8% | 4.96 | 43 | 21 | 0 | 1.4% | 936 | 172 | 4.84 | 4.06× | 2.08× |
| `07_strings` | **new** | **304** | **14.3%** | 4.60 | **34** | **11** | 0 | 0.0% | 896 | **136** | **5.21** | 2.91× | **2.24×** |
| `08_overflow_ub` | **old** | 527 | 14.9% | 5.55 | **4** | **0** | 0 | 0.0% | 536 | **16** | 3.45 | 0.12× | **32.94×** |
| `08_overflow_ub` | **new** | 610 | 16.9% | 5.44 | **20** | **9** | 0 | 0.0% | 600 | **80** | 5.05 | 2.43× | 7.62× |
| **MEAN OLD** | | **607** | **11.1%** | **5.19** | **85.5** | **21.5** | **0.2** | **0.4%** | **1256** | **342** | **5.20** | **4.44×** | **6.13×** |
| **MEAN NEW** | | **511** | **12.9%** | **5.08** | **72.1** | **19.4** | **0.1** | **0.1%** | **1219** | **288** | **5.57** | **3.74×** | **3.07×** |

---

## 3. Five Key Findings From Comparing All 3 Spaces in Prism

### Finding 1 — The BND Evaporation Law (`12.9% → 0.1% → 0.0%`)
Across all 8 Modern C++ benchmarks:
- **Space 1 (C++ Source):** `BND` averages **`12.9%`** (peaking at `21.7%` on `std::variant`, `16.9%` on checked overflow, `14.7%` on `std::span` / `std::optional`).
- **Space 2 (`-O2` ARM64 ASM):** `BND` collapses to **`0.1%`**.
- **Space 3 (Mach-O `.text` Binary):** **`0` compile-time type bits survive.**

**"Zero-cost abstraction" obeys a literal conservation law:** `std::span`, `std::unique_ptr`, C++20 `concepts`, and `std::accumulate` compile at `-O2` to nearly byte-for-byte identical binaries as their unsafe C++98 raw-pointer twins (`05_concepts`: `100 B` vs. `92 B`; `06_algorithms`: `472 B` vs. `468 B`, both `H_byte = 6.36`; `02_bounds`: `720 B` vs. `700 B`, both `52` branches). The walls lived *strictly* in Space 1 and were burned away during lowering to achieve maximum binary density.

### Finding 2 — `-O2` Compilation Is Literally Shannon Compression (Period-4 Crystal Collapse)
ARM64 instructions are fixed 32-bit words (4 bytes each), placing opcode, register, and immediate bits at fixed byte offsets `mod 4`. Prism's `arm64_period4_peak` (`freq = 0.25` cycles/byte) catches this crystal lattice directly:
- At **`-O0`**, Modern C++ template wrappers emit massive repetitive prologue/epilogue and stack-spill boilerplate: **`.text` averages `1,826 B` (`3.1×` larger than Old C++), `P4` Peak hits `46.96×` (`171.30×` on `std::variant`!), and Shannon byte entropy stays low (`4.90 bits/byte`)**.
- At **`-O2`**, the optimizer melts the template crystal: **Modern C++ shrinks `6.3×` (`1,826 B → 288 B`, now `16%` *smaller* than Old C++'s `342 B`), `P4` Peak drops `12.5×` (`46.96× → 3.74×`), and Shannon byte entropy rises to `5.57 bits/byte` (higher information density than Old C++'s `5.20 bits/byte`, peaking at `6.36 bits/byte`)**.

### Finding 3 — Open-World OOP (`dynamic_cast`) vs. Closed-World Sum Types (`std::variant`)
In `01_dispatch`, the exact same 3-unit dispatch (`Gal`, `MGal`, `Ton`) demonstrates why **closed-world bounding** wins across *both* Space 1 and Space 3:
- **Old (`virtual` + `dynamic_cast`):** Open class hierarchy forces the compiler to preserve RTTI typeinfo pointers (`__ZTI8UnitBase`, `__ZTI7GalUnit`, `__ZTI8MGalUnit`) and call `bl ___dynamic_cast` twice per loop iteration → **`191` instructions, `21` branches, `764 B` `.text`**.
- **Modern (`std::variant` + `std::visit`):** Closed 3-alternative sum type lets `-O2` collapse `5,632 B` (`-O0`) down `21×` to **`67` instructions, `7` branches, `268 B` `.text` (`2.85×` smaller)**.
- **Yet Space 3 remains fundamentally unbounded even here:** in the emitted `-O2` ARM64 assembly, `std::visit` reads the 32-bit tag (`ldr w8, [x19, #8]`), checks only `-1` (`cmn w8, #1` for `valueless_by_exception`), and executes an unchecked indirect jump `ldr x8, [x22, x8, lsl #3]; blr x8`. If memory corruption or ABI mismatch writes an out-of-range tag byte in Space 3, the binary jumps to arbitrary memory.

### Finding 4 — Signed Overflow UB Literally Erases Bounds From Space 2 & Space 3 (`08_overflow_ub`)
In `08_overflow_ub`, `checked_scale_ub` wrote two explicit `if` guards (`qty > 0 && scaled < 0` and `bonus > 0 && total < scaled`) and set `*overflowed = true`. Because signed overflow is Undefined Behavior in C++, Clang at `-O2` proved both guards "impossible" and **emitted 4 instructions (`16` bytes, `0` branches) that hardcode `*overflowed = false` (`strb wzr, [x2]`):**

```asm
; 08_overflow_ub (old, -O2) — 4 instructions, 0 branches, 16 bytes (32.94x compression!)
mov   w8, #1000
madd  w0, w0, w8, w1
strb  wzr, [x2]       ; *overflowed = false ALWAYS — both checks deleted!
ret
```

By contrast, `checked_scale_safe` (`__builtin_mul_overflow` / `__builtin_add_overflow` + `std::numeric_limits<int>::max()`) forced **`20` instructions, `9` branches, `80` bytes** — explicitly preserving hardware overflow checks (`smull` + `cmp x8, w8, sxtw` + `adds` + `b.vs` + `tst`/`csel`) all the way into Space 3.

### Finding 5 — Explicit Bounds Can *Reduce* Binary Size (`07_strings`: `std::string_view`)
Not all runtime bounds add cost. Because `std::string_view` carries an explicit `{ptr, len}` pair in registers `(x0, x1)` instead of scanning for a null byte, Clang `-O2` eliminated both external calls (`_strlen`, `_strncmp`), cut branches nearly in half (`21 → 11`), shrank `.text` by `21%` (`172 B → 136 B`), and packed `"MGAL"` into a single 32-bit integer load + branchless `csel` — while raising C++ `BND` from `1.8%` to `14.3%`.

---

## 4. Honest Caveats & What This Means for Prism

1. **Compiler & ISA dependence:** Numbers above were measured on `Apple clang 17.0.0` targeting `arm64`. Fixed 32-bit ARM64 instructions create the crisp `P4` (`period = 4 bytes`) crystal spike; variable-length `x86_64` instructions will smear `P4` across `2-4` and `4-8` while preserving the same `BND` evaporation, `-O2` entropy rise, and UB branch erasure.
2. **Prism's default `BND` lexicon is Space-1 calibrated:** `lab.spectrum.assess_rework_risk` detects high-level type/contract tokens (`const`, `struct`, `span`, `optional`, `limits`) well in Space 1, which is why `ASM BND%` drops to `0.1%`—not because assembly has zero control flow, but because **compile-time semantic bounds do not exist as machine opcodes** (only surviving runtime branches `cmp`/`cbz`/`b.vs` do).
3. **Implication for bounded specs & RHD:** C++ proves the exact duality at the heart of RHD:
   - **Closed-world boundaries in Space 1** (`std::variant`, `std::string_view`, C++20 `concepts`, explicit finite domains) **compress** the downstream representation without bloating runtime.
   - **Implicit/UB boundaries** (`int` overflow assumptions, open `dynamic_cast` hierarchies, raw pointers) either force permanent runtime overhead (`dynamic_cast`: `2.85×` larger) or silently vanish when an optimizer exploits the unspecified edge (`08_overflow_ub`: `14 → 0` branches).

---

## 5. Follow-Up Experiment: Real Python Kernel → Untyped Cython → Ratcheted Cython → Native C++20

To test whether the same three-space compression holds when lowering an existing **real untyped Python billing kernel** (unit-conversion & Shewchuk `ExactSum` from GEX's `gex/billing/bid_control.py`, `100,000` calls, verified to `1e-12` numerical parity `1,625,000.00` across all 4 engines), we compiled the verbatim kernel through four stages on Apple Clang 17 (`arm64`, `-O2`):

| Stage | Src Bytes | Prism `BND%` | Cython Yellow Lines | Generated C++ | ARM64 ASM Insns | Binary `.text` | `H_byte` | ARM64 `P4` Peak | Time (`100k` calls) | Speedup |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Pure Python (verbatim)** | 3,108 | 4.6% | *(all Python)* | n/a | n/a | n/a | n/a | n/a | 665.46 ms | 1.0× |
| **2. Untyped Cython (`-O2`)** | 3,108 | 4.6% | **93 / 126 (74%)** | **15,889 L** | 19,490 | **77,960 B** | 5.45 | **701.77×** | 677.09 ms | **0.98×** *(slower!)* |
| **3. Ratcheted Cython (`-O2`)** | 3,313 | 5.2% | **4 / 134 (3%)** | 9,332 L | 5,201 | 20,804 B | 5.71 | 164.25× | **1.77 ms** | **376.0×** |
| **4. Native C++20 (`-O2`)** | 3,165 | **23.7%** | **0 / all** | **94 L** | **255** | **1,020 B** | **6.12** | **7.56×** | **3.81 ms** *(cold ctypes)* | **174.7×** |

### What the Three Deltas Showed
1. **Untyped Python → Cython (`0.98×` speedup, `77,960 B` `.text`, `P4pk = 701.77×`):** Compiling open-world untyped Python straight into C++ without closing its types merely wraps `PyObject*` dict/attribute calls in `15,889` lines of C-API glue. However, Cython's `-a` yellow heatmap acts as a **compiler-verified dark-matter map**, pinpointing the exact lines to ratchet (dynamic dict comprehension, runtime string-key normalization, boxed `list[float]` inner loop, untyped `convert_qty`).
2. **Untyped Cython → Ratcheted Cython (`376.0×` speedup, `93 → 4` yellow lines):** Closing the unit domain to `enum UnitCode`, unboxing `double` math, and using a fixed stack array (`double p[32]`) under `nogil` turned **100% of the business math pure white**, leaving only the 4 Python↔C entry/exit seam lines yellow while keeping C-speed runtime `TypeError` walls at the Python boundary (avoiding silent Space-3 UB).
3. **Ratcheted Cython → Native C++20 (`20.4×` smaller `.text`, `76.4×` smaller than Untyped Cython):** Dropping the CPython module-init bridge collapsed `.text` from `20,804 B → 1,020 B` (`255` ARM64 instructions), melted `P4` **`93×`** (`701.77× → 7.56×`), pushed Shannon byte density to **`6.12 bits/byte`**, and raised Space-1 `BND` **`5.2×`** (`4.6% → 23.7%`).

---

## 6. Architectural Synthesis: The `std::` Pattern & The Optimization–Linkability Conservation Law

Two overarching architectural principles follow directly from these measurements:

1. **The `C → Modern C++ (std::)` Core + Spectral Oscilloscope Split:**
   - The six orthogonal `std::` primitives that tamed C's open-world primitives map 1-to-1 onto Prism's core architecture: `std::span` (`SkeletonEvent` exact spans), `std::string_view` (`FrozenPrefixSession` KV prefix), `std::variant` (closed-world domain ratchets), `std::optional`/`expected` (explicit refusal / `ASK:` channels), `std::unique_ptr` (ephemeral RAII `prism.hub` worker scopes), and C++20 `concepts` (zero-token pre-flight requirement checks).
   - **Litmus test (`-O0` vs. `-O2`):** A `std::`-style Prism primitive is worth keeping only if it **both** raises explicit boundaries in Space 1 **and** shrinks/densifies the payload delivered to Space 3 (passing the `-O2` test rather than adding `-O0` wrapper bloat).
   - Prism's `lab/` spectroscopy stays essential as the **oscilloscope** for (a) finding legacy "C-like" dark-matter files before wrapping them, and (b) monitoring Space 3 at runtime after compile-time walls have lowered away.
2. **The Optimization–Linkability Conservation Law (*Compress Inside Seams, Link/Swap Across Seams*):**
   - Full `-O2` cross-function compression (inlining, constant packing, baked struct offsets like `ldr w8, [x19, #8]`) **erases** internal function boundaries, making arbitrary recompile-free binary swapping impossible across inlined calls and making raw binary decompilation many-to-one lossy (`12.9% BND → 0%`).
   - Across **explicit, stable `Minor` seams** (`CONTRACT` / `TYPES` / hash-addressed graphs like Unison, PLT/GOT, `kpatch`, or Prism `FrozenPrefixSession`), body-only leaf edits need **zero full recompilation** (re-lower 1 leaf and swap its link in $O(1)$). When a seam/type itself ratchets, the preserved Space-2 map identifies the exact minimal connected subgraph to re-lower safely without Space-3 UB.

---

## 7. Production Pilot Validation: 4-ISA Space-3 Ladder & Seam Granularity (`libgex_billing` & `libgex_hours`)

*Date: 2026-12-11 · Verified on real GEX production kernels (`gex/billing/bid_control.py`, `135/135` pytest oracle + `19,663` differential pairs; and `gex/billing/hours.py`, `194 passed, 15 xfailed` pytest oracle; Apple Clang `17.0.0`, Emscripten `7.0.5`, Node `v23.11.0`, ASan+UBSan+TSan clean).*

Extending Section 5 from a single micro-benchmark to full production C++20 modules — compiling the **exact same `bid_control_cabi.cpp` translation unit** to both **Native ARM64** and **Standalone WebAssembly (`-sSTANDALONE_WASM=1 --no-entry`, zero JS glue)** — completes Prism's **4-ISA Space-3 ladder**:

| Space-3 Target (`bid_control` 100k workload, exact `1,625,000.00` parity) | Space-1 `BND%` | Space-2 `BND%` | Space-3 Bytes | Shannon `H_byte` | Period-4 Peak (`P4`) | 100k Time | Speedup vs. Python |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. CPython `.pyc` bytecode** *(Pure Python oracle)* | `5.5%` | — | `1,306 B` | `4.82 b/B` | `0.88×` *(2B wordcode)* | `248.02 ms` | `1.0×` |
| **2. Standalone WASM `.wasm`** *(Emscripten `-O2`, Node V8)* | `18.0%` | `0.2%` *(WAT)* | `11,799 B` code (`13.4–14.5 KB` total) | `5.15 b/B` (`5.39` total) | **`0.76×`** *(`0.64×` total — LEB128)* | `16.25 ms` | **`15.3×`** |
| **3. Ratcheted Cython `.so`** *(Section 5 `nogil` batch)* | `5.2%` | — | `20,804 B` | `5.71 b/B` | `164.25×` *(ARM64)* | `1.77 ms` | **`376.0×`** *(Sec. 5 baseline)* |
| **4. Native ARM64 C++20 `.o`** *(Apple Clang `-O2`, strings)* | **`18.0%`** | `1.1%` *(ASM)* | **`9,852 B`** | **`6.33 b/B`** | **`60.56×`** *(fixed 32-bit)* | `6.31 ms` (1T) / `0.93 ms` (8T) | `39.3×` (1T) / `266.7×` (8T) |
| **5. Python zero-copy batch → ARM64 (`UnitCode` enum)** | **`18.0%`** | `1.1%` *(ASM)* | *(same `.dylib`)* | **`6.33 b/B`** | **`60.56×`** | **`0.538 ms` (1T) / `0.180 ms` (8T)** | **`461.0×` (1T) / `1,377.9×` (8T)** |

*(Contrast with per-scalar Python `ctypes` across the same `.dylib`: `178.23 ms`, only `1.39×` — `96%` of wall-clock time spent crossing FFI per row!)*

### Three Validated Pilot Laws
1. **ISA Crystal Dissolution (`60.56× → 0.64×`):** Compiling the exact same C++20 source from fixed 32-bit ARM64 words to variable-length LEB128 WebAssembly dissolves the period-4 crystal spike **`95×`** and lowers byte entropy (`6.33 → 5.15 b/B`) while preserving `BND` evaporation (`18.0% → 0.2% → 0.0%`) and `15.3×` speedup in JS with zero glue code.
2. **Seam Granularity + Enum Ratcheting (`1.39× → 1,378×` from Python):** Never cross Python↔C inside a scalar `for`-loop. Passing pre-ratcheted `uint8_t` domain codes (`bytearray`) + `array.array('d')` buffers in **one** zero-copy `std::span` FFI call eliminates `99.9%` of marshaling overhead and achieves `0.180 ms` (8T) directly from Python without requiring Cython.
3. **Second & Third Production Pilot Confirmations (`libgex_hours` & `libgex_gps`):**
   - **`libgex_hours`** (`gex/billing/hours.py`, `194 passed / 15 xfailed`, Prism `lab.knobs` compressed reads `2.13×`: `18,301 → 8,576` tokens): `100,000` overlapping shifts cut from **`1,006.23 ms` (Pure Python) → `10.00 ms` (1T, `100.6×`) → `1.62 ms` (8T, `619.8×`, exact parity sum `850,003.75`)** with automatic pure-Python fallback.
   - **`libgex_gps`** (`gex/gps/{polygon,geometry,mileage,fence_events}.py`, `344/344` pytest native + fallback): `100,000` GPS fixes × `20` geofences (`49,477` hits, checksum `6665288`) dropped from **`2,244.95 ms` (Pure Python) → `7.12 ms` (1T batch, `315.3×`) → `6.84 ms` (Standalone `31.7 KB` `.wasm` in V8, `328.3×`) → `1.054 ms` (8T batch, `2,129.9×`)**, reconfirming ARM64 crystal density (`H_byte = 6.56 b/B`, `P4 = 115.68×`) vs. WASM Code crystal dissolution (`H_byte = 5.13 b/B`, `P4 = 0.89×`, `130×` drop).


