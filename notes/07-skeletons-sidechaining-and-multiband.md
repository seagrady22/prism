# Note 07 — Pre-LLM Token Skeletons, Sidechain Compression & Multiband Limiting

*Date: 2026-12-09 · Code: `prism/skeleton.py`, `prism/bands.py`, `lab/envelope.py` · Tests: `tests/test_skeleton.py`, `lab/tests/test_envelope.py`.*

## 1. The Audio-to-Token Transfer: Reason on the Skeleton, Hydrate Exact Spans

Naive pre-LLM token compression fails for code because lossy prose summaries destroy exact symbol names, types, and syntax. Audio arrangement engines solve the exact same paradox for 48 kHz waveforms by splitting processing into four layers:

1. **Pre-LLM Analysis → Address-Tagged Event Skeleton (`prism/skeleton.py`):** Before an LLM sees a single token, a millisecond local CPU pass parses code (via AST) and docs (via headings) into compact, address-tagged `SkeletonEvent` cards (`event_id`, `file:L1-L2`, typed signature, novelty crest, relative tier, 12-band channel).
2. **Relative Tier Ranking (`assign_relative_tiers`):** Ranks chunks *relatively within the current task* (`high`, `mid`, `low`) instead of hardcoding absolute byte cutoffs—adapting automatically from a 2-file bugfix to a 15-file multi-layer feature.
3. **Deterministic Grid Underneath:** Mechanical walls (seam contracts, hooks, static scans, unit tests) keep the rhythm deterministically so the model never burns context remembering invariant rules.
4. **On-Demand Exact-Span Hydration (`hydrate_spans`):** The LLM reasons across the entire system inside a tiny skeleton (`~5k–15k` tokens), selects the exact 2–3 skeleton IDs to change, and the local harness hydrates **only those exact line ranges** back to 100% lossless raw source.

## 2. Multiband Compression (`multiband_compress_bands`)

Single-band compression (truncating or summarizing everything equally when a prompt hits its budget) crushes vital seam contracts at the same ratio as repetitive boilerplate.

**Multiband compression** assigns independent thresholds, ratios, and ceilings to each of the 12 SE bands:
- **Air / High Band (`CONTRACT`, `TYPES`, `UNIT`):** near-uncompressed (`1.15:1`–`1.5:1`), keeping exact types, routes, and seam specs crisp.
- **Mid Band (`MODEL`, `CONTROLLER`, `VIEW`, `DOMAIN`, `ARCH`):** moderate bus compression (`3:1`–`4:1`), holding high-tier symbols full and compressing untouched sibling definitions to 1-line AST stubs.
- **Sub / Low Band (`PROCESS`, `DEVOPS`, `INTERACTION`, `INTEGRATION`):** hard limiter (`8:1`–`12:1`), preventing giant documentation monoliths from drowning the mix.

## 3. Sidechain Compression / Ducking (`sidechain_compress_signal`, `sidechain_duck_bands`)

Where **enveloping (`Env(A) ⊙ B`)** constructively sculpts Bin B using Bin A's contour, **sidechain compression (`Duck(B | Key = A)`)** carves protective space the instant a high-priority transient hits:
- **Key transient ("the Kick"):** a failing test, seam drift alert, or explicit human course-correction.
- **Instant Attack:** competing background bins (`pads` = broad docs, prior turns, unrelated modules) automatically duck down to `stub` / `addr` resolution (`<= 0.15` gain), leaving the critical trace and exact touched symbol punching clean at `0 dB` (`1.0`).
- **Smooth Release:** once the transient resolves (the test goes green), the broader architecture skeleton swells smoothly back in without having permanently muted it.
