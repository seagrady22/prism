# Prism 0.21.0a1

This alpha adds standalone code generation in six languages, tightens evidence checks for exact-rational acceptance criteria and expands the Python boundary scanner to 17 rules. The Python core still uses only the standard library on Python 3.10 and later. Running generated code requires the corresponding language toolchain.

## Highlights

### 1. Exact-Rational `.AC` Evidence, Discovery & 6-Language Code Synthesis
- **Stricter evidence & CLI boundaries (`prism.ac.cli`, `prism.ac.evidence`):** `prism ac run` and `prism ac learn --evidence` now fail closed on non-finite JSON constants (`NaN`, `Infinity`, `-Infinity`) in addition to duplicate JSON keys, and `ac.assess()` rejects `float` inputs inside any `collections.abc.Mapping` (including read-only mappings).
- **Two-source reversed-reading walkthrough (`docs/acceptance-criteria.md#when-two-sources-always-agreed`):** Adds a deterministic `dual_sensor.ac` example showing how incompatible policies fit an identical agreement history, why keeping source identity matters, how a single reversed reading distinguishes them, and how `ac.assess` / `prism ac run --explain` / `--verified-only` separate proposed questions from verified criteria without claiming automated policy discovery.
- **Extended scientific moduli (`prism.ac.compiler`):** Recognizes standard constant moduli `(30, 32, 36, 48, 60, 64, 90, 100, 120, 128, 180, 256, 360, 1000)` behind a fail-closed multi-period span gate (`span >= m`, at least three quotient buckets, and neighbor uniqueness so `m - 1` and `m + 1` do not also match all rows).
- **Product conservation expansion (`prism.ac.evidence`):** Discovers square-power (`a^2 = b`) and 4-term cross-ratio (`a * b = c * d`) product invariants with pure-polynomial zero-division deduplication.
- **Standalone 6-language code synthesis (`prism ac codegen <file.ac> --lang <lang> [--with-tests]`):** Synthesizes exact-rational, pole-guarded modules with runtime conservation verification across Python (`Fraction`), Julia (`Rational{BigInt}`), JavaScript (`BigInt Q`), ISO C11 (`-Wall -Wextra -Werror`), pure ISO Fortran 2008 (`-std=f2008 -Wall -Werror`), and `#![forbid(unsafe_code)]` Rust 2021 (`-D warnings`), including stratified witness, empty-space pole/knee, and conservation-mutation self-test harnesses and numeric/boolean decision-tree parity.

### 2. 17 Python boundary checks (`prism.defects.scan_boundary_defects`)
These findings need review. For instance, `ready > False` can be an intentional ordering of booleans. Check the types and intended behavior before changing code.

- Expands from 3 to **17 deterministic Python AST rules** covering numeric/sentinel boundaries (`nan_equality_or_order_comparison`, `bool_ordered_comparison`, `inverted_numeric_clamp_or_range`, `literal_division_by_zero`, `irreflexive_self_comparison`), Boolean/type partitions (`shadowed_bool_after_int`, `unreachable_duplicate_if_branch`, `identical_ternary_branches`, `duplicate_boolop_operand`), map/identity invariants (`duplicate_dict_literal_key`, `is_literal_comparison`), and exception/contract conservation (`shadowed_except_handler` including custom subclasses and duplicate tuple elements, `assert_always_true_tuple`, `return_or_break_in_finally` per PEP 765, `unraised_exception_instantiation`, `self_swallowed_raise_in_try`, `non_none_return_in_init`).

### 3. Security, Snapshot & CLI Hardening
- **`prism spl` remains the shipped CLI command** (`prism spl refactor`, etc.) for sealed test-first checks; separate research whitepapers remain outside this package.
- **Archive & git-ref safety:** Guards against negative tar `member.size` reads, Windows-drive and NUL-byte TarSlip paths, `materialize_git_snapshot(..., overwrite=True)` self-wipe when `dest_dir` matches or encloses `repo_dir`, nested worktree self-copy, explicit `revs=[...]` clobbering, and git-ref option injection.
- **Documentation & privacy cleanup:** Fixes the `scan_python_defects()` Python API snippet and past-tense retirement wording in `docs/OSS_CONTRIBUTION_WORKFLOW.md`, removes a pre-existing local filesystem path from `docs/cpp-and-benchmarks.md`, and enforces an explicit `MANIFEST.in` keeping research fixtures outside the source archive.

## Known Scope & Limits
- A passing `.ac` check covers only declared examples (`where` filters training examples, not runtime inputs); treat predictions outside verified inputs independently.
- Windows testing, including long paths, is deferred for this alpha. The Windows matrix remains open for the stable release.
