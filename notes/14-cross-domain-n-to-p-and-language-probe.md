# Note 12 — Cross-Domain Longitudinal $N \to P$ Study (6 Domains, 30–79 Years) & `EN ↔ Latin ↔ Kanji` Prism Probe

*Measured 2026-12-12 locally via [`lab/cross_domain_study.py`](../lab/cross_domain_study.py) against live open-access public archives cached in `.prism_hub/studies/` (gitignored; zero synthetic fakes).*

---

## 1. Assembly Evolution (`1949 → 2017+`, 75+ Years)

Encoding the same arithmetic kernel (`gcd` + `sum_max`) from paper tape to compiled `clang++ -O2` and `emcc -O2` standalone `.wasm`:

| Era / Target | Year | Chars | Prism Toks | `BND%` | Byte Entropy $H$ | Binary `.text` | Binary $P_4$ |
|---|---:|---:|---:|---:|---:|---:|---:|
| **EDSAC Initial Orders** (absolute addresses) | 1949 | `103` | `55` | `0.0%` | `3.276` | — | — |
| **IBM 704 SAP** (symbolic labels) | 1955 | `254` | `59` | `0.0%` | `2.970` | — | — |
| **PDP-11 MACRO-11** (orthogonal `(R0)+`) | 1970 | `355` | `96` | `0.0%` | `3.446` | — | — |
| **x86-64** (`clang++ -O2 -S`) | 2003 | `2,013` | `677` | `4.27%` | `4.744` | — | — |
| **ARM64** (`clang++ -O2`, Mach-O) | 2011 | `2,968` | `1,016` | `3.16%` | `4.581` | `424 B` | `4.48×` |
| **WebAssembly LEB128** (`emcc -O2`) | 2017+ | — | — | — | **`5.381`** | `545 B` | **`0.96×`** |
| **C++20 Source** | 2020 | `525` | `162` | `4.41%` | `4.398` | — | — |

- **Takeaway:** WebAssembly achieves the **highest Space-3 information density (`5.381` bits/byte)** and melts ARM64's fixed 4-byte crystal (`P4 = 4.48× → 0.96×`) while restoring linear-time $O(n)$ type-checked structured control flow (`block`/`loop`/`if`) into the binary itself.

---

## 2. Five Open Science Archives (`30–79` Years) & Held-Out H-14 Reality Checks

### A. Biology (`1971 → 2026`, 55 Years) — RCSB PDB Legacy 80-Col vs. Modern mmCIF

Comparing the exact same 5 classic 1970s/1980s proteins (`1MBN` Myoglobin, `4HHB` Hemoglobin, `1INS` Insulin, `1CYC` Cytochrome C, `2LYZ` Lysozyme) across 1971 80-column `.pdb` vs. modern typed relational `.cif` (`PDBx/mmCIF`):

| Protein | Legacy `.pdb` Bytes | `.pdb` Hdr `BND%` / `R_rew` | Modern `.cif` Bytes | `.cif` Hdr `BND%` / `R_rew` | Shift |
|---|---:|---|---:|---|---|
| `1MBN` (1973) | `147,420` | `0.6%` / `5.64` | `191,665` | **`12.7%` / `0.56`** | `21×` higher `BND`, `10×` lower risk |
| `4HHB` (1984) | `473,850` | `0.5%` / `5.47` | `772,198` | **`17.5%` / `0.04`** | `35×` higher `BND`, `137×` lower risk |
| `1INS` (1980) | `168,723` | `0.4%` / `6.05` | `161,709` | **`19.2%` / `0.38`** | `48×` higher `BND`, `16×` lower risk |
| `1CYC` (1975) | `175,284` | `0.5%` / `6.25` | `324,768` | **`24.1%` / `0.10`** | `48×` higher `BND`, `62×` lower risk |
| `2LYZ` (1975) | `133,569` | `0.5%` / `5.75` | `176,517` | **`20.1%` / `0.21`** | `40×` higher `BND`, `27×` lower risk |

- **H-14 Held-Out Reality Check (Residue/Ligand Ratchet):** Training on just 2 proteins (`1MBN` + `4HHB` = `24` residue/ligand codes) closed `100%` of the 20 standard amino acids across the 3 held-out proteins (`2LYZ`: `0` new tokens; `1INS`: only `['ZN']` zinc ion; `1CYC`: only `['HEC']` heme C cofactor) — demonstrating exact closed-world ratcheting where only real novel ligands breach the boundary.

### B. Astronomy (`1947 → 2026`, 79 Years) — MPC 80-Col vs. JPL SBDB vs. NASA Exoplanets

