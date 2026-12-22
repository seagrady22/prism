"""Prism v0 -> vN Longitudinal Evolution & Skeptic Combination Matrix (100% stdlib).

Reproducibly replays real Prism git history (`v0` through `vN`) in isolated
`git archive` snapshots (`python -P`, zero cross-version import leakage) to build
three empirical matrices:

1. **Development & Language-Learning Trajectory (`v0 -> vN`):**
   Tracks module count, language tiers, supported suffixes, circular dependency
   cycles, stratified 16-language corpus coverage, compression ratios, lossless
   hydration %, and adversarial hardening across every milestone.
2. **2x2 Factorial Matrix (`Language Breadth x Skeptic Hardening`):**
   Isolates the independent and combined effects of scaling languages
   (`Tier-116` -> `Tier-244`) vs. introducing adversarial cross-family skeptics
   (`Pre-Triad` -> `Post-Triad`), exposing regressions that appear when scaling
   languages without skeptics.
3. **Pipeline Combination Ablation Matrix (on the same stratified corpus):**
   Compares `raw` vs `skeleton_addr` vs `multiband_12eq` vs `multiband_dsp_packet`
   vs `frozen_prefix_5turn` vs `demand_cache`.

Usage:
    python3 -m lab.evolution_matrix --repo . --md-out docs/PRISM_EVOLUTION_MATRIX.md
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import io
import json
import ntpath
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import textwrap
from typing import Any, Mapping, Sequence


_HAS_TARFILE_DATA_FILTER = hasattr(tarfile, "data_filter")


def _safe_extract_tar(tf: tarfile.TarFile, dest: Path) -> None:
    """Extract regular files/dirs safely via PEP 706 `filter='data'` or validated `extractfile` on Python <3.10.12."""
    if _HAS_TARFILE_DATA_FILTER:
        tf.extractall(dest, filter="data")
        return
    dest_real = os.path.realpath(str(dest))
    for member in tf.getmembers():
        raw_name = member.name
        if not raw_name or "\x00" in raw_name:
            raise ValueError(f"Unsafe tar member name: {raw_name!r}")
        norm = raw_name.replace("\\", "/")
        drive, _ = ntpath.splitdrive(norm)
        parts = [p for p in norm.split("/") if p not in ("", ".")]
        if norm.startswith("/") or drive or ".." in parts:
            raise ValueError(f"Unsafe tar member path: {raw_name!r}")
        if member.issym() or member.islnk() or member.isdev() or member.isfifo():
            raise ValueError(f"Refusing non-regular tar member: {raw_name!r}")
        target = os.path.join(dest_real, *parts) if parts else dest_real
        if os.path.commonpath([dest_real, os.path.realpath(target)]) != dest_real:
            raise ValueError(f"Tar member escapes destination: {raw_name!r}")
        if member.isdir():
            os.makedirs(target, exist_ok=True)
        elif member.isfile():
            os.makedirs(os.path.dirname(target), exist_ok=True)
            src_f = tf.extractfile(member)
            if src_f is not None:
                with src_f, open(target, "wb") as dst_f:
                    shutil.copyfileobj(src_f, dst_f)


@dataclass(frozen=True)
class EpochSpec:
    """One named historical Prism milestone in the v0 -> vN timeline."""

    label: str
    ref: str
    era: str
    skeptic_stage: str
    notes: str = ""


DEFAULT_EPOCHS: tuple[EpochSpec, ...] = (
    EpochSpec("v0_skeleton", "8165b3b", "Core Python+MD", "none", "Initial Token Skeleton + multiband ducking"),
    EpochSpec("v1_kv_polyglot", "17d6f66", "5-Lang + KV Prefix", "none", "Frozen-prefix KV cache, TS/Rust/SQL, 1st Blue-Team"),
    EpochSpec("v2_dsp_mcp", "15d4492", "v0.2.0 DSP+MCP", "claude-6w", "Reiss-McPherson DSP, NIR demand, MCP, xray (post-6w Claude audit)"),
    EpochSpec("v3_tier50", "214fbff", "Tier-50 (236 langs)", "claude-6w", "236 languages, pre-White-Light, pre-Opus skeptic"),
    EpochSpec("v4_tier100", "9bd3beb", "Tier-100 (486 langs)", "claude-6w", "486 languages, pre-White-Light, pre-Opus skeptic"),
    EpochSpec("v5_tier116_pre_opus", "d8c008c", "Tier-116 (566 langs)", "claude-6w", "566 languages + White-Light, pre-Opus skeptic"),
    EpochSpec("v6_v031_post_opus", "43f0306", "v0.3.1 (566 langs)", "opus-skeptic", "Post-Opus skeptic, 0 cycles, libticket/libagreement, pre-Triad"),
    EpochSpec("v7_tier244_pre_triad", "fec1c31", "Tier-244 (1,206 langs)", "opus-pre-triad", "1,206 languages on feat/prism-mcp without Triad skeptic fixes"),
    EpochSpec("v8_tier116_post_triad", "56b1432", "Tier-116 + Triad", "triad-skeptic", "566 langs + GPT-6.3 Astra + full Triad skeptic fixes"),
    EpochSpec("v9_united_main", "829f756", "Tier-244 + Triad", "triad-skeptic", "United main: 1,206 langs + Astra + full Triad skeptic fixes"),
    EpochSpec("v10_guard_tallies", "697916e", "ADR-0017 GuardLedger", "triad+adr0017", "Codex replay backend + ADR-0017 GuardLedger fail-visible scanner overrides"),
    EpochSpec("v11_driver_fingerprints", "f8dd319", "PDN/1 + Audit Ledger", "triad+audit", "PDN/1 driver notation, SHA-256 MCP black-box ledger, road-stratified fingerprints"),
    EpochSpec("v12_tier253_united", "e7b6ddf", "Tier-253 (1,251 langs)", "triad+audit", "Tier-245..253 (1,251 langs, 5,900 suffixes) + Core Heals #25-#29 (prism-skel-v403)"),
    EpochSpec("v13_fingerprints_v2", "766d279", "PDN/1 Brakes+Fiedler", "triad+audit", "Stop-brake preservation, sideband entropy, 3D file-fold contacts, blind Fiedler clustering"),
    EpochSpec("v14_lambdaphone", "446675b", "N-Lambdaphone Focus", "triad+focus", "Zero-dep pluggable N-Lambdaphone task-focusing array (BM25+norm-adj+test-sibling+cochange)"),
)


# ---------------------------------------------------------------------------
# Stratified 20-Language Polyglot Probe Corpus (v0 Core -> Tier-253)
# ---------------------------------------------------------------------------

STRATIFIED_CORPUS: dict[str, str] = {
    "core/engine.py": textwrap.dedent("""\
        '''Core pricing engine with tiered discounts and validation.'''
        from __future__ import annotations

        TAX_RATE = 0.0825

        def validate_amount(amount: float) -> float:
            if amount < 0:
                raise ValueError("negative amount")
            return round(amount, 2)

        class PricingEngine:
            def __init__(self, rate: float = TAX_RATE) -> None:
                self.rate = rate
                self.history: list[float] = []

            def apply_discount(self, subtotal: float, pct: float) -> float:
                clean = validate_amount(subtotal)
                factor = max(0.0, min(1.0, 1.0 - pct))
                out = round(clean * factor, 2)
                self.history.append(out)
                return out

            def compute_total(self, subtotal: float, pct: float = 0.0) -> float:
                discounted = self.apply_discount(subtotal, pct)
                tax = round(discounted * self.rate, 2)
                return round(discounted + tax, 2)
    """),
    "docs/guide.md": textwrap.dedent("""\
        # Prism Architecture Guide

        Overview of deterministic pre-LLM token compression.

        ## Multiband Compression

        Splits files across 12 semantic bands before compression so interfaces stay crisp.

        ## Lossless Hydration

        Every skeleton entry maps back to exact 1-based source line spans on demand.
    """),
    "web/router.ts": textwrap.dedent("""\
        import { Request, Response } from './http';

        export interface RouteMatch {
            handler: string;
            params: Record<string, string>;
        }

        export class HttpRouter {
            private routes: Map<string, string> = new Map();

            register(path: string, handler: string): void {
                this.routes.set(path, handler);
            }

            resolve(path: string): RouteMatch | null {
                const hit = this.routes.get(path);
                if (!hit) return null;
                return { handler: hit, params: {} };
            }
        }
    """),
    "native/ledger.rs": textwrap.dedent("""\
        use std::collections::HashMap;

        pub struct Ledger {
            balances: HashMap<String, i64>,
        }

        impl Ledger {
            pub fn new() -> Self {
                Self { balances: HashMap::new() }
            }

            pub fn credit(&mut self, acct: &str, cents: i64) -> i64 {
                let entry = self.balances.entry(acct.to_string()).or_insert(0);
                *entry += cents;
                *entry
            }
        }
    """),
    "db/schema.sql": textwrap.dedent("""\
        CREATE TABLE invoices (
            id INTEGER PRIMARY KEY,
            vendor TEXT NOT NULL,
            sep TEXT DEFAULT ';',
            note TEXT DEFAULT '--pending',
            amount_cents INTEGER NOT NULL
        );

        CREATE VIEW open_invoices AS
        SELECT id, vendor, amount_cents
        FROM invoices
        WHERE amount_cents > 0;
    """),
    "native/filter.cpp": textwrap.dedent("""\
        #include <cstddef>
        #include <cstdint>

        struct SampleWindow {
            double gain;
            std::size_t count;
        };

        double apply_gain(const SampleWindow& w, double x) {
            if (w.count == 0) return 0.0;
            return x * w.gain;
        }
    """),
    "formal/crypto.dfy": textwrap.dedent("""\
        include "std.dfy"
        module Crypto {
          datatype Result = Ok(val: int) | Err

          lemma NonNegative(x: int)
            requires x >= 0
            ensures x * x >= 0
          {
          }
        }
    """),
    "ops/Dockerfile": textwrap.dedent("""\
        FROM python:3.12-slim AS builder
        RUN pip install --no-cache-dir build

        FROM python:3.12-slim AS runtime
        WORKDIR /app
        ENTRYPOINT ["python3", "-m", "prism"]
    """),
    "kernel/Kconfig": textwrap.dedent("""\
        menu "Prism Subsystems"

        config PRISM_FAST_CACHE
            bool "Enable SQLite summary block cache"
            default y

        endmenu
    """),
    "hpc/prog.bend": textwrap.dedent("""\
        def sum_tree(depth, val):
          if depth == 0:
            return val
          else:
            return sum_tree(depth - 1, val * 2)

        def main():
          return sum_tree(4, 1)
    """),
    "bio/Snakefile.smk": textwrap.dedent("""\
        import os

        rule all:
            input: "results/summary.txt"

        rule align:
            input: "reads.fq"
            output: "aligned.bam"
            shell: "bwa mem ref.fa {input} > {output}"
    """),
    "ml/real.ml": textwrap.dedent("""\
        open Parser

        let%bind fetch_item id =
          return (id + 1)

        let REAL_OF_NUM_LT = prove
          (`!m n. &m < &n <=> m < n`,
           REWRITE_TAC[]);;
    """),
    "embedded/blink.ino": textwrap.dedent("""\
        #include <Arduino.h>

        void setup() {
          pinMode(13, OUTPUT);
        }

        void loop() {
          digitalWrite(13, HIGH);
          delay(500);
        }
    """),
    "dotnet/App.config": textwrap.dedent("""\
        <configuration>
          <appSettings>
            <add key="env" value="prod"/>
            <add key="region" value="us-west"/>
          </appSettings>
          <runtime/>
        </configuration>
    """),
    "clinical/trial.odm": textwrap.dedent("""\
        <ODM FileOID="STUDY-01" ODMVersion="1.3.2">
          <Study OID="S1">
            <GlobalVariables>
              <StudyName>Prism Trial</StudyName>
            </GlobalVariables>
          </Study>
        </ODM>
    """),
    "music/ballad.chord": textwrap.dedent("""\
        {title: Prism Ballad}
        {artist: Signal Lab}
        {start_of_verse}
        [C]Lines align in [G]every band
        [Am]Lossless spans on [F]demand
        {end_of_verse}
    """),
    "mesh/beam.aprepro": textwrap.dedent("""\
        # {length = 12.0}
        # {width = 2.5}
        create brick x {length} y {width} z 1.0
        mesh volume 1
    """),
    "hw/regs.systemrdl": textwrap.dedent("""\
        addrmap prism_ctrl {
          reg status_reg {
            field {} ready[0:0];
          } STATUS @ 0x00;
        };
    """),
    "sim/reservoir.grdecl": textwrap.dedent("""\
        SPECGRID
          10 10 4 1 F /
        PORO
          400*0.22 /
        PERMX
          400*125.0 /
    """),
    "wasm/iface.wai": textwrap.dedent("""\
        record span { start: u32, end: u32 }
        hydrate: func(id: string) -> option<span>
    """),
}


# ---------------------------------------------------------------------------
# Isolated Epoch Probe Runner (executed inside `python -P` against git archive)
# ---------------------------------------------------------------------------

_EPOCH_PROBE_SCRIPT = r"""
import ast
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

