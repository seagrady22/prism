"""Stage 6 differential fuzzer & real-corpus exact-parity checker (Py3.10 & Py3.15).

Covers:
  - Skeleton float defaults (<=15 sig digits, |exp|<=300, boundaries 1e-4/1e-5/1e15/1e16, >15 digits fail-closed)
  - Batch LLM band / measure_compression_density (incl. <4-event files, >3500-cp bodies, Unicode İ/ı/ſ/K)
  - scan_non_atomic_writes (excl suffixes, cross-store unlink, tx guards, splitlines() vs LF, Unicode re.I)
  - scan_policy_scars (Python AST BFS, PEP 3131 NFKC fullwidth identifiers, non-Py regex, a!allowed vs !allowed)
  - scan_dataset_pipeline_scars (12 benchmarks, 6 PII classes, non-raw \\b, marker const, mixed fallback anchor)
  - scan_eval_grader_scars (all 4 rules, guard ledger trusted/disqualified, comment strip, docstrings, \\\\A\\\\)
  - Real corpora: prism-30f, prism-full, pip-200f, pip-700f, fmt-5f (prints native vs fallback counters!)
"""
from __future__ import annotations

import argparse
import ctypes
import os
from pathlib import Path
import random
import sys

from prism import _native_loader
from prism.autocomplete import scan_non_atomic_writes, scan_policy_scars
from prism.cli import _collect_xray_sources, _init_xray_fused, run_repo_xray
from prism.defects import scan_python_defects
from prism.guard_tallies import GuardLedger
from prism.llm_anatomy import (
    measure_compression_density,
    scan_dataset_pipeline_scars,
    scan_eval_grader_scars,
)
from prism.skeleton import extract_python_skeleton

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRATCH_OSS = Path(os.environ["PRISM_OSS_CORPUS"]) if os.environ.get("PRISM_OSS_CORPUS") else (REPO_ROOT / ".local_oss_corpus")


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


def _fuzz_float_defaults(lib, rng: random.Random, iters: int) -> tuple[int, int, list[str]]:
    mismatches: list[str] = []
    ok = fb = 0
    hf = _native_loader.host_py_parse_flags()
    fixed = [
        "0.0", "0.00", ".0", "0.", "0e0", "0e100", "0e-100", "1.0", "0.5", "0.05",
        "0.0001", "0.00001", "1e-4", "1e-5", "1e15", "1e16", "1.0e15", "1.0e16",
        "999999999999999.0", "1000000000000000.0", "10000000000000000.0",
        "9.99999999999999e15", "9.99999999999999e-300", "9.99999999999999e+299",
        "1.00000000000001e-299", "1_000.5_0", "1e+100", "1e-100", "1e-300", "1e+300",
        # Fail-closed boundary cases:
        "1.0000000000000001", "1e308", "1e309", "1e-315", "1e-400", "1.234567890123456",
        "-0.0", "-1.5", "-1e-10", "1j", "(1.0, 2.5)", "[0.1, 1e-05]", "{'a': 0.25}",
    ]
    cases = list(fixed)
    for _ in range(iters):
        ndig = rng.randint(1, 16)
        digits = str(rng.randint(1, 9)) + "".join(str(rng.randint(0, 9)) for _ in range(ndig - 1))
        exp = rng.choice([rng.randint(-10, 20), rng.randint(-305, 305)])
        lit = f"{digits[0]}.{digits[1:]}e{exp:+d}" if ndig > 1 else f"{digits}e{exp:+d}"
        if rng.random() < 0.2:
            lit = "-" + lit
        cases.append(lit)

    for idx, lit in enumerate(cases):
        src = f"def fn_{idx}(x={lit}):\n    return x\n"
        pb, pk = _native_loader.make_prism_bytes(b"pkg/f.py")
        sb, sk = _native_loader.make_prism_bytes(src.encode("utf-8"))
        fin = _native_loader.PrismRawPyFileIn(
            struct_size=ctypes.sizeof(_native_loader.PrismRawPyFileIn),
            flags=_native_loader.PARSE_FLAG_SKELETON | hf,
            explicit_band_id=0,
            reserved=0,
            path=pb,
            src=sb,
        )
        out = _native_loader.PrismSkelBatchOut(struct_size=ctypes.sizeof(_native_loader.PrismSkelBatchOut))
        st = lib.prism_extract_python_skeleton_raw(ctypes.byref(fin), _native_loader.SKEL_OPT_COMPUTE_TERMS, ctypes.byref(out))
        lib.prism_free_skel_batch(ctypes.byref(out))
        _ = (pk, sk)
        if st == 0:
            ok += 1
        else:
            fb += 1
        py, nat = _run_py_vs_native(lambda s=src: extract_python_skeleton(s, "pkg/f.py"))
        d = _first_diff([e.__dict__ for e in py], [e.__dict__ for e in nat])
        if d:
            mismatches.append(f"[float_skel {lit}] {d}")
            if len(mismatches) >= 5:
                break
    return ok, fb, mismatches