- **Format progression:** 1947 80-column `MPC NEA.txt` (`BND = 6.04%`, `H = 3.987`, `zlib = 2.83×`) → `JPL SBDB` JSON (`BND = 5.94%`, `H = 4.216`, `zlib = 3.04×`) → `NASA Exoplanet Archive` JSON (`BND = 9.77%`, `H = 5.018`, `zlib = 7.15×`).
- **H-14 Chronological Reality Check (`141` planets `<= 2015` → `359` held-out planets `>= 2016`):**
  - Discovery methods covered **`358 / 359` (`99.7%`)**; the single breach was a real newer method (`Transit Timing Variations`, `n=1`).
  - Stellar spectral classes (`A, F, G, K, M`) covered **`358 / 359` (`99.7%`)**; the single breach was a live **dirty-data lowercase `'m'`** in NASA's table — exactly the kind of dark-matter casing anomaly a tagged entry ratchet catches!
- **JPL Asteroid Classes (first `250` → held-out `250`):** `248 / 250` (`99.2%`) covered by `['MBA', 'MCA', 'OMB']`; 2 rare orbital families breached (`AMO`, `IMB`).

### C. Physics (`1957 / 1966 → 2026`, 60–69 Years) — CODATA `1998–2022` & PDG `2024`

| CODATA Release | Data Rows | Exact Constants | Exact % | Exact Encoding | `H_byte` | `zlib` |
|---|---:|---:|---:|---|---:|---:|
| **1998** | `304` | `17` | `5.6%` | Implicit (no `(unc)` parens) | `3.407` | `5.05×` |
| **2006** | `325` | `17` | `5.2%` | Implicit (no `(unc)` parens) | `3.413` | `5.05×` |
| **2014** | `336` | `17` | `5.1%` | Explicit `(exact)` column | `3.317` | `5.22×` |
| **2018** *(post-2019 SI)* | `355` | **`81`** | **`22.8%`** | Explicit `(exact)` column | `3.375` | `5.22×` |
| **2022** | `356` | **`81`** | **`22.8%`** | Explicit `(exact)` column | `3.382` | `5.21×` |

- **2019 SI Phase Transition Captured Live:** After staying flat at `5.1%–5.6%` for 20 years (`1998–2014`), exact constants jumped **`4.8×` overnight (`17 → 81`, `22.8%`)** when $h, e, k_B, N_A$ flipped from noisy measured floats into exact defined boundary walls.
- **PDG (`2024`):** Fixed-width `mass_width_2024.txt` (`BND = 2.06%`, `zlib = 4.90×`) → structured `pdgLive` JSON (`BND = 6.77%`, `zlib = 8.46×`).

### D. Chemistry (`1960 / 1988 → 2026`) — 6-Notation Compression Ladder (`238` Real PubChem Molecules)

| Notation | Mean Chars / Mol | `H_char` (bits/ch) | `zlib` | `BND%` | `R_rew` | Role |
|---|---:|---:|---:|---:|---:|---|
| **IUPAC Systematic Prose** | `55.6` | `4.773` | `5.09×` | `0.00%` | `0.04` | Human systematic prose |
| **InChI (2000s)** | `95.0` | `4.346` | `3.09×` | `3.10%` | `0.00` | Verbose canonical layered invariants |
| **SMILES (1988)** | **`32.1`** | **`2.990`** | **`5.12×`** | `0.80%` | `2.72` | Ultra-low-entropy 1-line graph grammar (`1.73×` tighter than IUPAC) |
| **InChIKey (Hash)** | `27.0` | `4.505` | `2.64×` | `0.00%` | **`32.21`** | Space-3-style opaque hash (zero local boundaries) |
| **Molecular Formula** | `8.0` | `3.912` | `2.61×` | `5.44%` | `0.00` | Lossy stoichiometric summary |

- **H-14 Element Ratchet (`119` train → `119` held-out):** **`100.0%` (`119/119`)** of held-out molecules closed on just **9 elements** (`C, Cl, F, H, N, Na, O, P, S`).

### E. Mathematics (`1964 / 1991 / 1992 → 2026`) — OEIS Maturation & Proof Formalism Ladder

- **OEIS $N \to P$ Maturation:** Classic 1964 sequences (`A000001..A000030`) reached **`70.0%` closed-form formulas** (averaging `1,010.2` chars of formulas, `formula_BND = 9.8%`) and `96.7%` executable programs, whereas recent `2023` sequences (`A360001..A360020`) are **`45.0%` formula** (`65.0` chars mean) yet already **`100.0%` executable program**.
- **Proof Formalism Ladder:**
  - `arXiv math.NT` LaTeX abstracts (`1991`): `BND = 9.38%`, `R = 0.40`, `H = 4.712`, `zlib = 2.60×`
  - `Metamath set.mm` ZFC (`1992`, `CC0`): **highest `BND = 12.16%`, lowest `R = 0.23`**, `H = 4.906`, `zlib = 3.09×` (clean low-level mathematical assembly)
  - `Lean 4 Mathlib` (`2017+`): **highest entropy `H = 5.163`, highest `zlib = 3.88×`**, `BND = 9.31%` (high-level typeclass compression)

