"""Honest batch micro-benchmarks: C++20 libc-only kernels (ctypes) vs optimized Python P."""
from __future__ import annotations

import ctypes
from pathlib import Path
import random
import sys
import time

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from prism._numeric import tarjan_sccs
from prism.bands import _compute_text_spectrum
from prism.defects import assess_security_posture
from prism.eidophone import _jacobi_eigh
from prism.llm_anatomy import infer_llm_band
from prism.skeleton_types import _novelty_crest, _terms, estimate_tokens, infer_se_band
from tests.test_native_kernels import (
    PrismPostureHotspot,
    PrismPostureResult,
    PrismSpectrumResult,
    _load_lib,
    _make_pb_array,
    _pb_one,
)


def main() -> None:
    lib = _load_lib()
    if lib is None:
        raise SystemExit("Build native library first with PRISM_BUILD_KERNELS=1 ./native/build.sh")

    py_files = sorted((REPO_ROOT / "prism").glob("*.py"))
    paths = [f"prism/{p.name}" for p in py_files]
    srcs = [p.read_text(encoding="utf-8") for p in py_files]
    sources_map = dict(zip(paths, srcs))
    total_mb = sum(len(s.encode("utf-8")) for s in srcs) / (1024 * 1024)
    print(f"Corpus: {len(srcs)} files in prism/, {total_mb:.2f} MiB\n")
    print(f"{'Kernel (batch)':<34} {'Python P (ms)':>14} {'Native C++ (ms)':>16} {'Speedup':>10}")
    print("-" * 78)

    def bench(name: str, py_fn, c_fn, rounds: int = 5):
        py_fn(); c_fn()  # warmup
        t0 = time.perf_counter()
        for _ in range(rounds): py_fn()
        py_ms = (time.perf_counter() - t0) * 1000 / rounds
        t0 = time.perf_counter()
        for _ in range(rounds): c_fn()
        c_ms = (time.perf_counter() - t0) * 1000 / rounds
        print(f"{name:<34} {py_ms:>14.3f} {c_ms:>16.3f} {py_ms / max(c_ms, 1e-9):>9.2f}x")

    # Prepare ctypes buffers ONCE outside timing for realistic batch FFI boundary
    pa, kpa = _make_pb_array(paths)
    sa, ksa = _make_pb_array(srcs)
    ea, kea = _make_pb_array([""] * len(paths))
    fdefs = (ctypes.c_uint32 * len(paths))()

    # 1. estimate_tokens batch
    out_t = (ctypes.c_uint32 * len(srcs))()
    bench("estimate_tokens (batch)",
          lambda: [estimate_tokens(s) for s in srcs],
          lambda: lib.prism_estimate_tokens_batch(sa, len(srcs), out_t), rounds=20)

    # 2. novelty_crest batch
    out_c = (ctypes.c_double * len(srcs))()
    bench("novelty_crest (batch)",
          lambda: [_novelty_crest(s) for s in srcs],
          lambda: lib.prism_novelty_crest_batch(sa, len(srcs), out_c), rounds=5)

    # 3. infer_se_band batch (cold uncached paths simulated with unique suffixes? Measure live cached vs native!)
    out_b = (ctypes.c_uint8 * len(paths))()
    bench("infer_se_band (cached Py vs C++)",
          lambda: [infer_se_band(p) for p in paths],
          lambda: lib.prism_infer_se_band_batch(pa, ea, len(paths), out_b), rounds=50)

    # 4. compute_text_spectrum batch (ALL prism/*.py)
    spec_res = (PrismSpectrumResult * len(srcs))()
    for i in range(len(srcs)): spec_res[i].struct_size = ctypes.sizeof(PrismSpectrumResult)
    bench("compute_text_spectrum (all)",
          lambda: [_compute_text_spectrum(s, p) for p, s in zip(paths, srcs)],
          lambda: lib.prism_compute_text_spectrum_batch(sa, pa, len(srcs), spec_res), rounds=3)

    # 5. assess_security_posture (ALL prism/*.py)
    pr = PrismPostureResult(); pr.struct_size = ctypes.sizeof(PrismPostureResult)
    hs = (PrismPostureHotspot * 5)(); tbhs = (PrismPostureHotspot * 5)()
    bench("assess_security_posture (all)",
          lambda: assess_security_posture(sources_map, dependency_cycles=0),
          lambda: lib.prism_assess_security_posture(pa, sa, fdefs, len(paths), 0, 0, 5, ctypes.byref(pr), hs, 5, tbhs, 5), rounds=3)

    # 6. infer_llm_band batch (ALL prism/*.py)
    out_lb = (ctypes.c_uint8 * len(paths))()
    bench("infer_llm_band (all)",
          lambda: [infer_llm_band(p, s) for p, s in zip(paths, srcs)],
          lambda: lib.prism_infer_llm_band_batch(pa, sa, ea, ea, len(paths), out_lb), rounds=10)

    # 7. eigh (dense 48x48 symmetric matrix)
    rng = random.Random(7)
    n = 48
    mat = [[0.0] * n for _ in range(n)]
    flat = (ctypes.c_double * (n * n))()
    for i in range(n):
        for j in range(i, n):
            v = rng.uniform(-1.0, 1.0)
            mat[i][j] = mat[j][i] = v
            flat[i * n + j] = flat[j * n + i] = v
    ev = (ctypes.c_double * n)(); vec = (ctypes.c_double * (n * n))()
    bench("eigh Householder+QL (48x48)",
          lambda: _jacobi_eigh(mat),
          lambda: lib.prism_eigh(n, flat, ev, vec), rounds=10)

    # 8. tarjan_sccs (1000-node random directed graph, avg deg 4)
    gn = 1000
    adj = [[] for _ in range(gn)]
    rp = [0]; ci = []
    for u in range(gn):
        for _ in range(4):
            v = rng.randrange(gn)
            adj[u].append(v); ci.append(v)
        rp.append(len(ci))
    rp_c = (ctypes.c_uint32 * len(rp))(*rp)
    ci_c = (ctypes.c_uint32 * len(ci))(*ci)
    on_c = (ctypes.c_uint32 * gn)()
    oo_c = (ctypes.c_uint32 * (gn + 1))()
    ns_c = ctypes.c_size_t(0)
    bench("tarjan_sccs (1000n, 4000e)",
          lambda: tarjan_sccs(gn, adj),
          lambda: lib.prism_tarjan_sccs(gn, rp_c, ci_c, on_c, gn, oo_c, gn + 1, ctypes.byref(ns_c)), rounds=20)

    del kpa, ksa, kea


if __name__ == "__main__":
    main()
