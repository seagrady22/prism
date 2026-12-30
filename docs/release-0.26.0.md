# Prism 0.26.0

Prism 0.26.0 ships eight field-hardened ergonomics, extraction, and reasoning upgrades discovered directly during live Voir Dire, Acceptance Criteria, geospatial/polyglot, and Lost-Wax Reasoning audits across 15+ open-source PRs and 30 historical OSS commit climbs (including a strictly held-out 15-commit zero-overfit benchmark across `click`, `packaging`, and `jinja`) — keeping `dependencies = []` and 100% backwards compatibility.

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

### 5. $O(1)$ Lost-Wax Reasoning (`prism reason` / `prism lwr`, `prism stamp`, `prism/spectrum_mod.py`, `prism/helix_spl.py`)
- Added pure-stdlib, zero-dependency `prism.spectrum_mod` (`stamp_text`, `extract_ac_skeleton`, `extract_implicit_skeleton`, `build_modulation_prompt`, `audit_modulated_spectrum`, `modulate_from_basis`) plus `prism.helix_spl.compute_spectral_spread()` and optional `spectral_spread` checks inside `reconcile_helix_verdicts()`.
- Implements **Lost-Wax Reasoning (LWR)** (`prism reason` / `prism lwr`, alias `prism modulate`): let the data center inflate once, catch and stamp it locally in `<1 ms` (`Blue / Amber / Violet / Magenta`), freeze the inverse mold (from explicit `.ac` laws via `prism.ac.parse` or auto-lifted zero-`.ac` Valence-0 `5W1H` axes), and pour strictly into the 3 missing bands + White-Light synthesis in **1 single $O(1)$ call**.
- Dogfooded blind across 6 isolated historical parent commits (`rev~1`) from GEX and Prism covering **Bugs, Rabbit Holes, and Features** (`6/6 FULL_SPECTRUM`, `5.2×–16.9×` Prism skeleton compression on multi-file targets, `mean_lens_dFR = 0.262–0.388`).

### 6. Scoped & Non-Silent `materialize_git_snapshot()` Hardening (`prism/helix_spl.py`)
- Caught directly by dogfooding on GEX (`7,698` tracked files silently hitting the old `4,096`-file archive cap): added injection-safe `paths: Sequence[str] | None = None` scoping (`git archive -- <paths>` + `WORKTREE` filtering), bumped `_MAX_ARCHIVE_FILES` to `16384`, and exposed explicit `"truncated": bool` in `extract_tar_bytes_safely()` and `materialize_git_snapshot()`.

### 7. Pure-AST Membrane Detector, Valence-0 Scope Router & Executable Boundary Probes (`prism/membrane.py`, `prism/spectrum_mod.py`)
- Promoted the zero-overfit, pure-stdlib `<1 ms` AST **Membrane Detector** into `prism.membrane` (`extract_membrane()`, `extract_membrane_from_repo()`, `recommend_scope()`) — mapping any Python codebase into the Membrane Triple without LLM calls or repo-specific hints:
  - **Exterior (`E_M`):** inheritance ancestors calling overridden leaves + compact shared modules ranked strictly by intra-repo import/reference fan-in.
  - **Boundary (`∂M`):** public & `@abstractmethod` ABI contracts that subtrees plug into and must not silently rename or break.
  - **Interior (`I_M`):** concrete leaf spans where silent non-raising edge-case defects hide.
- Added deterministic **Valence-0 Scope Routing** (`--scope auto|surgical|wide`) to `prism reason` / `prism lwr`: fail-closed `surgical` (narrow single-seam fix freezing `∂M` and error formats) vs. `wide` (cross-membrane architectural sweep for deprecations, migrations, and shared-registry refactors), plus `--membrane`, `--repo <path>`, and `--probes` for 2–3 executable `boundary_probes` targeting `I_M` & `∂M`.
- Sealed `invoke_cold_prompt()` hermetically (`--tools ""` on `claude`, `-c web_search="disabled"` on `codex`) and verified zero-overfit generalization on 15 strictly held-out historical commits across 3 unseen `src/`-layout repos (`pallets/click`, `pypa/packaging`, `pallets/jinja` — 67,308 tests): `15/15` clean apply, `15/15 FULL_SPECTRUM` (`mean d_FR = 0.36`), `0` regressions, lifting 1-shot zero-debug solve rate from `8/15` → `9/15` while surfacing 2 live upstream `HEAD` defects.

### 8. Geospatial, Wikitext & Cross-Library Cycle Extraction Fixes (`prism/eidophone.py`, `prism/lang_tier*.py`)
- Fixed minified GeoJSON extraction, multiline GPX parsing, OGC `.gml` extension collision, `.geojsonl` truncation cliffs, WKT coordinate bloat, and wikitext bullet parsing (`tests/test_geospatial_and_v026_fixes.py`).
- Hardened `prism/eidophone.py` cross-library dependency cycle resolution.
