"""Unprofiled 3-run median benchmarks: Pure-Python P vs Stage 2 default (posture) vs Stage 4 full native C++20."""
from __future__ import annotations

import ast
import ctypes
import os
from pathlib import Path
import statistics
import time

from prism import _native_loader
from prism.cli import run_repo_xray
from prism.defects import assess_security_posture, scan_python_defects
from prism.skeleton import extract_ast_seam_edges, extract_python_skeleton

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRATCH_OSS = Path(
    "/Users/seangrady/.gemini/antigravity/brain/c94cd5df-8e7d-4c04-9f1f-5e5decafc537/scratch/oss"
)


def _load_py(root: Path, limit: int | None = None) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in sorted(root.rglob("*.py")):
        if any(part in {".git", ".venv", ".claude", "__pycache__", "_refactor_oracle_abc"} for part in p.parts):
            continue
        try:
            out[p.relative_to(root).as_posix()] = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if limit is not None and len(out) >= limit:
            break
    return out


def _median_ms(fn, runs: int = 3) -> float:
    fn()  # warmup
    ts = []
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        ts.append((time.perf_counter() - t0) * 1000.0)
    return statistics.median(ts)


def _cpp_parse_ms(lib, srcs: dict[str, str], flags: int) -> tuple[float, int, int]:
    encoded = []
    for p, s in srcs.items():
        if not s:
            continue
        try:
            pb, pk = _native_loader.make_prism_bytes(p.encode("utf-8"))
            sb, sk = _native_loader.make_prism_bytes(s.encode("utf-8"))
            encoded.append((pb, sb, pk, sk))
        except UnicodeEncodeError:
            pass

    ok_cnt = fb_cnt = 0

    def run():
        nonlocal ok_cnt, fb_cnt
        ok_cnt = fb_cnt = 0
        for pb, sb, _, _ in encoded:
            tp = ctypes.c_void_p()
            st = lib.prism_parse_py_to_tape(pb, sb, flags, 0, ctypes.byref(tp))
            if st == 0:
                ok_cnt += 1
                lib.prism_free_owned_tape(tp)
            else:
                fb_cnt += 1

    ms = _median_ms(run)
    return ms, ok_cnt, fb_cnt


def _cpp_defects_kernel_only_ms(lib, srcs: dict[str, str]) -> float:
    tapes = []
    handles = []
    keep = []
    for p, s in srcs.items():
        if not s or p.startswith("tests/") or "/tests/" in p:
            continue
        try:
            pb, pk = _native_loader.make_prism_bytes(p.encode("utf-8"))
            sb, sk = _native_loader.make_prism_bytes(s.encode("utf-8"))
        except UnicodeEncodeError:
            continue
        tp = ctypes.c_void_p()
        if lib.prism_parse_py_to_tape(pb, sb, _native_loader.PARSE_FLAG_DEFECTS, 0, ctypes.byref(tp)) == 0:
            handles.append(tp)
            tapes.append(lib.prism_owned_tape_view(tp).contents)
            keep.extend((pk, sk))
    if not tapes:
        return 0.0
    arr = (_native_loader.PrismAstTape * len(tapes))(*tapes)

    def run():
        out = _native_loader.PrismDefectBatchOut(struct_size=ctypes.sizeof(_native_loader.PrismDefectBatchOut))
        lib.prism_scan_python_defects_tape_batch(arr, len(tapes), 200, ctypes.byref(out))
        lib.prism_free_defect_batch(ctypes.byref(out))

    ms = _median_ms(run)
    for tp in handles:
        lib.prism_free_owned_tape(tp)
    return ms


