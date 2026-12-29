# Prism 0.25.0

Prism 0.25.0 ships the Wave-4 consensus **AST `# guards: L...` fallback digest**, canonical order-invariant Helix shot angles, and **Prism Voir Dire** (`prism/jury.py`, `prism jury`) — spectral agent fingerprinting and high-effort cross-family with-the-grain orthogonal jury matching, verified across **57 live multi-model runs** and published as 5 Tier B PyPI wheels with `dependencies = []`.

## Highlights

### 1. AST `# guards: L...` Early-Return / Fallback Line Digest (`prism/skeleton.py`, `prism/mcp_server.py`)
- Extracts compact AST branch-guard digests (`extract_branch_guards`: nested `if`/`elif`/`else:` early returns, `raise`, and `except` handlers) and surfaces them automatically on dispatch/fallback/guard/error `prism_packet` tasks (or explicitly via `branch_guards=True`).
- Preserves `< 1,000`-token 7-tool MCP wire schemas (`3,898 B` = `974.5` est. tok compact wire JSON; `985.5` est. tok in `tools/list` check) and **100% byte-for-byte native == pure-Python SHA-256 parity** across all 336 `prism/*.py` files tested.
- **Wave-5 live multi-model benchmark (zero-omission audit on `cli.py`, 3 models):**
  - Jumped `cli.py` internal line accuracy **`5.8×` (`10.3% → 59.4%`)**.
  - Hit **`32/33` (`97.0%`, `0.03L` mean error)** on guard-anchored lines vs. `11/37` (`29.7%`, `1.84L`) unannotated.
  - Gemini Helium hit **`7/7` (`0.00L`)** and jumped `8 → 9/10` excitement (matching Carbon at `9/10`); Claude cut input tokens `-21.1%` and cache reads `-59.5%`.

### 2. Prism Voir Dire — Spectral Agent Fingerprints & With-the-Grain Juries (`prism/jury.py`, `prism jury`)
- **Behavioral micro-probes & competence gate:** Zero-dependency probes (`VOIR_DIRE_PROBE_A`, `VOIR_DIRE_PROBE_B`) measure both objective competence (`Q1` bug gate) and stylistic/cognitive priors (`Q2–Q4` + 11-pole non-`ENT` semantic spectrum `spectrum_11_vec` fused 50/50 by residual norm — dropping `ENT`, which absorbed `97.5%–99.5%` of short-prose L2 norm, and avoiding CLR, which was empirically refuted at `Mantel rho = -0.0749`).
- **Orthogonal jury selection & with-the-grain spin assignment:** Exact + multi-start Modified Gram-Schmidt/Fedorov $\max \det(G_S)$ selection with `min_effort` and `max_per_family` floors, O(2) Procrustes-invariant `assign_with_the_grain_seats`, and honest Monte Carlo Mantel + Procrustes permutation nulls (correcting the `+24–25°` optimistic bias of hardcoded `90°` at $N=12$).
- **Empirical blind code-audit A/B (`57` live runs across Phases 2 & 3, 21 mechanically verified defects):**
  - **Dropping forced Helix spin (`Arm 3`) was falsified:** highest precision (`0.917`), but recall collapsed to **`11/21` (`52.4%`)**, Jaccard redundancy spiked to `0.718`, and lead shot angles collapsed identically to `351.0° × 4`.
  - **High-effort 4-family with-the-grain spin (`Arm 2-High`, `min_effort="high"`, `max_per_family=1`) swept every arm:** **`21/21` (`100.0%`)** verified defects, **`0.933` F1**, lowest overlap (**`0.473` Jaccard**), outperforming `4× claude-sonnet-5-5-high + Spin` (`17/21 = 81.0%`, `0.810` F1) by `+19.0pp` recall / `+0.123` F1.

### 3. Canonical Shot-Angle Invariance & Cross-Platform CI (`prism/helix.py`)
- `measure_model_shot_angle` now sorts `cited_paths` canonically before `ambisonic_bformat_encode`, preventing list-order dipole sign flips (`Y → -Y`, e.g., `49.34°` vs. `310.66°`).
- Fixed Python 3.11 `MappingProxyType` dataclass default on `JurySelectionReport`, `tests/test_python_dash_m.py` under `python -P`, and Windows-safe `write_bytes` test fixtures (`14/14` CI jobs green + `5/5` Tier B PyPI wheels live).

## Known Scope & Honest Experimental Caveats
- **Prism Voir Dire (`prism/jury.py`) is experimental** and validated on a single 3-file unseen audit corpus (`21` defects) so far:
  - Recalibrated `VOIR_DIRE_PROBE_A` (`sync_tags`) leaned `6/6 STATE_INVARIANT` on Q3 in Phase 3 (`det = 0.2319 < 0.25`, triggering the built-in diversity warning honestly).
  - On `VOIR_DIRE_PROBE_B`, `max_per_family=1` selected `4/4` Gemini models because element codenames (`neon`, `carbon`, `helium`, `hydrogen`) are treated as separate families.
  - Full `n=6` high-effort cross-probe persistence (`Mantel rho = +0.350, p = 0.151`) has strong single-model leverage from Carbon-high (`rho = +0.879, p = 0.0075` LOO without Carbon).
- Always keep forced Helix spin active; use Voir Dire to select diverse high-effort models and match spin seats *with* their natural grain, never as a substitute for forced orthogonal prompts.
