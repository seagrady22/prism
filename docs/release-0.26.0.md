# Prism 0.26.0

Prism 0.26.0 ships five field-hardened ergonomics and safety upgrades discovered directly during live Voir Dire + Acceptance Criteria audits across 15 open-source PRs (`11/15` hardened, `23+` live-reproducible defects caught) and a 50-contract `.ac` corpus — keeping `dependencies = []` and 100% backwards compatibility.

## Highlights

### 1. Semantic `degenerate_checklist_ac` Detection in `prism.glue.traps` (`prism/glue/cap.py`)
- Detects domains where every `.ac` law varies at most one string-valued input axis (`for case/shape/payload in [...]`) — flat 1D checklists with zero multi-dimensional Cartesian coverage that previously passed `glue.traps` silently with `0` empty-space traps.
- Surfaces `summary["degenerate_checklist_warnings"]` and `summary["degenerate_checklist_domains"]`, emits an `AMBER_AC_QUALITY` trap entry, and adds optional `reject_degenerate_checklists=True` (default `False` for full backwards compatibility) to fail closed on degenerate checklists (`release_ready_for_codegen=False`).

### 2. Multi-Domain Hint in `prism.ac.parse()` (`prism/ac/syntax.py`)
- Calling `prism.ac.parse()` on a multi-domain `.ac` file now raises a clear `ValueError` pointing directly to `prism.ac.parse_domains()`, instead of swallowing the second `domain` header into the previous law and reporting `invalid clause`.

### 3. Cross-Vendor Jury Cap (`max_per_vendor`) & Fingerprint Auto-Inference (`prism/jury.py`)
- Added `infer_model_vendor()` (`anthropic`, `google`, `openai`, `deepseek`, `alibaba`, `meta`, `mistral`, `xai`) and optional `max_per_vendor` / `vendor_map` on `select_orthogonal_jury()` (and `--max-per-vendor` on `prism jury select`). Solves the `v0.25.0` caveat where Gemini element codenames (`neon`, `carbon`, `helium`, `hydrogen`) passed `max_per_family=1` and crowded out cross-vendor Anthropic/OpenAI diversity.
- `extract_juror_fingerprint()` now auto-infers `model_family` and `effort_tier` from `candidate_id` when omitted (explicit overrides remain authoritative).

### 4. Opt-In Closure Branch-Guard Extraction (`prism/skeleton.py`, `prism/skeleton.pyi`)
- Added `include_closures: bool = False` to `extract_branch_guards()` so decorator/wrapper closures (e.g., `_wrapped_step` inside `wrap_optimizer`) can expose their early-return guards prefixed by closure name (`_wrapped_step: if disabled`) without changing default behavior.

### 5. $O(1)$ Passive Spectral Stamper & Single-Band → Full-Spectrum Modulator (`prism/spectrum_mod.py`, `prism stamp`, `prism modulate`, `prism/helix_spl.py`)
- Added pure-stdlib, zero-dependency `prism.spectrum_mod` (`stamp_text`, `extract_ac_skeleton`, `extract_implicit_skeleton`, `build_modulation_prompt`, `audit_modulated_spectrum`, `modulate_from_basis`) plus `prism.helix_spl.compute_spectral_spread()` and optional `spectral_spread` checks inside `reconcile_helix_verdicts()`.
- Collapses multi-agent epistemic calibration from $O(N)$ pre-task surveys into **$O(1)$**: `<1 ms` zero-LLM passive stamping (`Blue / Amber / Violet / Magenta`) + **1 single modulation call** generating the 3 complementary bands + White-Light synthesis — working both with explicit `.ac` files (`prism.ac.parse` + verbatim equations) **and** in zero-`.ac` mode (auto-lifting a Valence-0 `5W1H` stakeholder/boundary skeleton).
- Dogfooded blind across 6 isolated historical parent commits (`rev~1`) from GEX and Prism covering **Bugs, Rabbit Holes, and Features** (`6/6 FULL_SPECTRUM`, `5.2×–16.9×` Prism skeleton compression on multi-file targets, `mean_lens_dFR = 0.262–0.388`).

### 6. Scoped & Non-Silent `materialize_git_snapshot()` Hardening (`prism/helix_spl.py`)
- Caught directly by dogfooding on GEX (`7,698` tracked files silently hitting the old `4,096`-file archive cap): added injection-safe `paths: Sequence[str] | None = None` scoping (`git archive -- <paths>` + `WORKTREE` filtering), bumped `_MAX_ARCHIVE_FILES` to `16384`, and exposed explicit `"truncated": bool` in `extract_tar_bytes_safely()` and `materialize_git_snapshot()`.
