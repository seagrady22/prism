# Notes

Ideas and working logs from the sessions that built Prism, in the order they were written.
They are not documentation and not proven results. A number in a note was measured on the inputs
that session had; treat it as a lead to re-check, not a finding.

Where a note names code, the research code now lives in [`lab/`](../lab/README.md). The
zero-dependency product core is [`prism/skeleton.py`](../prism/skeleton.py),
[`prism/bands.py`](../prism/bands.py), [`prism/hub.py`](../prism/hub.py),
[`prism/mcp_server.py`](../prism/mcp_server.py), [`prism/keys.py`](../prism/keys.py),
[`prism/recursive.py`](../prism/recursive.py), [`prism/synth.py`](../prism/synth.py),
[`prism/dsp_fx.py`](../prism/dsp_fx.py), [`prism/log_filter.py`](../prism/log_filter.py),
and [`prism/binary_xray.py`](../prism/binary_xray.py).

## Index

| Note | Topic |
|---|---|
| [00-founding-experiments.md](00-founding-experiments.md) | Permutation-normalized Symbolic Wiener–Khinchin spectra, 3 phases of token matter, and scale invariance |
| [01-translation-phase-delta.md](01-translation-phase-delta.md) | Measuring channel rotation $\theta$, SNR drop, and polarity flip across a human → LLM → LLM handoff |
| [02-proof-sketch-and-falsification.md](02-proof-sketch-and-falsification.md) | Founding proof sketch and 3 decisive falsification tests |
| [03-dictionary-graph-and-prism12-language.md](03-dictionary-graph-and-prism12-language.md) | Controlled 96-concept Graph Laplacian invariance (`EN`/`ES`/`DE`) and Prism-12 spec v0.1 |
| [04-real-wordnet-and-compositional-grammar.md](04-real-wordnet-and-compositional-grammar.md) | Real 347k-word 4-language WordNet k-core renormalization and directional SVO/SOV grammar |
| [05-primes-rationals-and-semantic-compression.md](05-primes-rationals-and-semantic-compression.md) | Prime-factorized semantic rationals, Stern–Brocot snapping, and continued-fraction sentences |
| [06-twelve-band-eq-and-enveloping.md](06-twelve-band-eq-and-enveloping.md) | 12-band Major/Minor SE spectrum, L-shape attenuation, ADSR curves, and cross-bin enveloping |
| [07-skeletons-sidechaining-and-multiband.md](07-skeletons-sidechaining-and-multiband.md) | Pre-LLM Token Skeletons, multiband limiting, sidechain ducking, and exact-span hydration |
| [08-synthesthesia-and-bidirectional-visual-cueing.md](08-synthesthesia-and-bidirectional-visual-cueing.md) | Synthesthesia DSP primitives, Reverse-Prism visual cues, and bias-free spatial attention pointers |
| [09-improv-and-tempo.md](09-improv-and-tempo.md) | Bounded improvisation (`Minor` form vs. `Major` solo), tempo, rhythmic pumping, and anti-rush governor |
| [10-reiss-mcpherson-dsp-and-hermitian-prism.md](10-reiss-mcpherson-dsp-and-hermitian-prism.md) | Reiss & McPherson DSP FX chain (Anti-Alias, Unmask EQ, Lookahead Soft-Knee, Mid/Side, Channel Vocoder, Ring-Mod Diff, Doppler, Repo IR), 4-Key Transposition, Binary SSA DAG & Hermitian Synergy |
| [11-rhd-dataset-latex-and-domain-ratcheting.md](11-rhd-dataset-latex-and-domain-ratcheting.md) | Rabbit-Hole Detection (RHD) across 349 production tickets, LaTeX carrier/payload firewall, 6-formalism $\lambda_\to$ comparison, and Closed-World Domain Ratcheting |
| [12-3d-4d-governance-linker.md](12-3d-4d-governance-linker.md) | 3D+4D linker-style typed governance engine (`lab/libagreement.py`) |
| [13-cpp-asm-binary-case-study.md](13-cpp-asm-binary-case-study.md) | Old vs. Modern C++20 Three-Space (`OOP → ASM → Binary`) case study, BND Evaporation Law, Optimization–Linkability Conservation Law, and Cython trap |
| [14-cross-domain-n-to-p-and-language-probe.md](14-cross-domain-n-to-p-and-language-probe.md) | 6-domain longitudinal $N \to P$ empirical study (Assembly, Biology, Astronomy, Physics, Chemistry, Math) + `EN ↔ Latin ↔ Kanji` probe (`PRISM-H13`) |
