# Helix + SPL Workflow Reference

## 1. End-to-End Closed Loop

```text
Git Tree (rev_0 .. rev_k + WORKTREE)
  -> prism helix orbit (Code delta + Prism skeleton symbols vs. Dynamic .ac observations/matrix)
  -> SPL Gate (`spl_host_v2.py run-job` / `dispatch` + Live Prism DRAM witness + `verify-ledger`)
     [FAIL-CLOSED: non-zero exit halts with 0 Tag-Team tokens spent]
  -> 1-Partner Prism Tag-Team (`--partner claude|codex|gemini`, strict confined `prism-mcp`)
  -> Burn-Down Verdict (`motion`, `goalpost_integrity`, `next_distinguishing_case`, `verdict`)
```

## 2. Reading Dynamic Burn-Down Against Moving AC

Following Prism's H-16 discipline ("keep two answers for the same release"):

1. **Contemporaneous scope (`ac_records_count`):** How many expanded positional observations existed at revision `r_i`.
2. **Burn-down against HEAD (`remaining_head_records / head_target_records`):** Compile revision `r_i`'s `.ac` laws into a minimal record program and score it against `HEAD`'s full AC ceiling. Watching `remaining_head_records` fall across commits while `code_net_loc` and `symbols_added` rise shows genuine burn-down.
3. **Historical preservation (`head_preserves_rev_records / rev_total_records`):** Score `HEAD`'s compiled AC against every earlier revision's cases. Any drop flags a **historical regression or goalpost rewrite** (`--strict` exits `2`).
4. **Optional external evidence (`--evidence observations.json`):** Overlay a frozen independent `[{inputs, expected}]` file so burn-down is scored against held-out observations that neither code nor `.ac` edits can move.

## 3. SPL Invocation Patterns

### A. Airgapped AC + Code Verification (`run-job`)
```bash
python3 "$SPL_HOST" run-job \
  --flavor python-dev --backend auto \
  --pkg-lock /path/to/host_locks/prism.lock.json \
  --root . \
  --paths src/domain.py laws/domain.ac \
  --cmd 'PYTHONPATH=/opt/prism-pkg python3 -m prism ac check /workspace/repo/laws/domain.ac && PYTHONPATH=/opt/prism-pkg python3 -m prism ac matrix /workspace/repo/laws/domain.ac'

python3 "$SPL_HOST" verify-ledger
```

### B. Multi-Unit SPL Pool (`--spl-mode dispatch`)
```bash
prism helix . \
  --partner claude \
  --spl-host "$SPL_HOST" \
  --spl-mode dispatch \
  --task "Verify dynamic AC burn-down on latest branch commits"
```

### C. Per-Agent SPL Pool (`--spl-per-agent`) & Staggered Before/After (`--stagger 1`)

Each Tag-Team / Helix slot receives its **own isolated SPL microVM** (`spl_host_v2.py run-job`) executed in parallel up to `--cpu-slots`, followed by host `verify-ledger`:

```bash
# Single Helix staggered 1 commit behind: S0 @ t-1 (0° hindsight-blind) + S1 @ t (180°)
prism helix . --partner claude --stagger 1 --spl-per-agent --materialize-snapshots --spl-host "$SPL_HOST"

# Double Helix staggered 1 commit behind: 4 dedicated SPL microVMs (A0/B0 @ t-1 blind + A1/B1 @ t)
prism staggered-helix . --partners claude,codex --cpu-slots 4 --materialize-snapshots --spl-host "$SPL_HOST"
```

- **TarSlip-safe snapshot export:** `materialize_git_snapshot` uses `git archive --format=tar` with explicit member validation (rejecting `..`, leading `/`, symlinks, hardlinks, devices, denied secret paths, and files `>8 MiB`) into separate `snapshots/before_<sha>` and `snapshots/after_<sha>` roots without touching the working tree.
- **Fail-closed pool gate:** if ANY unit exits non-zero (`1` security block, `2` workload fail) or `verify-ledger` fails, the pool halts (`SPL_POOL_GATE`) with `0` LLM tokens spent.

### D. Option-A In-VM Prism SPL Agent (`--in-vm-agent` + `virtio-serial` Relay)

Runs Prism's zero-dependency `python3 -m prism.spl_agent` inside each `-nic none` SPL microVM as `nobody`:
- Guest holds ONLY a revocable `SPL_DUMMY_KEY_DO_NOT_USE_<slot>_<sha>` token (`assert_zero_real_keys_in_env` fails closed if any real API key pattern appears in guest env).
- Guest sends bounded `SPL-PROXY-FRAME-V1` NDJSON frames over `/dev/vport0p1` (`spl.secret.proxy`) to host-side `VirtioSecretProxyRelay`, which enforces provider/path allowlists and forwards to `spl_secret_proxy.py` (no redirects, 2 MiB cap).
- Confined `SPLGuestToolbox` provides `list_files`, `prism_skeleton`, `prism_hydrate`, `prism_ac_check`, `prism_ac_assess`, `prism_defects`, and atomic `/workspace/out` artifact writes.

### E. Security Boundaries
- Never place `--pkg-lock` inside `--root` (`prism helix` fails closed if `--pkg-lock` resolves under `--root`).
- Keep API keys strictly on the host inside `spl_secret_proxy.py`; airgapped SPL Kernel A/B microVMs always run with `-nic none` and zero real API keys.
- Never bypass `prism/security_gate.py` deny-lists (`.env*`, keys, `.csv`, `.sqlite*`, etc.).