def main() -> None:
    lib = _native_loader.get_stage4_lib()
    assert lib is not None, "Stage 4 native library required"

    targets = [
        ("prism-30f", REPO_ROOT / "prism", 30),
        ("prism-full", REPO_ROOT / "prism", None),
        ("pip-200f", SCRATCH_OSS / "pip", 200),
        ("pip-700f", SCRATCH_OSS / "pip", 700),
        ("fmt-5f", SCRATCH_OSS / "fmt", 50),
    ]
    print(f"{'Target':<12} {'N':>4} | {'py_ast':>7} {'c_parse':>7} {'spd':>6} {'ok/tot':>8} | "
          f"{'py_def':>7} {'s4_def':>7} {'c_kern':>7} {'spd':>6} | "
          f"{'py_skl':>7} {'s4_skl':>7} {'spd':>6} | "
          f"{'py_sm':>7} {'s4_sm':>7} {'spd':>6} | "
          f"{'py_xray':>7} {'s2_xray':>7} {'s4_xray':>7} {'s4/p':>6} {'s4/s2':>6}")
    print("-" * 190)

    for label, root, lim in targets:
        if not root.is_dir():
            continue
        srcs = _load_py(root, limit=lim)
        n = len(srcs)
        xray_lim = lim if lim is not None else 1000

        # Parse breakout
        def py_ast_all():
            for p, s in srcs.items():
                try:
                    ast.parse(s, filename=p)
                except (SyntaxError, ValueError):
                    pass

        py_ast_ms = _median_ms(py_ast_all)
        c_parse_ms, ok_c, fb_c = _cpp_parse_ms(lib, srcs, _native_loader.PARSE_FLAG_DEFECTS)
        c_kern_ms = _cpp_defects_kernel_only_ms(lib, srcs)

        # Defects
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        os.environ.pop("PRISM_ENABLE_STAGE3_TAPE", None)
        s4_def_ms = _median_ms(lambda: scan_python_defects(srcs, max_findings=200))
        s4_skl_evs: dict = {}
        def run_s4_skl():
            nonlocal s4_skl_evs
            s4_skl_evs = {p: extract_python_skeleton(s, p) for p, s in srcs.items()}
        s4_skl_ms = _median_ms(run_s4_skl)
        all_evs = [e for es in s4_skl_evs.values() for e in es]
        s4_sm_ms = _median_ms(lambda: extract_ast_seam_edges(all_evs, srcs))
        s4_xray_ms = _median_ms(lambda: run_repo_xray(root, max_files=xray_lim))

        # Stage 2 default (posture native, tape off, Stage 4 disabled)
        orig_get_s4 = _native_loader.get_stage4_lib
        _native_loader.get_stage4_lib = lambda: None
        try:
            s2_xray_ms = _median_ms(lambda: run_repo_xray(root, max_files=xray_lim))
        finally:
            _native_loader.get_stage4_lib = orig_get_s4

        # Pure-Python P
        os.environ["PRISM_DISABLE_NATIVE"] = "1"
        py_def_ms = _median_ms(lambda: scan_python_defects(srcs, max_findings=200))
        py_skl_ms = _median_ms(lambda: {p: extract_python_skeleton(s, p) for p, s in srcs.items()})
        py_sm_ms = _median_ms(lambda: extract_ast_seam_edges(all_evs, srcs))
        py_xray_ms = _median_ms(lambda: run_repo_xray(root, max_files=xray_lim))
        os.environ.pop("PRISM_DISABLE_NATIVE", None)

        print(
            f"{label:<12} {n:>4} | {py_ast_ms:>7.1f} {c_parse_ms:>7.1f} {py_ast_ms/max(0.01,c_parse_ms):>5.2f}x {ok_c:>3}/{ok_c+fb_c:<4} | "
            f"{py_def_ms:>7.1f} {s4_def_ms:>7.1f} {c_kern_ms:>7.1f} {py_def_ms/max(0.01,s4_def_ms):>5.2f}x | "
            f"{py_skl_ms:>7.1f} {s4_skl_ms:>7.1f} {py_skl_ms/max(0.01,s4_skl_ms):>5.2f}x | "
            f"{py_sm_ms:>7.1f} {s4_sm_ms:>7.1f} {py_sm_ms/max(0.01,s4_sm_ms):>5.2f}x | "
            f"{py_xray_ms:>7.1f} {s2_xray_ms:>7.1f} {s4_xray_ms:>7.1f} {py_xray_ms/max(0.01,s4_xray_ms):>5.2f}x {s2_xray_ms/max(0.01,s4_xray_ms):>5.2f}x"
        )

    # Stage 2 posture standalone check (prism-full)
    srcs_full = _load_py(REPO_ROOT / "prism")
    os.environ.pop("PRISM_DISABLE_NATIVE", None)
    s2_post_ms = _median_ms(lambda: assess_security_posture(srcs_full, defects=(), top_hotspots=5))
    os.environ["PRISM_DISABLE_NATIVE"] = "1"
    py_post_ms = _median_ms(lambda: assess_security_posture(srcs_full, defects=(), top_hotspots=5))
    os.environ.pop("PRISM_DISABLE_NATIVE", None)
    print(f"\nStage 2 posture (prism-full, {len(srcs_full)}f): native={s2_post_ms:.1f}ms vs py={py_post_ms:.1f}ms ({py_post_ms/max(0.01,s2_post_ms):.2f}x)")


if __name__ == "__main__":
    main()
