# Prism 21z2 (0.21.0b11)

**Multi-Domain AC Parsing (`ac.parse_domains`), Single-Call Memory Inference, Adversarial Predicate Boundary Probing (`glue.probe_boundaries`), and Automated AC → Guard / `pytest` / `RED_CALL_ADMIN` Banner & Requirements Scaffolding (`glue.scaffold`).**

> **Release status:** `v0.21.0b11` (`Prism 21z2`) is a local release candidate building directly on `v0.21.0b10` (`Prism 21z`). It closes the three practical Glue friction bugs found across 33 live cross-domain ticks and adds the zero-dependency adapter-boundary prober and AC-to-code/test/banner scaffolder. Stable `v0.21.0` remains held until Windows qualification is completed.

## What changed from `0.21.0b10` (`21z`)

### 1. Glue & AC Ergonomic Fixes
1. **Multi-domain `.ac` files (`prism.ac.parse_domains`)**: Splits multi-domain `.ac` documents cleanly into `{domain_name: domain_source}` with line-numbered errors on duplicate domains or invalid headers. `prism.glue.traps()` now accepts raw multi-domain `.ac` strings or dicts whose values contain multiple domains, and accepts `"reason"` as an alias for `"why"` in `escalation_outputs`.
2. **Exact schema error diagnostics (`prism/glue/planner.py`)**: `_fields()` now preserves the `"expected exactly ..."` prefix while naming exact `(missing: ...; unexpected: ...)` keys.
3. **Single-call `prism.glue.memory()`**: Observation rows may omit `"scope"` and `"source"` (defaulting to the request's scope and authority), eliminating the 2-call scope bootstrap dance while still rejecting mismatched explicit scopes.

### 2. New Zero-Dependency Surfaces
1. **Adversarial Predicate Boundary Prober (`prism.glue.probe_boundaries` & `BOUNDARY_VECTORS`)**: Fires standard boundary vectors (`NaN`, `±Inf`, `bool`-as-`int`, CRLF/NUL/Unicode superscript `"²"`/zero-width strings, negative `Decimal`s, `None`) at Python predicate adapters and checks end-to-end `.ac` alignment, catching `nan_accepted`, `boundary_crash`, `non_boolean_return`, `nondeterministic_predicate`, `bool_as_int_accepted`, `control_chars_accepted`, and `ac_divergence`.
2. **Automated AC → Guard / `pytest` / `RED_CALL_ADMIN` Banner & Requirements Scaffolder (`prism.glue.scaffold`)**: Compiles any `.ac` + `traps()` request into three zero-dependency artifacts:
   - `<module>.py`: `evaluate_or_halt()`, `CallAdminHalt`, live `traceback.extract_stack()`, Mermaid call-stack graph, and `render_red_banner_html()` with clickable `tel:` admin link and collapsible state dump.
   - `test_<module>.py`: executable `pytest` suite covering every verified AC truth-table row, every `RED_CALL_ADMIN` contradiction guard, every `AMBER_HUMAN_WORKFLOW` operational escalation, and `@pytest.mark.xfail(strict=True)` for every `unsettled_ac_stub`.
   - `<module>_requirements.md`: AC → Requirements table + Mermaid `flowchart TD` lighting up every jump branch and exit condition.

## Surfaces
- **Python:** `prism.ac.parse_domains`, `prism.glue.BOUNDARY_VECTORS`, `prism.glue.probe_boundaries`, `prism.glue.scaffold`.
- **CLI:** `prism glue scaffold request.json [--out-dir DIR --admin-name NAME --admin-phone PHONE --module-name MOD]`.
- **SPL Guest Toolbox:** `SPLGuestToolbox.execute("prism_glue", {"action": "scaffold", "request": ...})`.
- **Zero runtime dependencies:** Core `prism/` remains pure Python stdlib (`>=3.10`) with zero import cycles.
