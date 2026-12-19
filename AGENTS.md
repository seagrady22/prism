# Prism Agent Contract (Valence 0 — Always Loaded)

- **Zero runtime deps in `prism/`:** Python 3.10+ stdlib only (`tests/test_zero_deps.py`); keep numerical/experimental deps in `lab/`.
- **Acyclic 6-file spine:** keep shared primitives in `skeleton_types`, `_safe_io`, `_numeric`, `bands`, `_lang_common`, `skeleton` with 0 dependency cycles.
- **No undocumented OS memory writes:** prefer documented stdlib/OS APIs; verify cross-platform fixes with mechanical tests under `tests/`.
- **On-demand rules:** `CONTRIBUTING.md` (PR policy), `skills/*/SKILL.md` (tool playbooks), `.agents/rules/no-cla-contributions.md` (external OSS only).
