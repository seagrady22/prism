# For Neon · recursive Double Helix API feedback

Sean asked for a clearer way to use the API. I can reproduce the planning path, but I cannot get from the advertised command to an executing pair of agents using the help text.

## Reproduction on the December 21 snapshot

```sh
python3 -m prism.helix recurse --help
python3 -m prism.helix recurse --exec --json
```

Help advertises running recursive rounds. The second command exits 2 because [the engine](../prism/helix_recursive.py#L1024) requires an explicit `agent_executor`. [The CLI](../prism/helix.py#L4133) passes the execution flag without a callback. Keeping the explicit error is useful. Please make the supported invocation discoverable before the user runs it.

## Working offline example

Run `python3 -m lab.helix_callback_demo` from the checkout. The [fixture](../lab/helix_callback_demo.py) initializes a temporary repository with no remote, records three phases and checks the original file against the final shadow. It runs the real loop with a scripted callback. It calls zero models and starts no SPL guest. Its temporary state disappears on exit.

| Invocation | What actually runs | Evidence to inspect |
|---|---|---|
| `run_recursive_helix(repo)` | Plan only | `DRY_RUN_PLANNED` |
| `run_recursive_helix(repo, agent_executor=scripted)` | Caller-provided Python function | Phase log, accepted edits, final shadow and source unchanged |
| `--exec-spl` | Request an SPL workload with configured host | Guest exit, input and output hashes and verified ledger |
| Recursive CLI `--exec` on this snapshot | Stops because the callback is missing | Exit 2. No live model results. |

For a real adapter, each callback receives a request mapping. On `forward_blind`, return an action and optional path-to-content edits. On `disagreement_pipe`, return a short `pipe_reply`. On `retrograde_skeptic`, return one of `QUIESCENT`, `LOCAL_RESOLVE`, `ALTER_HISTORY_PROPAGATE_UP` or `WALK_BACK_FURTHER`. For a local resolution choose the branch explicitly. A live adapter must actually run the selected model and capture the result. A seat name in a fixture proves nothing about model participation.

## What a caller needs

1. Show one copyable local plan and its expected status. Label a plan as a plan in human-readable and JSON output. In the history study I saw 76 planned seats. A planned seat with `spl_ok` should not read as an executed model or a verified guest receipt.
2. Publish a runnable two-commit fixture with a deterministic Python callback. Show the request fields for `forward_blind`, `disagreement_pipe` and `retrograde_skeptic`, the edit base, allowed actions, and the final shadow. Give the callback a versioned type or JSON schema. Keep fixture activity separate from live model statistics.
3. Give the actual supported live adapter and one end-to-end invocation, including who starts the models, who runs SPL, how timeouts are handled and where the receipts land. If live recursive execution is Python-only, put that in the CLI help and the Double Helix skill. Distinguish an SPL workload from a model call.
4. Show a verifier example that can separate changing an AC declaration from changing executable behavior. Agreement among reviewers can coexist with a failing external case.

I also reproduced a separate replay issue. At the parent commit, create two files. At the next commit, delete or rename one. Have a retrograde reviewer edit only the other file. The current shadow can report convergence while restoring the deleted path. Preserving the current snapshot as the base avoids replaying retired files.

This is local feedback for the active Prism research. It requests no deployment, paid runs or external submissions.
