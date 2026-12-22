# Double Helix: Local Datasets, Security Gate & Cross-Strand Reconciliation

## 1. Why Pull Datasets Locally?

1. **Speed:** Repeated git-tree rotations and 2-model audits read local JSON/AC caches in milliseconds instead of waiting on network APIs.
2. **Determinism:** Every dataset is pinned by SHA-256 in `.prism_hub/datasets/manifest.json` and checked via `prism helix dataset verify .`.
3. **Airgapped SPL Compatibility:** Sealed SPL microVMs run with `-nic none`; only locally cached datasets can be mounted read-only at `/workspace/repo`.
4. **Prism-MCP Hygiene:** `prism/security_gate.py` intentionally denies raw `.csv`, `.tsv`, `.parquet`, `.pdf`, `.xlsx`, `.sqlite*`, and `.env*`. `prism helix dataset index|pull` emits `.json` manifests and summaries (`index.json`, `*.observations.json`, `*.summary.json`) so both peer models can read dataset metadata and observation records safely through `prism-mcp`.

## 2. Pull Security Constraints (Fail-Closed)

- **Opt-in network only:** `prism double-helix` never touches the network unless `--pull-datasets` is explicitly passed (or `prism helix dataset pull` is invoked directly).
- **HTTPS + Public-IP Enforcement:** `pull` rejects non-`https://` URLs, embedded credentials, `localhost`/`.local`, private/loopback/link-local/reserved IPs (including across HTTP redirects), and responses exceeding `--max-bytes`.
- **Atomic writes & SHA-256 verification:** Downloads stream to a sibling temporary file, compute SHA-256, and publish via `os.replace`.
- **Read-only local cache:** Datasets stay inside gitignored `.prism_hub/datasets/` (no upstream writes, forks, or submissions).

## 3. Built-In Dataset Presets

| Preset | Kind | Source | Output in `.prism_hub/datasets/` |
|---|---|---|---|
| `prism-ac-laws` | Offline local | Repo `*.ac` files | `prism-ac-laws.observations.json` |
| `prism-h16-acceptance` | Offline local | `notes/16-acceptance.json` | `prism-h16-acceptance.json` |
| `prism-local-studies` | Offline local | `.prism_hub/studies/manifest.json` | `prism-local-studies.summary.json` |
| `codata-2022` | Opt-in HTTPS | NIST CODATA 2022 ASCII constants | `codata_2022.txt` + `.summary.json` |
| `pubchem-famous` | Opt-in HTTPS | PubChem 5 reference compounds JSON | `pubchem_famous.json` + `.summary.json` |
| `lean-prime-infinite` | Opt-in HTTPS | Mathlib4 `Nat.Prime.Infinite` | `lean_prime_infinite.lean` + `.summary.json` |

## 4. Cross-Strand Reconciliation Checklist

After both additional models return their compact `<=10`-line verdicts:

1. **Agreement on Motion:** Do Strand A and Strand B agree on `motion` (`CODE_BURN_DOWN` vs `AC_EXPANDING` vs `AC_GOALPOST_SHIFT` vs `CO_EVOLVING`)?
2. **Goalpost Integrity:** If either model reports `DRIFT`, inspect the exact removed/changed law via `prism ac observations` and `prism ac learn` before accepting the commit.
3. **Prompt-to-Diff Alignment:** Any file in `prompt_audit.vocoder_audit.prompt_blind_spots` was modified in git without appearing in the prompt — either tighten the prompt contract (`signal-prompt`) or revert out-of-scope edits.
4. **Dataset Grounding:** Verify every counterexample or `next_distinguishing_case` cites a SHA-256-verified local dataset entry or `.ac` law name, never an unverified memory claim.
5. **SPL Ledger Receipt:** Confirm `spl.status == "PASS"` and `spl.ledger_ok == True` before merging or advancing the helix.

## 5. Staggered 4-Agent Spacetime Cell & Mechanical Reconciler (`--stagger 1`)

With `--stagger 1` (or `prism staggered-helix`), Double Helix spans two snapshots (`t-1` and `t`) across 4 dedicated SPL microVMs:
- **Before (`t-1`, hindsight-blind):** `A0` (Model 1, `0°`, `+X`) and `B0` (Model 2, `90°`, `+Y`) inspect ONLY `snapshots/before_<sha>` and never see commit `t`'s diff, SHA, or AC.
- **After (`t`):** `A1` (Model 1, `180°`, `-X`) and `B1` (Model 2, `270°`, `-Y`) verify `snapshots/after_<sha>` with full orbit context.
- **2×2 Cross-Release AC Matrix & Contrasts:** scores `before_on_before`, `before_on_after`, `after_on_before`, and `after_on_after` using AC 0.20 `verified` vs `predicted` support, alongside `temporal_delta`, `strand_delta`, `helical_twist`, angular precession `theta(t) - theta(t-1)`, and sliding-window reuse keys (`A1/B1` rolling forward as next step's `A0/B0`).
- **Mechanical Verdict Reconciler (`reconcile_helix_verdicts`):** compares all 4 slot verdicts (`UNANIMOUS_HOLDS`, `STRAND_DIVERGENCE`, `TEMPORAL_REGRESSION`, `GOALPOST_DRIFT_DETECTED`), emits differential `±1°` trim if observed shot angles collapse below `60%` of expected spacing, and produces a `<=55`-token 3-option `signal-prompt` escalation card (`Approve / Reject / Refine`) on divergence or drift.