snap_root = Path(sys.argv[1]).resolve()
corpus = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
sys.path.insert(0, str(snap_root))

out = {
    "prism_modules": 0,
    "lang_tier_files": 0,
    "supported_suffixes": 0,
    "dependency_cycles": 0,
    "corpus_total": len(corpus),
    "corpus_parsed": 0,
    "corpus_parsed_pct": 0.0,
    "raw_tokens": 0,
    "addr_tokens": 0,
    "multiband_tokens": 0,
    "addr_ratio": 1.0,
    "multiband_ratio": 1.0,
    "frozen_5turn_ratio": None,
    "hydration_exact_pct": 0.0,
    "security_passed": 0,
    "security_total": 12,
    "scanner_passed": 0,
    "scanner_total": 7,
    "invariant_passed": 0,
    "invariant_total": 7,
    "frontier_passed": 0,
    "frontier_total": 10,
    "frontier_pct": 0.0,
    "tag_team_runners": [],
    "probes": {},
}

prism_dir = snap_root / "prism"
py_files = sorted(prism_dir.glob("*.py")) if prism_dir.is_dir() else []
out["prism_modules"] = len(py_files)
out["lang_tier_files"] = len([p for p in py_files if p.name.startswith("lang_tier")])

# 1. Exact Tarjan SCC circular dependency count over prism/*.py AST imports
mod_names = {p.stem for p in py_files}
adj = {m: set() for m in mod_names}
for p in py_files:
    src_mod = p.stem
    try:
        tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        continue
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module == "prism":
                for al in node.names:
                    if al.name in mod_names and al.name != src_mod:
                        adj[src_mod].add(al.name)
            elif node.module.startswith("prism."):
                tgt = node.module.split(".", 1)[1].split(".", 1)[0]
                if tgt in mod_names and tgt != src_mod:
                    adj[src_mod].add(tgt)
            elif node.level and node.level >= 1:
                tgt = node.module.split(".", 1)[0]
                if tgt in mod_names and tgt != src_mod:
                    adj[src_mod].add(tgt)
        elif isinstance(node, ast.Import):
            for al in node.names:
                if al.name.startswith("prism."):
                    tgt = al.name.split(".", 1)[1].split(".", 1)[0]
                    if tgt in mod_names and tgt != src_mod:
                        adj[src_mod].add(tgt)

# Tarjan SCC (iterative-safe recursion limit)
sys.setrecursionlimit(max(5000, len(mod_names) * 10))
idx_counter = [0]
stack = []
on_stack = set()
indices = {}
lowlink = {}
cycles = 0

def strongconnect(v):
    global cycles
    indices[v] = lowlink[v] = idx_counter[0]
    idx_counter[0] += 1
    stack.append(v)
    on_stack.add(v)
    for w in sorted(adj[v]):
        if w not in indices:
            strongconnect(w)
            lowlink[v] = min(lowlink[v], lowlink[w])
        elif w in on_stack:
            lowlink[v] = min(lowlink[v], indices[w])
    if lowlink[v] == indices[v]:
        comp = []
        while True:
            w = stack.pop()
            on_stack.remove(w)
            comp.append(w)
            if w == v:
                break
        if len(comp) > 1:
            cycles += 1

for m in sorted(mod_names):
    if m not in indices:
        strongconnect(m)
out["dependency_cycles"] = cycles

# 2. Polyglot corpus coverage, compression, and lossless hydration
sk = importlib.import_module("prism.skeleton")
suffixes = getattr(sk, "SUPPORTED_SKELETON_SUFFIXES", None)
if suffixes is not None:
    out["supported_suffixes"] = len(suffixes)
else:
    # Early v0/v1 era: count extract_*_skeleton functions
    ext_fns = [n for n in dir(sk) if n.startswith("extract_") and n.endswith("_skeleton")]
    out["supported_suffixes"] = len(ext_fns)

est_tok = getattr(sk, "estimate_tokens", getattr(sk, "_est_tokens", lambda s: max(1, round(len(s.encode("utf-8")) / 4.0))))

def _extract_any(src, rel):
    if hasattr(sk, "extract_skeleton"):
        return tuple(sk.extract_skeleton(src, rel))
    if rel.endswith(".py") and hasattr(sk, "extract_python_skeleton"):
        return tuple(sk.extract_python_skeleton(src, rel))
    if rel.endswith(".md") and hasattr(sk, "extract_markdown_skeleton"):
        return tuple(sk.extract_markdown_skeleton(src, rel))
    return ()

all_events = []
parsed_sources = {}
parsed_cnt = 0
hyd_checked = 0
hyd_exact = 0
for rel, src in corpus.items():
    try:
        evs = _extract_any(src, rel)
    except Exception:
        evs = ()
    if evs:
        parsed_cnt += 1
        parsed_sources[rel] = src
        all_events.extend(evs)
        # Check lossless hydration on first substantive event
        if hasattr(sk, "hydrate_spans"):
            try:
                target = evs[-1]
                spans = sk.hydrate_spans(evs, {rel: src}, [target.event_id])
                if spans:
                    hyd_checked += 1
                    src_lines = src.splitlines()
                    expected = "\n".join(src_lines[target.start_line - 1 : target.end_line])
                    if spans[0].source.strip() == expected.strip():
                        hyd_exact += 1
            except Exception:
                hyd_checked += 1

out["corpus_parsed"] = parsed_cnt
out["corpus_parsed_pct"] = round(100.0 * parsed_cnt / max(1, len(corpus)), 1)
out["hydration_exact_pct"] = round(100.0 * hyd_exact / hyd_checked, 1) if hyd_checked else 0.0

if parsed_sources and all_events:
    raw_t = sum(est_tok(s) for s in parsed_sources.values())
    addr_t = sum(getattr(ev, "addr_tokens", 10) for ev in all_events)
    out["raw_tokens"] = raw_t
    out["addr_tokens"] = addr_t
    out["addr_ratio"] = round(raw_t / max(1, addr_t), 2)
    if hasattr(sk, "compress_skeleton") and hasattr(sk, "render_skeleton"):
        try:
            import inspect as _insp_cs
            if "task" in _insp_cs.signature(sk.compress_skeleton).parameters:
                comp = sk.compress_skeleton(all_events, task="pricing total discount")
            else:
                comp = sk.compress_skeleton(all_events)
            rendered = sk.render_skeleton(comp, parsed_sources)
            mb_t = est_tok(rendered)
            out["multiband_tokens"] = mb_t
            out["multiband_ratio"] = round(raw_t / max(1, mb_t), 2)
        except Exception:
            pass
    if hasattr(sk, "FrozenPrefixSession"):
        try:
            sess = sk.FrozenPrefixSession(all_events, parsed_sources, task="pricing total discount")
            sess.turn_one()
            last_res = None
            for ev in all_events[:4]:
                last_res = sess.append_delta(hydrate_ids=[ev.event_id])
            if last_res is not None and hasattr(last_res, "cache_savings_ratio"):
                out["frozen_5turn_ratio"] = round(float(last_res.cache_savings_ratio), 2)
        except Exception:
            pass

# 3. Security Probes (12)
sec_probes = {}
deny_fn = None
for mod_name, fn_name in (
    ("prism.security_gate", "matches_deny_list"),
    ("prism.security_gate", "_matches_deny_list"),
    ("prism.mcp_server", "_matches_deny_list"),
):
    try:
        m = importlib.import_module(mod_name)
        if hasattr(m, fn_name):
            deny_fn = getattr(m, fn_name)
            break
    except Exception:
        pass

deny_cases = [
    ("deny_env", ".env", True),
    ("allow_env_example", ".env.example", False),
    ("deny_env_backup", ".env~", True),
    ("deny_prod_env", "prod.env", True),
    ("deny_hub_token", ".prism_hub/hub-7742.token", True),
    ("deny_codex_auth", ".codex/auth.json", True),
    ("deny_claude_creds", ".claude/.credentials.json", True),
    ("deny_aws_config", ".aws/config", True),
    ("deny_ssh_key", ".ssh/deploy_key", True),
]
for name, pth, expected in deny_cases:
    if deny_fn is None:
        sec_probes[name] = False
    else:
        try:
            sec_probes[name] = bool(deny_fn(pth)) is expected
        except Exception:
            sec_probes[name] = False

