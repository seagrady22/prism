# How We Contribute to Open Source (and How Prism + SPL Work)

> **Navigation:** [Docs Hub](README.md) · [Technical Whitepaper](WHITEPAPER.md) · [SPL Dual-Kernel Sandbox](SPL_INTEGRATION.md) · [Defensive Primitives & Santa Gate](DEFENSIVE_PRIMITIVES.md) · [LLM Triad Audit](LLM_TRIAD_AUDIT.md) · [Contributing to Prism](../CONTRIBUTING.md)

If you landed here from an open-source Pull Request, Issue, or Security Advisory we opened on your repository — **welcome.**

Open-source maintainers are understandably skeptical of AI-assisted contributions. Too many automated tools spam drive-by diffs that break edge cases, hallucinate APIs, or waste reviewer time. This page explains the exact deterministic pipeline behind our contributions, how you can run the exact same zero-dependency scanner locally in 10 seconds, and how **Prism** + **Sealed-Programmable Linux (`SPL`)** are architected under the hood.

---

## 1. Our 5-Gate OSS Contribution Bar (Zero Drive-By Diffs)

Every bug report or Pull Request we open passes **five independent gates** before a human opens it upstream:

```mermaid
flowchart LR
    G1["1. Deterministic AST Scan<br/>prism.defects (CPU · Zero LLM · Zero Deps)"] --> G2["2. Airgapped SPL Repro<br/>Dual-Kernel ARM64 MicroVM (-nic none)<br/>Live Prism Physical RAM Witness"]
    G2 --> G3["3. Mutation & Edge-Case Proof<br/>Fail on unpatched · Pass on patched<br/>Python 3.10–3.13 + OS edge cases"]
    G3 --> G4["4. Cross-Family Skeptics Triad<br/>Independent read-only audit:<br/>Claude + GPT-6.3 Astra"]
    G4 --> G5["5. Santa Gate & Human Review<br/>Private advisory vs public PR ·<br/>Repo policy, CI & formatter parity"]
```

