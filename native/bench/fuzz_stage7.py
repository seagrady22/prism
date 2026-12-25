r"""Stage 7 randomized differential fuzzer & exact-parity verifier (Py3.10 & Py3.15).

Covers:
  - Randomized `pol` (policy scars): NFKC fullwidth ids, Unicode İ/ı/ſ/K, CR/NEL/CRLF/FF/LS,
    malformed escapes, comments/docstrings, trailing `/` & `\`, JS/TS stream handlers, anchored remotes.
  - Randomized `ds` (dataset pipeline scars): 12 benchmarks, 6 PII classes, raw/non-raw regex escapes,
    Unicode İ/ı/ſ/K, CR/NEL/CRLF/FF/LS, comments/docstrings, trailing `/` & `\`, provenance markers.
  - Randomized `ev` (eval grader scars): `#`-guards, docstrings, comments, Unicode İ/ı/ſ/K,
    CR/NEL/CRLF/FF/LS, malformed escapes, trailing `/` & `\`, ALL guard_ledger permutations.
  - Randomized `llm_band` + `PRISM_SKEL_OPT_LLM_BAND`: residual patterns, path delimiters, 3500-cp cutoff,
    extra splitlines() chars (\x0c, \u0085, \u2028, \u2029), vertex_hint edge cases.
  - Real corpora exact A+B+C = P parity: prism-30f, prism-full, pip-200f, pip-700f, fmt-5f.
"""
from __future__ import annotations

import argparse
import ctypes
import os
from pathlib import Path
import random
import sys

