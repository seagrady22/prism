# Sealed-Programmable Linux (`SPL`) & Prism Integration

> **Navigation:** [Docs Hub](README.md) · [How Prism Works](how-prism-works.md) · [Agents & MCP Architecture](agents-and-mcp-architecture.md) · [Defensive Primitives](DEFENSIVE_PRIMITIVES.md) · [LLM Triad Audit](LLM_TRIAD_AUDIT.md) · [Roadmap](ROADMAP.md)  
> **Companion Repositories:** `prism` (this repo — pre-LLM compression, AST defect scanning, Triad orchestration) · `prism-linux-test` (`SPL` dual-kernel execution & `Live Prism` witness) · `prism-package` (pinned C/C++ build overlays for Tier-3 flavors)

Prism compresses and audits code **before** an LLM sees it. **Sealed-Programmable Linux (`SPL`)** is the companion execution plane built to run untrusted code, tests, and multi-agent workloads **after** the agent proposes a patch — with zero API keys inside guest VMs and physical-RAM runtime verification watching from outside Linux.

Together they form one closed loop:

```text
Agent Host (Antigravity / Claude / Codex)
  -> N Parallel Airgapped SPL Sets (Kernel A + Rust Kernel B + Live Prism DRAM Witness)
  -> Prism Compression & Stage-1 AST Defect Scan (zero external deps)
  -> Triad Review (Gemini + Claude + GPT-6.3 Astra over prism-mcp)
  -> Hash-Chained Host Forensic Ledger -> Iterative SPL / Prism Hardening
```

---

## 1. Why SPL Exists (The "Real Test of Prism")

Instead of guessing what OS isolation AI agents need, we used `prism-mcp` and `prism.tag_team` to empirically map **54 pinned upstream artifacts spanning 43 Linux flavors across 6 families** (`1,921,468` raw tokens compressed **`17.18×`** to `111,864` lossless skeleton tokens; `86.46×` brief compression across 10 disjoint workers).

Adversarial falsification eliminated 11 naive Kconfig gaps and surfaced one real architectural gap for **`512 MiB–4 GiB` AI-agent microVMs**:

- **Locked-down microVM kernels** (e.g., Firecracker) keep images tiny (`MODULES=n`), but cannot load custom runtime security hooks or workload schedulers (`BPF=n`, `SCX=n`).
- **Programmable Linux distros** (e.g., Arch, Fedora, CachyOS) support `BPF-LSM` and `sched_ext`, but ship `9K–10.8K`-symbol modular kernels whose post-boot eBPF policies mutate during CO-RE relocation and are difficult to attest out-of-band.

**`SPL` bridges that gap** using upstream Linux's split-privilege precedent (Android `pKVM` / AMD `COCONUT-SVSM`) without abandoning mainline Linux.

---

## 2. How Prism and SPL Fit Together

```mermaid
flowchart LR
    HOST["Host / Agent Orchestrator<br/>(API keys stay on host only)"] --> SHUTTLE["spl-host Minimal Scope Guard<br/>(Measured Boot + Flavors + Kill Switch)"]
    SHUTTLE --> KA["Kernel A: spl-linux (Linux 6.12.122 LTS)<br/>MODULES=n · policy_seal LSM · BPF-LSM Stopband<br/>sched_ext · Landlock v3 · seal=1 · -nic none"]
    KA -- "Physical DRAM pmemsave<br/>9 critical .text pages (36 KiB)<br/>BP1 + BP_MID_ASYNC + BP2" --> KB["Kernel B: spl-witness<br/>#!no_std Safe Rust (115 KiB ELF)<br/>External Verifier & Chain Attestor"]
    KB -- "PASS / FAIL verdict" --> SHUTTLE
    SHUTTLE -- "Gated stdout / diff<br/>(0 files extracted on FAIL)" --> PRISM["Prism Static + Triad Plane<br/>prism.skeleton · prism.defects<br/>prism.tag_team (--runner triad)"]
    PRISM -- "Claude + GPT-6.3 Astra<br/>adversarial audit" --> LEDGER["SHA-256 Hash-Chained<br/>Forensic Audit Ledger"]
```

### Key Components

