"""Unprofiled 3-run median benchmarks: Option A (P) vs Stage 2 (posture) vs Stage 7 fused C++20 (per-phase breakdown)."""
from __future__ import annotations

import os
from pathlib import Path
import statistics
import time

from prism import _native_loader
from prism.autocomplete import scan_non_atomic_writes, scan_policy_scars
from prism.cli import _collect_xray_sources, _detect_llm_repo, _init_xray_fused, run_repo_xray
from prism.defects import assess_security_posture, scan_python_defects
from prism.llm_anatomy import (
    audit_triad_repo_spectral,
    extract_llm_skeleton,
    measure_compression_density,
    scan_dataset_pipeline_scars,
    scan_eval_grader_scars,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRATCH_OSS = Path(os.environ["PRISM_OSS_CORPUS"]) if os.environ.get("PRISM_OSS_CORPUS") else (REPO_ROOT / ".local_oss_corpus")


def _median_ms(fn, runs: int = 3) -> float:
    fn()  # warmup
    ts = []
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        ts.append((time.perf_counter() - t0) * 1000.0)
    return statistics.median(ts)


def _breakdown(root: Path, lim: int) -> dict[str, float]:
    out: dict[str, float] = {}
    t0 = time.perf_counter()
    sources = _collect_xray_sources(root, max_files=lim)
    out["collect"] = (time.perf_counter() - t0) * 1000.0
    lmap: dict[str, tuple[str, ...]] = {}
    t0 = time.perf_counter()
    lib, batch, fctx, fskl, fimp = _init_xray_fused(sources, out_llm_bands=lmap)
    out["fused"] = (time.perf_counter() - t0) * 1000.0
    try:
        ast_cache = {}
        t0 = time.perf_counter()
        ev = {p: (fskl[p] if p in fskl else extract_llm_skeleton(s, p, reclassify_bands=False, _ast_cache=ast_cache)) for p, s in sources.items()}
        out["skl_rem"] = (time.perf_counter() - t0) * 1000.0
        t0 = time.perf_counter()
        measure_compression_density(sources, hydrate_sample_n=12, raw_events_by_path=ev, _ast_cache=ast_cache, _precomputed_llm_bands=lmap)
        out["comp"] = (time.perf_counter() - t0) * 1000.0
        t0 = time.perf_counter()
        na = scan_non_atomic_writes(sources, ev, max_findings=10)
        out["na"] = (time.perf_counter() - t0) * 1000.0
        t0 = time.perf_counter()
        pol = scan_policy_scars(sources, max_findings=10, _ast_cache=ast_cache, _fused_ctx=fctx)
        out["pol"] = (time.perf_counter() - t0) * 1000.0
        t0 = time.perf_counter()
        df = scan_python_defects(sources, max_findings=20, guard_ledger=None, _ast_cache=ast_cache, _fused_ctx=fctx)
        out["def"] = (time.perf_counter() - t0) * 1000.0
        t0 = time.perf_counter()
        sp = audit_triad_repo_spectral(root, slug=root.name, max_files=max(lim, 1000), min_degree=4, max_open_triads=10, _sources_cache=sources, _ast_cache=ast_cache, _fused_imports=fimp)
        out["spec"] = (time.perf_counter() - t0) * 1000.0
        ev_s = ds_s = []
        if _detect_llm_repo(root, sources):
            t0 = time.perf_counter()
            ev_s = scan_eval_grader_scars(sources, max_findings=25, _ast_cache=ast_cache, _fused_ctx=fctx)
            out["eval"] = (time.perf_counter() - t0) * 1000.0
            t0 = time.perf_counter()
            ds_s = scan_dataset_pipeline_scars(sources, max_findings=25, _ast_cache=ast_cache, _fused_ctx=fctx)
            out["ds"] = (time.perf_counter() - t0) * 1000.0
        t0 = time.perf_counter()
        assess_security_posture(sources, defects=[*ev_s, *ds_s, *pol, *na, *df], dependency_cycles=sp["rootless_cycles"]["cycle_count"], top_hotspots=5)
        out["post"] = (time.perf_counter() - t0) * 1000.0
    finally:
        if lib and batch:
            lib.prism_free_parsed_batch(batch)
    return out


def main() -> None:
    assert _native_loader.get_stage4_lib() is not None, "Stage 4/7 native library required"
    targets = [
        ("prism-30f", REPO_ROOT / "prism", 30),
        ("prism-full", REPO_ROOT / "prism", 1000),
        ("pip-200f", SCRATCH_OSS / "pip", 200),
        ("pip-700f", SCRATCH_OSS / "pip", 700),
        ("fmt-5f", SCRATCH_OSS / "fmt", 50),
    ]
    print(f"{'Target':<12} | {'py_P':>8} {'s2_post':>8} {'s7_cpp':>8} | {'s7/P':>6} {'s7/s2':>6} | per-phase (ms)")
    print("-" * 130)
    for label, root, lim in targets:
        if not root.is_dir():
            continue
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        s7_ms = _median_ms(lambda: run_repo_xray(root, max_files=lim))
        bd = _breakdown(root, lim)
        orig_s4 = _native_loader.get_stage4_lib
        _native_loader.get_stage4_lib = lambda: None
        try:
            s2_ms = _median_ms(lambda: run_repo_xray(root, max_files=lim))
        finally:
            _native_loader.get_stage4_lib = orig_s4
        os.environ["PRISM_DISABLE_NATIVE"] = "1"
        p_ms = _median_ms(lambda: run_repo_xray(root, max_files=lim))
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        bd_s = " ".join(f"{k}={v:.1f}" for k, v in bd.items())
        print(f"{label:<12} | {p_ms:>8.1f} {s2_ms:>8.1f} {s7_ms:>8.1f} | {p_ms/max(0.01,s7_ms):>5.2f}x {s2_ms/max(0.01,s7_ms):>5.2f}x | {bd_s}")


if __name__ == "__main__":
    main()
