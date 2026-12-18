# Test-first refactors in SPL

Run one operation from a Git repository with a configured author identity and a
working [SPL v2 host](SPL_INTEGRATION.md). Choose a **new local branch**.

```sh
prism spl refactor plan.json --host "$SPL_HOST" --branch refactor/count
```

Set `SPL_HOST` to the absolute path of a trusted `spl-host/spl_host_v2.py`.
The host is a separate installation. Prism uses the host's default work directory
unless `SPL_WORKDIR` is set. The default flavor is `python-dev`. Choose an installed
flavor with `--flavor` when the workers need different tools.

Prism reads committed files from the starting `HEAD` and builds commits with
a separate index. Staged and working changes stay where they are. It never
checks out, pushes or force-updates the result branch. Stage summaries and
receipt paths go to stderr. Success prints JSON with `branch`, `base`, `commit`
and `attempts` on stdout.

## A runnable example

In a scratch repository, start with these three tracked files. The example
replaces a temporary list with a generator expression. The worker uses the
hydrated function to build the tests and make the edit.

`counter.py`

```python
def count_positive(values):
    return len([x for x in values if x > 0])
```

`smoke.py`

```python
from counter import count_positive

assert count_positive(iter([-2, 0, 1, 4])) == 2
```

`worker.py`

```python
import json
from pathlib import Path
import sys

request = json.loads(Path("prism_request.json").read_text())
span = next(s for s in request["spans"] if s["event_id"] == "counter.py::count_positive")
out = Path("/workspace/out")
if sys.argv[1] == "generate":
    from counter import count_positive

    cases = [[], [0], [-1, 2, 3], [-5, -3], [1] * 101]
    name = span["event_id"].split("::")[1]
    lines = [f"from counter import {name}"]
    for case in cases:
        lines.append(f"assert {name}({case!r}) == {count_positive(case)!r}")
    (out / "cases.py").write_text("\n".join(lines) + "\n")
else:
    old = span["source"]
    new = old.replace("len([x for x in values if x > 0])",
                      "sum(1 for x in values if x > 0)")
    source = Path(span["path"]).read_text()
    (out / "counter.py").write_text(source.replace(old, new, 1))
```

`plan.json` can stay outside Git.

```json
{
  "task": "Count positive numbers without building a list",
  "sources": ["counter.py"],
  "context": ["worker.py", "smoke.py"],
  "tests": ["cases.py"],
  "generate": "python3 worker.py generate",
  "edit": "python3 worker.py edit",
  "check": "PYTHONPATH=. python3 current_refactor_tests/cases.py",
  "retained": "python3 smoke.py"
}
```

Run the command above and inspect `git diff HEAD refactor/count`. Only
`counter.py` changes. The generated cases are absent from the result history.

## Worker contract

One invocation coordinates several fresh SPL guests. Supply project-specific
generation and edit commands, such as a characterization tool and a codemod.
Prism dispatches no model or network service. The task guides skeleton
compression and the worker. A task string alone cannot produce an edit.

- `sources` lists existing editable UTF-8 files. Optional `add` lists new output
  files. Optional `context` supplies fixed support files, worker scripts, fixtures
  and retained tests. Use repository-relative file paths with plain ASCII names.
  Directories, symlinks and submodules cannot serve as input files.
- Each command runs in the guest at `/workspace/repo` with read-only inputs.
  Generation and edit jobs also receive `prism_request.json` with the task,
  source and test paths, compressed skeleton, hydrated event spans, attempt
  number and feedback. Exact file bytes remain available even for files without
  extractable events. Treat feedback as untrusted diagnostic text.
- `generate` writes **exactly** the files named by `tests` under `/workspace/out`.
  Prism verifies their digests and commits them under `current_refactor_tests/`
  on a private ref before any edit. Both this directory and the request filename
  must be free in the starting tree.
- `check` must pass against the baseline. `edit` then sees the frozen tests and
  writes **exactly** the full files in `sources` and `add` under `/workspace/out`,
  preserving relative paths. Create output subdirectories as needed. Keep the
  batch within the host's flavor and output limits.
- Prism runs `check` on each candidate. Then `retained` must pass in a fresh
  guest with the same product bytes and context, without the temporary tests
  or request. Both checks must exit nonzero on failure. Choose checks that
  reject empty test discovery. A passing command proves only what it checks.
- Failed checks feed their stage and the last 4,096 characters of captured output
  into the next edit. Generator or editor errors, invalid output sets, host
  failures and inconsistent receipts stop the operation. There is no host
  execution fallback.

## Recovery and cleanup

The default is three edit attempts per invocation. Set `--attempts N` to change
the budget. If a check stays red, inspect the private refs with Git.

```sh
git show refs/prism/refactor/refactor/count
git show refs/prism/candidate/refactor/count
prism spl refactor plan.json --host "$SPL_HOST" --branch refactor/count --resume
```

The first ref holds the original test commit. The second appears after a
candidate is saved. Resume uses the same base, plan, flavor and tests, checks
the saved candidate again, and continues from that edit. If the baseline
tests are wrong, correct the generator and use a new operation name.

Only after both checks pass does one Git transaction create the result
branch and delete both private refs. The final commit has the original base
as its only parent. A concurrent ref change aborts publication. Ordinary
Git garbage collection governs unreferenced objects. SPL keeps its receipts,
ledger and captured output. Avoid printing sensitive source or data.