def _fuzz_comp(rng: random.Random, iters: int) -> tuple[int, list[str]]:
    mismatches: list[str] = []
    words = [
        "eval", "grader", "dataset", "jsonl", "humaneval", "mbpp", "swe-bench", "pass@1", "pass@k",
        "quantized", "deduplicated", "redacted", "reproducible", "triton.jit", "apache-2.0",
        "cc-by", "red-team", "role: system", "İnsert", "ınsert", "inſert", "locK", "αβγ", "🚀",
    ]
    sources: dict[str, str] = {}
    for i in range(iters):
        p = rng.choice([f"pkg/m{i}.py", f"evals/g{i}.py", f"data/d{i}.py", f"README_{i}.md"])
        if p.endswith(".py"):
            n_fn = rng.randint(1, 5)
            parts = []
            for j in range(n_fn):
                body = " ".join(rng.choice(words) for _ in range(rng.randint(2, 18)))
                if rng.random() < 0.15:
                    body = ("x " * 1900) + body  # >3500 codepoints!
                parts.append(f"def fn_{j}():\n    return {body!r}\n")
            sources[p] = "\n".join(parts)
        else:
            sources[p] = "# Title\n" + " ".join(rng.choice(words) for _ in range(10)) + "\n"
    py, nat = _run_py_vs_native(lambda: measure_compression_density(sources, hydrate_sample_n=12))
    d = _first_diff(py, nat)
    if d:
        mismatches.append(f"[comp] {d}")
    # Lone surrogate in vertex_hint must fall back cleanly instead of raising UnicodeEncodeError.
    py_vh, nat_vh = _run_py_vs_native(
        lambda: measure_compression_density(sources, vertex_hint="eval\ud800", hydrate_sample_n=4)
    )
    d_vh = _first_diff(py_vh, nat_vh)
    if d_vh:
        mismatches.append(f"[comp_surrogate_vh] {d_vh}")
    return len(sources), mismatches


