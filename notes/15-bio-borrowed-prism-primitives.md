# Note 15 — Six Bio-Borrowed Prism Primitives (`prism/bio_primitives.py`)

**Date:** 2026-12-15  
**Branch:** `feat/bio-prism-primitives`  
**Invariant Status:** 100% pure Python stdlib (`test_zero_deps.py` PASS), `0` dependency cycles in `prism/` (`test_prism_own_package_has_zero_dependency_cycles` PASS), MCP `tools/list` = `3,860 B` (`965` est tokens `< 1,000` cap; zero schema bloat).

---

## Origin — What DNA, mRNA, Vaccines & 3D Protein Folds Taught Prism

Running Prism's own mathematical primitives (`lab.cpp_study` Wiener–Khinchin periodicity, `prism.recursive.hermitian_purity`, `prism.eidophone.solve_laplacian_modes`, `lab.rationals`) against real NCBI RefSeq/GenBank sequences and cached RCSB `.cif` protein crystals (`1MBN`, `4HHB`, `1INS`, `1CYC`, `2LYZ`) surfaced six transferable engineering mechanisms:

1. **The Moderna Trap (`-O2` Watchdog Brake Deletion):** Aggressive `GC3 = 95.4%` synonymous compression on Moderna `mRNA-1273` (`P3 = 180.1×`) eliminated slippery `UUUU` runs (`50 -> 0`), but because all 3 STOP codons start with `U`, accidentally deleted `98.6%` of backup `-1/+2` off-frame stop traps (`145 -> 2`, stretching worst-case runaway `43 -> 821 aa`).
2. **Slot-2 Polarity Switch vs. Slot-3 Wobble:** In the genetic code, Position 3 is `68.9%` silent cushion while Position 2 is `0.0%` silent (strict hydrophobic-vs-hydrophilic master switch; Sickle Cell `GAG->GTG` and BRAF V600E `GTG->GAG` are the same Pos-2 cliff in opposite directions).
3. **Blind Laplacian Rediscovery of Chemistry (`r = -0.856`, `p = 1.52e-6`):** Given zero chemistry input — only the 20×20 single-nt codon mutation graph — `solve_laplacian_modes()` blindly lined up all 20 amino acids along Woese Polar Requirement.
4. **1D-Flat vs. 3D-Folded Hermitian Crystal & Blind Fiedler Scissors:** 1D adjacent amino-acid transitions were flat vs. random shuffle (`Δ ≈ 0%`), whereas folded 3D long-range contacts (`< 8 Å, |i-j| > 12`) crystallized across all 5 `.cif` structures (`+2.7%` to `+9.2%` above null); on `2LYZ` Lysozyme, the blind Fiedler zero-crossing placed catalytic scissors `Glu35` (`-0.180`) and `Asp52` (`+0.709`) on opposite jaws.
5. **90-Myr Evolutionary Mid/Side (`1MBN.cif`):** Across Human, Sperm Whale, and Mouse Myoglobin, wobble Pos-3 drifted `3.8×–5.6×` faster than Pos-2 while `7/7` (`100.0%`) of Heme-pocket residues (`< 5 Å`) stayed locked in `Mid`.
6. **Mitochondrial Phase Cancellation:** Scanning the whole `16.5 kb` circular mitochondrial genome read `P3 = 0.85×` (destructive phase interference across out-of-phase genes) until spliced into aligned CDS frames (`55.49×`, `65×` recovery).

---

## Implemented Primitives & Verified Real-Data Benchmarks

| # | Primitive | Home & Live Wiring | Real-Data Verification |
|---|---|---|---|
| **1** | **Stop-Brake Survival Gate** (`extract_stop_brakes`, `audit_stop_brake_survival`, `apply_stop_brake_pinning`) | `prism/bio_primitives.py` → wired into `prism_packet` (skeleton chain) & `prism/prompt_lint.py` (`--compressed`) | Catches telegraphic prompt compression dropping `>= 75%` of invariants (`watchdog_alert=True`) and auto-pins compact guard-heavy symbols inside packet headroom. |
| **2** | **3-Slot Blast-Radius Slew** (`classify_line_blast_slot`, `score_diff_blast_radius`) | `prism/bio_primitives.py` → wired into `prism/dsp_fx.py::measure_event_slew`, `prism/log_filter.py` (`diff`), & `prism/prompt_lint.py` (`--diff`) | On real Prism Triad fix commit `56b1432` (`3,451` changed lines), isolated `15` real Slot-2 polarity/guard flips (`else:` → `elif cap_code > 0:`, `== "load"` → `in ("load", "unsafe_load")`, `negation_flip`) with `0` comment false positives. |
| **3** | **Blind Co-Occurrence Laplacian (`H-13` Fix)** (`tokenize_unicode_morphemes`, `blind_laplacian_poles`) | `prism/eidophone.py` (pure leaf, zero `prism.*` imports) → auto-invoked by `prism/recursive.py` on non-ASCII / zero-BND text | On parallel EN / Latin / Japanese rules: old English lexicon scored `0.0%` BND on Latin & Japanese; blind Laplacian recovered **`22.9%` Latin** (`et, omnis`) and **`56.2%` Japanese** (`の, を, し, て, に, 、`) with zero dictionaries. |
| **4** | **3D Call-Contact Hermitian & Fiedler Hinge Scissors** (`compute_3d_contact_12x12`, `find_fiedler_hinge_scissors`) | `prism/bio_primitives.py` + `prism/eidophone.py` → wired into `prism_spectrum(closure=True)`, `compute_graph_spectrum`, & `prism/tag_team.py` | On GEX's 5-file `weekly_tl_*` cluster (`1,016` long-range contacts, `238` cross-file): **3D `P3 = 92.4%` vs 1D `88.4%` (`+4.0%` lift)**; blind Fiedler (`λ2 = 0.0213`) isolated `material_for_ticket` (`+0.0316`) and `write_rows` (`-0.0398`) across the hinge. |
| **5** | **Git-History Evolutionary Mid/Side** (`compute_git_evolutionary_ms`, `check_diff_touches_heme_core`) | `prism/bio_primitives.py` → wired into `prism/tag_team.py::plan_tag_team` (`BIO-GUARD` brief annotations) | Over 80 real Prism commits (pathspec-scoped, milliseconds): identified `bands.py` (`0` commits, `fan_in=3`), `synth.py`, `recursive.py` as **Heme Core** and `skeleton.py` (`75` commits) / `dsp_fx.py` (`12` commits) as **Outer Shell**. |
| **6** | **Splice-Before-Scan Demuxer** (`splice_interleaved_log`, `splice_mixed_source`) | `prism/bio_primitives.py` → `splice_interleaved_log` auto-invoked inside `prism/log_filter.py::compress_log` | Demuxed 4-worker interleaved log (`41` lines → `9` lines, **`5.01×`**) preserving `[gw2] AssertionError`; Python `tokenize`-exact splicer separated `mcp_server.py` into `40,576` exon tok vs. `1,154` docstring intron tok (`11` blocks). |
