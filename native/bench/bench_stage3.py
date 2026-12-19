"""Unprofiled 3-run median benchmark for Stage 3: AST parse vs tape-build vs C++ kernel vs end-to-end."""
from __future__ import annotations

import ast
import ctypes
import os
from pathlib import Path
import statistics
import sys
import time

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from prism import _native_loader
from prism._ast_tape import build_ast_tape
from prism.cli import run_repo_xray
from prism.defects import assess_security_posture, scan_python_defects
from prism.skeleton import _seam_short_name, extract_ast_seam_edges, extract_python_skeleton

SCRATCH_OSS = Path(
    "/Users/seangrady/.gemini/antigravity/brain/c94cd5df-8e7d-4c04-9f1f-5e5decafc537/scratch/oss"
)


def _median_ms(fn, runs: int = 3) -> float:
    samples = []
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000.0)
    return statistics.median(samples)


def _load_py(root: Path, limit: int | None = None) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in sorted(root.rglob("*.py")):
        if any(part in {".git", ".venv", "__pycache__", "_refactor_oracle_abc"} for part in p.parts):
            continue
        out[p.relative_to(root).as_posix()] = p.read_text(encoding="utf-8", errors="replace")
        if limit and len(out) >= limit:
            break
    return out


def _bench_corpus(name: str, root: Path, max_files: int) -> None:
    lib = _native_loader.get_stage3_lib()
    assert lib is not None, "Stage 3 native lib not loaded"
    srcs = _load_py(root, limit=max_files)
    elig = [(p, s) for p, s in sorted(srcs.items()) if p.endswith(".py") and "/tests/" not in f"/{p}"]
    # Pre-parse once to separate AST parse from tape-build and C++ kernel.
    parsed = []
    parse_samples = []
    for _ in range(3):
        t0 = time.perf_counter()
        parsed = []
        for p, s in elig:
            try:
                parsed.append((p, s, ast.parse(s, filename=p)))
            except (SyntaxError, ValueError):
                pass
        parse_samples.append((time.perf_counter() - t0) * 1000.0)
    parse_ms = statistics.median(parse_samples)

    # Defect tape-build vs C++ kernel
    def_bundles = []
    tb_def_samples = []
    for _ in range(3):
        t0 = time.perf_counter()
        def_bundles = [
            b for p, s, t in parsed
            if (b := build_ast_tape(p, s, t, include_defects=True)) is not None
        ]
        tb_def_samples.append((time.perf_counter() - t0) * 1000.0)
    tb_def_ms = statistics.median(tb_def_samples)

    tape_arr = (_native_loader.PrismAstTape * len(def_bundles))()
    for i, b in enumerate(def_bundles):
        tape_arr[i] = b.tape

    def _run_def_cpp():
        out = _native_loader.PrismDefectBatchOut(struct_size=ctypes.sizeof(_native_loader.PrismDefectBatchOut))
        st = lib.prism_scan_python_defects_tape_batch(tape_arr, len(def_bundles), 200, ctypes.byref(out))
        assert st == 0
        lib.prism_free_defect_batch(ctypes.byref(out))

    def_cpp_ms = _median_ms(_run_def_cpp)

    # Skeleton tape-build vs C++ kernel
    skel_bundles = []
    tb_skel_samples = []
    for _ in range(3):
        t0 = time.perf_counter()
        skel_bundles = [
            b for p, s, t in parsed
            if (b := build_ast_tape(p, s, t, include_skeleton=True)) is not None
        ]
        tb_skel_samples.append((time.perf_counter() - t0) * 1000.0)
    tb_skel_ms = statistics.median(tb_skel_samples)

    def _run_skel_cpp():
        for b in skel_bundles:
            out = _native_loader.PrismSkelBatchOut(struct_size=ctypes.sizeof(_native_loader.PrismSkelBatchOut))
            st = lib.prism_extract_python_skeleton_tape(
                ctypes.byref(b.tape), _native_loader.SKEL_OPT_COMPUTE_TERMS, ctypes.byref(out)
            )
            assert st == 0
            lib.prism_free_skel_batch(ctypes.byref(out))

    skel_cpp_ms = _median_ms(_run_skel_cpp)

    # Seam tape-build vs C++ kernel
    os.environ.pop("PRISM_DISABLE_NATIVE", None)
    all_evs = []
    for p, s, t in parsed:
        all_evs.extend(extract_python_skeleton(s, p, tree=t))
    seam_bundles = []
    tb_seam_samples = []
    for _ in range(3):
        t0 = time.perf_counter()
        seam_bundles = [
            (p, b) for p, s, t in parsed
            if (b := build_ast_tape(p, s, t)) is not None
        ]
        tb_seam_samples.append((time.perf_counter() - t0) * 1000.0)
    tb_seam_ms = statistics.median(tb_seam_samples)
    p2i = {p: i for i, (p, _) in enumerate(seam_bundles)}
    stapes = (_native_loader.PrismAstTape * len(seam_bundles))()
    for i, (_, b) in enumerate(seam_bundles):
        stapes[i] = b.tape
    callable_kinds = frozenset({"func", "async_func", "function", "method", "async_method", "class"})
    evs_f = [e for e in all_evs if e.path in p2i]
    ev_arr = (_native_loader.PrismSeamEventIn * len(evs_f))()
    keep = []
    for i, e in enumerate(evs_f):
        eb, ek = _native_loader.make_prism_bytes(e.event_id.encode("utf-8"))
        sb, sk = _native_loader.make_prism_bytes(_seam_short_name(e).encode("utf-8"))
        keep.extend((ek, sk))
        ev_arr[i] = _native_loader.PrismSeamEventIn(
            file_index=p2i[e.path],
            start_line=e.start_line,
            end_line=e.end_line,
            is_callable=1 if e.kind in callable_kinds else 0,
            is_class=1 if e.kind == "class" else 0,
            event_id=eb,
            short_name=sb,
        )
    std_names = sorted(sys.stdlib_module_names)
    std_arr = (_native_loader.PrismBytes * len(std_names))()
    for i, sn in enumerate(std_names):
        sb, sk = _native_loader.make_prism_bytes(sn.encode("utf-8"))
        std_arr[i] = sb
        keep.append(sk)

    def _run_seam_cpp():
        out = _native_loader.PrismSeamEdgeBatchOut(struct_size=ctypes.sizeof(_native_loader.PrismSeamEdgeBatchOut))
        st = lib.prism_extract_ast_seam_edges_tape(
            stapes, len(seam_bundles), ev_arr, len(evs_f), std_arr, len(std_names), ctypes.byref(out)
        )
        assert st == 0
        lib.prism_free_seam_batch(ctypes.byref(out))

    seam_cpp_ms = _median_ms(_run_seam_cpp)

    # Pure-Python comparisons (same pre-parsed or full)
    os.environ["PRISM_DISABLE_NATIVE"] = "1"
    def_py_ms = _median_ms(lambda: scan_python_defects(srcs, max_findings=200))
    skel_py_ms = _median_ms(lambda: [extract_python_skeleton(s, p, tree=t) for p, s, t in parsed])
    seam_py_ms = _median_ms(lambda: extract_ast_seam_edges(evs_f, {p: s for p, s, _ in parsed}))
    post_py_ms = _median_ms(lambda: assess_security_posture(srcs))
    xray_py_ms = _median_ms(lambda: run_repo_xray(root, max_files=max_files))

    os.environ.pop("PRISM_DISABLE_NATIVE", None)
    def_nat_e2e_ms = _median_ms(lambda: scan_python_defects(srcs, max_findings=200))
    skel_nat_e2e_ms = _median_ms(lambda: [extract_python_skeleton(s, p, tree=t) for p, s, t in parsed])
    seam_nat_e2e_ms = _median_ms(lambda: extract_ast_seam_edges(evs_f, {p: s for p, s, _ in parsed}))
    post_nat_ms = _median_ms(lambda: assess_security_posture(srcs))
    xray_nat_ms = _median_ms(lambda: run_repo_xray(root, max_files=max_files))

    print(f"\n=== {name} (files={len(srcs)}, parsed_elig={len(parsed)}, events={len(evs_f)}) ===")
    print(f"  ast.parse (Python):       {parse_ms:8.2f} ms")
    print(f"  defects  tape_build:      {tb_def_ms:8.2f} ms | cpp_kernel: {def_cpp_ms:7.2f} ms | nat_api: {def_nat_e2e_ms:8.2f} ms | py_api: {def_py_ms:8.2f} ms ({def_py_ms / max(0.01, def_nat_e2e_ms):.2f}x api, {(def_py_ms - parse_ms) / max(0.01, def_cpp_ms):.2f}x kernel-only)")
    print(f"  skeleton tape_build:      {tb_skel_ms:8.2f} ms | cpp_kernel: {skel_cpp_ms:7.2f} ms | nat_api: {skel_nat_e2e_ms:8.2f} ms | py_api: {skel_py_ms:8.2f} ms ({skel_py_ms / max(0.01, skel_nat_e2e_ms):.2f}x api)")
    print(f"  seams    tape_build:      {tb_seam_ms:8.2f} ms | cpp_kernel: {seam_cpp_ms:7.2f} ms | nat_api: {seam_nat_e2e_ms:8.2f} ms | py_api: {seam_py_ms:8.2f} ms ({seam_py_ms / max(0.01, seam_nat_e2e_ms):.2f}x api)")
    print(f"  posture  (no tape):       nat={post_nat_ms:8.2f} ms | py={post_py_ms:8.2f} ms ({post_py_ms / max(0.01, post_nat_ms):.2f}x)")
    print(f"  run_repo_xray e2e:        nat={xray_nat_ms:8.2f} ms | py={xray_py_ms:8.2f} ms ({xray_py_ms / max(0.01, xray_nat_ms):.2f}x)")


def main() -> None:
    _bench_corpus("prism-30f", REPO_ROOT / "prism", 30)
    _bench_corpus("prism-full", REPO_ROOT / "prism", 1000)
    pip = SCRATCH_OSS / "pip"
    if pip.is_dir():
        _bench_corpus("oss-pip-200f", pip, 200)


if __name__ == "__main__":
    main()