def _fuzz_scanners(rng: random.Random, iters: int) -> tuple[int, list[str]]:
    mismatches: list[str] = []
    na_stmts = [
        "insert_row(c)", "INSERT INTO t VALUES (1)", "update_user(c)", "UPDATE tbl SET a=1",
        "delete_item(c)", "DELETE FROM t", "upsert_rec(c)", "insert_or_assign(k, v)",
        "insert_display(x)", "update_display_name(x)", "İnsert_row(c)", "ınsert_row(c)",
        "inſert_row(c)", "update_locK(c)", "os.unlink(p)", "os.remove(tmp_p)", "shutil.rmtree(d)",
        "target_path.unlink()", "tmp_path.unlink()", "conn.commit()", "db.rollback()",
        "with conn:", "my_transaction()", "BEGIN IMMEDIATE", "FOR UPDATE", "pipeline = True",
    ]
    na_src_map: dict[str, str] = {}
    na_ev_map: dict[str, list] = {}
    for i in range(iters):
        ext = rng.choice([".py", ".js", ".rs", ".lean"])
        p = f"pkg/na_{i}{ext}"
        if ext == ".py":
            body = "\n".join("    " + rng.choice(na_stmts) for _ in range(rng.randint(1, 5)))
            sep = rng.choice(["\n", "\r\n", "\x0c\n"])
            src = f"def f{i}(c):{sep}{body}\n".replace("\n", "\r\n" if sep == "\r\n" else "\n")
            na_src_map[p] = src
            na_ev_map[p] = list(extract_python_skeleton(src, p))
        else:
            src = "def f():\n" + "\n".join("    " + rng.choice(na_stmts) for _ in range(3)) + "\n"
            na_src_map[p] = src
            from prism.skeleton_types import SkeletonEvent
            na_ev_map[p] = [SkeletonEvent(f"{p}::f", p, 1, 4, "func", "MODEL", "def f()", 10, 5, 3, 0.5, 0.0)]
    py_na, nat_na = _run_py_vs_native(lambda: scan_non_atomic_writes(na_src_map, na_ev_map, max_findings=1000))
    d = _first_diff(py_na, nat_na)
    if d:
        mismatches.append(f"[na] {d}")

    # Policy scars (incl. PEP 3131 NFKC fullwidth identifiers, a!allowed vs !allowed, JS streams, anchored remote)
    pol_cases = {
        "pkg/p_py_col.py": "BLOCKED_HOSTS = {'a'}\n",
        "pkg/p_py_str.py": "BLOCKED_RESPONSE = ('a' 'b')\n",
        "pkg/p_py_in.py": "if x not in DENY_LIST:\n    pass\n",
        "pkg/p_py_nfkc.py": "ＦＯＲＢＩＤＤＥＮ_X = {'a'}\n",
        "pkg/p_py_nfkc_comment.py": "# ＦＯＲＢＩＤＤＥＮ_X = {'a'}\nx = 1\n",
        "pkg/p_py_bang_space.py": "if !allowed:\n    BLOCKED_X = [1]\n",
        "pkg/p_py_bang_word.py": "if a!allowed:\n    BLOCKED_X = [1]\n",
        "pkg/p_py_allow.py": "ALLOWED_HOSTS = {'a'}\nBLOCKED_X = [1]\n",
        "pkg/p_py_bfs.py": "def f():\n    x in FORBIDDEN_A\nDENY_B = [1]\n",
        "pkg/p_js_deny.js": "const FORBIDDEN_IDS = new Set([1]);\n",
        "pkg/p_js_stream.js": "req.on('data', c => {\n  if (n > 10) res.end('Too Large');\n});\n",
        "pkg/p_js_stream_ok.js": "req.on('data', c => { req.destroy(); res.end('too large'); });\n",
        "pkg/p_remote.js": "const r = /https:\\/\\/github\\.com\\/org\\/repo(\\.git)?$/;\n",
        "pkg/p_remote_ok.js": "const r = /https:\\/\\/github\\.com\\/org\\/repo(\\.git)?\\/?$/;\n",
        "pkg/p_bad.py": "def (:\nBLOCKED_X = [1]\n",
        "pkg/p_uni_bad.py": "def (:\nＦＯＲＢＩＤＤＥＮ_X = [1]\n",
        "dir/a.js/": "req.on('data', c => { if (n > 10) res.end('Too Large'); });\n",
        "dir/a.py/": "BLOCKED_X = 'scalar'\n",
        "dir/a.py\\": "BLOCKED_X = [1]\n",
    }
    py_pol, nat_pol = _run_py_vs_native(lambda: scan_policy_scars(pol_cases, max_findings=100))
    d = _first_diff(py_pol, nat_pol)
    if d:
        mismatches.append(f"[pol] {d}")

    # Dataset pipeline scars
    ds_cases = {
        "data_pipeline/ingest.py": "def run():\n    return read_jsonl('x')\n",
        "data_pipeline/pii_scrub.py": "import re\nRX = re.compile(\"email\\b\")\npat = 'a]@b['\n",
        "data_pipeline/decontam.py": "BENCH = ['HumanEval', 'SWE-bench', 'MATH-500', 'BBH']\n",
        "data_pipeline/synth_marker.py": "SYNTH_HINT = 'synthetic_data'\n",
        "data_pipeline/synth_real.py": "x = 'self-instruct'\n",
        "data_pipeline/synth_prov.py": "x = 'self-instruct'\ny = 'watermark'\n",
        "data_pipeline/synth_no_prov.py": "x = 'self-instruct without watermark'\n",
        "data_pipeline/synth_doti_prov.py": "x = 'synth_data'  # w\u0130thout provenance\n",
        "data_pipeline/synth_dotless_prov.py": "x = 'synth_data'  # w\u0131thout\u00a0provenance\n",
        "te\u017ft_longs.py": "import dolma\nx = 'synthetic data'\n",
        "dolma/a.md/": "x = 'synthetic data'\n",
        "dolma/a.py\\": "x = 'synthetic data'\n",
        "data_pipeline/bad_synth.py": "def (:\nx = 'magpie'\n",
        "pipeline/ctx.py": ("α" * 1495) + " dataset\n",
        "pkg/dedup_mod.py": "def run():\n    return exact_dedup()\n",
    }
    py_ds, nat_ds = _run_py_vs_native(lambda: scan_dataset_pipeline_scars(ds_cases, max_findings=100))
    d = _first_diff(py_ds, nat_ds)
    if d:
        mismatches.append(f"[ds] {d}")

    # Eval grader scars (trusted AND disqualified guard ledgers!)
    ev_cases = {
        "evals/g1.py": "def grade(completion):\n    temperature = 0.7\n    exec(completion)\n    return completion.strip().lower() == 'Final Answer:'\n",
        "evals/g2.py": "def grade(completion):\n    '''Final Answer: == doc'''\n    reliability_guard()\n    eval(completion)\n    return re.search(r'\\\\A\\\\', completion)\n",
        "evals/g3.py": "def grade(completion):\n    return re.search(r'\\\\(A\\\\)', completion)\n",
        "evals/g4.py": "def grade(exec):\n    exec(completion)\n    return 1\n",
        "evals/g5.py": "import subprocess\ndef run(cmd):\n    subprocess.run(cmd, shell=True)\n    return 'patch'\n",
        "evals/g6.py": "import subprocess\ndef run():\n    subprocess.run(['ls'], shell=True)\n    return 'patch'\n",
        "evals/g7.py": "# docker\ndef grade(completion):\n    exec(completion)\n    return exact_match(completion)\n",
        "evals/t.yaml": "metric: exact_match\nregexes_to_ignore: []\nfilter_list: [a]\ntemperature: 0.010\n",
        "evals/t_ok.yaml": "regexes_to_ignore: []  # empty\nfilter_list: []\ndo_sample: true\nseed: 42\n",
        "evals/g8.py": "def f(completion):\n    assert '<answer>' in completion\n",
        "eval/te\u017ft_longs.py": "def f():\n    exact_match(a, b)\n",
        "eval/a.py/": "def f():\n    exact_match(a, b)\n",
        "eval/a.py\\": "def f():\n    exact_match(a, b)\n",
    }
    for lname, ledger in [("trusted", None), ("disq", GuardLedger(tallies={}))]:
        if ledger is not None:
            ledger.record("eval_robust_grader_guard", confirmed=False, detail="fp")
            ledger.record("eval_os_sandbox_guard", confirmed=False, detail="fp")
        py_ev, nat_ev = _run_py_vs_native(lambda ld=ledger: scan_eval_grader_scars(ev_cases, max_findings=100, guard_ledger=ld))
        d = _first_diff(py_ev, nat_ev)
        if d:
            mismatches.append(f"[eval/{lname}] {d}")

    return len(na_src_map) + len(pol_cases) + len(ds_cases) + len(ev_cases), mismatches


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
        lib, batch, _, fskl, fimp = _init_xray_fused(srcs)
        if lib and batch:
            lib.prism_free_parsed_batch(batch)
        lines.append(f"  {label:<12}: total={len(srcs):>3} py={npy:>3} fused_skel={len(fskl):>3} fused_imp={len(fimp) if fimp else 0:>3} diff={'FAIL' if d else 'OK'}")
    return lines, mismatches


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=20261219)
    ap.add_argument("--iters", type=int, default=400)
    args = ap.parse_args()
    lib = _native_loader.get_stage4_lib()
    assert lib is not None, "Stage 4/6 native library required"
    rng = random.Random(args.seed)

    f_ok, f_fb, f_mis = _fuzz_float_defaults(lib, rng, args.iters)
    c_n, c_mis = _fuzz_comp(rng, min(60, args.iters))
    s_n, s_mis = _fuzz_scanners(rng, min(120, args.iters))
    corp_lines, corp_mis = _check_real_corpora()

    all_mis = [*f_mis, *c_mis, *s_mis, *corp_mis]
    print(f"Python {sys.version.split()[0]} seed={args.seed} float_ok={f_ok} float_fb={f_fb} comp_files={c_n} scar_cases={s_n} mismatches={len(all_mis)}")
    for ln in corp_lines:
        print(ln)
    for m in all_mis:
        print("--- MISMATCH ---")
        print(m)
    return 1 if all_mis else 0


if __name__ == "__main__":
    raise SystemExit(main())
