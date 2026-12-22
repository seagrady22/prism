# Prism X-Ray Triage & CI Recipes

## 1. 4-Step Audit Triage Discipline

X-Ray findings are fast, deterministic leads generated without LLM calls. Follow this verification sequence before opening PRs or bug reports:

1. **Run the scan:** `prism xray . --llm --json > xray.json` (or `prism phase-delta src/ --top 25`).
2. **Prioritize structurally:**
   - **Critical / High scars** first (unsafe `eval`/`exec`, broken PII regex escapes, unguarded paths).
   - **Dependency cycles** next — start from Prism's suggested weakest cut edge to break circular imports cleanly.
   - **Untested high-degree hubs** (`--min-degree`) — modules imported everywhere with zero nearby test coverage give the highest ROI for new tests.
   - **Phase-Delta outliers** (`phase-delta --min-delta 55`) — check functions whose names promise read-only / validation behavior while mutating state or shelling out.
3. **Hydrate & verify verbatim:** Read the exact cited `file:line` span (`prism_hydrate` or ranged read) and inspect callers/tests to confirm whether the behavior is intentional or a real bug.
4. **Gate in CI:** Once clean, enforce regressions deterministically with zero external dependencies:
   - `prism xray . --fail-on-critical`
   - `prism phase-delta src/ --fail-on-lie`

## 2. GitHub Actions Zero-Dep CI Gate Example

```yaml
name: Prism X-Ray Gate
on: [pull_request]
jobs:
  xray:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install "prism-tokens @ git+https://github.com/seagrady22/prism.git"
      - run: prism xray . --fail-on-critical
```

## 3. Links

- Interactive Repo X-Ray Explorer (runs in browser): https://prismhz.dev/#xray
- 21-Repo Empirical Audit Report: https://github.com/seagrady22/prism/blob/main/docs/LLM_TRIAD_AUDIT.md
- Source Repository: https://github.com/seagrady22/prism