---

## 3. Cross-Cutting `EN ↔ Latin ↔ Kanji` Prism Probe (`PRISM-H13`) — What Changes When Switching To & From English?

### A. Compiled C++20 (`gcd` + `sum_and_max`) — Space-3 Invariance Proven!

| Language | Chars | UTF-8 Bytes (BPE~`B/4`) | Default Prism `BND%` | Language-Aware `BND%` | `H_char` | Compiled ARM64 `.text` | Space-3 SHA-256 |
|---|---:|---:|---:|---:|---:|---:|---|
| **English** | `745` | `745 B` (`~186`) | `5.88%` | `26.87%` (`134` morph) | `4.482` | `424 B` | `c5eb2cb2f4e60eb4` |
| **Latin** | `762` | `762 B` (`~190`) | **`0.00%`** *(blind!)* | `23.88%` (`134` morph) | `4.792` | `424 B` | **`c5eb2cb2f4e60eb4`** |
| **Japanese/Kanji** | **`393`** (`1.90×` shorter!) | **`581 B`** (`~145`, **`-22%`**!) | **`0.00%`** *(blind!)* | `23.88%` (`134` morph) | `4.270` | `424 B` | **`c5eb2cb2f4e60eb4`** |

### B. 30 Aligned Concepts Across All 5 Sciences (`Biology` / `Astro` / `Physics` / `Chem` / `Math`)

| Representation | Mean Chars | Mean UTF-8 Bytes | Bytes / Char | Mean Spaces | `H_char` (bits/ch) | `zlib` Total |
|---|---:|---:|---:|---:|---:|---:|
| **English** | `23.97` | `23.97 B` | `1.00` | `2.17` | `4.331` | `446 B` |
| **Latin** | `25.30` | `25.30 B` | `1.00` | `1.90` | `4.223` | `442 B` |
| **Japanese/Kanji** | **`6.33`** (`3.8×` shorter!) | **`19.00 B`** (`-21%`!) | `3.00` | **`0.00`** | **`6.503`** (`1.50×`!) | **`435 B`** |
| **Symbolic $P$** *(SMILES/PDG/Math)* | `11.40` | `11.80 B` | `1.04` | `0.03` | `5.511` | **`309 B`** |

### C. 6 Parallel Scientific Rule Sentences (Explicit Particles vs. Inflections vs. English)

| Language | Chars | UTF-8 Bytes | Default `BND%` | Language-Aware `BND%` | Morphemes | Explicit Particles | `H_char` | `zlib` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **English** | `547` | `547 B` | `7.50%` | `6.90%` | `87` | `0` | `4.253` | `333 B` |
| **Latin** | `558` | `558 B` | `9.09%` | `8.22%` | **`73`** (`-16%` words!) | `0` | `4.115` | **`324 B`** |
| **Japanese/Kanji** | **`194`** (`2.82×` shorter!) | `572 B` | **`0.00%`** *(blind!)* | **`9.41%`** *(highest!)* | `85` | **`23`** (`は/が/を/に/の/と/で`) | **`6.642`** | `407 B` |

### Four Concrete Lessons From Switching To & From English

1. **Space 3 is strictly language-invariant (`SHA-256 = c5eb2cb2f4e60eb4` across EN/LA/JA):** All `EN ↔ Latin ↔ Kanji` divergence happens in Space 1 (human + tokenizer/LLM cognitive representation), never in compiled silicon.
2. **English-hardcoded NLP/Prism goes 100% blind (`BND = 0.00%`) outside English:** Switching a codebase or spec into Latin or Japanese exposes immediately that Prism's current `TOK_RX` (`[A-Za-z_]`) and English pole dictionary mistake non-English type walls and Japanese particles for flat `ENT` tokens!
3. **Kanji sits structurally halfway between English and Symbolic $P$:** Across 30 science concepts, Kanji packs **`3.8×` fewer characters**, **`1.50×` higher entropy per character (`6.503` vs `4.331`)**, and **`21%` fewer UTF-8 bytes** than English — and in scientific rule sentences, Japanese's `23` explicit syntactic particles (`は/が/を/に/の/と/で`) raise language-aware `BND` to **`9.41%`** (vs `8.22%` Latin and `6.90%` English).
4. **Latin compresses word count (`73` vs `87`, `-16%`) and `zlib` (`324 B`) via inflection, while UTF-8/BPE masks Kanji:** Inflected Latin drops English's articles and prepositional glue, whereas `3 B/char` UTF-8 encoding inflates Kanji's byte/BPE footprint on prose (`572 B` vs `547 B`) even while its character-level representation is `2.82×` shorter — proving why every multilingual Prism benchmark MUST separate **grapheme/morpheme spectra** from **UTF-8/BPE byte spectra**.
