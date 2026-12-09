# Note 02 — Free-Form Proof Sketch & Falsification Roadmap

*Date: 2026-12-08 · Status: Founding theorem sketch + 3 decisive falsification tests.*

## The Core Claim

Much of the apparent "reasoning error" in human↔LLM engineering is not model stupidity—it is **communication-channel impedance mismatch**. Because natural language mixes structural syntax, repeating schema, conceptual intent, and governance/safety rails into one unseparated "white light" stream, prompts suffer measurable **axis ambiguity** and **spectral rotation** across handoffs, driving an underdamped `build → fix → fix` ringing loop.

Separating token streams into orthogonal spectral components on a local CPU—and exchanging **impedance-matched spectral frames** (a compact common frequency language)—preserves macroscopic meaning across resolutions while cutting both rework ringing and raw token overhead.

---

## Empirical Lemmas Already Observed

1. **Lemma 1 — Permutation-Calibrated Spectral Phases (Note 00):**
   Under the exact permutation-normalized Symbolic Wiener–Khinchin spectrum $E_c(f)$ (where shuffled tokens = `1.00×` across every frequency and optical band), real token streams separate deterministically without an LLM into:
   - *White Gas* (`1.00×` flat shuffled null),
   - *Hyperuniform Crystals* (JSON/logs: long-wave power $\to 0.00\times$, Bragg spikes $>100\times$, anomalies appearing as long-wave Violet crystal defects), and
   - *Conceptual Clouds* (code: `21` chronological subsystem chords extracted from just 20 complex FFT bins vs `0` on the shuffled null).
2. **Lemma 2 — Multi-Resolution Scale Invariance (Note 00):**
   Across a 7-month, 2,653-commit timeline (1,721 canonical words), `115` daily bins ↔ `27` weekly bins preserve `r = 0.951` of cross-band correlation, Top 5 unsupervised SVD eigen-themes hold `75.2%` of variance, and keeping only the Top `1.2%–4.6%` of canonical vocabulary preserves `r = 0.889–0.960` of bin-to-bin semantic recurrence.
3. **Lemma 3 — Quantifiable Handoff Rotation & Ringing (Notes 00–01):**
   - Across an uncalibrated human → translator-LLM → builder-LLM handoff, spectral rotation reached $\theta = 66.4^\circ\text{–}83.3^\circ$, SNR fell `-15.2` to `-23.8 dB`, and polarity flipped from `+0.80` (generative) to `-0.73` (prohibitive)—factoring cleanly into **Independent-Axis Lock Error** ($\theta = 62.9^\circ$) and **Governance Wrapper Impedance** (`67.6%` process+guardrails).
   - Across 7 months of production commits, daily `feat → fix` cross-correlation rings asymmetrically for 3 days (`-1d: +0.29` → `0d: +0.67` → `+1d: +0.51` → `+2d: +0.44` → `+3d: +0.37`), with ~60–75% of features triggering a 48h rework fix, while crisp shared-vocabulary domains drop fix rates to `3–4%`.

---

## Three Decisive Falsification Tests (From Sketch to Hard Proof)

To hold up as open-source science, each claim must survive a falsifiable experiment:

### Test 1 — Causal Intervention on Translation Rotation ($\theta \to$ Rework Ringing)
- **Protocol:** Run $N \ge 20$ matched coding/analysis tasks split between (a) uncalibrated prose/relay prompts ($\theta > 45^\circ$, mixed governance & intent) and (b) **Prism-matched prompts** ($\theta < 20^\circ$, with explicit `Channel 0` governance envelope, `Channel 1` independent-axis/invariant header, and `Channel 2` canonical conceptual chords).
- **Prediction:** First-shot clean pass rate rises significantly and follow-up correction turns drop by $\ge 2\times$.
- **Falsifier:** If reducing $\theta$ and separating Channel 0 produces no measurable drop in correction turns, channel impedance is not the dominant error term.

### Test 2 — Bridging the 1-to-1 vs. Many-to-One Prose Boundary Locally
- **Protocol:** On fluid natural-language documents (where synonyms and pronouns smear exact-token FFT power), apply a tiny local CPU equivalence projection (co-occurrence PMI clusters or lightweight static subword vectors—a few MB, zero GPU) *before* computing `extract_phase_chords`.
- **Prediction:** Phase-locked chord recovery on prose increases $\ge 5\times$ while the shuffled-prose null control remains at `0` chords.
- **Falsifier:** If synonym folding inflates false-positive chords on shuffled controls or fails to recover true document section structure, linear local folding is insufficient for fluid prose.

### Test 3 — Prism Spectral Frame Compression Benchmark for LLMs
- **Protocol:** Define a concrete **Prism Spectral Frame** wire format (`schema_crystals` + `anomaly_defects` + `phase_chords` + `flux_segments`) and evaluate downstream LLM accuracy on code navigation, log root-cause, and spec-compliance benchmarks comparing raw white-light context (20k–100k tokens) vs Prism-compressed frames (2k–10k tokens).
- **Prediction:** Equal or higher downstream accuracy at **5×–10× fewer input tokens** (and lower attention dilution / latency).
- **Falsifier:** If downstream accuracy drops materially whenever syntactic carrier waves are factored out, current LLMs still rely on raw surface syntax cues that a Prism frame must either retain or translate via a decoder.