1. **Deterministic Stage-1 AST Detection (`prism.defects`):** We never prompt an LLM to "go look for bugs." Candidates come from deterministic, pure-stdlib Python AST analyzers (`prism/defects.py` + `prism/_defects_*.py`) with precision guards against common false positives (e.g., PEP 706 `tarfile.extraction_filter` + `hasattr` fallbacks, safe YAML loader wrappers, zero-argument `.keys()/.items()/.values()` snapshot checks, transitive `except`-handler helpers).
2. **Airgapped Execution Inside `SPL` (`prism-linux-test`):** Untrusted repos, minimal reproducers, and regression tests run inside **Sealed-Programmable Linux (`SPL`)** — an airgapped (`-nic none`) dual-kernel ARM64 microVM with zero API keys in guest RAM, Linux Landlock ABI v3, a `BPF-LSM` credential Stopband, and an external `#![no_std]` Rust witness (**Kernel B**) verifying 9 pinned Kernel A `.text` pages (`36 KiB`) directly from physical DRAM (`Live Prism`). Every run is appended to a SHA-256 hash-chained forensic ledger (`1,282+` verified entries across `312` OSS repositories, `255/255` consecutive shard passes).
3. **Minimal Repro + Mutation Check:** We require a failing test on the unpatched code, a green test on the minimal patch, and an explicit check that the surrounding code does not have a dominating trust-boundary bug.
4. **Adversarial Cross-Family Skeptics Triad (`prism.tag_team --runner triad`):** Before submission, independent read-only skeptic models from **different model families** (Claude + Codex / GPT-6.3 Astra) try to *break our own patch* — hunting for subtle regressions, dangling-symlink edge cases, cross-platform issues, or public API breaks.
5. **5-Point Santa Gate & Human Review ([`DEFENSIVE_PRIMITIVES.md`](DEFENSIVE_PRIMITIVES.md#2-the-5-point-santa-gate-pre-pr-safety-protocol)):**
   - **Remotely exploitable security bugs** are never posted as public issues or PRs; they are routed to private vulnerability reporting (`SECURITY.md` / GitHub Private Security Advisories).
   - **Repository governance comes first:** We check `CONTRIBUTING.md`, `AGENTS.md`, `SECURITY.md`, pre-commit hooks, and AI-contribution policies. If a project prohibits AI-assisted PRs, we do not open one.

### How Maintainer Feedback Makes Prism Better

Whenever a maintainer flags a false positive, subtle edge case, or project-specific convention, we fold that lesson directly back into Prism's deterministic AST scanner and regression test suite:

- **PEP 706 `tarfile.extraction_filter` & `hasattr` compatibility (`eac4c53`):** Recognized instance-level `tf.extraction_filter = tarfile.data_filter` and `if hasattr(tarfile, "data_filter"):` fallbacks so Python 3.9–3.14 dual-path code is never falsely flagged as `tarfile_extractall_no_filter`.
- **Zero-arg `.keys()/.items()/.values()` precision (`f4b434a`):** Eliminated false positives on custom non-dict objects with parameterized `.values(x)` methods while catching real dict-mutation crashes during iteration.
- **Skeptic-caught edge cases on real upstream PRs:** Across `36` verified OSS fixes — including `flet-dev/flet#7204`, `fastmachinelearning/hls4ml#1682` (dangling-symlink TarSlip edge case caught by Astra), `gee-community/geemap#2960` (HTML-unescape + `eval()` removal), `mealie-recipes/mealie#9507` (bare `raise` outside `except`), plus verified patches across `ipython`, `trio`, `pipenv`, `panel`, `skypilot`, `bentoml`, `sqlfluff`, `keras`, and `pdm` — cross-family review catches real bugs *before* maintainers ever see a diff.

---

## 2. Try the Exact Scanner Locally in 10 Seconds

Prism runs **100% locally on CPU** with **zero third-party runtime dependencies** (`dependencies = []` in `pyproject.toml`, verified by [`tests/test_zero_deps.py`](../tests/test_zero_deps.py)) and **zero LLM calls**:

```bash
# Run X-Ray (compression map + dependency cycles + deterministic AST scars) without installing
uvx --from git+https://github.com/seagrady22/prism prism xray .

# Or install directly
pip install git+https://github.com/seagrady22/prism
prism xray . --json
```

Run the exact Stage-1 Python AST defect scanner used in our OSS audits on any file or directory:

```bash
python3 -c '
from pathlib import Path
from prism.defects import scan_python_defects

for path in sorted(Path(".").rglob("*.py")):
    src = path.read_text(encoding="utf-8", errors="ignore")
    for f in scan_python_defects(src, str(path)):
        print(f"[{f.severity.upper():8s}] {f.kind} @ {f.file}:{f.line} — {f.detail}")
'
```

Every finding is a deterministic lead backed by an exact file, line number, and AST pattern — never an opaque model guess.

---

## 3. Architecture in 5 Minutes: Crystal Center, Hydrated Peripherals

Prism's codebase follows the same physical metaphor as its compression engine: **crystallize dense, shared truth at the center; hydrate specialized lenses and polyglot extractors on demand at the outer edges.**

We applied Prism's own analyzers (`prism topo`, `prism thermo`, `prism psycho`, `prism field`, `prism isomers`) directly to Prism itself (`22dbe35..e5b1636`), cutting **`~21,000` net runtime LOC** while shrinking the three heaviest hubs dramatically and preserving **`0` import cycles** and **`100%` test parity (`891/891` pytest passing)**:

- [`prism/skeleton.py`](../prism/skeleton.py): `17,457` → `1,173` lines (`794 KiB` → `49.5 KiB`, **`16×` smaller**)
- [`prism/defects.py`](../prism/defects.py): `4,732` → `414` lines (`235.7 KiB` → `17.8 KiB`, **`13.2×` smaller**)
- [`prism/tag_team.py`](../prism/tag_team.py): `3,403` → `863` lines (`139.9 KiB` → `38.2 KiB`, **`3.66×` smaller**)
- Repo psychoacoustic peak token load: `52,005` → `14,155` tokens (**`3.67×` quieter**), crest factor `-5.70 dB`.

```mermaid
flowchart TB
    subgraph CORE["Crystal Center (6-File Zero-Dep Spine)"]
        TYPES["skeleton_types.py<br/>SkeletonEvent · Band primitives"]
        SAFE["_safe_io.py<br/>FD-pinned FIFO-safe walker"]
        NUM["_numeric.py<br/>Tarjan SCC · entropy · finite guards"]
        BANDS["bands.py<br/>12-Band SE EQ & multiband mixer"]
        COMMON["_lang_common.py<br/>Shared polyglot span/stripper helpers"]
        SKEL["skeleton.py<br/>Core facade + lossless hydrator"]
    end

    subgraph ANALYZERS["Modular Analyzers & 12 Scientific Lenses (72 Core+Lens Files · 3.2 MiB)"]
        DEF["defects.py + _defects_{regex,tarfile,sys_exc,flow,calls}.py"]
        TT["tag_team.py + _tag_team_{governor,runners,plan,baton}.py"]
        MCP["mcp_server.py (<1k tok · 7 tools) · security_gate.py · cli.py"]
        SCI["primes · furnace · fluor · resonance · psycho · stoich · kinetics · isomers · thermo · harmonics · func_chem · platonic_hz"]
    end

    subgraph EDGES["Hydrated Outer Peripherals (Lazy O(1) Dispatch)"]
        BUILTIN["lang_builtin.py (8 core structural extractors)"]
        REG["lang_registry.py (O(1) wrapper table + skeleton.pyi)"]
        TIERS["244 lang_tier*.py packs (1,246 light extractors · 5,900 suffixes)"]
    end

    subgraph EXEC["Airgapped Execution Plane (SPL Companion)"]
        SPL["/opt/prism-pkg RO Overlay (72 Core+Lens files · 0 lang_tier* bloat)<br/>Kernel A (spl-linux 6.12.122) + Kernel B (spl-witness Rust) + Live Prism"]
    end

    CORE --> ANALYZERS
    CORE --> EDGES
    ANALYZERS --> EXEC
```

### Why the Split Matters in Practice

| Layer | Files | Loaded When | Design Invariant |
|---|---:|---|---|
| **Crystal Spine** (`skeleton_types`, `_safe_io`, `_numeric`, `bands`, `_lang_common`, `skeleton`) | `6` | Always | Pure Python 3.10+ stdlib, acyclic leaf imports, `0` duplicated helper clones (`893` AST duplicates eliminated across `245` files). |
| **Core Analyzers & Lenses** (`defects` + `_defects_*`, `tag_team` + `_tag_team_*`, `mcp_server`, `cli`, `primes`, `furnace`, `fluor`, `resonance`, etc.) | `66` (`72` total w/ Spine) | On command / tool call | Every analyzer is a focused leaf; cleanly ships as a **`3.2 MiB` read-only `/opt/prism-pkg` overlay** inside airgapped SPL microVMs using **`0 / 256`** of a job's untrusted input-file budget. |
| **Hydrated Polyglot Peripherals** (`lang_builtin.py`, `lang_registry.py`, `lang_tier*.py`) | `246` | Lazily on suffix match | O(1) dispatch over `8` core structural + `1,246` lightweight extractors (`5,900` suffixes) without bloating core RAM, import time, or SPL rootfs images. |

---

## 4. Want to Learn More or Collaborate?

- **Start with the 5-minute overview:** [`docs/how-prism-works.md`](how-prism-works.md)
- **Connect Prism to Claude Code, Codex, Cursor, or Antigravity:** [`README.md`](../README.md) & [`docs/agents-and-mcp-architecture.md`](agents-and-mcp-architecture.md)
- **Read the full mathematics & empirical whitepaper:** [`docs/WHITEPAPER.md`](WHITEPAPER.md)
- **Explore the airgapped dual-kernel sandbox (`SPL`):** [`docs/SPL_INTEGRATION.md`](SPL_INTEGRATION.md)
- **Report a false positive or propose an improvement:** Open an issue or PR via [`CONTRIBUTING.md`](../CONTRIBUTING.md) — every real-world edge case makes the deterministic scanner sharper for the entire ecosystem.
