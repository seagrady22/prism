# Signal-Prompt Empirical Benchmarks & Templates

## 1. Summary of Measured Results

Evaluated across `82,745` public rows (`SWE-bench Verified`, `SWE-smith`, `WildChat-1M`, `LMArena-140k`) and `32` live hermetic multi-model replay runs (full report: https://github.com/seagrady22/prism/blob/main/docs/open-prompt-and-trajectory-benchmarks.md):

- **Kolmogorov floor penalty:** Over-compressing a coupled 5-file spec (`317t -> 181t`) saved `136` prompt tokens upfront but cost `+472k` extra cache-read tokens (`3,470x` penalty) and dropped pass rate (`178/178 -> 173/178`). Keep 1-file prompts around `50-80` tokens and 5-file coupled specs around `240-330` tokens.
- **Positive boundary phrasing:** Rewriting edge-case constraints in explicit positive semantics (zero `"Never"`) matched `178/178` skeptic-pass accuracy in fewer turns (`11`) and lower cache reads (`1.12M`).
- **De-Esser reply cap:** Adding an explicit reply-length cap cut short-opener verbosity expansion `11x` (`7.93x -> 0.72x`).
- **Nyquist context injection (`8x-30x` sweet spot):** Pre-injecting a proportional per-file Prism skeleton (`1,400-5,000` tokens) cut cache reads `-52.7%` and peak context `-50.2%` on a `34.3k`-token monolith, and `-21.1%` total input on a `42.4k`-token 5-file cluster at `100%` pass parity.
- **6-line State-Packet Reset + Prism map:** Cut Stage-2 cache reads `-19.9%` and peak context `-12.1%` at `100%` recovery parity.

## 2. Copy-Paste 4-Part Prompt Template

```markdown
Anchor: `src/billing/invoice.py` (`compute_tax`, `InvoiceLine`), `tests/test_invoice.py`
Outcome: Fix rounding drift on multi-line discounts. Done when `pytest -q tests/test_invoice.py` passes including a new regression test for 3 discounted lines summing to `$10.00`.
Bounds: Preserve `InvoiceLine` public signature and existing currency precision (`Decimal`, `ROUND_HALF_UP`). Restrict edits to `src/billing/invoice.py` and `tests/test_invoice.py`.
Output: <= 6 lines summarizing root cause, diff, and test output.
```

## 3. Copy-Paste 6-Line State-Packet Reset Template

```markdown
Goal: <one-sentence verifiable outcome>
Verified: <concrete edits landed or facts confirmed from real files/tests>
Files: <comma-separated touched or target paths>
Blocker: <exact failing assertion, error, or unresolved constraint>
Bounds: <non-negotiable invariants & off-limits files>
Next: <single concrete next action>
```

## 4. Try Interactive Prompt-Lint in Browser

- Signal Contract Studio (zero server LLM calls): https://prismhz.dev/#lint
- Source Repository: https://github.com/seagrady22/prism
