# Contributing to Prism

Thank you for your interest in **Prism**! We love sharing ideas, running joint token-compression benchmarks, and collaborating with other open-source developers and researchers.

## Contribution Policy: Maintainer-Approved Pull Requests Only

To protect code quality, scientific rigor, and repository focus, Prism follows a **strict PR-approval workflow**:

1. **No direct pushes to `main`.** External contributors must work from a fork and submit changes exclusively through Pull Requests.
2. **Explicit maintainer approval is required before merge.** Every Pull Request must be reviewed and approved by the repository maintainers (`@seagrady22`, enforced via [`.github/CODEOWNERS`](.github/CODEOWNERS)) and pass automated CI tests before it can be merged.
3. **Propose before writing large changes.** Unsolicited large PRs or architectural rewrites may be closed without merge. Before investing time in a new feature, language parser, or algorithm change, please open a **[Proposal Issue](https://github.com/seagrady22/prism/issues/new?template=proposal.yml)** and wait for maintainer sign-off.
4. **Research & OSS Collaborations:** Maintaining a complementary open-source project (e.g., Tree-sitter extractors, repo-mappers, CLI output compressors, agent orchestrators, or spectral/NLP benchmarks)? Open a **[Collaboration Issue](https://github.com/seagrady22/prism/issues/new?template=collaboration.yml)** to discuss integration or joint evaluation.
5. **Skeptic Challenges & Refutations:** Found a hole, false positive, overclaimed metric, or hand-wavy heuristic (as a human or AI agent)? Open a **[Skeptic Challenge Issue](https://github.com/seagrady22/prism/issues/new?template=challenge.yml)** with a pinned commit SHA and reproducer command. Challenges are tracked in [`docs/CLAIMS_AND_CHALLENGES.md`](docs/CLAIMS_AND_CHALLENGES.md) and closed only with a mechanical test, doc/code fix, or reproducible refutation — never by gaming grades.

---

## Pull Request Workflow

1. **Align first:** Open (or comment on) an issue and confirm scope with a maintainer.
2. **Fork & branch:** Fork `seagrady22/prism` and create a focused feature branch off `main`.
3. **Keep core strictly zero-dependency:** Everything in `prism/` depends **only on the Python 3.10+ standard library** (`dependencies = []` in `pyproject.toml`, enforced in CI by [`tests/test_zero_deps.py`](tests/test_zero_deps.py)). Never import third-party packages (including NumPy) in `prism/`; keep numerical/experimental dependencies isolated under `lab/` behind optional extras in `pyproject.toml`.
4. **Respect the Crystal Center vs. Hydrated Peripherals boundary:**
   - Keep shared low-level primitives in the acyclic 6-file spine (`prism/skeleton_types.py`, `prism/_safe_io.py`, `prism/_numeric.py`, `prism/bands.py`, `prism/_lang_common.py`, `prism/skeleton.py`) with **zero dependency cycles**.
   - Place modular analyzer logic in focused leaf submodules (`prism/_defects_*.py`, `prism/_tag_team_*.py`, or standalone scientific lenses) rather than re-growing monolithic orchestrators.
   - New language extractors should reuse `prism/_lang_common.py`, register via `prism/lang_registry.py`, and keep `prism/skeleton.pyi` type stubs synced.
5. **Add or update tests:** Every behavior change must include unit tests under `tests/`.
6. **Verify locally:**
   ```bash
   python3 -m venv .venv && source .venv/bin/activate
   pip install -e ".[dev]"
   pytest -q
   ```
   On Windows, the first line is `py -m venv .venv` and then `.venv\Scripts\activate`.
7. **Open a Pull Request:** Fill out the PR template completely, link the approved issue, and wait for `@seagrady22` review and CI checks to pass.

> **Coming from an upstream OSS PR we opened on your project?** See [`docs/OSS_CONTRIBUTION_WORKFLOW.md`](docs/OSS_CONTRIBUTION_WORKFLOW.md) for our 5-gate verification workflow (AST scan → airgapped SPL microVM repro → mutation test → cross-family Triad review → Santa Gate) and how to report false positives.

---

## Review Standards

When reviewing a Pull Request, maintainers check for:
- **Clarity & scope:** One cohesive change per PR, matching the approved issue.
- **Measured claims:** Any token-reduction or compression claim must be backed by a reproducible local test or benchmark—no unverified hype.
- **Zero-LLM core guarantee:** Pre-LLM compression and spectral utilities must run deterministically on local CPU without hidden network or LLM API calls.
- **Clean docs:** Public API changes update `README.md` or `docs/how-prism-works.md` as needed.

---

## Licensing

By submitting a Pull Request to Prism, you agree that your contributions will be licensed under the repository's [MIT License](LICENSE).
