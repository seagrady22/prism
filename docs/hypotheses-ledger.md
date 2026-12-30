# Sean's Hypotheses Ledger — What Held, What Broke, and What's Open to Test

> **Navigation:** [Docs Hub](README.md) · [How Prism Works](how-prism-works.md) · [Operator Runbook](running-and-working-with-prism.md) · [Agents & MCP](agents-and-mcp-architecture.md) · [Math & Binning](binning-and-mathematics.md) · [ASCII Fluid Lab](ascii-fluid-generator.md) · [Why C++ & Benchmarks](cpp-and-benchmarks.md) · [Glossary](glossary.md) · [Roadmap](ROADMAP.md)

A living, brutally honest engineering ledger of the hypotheses explored while building Prism and its companion C++20/WASM spectroscopy stack. Every entry records **the intuition**, **where it proved right**, **where it broke or hit a real boundary**, and **exact links to the evidence** — so we can come back, revisit open leads, and never re-litigate settled experiments.

---

## Unifying Lens — Search vs. Verification ($P$, $NP$, and $P/\text{poly}$)

Every hypothesis below sits on one recurring axis:

- **Verification is fast ($P$):** Given a candidate and a closed boundary (`TYPES`, `CONTRACT`, `UNIT`, `pytest`, `-Werror`, ASan/UBSan/TSan, a 429k-case differential), *checking* takes milliseconds to seconds on a laptop CPU.
- **Unbounded Search blows up (the Rabbit Hole):** Searching an open-world domain (`str` = $\Sigma^*$, dark-matter params, untyped $\lambda$, ungrounded business problems) explodes exponentially.
- **Author's refinement — *"we built $P$ from thousands of years of $NP$"* (Amortized Search → Precomputed Advice / [$P/\text{poly}$](https://en.wikipedia.org/wiki/P/poly)):** Even if worst-case $P \neq NP$ holds formally, human engineering progresses by paying the hard open-ended search *once*, ratcheting what we find into a compressed closed-world representation (mathematics, double-entry bookkeeping, Modern C++ `std::`, finite `Enum`s, verified templates, Prism's semantic maps), and turning yesterday's search into today's polynomial check inside that bounded domain.

---

## Summary Scorecard