from prism import _native_loader
from prism.autocomplete import scan_policy_scars
from prism.cli import _collect_xray_sources, _init_xray_fused, run_repo_xray
from prism.guard_tallies import GuardLedger
from prism.llm_anatomy import (
    infer_llm_band,
    measure_compression_density,
    scan_dataset_pipeline_scars,
    scan_eval_grader_scars,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRATCH_OSS = Path(os.environ["PRISM_OSS_CORPUS"]) if os.environ.get("PRISM_OSS_CORPUS") else (REPO_ROOT / ".local_oss_corpus")

LINE_ENDS = ["\n", "\r\n", "\r", "\u0085", "\x0b\n", "\x0c\n", "\x1c\n", "\x1d\n", "\x1e\n", "\u2028\n", "\u2029\n"]
UNI_TOKENS = ["\u0130", "\u0131", "\u017f", "\u212a", "é", "α", "🚀"]
BAD_ESCAPES = [r"\A", r"\\A\\", r"\\(A\\)", r"\b", r"\\b", r"\q", r"\x", r"\u", r"\/", r"\\"]
PATH_TAILS = ["", "/", "\\"]


def _strip_timing(obj):
    if isinstance(obj, dict):
        return {k: _strip_timing(v) for k, v in obj.items() if k not in ("elapsed_ms", "duration_ms")}
    if isinstance(obj, list):
        return [_strip_timing(x) for x in obj]
    return obj


def _first_diff(a, b, path="$"):
    if type(a) is not type(b):
        return f"{path}: type {type(a).__name__} != {type(b).__name__}: {a!r} vs {b!r}"
    if isinstance(a, dict):
        if set(a) != set(b):
            return f"{path}: keys {sorted(set(a) ^ set(b))}"
        for k in sorted(a):
            r = _first_diff(a[k], b[k], f"{path}.{k}")
            if r:
                return r
    elif isinstance(a, list):
        if len(a) != len(b):
            return f"{path}: len {len(a)} != {len(b)} | py={a[:2]!r} | c={b[:2]!r}"
        for i, (x, y) in enumerate(zip(a, b)):
            r = _first_diff(x, y, f"{path}[{i}]")
            if r:
                return r
    elif a != b:
        return f"{path}: {a!r} != {b!r}"
    return None


def _run_py_vs_native(fn):
    os.environ.pop("PRISM_DISABLE_NATIVE", None)
    nat = fn()
    os.environ["PRISM_DISABLE_NATIVE"] = "1"
    try:
        py = fn()
    finally:
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
    return py, nat


def _run_py_vs_fused_xray(sources: dict[str, str], fn_with_ctx):
    os.environ.pop("PRISM_DISABLE_NATIVE", None)
    lib, batch, fctx, _, _ = _init_xray_fused(sources)
    try:
        nat = fn_with_ctx(fctx)
    finally:
        if lib and batch:
            lib.prism_free_parsed_batch(batch)
    os.environ["PRISM_DISABLE_NATIVE"] = "1"
    try:
        py = fn_with_ctx(None)
    finally:
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
    return py, nat


def _rand_pol_corpus(rng: random.Random, n_files: int) -> dict[str, str]:
    py_vars = [
        "BLOCKED_HOSTS", "DENY_LIST", "FORBIDDEN_IDS", "BLACKLIST_IPS",
        "ＦＯＲＢＩＤＤＥＮ_X", "ＢＬＯＣＫＥＤ_Y", "ALLOWED_HOSTS", "ALLOW_LIST",
        "BLOCKED_\u0130P", "DENY_\u0131P", "BLOCKED_\u017fET", "BLOCKED_\u212aEY",
    ]
    py_vals = [
        "{'1.2.3.4'}", "['a', 'b']", "('a' 'b')", "'scalar'", "set(['x'])", "frozenset({'y'})",
    ]
    js_snips = [
        "const FORBIDDEN_IDS = new Set([1]);",
        "req.on('data', c => { if (n > 10) res.end('Too Large'); });",
        "req.on('data', c => { req.destroy(); res.end('too large'); });",
        "req.on('data', c => { if (n > 10) throw new Error('body too large'); });",
        "const r = /https:\\/\\/github\\.com\\/org\\/repo(\\.git)?$/;",
        "const r = /https:\\/\\/github\\.com\\/org\\/repo(\\.git)?\\/?$/;",
        "if (a!allowed) { /* comment */ }",
        "if (!allowed) { /* comment */ }",
    ]
    out: dict[str, str] = {}
    for i in range(n_files):
        ext = rng.choice([".py", ".js", ".ts", ".mjs"])
        tail = rng.choice(PATH_TAILS)
        u = rng.choice(["", "_" + rng.choice(UNI_TOKENS)])
        path = f"pkg/pol_{i}{u}{ext}{tail}"
        nl = rng.choice(LINE_ENDS)
        lines: list[str] = []
        if ext == ".py":
            if rng.random() < 0.25:
                lines.append(f"'''doc {rng.choice(UNI_TOKENS)} {rng.choice(BAD_ESCAPES)} BLOCKED_DOC = [1]'''")
            if rng.random() < 0.2:
                lines.append("def (:")  # syntax error fallback
            for _ in range(rng.randint(1, 5)):
                k = rng.random()
                if k < 0.4:
                    lines.append(f"{rng.choice(py_vars)} = {rng.choice(py_vals)}")
                elif k < 0.55:
                    lines.append(f"# {rng.choice(py_vars)} = [1] {rng.choice(UNI_TOKENS)}")
                elif k < 0.7:
                    lines.append(f"r = r'{rng.choice(BAD_ESCAPES)}https://github.com/a/b(\\.git)?$'")
                elif k < 0.85:
                    lines.append(f"if x not in {rng.choice(py_vars)}: pass")
                else:
                    lines.append(f"def f_{i}(): return {rng.choice(py_vals)}")
        else:
            for _ in range(rng.randint(1, 4)):
                lines.append(rng.choice(js_snips) + (f" // {rng.choice(UNI_TOKENS)} {rng.choice(BAD_ESCAPES)}" if rng.random() < 0.3 else ""))
        out[path] = nl.join(lines) + nl
    return out


def _rand_ds_corpus(rng: random.Random, n_files: int) -> dict[str, str]:
    dirs = ["data_pipeline", "dolma", "datatrove", "ingest", "pkg", "d\u0130r", "te\u017ft", "k\u212a"]
    benches = [
        "HumanEval", "MBPP", "GSM8K", "MMLU", "SWE-bench", "LiveCodeBench",
        "HellaSwag", "ARC", "WinoGrande", "MATH", "GPQA", "BigBench", "MATH-500", "BBH",
    ]
    pii_words = ["email", "ip_address", "phone", "ssn", "api_key", "credit_card", "ema\u0130l", "ema\u0131l"]
    synth_words = ["synthetic_data", "synthetic data", "synth_data", "self-instruct", "magpie", "evol-instruct"]
    prov_words = ["provenance", "watermark", "lineage", "without provenance", "w\u0130thout provenance", "w\u0131thout\u00a0watermark"]
    out: dict[str, str] = {}
    for i in range(n_files):
        ext = rng.choice([".py", ".md", ".yaml"])
        tail = rng.choice(PATH_TAILS)
        path = f"{rng.choice(dirs)}/ds_{i}{rng.choice(['', rng.choice(UNI_TOKENS)])}{ext}{tail}"
        nl = rng.choice(LINE_ENDS)
        lines: list[str] = []
        if ext == ".py":
            lines.append("import re")
            if rng.random() < 0.25:
                lines.append(f"'''{rng.choice(synth_words)} {rng.choice(BAD_ESCAPES)} {rng.choice(UNI_TOKENS)}'''")
            if rng.random() < 0.15:
                lines.append("def (:")
            for _ in range(rng.randint(1, 5)):
                k = rng.random()
                if k < 0.25:
                    lines.append(f"RX_{rng.randint(0,9)} = re.compile(\"{rng.choice(pii_words)}{rng.choice(BAD_ESCAPES)}\")")
                elif k < 0.45:
                    lines.append(f"RX_{rng.randint(0,9)} = re.compile(r\"{rng.choice(pii_words)}{rng.choice(BAD_ESCAPES)}\")")
                elif k < 0.65:
                    lines.append(f"x = '{rng.choice(synth_words)}'")
                elif k < 0.8:
                    lines.append(f"y = '{rng.choice(prov_words)}'  # {rng.choice(UNI_TOKENS)}")
                elif k < 0.9:
                    lines.append(f"BENCH = {rng.sample(benches, k=rng.randint(1, 3))!r}")
                else:
                    lines.append(rng.choice(["exact_dedup()", "minhash()", "read_jsonl('a')", "decontaminate()", "pii_scrub()"]))
        else:
            for _ in range(rng.randint(1, 4)):
                lines.append(f"{rng.choice(synth_words)} {rng.choice(benches)} {rng.choice(prov_words)} {rng.choice(UNI_TOKENS)}")
        out[path] = nl.join(lines) + nl
    return out


def _rand_ev_corpus(rng: random.Random, n_files: int) -> dict[str, str]:
    dirs = ["evals", "eval", "grader", "te\u017ft_eval", "pkg", "bench\u212a"]
    guard_lines = [
        "# docker", "# nsjail", "# seccomp", "# firecracker", "# bwrap",
        "# reliability_guard", "# sandbox", "# İsolated", "# ſandbox",
        "reliability_guard()", "subprocess.run(cmd, shell=False)",
    ]
    ev_lines = [
        "exec(completion)",
        "eval(completion)",
        "subprocess.run(cmd, shell=True)",
        "subprocess.run(['ls'], shell=True)",
        "return completion.strip().lower() == 'Final Answer:'",
        "assert '<answer>' in completion",
        "return re.search(r'\\\\A\\\\', completion)",
        "return re.search(r'\\\\(A\\\\)', completion)",
        "return exact_match(a, b)",
        "temperature = 0.7",
        "temperature = 0.0",
        "do_sample = True",
        "'''Final Answer: == doc exec(x)'''",
        "# exec(comment) temperature = 0.9",
    ]
    yaml_lines = [
        "metric: exact_match",
        "regexes_to_ignore: []",
        "regexes_to_ignore: []  # empty",
        "filter_list: [a]",
        "filter_list: []",
        "temperature: 0.010",
        "temperature: 0.0",
        "do_sample: true",
        "seed: 42",
    ]
    out: dict[str, str] = {}
    for i in range(n_files):
        ext = rng.choice([".py", ".yaml", ".yml"])
        tail = rng.choice(PATH_TAILS)
        path = f"{rng.choice(dirs)}/ev_{i}{rng.choice(['', rng.choice(UNI_TOKENS)])}{ext}{tail}"
        nl = rng.choice(LINE_ENDS)
        lines: list[str] = []
        if ext == ".py":
            if rng.random() < 0.4:
                lines.append(rng.choice(guard_lines))
            if rng.random() < 0.15:
                lines.append("def (:")
            param = rng.choice(["completion", "exec", "cmd"])
            lines.append(f"def grade({param}):")
            for _ in range(rng.randint(1, 5)):
                lines.append("    " + rng.choice(ev_lines) + (f"  # {rng.choice(UNI_TOKENS)} {rng.choice(BAD_ESCAPES)}" if rng.random() < 0.35 else ""))
        else:
            for _ in range(rng.randint(1, 5)):
                lines.append(rng.choice(yaml_lines) + (f"  # {rng.choice(UNI_TOKENS)}" if rng.random() < 0.25 else ""))
        out[path] = nl.join(lines) + nl
    return out


def _fuzz_pol_ds_ev(rng: random.Random, batches: int, files_per_batch: int) -> list[str]:
    mismatches: list[str] = []
    ledger_perms = [
        ("both_trusted", False, False),
        ("robust_disq", True, False),
        ("sandbox_disq", False, True),
        ("both_disq", True, True),
    ]
    for b in range(batches):
        pol = _rand_pol_corpus(rng, files_per_batch)
        py_p, nat_p = _run_py_vs_fused_xray(pol, lambda ctx, c=pol: scan_policy_scars(c, max_findings=100, _fused_ctx=ctx))
        d = _first_diff(py_p, nat_p)
        if d:
            mismatches.append(f"[pol batch={b}] {d}")
            if len(mismatches) >= 10:
                return mismatches

        ds = _rand_ds_corpus(rng, files_per_batch)
        py_d, nat_d = _run_py_vs_fused_xray(ds, lambda ctx, c=ds: scan_dataset_pipeline_scars(c, max_findings=100, _fused_ctx=ctx))
        d = _first_diff(py_d, nat_d)
        if d:
            mismatches.append(f"[ds batch={b}] {d}")
            if len(mismatches) >= 10:
                return mismatches

        ev = _rand_ev_corpus(rng, files_per_batch)
        for lname, dq_rob, dq_sb in ledger_perms:
            ld = None
            if dq_rob or dq_sb:
                ld = GuardLedger(tallies={})
                if dq_rob:
                    ld.record("eval_robust_grader_guard", confirmed=False, detail="fp")
                if dq_sb:
                    ld.record("eval_os_sandbox_guard", confirmed=False, detail="fp")
            py_e, nat_e = _run_py_vs_fused_xray(
                ev, lambda ctx, c=ev, l=ld: scan_eval_grader_scars(c, max_findings=100, guard_ledger=l, _fused_ctx=ctx)
            )
            d = _first_diff(py_e, nat_e)
            if d:
                mismatches.append(f"[ev batch={b}/{lname}] {d}")
                if len(mismatches) >= 10:
                    return mismatches
    return mismatches


def _fuzz_llm_band_and_fused_skel(rng: random.Random, n_cases: int) -> list[str]:
    mismatches: list[str] = []
    # Direct infer_llm_band vs prism_infer_llm_band_batch
    lib = _native_loader.get_native_lib()
    assert lib is not None
    paths_tok = [
        "eval", "evals", "grader", "scoring", "metric", "verify", "verifier", "sandbox", "exec_eval",
        "pass_at_k", "decontaminate", "canary", "test_", "_test.py", "tests", "benchmark", "harness",
        "tasks", "lm_eval", "simple_evals", "swebench", "swe_bench", "livecodebench", "evalplus",
        "humaneval", "mbpp", "mmlu", "gsm8k", "inspect_ai", "tokenizer_v2", "vocab", "bpe", "quant4",
        "gguf", "dtypes", "configs", "schema", "types", "modeling", "attention", "moe", "rope", "lora",
        "transformer", "layers", "mlp", "swiglu", "rmsnorm", "losses", "rlhf", "dpo", "grpo", "ppo",
        "sft", "reward", "trainer", "flash_attn", "cross_entropy", "prompts", "chat_template", "tool_call",
        "formatter", "protocol", "openai_api", "wire", "codec", "dataset", "dataloader", "datatrove",
        "dolma", "pipeline", "tagger", "filters", "dedup", "minhash", "bloom", "mixer", "sampler", "ingest",
        "crawler", "cleaner", "sharding", "redpajama", "fineweb", "stack", "vision", "vlm", "image", "audio",
        "ocr", "siglip", "vit", "patch_embed", "projector", "vcot", "render", "agentic", "agents", "solver",
        "multi_turn", "dialogue", "env", "trajectory", "rollout", "repl", "browser", "computer_use",
        "distributed", "fsdp", "deepspeed", "megatron", "tensor_parallel", "cuda", "ggml", "kv_cache",
        "paged_attn", "kernels", "scaling", "chinchilla", "curriculum", "pretrain", "posttrain", "annealing",
        "scheduler", "theory", "licensing", "pii", "privacy", "safety", "red_team", "guardrail", "policy",
        "security", "readme", "checkpoint", "reproducible", "dockerfile", "slurm", "k8s", "helm", "ci",
        "github", "workflow", "makefile", "cmake", "setup", "pyproject", "scripts", "infra", "deploy",
    ]
    body_toks = [
        "pass@1", "pass@10", "pass@k", "pa\u017f\u017f@1", "swe-bench", "swe_bench", "swe bench", "swebench",
        "humaneval", "humaneval+", "humaneval+x", "mbpp", "mbpp+", "mbpp+a", "role: 'system'x",
        "role=\"system\"_", "role = 'system'", "jsonl.gz", "triton.jit", "apache-2.0", "apache 2.0",
        "cc-by", "cc by", "red-team", "red team", "redteam", "quantized", "deduplicated", "redacted",
        "reproducible", "\u0130nsert", "\u0131nsert", "in\u017fert", "loc\u212a", "grader", "dataset", "token",
    ]
    vhints = ["", "eval", "dataset", " EVAL ", "Dataset\u00a0", "eval\u0130", "other"]

    items = []
    for _ in range(n_cases):
        d = rng.choice(["/", "_", ".", "-", ""])
        p = d.join(rng.sample(paths_tok, k=rng.randint(0, 4))) + rng.choice(PATH_TAILS)
        src = " ".join(rng.choice(body_toks) for _ in range(rng.randint(0, 20)))
        if rng.random() < 0.1:
            src = ("x " * 1800) + src
        title = " ".join(rng.choice(body_toks + paths_tok[:10]) for _ in range(rng.randint(0, 6)))
        vh = rng.choice(vhints)
        items.append((p, src, title, vh))

    arena = _native_loader.PackedBytesArena()
    idx4 = []
    for p, s, t, v in items:
        idx4.append((arena.add(p.encode("utf-8")), arena.add(s.encode("utf-8")), arena.add(t.encode("utf-8")), arena.add(v.encode("utf-8"))))
    spans, keep = arena.finalize()
    m = len(items)
    pa = (_native_loader.PrismBytes * m)()
    sa = (_native_loader.PrismBytes * m)()
    ta = (_native_loader.PrismBytes * m)()
    va = (_native_loader.PrismBytes * m)()
    out_ids = (ctypes.c_uint8 * m)()
    for k, (i0, i1, i2, i3) in enumerate(idx4):
        pa[k] = spans[i0]; sa[k] = spans[i1]; ta[k] = spans[i2]; va[k] = spans[i3]
    assert lib.prism_infer_llm_band_batch(pa, sa, ta, va, m, out_ids) == _native_loader.PRISM_OK
    _ = keep
    for k, (p, s, t, v) in enumerate(items):
        py_b = infer_llm_band(p, s, title=t, vertex_hint=v)
        c_b = _native_loader.SE_BAND_NAMES[int(out_ids[k])]
        if py_b != c_b:
            mismatches.append(f"[llm_band k={k}] path={p!r} title={t!r} vh={v!r} py={py_b} c={c_b}")
            if len(mismatches) >= 10:
                return mismatches

    # Fused skeleton PRISM_SKEL_OPT_LLM_BAND vs measure_compression_density (incl. \x0c, \u0085, \u2028, \r)
    py_corpus = {}
    for i in range(min(80, n_cases)):
        nl = rng.choice(LINE_ENDS)
        tok = rng.choice(body_toks)
        tok2 = rng.choice(body_toks)
        p = f"{rng.choice(paths_tok)}/m_{i}.py"
        py_corpus[p] = f"def fn_{i}(x=1e-5):{nl}    '''{tok}'''{nl}    return {tok2!r}{nl}"
    for label, vh in [("vh_empty", ""), ("vh_eval", "eval"), ("vh_surr", "eval\ud800")]:
        def _run(use_pre=True, vh_=vh):
            if not use_pre:
                return measure_compression_density(py_corpus, vertex_hint=vh_, hydrate_sample_n=6)
            lmap: dict[str, tuple[str, ...]] = {}
            lib2, batch2, _, fskl2, _ = _init_xray_fused(py_corpus, out_llm_bands=lmap)
            if lib2 and batch2:
                lib2.prism_free_parsed_batch(batch2)
            return measure_compression_density(py_corpus, vertex_hint=vh_, hydrate_sample_n=6, raw_events_by_path=fskl2, _precomputed_llm_bands=lmap)
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        nat_r = _run(True)
        os.environ["PRISM_DISABLE_NATIVE"] = "1"
        try:
            py_r = _run(False)
        finally:
            os.environ.pop("PRISM_DISABLE_NATIVE", None)
        d = _first_diff(py_r, nat_r)
        if d:
            mismatches.append(f"[fused_skel_llm/{label}] {d}")
    return mismatches


def _check_real_corpora() -> tuple[list[str], list[str]]:
    lines: list[str] = []
    mismatches: list[str] = []
    targets = [
        ("prism-30f", REPO_ROOT / "prism", 30),
        ("prism-full", REPO_ROOT / "prism", 1000),
        ("pip-200f", SCRATCH_OSS / "pip", 200),
        ("pip-700f", SCRATCH_OSS / "pip", 700),
        ("fmt-5f", SCRATCH_OSS / "fmt", 50),
    ]
    for label, root, lim in targets:
        if not root.is_dir():
            continue
        py_res, nat_res = _run_py_vs_native(lambda r=root, lm=lim: run_repo_xray(r, max_files=lm))
        d = _first_diff(_strip_timing(py_res), _strip_timing(nat_res))
        if d:
            mismatches.append(f"[{label}] {d}")
        srcs = _collect_xray_sources(root, max_files=lim)
        npy = sum(1 for p in srcs if p.endswith(".py"))
        lmap: dict[str, tuple[str, ...]] = {}
        lib, batch, _, fskl, fimp = _init_xray_fused(srcs, out_llm_bands=lmap)
        if lib and batch:
            lib.prism_free_parsed_batch(batch)
        lines.append(
            f"  {label:<12}: total={len(srcs):>3} py={npy:>3} fused_skel={len(fskl):>3} "
            f"fused_llm={len(lmap):>3} fused_imp={len(fimp) if fimp else 0:>3} diff={'FAIL' if d else 'OK'}"
        )
    return lines, mismatches


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=20261220)
    ap.add_argument("--batches", type=int, default=20)
    ap.add_argument("--files-per-batch", type=int, default=18)
    ap.add_argument("--llm-cases", type=int, default=600)
    args = ap.parse_args()
    rng = random.Random(args.seed)

    s_mis = _fuzz_pol_ds_ev(rng, args.batches, args.files_per_batch)
    l_mis = _fuzz_llm_band_and_fused_skel(rng, args.llm_cases)
    corp_lines, corp_mis = _check_real_corpora()
    all_mis = [*s_mis, *l_mis, *corp_mis]
    print(f"Python {sys.version.split()[0]} seed={args.seed} batches={args.batches} files/b={args.files_per_batch} llm_cases={args.llm_cases} mismatches={len(all_mis)}")
    for ln in corp_lines:
        print(ln)
    for m in all_mis:
        print("--- MISMATCH ---")
        print(m)
    return 1 if all_mis else 0


if __name__ == "__main__":
    raise SystemExit(main())
