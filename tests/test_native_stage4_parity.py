"""Stage 4 differential parity & native-vs-fallback coverage suite.

Verifies the libc-only C++20 Python 3.10-3.15 lexer/parser emitting PrismAstTape directly
matches pure-Python `P` (`PRISM_DISABLE_NATIVE=1`) with exact parity and high native coverage
(with per-file fail-closed fallback for unsupported syntax/surrogates).
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path

import pytest

from prism import _native_loader
from prism.cli import run_repo_xray
from prism.defects import assess_security_posture, scan_python_defects
from prism.skeleton import extract_ast_seam_edges, extract_python_skeleton

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRATCH_OSS = Path(
    "/Users/seangrady/.gemini/antigravity/brain/c94cd5df-8e7d-4c04-9f1f-5e5decafc537/scratch/oss"
)


def _require_stage4():
    if os.environ.get("PRISM_DISABLE_NATIVE") == "1":
        pytest.skip("PRISM_DISABLE_NATIVE=1 active")
    lib = _native_loader.get_stage4_lib()
    if lib is None:
        if os.environ.get("PRISM_REQUIRE_NATIVE") == "1":
            pytest.fail("PRISM_REQUIRE_NATIVE=1 but Stage 4 native library failed to load")
        pytest.skip("Stage 4 native library not built")
    return lib


def _load_py_sources(root: Path, limit: int | None = None) -> dict[str, str]:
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


def _instrument_stage4(monkeypatch, lib):
    counts = {
        "defects_raw_batch": 0,
        "defects_files_native": 0,
        "defects_files_fallback": 0,
        "defects_last_statuses": [],
        "skel_raw": 0,
        "skel_raw_ok": 0,
        "seam_raw": 0,
        "defects_s3_tape": 0,
        "skel_s3_tape": 0,
        "posture": 0,
    }
    orig_d = lib.prism_scan_python_defects_raw_batch
    orig_sk = lib.prism_extract_python_skeleton_raw
    orig_sm = lib.prism_extract_ast_seam_edges_raw
    orig_s3d = lib.prism_scan_python_defects_tape_batch
    orig_s3k = lib.prism_extract_python_skeleton_tape
    orig_po = lib.prism_assess_security_posture

    def wrap_d(files, file_count, max_findings, out, status_arr):
        counts["defects_raw_batch"] += 1
        st = orig_d(files, file_count, max_findings, out, status_arr)
        if st == _native_loader.PRISM_OK:
            batch_st = {}
            for i in range(file_count):
                fp = ctypes.string_at(files[i].path.ptr, files[i].path.len).decode("utf-8")
                batch_st[fp] = int(status_arr[i])
                if status_arr[i] == 0:
                    counts["defects_files_native"] += 1
                else:
                    counts["defects_files_fallback"] += 1
            counts["defects_last_statuses"].append(batch_st)
        return st

    def wrap_sk(*args):
        counts["skel_raw"] += 1
        st = orig_sk(*args)
        if st == _native_loader.PRISM_OK:
            counts["skel_raw_ok"] += 1
        return st

    def wrap_sm(*args):
        counts["seam_raw"] += 1
        return orig_sm(*args)

    def wrap_s3d(*args):
        counts["defects_s3_tape"] += 1
        return orig_s3d(*args)

    def wrap_s3k(*args):
        counts["skel_s3_tape"] += 1
        return orig_s3k(*args)

    def wrap_po(*args):
        counts["posture"] += 1
        return orig_po(*args)

    monkeypatch.setattr(lib, "prism_scan_python_defects_raw_batch", wrap_d)
    monkeypatch.setattr(lib, "prism_extract_python_skeleton_raw", wrap_sk)
    monkeypatch.setattr(lib, "prism_extract_ast_seam_edges_raw", wrap_sm)
    monkeypatch.setattr(lib, "prism_scan_python_defects_tape_batch", wrap_s3d)
    monkeypatch.setattr(lib, "prism_extract_python_skeleton_tape", wrap_s3k)
    monkeypatch.setattr(lib, "prism_assess_security_posture", wrap_po)
    return counts


def test_stage4_abi_flags_and_default_active(monkeypatch):
    lib = _require_stage4()
    info = _native_loader.PrismAbiInfo(struct_size=ctypes.sizeof(_native_loader.PrismAbiInfo))
    assert lib.prism_abi_get_info(ctypes.byref(info)) == _native_loader.PRISM_OK
    assert info.flags & _native_loader.PRISM_ABI_FLAG_HAS_KERNELS
    assert info.flags & _native_loader.PRISM_ABI_FLAG_HAS_STAGE3
    assert info.flags & _native_loader.PRISM_ABI_FLAG_HAS_STAGE4
    assert info.flags & _native_loader.PRISM_ABI_FLAG_NO_EXCEPTIONS
    assert info.flags & _native_loader.PRISM_ABI_FLAG_LIBC_ONLY

    # Stage 4 runs by default WITHOUT PRISM_ENABLE_STAGE3_TAPE=1; Stage 3 tape stays off.
    counts = _instrument_stage4(monkeypatch, lib)
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    monkeypatch.delenv("PRISM_ENABLE_STAGE3_TAPE", raising=False)
    srcs = {"pkg/a.py": "import yaml\ndef f(x):\n    return yaml.load(x)\n"}
    d = scan_python_defects(srcs, max_findings=10)
    assert len(d) == 1
    ev = extract_python_skeleton(srcs["pkg/a.py"], "pkg/a.py")
    assert len(ev) == 2
    assess_security_posture(srcs, defects=d, top_hotspots=2)
    assert counts["defects_raw_batch"] == 1
    assert counts["defects_files_native"] == 1
    assert counts["skel_raw"] == 1
    assert counts["posture"] == 1
    assert counts["defects_s3_tape"] == 0
    assert counts["skel_s3_tape"] == 0


def test_stage4_per_file_fail_closed_fallback(monkeypatch):
    lib = _require_stage4()
    counts = _instrument_stage4(monkeypatch, lib)
    srcs = {
        "pkg/ok_yaml.py": "import yaml\ndef f(x):\n    return yaml.load(x)\n",
        "pkg/ok_elif.py": "def g(x):\n    if x == 1:\n        return 1\n    elif x == 1:\n        return 2\n    return 0\n",
        "pkg/ok_noqa.py": (
            "import yaml\n"
            "x = yaml.load(y)  # noqa: S506\n"
            "a = yaml.load(y)  ## noqa: S506\n"
            "b = yaml.load(y)  # why # noqa: S506\n"
            "c = yaml.load(y)  #\x1cnoqa: S506\n"
        ),
        "pkg/ok_bare.py": "if x or 'truthy':\n    pass\nraise\n",
        "pkg/ok_unistr_esc.py": "CS = '\\\\ud800-\\\\udbff'\nimport yaml\nyaml.load(CS)\n",
        "pkg/bad_syntax.py": "def (:\n",
        "pkg/bad_surrogate.py": "x = '\ud800'\nimport yaml\nyaml.load(x)\n",
        "pkg/bad_tstr.py": "x = t'hello {a}'\n",
        "pkg/bad_nonascii_id.py": "café = 1\nimport yaml\nyaml.load(café)\n",
        "pkg/bad_nul.py": "x = 'a\x00b'\nimport yaml\nyaml.load(x)\n",
        "pkg/bad_oct.py": "x = 0777\n",
        "pkg/bad_09.py": "x = 09\n",
        "pkg/bad_num_dd.py": "x = 1__0\n",
        "pkg/bad_num_tr.py": "x = 1_\n",
        "pkg/bad_num_du.py": "x = 1._5\n",
        "pkg/bad_gen_arg.py": "f(a, x for x in y)\n",
        "pkg/empty.py": "",
    }
    for cap in (1, 2, 50):
        monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
        monkeypatch.delenv("PRISM_ENABLE_STAGE3_TAPE", raising=False)
        nat = scan_python_defects(srcs, max_findings=cap)
        monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
        py = scan_python_defects(srcs, max_findings=cap)
        assert nat == py, f"cap={cap}: nat={nat} != py={py}"
    # Verify exact per-file native vs fallback statuses (cannot be satisfied by swapping statuses!).
    assert len(counts["defects_last_statuses"]) == 3
    last = counts["defects_last_statuses"][-1]
    for ok_p in ("pkg/ok_yaml.py", "pkg/ok_elif.py", "pkg/ok_noqa.py", "pkg/ok_bare.py", "pkg/ok_unistr_esc.py", "pkg/empty.py"):
        assert last[ok_p] == 0, f"expected native status=0 for {ok_p}, got {last[ok_p]}"
    for fb_p in (
        "pkg/bad_syntax.py",
        "pkg/bad_tstr.py",
        "pkg/bad_nonascii_id.py",
        "pkg/bad_nul.py",
        "pkg/bad_oct.py",
        "pkg/bad_09.py",
        "pkg/bad_num_dd.py",
        "pkg/bad_num_tr.py",
        "pkg/bad_num_du.py",
        "pkg/bad_gen_arg.py",
    ):
        assert last[fb_p] != 0, f"expected fallback status!=0 for {fb_p}, got {last[fb_p]}"


def test_stage4_unparse_and_syntax_regressions(monkeypatch):
    import sys

    lib = _require_stage4()
    counts = _instrument_stage4(monkeypatch, lib)
    srcs = {
        "pkg/comp_tuple.py": (
            "def f():\n"
            "    return [(a, b, c) for a, b, c in ((1, 2, 3),)]\n"
            "@mark([(m, p, q) for p, q in ((1, 2),) for m in g(p)])\n"
            "def dec_fn(x: int | None = None, *, y: tuple[int, ...] = ()) -> str:\n"
            "    return (\n        'hello '\n        'world'\n    )\n"
        ),
        "pkg/call_gen_multi.py": (
            "@param('a, b', [*prod([xs], (d.name for d in xs))])\n"
            "@dec(sum(x for x in xs), (1).real, {**(a or b)})\n"
            "def test_it(a, b):\n"
            "    return f'{a!r:>4} {f\"inner {b}\"} { {1} } {b}'\n"
        ),
        "pkg/fstr_dbg_ws.py": "def g(x):\n    return f'{x = }'\n",
        "pkg/fstr_esc_brace.py": "def h(y):\n    return f'\\{{y}'\n",
        "pkg/match_async_with.py": (
            "@(\n    dec\n)\n"
            "async def handle(x):\n"
            "    async with (a() as c1, b() as c2):\n"
            "        match x:\n"
            "            case (1 | 2, {'k': v, **r}) if v:\n"
            "                return (yield c1)\n"
        ),
        "pkg/deep_binop.py": "def f(x):\n    return " + " + ".join(["x"] * 300) + "\n",
    }
    must_be_native = {"pkg/comp_tuple.py", "pkg/call_gen_multi.py", "pkg/match_async_with.py", "pkg/deep_binop.py"}
    if sys.version_info >= (3, 12):
        srcs["pkg/pep695_trystar.py"] = (
            "type Box[T: int] = list[T]\n"
            "async def handle(x):\n"
            "    try:\n"
            "        return x\n"
            "    except* ValueError:\n"
            "        return 0\n"
        )
        must_be_native.add("pkg/pep695_trystar.py")
    if sys.version_info >= (3, 13):
        srcs["pkg/pep696_default.py"] = "type Box2[T: int = int] = list[T]\n"
        must_be_native.add("pkg/pep696_default.py")
    for path, src in srcs.items():
        before_ok = counts["skel_raw_ok"]
        monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
        monkeypatch.delenv("PRISM_ENABLE_STAGE3_TAPE", raising=False)
        nat = extract_python_skeleton(src, path)
        if path in must_be_native:
            assert counts["skel_raw_ok"] == before_ok + 1, f"{path} unexpectedly fell back!"
        monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
        py = extract_python_skeleton(src, path)
        assert nat == py, f"{path}:\n  nat={nat}\n  py ={py}"


@pytest.mark.parametrize("corpus,limit,min_def_cov", [
    ("prism", None, 0.95),
    ("pip", 700, 0.98),
    ("fmt", 50, 1.00),
])
def test_stage4_corpus_parity_and_coverage(monkeypatch, corpus, limit, min_def_cov):
    lib = _require_stage4()
    root = (REPO_ROOT / "prism") if corpus == "prism" else (SCRATCH_OSS / corpus)
    if not root.is_dir():
        pytest.skip(f"Corpus missing: {root}")
    srcs = _load_py_sources(root, limit=limit)
    counts = _instrument_stage4(monkeypatch, lib)

    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    monkeypatch.delenv("PRISM_ENABLE_STAGE3_TAPE", raising=False)
    nat_def = scan_python_defects(srcs, max_findings=200)
    nat_skel = {p: extract_python_skeleton(s, p) for p, s in srcs.items()}
    all_evs = [ev for evs in nat_skel.values() for ev in evs]
    nat_out, nat_in = extract_ast_seam_edges(all_evs, srcs)

    eligible_cnt = counts["defects_files_native"] + counts["defects_files_fallback"]
    assert counts["defects_raw_batch"] == 1
    assert eligible_cnt > 0
    assert counts["defects_files_native"] / eligible_cnt >= min_def_cov, (
        f"{corpus}: native coverage {counts['defects_files_native']}/{eligible_cnt} < {min_def_cov}"
    )
    non_empty_cnt = sum(1 for s in srcs.values() if s.splitlines())
    assert counts["skel_raw_ok"] >= non_empty_cnt - 35
    assert counts["seam_raw"] == 1
    assert counts["defects_s3_tape"] == 0
    assert counts["skel_s3_tape"] == 0

    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py_def = scan_python_defects(srcs, max_findings=200)
    py_skel = {p: extract_python_skeleton(s, p) for p, s in srcs.items()}
    py_out, py_in = extract_ast_seam_edges(all_evs, srcs)

    assert nat_def == py_def
    for p in srcs:
        assert nat_skel[p] == py_skel[p], f"{corpus}:{p}:\n  nat={nat_skel[p]}\n  py ={py_skel[p]}"
    assert dict(nat_out) == dict(py_out)
    assert dict(nat_in) == dict(py_in)


@pytest.mark.parametrize("target,max_files", [
    ("prism", 30),
    ("prism", 1000),
    ("pip", 200),
    ("fmt", 200),
])
def test_stage4_run_repo_xray_parity(monkeypatch, target, max_files):
    lib = _require_stage4()
    root = (REPO_ROOT / "prism") if target == "prism" else (SCRATCH_OSS / target)
    if not root.is_dir():
        pytest.skip(f"Target missing: {root}")
    counts = _instrument_stage4(monkeypatch, lib)
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    monkeypatch.delenv("PRISM_ENABLE_STAGE3_TAPE", raising=False)
    nat = run_repo_xray(root, max_files=max_files)
    assert counts["defects_raw_batch"] >= 1
    assert counts["posture"] >= 1
    assert counts["defects_s3_tape"] == 0
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py = run_repo_xray(root, max_files=max_files)
    nat.pop("elapsed_ms", None)
    py.pop("elapsed_ms", None)
    assert nat == py