| Layer | Where It Lives | What It Enforces |
|---|---|---|
| **Pre-LLM Compression & Defect Plane** | `prism` (`prism/skeleton.py`, `prism/defects.py`, `prism/mcp_server.py`, `prism/prompt_lint.py`, `prism/tag_team.py`) | Zero-dependency AST/structural skeletonization, Stage-1 defect & security-scar scanning (`scan_python_defects`), 4-part Signal-Dense Prompt Linter (`A 100/100`), and default `--runner triad` orchestration (fanning out read-only audits to **both** Claude and Codex / GPT-6.3 Astra). |
| **Kernel A (`spl-linux`)** | `prism-linux-test/kernels/` | Mainline Linux `6.12.122` LTS (`MODULES=n`) with a built-in `security/policy_seal` LSM (`SPL-BPF-V2` metadata + verbatim SHA-256 allowlist rejecting CO-RE relocations and unbound map FDs), one-way `seal=1` latch, `BPF-LSM` credential Stopband (`lsm_spl_stopband`), allowlisted `sched_ext` schedulers, Landlock ABI v3, unprivileged `nobody` execution, `-nic none`, and **zero API keys in guest RAM**. |
| **Kernel B (`spl-witness`)** | `prism-linux-test/kernels/spl-witness/` | `#![no_std]` `#![deny(unsafe_code)]` (outside a `263`-LOC HAL) ARM64 Rust witness (`115 KiB` ELF, zero POSIX, zero network). Independently verifies Kernel A's policy chain (`SPL-WIRE-V1`) and physical DRAM snapshots (`SPL-LIVE-V2`) so Linux never grades its own homework. |
| **Live Prism (`SPL-LIVE-V2` + `BP_MID_ASYNC`)** | `prism-linux-test/spl-host/` | Host-driven QEMU `pmemsave` captures physical DRAM and vCPU registers at `BP1_POST_SEAL`, CSPRNG-jittered `BP_MID_ASYNC` (`15–55 ms`), and `BP2_POST_WORKLOAD_RAM_SERIAL_BIND`, hashing **9 pinned critical security `.text` pages (`36 KiB`, `9×` coverage)** empirically verified 4-way bit-for-bit identical across Apple Silicon HVF and QEMU TCG. |
| **Scope Guard, Flavors & Forensic Ledger** | `prism-linux-test/spl-host/spl_host_v2.py`, `flavors.json`, `manifest.sha256.json`, `prism_pkg_bridge.py` | Measured Boot SHA-256 pinning of host runner & kernels, pinned Tier-3 runtime flavors (`python-dev`, `oss-untrusted`, `cpp-dev`, `cpp-oss` synced with `prism-package`), dual-VM Kill Switch, secret-proxy revocation, and SHA-256 hash-chained `host_forensic_ledger.jsonl`. |

---

## 3. Four-Tier `AGENTS.md` & Feedback Loop

SPL keeps agent instructions short and layered so orchestration stays lean while security invariants remain hard-enforced by the host:

1. **Tier 1 (Root `AGENTS.md`):** Use SPL for execution; let Live Prism diagnostics or failures direct iterative improvements to SPL/Prism; close every run with a **Whole-System Read** (`Kernel A + Kernel B + Live Prism + Iteration + Whole`).
2. **Tier 2 (Scoped Module `AGENTS.md`):** Tight local rules for `spl-host/` and `kernels/` (each linted at `A 100/100` under `python3 -m prism.prompt_lint --strict`).
3. **Tier 3 (Pinned Runtime Flavors — `flavors.json`):** Immutable host-side execution contracts (`python-dev`, `oss-untrusted`, `cpp-dev`, `cpp-oss`) with `--pkg-lock` anti-tier-laundering validation against `prism-package` (`43/43` registry manifests verified).
4. **Tier 4 (Ephemeral Task Briefs):** Prism-compressed task packets handed to airgapped workloads and Triad reviewers.

---

## 4. Empirical Verification & Live Proof Points

### Honest Baseline Scorecard (`Image.fcbase` vs. `Image.spl`, Matched `-O2`, `PREEMPT_NONE=y`, `KUNIT=n`)

SPL does **not** claim to beat minimalist static microVM kernels on tiny serverless functions; it targets **`>= 512 MiB` AI-agent and confidential microVMs**:

| Metric | Minimal Sealed Baseline (`Image.fcbase`) | Sealed-Programmable Linux (`Image.spl` + `spl-witness`) | Winner |
|---|---|---|---|
| Ring-0 `.env` secret blocking (under Landlock RO `/`) | `LEAKED` (`3/3`) | **`BLOCKED -EPERM` (`3/3`)** | **SPL** |
| External cryptographic policy & DRAM verification | None | **Verified (`9` `.text` pages, `36 KiB`, `BP1`+`MID`+`BP2`)** | **SPL** |
| Adversarial Kill-Switch probes (`native-hvf`) | None | **`7/7 CAUGHT`** (`43.0–61.8 ms` det+kill; `0.006–0.011 ms` proxy revoke) | **SPL** |
| Interactive RPC `p99` under 6 CPU hogs | `5.72 ms` | **`4.19 ms` (`-26.7%` `p99`)** w/ `scx_spl_prio` | **SPL (`p99`)** |
| Kernel binary size / Boot RAM (`512 MiB` guest) | **`5.33 MiB` / `30.35 MiB`** | `10.55 MiB` / `38.18 MiB` (`+7.84 MiB`; `0.77%` of `1 GiB`) | **Baseline** |

### Live Scaling & Real OSS Bug-Fixing Proof (Apple Silicon M1 Max, `native-hvf`)

- **6-Set Parallel Airgapped Waves:** Runs `6` concurrent `--flavor oss-untrusted` ARM64 HVF VMs scanning `500–1,200+` Python files per wave in **`1.0–3.8 s` total wall time** with `100%` `6/6` Live Prism (`9p=36KiB, mid=CAPTURED`) and `verify-ledger ok: true` across **`300+` hash-chained ledger entries**.
- **Real Upstream OSS Fixes Verified Inside Airgapped SPL + Triad Audited:**
  - `fastmachinelearning/hls4ml#1682` (CWE-22 TarSlip guard + dangling-symlink regression caught by Astra)
  - `gee-community/geemap#2960` (`NameError` + `eval()` removal + HTML-unescape fix caught by Opus)
  - `mealie-recipes/mealie#9507` (bare `raise` outside `except` in `RepositoryCookbooks.create`/`update`)
  - Plus staged, SPL-verified, Triad-audited fixes across `skypilot-org/skypilot` (dict mutation during iteration), `bentoml/BentoML` (dead `_allowed_mimes is None` → `AssertionError` HTTP 500), `sqlfluff/sqlfluff` (missing tuple comma substring check), `keras-team/keras` (missing tuple comma in `is_tensorflow_tensor`), and `pdm-project/pdm` (CWE-22 TarSlip on Python 3.10/3.11).
- **Self-Improving Loop (Fixing Prism & SPL *With* SPL):**
  - `prism/defects.py` (`87dfba5`, `6572339`): AST-proved safe YAML loader helpers (`_get_safe_loader`), closed 12 Triad-exposed YAML loader bypasses, and added fixed-point transitive `except`-helper tracking — all verified inside `--flavor python-dev` SPL.
  - `prism/tag_team.py` (`87dfba5`): Auto-enabled `--skip-git-repo-check` strictly for read-only Codex/Astra audits on non-git scratch directories while keeping writable runs fail-closed.
  - `spl_unit_runner.py` (`d9fda53`): Live forensic freeze (`Ledger#272`) exposed a QEMU QMP Unix-socket `bind()`-before-`listen()` `ECONNREFUSED` race under heavy parallel VM boot load; fixed, Measured-Boot re-pinned, and verified inside SPL + concurrent `7/7` kill-test.

---

## 5. Using Prism With SPL

From `prism` (standalone or paired with `prism-linux-test`):

```bash
# 1. Run default Triad audit (Claude + GPT-6.3 Astra together over prism-mcp)
python3 -m prism.tag_team run --root /path/to/repo --paths file_a.py --workers 1 --exec \
  --task "Adversarial correctness and security review"

# 2. Run an airgapped untrusted workload inside SPL (from sibling prism-linux-test repo)
python3 /path/to/prism-linux-test/spl-host/spl_host_v2.py run-job \
  --flavor oss-untrusted --backend native-hvf \
  --root /path/to/untrusted_bundle --paths src/ verify.py \
  --cmd "python3 /workspace/repo/verify.py"

# 3. Verify the host SHA-256 forensic audit ledger and 7/7 Kill-Switch probes
python3 /path/to/prism-linux-test/spl-host/spl_host_v2.py verify-ledger
python3 /path/to/prism-linux-test/spl-host/spl_host_v2.py kill-test --backend native-hvf
```

For the complete kernel patchset, `#![no_std]` Rust witness source, 43-flavor taxonomy, and raw benchmark logs, see `docs/WHITEPAPER.md` and `AGENTS.md` in the companion `prism-linux-test` repository.