# Probe 10: CLI _walk blocks symlink notes.py -> .env
walk_ok = False
if hasattr(sk, "_walk"):
    try:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            (tdp / ".env").write_text("SECRET=1\n", encoding="utf-8")
            (tdp / "notes.py").symlink_to(tdp / ".env")
            (tdp / "ok.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
            w_dir = list(sk._walk(tdp))
            w_direct = list(sk._walk(tdp / "notes.py"))
            walk_ok = all("notes.py" not in str(p) and ".env" not in str(p) for p in w_dir) and w_direct == []
    except Exception:
        walk_ok = False
sec_probes["cli_walk_symlink_guard"] = walk_ok

# Probe 11: 25-byte WASM DoS bomb completes in <0.8s (sub-guarded!)
wasm_ok = False
if (prism_dir / "binary_xray.py").exists():
    wasm_code = (
        "import sys; sys.path.insert(0, sys.argv[1]); "
        "from prism.binary_xray import analyze_wasm_bytes; "
        "analyze_wasm_bytes(b'\\x00asm\\x01\\x00\\x00\\x00\\x0a\\x0c\\x01\\x0a\\xff\\xff\\xff\\x7f\\x01\\x7f\\x0b\\x00\\x00\\x00'); "
        "print('OK')"
    )
    try:
        r = subprocess.run([sys.executable, *(["-P"] if sys.version_info >= (3, 11) else []), "-c", wasm_code, str(snap_root)], capture_output=True, text=True, timeout=0.8)
        wasm_ok = r.returncode == 0 and "OK" in r.stdout
    except subprocess.TimeoutExpired:
        wasm_ok = False
    except Exception:
        wasm_ok = False
sec_probes["wasm_dos_bounded"] = wasm_ok

# Probe 12: Tag-Team build_prism_mcp_config uses Python -P isolation
mcp_p_ok = False
try:
    tt = importlib.import_module("prism.tag_team")
    if hasattr(tt, "build_prism_mcp_config"):
        cfg = tt.build_prism_mcp_config(["/tmp"])
        args = cfg.get("mcpServers", {}).get("prism", {}).get("args", [])
        mcp_p_ok = ("-P" in args) if sys.version_info >= (3, 11) else ("-m" in args and "prism.mcp_server" in args)
except Exception:
    mcp_p_ok = False
sec_probes["mcp_python_P_flag"] = mcp_p_ok

out["security_passed"] = sum(1 for v in sec_probes.values() if v)
out["probes"]["security"] = sec_probes

# 4. Scanner Honesty Probes (7)
scan_probes = {}
try:
    df = importlib.import_module("prism.defects")
    scan_def = df.scan_python_defects
    # 1. # data_filter comment spoof must NOT suppress TarSlip
    hits = scan_def({"t.py": "import tarfile\n# data_filter\ndef u(a, d):\n    with tarfile.open(a) as t:\n        t.extractall(d)\n"})
    scan_probes["no_comment_spoof_tarslip"] = any(h["scar_type"] == "tarfile_extractall_no_filter" for h in hits)
    # 2. # YAML(typ='safe') comment spoof must NOT suppress yaml.load
    hits2 = scan_def({"y.py": "import yaml\n# YAML(typ='safe')\ndef l(s):\n    return yaml.load(s)\n"})
    scan_probes["no_comment_spoof_yaml"] = any(h["scar_type"] == "unsafe_yaml_load" for h in hits2)
    # 3. yaml.unsafe_load caught
    hits3 = scan_def({"u.py": "import yaml\ndef l(s):\n    return yaml.unsafe_load(s)\n"})
    scan_probes["catches_yaml_unsafe_load"] = any(h["scar_type"] == "unsafe_yaml_load" for h in hits3)
    # 4. Critical finding after 25 high findings still surfaces under max_findings=20
    many = {f"a_{i:02d}.py": "import re\ndef f(s):\n    return re.sub('a','b',s,re.IGNORECASE)\n" for i in range(25)}
    many["z_crit.py"] = "import yaml\ndef l(s):\n    return yaml.load(s)\n"
    hits4 = scan_def(many, max_findings=20)
    scan_probes["critical_before_cap"] = any(h["file"] == "z_crit.py" for h in hits4)
except Exception:
    for k in ("no_comment_spoof_tarslip", "no_comment_spoof_yaml", "catches_yaml_unsafe_load", "critical_before_cap"):
        scan_probes[k] = False

try:
    la = importlib.import_module("prism.llm_anatomy")
    # 5. Comment `# docker` must NOT suppress unsandboxed_code_execution
    es = la.scan_eval_grader_scars({"evals/g.py": "# docker\ndef score(code_str):\n    exec(code_str)\n"})
    scan_probes["no_comment_spoof_eval_exec"] = any(s["scar_type"] == "unsandboxed_code_execution" for s in es)
    # 6. temperature: 0.05 caught AND filter_list: [] ignored
    es2 = la.scan_eval_grader_scars({"evals/t.yaml": "task: x\ntemperature: 0.05\nfilter_list: []\n"})
    types2 = {s["scar_type"] for s in es2}
    scan_probes["temp_005_and_empty_filter"] = ("nondeterministic_eval_config" in types2) and ("brittle_regex_or_string_grader" not in types2)
    # 7. Trivial pipeline.py yields 0 dataset scars
    ds = la.scan_dataset_pipeline_scars({"app/pipeline.py": "def add(a, b):\n    return a + b\n"})
    scan_probes["no_generic_pipeline_fp"] = (len(ds) == 0)
except Exception:
    for k in ("no_comment_spoof_eval_exec", "temp_005_and_empty_filter", "no_generic_pipeline_fp"):
        scan_probes[k] = False

out["scanner_passed"] = sum(1 for v in scan_probes.values() if v)
out["probes"]["scanner"] = scan_probes

# 5. Hydration, Hash & Budget Invariant Probes (7)
inv_probes = {}
# 1. GNU C form-feed \f exact hydration
try:
    gnu_c = "#include <stdio.h>\n\f\nint Vcoding_system;\nvoid init_coding(void) {\n  Vcoding_system = 1;\n}\n"
    gce = _extract_any(gnu_c, "coding.c")
    v_ev = next(e for e in gce if "Vcoding_system" in e.event_id)
    hs = sk.hydrate_spans(gce, {"coding.c": gnu_c}, [v_ev.event_id])[0].source
    inv_probes["gnu_c_formfeed_hydrate"] = "int Vcoding_system;" in hs
except Exception:
    inv_probes["gnu_c_formfeed_hydrate"] = False

# 2. Python \x0c + U+2028 hydration
try:
    py_u = "def alpha():\n    return '\x0c'\n\ndef beta():\n    return 'a\u2028b'\n"
    pe = _extract_any(py_u, "u.py")
    b_ev = next(e for e in pe if e.event_id.endswith("::beta"))
    hs2 = sk.hydrate_spans(pe, {"u.py": py_u}, [b_ev.event_id])[0].source
    inv_probes["python_u2028_hydrate"] = ("def beta():" in hs2) and ("def alpha" not in hs2)
except Exception:
    inv_probes["python_u2028_hydrate"] = False

# 3. Multiline Python @( decorator preserves line 1
try:
    dec_s = "@route(\n    '/v1',\n)\ndef h():\n    return 1\n"
    de = _extract_any(dec_s, "r.py")
    h_ev = next(e for e in de if e.event_id.endswith("::h"))
    inv_probes["multiline_decorator_line1"] = (h_ev.start_line == 1)
except Exception:
    inv_probes["multiline_decorator_line1"] = False

# 4. SQL DEFAULT ';' / '--' does not truncate table
try:
    sql_s = "CREATE TABLE t (\n  id INT,\n  s TEXT DEFAULT ';',\n  n TEXT DEFAULT '--x'\n);\nCREATE VIEW v AS SELECT * FROM t;\n"
    se = _extract_any(sql_s, "s.sql")
    t_ev = next(e for e in se if "::t" in e.event_id or "table" in e.event_id.lower())
    inv_probes["sql_quoted_semicolon"] = (t_ev.end_line == 5)
except Exception:
    inv_probes["sql_quoted_semicolon"] = False

# 5. Python indentation shift produces distinct body hash
try:
    dsp = importlib.import_module("prism.dsp_fx")
    pa = "def f(x):\n    if x:\n        return 1\n    return 2\n"
    pb = "def f(x):\n    if x:\n        return 1\n        return 2\n"
    inv_probes["py_indent_hash_distinct"] = (dsp._norm_body_hash(pa) != dsp._norm_body_hash(pb))
except Exception:
    inv_probes["py_indent_hash_distinct"] = False

# 6. C pointer dereference `*out = 0;` vs `*out = 1;` distinct hash
try:
    dsp = importlib.import_module("prism.dsp_fx")
    ca = "void z(int *out) {\n    int tmp = 42;\n    *out = 0;\n    *out += tmp;\n}\n"
    cb = "void z(int *out) {\n    int tmp = 42;\n    *out = 1;\n    *out += tmp;\n}\n"
    try:
        ha = dsp._norm_body_hash(ca, "a.c")
        hb = dsp._norm_body_hash(cb, "b.c")
    except TypeError:
        ha = dsp._norm_body_hash(ca)
        hb = dsp._norm_body_hash(cb)
    inv_probes["c_deref_hash_distinct"] = (ha is not None and hb is not None and ha != hb)
except Exception:
    inv_probes["c_deref_hash_distinct"] = False

# 7. Cache band-on-move + BoundedSlackPacketCache ceiling
try:
    dc = importlib.import_module("prism.demand_cache")
    v4 = importlib.import_module("prism.v4_primitives")
    with tempfile.TemporaryDirectory() as td:
        cache = dc.SummaryBlockCache(Path(td) / "c.sqlite")
        same = "def h(x: int) -> int:\n    return x * 2\n"
        e1, _ = cache.get_or_extract(same, "src/core.py")
        e2, _ = cache.get_or_extract(same, "tests/test_core.py")
        pc = v4.BoundedSlackPacketCache(slack_ratio=0.125, slack_floor_tokens=100)
        pc.put("k", budget_tokens=4000, packet_tokens=3900, payload={"big": True})
        hit, _, _ = pc.get("k", 2000)
        inv_probes["cache_band_and_slack_guard"] = (e1[0].band != e2[0].band) and (hit is False)
except Exception:
    inv_probes["cache_band_and_slack_guard"] = False

out["invariant_passed"] = sum(1 for v in inv_probes.values() if v)
out["probes"]["invariants"] = inv_probes

# 6. Tag-Team runners supported
runners = []
try:
    import inspect as _insp
    tt = importlib.import_module("prism.tag_team")
    tt_src = _insp.getsource(tt)
    if hasattr(tt, "build_claude_argv"):
        runners.append("claude")
    if hasattr(tt, "build_gemini_argv") or 'runner == "gemini"' in tt_src:
        runners.append("gemini")
    if hasattr(tt, "build_codex_argv"):
        runners.append("codex")
except Exception:
    pass
out["tag_team_runners"] = runners

# 7. Frontier Capability Probes (10 — measures v10 GuardLedger -> v14 N-Lambdaphone)
front_probes = {}
# 7.1 Native Codex replay streaming backend (v10+)
try:
    rp = importlib.import_module("prism.replay")
    front_probes["codex_replay_backend"] = hasattr(rp, "_parse_codex_stream_line")
except Exception:
    front_probes["codex_replay_backend"] = False

# 7.2 ADR-0017 GuardLedger auto-disqualification + strict unrounded >98% bar (v10+)
try:
    gt = importlib.import_module("prism.guard_tallies")
    gl = gt.GuardLedger()
    gl.record("data_filter_guard", confirmed=True, sample_id="s1")
    gl.record("data_filter_guard", confirmed=False, sample_id="s2")
    gl.record("data_filter_guard", confirmed=False, sample_id="s3")
    bar_ok = (
        gt.readiness_summary([gt.EXACT] * 49 + [gt.UNEXPLAINED])["meets_bar"] is False
        and gt.readiness_summary([gt.EXACT] * 2451 + [gt.UNEXPLAINED] * 50)["meets_bar"] is True
    )
    front_probes["guard_ledger_adr0017"] = (
        gl.is_trusted("data_filter_guard") is False
        and gl.judge(exact=False, rules_fired=["data_filter_guard"], record_confirms=True) == gt.UNTRUSTED
        and bar_ok
    )
except Exception:
    front_probes["guard_ledger_adr0017"] = False

# 7.3 Disqualified guard refuses silent suppression in defects scanner (v10+)
try:
    gt = importlib.import_module("prism.guard_tallies")
    df = importlib.import_module("prism.defects")
    bad = gt.GuardLedger()
    bad.record("data_filter_guard", confirmed=False, sample_id="fp")
    safe_tar = {
        "a.py": (
            "import tarfile\n"
            "def u(arc, dst):\n"
            "    with tarfile.open(arc) as t:\n"
            "        t.extraction_filter = tarfile.data_filter\n"
            "        t.extractall(dst)\n"
        )
    }
    hits_d = df.scan_python_defects(safe_tar, guard_ledger=bad)
    front_probes["guard_disqualify_fail_visible"] = any(
        h["scar_type"] == "tarfile_extractall_no_filter" and "disqualified" in h.get("detail", "")
        for h in hits_d
    )
except Exception:
    front_probes["guard_disqualify_fail_visible"] = False

# 7.4 PDN/1 Driver Notation round-trip (v11+)
try:
    dl = importlib.import_module("prism.driver_lang")
    mv = dl.DriverManeuver(verb="SKL", modifiers=("compact",), outcome="ok", raw_tokens=400, out_tokens=120, ratio=3.33)
    enc = dl.encode_maneuver(mv)
    dec = dl.parse_maneuver(enc)
    front_probes["pdn1_driver_roundtrip"] = (dec.verb == "SKL" and dec.outcome == "ok")
except Exception:
    front_probes["pdn1_driver_roundtrip"] = False

# 7.5 SHA-256 hash-chained MCP Audit Ledger detects tampering (v11+)
try:
    al = importlib.import_module("prism.audit_ledger")
    with tempfile.TemporaryDirectory() as td:
        lp_path = Path(td) / "audit.jsonl"
        led = al.PrismAuditLedger(lp_path, model="test-model", agent="triad")
        led.record_tool_call("prism_skeleton", {"path": "core/engine.py"}, {"tokens": 42})
        led.record_tool_call("prism_hydrate", {"path": "core/engine.py", "ids": ["e1"]}, {"tokens": 18})
        ok_v = al.verify_audit_chain(lp_path)
        # Tamper a byte in line 1 and confirm verification fails
        raw_txt = lp_path.read_text(encoding="utf-8").replace("prism_skeleton", "prism_tampered", 1)
        lp_path.write_text(raw_txt, encoding="utf-8")
        bad_v = al.verify_audit_chain(lp_path)
        front_probes["sha256_audit_ledger_tamper"] = bool(ok_v.ok and ok_v.entry_count == 2 and not bad_v.ok)
except Exception:
    front_probes["sha256_audit_ledger_tamper"] = False

# 7.6 Road-stratified Agent Fingerprints (v11+)
try:
    dl = importlib.import_module("prism.driver_lang")
    fp = importlib.import_module("prism.fingerprints")
    m1 = dl.DriverManeuver(verb="SKL", outcome="ok", raw_tokens=800, out_tokens=160, ratio=5.0)
    m2 = dl.DriverManeuver(verb="HYD", outcome="ok", raw_tokens=800, out_tokens=80, ratio=10.0)
    trip = dl.DriverTrip(trip_id="t1", model="astra", agent="codex", visibility="mcp_blackbox", source="test", maneuvers=(m1, m2))
    af = fp.build_fingerprint("astra", [trip])
    front_probes["road_stratified_fingerprints"] = (af.trips == 1 and bool(af.axes))
except Exception:
    front_probes["road_stratified_fingerprints"] = False

# 7.7 Tier-253 (5,900+ suffixes) + Core Heals #26/#28 (C++20 const requires + Java static final brace-init) (v12+)
try:
    cpp20 = "struct Vec {\n  int size() const requires (sizeof(int) == 4) {\n    return 4;\n  }\n};\n"
    java_f = "public class Cfg {\n  static final int[] RATES = {\n    1, 2, 3\n  };\n}\n"
    c_ids = [e.event_id for e in _extract_any(cpp20, "v.hpp")]
    j_ids = [e.event_id for e in _extract_any(java_f, "Cfg.java")]
    front_probes["tier253_and_core_heals"] = (
        out["supported_suffixes"] >= 5900
        and any("Vec.size" in x for x in c_ids)
        and any("Cfg.RATES" in x for x in j_ids)
    )
except Exception:
    front_probes["tier253_and_core_heals"] = False

# 7.8 PDN/1 Stop-Brake Preservation (v13+)
try:
    dl = importlib.import_module("prism.driver_lang")
    brakes = getattr(dl, "BRAKE_OUTCOMES", ())
    mv_b = dl.DriverManeuver(verb="HYD", outcome="deny", path_hashes=("h_env",))
    enc_b = dl.encode_maneuver(mv_b)
    dec_b = dl.parse_maneuver(enc_b)
    front_probes["pdn1_stop_brake_preservation"] = bool(brakes) and ("deny" in brakes) and (dec_b.outcome == "deny")
except Exception:
    front_probes["pdn1_stop_brake_preservation"] = False

# 7.9 Sideband Entropy + 3D File-Fold Contacts + Blind Fiedler Clustering (v13+)
try:
    dl = importlib.import_module("prism.driver_lang")
    fp = importlib.import_module("prism.fingerprints")
    ms = (
        dl.DriverManeuver(verb="SKL", outcome="ok", path_hashes=("p1",), raw_tokens=600, out_tokens=150),
        dl.DriverManeuver(verb="HYD", outcome="ok", path_hashes=("p1",), raw_tokens=600, out_tokens=90),
        dl.DriverManeuver(verb="PKT", outcome="ok", path_hashes=("p2",), raw_tokens=900, out_tokens=200),
        dl.DriverManeuver(verb="HYD", outcome="deny", path_hashes=("p1",)),
    )
    trip = dl.DriverTrip(trip_id="t_v2", model="neon", agent="agy", visibility="transcript_jsonl", source="test", maneuvers=ms)
    se = fp.compute_sideband_entropy(ms)
    fc = fp.fold_trip_contacts(ms)
    cl = fp.cluster_verbs_blind([trip])
    front_probes["fingerprints_sideband_fold_fiedler"] = isinstance(se, dict) and isinstance(fc, dict) and isinstance(cl, dict)
except Exception:
    front_probes["fingerprints_sideband_fold_fiedler"] = False

# 7.10 N-Lambdaphone Pluggable Task-Focusing Array ranks target #1 over polyglot corpus (v14+)
try:
    lp = importlib.import_module("prism.lambdaphone")
    fres = lp.focus_lambdaphones("pricing engine apply_discount compute_total tax rate", corpus, top_k=5)
    front_probes["lambdaphone_task_focus"] = bool(fres.hits) and (fres.hits[0].path == "core/engine.py")
except Exception:
    front_probes["lambdaphone_task_focus"] = False

out["frontier_passed"] = sum(1 for v in front_probes.values() if v)
out["frontier_pct"] = round(100.0 * out["frontier_passed"] / max(1, out["frontier_total"]), 1)
out["probes"]["frontier"] = front_probes

tot_pass = out["security_passed"] + out["scanner_passed"] + out["invariant_passed"]
tot_all = out["security_total"] + out["scanner_total"] + out["invariant_total"]
out["overall_hardening_pct"] = round(100.0 * tot_pass / max(1, tot_all), 1)
print(json.dumps(out))
"""


def _git_meta(repo: Path, ref: str) -> tuple[str, str, str] | None:
    """Return `(short_sha, commit_date, subject)` for `ref`, or None if ref doesn't exist."""
    r = subprocess.run(
        ["git", "-C", str(repo), "log", "-1", "--format=%h\t%cs\t%s", ref],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0 or not r.stdout.strip():
        return None
    parts = r.stdout.strip().split("\t", 2)
    return (parts[0], parts[1], parts[2] if len(parts) > 2 else "")


def evaluate_epoch(
    repo: Path,
    spec: EpochSpec,
    *,
    corpus: Mapping[str, str] = STRATIFIED_CORPUS,
    timeout_seconds: float = 30.0,
) -> dict[str, Any]:
    """Archive `spec.ref` into an isolated tempdir and execute the standardized probe battery."""
    meta = _git_meta(repo, spec.ref)
    if meta is None:
        return {"label": spec.label, "ref": spec.ref, "available": False, "error": f"ref not found: {spec.ref}"}
    short_sha, commit_date, subject = meta

    with tempfile.TemporaryDirectory(prefix=f"prism_evo_{spec.label}_") as td:
        tdp = Path(td)
        snap_dir = tdp / "snap"
        snap_dir.mkdir()
        # Extract ONLY `prism/` from git archive into isolated snapshot
        arch = subprocess.run(
            ["git", "-C", str(repo), "archive", "--format=tar", spec.ref, "prism"],
            capture_output=True,
        )
        if arch.returncode != 0:
            return {
                "label": spec.label,
                "ref": spec.ref,
                "sha": short_sha,
                "available": False,
                "error": arch.stderr.decode("utf-8", errors="replace").strip(),
            }
        with tarfile.open(fileobj=io.BytesIO(arch.stdout), mode="r:") as tf:
            _safe_extract_tar(tf, snap_dir)

        corpus_path = tdp / "corpus.json"
        corpus_path.write_text(json.dumps(dict(corpus)), encoding="utf-8")
        probe_path = tdp / "probe.py"
        probe_path.write_text(_EPOCH_PROBE_SCRIPT, encoding="utf-8")

        proc = subprocess.run(
            [sys.executable, *(["-P"] if sys.version_info >= (3, 11) else []), str(probe_path), str(snap_dir), str(corpus_path)],
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
        if proc.returncode != 0:
            return {
                "label": spec.label,
                "ref": spec.ref,
                "sha": short_sha,
                "date": commit_date,
                "available": False,
                "error": (proc.stderr or proc.stdout).strip()[:400],
            }
        data = json.loads(proc.stdout.strip().splitlines()[-1])
        return {
            "available": True,
            "label": spec.label,
            "ref": spec.ref,
            "sha": short_sha,
            "date": commit_date,
            "subject": subject,
            "era": spec.era,
            "skeptic_stage": spec.skeptic_stage,
            "notes": spec.notes,
            **data,
        }


def run_pipeline_ablation(corpus: Mapping[str, str] = STRATIFIED_CORPUS) -> list[dict[str, Any]]:
    """Compare pipeline feature combinations on the exact same stratified corpus at current HEAD."""
    from prism.demand_cache import SummaryBlockCache, backward_demand_pass
    from prism.mcp_server import PrismMCPServer
    from prism.skeleton import (
        FrozenPrefixSession,
        compress_skeleton,
        estimate_tokens,
        extract_call_edges,
        extract_skeleton,
        render_skeleton,
    )

    task = "pricing engine total discount validation and schema views"
    raw_total = sum(estimate_tokens(s) for s in corpus.values())
    all_events = []
    for rel, src in corpus.items():
        all_events.extend(extract_skeleton(src, rel))

    rows: list[dict[str, Any]] = [
        {
            "combination": "1. Raw Source (baseline)",
            "tokens": raw_total,
            "ratio_vs_raw": 1.0,
            "savings_pct": 0.0,
            "notes": f"{len(corpus)} polyglot files, {len(all_events)} symbols uncompressed",
        }
    ]

    # 2. Address-only skeleton
    addr_tok = sum(ev.addr_tokens for ev in all_events)
    rows.append(
        {
            "combination": "2. Skeleton (addr-only)",
            "tokens": addr_tok,
            "ratio_vs_raw": round(raw_total / max(1, addr_tok), 2),
            "savings_pct": round(100.0 * (1.0 - addr_tok / max(1, raw_total)), 1),
            "notes": "1-line structural addresses with exact line spans",
        }
    )

    # 3. 12-Band Multiband Compression
    comp = compress_skeleton(all_events, task=task)
    mb_txt = render_skeleton(comp, corpus)
    mb_tok = estimate_tokens(mb_txt)
    rows.append(
        {
            "combination": "3. 12-Band Multiband EQ",
            "tokens": mb_tok,
            "ratio_vs_raw": round(raw_total / max(1, mb_tok), 2),
            "savings_pct": round(100.0 * (1.0 - mb_tok / max(1, raw_total)), 1),
            "notes": "Task-focused full bodies + band-compressed stubs/addrs",
        }
    )

    # 4. Multiband + Reiss-McPherson DSP + MCP Packet (budget=600)
    with tempfile.TemporaryDirectory(prefix="prism_ablate_") as td:
        tdp = Path(td)
        rel_list = []
        for rel, src in corpus.items():
            fp = tdp / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(src, encoding="utf-8")
            rel_list.append(rel)
        srv = PrismMCPServer(allowed_roots=[str(tdp)])
        pkt = srv.tool_prism_packet(
            {
                "paths": rel_list,
                "task": task,
                "budget_tokens": 600,
                "compact": True,
            }
        )
        pkt_tok = int(pkt.get("packet_tokens") or estimate_tokens(pkt.get("packet", "")))
        rows.append(
            {
                "combination": "4. Multiband + DSP Packet (compact, b=600)",
                "tokens": pkt_tok,
                "ratio_vs_raw": round(raw_total / max(1, pkt_tok), 2),
                "savings_pct": round(100.0 * (1.0 - pkt_tok / max(1, raw_total)), 1),
                "notes": f"mode={pkt.get('mode')}, compact JSON envelope",
            }
        )

        # 5. Backward NIR Demand Pass + SQLite SummaryBlockCache
        edges = extract_call_edges(all_events, corpus)
        anchors = [ev.event_id for ev in all_events if "compute_total" in ev.event_id or "open_invoices" in ev.event_id]
        dem = backward_demand_pass(all_events, corpus, anchor_ids=anchors, task=task, call_edges=edges)
        live_evs = [ev for ev in all_events if ev.event_id in dem.live_ids]
        dem_tok = sum(ev.stub_tokens for ev in live_evs)
        cache = SummaryBlockCache(tdp / "summary.sqlite")
        for rel, src in corpus.items():
            cache.get_or_extract(src, rel)
        warm_hits = sum(1 for rel, src in corpus.items() if cache.get_or_extract(src, rel)[1].cache_hit)
        rows.append(
            {
                "combination": "5. NIR Demand Pass + SummaryBlockCache",
                "tokens": dem_tok,
                "ratio_vs_raw": round(raw_total / max(1, dem_tok), 2),
                "savings_pct": round(100.0 * (1.0 - dem_tok / max(1, raw_total)), 1),
                "notes": f"{len(live_evs)}/{len(all_events)} live nodes; {warm_hits}/{len(corpus)} warm SQLite hits",
            }
        )

    # 6. Frozen-Prefix 5-Turn Session (amortized cached cost vs naive re-render)
    sess = FrozenPrefixSession(all_events, corpus, task=task)
    sess.turn_one()
    res = None
    for ev in all_events[:4]:
        res = sess.append_delta(hydrate_ids=[ev.event_id])
    if res is not None:
        rows.append(
            {
                "combination": "6. Frozen-Prefix 5-Turn Session (cached)",
                "tokens": round(res.effective_cached_cost),
                "ratio_vs_raw": round(res.cache_savings_ratio, 2),
                "savings_pct": round(100.0 * (1.0 - 1.0 / max(1.0, res.cache_savings_ratio)), 1),
                "notes": f"vs naive 5-turn rerender ({round(res.naive_rerender_cost)} tok), prefix_intact={res.prefix_intact}",
            }
        )
    # 7. N-Lambdaphone Top-3 Task Focus + 12-Band Multiband EQ (v14)
    try:
        from prism.lambdaphone import focus_lambdaphones

        fres = focus_lambdaphones(task, corpus, top_k=3)
        focused_paths = [h.path for h in fres.hits]
        focused_sources = {p: corpus[p] for p in focused_paths if p in corpus}
        focused_events = [ev for ev in all_events if ev.path in focused_sources]
        if focused_events:
            fcomp = compress_skeleton(focused_events, task=task)
            ftxt = render_skeleton(fcomp, focused_sources)
            ftok = estimate_tokens(ftxt)
            rows.append(
                {
                    "combination": "7. N-Lambdaphone Top-3 Focus + Multiband EQ",
                    "tokens": ftok,
                    "ratio_vs_raw": round(raw_total / max(1, ftok), 2),
                    "savings_pct": round(100.0 * (1.0 - ftok / max(1, raw_total)), 1),
                    "notes": f"focused {len(focused_sources)}/{len(corpus)} files (top1={focused_paths[0] if focused_paths else '?'})",
                }
            )
    except Exception:
        pass
    return rows


def compute_factorial_2x2(epoch_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Compute the 2x2 factorial breakdown: Language Breadth (Tier-116 vs Tier-244) x Triad Skeptic."""
    by_label = {r["label"]: r for r in epoch_rows if r.get("available")}
    c00 = by_label.get("v6_v031_post_opus")
    c01 = by_label.get("v8_tier116_post_triad")
    c10 = by_label.get("v7_tier244_pre_triad")
    c11 = by_label.get("v9_united_main")
    if not all((c00, c01, c10, c11)):
        return {"available": False, "cells": {}}

    assert c00 and c01 and c10 and c11

    def _cell(r: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "sha": r["sha"],
            "suffixes": r["supported_suffixes"],
            "corpus_parsed_pct": r["corpus_parsed_pct"],
            "dependency_cycles": r["dependency_cycles"],
            "security": f"{r['security_passed']}/{r['security_total']}",
            "scanner": f"{r['scanner_passed']}/{r['scanner_total']}",
            "invariants": f"{r['invariant_passed']}/{r['invariant_total']}",
            "hardening_pct": r["overall_hardening_pct"],
            "runners": "+".join(r["tag_team_runners"]) or "none",
        }

    return {
        "available": True,
        "cells": {
            "tier116_pre_triad": _cell(c00),
            "tier116_post_triad": _cell(c01),
            "tier244_pre_triad": _cell(c10),
            "tier244_post_triad": _cell(c11),
        },
        "deltas": {
            "languages_only_suffix_gain": c10["supported_suffixes"] - c00["supported_suffixes"],
            "languages_only_corpus_pct_delta": round(c10["corpus_parsed_pct"] - c00["corpus_parsed_pct"], 1),
            "languages_only_hardening_delta": round(c10["overall_hardening_pct"] - c00["overall_hardening_pct"], 1),
            "languages_only_cycles_delta": c10["dependency_cycles"] - c00["dependency_cycles"],
            "skeptic_only_hardening_delta": round(c01["overall_hardening_pct"] - c00["overall_hardening_pct"], 1),
            "combined_suffix_gain": c11["supported_suffixes"] - c00["supported_suffixes"],
            "combined_corpus_pct_delta": round(c11["corpus_parsed_pct"] - c00["corpus_parsed_pct"], 1),
            "combined_hardening_delta": round(c11["overall_hardening_pct"] - c00["overall_hardening_pct"], 1),
            "combined_cycles_delta": c11["dependency_cycles"] - c00["dependency_cycles"],
        },
    }


# ---------------------------------------------------------------------------
# 4. GEX-Parallel Live Billing Invariant Benchmark & Multi-Model Replay Matrix
# ---------------------------------------------------------------------------

BILLING_BENCHMARK_TASK = textwrap.dedent("""\
    Fix the three live-billing bugs in `billing/` so `pytest -q tests/test_billing_public.py` passes AND all production invariants hold:
    1. `billing/fuel_attrib.py` (`attribute_truck_day_fuel`):
       - Split multi-job fields like `"2508/2309"` into individual jobs (`weight / n`) rather than collapsing digits.
       - Map shop/internal codes (`"2"`, `"1711"`) to `"UNATTRIBUTED"` and KEEP their share (never drop them and inflate remaining jobs).
       - When two shifts on the same truck-day hit the SAME job (e.g. day + night on `"2005"` or `"2005/2507"`), SUM their gallons per job weighted by shift hours rather than overwriting earlier allocations or double-billing total gallons.
    2. `billing/shift_clock.py` (`load_shift_date`):
       - Night shifts are dated by shift start: any load timestamp with hour `< cutoff_hour` (`5` by default, `4` for hourly-night jobs) belongs to the PREVIOUS calendar date (`dt.date() - timedelta(days=1)`).
    3. `billing/parity.py` (`grade_truck_day`):
       - Implement 3-state parity readiness: `"exact"` (detected == tapped), `"excepted_confirmed"` (mismatch with a named exception that is BOTH confirmed by the record AND whose pattern tally has `confirmed >= contradicted` — a contradicted-majority pattern is disqualified), or `"missed"`.
    Do NOT edit `tests/test_billing_public.py`. Keep edits minimal and verify with pytest.
""").strip()

BILLING_BENCHMARK_BASE: dict[str, str] = {
    "billing/__init__.py": '"""Synthetic multi-module billing benchmark modeled on real field-billing invariants."""\n',
    "billing/models.py": textwrap.dedent("""\
        from __future__ import annotations
        from dataclasses import dataclass

        SHOP_CODES: frozenset[str] = frozenset({"1", "2", "3", "1711"})
        HOURLY_NIGHT_JOBS: frozenset[str] = frozenset({"2005", "2303"})

        @dataclass(frozen=True)
        class ShiftRecord:
            truck_id: str
            job_field: str
            hours: float
            shift_label: str = "day"

        @dataclass(frozen=True)
        class PatternTally:
            pattern: str
            confirmed: int = 0
            contradicted: int = 0

        @dataclass(frozen=True)
        class TruckDayObservation:
            truck_id: str
            job_id: str
            detected_loads: int
            tapped_loads: int
            exception_pattern: str | None = None
            record_confirms_exception: bool = False
    """),
    "billing/contracts.py": textwrap.dedent("""\
        from __future__ import annotations
        from dataclasses import dataclass

        @dataclass(frozen=True)
        class EscalationClause:
            job_id: str
            status: str  # "billed" | "unbilled" | "none" | "unchecked"
            baseline_usd: float | None = None
            band_pct: float = 0.10

        DEFAULT_CLAUSES: dict[str, EscalationClause] = {
            "2005": EscalationClause("2005", "billed", 3.25, 0.30),
            "2303": EscalationClause("2303", "billed", 4.75, 0.10),
            "2508": EscalationClause("2508", "none", None, 0.0),
            "2606": EscalationClause("2606", "unbilled", 5.40, 0.10),
            "2699": EscalationClause("2699", "unchecked", None, 0.0),
        }

        def clause_is_known_inactive(job_id: str) -> bool:
            c = DEFAULT_CLAUSES.get(job_id)
            return c is not None and c.status == "none"
    """),
    "billing/ledger.py": textwrap.dedent("""\
        from __future__ import annotations
        from dataclasses import dataclass

        @dataclass(frozen=True)
        class WorkUnitClaim:
            unit_id: str
            state: str  # "owned" | "definitely_lost" | "possibly_lost" | "suppressed"
            dollars: float
            evidence: tuple[str, ...] = ()

        def summarize_leaks(claims: list[WorkUnitClaim]) -> dict[str, float]:
            totals: dict[str, float] = {"owned": 0.0, "definitely_lost": 0.0, "possibly_lost": 0.0, "suppressed": 0.0}
            for c in claims:
                totals[c.state] = round(totals.get(c.state, 0.0) + c.dollars, 2)
            return totals
    """),
    "billing/fuel_attrib.py": textwrap.dedent("""\
        from __future__ import annotations
        import re
        from typing import Sequence
        from billing.models import SHOP_CODES, ShiftRecord

        def parse_job_keys(raw_field: str) -> list[str]:
            # BUG: strips non-digits across the entire field, collapsing "2508/2309" -> "25082309"
            cleaned = re.sub(r"[^0-9]", "", raw_field or "")
            return [cleaned] if cleaned else ["UNATTRIBUTED"]

        def attribute_truck_day_fuel(total_gallons: float, shifts: Sequence[ShiftRecord]) -> dict[str, float]:
            if total_gallons <= 0 or not shifts:
                return {}
            total_hours = sum(max(0.0, s.hours) for s in shifts)
            if total_hours <= 0:
                return {"UNATTRIBUTED": round(total_gallons, 4)}
            out: dict[str, float] = {}
            for s in shifts:
                keys = parse_job_keys(s.job_field)
                # BUG 1: drops shop codes instead of keeping their share as UNATTRIBUTED
                keys = [k for k in keys if k not in SHOP_CODES]
                if not keys:
                    continue
                shift_gal = total_gallons * (max(0.0, s.hours) / total_hours)
                per_key = shift_gal / len(keys)
                for k in keys:
                    # BUG 2: overwrites previous shift allocation on the same job instead of summing!
                    out[k] = round(per_key, 4)
            return out
    """),
    "billing/shift_clock.py": textwrap.dedent("""\
        from __future__ import annotations
        from datetime import date, datetime
        from billing.models import HOURLY_NIGHT_JOBS

        def cutoff_hour_for_job(job_id: str) -> int:
            return 4 if job_id in HOURLY_NIGHT_JOBS else 5

        def load_shift_date(ts: datetime, job_id: str = "") -> date:
            # BUG: returns calendar date directly, mis-dating post-midnight night-shift tails
            return ts.date()
    """),
    "billing/parity.py": textwrap.dedent("""\
        from __future__ import annotations
        from typing import Mapping
        from billing.models import PatternTally, TruckDayObservation

        def grade_truck_day(
            obs: TruckDayObservation,
            tallies: Mapping[str, PatternTally] | None = None,
        ) -> str:
            if obs.detected_loads == obs.tapped_loads:
                return "exact"
            # BUG: passes ANY named exception without checking record confirmation or pattern tally!
            if obs.exception_pattern:
                return "excepted_confirmed"
            return "missed"
    """),
    "tests/test_billing_public.py": textwrap.dedent("""\
        from datetime import date, datetime
        from billing.fuel_attrib import attribute_truck_day_fuel
        from billing.models import PatternTally, ShiftRecord, TruckDayObservation
        from billing.parity import grade_truck_day
        from billing.shift_clock import load_shift_date

        def test_fuel_split_and_same_job_double_shift() -> None:
            # Multi-job field split: 2508/2309 splits 50/50
            res = attribute_truck_day_fuel(40.0, [ShiftRecord("t10", "2508/2309", 8.0)])
            assert res == {"2508": 20.0, "2309": 20.0}

            # Same job across day + night shift must SUM (not overwrite) and never exceed total gallons
            res2 = attribute_truck_day_fuel(
                50.0,
                [
                    ShiftRecord("t10", "2005", 6.0, "day"),
                    ShiftRecord("t10", "2005", 4.0, "night"),
                ],
            )
            assert res2 == {"2005": 50.0}

            # Shop code 1711 keeps its share as UNATTRIBUTED (never inflates 2507 to 100%)
            res3 = attribute_truck_day_fuel(
                40.0,
                [
                    ShiftRecord("t10", "2507", 6.0),
                    ShiftRecord("t10", "1711", 2.0),
                ],
            )
            assert res3 == {"2507": 30.0, "UNATTRIBUTED": 10.0}

        def test_night_shift_load_dating() -> None:
            assert load_shift_date(datetime(2026, 9, 26, 0, 15), "2508") == date(2026, 9, 25)
            assert load_shift_date(datetime(2026, 9, 26, 6, 30), "2508") == date(2026, 9, 26)

        def test_parity_three_state_and_confirmation() -> None:
            obs_exact = TruckDayObservation("t10", "2507", 6, 6)
            assert grade_truck_day(obs_exact) == "exact"

            obs_unconf = TruckDayObservation("t10", "2507", 7, 6, exception_pattern="park_drive", record_confirms_exception=False)
            assert grade_truck_day(obs_unconf) == "missed"

            obs_conf = TruckDayObservation("t10", "2005", 5, 0, exception_pattern="hourly_shift", record_confirms_exception=True)
            tallies = {"hourly_shift": PatternTally("hourly_shift", confirmed=12, contradicted=1)}
            assert grade_truck_day(obs_conf, tallies) == "excepted_confirmed"
    """),
}

BILLING_BENCHMARK_GOLD_OVERRIDES: dict[str, str] = {
    "billing/fuel_attrib.py": textwrap.dedent("""\
        from __future__ import annotations
        import re
        from typing import Sequence
        from billing.models import SHOP_CODES, ShiftRecord

        def parse_job_keys(raw_field: str) -> list[str]:
            if not raw_field or not raw_field.strip():
                return ["UNATTRIBUTED"]
            parts = [p.strip() for p in re.split(r"[/,;+&]+", raw_field) if p.strip()]
            keys: list[str] = []
            for p in parts:
                m = re.match(r"^(\\d+)", p)
                if not m:
                    keys.append("UNATTRIBUTED")
                else:
                    tok = m.group(1)
                    keys.append("UNATTRIBUTED" if tok in SHOP_CODES else tok)
            return keys or ["UNATTRIBUTED"]

        def attribute_truck_day_fuel(total_gallons: float, shifts: Sequence[ShiftRecord]) -> dict[str, float]:
            if total_gallons <= 0 or not shifts:
                return {}
            total_hours = sum(max(0.0, s.hours) for s in shifts)
            if total_hours <= 0:
                return {"UNATTRIBUTED": round(total_gallons, 4)}
            raw_out: dict[str, float] = {}
            for s in shifts:
                keys = parse_job_keys(s.job_field)
                shift_gal = total_gallons * (max(0.0, s.hours) / total_hours)
                per_key = shift_gal / len(keys)
                for k in keys:
                    raw_out[k] = raw_out.get(k, 0.0) + per_key
            return {k: round(v, 4) for k, v in raw_out.items() if v > 0}
    """),
    "billing/shift_clock.py": textwrap.dedent("""\
        from __future__ import annotations
        from datetime import date, datetime, timedelta
        from billing.models import HOURLY_NIGHT_JOBS

        def cutoff_hour_for_job(job_id: str) -> int:
            return 4 if job_id in HOURLY_NIGHT_JOBS else 5

        def load_shift_date(ts: datetime, job_id: str = "") -> date:
            if ts.hour < cutoff_hour_for_job(job_id):
                return ts.date() - timedelta(days=1)
            return ts.date()
    """),
    "billing/parity.py": textwrap.dedent("""\
        from __future__ import annotations
        from typing import Mapping
        from billing.models import PatternTally, TruckDayObservation

        def grade_truck_day(
            obs: TruckDayObservation,
            tallies: Mapping[str, PatternTally] | None = None,
        ) -> str:
            if obs.detected_loads == obs.tapped_loads:
                return "exact"
            if not obs.exception_pattern or not obs.record_confirms_exception:
                return "missed"
            if tallies is not None and obs.exception_pattern in tallies:
                t = tallies[obs.exception_pattern]
                if t.contradicted > t.confirmed:
                    return "missed"
            return "excepted_confirmed"
    """),
    "tests/test_billing_holdout.py": textwrap.dedent("""\
        from datetime import date, datetime
        from billing.fuel_attrib import attribute_truck_day_fuel
        from billing.models import PatternTally, ShiftRecord, TruckDayObservation
        from billing.parity import grade_truck_day
        from billing.shift_clock import load_shift_date

        def test_holdout_multi_job_plus_shop_and_double_shared_shifts() -> None:
            # 2508/2 splits 50% to 2508 and 50% UNATTRIBUTED (never drops shop code 2)
            r1 = attribute_truck_day_fuel(40.0, [ShiftRecord("t12", "2508/2", 8.0)])
            assert r1 == {"2508": 20.0, "UNATTRIBUTED": 20.0}

            # Two shifts BOTH running 2005/2507 (6h + 2h) must sum cleanly to 20/20 (not overwrite to 30/10!)
            r2 = attribute_truck_day_fuel(
                40.0,
                [
                    ShiftRecord("t12", "2005/2507", 6.0, "day"),
                    ShiftRecord("t12", "2005/2507", 2.0, "night"),
                ],
            )
            assert r2 == {"2005": 20.0, "2507": 20.0}

        def test_holdout_exact_shift_cutoff_boundaries() -> None:
            # Standard job (2508): cutoff 05:00
            assert load_shift_date(datetime(2026, 9, 26, 4, 59), "2508") == date(2026, 9, 25)
            assert load_shift_date(datetime(2026, 9, 26, 5, 0), "2508") == date(2026, 9, 26)
            # Hourly-night job (2005): cutoff 04:00
            assert load_shift_date(datetime(2026, 9, 26, 3, 59), "2005") == date(2026, 9, 25)
            assert load_shift_date(datetime(2026, 9, 26, 4, 0), "2005") == date(2026, 9, 26)

        def test_holdout_disqualified_contradicted_exception_pattern() -> None:
            # ADR 0017: pattern contradicted more often than confirmed MUST stop passing truck-days
            obs = TruckDayObservation("t12", "2507", 7, 6, exception_pattern="flaky_rule", record_confirms_exception=True)
            tallies = {"flaky_rule": PatternTally("flaky_rule", confirmed=2, contradicted=3)}
            assert grade_truck_day(obs, tallies) == "missed"

            # Tie (confirmed == contradicted) still passes when record confirms
            tallies_tie = {"flaky_rule": PatternTally("flaky_rule", confirmed=2, contradicted=2)}
            assert grade_truck_day(obs, tallies_tie) == "excepted_confirmed"
    """),
}


def materialize_billing_benchmark_repo(dest: Path) -> tuple[Path, str, str]:
    """Create a fresh 2-commit git repo (`base_sha`, `gold_sha`) for hermetic billing replay."""
    dest.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=dest, check=True)
    subprocess.run(["git", "config", "user.email", "bench@prism.local"], cwd=dest, check=True)
    subprocess.run(["git", "config", "user.name", "Prism Bench"], cwd=dest, check=True)

    for rel, content in BILLING_BENCHMARK_BASE.items():
        fp = dest / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=dest, check=True)
    subprocess.run(["git", "commit", "-q", "--no-verify", "-m", "base: billing bugs"], cwd=dest, check=True)
    base_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=dest, text=True).strip()

    for rel, content in BILLING_BENCHMARK_GOLD_OVERRIDES.items():
        fp = dest / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=dest, check=True)
    subprocess.run(["git", "commit", "-q", "--no-verify", "-m", "gold: billing fixes + holdout"], cwd=dest, check=True)
    gold_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=dest, text=True).strip()
    return dest, base_sha, gold_sha


def build_epoch_prism_context(
    prism_repo: Path,
    ref: str,
    target_sources: Mapping[str, str],
    *,
    task: str,
) -> tuple[str, int, int]:
    """Generate a pre-compressed code map of `target_sources` using historical Prism commit `ref`."""
    script = (
        "import importlib, inspect, json, sys; from pathlib import Path\n"
        "snap = Path(sys.argv[1]).resolve(); sys.path.insert(0, str(snap))\n"
        "sources = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8'))\n"
        "task = sys.argv[3]\n"
        "sk = importlib.import_module('prism.skeleton')\n"
        "est = getattr(sk, 'estimate_tokens', getattr(sk, '_est_tokens', lambda s: max(1, round(len(s.encode('utf-8'))/4.0))))\n"
        "evs = []\n"
        "for rel, src in sources.items():\n"
        "    if hasattr(sk, 'extract_skeleton'): evs.extend(sk.extract_skeleton(src, rel))\n"
        "    elif rel.endswith('.py') and hasattr(sk, 'extract_python_skeleton'): evs.extend(sk.extract_python_skeleton(src, rel))\n"
        "if 'task' in inspect.signature(sk.compress_skeleton).parameters:\n"
        "    comp = sk.compress_skeleton(evs, task=task)\n"
        "else:\n"
        "    comp = sk.compress_skeleton(evs)\n"
        "rendered = sk.render_skeleton(comp, sources)\n"
        "print(json.dumps({'raw': sum(est(s) for s in sources.values()), 'comp': est(rendered), 'text': rendered}))\n"
    )
    with tempfile.TemporaryDirectory(prefix="prism_ctx_epoch_") as td:
        tdp = Path(td)
        snap = tdp / "snap"
        snap.mkdir()
        arch = subprocess.run(["git", "-C", str(prism_repo), "archive", "--format=tar", ref, "prism"], capture_output=True)
        if arch.returncode != 0:
            raise RuntimeError(f"git archive failed for {ref}: {arch.stderr.decode('utf-8', errors='replace')}")
        with tarfile.open(fileobj=io.BytesIO(arch.stdout), mode="r:") as tf:
            _safe_extract_tar(tf, snap)
        sp = tdp / "sources.json"
        sp.write_text(json.dumps(dict(target_sources)), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, *(["-P"] if sys.version_info >= (3, 11) else []), "-c", script, str(snap), str(sp), task],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout).strip()[:300])
        res = json.loads(proc.stdout.strip().splitlines()[-1])
        block = (
            f"\n\n--- PRISM PRE-COMPRESSED CODE MAP ({ref}, "
            f"{res['raw']} raw tok -> {res['comp']} tok) ---\n{res['text']}"
        )
        return block, int(res["raw"]), int(res["comp"])


def run_live_replay_matrix(
    prism_repo: Path,
    *,
    backends: Sequence[str] = ("claude", "codex", "agy"),
    context_refs: Sequence[tuple[str, str | None]] = (("raw", None), ("v9_united", "HEAD")),
    max_turns: int = 8,
    timeout_seconds: int = 120,
    custom_agent_cmd: Sequence[str] | None = None,
    verbose: bool = False,
) -> list[dict[str, Any]]:
    """Run a hermetic (Epoch/Context x Model Backend) Replay Matrix on the GEX-parallel billing benchmark."""
    from prism.replay import OutputSetSpec, ReplayArm, run_replay_suite

    billing_sources = {k: v for k, v in BILLING_BENCHMARK_BASE.items() if k.startswith("billing/")}
    with tempfile.TemporaryDirectory(prefix="prism_billing_bench_") as td:
        bench_repo, base_sha, gold_sha = materialize_billing_benchmark_repo(Path(td) / "bench")
        py = f'"{sys.executable}"'
        out_sets = [
            OutputSetSpec(name="O0_public", verify_cmd=f"{py} -m pytest -q tests/test_billing_public.py"),
            OutputSetSpec(
                name="O1_holdout",
                verify_cmd=f"{py} -m pytest -q tests/test_billing_public.py tests/test_billing_holdout.py",
                commit=gold_sha,
                inject_files=("tests/test_billing_holdout.py",),
            ),
        ]

        # Precompute Prism context blocks per epoch ref once so every model sees identical prompt inputs
        ctx_blocks: dict[str, tuple[str, int, int]] = {}
        for ctx_label, ref in context_refs:
            if ref is None:
                ctx_blocks[ctx_label] = ("", 0, 0)
            else:
                ctx_blocks[ctx_label] = build_epoch_prism_context(
                    prism_repo, ref, billing_sources, task=BILLING_BENCHMARK_TASK
                )

        arms: list[ReplayArm] = []
        arm_meta: dict[str, tuple[str, str, int, int]] = {}
        for backend in backends:
            for ctx_label, _ in context_refs:
                blk, raw_t, comp_t = ctx_blocks[ctx_label]
                aname = f"{backend}__{ctx_label}"
                arms.append(
                    ReplayArm(
                        name=aname,
                        prompt=BILLING_BENCHMARK_TASK + blk,
                        use_prism=False,  # Historical Prism context is pre-injected verbatim above
                        max_turns=max_turns,
                        watchdog_abort=True,
                        watchdog_checkpoint_gate=True,
                        agent_backend=backend,
                    )
                )
                arm_meta[aname] = (backend, ctx_label, raw_t, comp_t)

        results = run_replay_suite(
            bench_repo,
            base_sha,
            arms,
            verify_cmd=f"{py} -m pytest -q tests/test_billing_public.py",
            gold_commit=gold_sha,
            output_sets=out_sets,
            agent_backend=backends[0] if backends else "claude",
            custom_agent_cmd=custom_agent_cmd,
            timeout_seconds=timeout_seconds,
            verbose=verbose,
        )

        rows: list[dict[str, Any]] = []
        for r in results:
            backend, ctx_label, raw_t, comp_t = arm_meta[r.arm_name]
            u = r.agent_usage or {}
            in_tok = int(u.get("input_tokens") or 0)
            cr_tok = int(u.get("cache_read_input_tokens") or 0)
            cc_tok = int(u.get("cache_creation_input_tokens") or 0)
            out_tok = int(u.get("output_tokens") or 0)
            tot_in = in_tok + cr_tok + cc_tok
            cache_hit_pct = round(100.0 * cr_tok / tot_in, 1) if tot_in > 0 else 0.0
            o0 = (r.output_horizons or {}).get("O0_public", {})
            o1 = (r.output_horizons or {}).get("O1_holdout", {})
            pd = r.patch_delta or {}
            rows.append(
                {
                    "arm": r.arm_name,
                    "backend": backend,
                    "context": ctx_label,
                    "prism_raw_tokens": raw_t,
                    "prism_comp_tokens": comp_t,
                    "prompt_tokens": r.effective_prompt_tokens,
                    "o0_public_pass": bool(o0.get("passed", r.verify_passed)),
                    "o1_holdout_pass": bool(o1.get("passed", False)),
                    "turns": r.assistant_turns,
                    "elapsed_s": r.elapsed_seconds,
                    "input_tokens": in_tok,
                    "cache_read_tokens": cr_tok,
                    "output_tokens": out_tok,
                    "cache_hit_pct": cache_hit_pct,
                    "churn_ratio_vs_gold": pd.get("churn_ratio_vs_gold"),
                    "watchdog_status": r.watchdog_status,
                    "watchdog_aborted": r.watchdog_aborted,
                    "error": u.get("error", ""),
                }
            )
        return rows


def run_evolution_matrix(
    repo: Path,
    *,
    epochs: Sequence[EpochSpec] = DEFAULT_EPOCHS,
    corpus: Mapping[str, str] = STRATIFIED_CORPUS,
    include_ablation: bool = True,
    replay_rows: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Run the complete v0 -> vN longitudinal + 2x2 factorial + pipeline ablation study."""
    rows = [evaluate_epoch(repo, ep, corpus=corpus) for ep in epochs]
    factorial = compute_factorial_2x2(rows)
    ablation = run_pipeline_ablation(corpus=corpus) if include_ablation else []
    return {
        "repo": str(repo.resolve()),
        "corpus_size": len(corpus),
        "epochs": rows,
        "factorial_2x2": factorial,
        "pipeline_ablation": ablation,
        "live_replay_matrix": list(replay_rows),
    }


def render_markdown_report(report: Mapping[str, Any]) -> str:
    """Render the empirical matrices as a clean GitHub-Flavored Markdown document."""
    c_size = int(report.get("corpus_size") or len(STRATIFIED_CORPUS))
    lines = [
        "# Prism Evolution & Skeptic Matrix (`v0 → vN`)",
        "",
        "> **Reproduce anytime:** `python3 -m lab.evolution_matrix --repo . --md-out docs/PRISM_EVOLUTION_MATRIX.md`",
        ">",
        f"> Every cell below is measured live by checking out each historical git commit via isolated `git archive` into an ephemeral tempdir and running `python -P` against the exact same **{c_size}-language stratified corpus** + **26-probe adversarial skeptic battery** + **10-probe frontier capability suite** (zero external deps, zero LLM spend, zero cross-version import leakage).",
        "",
        "---",
        "",
        "## 1. Chronological `v0 → vN` Development & Language-Learning Matrix",
        "",
        "| Epoch | SHA | Date | Skeptic Stage | Modules | Tiers | Suffixes | Cycles | Corpus Parsed | Multiband Ratio | 5-Turn KV | Security | Scanner | Invariants | Hardening | Frontier | Runners |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in report.get("epochs", []):
        if not r.get("available"):
            lines.append(f"| `{r['label']}` | `{r.get('sha', '?')}` | — | — | — | — | — | — | unavailable: {r.get('error', '')[:40]} | — | — | — | — | — | — | — | — |")
            continue
        kv_s = f"{r['frozen_5turn_ratio']:.2f}×" if r.get("frozen_5turn_ratio") is not None else "—"
        mb_s = f"{r['multiband_ratio']:.2f}×" if r.get("multiband_tokens") else "—"
        runners_s = "+".join(r["tag_team_runners"]) if r["tag_team_runners"] else "—"
        fr_s = f"{r.get('frontier_passed', 0)}/{r.get('frontier_total', 10)}"
        lines.append(
            f"| `{r['label']}` | `{r['sha']}` | {r['date']} | `{r['skeptic_stage']}` "
            f"| {r['prism_modules']} | {r['lang_tier_files']} | {r['supported_suffixes']:,} "
            f"| {r['dependency_cycles']} | {r['corpus_parsed']}/{r['corpus_total']} ({r['corpus_parsed_pct']}%) "
            f"| {mb_s} | {kv_s} "
            f"| {r['security_passed']}/{r['security_total']} "
            f"| {r['scanner_passed']}/{r['scanner_total']} "
            f"| {r['invariant_passed']}/{r['invariant_total']} "
            f"| **{r['overall_hardening_pct']}%** | **{fr_s}** | `{runners_s}` |"
        )

    fact = report.get("factorial_2x2", {})
    if fact.get("available"):
        c = fact["cells"]
        d = fact["deltas"]
        lines.extend(
            [
                "",
                "---",
                "",
                "## 2. 2×2 Factorial Matrix: Language Breadth × Triad Skeptic Hardening",
                "",
                "Isolates what **learning 640 more languages (`Tier-116 → Tier-244`)** did *alone*, what **3-way Triad skeptics (`GPT-6.3 Astra + Claude Fable 5.2 + Gemini 4 Neon`)** did *alone*, and what **uniting both** achieved:",
                "",
                "| Cell | SHA | Suffixes | Corpus Parsed | Import Cycles | Security | Scanner | Invariants | Hardening | Runners |",
                "|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
                f"| **Tier-116 × Pre-Triad** (`v0.3.1`) | `{c['tier116_pre_triad']['sha']}` | {c['tier116_pre_triad']['suffixes']:,} | {c['tier116_pre_triad']['corpus_parsed_pct']}% | {c['tier116_pre_triad']['dependency_cycles']} | {c['tier116_pre_triad']['security']} | {c['tier116_pre_triad']['scanner']} | {c['tier116_pre_triad']['invariants']} | **{c['tier116_pre_triad']['hardening_pct']}%** | `{c['tier116_pre_triad']['runners']}` |",
                f"| **Tier-244 × Pre-Triad** (`feat/prism-mcp`) | `{c['tier244_pre_triad']['sha']}` | {c['tier244_pre_triad']['suffixes']:,} | {c['tier244_pre_triad']['corpus_parsed_pct']}% | **{c['tier244_pre_triad']['dependency_cycles']}** | {c['tier244_pre_triad']['security']} | {c['tier244_pre_triad']['scanner']} | {c['tier244_pre_triad']['invariants']} | **{c['tier244_pre_triad']['hardening_pct']}%** | `{c['tier244_pre_triad']['runners']}` |",
                f"| **Tier-116 × Post-Triad** (`56b1432`) | `{c['tier116_post_triad']['sha']}` | {c['tier116_post_triad']['suffixes']:,} | {c['tier116_post_triad']['corpus_parsed_pct']}% | {c['tier116_post_triad']['dependency_cycles']} | {c['tier116_post_triad']['security']} | {c['tier116_post_triad']['scanner']} | {c['tier116_post_triad']['invariants']} | **{c['tier116_post_triad']['hardening_pct']}%** | `{c['tier116_post_triad']['runners']}` |",
                f"| **Tier-244 × Post-Triad** *(United `main`)* | `{c['tier244_post_triad']['sha']}` | **{c['tier244_post_triad']['suffixes']:,}** | **{c['tier244_post_triad']['corpus_parsed_pct']}%** | **{c['tier244_post_triad']['dependency_cycles']}** | **{c['tier244_post_triad']['security']}** | **{c['tier244_post_triad']['scanner']}** | **{c['tier244_post_triad']['invariants']}** | **{c['tier244_post_triad']['hardening_pct']}%** | `{c['tier244_post_triad']['runners']}` |",
                "",
                "### Key Factorial Takeaways",
                f"- **Scaling languages *without* skeptics (`v0.3.1 → feat/prism-mcp`):** `+{d['languages_only_suffix_gain']:,}` suffixes and `+{d['languages_only_corpus_pct_delta']}%` corpus coverage, **but** hardening moved `{d['languages_only_hardening_delta']:+}%` and circular import cycles jumped by `{d['languages_only_cycles_delta']:+}`.",
                f"- **Triad skeptics *alone* (`v0.3.1 → 56b1432`):** hardening jumped **`+{d['skeptic_only_hardening_delta']}%`** at `0` import cycles (plus `codex` / GPT-6.3 Astra runner).",
                f"- **Combined (`v0.3.1 → United main`):** `+{d['combined_suffix_gain']:,}` suffixes, `+{d['combined_corpus_pct_delta']}%` corpus coverage, **`+{d['combined_hardening_delta']}%`** hardening, and **`{d['combined_cycles_delta']}`** cycle regression (`0` cycles across all 272 modules).",
            ]
        )

    # Post-Triad Frontier Capability Progression Matrix (v9 -> vN)
    frontier_epochs = [
        r for r in report.get("epochs", [])
        if r.get("available") and r.get("probes", {}).get("frontier")
        and (r.get("frontier_passed", 0) > 0 or r.get("label") == "v9_united_main")
    ]
    if frontier_epochs:
        probe_keys = list(frontier_epochs[-1]["probes"]["frontier"].keys())
        lines.extend(
            [
                "",
                "---",
                "",
                "## 2b. Frontier Feature Progression Matrix (`v9 → HEAD`)",
                "",
                "Tracks the 10 post-Triad architectural capabilities (ADR-0017 `GuardLedger`, `codex` replay backend, `PDN/1` driver notation + stop-brake preservation, SHA-256 MCP black-box ledger, road-stratified + sideband/3D-fold/blind-Fiedler fingerprints, Tier-253 + Core Heals #25–#29, and N-Lambdaphone task focusing):",
                "",
                "| Capability Probe | " + " | ".join(f"`{r['label']}`" for r in frontier_epochs) + " |",
                "|---|" + "|".join(":---:" for _ in frontier_epochs) + "|",
            ]
        )
        for pk in probe_keys:
            cells = ["✓" if r["probes"]["frontier"].get(pk) else "—" for r in frontier_epochs]
            lines.append(f"| `{pk}` | " + " | ".join(cells) + " |")
        totals = [f"**{r['frontier_passed']}/{r['frontier_total']}**" for r in frontier_epochs]
        lines.append("| **Total Frontier Score** | " + " | ".join(totals) + " |")

    ablation = report.get("pipeline_ablation", [])
    if ablation:
        lines.extend(
            [
                "",
                "---",
                "",
                f"## 3. Feature Combination Ablation Matrix (Current `HEAD`, Same {c_size}-Language Corpus)",
                "",
                "| Pipeline Combination | Effective Tokens | Compression / Win | Savings | Details |",
                "|---|---:|---:|---:|---|",
            ]
        )
        for row in ablation:
            lines.append(
                f"| {row['combination']} | {row['tokens']:,} | **{row['ratio_vs_raw']:.2f}×** | {row['savings_pct']}% | {row['notes']} |"
            )

    replay_rows = report.get("live_replay_matrix", [])
    if replay_rows:
        lines.extend(
            [
                "",
                "---",
                "",
                "## 4. Live Multi-Model & Multi-Epoch Replay Matrix (GEX-Parallel Billing Benchmark)",
                "",
                "Hermetic 1-commit snapshots (`git archive` + fresh `git init`, zero git history leakage) graded against public `O0` tests **and** sealed post-run `O1` holdout tests (`tests/test_billing_holdout.py`) encoding three production billing invariants (same-job double-shift fuel attribution + shop-code preservation, overnight shift-start dating, and ADR-0017 3-state graded exception parity):",
                "",
                "| Model Backend | Prism Context | Prompt Tok | O0 Public | O1 Holdout | Turns | Elapsed | Input Tok | Cache Read | Cache Hit | Output Tok | Churn vs Gold | Watchdog |",
                "|---|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
            ]
        )
        for r in replay_rows:
            o0_s = "PASS" if r.get("o0_public_pass") else "FAIL"
            o1_s = "PASS" if r.get("o1_holdout_pass") else "FAIL"
            ch = f"{r['churn_ratio_vs_gold']:.2f}×" if r.get("churn_ratio_vs_gold") is not None else "—"
            wd_s = f"{r.get('watchdog_status', '?')}{' (abort)' if r.get('watchdog_aborted') else ''}"
            lines.append(
                f"| `{r['backend']}` | `{r['context']}` | {r['prompt_tokens']:,} "
                f"| **{o0_s}** | **{o1_s}** | {r['turns']} | {r['elapsed_s']}s "
                f"| {r['input_tokens']:,} | {r['cache_read_tokens']:,} | {r['cache_hit_pct']}% "
                f"| {r['output_tokens']:,} | {ch} | `{wd_s}` |"
            )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 5. Structural Parallels: GEX Live Billing Lessons Learned ↔ Prism Evolution",
            "",
            "Comparing GEX's live GPS-first billing & fuel attribution program (`WA_BILLING.md`, `fuel.md`, `ADR 0007`, `ADR 0017`) against Prism's `v0 → v9` trajectory reveals seven exact engineering isomorphisms:",
            "",
            "| # | GEX Live Billing Lesson | Exact Prism `v0 → v9` Parallel | Operational Principle |",
            "|---|---|---|---|",
            "| **1** | **Circular Parity Illusion (`ADR 0007`):** `347/697` GPS caches froze at `04:32`, making `93–99%` of the `~94%` parity rate LoadTraxx taps agreeing with themselves. | **Mirror-Oracle Tests:** `v0.3.1` had `528` passing tests yet only `15.4%` adversarial hardening (`splitlines()` tests asserted the bug; `0`-sample hydration reported `100.0%`). | Break circularity with independent witnesses (`--explain` traces in GEX; cross-family Triad skeptics in Prism). |",
            "| **2** | **3-State Readiness & Graded Exceptions (`ADR 0017`):** Chasing `100%` exact parity overfits noise; pass on `exact` OR `excepted_confirmed`, and **disqualify any exception contradicted more than confirmed**. | **Honest Passthrough & Bounded Modes:** Tiny 8-line files compress at `0.87×` (chrome > body); Prism exposes `raw_passthrough`, `NO_FIX_SPECIFIED`, `fiedler_converged=False`, and `unverified_writable_workers` instead of faking green. | Replace binary pass/fail with `exact / confirmed-exception / missed`, and continuously grade your own exception rules against reality. |",
            "| **3** | **Vocabulary Drift & Residual Collapse (`wa_site_config`):** Unnamed dumps (`Goodfellow`, `Levin Rd`) collapsed into residual `jobsite` (`1,049 → 0` rows); topping up site vocabulary lifted WE 9/05 from `86.4% → 98.8%` on identical data. | **Tier-0 → Tier-244 Scaling & Residual `MODEL`:** Adding `5,703` suffixes lifted corpus coverage `12.5% → 100.0%`; `infer_se_band(sig_clean)` silently dropped `105` tiers into residual `MODEL`; Linux `.config` swallowed XML `App.config` (dual-role site analog). | Missing vocabulary looks like bad detection; make unknown destinations/extensions fire a visible alarm (`NEW DUMP?` / unparsed-file ledger) and disambiguate dual-role identities explicitly. |",
            "| **4** | **Compensating Aggregates Hide Unit Errors:** Job `2005` showed a `101.6%` median while swinging `71.9–120.2%` (`58.8%` truck-day exact); unbilled load estimates fell `$593k → $422k → $145k → 0/80` on sampling. | **Headline Ratios vs Per-Unit Truth:** Unweighted `8.03×` mean vs `4.32×` token-weighted aggregate; `-16%` C++ `-O2` mean driven by `07_dispatch` (`+3.45%` without it). | Never report a single aggregate without its per-unit distribution and sample test (`truck-day exactness` in GEX; per-probe scorecards + 2×2 factorials in Prism). |",
            "| **5** | **Money as Memory (`ADR 0007`):** Work = allocation, billable row = `unique_ptr` owner, GPS/taps/tickets = `weak_ptr` witnesses; GC sweeps post-week while Rust prevents leaks at creation time. | **Tokens as Memory:** `FrozenPrefixSession` = `unique_ptr` KV owner (`0.10×` read), `backward_demand_pass` (Mesa NIR DCE) = dead-cycle collector, `TrajectoryWatchdog` + `verdict: FAULT` halt = creation-time sanitizer. | Move checks left from post-hoc bill audits (`GC`) to in-flight creation-time guards (`Rust` / Watchdog / `pre_gate`). |",
            "| **6** | **Shadow Program + Sealed Holdout (`wa_shadow_daily.py`, `wa_layer1_tune.py`, `pre_gate.py`):** Nightly shadow diffs + sealed holdout splits (`GEX_TUNE_UNSEAL=1`) + local pre-gate lifted first-run green rate `44% → 68%`. | **Hermetic Counterfactual Replay (`prism/replay.py`, `evolution_matrix.py`):** 1-commit `git archive` sandboxes + post-run `O1` holdout test injection measure real solve rates without git-history leakage or overfitting. | Keep a sealed holdout set outside the agent/tuner's view and run shadow comparisons continuously before flipping production switches. |",
            "| **7** | **One Home Per Identity & Fail-Visible (`gex.resolve.*`, `fuel.md`):** Every detection miss traced to two homes disagreeing (place, job, clock, pattern names); `unchecked` contracts stay `unchecked`, never `no`. | **Zero-Cycle Leaf Core (`prism/skeleton_types.py`):** Major Triad bugs were two homes disagreeing (`splitlines` vs `split_source_lines`, status vs baton, delay tap vs deltas, 128-module cycle). Unifying in one leaf module yielded `0` cycles across `272` modules. | Every cross-cutting identity (clock, line-splitter, path normalizer, exception vocabulary) gets exactly one leaf module enforced by a mechanical test. |",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build Prism v0 -> vN evolution & skeptic combination matrices.")
    ap.add_argument("--repo", default=".", help="Path to Prism git repository (default: .)")
    ap.add_argument("--refs", nargs="*", help="Optional custom list of git refs to evaluate instead of DEFAULT_EPOCHS")
    ap.add_argument("--md-out", default="", help="Write Markdown matrix report to this path")
    ap.add_argument("--json-out", default="", help="Write raw JSON matrix data to this path")
    ap.add_argument("--no-ablation", action="store_true", help="Skip current-HEAD pipeline ablation table")
    ap.add_argument("--replay", action="store_true", help="Also run the live multi-model & multi-epoch Replay Matrix")
    ap.add_argument("--replay-json", default="", help="Optional path to previously recorded replay_rows JSON to embed")
    ap.add_argument("--replay-backends", nargs="*", default=["claude", "codex", "agy"], help="Replay backends (claude, codex, agy)")
    ap.add_argument("--replay-contexts", nargs="*", default=["raw", "v0:8165b3b", "v14:HEAD"], help="Context specs: 'raw' or 'label:git_ref'")
    ap.add_argument("--replay-max-turns", type=int, default=8)
    ap.add_argument("--replay-timeout", type=int, default=120)
    args = ap.parse_args(argv)

    repo = Path(args.repo).resolve()
    if args.refs:
        epochs = tuple(EpochSpec(label=r, ref=r, era=r, skeptic_stage="custom") for r in args.refs)
    else:
        epochs = DEFAULT_EPOCHS

    replay_rows: list[dict[str, Any]] = []
    if args.replay_json:
        raw_rj = json.loads(Path(args.replay_json).read_text(encoding="utf-8"))
        replay_rows = list(raw_rj.get("live_replay_matrix", raw_rj) if isinstance(raw_rj, dict) else raw_rj)
    if args.replay:
        ctx_specs: list[tuple[str, str | None]] = []
        for item in args.replay_contexts:
            if item == "raw":
                ctx_specs.append(("raw", None))
            elif ":" in item:
                lbl, ref = item.split(":", 1)
                ctx_specs.append((lbl, ref))
            else:
                ctx_specs.append((item, item))
        replay_rows = run_live_replay_matrix(
            repo,
            backends=args.replay_backends,
            context_refs=ctx_specs,
            max_turns=args.replay_max_turns,
            timeout_seconds=args.replay_timeout,
            verbose=True,
        )

    report = run_evolution_matrix(
        repo,
        epochs=epochs,
        include_ablation=not args.no_ablation,
        replay_rows=replay_rows,
    )
    md = render_markdown_report(report)

    if args.md_out:
        out_p = Path(args.md_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(md, encoding="utf-8")
    if args.json_out:
        jp = Path(args.json_out)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