| ID | Hypothesis (Short Form) | Verdict | Primary Evidence |
|---|---|---|---|
| [**H-01**](#h-01--rabbit-holes-are-unbounded-assumptions-without-requirements) | Rabbit holes happen when proving unbounded assumptions instead of bounding requirements | **Confirmed** (`3.28×` lift) | [Note 11](../notes/11-rhd-dataset-latex-and-domain-ratcheting.md) |
| [**H-02**](#h-02--replace-markdown-with-latex-to-stop-octave-ringing) | Replacing Markdown with LaTeX stops ringing and sharpens RHD | **Partially Confirmed / Nuanced** | [Note 11](../notes/11-rhd-dataset-latex-and-domain-ratcheting.md), [`prism/skeleton.py`](../prism/skeleton.py) |
| [**H-03**](#h-03--base-everything-in-lambda-calculus-or-functional-syntax--regex) | Base everything in lambda calculus (or functional syntax / regex) from the start | **Split Verdict** ($\lambda_\to$ #1, untyped $\lambda$ fails) | [Note 11](../notes/11-rhd-dataset-latex-and-domain-ratcheting.md) |
| [**H-04**](#h-04--regex-pre-typing-exposes-positional-space-so-regex-may-be-unneeded) | Regex pre-typing reveals positional syntactic+semantic space (making regex unnecessary) | **Confirmed** (`89.0%` agreement) | [Note 11](../notes/11-rhd-dataset-latex-and-domain-ratcheting.md) |
| [**H-05**](#h-05--dark-matter-parameters--primitives-are-black-holes--cap-tag-and-ratchet) | Dark-matter params & open primitives are black holes — cap, tag, ratchet on exceptions | **Confirmed + Plot Twist** | [Note 11](../notes/11-rhd-dataset-latex-and-domain-ratcheting.md) |
| [**H-06**](#h-06--three-spaces-oop--asm--binary-show-c--modern-c-std-is-prism-compression) | Three Spaces (`OOP → ASM → Binary`) show `C → Modern C++ std::` is Prism compression & explain UB | **Confirmed** (`-16%` binary, BND `12.9%→0%`) | [Note 13](../notes/13-cpp-asm-binary-case-study.md), [`lab/cpp_study.py`](../lab/cpp_study.py) |
| [**H-07**](#h-07--with-a-correct-map-swap-binary-functions-without-recompiling) | With the right binary map, swap functions & call graphs without recompiling | **Partially Right / Constrained** | [Note 13](../notes/13-cpp-asm-binary-case-study.md) |
| [**H-08**](#h-08--compile-python-to-c-via-cython) | Compile existing Python kernels directly to C++ binaries using Cython | **Nuanced / Trap Exposed** (`0.98×` untyped!) | [Note 13](../notes/13-cpp-asm-binary-case-study.md), [Benchmarks](cpp-and-benchmarks.md) |
| [**H-09**](#h-09--bare-metal-c20--wasm-compute-beats-scripting) | Move hot compute kernels to bare-metal C++20 + standalone WASM | **Confirmed for Batch, Corrected for Scalars** | [Benchmarks](cpp-and-benchmarks.md) |
| [**H-10**](#h-10--tickets-as-a-compiled-functional-library-libticket-instead-of-prose) | Model tickets as a compiled functional DAG library with its own test suite (`libticket`) | **Confirmed (Pilot Green)** | [Agents & MCP](agents-and-mcp-architecture.md) |
| [**H-11**](#h-11--semantic-buddy-inclusion-replaces-dead-end-skip-rules) | Overlapping semantic sets ("link or create the missing buddy") answer "when to skip" | **Ticketed (`PRISM-H11`, Hold for Sean)** | [`ROADMAP.md`](ROADMAP.md#prism-h11--semantic-buddy-inclusion--unpaired-majorminor-scaffolding-h-11), [`prism/bands.py`](../prism/bands.py) |
| [**H-12**](#h-12--self-building--200-word-object-system-covers-the-programming-domain-not-the-problem-itself) | `< 200`-word self-relating objects + Prism cover the *programming domain*, not the *problem itself* | **Ticketed (`PRISM-H12`, Hold for Sean)** | [`ROADMAP.md`](ROADMAP.md#prism-h12---200-word-self-building-object-graph--programming-vs-problem-boundary-study-h-12) |
| [**H-13**](#h-13--latin--japanesekanji-assembly-and-c-expose-semantic-deltas-english-truncates) | `EN ↔ Latin ↔ Kanji` cross-study probe: what Prism shows when switching to & from English | **First Run Confirmed + Ticketed (`PRISM-H13`)** | [Note 14](../notes/14-cross-domain-n-to-p-and-language-probe.md), [`ROADMAP.md`](ROADMAP.md#prism-h13--latin--japanesekanji-cross-study-translation-probe-en--latin--kanji-h-13) |
| [**H-14**](#h-14--empirical-n--p-phase-binning-on-public-datasets-reality-boundary-test) | Phase-bin a public dataset ($N$) until it matches computational $P$, self-build inside it, and test held-out reality agreement | **First 6-Domain Science Pass Done** | [Note 14](../notes/14-cross-domain-n-to-p-and-language-probe.md), [`lab/cross_domain_study.py`](../lab/cross_domain_study.py) |
| [**H-15**](#h-15--spoken-human-solidarity-structure-and-dialogue-misunderstanding-key) | Spoken human solidarity obeys crisp `LNK ↔ ORD` / `SEP` spectral geometry; Mid/Side + `imd_risk` can act as a Dialogue / Misunderstanding Key on public human corpora | **First Observation Logged (Queued for Social Phase)** | Prism `v0.2.0` (`origin/main` @ `08c70c6`), anonymized spoken-guidance probe |

---

## Tested Hypotheses (Empirical Verdicts)

### H-01 — Rabbit Holes Are Unbounded Assumptions Without Requirements

- **Sean's hypothesis:** Human rabbit holes mirror LLM hallucinations: both burn energy trying to prove widely-settled or inherently unbounded assumptions. Explicit finite requirements / acceptance criteria bound the set and stop the spiral.
- **Verdict:** **Confirmed.**
- **Where you were right:** Across `349` production tickets (zero-leakage pre-build controls, [Note 11](../notes/11-rhd-dataset-latex-and-domain-ratcheting.md)), target code boundary wall density (`code_bnd`) produced a **`3.28×` lift** separating clean work from multi-round rabbit holes. Clear `Done when:` charters cut multi-day drift in half.
- **Where it needed nuance:** Checking *mid-flight* phase delta (`compute_phase_delta`) revealed a real **length confounder** — longer documents drifted naturally unless length-normalized. Boundary walls (`code_bnd` + explicit `Done when:`) were far cleaner predictors than raw transcript drift.

---

### H-02 — Replace Markdown With LaTeX to Stop Octave Ringing

- **Sean's hypothesis:** Instead of Markdown, write specs/logs in LaTeX to eliminate carrier/payload octave ringing and improve Rabbit-Hole Detection.
- **Verdict:** **Partially Confirmed / Nuanced.**
- **Where you were right:** On **fixed-cadence symbolic frames** (`\round{k} \domain{...}`), LaTeX's `\` command prefix creates a razor-sharp lexical firewall between structural carrier and domain payload: **`22.0×` / `6.2×`** on real rabbit holes (`100%` repeat, `Ring=True`) vs. **`22.0×` / `0.0×`** on convergent multi-step work (`0.0%` repeat, `Ring=False`). By contrast, Python keyword arguments (`domain=...`) bled into the payload channel and triggered a **`58.3%` false-positive ring**! We shipped native `extract_latex_skeleton` in [`prism/skeleton.py`](../prism/skeleton.py) mapping `\begin{definition}`/`\begin{theorem}` directly into `TYPES`/`CONTRACT`/`UNIT`.
- **Where it was wrong / bounded:** Simply wrapping *variable-length English prose* inside LaTeX tags does **not** induce or fix octave ringing (`violet` mid-octave stayed flat at `0.97–1.09` with `1.17×` token overhead) — variable paragraph lengths smear Fourier harmonics into white noise regardless of markup. The win comes from **structured symbolic cadence + `\` prefix separation**, not from LaTeX syntax around prose.

---

### H-03 — Base Everything in Lambda Calculus (or Functional Syntax / Regex)

- **Sean's hypothesis:** Everything should be grounded in lambda calculus from the start — or try `.md` specs in a functional language or regex.
- **Verdict:** **Split Verdict (Crucial Distinction Between Typed and Untyped $\lambda$!).**
- **Where you were right:** On the 6-formalism benchmark ([Note 11](../notes/11-rhd-dataset-latex-and-domain-ratcheting.md)), **Simply-Typed / Strongly-Normalizing Functional $\lambda_\to$** (Haskell/Lean ADTs) scored **#1 across the entire board**: highest boundary density (**`BND = 32.9%`**), **`R_rew = 0.00`**, fewest semantic tokens (`76`), and compile-time exhaustiveness checking that bans infinite loops by construction.
- **Where it was wrong / bounded:**
  - **Untyped $\lambda$-calculus** scored **worst** (`BND = 3.8%`!) because it is Turing-complete and undecidable — it literally admits the infinite rabbit hole $\Omega = (\lambda x.\,x\,x)(\lambda x.\,x\,x)$!
  - **Pure Type-3 Regex** was compact (`74` tok, decidable $O(n)$), but cannot express arithmetic invariants or exhaustive case coverage (`R_rew = 0.73`).
  - **Practical takeaway:** Typed Python (`Literal` + `@dataclass` + `assert`: `BND = 26.4%`, `TRU+MAG = 14.1%`) hits the closest executable sweet spot to $\lambda_\to$ inside a Python repo.

---

### H-04 — Regex Pre-Typing Exposes Positional Space (So Regex May Be Unneeded)

- **Sean's hypothesis:** You could strongly type untyped Python with a regex precompile step — and if that works, it proves the type data is already stored in positional syntactic/semantic space, so you may not even need regex at all.
- **Verdict:** **Confirmed.**
- **Where you were right:** Across `148` zero-leakage slices (`15,788` distinct Python variables, [Note 11](../notes/11-rhd-dataset-latex-and-domain-ratcheting.md)), a zero-regex **positional syntactic+semantic neighborhood model (`lag ±1..3`)** agreed with an 11-rule regex pre-typer **`89.0%` of the time globally** (`90.9%–93.8%` on core billing modules). Even better, the unresolved "dark-matter" residual (`rx_unresolved_rate`) was **`3.8×` higher on rabbit-hole code** (`12.9%` vs. `3.4%`), pinpointing the exact untyped parameters behind real historical spirals (`unit`, `from_unit`, `to_unit`, `lunch_seconds`, `pieces`, `roster`).
- **Where it was bounded:** `11%` of variables remained genuinely dark-matter (no local literal/call clues), which is exactly where human/data-backed domain ratcheting is required.

---

### H-05 — Dark-Matter Parameters & Primitives Are Black Holes — Cap, Tag, and Ratchet

- **Sean's hypothesis:** Both dark-matter parameters and unbounded primitive types are black holes; scan the real input data, cap and tag them into closed finite sets/tuples, and expand *only* when a real exception parameter arrives.
- **Verdict:** **Confirmed (With a Major Plot Twist on Python Type Hints).**
- **Where you were right:** Closed-World Domain Ratcheting (`Enum`, `Literal`, finite lookup tables, explicit error tags on unseen inputs) directly prevents speculative algebra over infinite sets and matches the exact pattern that made our C++20 kernels small and bug-free.
- **The surprise nuance:** Nominal Python AST annotation coverage (`ast_typed_rate`) turned out to be **U-shaped (`AUC = 0.520`)** — files with **`100%` type annotations STILL had `45.9%` RHD**! Why? Because typing a parameter as `text: str` ($\Sigma^*$) or `qty: float` (`NaN`/`1e308`) satisfies `mypy` without creating a finite boundary wall! Only **finite-domain walls** (`code_bnd` + `Literal`/`Enum` ratchets) actually close the black hole.

---

### H-06 — Three Spaces (`OOP → ASM → Binary`) Show `C → Modern C++ std::` Is Prism Compression

- **Sean's hypothesis:** Comparing Old vs. Modern C++ `std::` across Space 1 (OOP), Space 2 (Assembly), and Space 3 (Binary) will show that `C` is the open-world primitive nightmare, `Modern C++ std::` is what Prism outputs, binary holds the compression, and Space 3 exposes why runtime failures become Undefined Behavior.
- **Verdict:** **Confirmed.**
- **Where you were right:** Running [`lab/cpp_study.py`](../lab/cpp_study.py) across 8 Old vs. Modern C++20 pairs ([Note 13](../notes/13-cpp-asm-binary-case-study.md)) produced all three empirical laws:
  1. **Zero-overhead compression inversion:** At `-O0`, Modern C++ templates look huge (`1,826 B`, $P_4 = 46.96\times$); at `-O2`, they melt to **`288 B` — `16%` smaller than Old C (`342 B`)** with higher Shannon entropy (`H = 5.57` b/B, $P_4 = 3.74\times$).
  2. **The BND Evaporation Law:** Semantic boundaries evaporate across compilation: **`12.9%` (Space 1) → `0.1%` (Space 2) → `0.0%` (Space 3)**.
  3. **UB deletes bounds in Space 3:** On `08_overflow_ub`, `-O2` legally deleted all `14` signed-overflow guard branches down to `0` (`16 B`), proving directly why Space-1 bounds cannot be assumed to survive into Space 3.
- **Where it needed nuance:** `std::` compression only activates under optimization (`-O2`) and closed-world sum types (`std::variant`, `std::span`, `std::string_view`); open-world OOP (`virtual` + `dynamic_cast`) still pays RTTI/vtable cost in Space 3.

---

### H-07 — With a Correct Map, Swap Binary Functions Without Recompiling

- **Sean's hypothesis:** Scripting loses compression, and raw binary scripting causes undefined behavior — *but* if you have the right map of the compression and call graph, why recompile? Just sub out functions and connected graphs directly in binary.
- **Verdict:** **Partially Right — Bounded by the Optimization–Linkability Conservation Law.**
- **Where you were right:** Across **explicit, un-inlined ABI seams** (`extern "C"` C ABI boundaries, `.dylib`/`.so` symbol tables, standalone `.wasm` exports, or JIT dispatch tables), you *can* swap out individual compiled modules or recall pre-compiled kernels without recompiling the whole program! That is how standalone native libraries and `.wasm` modules work.
- **Where it was wrong / bounded:** **The Optimization–Linkability Conservation Law ([Note 13](../notes/13-cpp-asm-binary-case-study.md)):** the reason `-O2` achieves its `16%` shrinkage and `100×` speedups is **cross-function inlining, register allocation, and dead-code elimination**, which *erases* internal function boundaries from Space 3. You face an inescapable trade-off:
  - Keep a seam linkable/swappable → pay an ABI boundary wall (blocking cross-boundary inlining).
  - Let `-O2` compress fully across calls → internal call-graph boundaries disappear from Space 3, so changing an inner helper requires recompiling that compilation unit.

---

### H-08 — Compile Python to C++ via Cython

- **Hypothesis:** Since Python can compile to C++ via Cython, can we compile existing Python modules directly into binaries and use the 3-way deltas (`Python → Cython → C++20`) as a blueprint for a C++ rewrite?
- **Verdict:** **Nuanced — Exposed a Huge Practical Trap, Validated the Delta Method.**
- **Where you were right:** Comparing the 4 stages on a production rate-conversion kernel (`100k` evals) *did* produce an exact roadmap of every Python dynamic-typing bottleneck (Cython `-a` yellow lines + Prism `P4` crystal peak). Once types were ratcheted (`cdef`), Cython jumped to **`376×`** (`1.77 ms`).
- **Where naive Cython broke:** **Untyped Cython was actually *slower* than pure Python (`677.1 ms` vs. `665.5 ms` = `0.98×`)** and bloated to **`77,960 B`** with **`P4 = 701.8×`** (`93/126` yellow lines of repetitive `PyObject*` refcounting and type checks!). Simply running Cython over untyped Python buys zero compression; **type ratcheting** is what does the work — and going all the way to native C++20 shrank the kernel another `20×` (`1,020 B`, `P4 = 7.56×`) while unlocking zero-import standalone `.wasm` and multi-core `std::thread`.

---

### H-09 — Bare-Metal C++20 + WASM Compute Beats Scripting

- **Hypothesis:** Moving hot compute kernels to bare metal (C++20 + WASM) gives us full-stack execution visibility, stronger types that expose rabbit holes, multithreading, and `std::` compression — whereas scripting separates abstraction from execution.
- **Verdict:** **Confirmed for Measured Batch Kernels; Corrected for Silent Scalar Wiring.**
- **Where you were right:** Across 5 production libraries (`libkern_rates`, `libkern_shifts`, `libkern_geo`, `libkern_reconcile`, `libkern_route`), batch C++20 kernels hit **`100×–2,130×`** (`50,176×` on naive all-pairs matching), passed ASan/UBSan + TSan + 0-import standalone `.wasm` (`14.5–32.5 KB`), and stayed `0` drift after fixing every core edge case caught by a 429,653-case cross-family differential audit.
- **Where it was wrong / corrected by profiling & cross-family review:**
  1. **Per-scalar FFI loses to Python:** Single-call `ctypes` made **8 of 17 scalar functions slower** than pure Python (`unit_key`, `round_quarter`, `point_in_polygon`, `haversine_m`, `roll_up`). Native wins require crossing the ABI once per **batch**.
  2. **Silent default wiring in pure-logic modules is a footgun:** It broke pure-logic repo rules (no I/O or env reads in core domain modules), left an unsealed path root, and caused silent shadowing (editing Python constants did nothing when the `.dylib` was loaded).
  3. **Not every module is worth porting:** `cProfile` proved `notation.py` was already `87.8%` LRU-cached + `73%` C `re.Pattern.search` — dropped immediately.
  4. **Resulting rule:** Land `native/` unwired first, profile before porting, and wire explicitly only at measured batch call sites with a fail-closed differential gate.

---

### H-10 — Tickets as a Compiled Functional Library (`libticket`) Instead of Prose

- **Sean's hypothesis:** Write the ticketing/process layer as typed functional nodes with dependency ordering, shared functions, and its own unit-test library instead of prose Markdown boards.
- **Verdict:** **Confirmed (Standalone Pilot Shipped & Green).**
- **Where you were right:** The `prism-libticket` pilot (`feat/libticket-pilot` @ `b95f908`, `22/22` tests passing, extended by Claude with `owner_approved`, `WaitsOnGate`, and `ExecutionRef`) proved ticket scheduling, dependency resolution, and owner-gate enforcement work cleanly as a deterministic algebraic DAG with zero regex board parsing.
- **What's still open:** Adopting it incrementally on live workflows without creating a second copy alongside existing boards.

---

## Open Hypotheses (Captured to Revisit & Test)

### H-11 — Semantic Buddy Inclusion Replaces Dead-End "Skip" Rules

- **Hypothesis (2026-12-11):** The "Skip Prism when a file is small or untested" rule misses the deeper point: an artifact's **semantic meaning** determines its membership across several overlapping sets and fields. When something looks like *"this doesn't work here"*, you don't skip — you **draw the link to its semantic buddy** (or **create the missing buddy**) and keep moving. Especially powerful when bootstrapping unfamiliar problem domains.
- **Why it fits Prism directly:** Prism's `SE_MAJOR_MINOR_PAIRS` already pairs every implementation band (`MODEL`, `CONTROLLER`, `VIEW`, `ARCH`) with a structural buddy (`TYPES`, `CONTRACT`, `UNIT`, `DOMAIN`), and `mag_tru_deficit` already flags slices missing `MAG`/`TRU` walls. Turning that flag from *"don't compress"* into *"link or scaffold the missing buddy"* is a clean next design step.
- **Falsifiable test to revisit:** On a real bootstrap in an unfamiliar domain, measure whether auto-detecting unpaired Major/Minor buddies (e.g., code with no `TYPES` or `UNIT` oracle) reduces first-pass rabbit holes compared to plain prompt instructions.

---

### H-12 — Self-Building `< 200`-Word Object System Covers the *Programming Domain*, Not the *Problem Itself*

- **Sean's hypothesis (2026-12-11):** Build a system of atomic single objects (all `< 200` words) that trigger to build and relate themselves to other objects, then fire Prism with the semantic-buddy rule (H-11): you get a **self-building system covering the programming domain of the problem — not the problem itself**. Closing the gap to the real problem requires real semantic understanding, not merely computational semantics.
- **Why this distinction is crucial:**
  - **What the self-building graph CAN close autonomously (*computational semantics*):** structural types, interfaces, ABI boundaries, call graphs, algebraic invariants, unit/property test harnesses, and compile-time completeness.
  - **What it CANNOT close autonomously (*grounded / referential semantics*):** what a real-world business fact, physical field event, billing dispute, or human judgment *means* outside the formal symbol system (machines do the brute-force technical closure; humans hold ground truth in reality).
- **Open lead to revisit:** Prototype a minimal `< 200`-word object kernel graph (each object declares its overlapping set tags + required buddy slots) and measure *where* autonomous closure stops cleanly and hands off a crisp, bounded question to the human owner.

---

### H-13 — Latin & Japanese/Kanji Assembly and C++ Expose Semantic Deltas English Truncates

- **Sean's hypothesis (2026-12-11):** Rewrite Assembly (or chunks of Assembly + C++) in **Latin**, and even better in **Japanese/Kanji**, then measure the semantic delta back to English in Prism. English is a "freeformed giant" whose conversion likely truncates or smears important semantic structure that inflected or logographic languages encode cleanly.
- **Existing foundation in Prism:** [Note 01](../notes/01-translation-phase-delta.md) (translation phase delta) and [Note 04](../notes/04-real-wordnet-and-compositional-grammar.md) (4-language WordNet k-core renormalization + SVO/SOV directional grammar) already give us the spectral machinery (`lab/spectrum.py`, `lab/cpp_study.py`).
- **Testable predictions & honest falsification checks (ready when we run the experiment):**
  1. **Predicted Space-3 Invariant (must hold):** English C++, Latin-mapped C++, and Kanji-mapped C++ (using C++20 Unicode identifiers / `#define` macro-mapped keywords + localized asm mnemonics) compile to the **exact same Space-3 binary bytes (`0` delta)** — isolating any real signal strictly to **Space 1 (cognitive + token-spectral space)**.
  2. **Predicted Latin Signal (inflected case morphology):** Encoding grammatical role (`nominative` source vs. `accusative`/`dative` destination) directly inside word inflections removes positional ambiguity (`MOV dst, src` Intel vs. AT&T!) and should shift `ORD`/`SEP` glue energy into tighter per-token `BND` markers.
  3. **Predicted Japanese/Kanji Signal (logographic roots + explicit syntactic particles):** Single Kanji characters pack whole multi-syllable semantic roots into 1–2 graphemes while particles (`は`, `が`, `を`, `に`, `へ`) act as crisp, unambiguous syntactic pole markers — predicting **higher semantic density and sharper carrier/payload separation** than polysemous English words (`set`, `run`, `check`, `load`).
  4. **Built-in confounder to control for (so we don't fool ourselves!):** Standard English-centric LLM BPE tokenizers often shatter Kanji into `2–3` UTF-8 byte tokens, artificially inflating *LLM token count* even when *character/morpheme entropy* is way tighter — so our test must measure **character/morpheme-level Prism spectra AND BPE token-level spectra separately**, plus round-trip `Source (JA/LA) → English → Source` information loss!
  5. **Cross-study rule (Sean, 2026-12-12):** Keep `EN ↔ Latin ↔ Kanji` active as a standing control probe across **all `H-14` studies** (Assembly/C++, Biology, Astronomy, Physics, Chemistry, Math, and later Social) to isolate *true problem-domain complexity* from *English lexical/polysemy overhead* — asking in every field: *"What does Prism tell us when we switch to and from English?"*
  6. **First empirical pass ([Note 14](../notes/14-cross-domain-n-to-p-and-language-probe.md), `lab/cross_domain_study.py`):**
     - **Space-3 invariance confirmed:** English, Latin, and Kanji C++20 compiled under `clang++ -O2` to the **identical `424 B` ARM64 `.text` (`SHA-256 = c5eb2cb2f4e60eb4`)**.
     - **English-hardcoded Prism blindness exposed:** Default Prism scored `BND = 0.00%` on both Latin and Kanji (missing keywords & particles), while language-aware mapping recovered `23.88%` on code and **`9.41%` on Kanji rule sentences** (vs `8.22%` Latin, `6.90%` English).
     - **Kanji sits halfway to Symbolic $P$:** `3.8×` fewer chars (`6.33` vs `23.97`), `1.50×` higher char entropy (`6.503` bits/ch), and `21%` fewer UTF-8 bytes across 30 science concepts; Latin cut word count `-16%` (`73` vs `87`) and achieved tightest prose `zlib` (`324 B`). Round-trip `JA/LA → EN → JA/LA` loss remains held for `PRISM-H13` with Sean.

---

### H-14 — Empirical N → P Phase-Binning on Public Datasets (Reality Boundary Test)

- **Sean's hypothesis (2026-12-11):** Start building out the $P$ set empirically: take a messy real-world public dataset (call it $N$), iteratively phase-bin its categorical/structural fields until its Prism spectrum bins like our computational $P$ (`TYPES`/`CONTRACT`/`UNIT` / C++20 cores), practice self-building `< 200`-word semantic-buddy objects inside those boundaries, and test whether **reality agrees with the discovered boundaries**.
- **Clean falsifiable experiment protocol (ready to run whenever we revisit):**
  1. Split a messy public dataset $N$ (e.g., public DOT bid tabulations, OpenStreetMap tags, or NOAA records) into **train (discovery)** and **held-out (reality check)** halves.
  2. Iteratively ratchet and phase-bin categorical/structural columns from the discovery half until Prism's `BND%`, `R_rework`, and octave profile match computational $P$.
  3. Generate the `< 200`-word semantic-buddy object graph (types ↔ models ↔ contracts ↔ tests) solely inside those phased boundaries.
  4. **Score against held-out reality:** Measure whether the unseen exception rate drops as Prism's spectrum approaches computational $P$ — directly testing where computational closure matches real-world boundaries and where grounded reality forces a ratchet.
- **Curated `30–79`-Year Open Longitudinal Candidate Datasets (Scouted 2026-12-12, Science First → Social Next):**
  - **Assembly Companion (`1949 → 2017+`, 75+ yrs):** `EDSAC Initial Orders → IBM 704 SAP → PDP-11 → x86-64 → ARM64 → WebAssembly LEB128` (zero download; direct companion to `lab/cpp_study.py`).
  - **Biology (`44–55` yrs):** Protein Data Bank / wwPDB (`1971`, 80-col PDB → mmCIF), GenBank (`1982`, public domain), Swiss-Prot / UniProt (`1986`/`2002`).
  - **Astronomy (`34–79` yrs):** Minor Planet Center (`1947`, 80-col punch cards → ADES XML/JSON), SIMBAD (`1972`, cross-ID & `otype` hierarchy), NASA ADS / VizieR (`1992`/`1996`).
  - **Physics (`60–69` yrs):** Particle Data Group (`1957`, Particle Zoo → Standard Model quantum numbers, `pdgLive`), CODATA Fundamental Constants (`1966 → 2019` SI exact-constant wall), NIST ASD.
  - **Chemistry (`38–66` yrs):** NIST-JANAF (`1960`), HITRAN (`1973`), SMILES (`1988`) → InChI (`2000s`) 4-notation compression ladder, PubChem / COD.
  - **Mathematics (`34–62` yrs):** OEIS (`1964`, 400k+ seqs `CC BY-SA`, empirical list $N$ → formula/program $P$), Mizar MML (`1973`/`1989`), Metamath (`1992`, `CC0`), arXiv math (`1991`) → Lean 4 Mathlib (`2017+`).
  - **Social (Queued After Science Calibration):** `30+`-yr datasets with drifting observer-dependent categories (e.g., US Census / IPUMS, FRED, Supreme Court reports, ICD codes).

---

### H-15 — Spoken Human Solidarity Structure and Dialogue Misunderstanding Key

- **Discovery (2026-12-14, Prism `v0.2.0` / `origin/main` @ `08c70c6`):** Running Prism's recursive Depth-2 (`12×12`), Hermitian purity, Mid/Side, and `lab/spectrum.py` analyzers on an anonymized, spoken high-solidarity human-guidance passage (`616` words, `786` est. tokens, `13` sections; raw personal text intentionally not stored) exposed an unexpectedly clean structural geometry:
  - **High purity & sparse support:** **`95.7%`** Hermitian top-3 purity (`91.4%` dipole purity) concentrated in only **`6/144`** active Depth-2 cells.
  - **Symmetric `LNK ↔ ORD` spine (`55.0%`):** `LNK.ORD` (`27.7%`) paired evenly with `ORD.LNK` (`27.3%`) — human connection coupled directly to concrete next indicated action.
  - **Localized `ORD.SEP` (`21.1%`):** Isolation/skipping warnings landed cleanly in `ORD.SEP` rather than bleeding across the whole text, alongside two `100%` atomic fixed points (`SET.LNK`, `BND.LNK`).
  - **Zero phase crosstalk:** Mid/Side analysis across the passage's two sequential phases measured **`imd_risk = 0.0`** (`stereo_width = 0.933`) — clean handoff without muddy overlap.
  - **Solidarity voice & density peak:** Pronoun distribution was `we = 39`, `I = 7` (appearing exclusively in lived-experience sections), `you = 3`; the densest `LNK`/`BND` spectral chord (`81.1%` offset) aligned directly with the single step explicitly described as hardest.
  - **Honest instrument boundary:** `ReworkRisk` (`R = 1.416`, `bnd = 3.5%`) detected conversational boundary thinness rather than grammar errors directly; minor spoken-to-written slips were caught only by reading the actual spans.
- **Open design lead (Queued for the Social phase of `H-14` & `PRISM-H13`):**
  - **Candidate 3rd Key in `prism/keys.py` (Dialogue / Communication Key, sibling to `Process/Contract` and `Ledger/Ops`):** Track `LNK ↔ SEP` polarity (connection vs. isolation/alienation), `we / I / you` voice shifts, and two-party Mid/Side + `imd_risk` crosstalk to separate **shared ground (Mid)**, **genuine divergence (Side)**, and **talking past each other (crosstalk)** across misunderstandings or cross-lingual translations (`EN ↔ Latin ↔ Kanji`).
  - **Falsifiable public testbed (zero private text):** Test on public conflict-and-repair pairs — multilingual treaty articles, resolved vs. stalled open-source RFC debates, public mediation transcripts, or legal majority vs. dissent opinions.
  - **Hard philosophical boundary:** Software stays a **mirror for clearing fog** (and local zero-dep tooling pushing back against centralized economics), never a substitute for real human connection.

---

### H-17 — Top-Down Inversion via Reverse Prism and Multi-Tree Grounding

**Sean's hypothesis (2026-12-28).** Pretrained frontier models alone are a dead end for top-down reasoning: pretraining learns bottom-up distributions, so attempting to pretrain "top-down" behavior derives overfitting to cached frames. Invert bottom-up AI into a top-down system at the **tool/harness layer**: traverse *up* first away from detail until higher-order context (`who / what / where / when / why / how`) is grounded, present coarse bins/colors before continuity, and funnel detail work *down* through Reverse Prism hydration.

---

### H-18 — Constant-Survey Fingerprinting, $O(1)$ Single-Band AC Modulation & Blind Dogfood Replay

**Sean's hypothesis (2026-12-28).** Frontier models across vendors (`6/6` cold models across Google, OpenAI, Anthropic) collapse into the same **Blue / Science** RLHF basin (`DRIVE` on Carwash, starving `Violet / Law` at `1–17%`). Rather than running $O(N)$ pre-task surveys or redundant Blue pools, stamp ONE single-band basis answer in `<1 ms` (`prism.spectrum_mod.stamp_text`), anchor it to an `.ac` skeleton (or auto-lift a zero-`.ac` Valence-0 `5W1H` skeleton via `extract_implicit_skeleton`), and modulate ONLY the 3 complementary bands + White-Light synthesis in **1 single $O(1)$ call** verified mechanically via Fisher-Rao $d_{\text{FR}}$.

**Empirical findings (2026-12-28):**
- **Why Violet starves:** Cold `Claude Opus 5.5` landed `Blue 33% / Violet 17%` on contract-free `SURVEY_V2`, then snapped naturally to **`Violet 58–60%`** the instant a real `.ac` law (`bound73.ac`) or multi-stakeholder governance frame entered the prompt.
- **Zero-`.ac` Carwash recovery (1 call, `16s`):** Starting from Codex's failed cold `DRIVE` basis with zero `.ac` file, `extract_implicit_skeleton` flagged missing `who / why / authority / reversibility`, `inferred_ac` surfaced *"to wash this car, pick it up, pay, or work a shift"*, and modulation hit **`FULL_SPECTRUM`** (`mean_lens_dFR = 0.419`).
- **6-case isolated blind replay across GEX & Prism (`rev~1` via `materialize_git_snapshot`, Bugs / Rabbit Holes / Features):** `6/6 FULL_SPECTRUM` (`d_FR = 0.262–0.388`), `5.2×–16.9×` skeleton compression on multi-file targets, caught breaking defaults & missing governance boundaries (`PART_KEYS` visibility in GEX spending sheet, `RED_CALL_ADMIN` breaking callers in Prism `traps()`, `localhost` `getaddrinfo` companion bug in `prism/hub.py`, synthetic AST `col_offset` guard in `prism/skeleton.py`), AND directly exposed & fixed a P1 `4,096`-file truncation bug in `prism.helix_spl.materialize_git_snapshot()` on GEX (`7,698` files).

---

### H-19 — Lost-Wax Reasoning (`prism reason` / `prism lwr`), Private Tree Climbing & Toggleable Independence Controls

**Sean's framing (2026-12-28).** Do not compete with data centers at inflating conceptual trees — frontier models are commoditized, always-incomplete inflation engines. Let the data center inflate the wax once, catch that expansion locally in `<1 ms` CPU (zero external deps, zero C++ `cast` namespace collision), freeze the **Inverse Mold** (`Space \ Filled`: missing colors, untouched `.ac` cells, missing `5W1H` axes, unhydrated spans), burn out silent assumptions, and pour straight into the negative pathways (`prism stamp` + `prism reason` / `prism lwr` + Reverse-Prism `hydrate_spans`).

**Private OSS Zero-Debugging Tree Climber ([`lab/tree_climb.py`](../lab/tree_climb.py)) & Empirical Results (2026-12-28):**
- **Default mode (executable Test-AC + Reverse-Prism `hydrate_spans` + $O(1)$ Modulation, `0` debug retries) on `seagrady22/parsedatetime` (`52eb845a4^1` → `3a3905c`, random seed `20261228`):**
  - Climbed **`8/8` strictly consecutive real commits unbroken** (`407 → 470` tests green, `+63` new historical tests, `0` regressions, `0` debugging loops).
  - Reverse-Prism on-demand `hydrate_spans()` fired on `4/8` steps (lifting unbroken climb height from `0/8` under naive upfront BM25 to `8/8`), and $O(1)$ `PrismMod` refined `5/8` steps (fewer edits on ISO-8601 `24:00`, C-speed `str.lower()` fast path, cleaned leaked module globals `_i, _w`, fixed cumulative `Calendar.parse()` target alignment on Step 8).
- **Toggleable Independence Knobs (`--alternate-families`, `--hide-tests`, `--alpha-blind`, `--canary-check`, master `--independence all`):**
  - **Split-Brain Canary (`t+0`, 40-bit runtime nonce, $p_{\text{null}} = 9.09 \times 10^{-13}$):** Planted in cold `Claude Opus 5.5` (`ack=True`), probed cold across `Claude`, `Gemini 4 Neon`, and `Codex GPT-6.3 Astra` → **`CLEAN_INDEPENDENT_T0`** (`0/3` leaks; persisted in [`notes/independence_canaries.jsonl`](../notes/independence_canaries.jsonl) for delayed `t+24h` / `t+7d` `--reprobe-canaries` checks).
  - **Hard-mode `--independence all` across `parsedatetime` (`45` scrambled symbols) + `guessit` (`68` scrambled symbols):** Even with all internal helpers scrambled (`_evalDate3 → _pfn_107`, `_evalWeekday → _pfn_116`) and tests hidden, cold `Claude` still derived the exact French weekday-prefix bug mechanism from the scrambled skeleton; meanwhile generic release-merge commits (`Merge pull request #941 from .../develop`) with hidden tests failed immediately (`NEW_AC_FAIL`) across all 3 vendors — empirically confirming H-16 (without explicit AC/behavioral intent, no model can infer hidden requirements). Also caught & fixed modulator timeout fallback and release-merge filtering in `lab/tree_climb.py`.
- **Scaled Multi-Repo Alternating-Family `prism reason` (LWR) Drift Audit (`parsedatetime`, `gql`, `guessit`; 15 commits repaired run [`notes/tree_climb_lwr_drift_v2_15.jsonl`](../notes/tree_climb_lwr_drift_v2_15.jsonl) + 13 commits first run [`notes/tree_climb_lwr_drift_15.jsonl`](../notes/tree_climb_lwr_drift_15.jsonl), 0 debugging loops):**
  - **Harness bugs caught & fixed by scaling:** (1) `prompt[:32000]` slicing amputated the trailing JSON lens schema (`dFR=0.00` on 13/13 first-run steps) — fixed via `_cap_packet()` before prompt assembly; (2) deleted test files crashed `git show sha:<deleted>` — fixed via `git diff --name-status`; (3) Step-0 baseline failure diffing prevents pre-existing cert/env failures (`gql` stripped `.pem` fixtures) and earlier-step carryovers from falsely triggering `REGRESSION_BREAK`; (4) `discover_climb_chain()` now filters out `scripts/` and `conftest.py` CI-only commits (`guessit` steps 2–5).
  - **Repaired 15-commit alternating-family climb (`claude -> agy:gemini -> codex`, `0` crashes):**
    - `parsedatetime` (5 brand-new commits `d9f91b8eae^1 → 6fed503cd6`): Cold `3/5` (unbroken `2`) → **`prism reason` (LWR) `5/5` UNBROKEN (`100%`)**, mean $d_{\text{FR}} = 0.29$ (`5/5 FULL_SPECTRUM`), rescuing 2 cold failures (`RETRIEVAL_OR_EMPTY` + `TIMEOUT`). Combined with the earlier `8/8` subtree, **`13/13` unbroken across two disjoint `parsedatetime` chains with `0` debug retries**.
    - `gql` (5 commits `4d28141c8f^1 → 085ca544b6`): Cold `3/5` → **`prism reason` (LWR) `4/5` (`80%`)**, mean $d_{\text{FR}} = 0.28$ (`5/5 FULL_SPECTRUM`), rescuing Step 3 (`codex` empty → `claude` LWR 3-file `Mapping` fix) and refining `4/5` patches.
    - `guessit` (5 commits): `1/1` (`100%`, `d_FR = 0.32`) on the sole library-code commit (`guessit/__main__.py`); the other 4 commits touched only CI/workflow scripts (`scripts/*.py`, `conftest.py`).
  - **Auditing OSS vs. `prism reason` (LWR) structural drift against live upstream `HEAD` ("How do we know OSS is correct?"):**
    - **6 real live upstream bugs / edge defects caught by inspecting LWR drift:**
      1. `parsedatetime` `HEAD` (`PR #396`): `elif offset == 2:` missed leap-day clamping & weekday recomputation → `Calendar(Constants('nl_NL')).parseDT('over jaar', datetime(2024, 2, 29))` **crashes live with `ValueError`** (same on `de_DE`); LWR fixed it on try #1.
      2. `parsedatetime` `HEAD` (`PR #370`): unanchored `CRE_WEEKDAY.search(chunk1)` steals unrelated earlier weekdays (`parseDT("Since Monday was busy, reschedule to next week", 2026-12-23 Wed)` wrongly returns `Mon Dec 28` instead of `Wed Dec 30`); LWR anchored `m.end() == len(chunk1)`.
      3. `parsedatetime` `HEAD` (`PR #370/#374`): `"Monday next week"` and `"next week on Friday"` return `accuracy = ACU_WEEK` (`ACU_DAY=False`); LWR explicitly updated `ctx.updateAccuracy(ctx.ACU_DAY)`.
      4. `parsedatetime` `HEAD` (`PR #392`): silently accepts invalid ISO time `'2020-01-01 24:00:01'` as `00:00:01`; LWR rejected `:01`.
      5. `gql` `HEAD` (`PR #630`): early `if self.current_result is None: return {}` BEFORE `_get_fragment()` silently swallows `GraphQLError` for undefined fragments (`...UndefinedFragment`) whenever the parent object happens to be `null`; LWR placed the guard after `_get_fragment()`, preserving schema/document validation.
      6. `gql` `HEAD` (`PR #633`): `PhoenixChannelWebsocketsTransport._parse_answer` calls bare `int(ref)`, silently routing JSON `ref: true` and `ref: 1.9` to `listener_id = 1`; plus `WebsocketsTransport._parse_answer` builds unbounded 100 KB exception messages (`100,047` chars) and leaks raw `RecursionError`/`TypeError`. LWR explicitly rejected bool/float `ref` and capped error payloads (`answer[:1000]`).
    - **4 cases where upstream OSS honestly beat `prism reason` (LWR):**
      1. `gql` (`PR #632`): OSS called `await self.wait_closed()` (honors `close_timeout`); LWR called unbounded `await self._wait_closed.wait()`.
      2. `gql` (`PR #633`): OSS added catch-all `except Exception` in `SubscriptionTransportBase._receive_data_loop` (`common/base.py`) for defense-in-depth across all subclasses; across two independent vendor pairs (`claude→agy` and `agy→codex`), LWR only hardened the 3 concrete subclasses.
      3. `parsedatetime` (`PR #403`): OSS wired `locale.re_values['ordinals']` (locale-extensible); LWR used an English-only regex.
      4. `parsedatetime` (`PR #407`): OSS propagated `endOfDay` in `parsedatetime/context.py` for clean nested-parse composability; LWR patched only `__init__.py`.

---

### H-20 — Why Pure Top-Down Loses Silent Leaf Guards & Why Bidirectional (Top-Down Seam + Bottom-Up Leaf) Wins

**Sean's question (2026-12-29).** After seeing all 4 OSS wins cluster at architectural trunk seams (`wait_closed()`, `common/base.py`, `pdt_locales/base.py`, `context.py`) while all 6 LWR wins clustered at leaf guards, Sean asked: *"test that fix [trunk-first hydration + seam-ownership check], and also look for whether we lose anything going top to bottom. we might need to do both at first and reason about why that is the case."*

**Controlled 8-Commit A/B/C Ablation ([`lab/lwr_direction_ablation.py`](../lab/lwr_direction_ablation.py), [`notes/lwr_direction_ablation_8.json`](../notes/lwr_direction_ablation_8.json), [`notes/lwr_direction_ablation_trunk3.json`](../notes/lwr_direction_ablation_trunk3.json)):**
- Built a zero-LLM `<1 ms` AST Trunk-Seam Extractor (`extract_trunk_seams()` in `lab/tree_climb.py`) that climbs inheritance graphs (`Sub -> Base`) and shared seam files (`base.py`, `context.py`, `registry.py`) and pins `ARCHITECTURAL TRUNK MAP` to line 1 of the packet.
- Tested **identical cold candidates** across 3 LWR modes (`bottom_up`, `top_down`, `bidirectional`) on 4 trunk commits (`gql #632, #633`, `parsedatetime #403, #407`) + 4 leaf-guard commits (`gql #630`, `parsedatetime #396, #370, #392`) with mechanical live Python probes:
  1. **What pure `top_down` GAINED:** On `parsedatetime #403` (2/2 independent runs), pure `top_down` broke free of the cold `__init__.py` leaf patch and relocated spelled-out ordinals cleanly into `parsedatetime/pdt_locales/base.py` (`locale_keys` + `ordinals`, `100%` tests passing), while `bottom_up` stayed in `__init__.py` (2/2 runs).
  2. **Three concrete things pure `top_down` LOST (empirically proved):**
     - **Silent leaf-contract loss via premature parent short-circuit (`gql #630`):** Pure `top_down` climbed up to `ParseResultVisitor.enter_field` and skipped descendants on `null`, silently **re-introducing upstream OSS's exact bug** (swallowing `GraphQLError` on `...UndefinedFragment`). Both `bottom_up` and `bidirectional` kept `_get_fragment()` before returning `{}` (`GraphQLError` preserved).
     - **Silent leaf-bug blindness (`gql #633`):** Pure `top_down` removed leaf validation assuming `common/base.py` covered everything — dropping **all three** leaf catches (`Phoenix` `ref=true`, `ref=1.9`, and `100 KB` error truncation), because a trunk `except Exception` wrapper **cannot observe silent leaf coercions (`int(True) == 1`) that never raise an exception**.
     - **ABI-breaking over-abstraction (`gql #633`, Run 1):** Pure `top_down` refactored `SubscriptionTransportBase._parse_answer` into a concrete Template Method with a new `@abstractmethod _parse_json_answer`, passing `100%` of internal tests while breaking every external subclass overriding `_parse_answer` (`TypeError`). Adding an explicit ABI-preservation rule cured this immediately.
  3. **Bidirectional (`Top-Down + Bottom-Up`) proof on `gql #633`:** On the exact same cold candidate and modulator (`codex`), `bottom_up` scored `(Trunk=False, Leaf=True)`, `top_down` scored `(Trunk=False, Leaf=False)`, and **`bidirectional` scored `4/4` (`Trunk=True, Leaf=True`, $d_{\text{FR}} = 0.29$)**: ABI-safe `common/base.py` catch-all (`DummySub` `RuntimeError` → `TransportProtocolError`), `ref=true` rejected, `ref=1.9` rejected, and 100 KB error capped to `296` chars!
  4. **Why *order* matters (remaining tension on `pdt #403`):** When both passes share ONE single prompt anchored to an already-working bottom-up cold diff, status-quo anchoring kept `bidirectional` in `__init__.py` on `pdt #403` while pure `top_down` relocated to `pdt_locales/base.py`. **Structural conclusion:** Top-down (trunk seam placement — *where* systemic invariants live for future code) and bottom-up (leaf guards — *what* silent non-raising anomalies hide at the edges) are mathematically orthogonal; the ideal sequence is **Top-Down seam selection FIRST (unanchored to a leaf diff), THEN Bottom-Up leaf audit** — matching Sean's Reverse-Prism architecture.

---

### H-21 — Membrane Configuration $(I_M, \partial M, E_M)$ & 20-Commit 4-Repo Scaled Membrane LWR Audit

**Sean's insight (2026-12-29).** Directionality ("top-down vs. bottom-up") is only a 1D shadow of the real structure: nested subtrees separated by **Membranes** (APIs/contracts) that partition invariants into three exact sets:
- **Interior ($I_M$):** Leaf behavior invisible across $M$ (silent `int(True)==1`, `...UndefinedFragment` on `null`, `elif offset==2`, `answer[:1000]`).
- **Boundary ($\partial M$):** The API/ABI contract itself (`@abstractmethod` signatures, public wrappers like `wait_closed()`, `.ac` laws).
- **Exterior ($E_M$):** Systemic guarantees across all current and future sibling subtrees sharing $M$ (`SubscriptionTransportBase._receive_data_loop`, `pdt_locales/base.py`, `pdtContext.update()`).

**Controlled Proof & 20-Commit 4-Repo Scaled Membrane LWR Run ([`notes/lwr_membrane_proof_v2_3.json`](../notes/lwr_membrane_proof_v2_3.json), [`notes/tree_climb_membrane_20.jsonl`](../notes/tree_climb_membrane_20.jsonl)):**
- **Controlled Proof (`lwr_mode="membrane"`, unprivileged reusable cold draft + Non-Suppression Rule + AST `@abstractmethod` $\partial M$ surfacing):**
  - `gql #633` (`codex` on cold `gemini`, $d_{\text{FR}} = 0.20$): **4/4 (`E_M=True, ∂M=preserved, I_M=True`)** — `SubscriptionTransportBase._receive_data_loop` catch-all + `Phoenix ref=true` & `ref=1.9` rejected + 100 KB error capped to `296` chars.
  - `gql #630` ($d_{\text{FR}} = 0.39$): **Non-Suppression Rule held (`I_M=True`)** — explicitly rejected premature `enter_field` short-circuiting so `_get_fragment` still raises `GraphQLError` on `null` objects.
  - **Key Lost-Wax design lesson:** Withholding the cold draft *completely* caused a 240s re-inflation timeout on 4-file `gql #633` (`notes/lwr_membrane_proof_3.json`), whereas passing it as an *unprivileged reusable snippet draft* kept $O(1)$ speed while breaking file-placement anchoring.
- **20-Commit 4-Repo Scaled Alternating-Family Climb (`prism`, `parsedatetime`, `guessit`, `gql` × 5 commits, `0` crashes):**
  - **`gql` (5 brand-new commits `3bb7168a89 → 061629fc97`):** Cold `2/5` → **Membrane LWR `4/5` (`80%`)**, rescuing 2 consecutive cold failures (`#606 httpx2` + `#598` multipart empty `Content-Type`, $d_{\text{FR}} = 0.28\text{–}0.44$); on `#611`, Membrane independently derived the exact `(str, bytes, bytearray, memoryview, Mapping)` exclusion set matching `graphql.pyutils.is_iterable`.
  - **`prism` (self-dogfooding `f2ce89d2ea → ae0d8eb160`):** Step 1 (`#72` `_safe_io.py`) `PASS` ($d_{\text{FR}} = 0.41$, cleanly partitioned `_mend_folder_arguments` $E_M$, signature $\partial M$, and POSIX-on-NT / UNC / `--` $I_M$ guards); Steps 2–5 hit transient `agy` cold empty blanks (now fixed via 1-retry guard in `_cold_one_shot_patch`) and missing `open_text` hydration (`#77`).
  - **Two crucial honest failure/hygiene catches exposed by scaling:**
    1. **Over-eager $E_M$ promotion regression (`parsedatetime 5/5`, `PR #401`):** Cold `gemini` passed with the exact 1-line regex token guard `(?!\w)` on `RE_RTIMEHMS2`; Membrane `codex` tried to hoist the lexical boundary into `Calendar.evalRanges` ($E_M$) and broke `TestIso8601` (`LWR_REGRESSED_COLD_PASS`) — proving lexical token boundaries belong at the grammar seam, not hoisted into caller loops.
    2. **Hermetic blindness leak caught & sealed (`parsedatetime 3/5`, `PR #403`):** `claude-opus-5-6` escaped its empty `cold_dir`, read `/tmp/prism_tree_climb/parsedatetime` on disk, and self-reported *"Provenance: this is not a blind solution"* (disqualified from scoring!). Sealed permanently in `prism/spectrum_mod.py::invoke_cold_prompt()` by adding `--tools ""` for `claude` and `-c web_search="disabled"` for `codex`.

---

### H-22 — Zero-Overfit Held-Out Generalization Test (`pallets/click`, `pypa/packaging`, `pallets/jinja`)

**Sean's challenge (2026-12-29).** *"the problem i have is, did we overfit? if we solve these problems and pass our scaling, can we pass on unrelated repos?"*

**Overfit audit & scrub (enforced by unit test `test_zero_repo_specific_overfit_in_membrane_and_trunk_extractor`):**
- Caught and scrubbed all repo-specific symbol hints (`_receive_data_loop`, `wait_closed`, `re_values`, `updateAccuracy`, `pdt_locales`, `_get_fragment`, `GraphQLError`, `evalRanges`, `int(True)`, `ACU_DAY`) from `extract_trunk_seams()` and `_prism_modulated_one_shot_patch()`. Replaced `extract_trunk_seams()` with **100% pure AST graph math** (inheritance edges, base→overridden-leaf call edges, `@abstractmethod` ABI list, and compact modules ranked purely by intra-repo import fan-in).
- Also diagnosed and fixed 4 genuinely general scaling bugs (`ev.kind == "func"` missing from BM25 candidates, `[:60]` file truncation, skeletons sitting ahead of hydrated spans before `_cap_packet`, and `>300`-line on-demand file hydration returning `""` — lifting mechanical hydration recovery on the 12 prior failed commits from `0/12` → `12/12`).

**Strictly Held-Out 15-Commit Hermetically Sealed Benchmark ([`notes/tree_climb_holdout_15.jsonl`](../notes/tree_climb_holdout_15.jsonl), 3 never-before-seen `src/`-layout repos × 5 commits, `--alternate-families`, `claude --tools ""`, `codex -c web_search="disabled"`, 0 debug retries):**
- **Reliability generalized 100% cleanly on unseen repos:** `15/15` (`100%`) patches applied cleanly (`0` `APPLY_DRIFT`, `0` `RETRIEVAL_OR_EMPTY`, `0` `TIMEOUT`, `0` `REGRESSION_BREAK` across **67,308 total tests**), `15/15 FULL_SPECTRUM` (mean $d_{\text{FR}} = 0.36$, range `0.29–0.43`).
- **Binary 1-shot zero-debug pass rates (honest apples-to-apples):**
  - `pallets/jinja`: **4/5 (`80%`)** (Cold `4/5`, Membrane `4/5`).
  - `pypa/packaging` (`64,198` tests): Cold `2/5` → **Membrane `3/5` (`60%`)** (rescued Step 2 `a6308d48` from Cold `RETRIEVAL_OR_EMPTY` to `64,199/64,199` passed; raw log flagged `NEW_AC_FAIL` only on `pytest` exit code 5 for deselected property tests — now fixed).
  - `pallets/click` (`2,269` tests): **2/5 (`40%`)** raw (Cold `2/5`, Membrane `2/5`; Step 3 had `0` new full-suite failures across `2,604` tests, blocked only by mypy-only `tests/typing/*.py` scripts).
  - **Combined held-out total:** Cold **`8/15` (`53.3%`)** → Scrubbed Membrane LWR **`9/15` (`60.0%`)** (1 clean rescue, 0 regressions).
- **Two brand-new live upstream `HEAD` defects caught on completely unseen held-out repos:**
  1. **`pallets/jinja` `HEAD` (`do_xmlattr`):** Upstream regressed non-`str` dict keys (`Environment().from_string("{{ d|xmlattr }}").render(d={123: "x"})` crashes live with `TypeError: expected string or bytes-like object, got 'int'`) and emits unbounded `100,041`-char `ValueError` messages on 100 KB bad keys; scrubbed Membrane LWR stringified keys before regex matching and bounded diagnostic output.
  2. **`pallets/click` `HEAD` (`PR #3902`):** Upstream deleted `_truncate_visible` / `_handle_long_word` from `click._textwrap.TextWrapper` (live repro: `TextWrapper(width=6, break_long_words=True).wrap("\x1b[31mabcdefghij\x1b[0m")` breaks after 1 visible character `"\x1b[31ma"` by miscounting ANSI bytes); scrubbed Membrane LWR preserved `_truncate_visible` and fixed help wrapping in 1 edit at `formatting.wrap_text()`.
- **Honest remaining misses on held-out repos:** Multi-PR branch merges (`click #3910`), sweeping major-version deprecation removals (`click #3929`), large multi-file index refactors exceeding the 1-shot packet (`packaging #1568`), and error-message-location mismatches (`packaging #1403`, where moving backslash rejection to `_tokenizer.py` passed `2,855/2,858` tests but failed 3 exact caret/message format assertions).
