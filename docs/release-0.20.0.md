# Prism 0.20.0 — Exact-Rational `.AC` Discovery, Retrograde Double Helix + SPL & Space Without Things

Prism `0.20.0` unites **exact-rational symbolic discovery (`prism.ac`)**, **4-agent `90°`-offset Retrograde Double Helix + SPL (`prism.helix*`, `prism.spl_agent`)**, **zero-FP boundary AST defect checks (`prism.defects.scan_boundary_defects`)**, and the live **Space Without Things Observatory** on [prismhz.dev](https://prismhz.dev) — all in pure Python 3.10+ stdlib with zero runtime dependencies.

## Highlights

### 1. Prism `.AC` 0.20 — Exact-Rational Symbolic Discovery & 6-Class Conservation Laws
- **9 exact symbolic engines over `Fraction` (zero float drift):** `polynomial`, `guarded`, `rational`, `mod_affine`, `div_affine`, `2- & 3-piece continuous piecewise` (Moreau proximal clamp + soft-thresholding deadzone), `minmax`, `predicate` (`bool_and`/`bool_or`, affine hyperplanes, tolerance cones, intervals), and `dispatch`, plus shifted `quotient`/`remainder`.
- **6 minimal-basis cross-output conservation classes** (`prism.ac.output_invariants`) with basis-invariant cross-commit diffing (`prism ac diff` / `missing_invariants`):
  - Affine ($\mathbb{Q}$), Product ($\mathbb{Q}^\times$ via exact integer Hermite Normal Form over $\mathbb{Z}^{\text{vars}+\text{primes}} \oplus \mathbb{Z}/2\mathbb{Z}$ + unit-safe closure), Quadratic ($\mathbb{Q}^2$), Euclidean ($mq+r$), Discrete Lattice ($\mathbb{Z}$), and Boolean Partition ($\mathbb{B}$).
- **Empty-space active probing (`prism ac probe` / `prism ac audit`):** Separates `VERIFIED` observations from `PREDICTED` empty space and `unknown` holes — automatically synthesizing poles, sign inversions, unseen continuous knees, oblique `minmax` ridges, tolerance walls, and nullspace `RANK+` ghost-killers.
- **Hardened core contracts:** Fail-closed always-present `required` field guards in `behavior.execute()`, symmetric non-finite (`NaN`/`Infinity`/`1e999`) rejection and 1024-bit round-trip parity in `behavior.decode()`/`number()`, iterator-safe `continuation.extend()`, and manifest-verified `prism ac diff`.
- **63-file scientific `.ac` corpus** (`lab/cartography/laws/`): `280` laws, `5,791` verified exact-rational records, `222` minimal-basis conservation laws across physics (CODATA 2022 SI, Planck units, Special Relativity, Electromagnetism, Kepler Conics, Wave Acoustics), chemistry (PubChem Nitrogen Rule, Electrochemistry), Robotics Kinematics & Projective Möbius $S^1$, Game Theory (Nash & Shapley), Queueing/Raft Consensus, Quantitative Finance, and Cryptography/Coding Theory.

### 2. Self-Healing & Retrograde Fixed-Point Double Helix + SPL
- **4 distinct cross-family agents at `90°` offsets (`0°, 90°, 180°, 270°`):** Never places the same vendor family across `180°`.
- **Retrograde causal cones (`prism recursive-helix`):** Blind `A`/`B` (`0°`/`180°`) synthesis → bounded `HELIX-AB-PIPE-V1` disagreement packet (`A ∩ B` vs `A △ B`) → `.git`-free `t-1` causal cone for `90°`/`270°` skeptics → Lyapunov monotonic energy barrier guarded by 6-class `.ac` conservation invariance.
- **Self-healing `90°` corridors (`prism/helix_self_heal.py`):** Agents glide freely inside quadrant corridors without wrap-around crowding or coverage loss.
- **In-VM SPL agent harness (`prism/spl_agent.py`):** Zero-dependency guest toolbox over a virtio-serial secret proxy where real API keys never enter guest memory.
- **5 MIT-licensed Agent Skills (`skills/`):** `prism`, `prism-xray`, `signal-prompt`, `helix`, and `double-helix` with deterministic build-time ZIP bundles.

### 3. Zero-FP Boundary AST Defect Scanner (`prism.defects.scan_boundary_defects`)
- Adds 3 mechanically exact, zero-false-positive Python AST rules (`nan_equality_or_order_comparison`, `bool_ordered_comparison`, `inverted_numeric_clamp_or_range`) and 2 new `DEFENSIVE_RECIPES` (`finite_numeric_and_sentinel_boundaries`, `atomic_state_and_guard_ordering`), wired directly into `prism.helix_recursive` energy evaluation.

### 4. `prismhz.dev` Interactive Observatory & Space-Without-Things Isomorphism Map
- New live **`.AC Observatory` (`ac.html`)** with 7 interactive tabs (NIST CODATA 2022 SI, PubChem Nitrogen Rule, Platonic→Hyperbolic Poles, Planck Hyperplanes + `RANK+` Ghosts, MinMax Ridges & $\mathbb{Q}$ vs $\mathbb{Z}$-Lattice, $S^1$/$H^1$ Quadratic Manifolds + 6-Class Taxonomy, and **Periodic Table of Space Without Things**).
- New **Lab 04 (`#isomers`)** on `prismhz.dev/` auto-computing `52` cross-domain blind-slot isomorphism clusters connecting `50` independent scientific domains (`288` isomorphic rules) alongside **Helix Lab (`helix.html`)** and 4 Grade-A `90°`-offset open participation prompts.

## Try It

```bash
prism ac audit lab/cartography/laws/robotics_kinematics_projective.ac
prism ac diff lab/cartography/laws/wave_acoustics_and_standing.ac lab/cartography/laws/game_theory_nash_shapley.ac
prism double-helix recurse --root .
```
