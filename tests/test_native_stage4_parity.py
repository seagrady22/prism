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
SCRATCH_OSS = Path(os.environ["PRISM_OSS_CORPUS"]) if os.environ.get("PRISM_OSS_CORPUS") else (REPO_ROOT / ".local_oss_corpus")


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
        if any(part in {".git", ".venv", ".claude", "__pycache__"} for part in p.parts):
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
        "imports_raw_batch": 0,
        "imports_files_native": 0,
        "fused_parse": 0,
        "fused_skel": 0,
        "fused_defects": 0,
        "fused_imports": 0,
    }
    orig_d = lib.prism_scan_python_defects_raw_batch
    orig_sk = lib.prism_extract_python_skeleton_raw
    orig_sm = lib.prism_extract_ast_seam_edges_raw
    orig_s3d = lib.prism_scan_python_defects_tape_batch
    orig_s3k = lib.prism_extract_python_skeleton_tape
    orig_po = lib.prism_assess_security_posture
    orig_imp = getattr(lib, "prism_extract_py_imports_raw_batch", None)
    orig_fp = getattr(lib, "prism_parse_py_batch_fused", None)
    orig_fsk = getattr(lib, "prism_batch_extract_skeleton", None)
    orig_fdf = getattr(lib, "prism_batch_scan_defects", None)
    orig_fim = getattr(lib, "prism_batch_extract_imports", None)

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
    if orig_imp is not None:
        def wrap_imp(files, file_count, out, status_arr):
            counts["imports_raw_batch"] += 1
            st = orig_imp(files, file_count, out, status_arr)
            if st == _native_loader.PRISM_OK:
                counts["imports_files_native"] += sum(1 for i in range(file_count) if status_arr[i] == 0)
            return st
        monkeypatch.setattr(lib, "prism_extract_py_imports_raw_batch", wrap_imp)
    if orig_fp is not None:
        def wrap_fp(*args):
            counts["fused_parse"] += 1
            return orig_fp(*args)
        monkeypatch.setattr(lib, "prism_parse_py_batch_fused", wrap_fp)
    if orig_fsk is not None:
        def wrap_fsk(*args):
            counts["fused_skel"] += 1
            return orig_fsk(*args)
        monkeypatch.setattr(lib, "prism_batch_extract_skeleton", wrap_fsk)
    if orig_fdf is not None:
        def wrap_fdf(*args):
            counts["fused_defects"] += 1
            return orig_fdf(*args)
        monkeypatch.setattr(lib, "prism_batch_scan_defects", wrap_fdf)
    if orig_fim is not None:
        def wrap_fim(*args):
            counts["fused_imports"] += 1
            return orig_fim(*args)
        monkeypatch.setattr(lib, "prism_batch_extract_imports", wrap_fim)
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


def test_stage4_adversarial_unparse_syntax_dump_and_ann(monkeypatch):
    import sys

    lib = _require_stage4()
    counts = _instrument_stage4(monkeypatch, lib)

    # 1) Unparse precedence / call ordering / BoolOp / Lambda / Await / 0x1f docstring regressions
    unparse_cases = {
        "pkg/star_prec.py": (
            "def f(\n"
            "    a=f(*(x and y)), b=f(*(x == y)), c=f(*(not x)),\n"
            "    d=[*(x and y)], e=[*(x == y)], g=[*(not x)],\n"
            "    h={*(x and y)}, i={*(x == y)}, j={**(x == y)},\n"
            "    k=(*(x and y),), l=(*(x == y),), m=(*(not x),),\n"
            "): pass\n"
        ),
        "pkg/await_bool_call.py": (
            "def f(\n"
            "    a=lambda: await (x ** y),\n"
            "    b=lambda: (await x) ** y,\n"
            "    c=lambda: await (await x),\n"
            "    d=lambda: (await x).attr,\n"
            "    e=lambda: -(await x),\n"
            "    g=lambda: await (-x),\n"
            "    h=x and y and (z == w),\n"
            "    i=x or y or (z and w),\n"
            "    j=call(a, b=1, *c, **d),\n"
            "    k=[v for v in (p if q else r) if (s if t else u)],\n"
            "    l=lambda p: p if q else r,\n"
            "    m=a if b else (lambda p: p),\n"
            "    n=(lambda p: p) if b else a,\n"
            "):\n"
            "    '\\x1fhello'\n"
            "    pass\n"
        ),
    }
    for path, src in unparse_cases.items():
        before_ok = counts["skel_raw_ok"]
        monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
        nat = extract_python_skeleton(src, path)
        assert counts["skel_raw_ok"] == before_ok + 1, f"{path} unexpectedly fell back!"
        after_nat_ok = counts["skel_raw_ok"]
        monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
        py = extract_python_skeleton(src, path)
        assert counts["skel_raw_ok"] == after_nat_ok, f"PRISM_DISABLE_NATIVE=1 failed to disable Stage 4 on {path}"
        assert nat == py, f"{path}:\n  nat={nat}\n  py ={py}"

    # 2) Invalid syntax that Stage 4 previously silently accepted MUST fail closed (status != 0)
    invalid_srcs = {
        "pkg/inv_del_tstar.py": "del (a, *b)\n",
        "pkg/inv_del_lstar.py": "del [a, *b]\n",
        "pkg/inv_ann_tup.py": "a, b: int\n",
        "pkg/inv_ann_list.py": "[a]: int\n",
        "pkg/inv_ann_star.py": "*a: int\n",
        "pkg/inv_tp_def.py": "def f[](): pass\n",
        "pkg/inv_tp_cls.py": "class C[]: pass\n",
        "pkg/inv_tp_alias.py": "type X[] = int\n",
        "pkg/inv_match_star_subj.py": "match *a:\n    case 1: pass\n",
        "pkg/inv_match_no_cases.py": "match x:\n    pass\n",
        "pkg/inv_match_bare_star.py": "match x:\n    case *r: pass\n",
        "pkg/inv_match_cplx.py": "match x:\n    case 1 + 2: pass\n",
        "pkg/inv_paren_star.py": "x = (*a)\n",
        "pkg/inv_dict_star_key.py": "x = {*a: 1}\n",
        "pkg/inv_call_kw_star.py": "f(**kw, *a)\n",
        "pkg/inv_call_gen_comma.py": "f(x for x in y,)\n",
        "pkg/inv_cls_gen.py": "class C(x for x in y): pass\n",
        "pkg/inv_bare_exc_star.py": "try: pass\nexcept*: pass\n",
        "pkg/inv_def_bare_star.py": "def f(*): pass\n",
        "pkg/inv_def_star_comma.py": "def f(a, *,): pass\n",
    }
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    _ = scan_python_defects(invalid_srcs, max_findings=50)
    last_st = counts["defects_last_statuses"][-1]
    for p in invalid_srcs:
        assert last_st[p] != 0, f"Stage 4 silently accepted invalid syntax in {p}"

    # 3) Duplicate-elif dump & eval_ann regressions must match pure Python exactly
    def_cases = {
        "pkg/elif_float.py": "def f(x):\n    if x == 1.0:\n        return 1\n    elif x == 1e0:\n        return 2\n",
        "pkg/elif_cplx.py": "def f(x):\n    if x == 1j:\n        return 1\n    elif x == 1.0j:\n        return 2\n",
        "pkg/elif_async_comp.py": "def f(a):\n    if [x for x in a]:\n        return 1\n    elif [x async for x in a]:\n        return 2\n",
        "pkg/elif_ann_paren.py": "def f():\n    if a:\n        x: int = 1\n    elif a:\n        (x): int = 1\n",
        "pkg/ann_ws.py": "import sys\ndef f(x: '  int'):\n    if x is sys.exc_info()[1]:\n        raise\n",
    }
    if sys.version_info >= (3, 14):
        def_cases["pkg/ann_tstr.py"] = "import sys\ndef f(x: 't\"a\"'):\n    if x is sys.exc_info()[1]:\n        raise\n"
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    nat_d = scan_python_defects(def_cases, max_findings=50)
    st_def = counts["defects_last_statuses"][-1]
    assert st_def["pkg/elif_float.py"] == 0
    assert st_def["pkg/elif_cplx.py"] == 0
    assert st_def["pkg/elif_async_comp.py"] == 0
    assert st_def["pkg/elif_ann_paren.py"] == 0
    # Eval-mode annotation edge cases intentionally fail closed per-file to pure Python.
    assert st_def["pkg/ann_ws.py"] != 0
    if sys.version_info >= (3, 14):
        assert st_def["pkg/ann_tstr.py"] != 0
    before_def_calls = counts["defects_raw_batch"]
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py_d = scan_python_defects(def_cases, max_findings=50)
    assert counts["defects_raw_batch"] == before_def_calls, "PRISM_DISABLE_NATIVE=1 failed to disable Stage 4 defects"
    assert nat_d == py_d, f"nat={nat_d}\npy ={py_d}"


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
    assert counts["fused_parse"] >= 1 or counts["defects_raw_batch"] >= 1
    assert counts["fused_defects"] >= 1 or counts["defects_raw_batch"] >= 1
    assert counts["posture"] >= 1
    assert counts["defects_s3_tape"] == 0
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py = run_repo_xray(root, max_files=max_files)
    nat.pop("elapsed_ms", None)
    py.pop("elapsed_ms", None)
    assert nat == py


def test_stage5_fuzz_regressions_and_depth_fallback(monkeypatch):
    import sys
    from prism.eidophone import build_code_graph

    lib = _require_stage4()
    counts = _instrument_stage4(monkeypatch, lib)

    # 1) Unparse regressions found by Stage 5 differential fuzzer (NamedExpr ATOM prec + bool.attr space)
    unp_cases = {
        "pkg/walrus.py": (
            "class C(B, k=(n := 0 + False)):\n"
            "    def m(self, x=(k := 1 if 'x' else 'y'), y=(p := a @ 'b')):\n"
            "        return (n := 1 if 'x' else 'y')\n"
        ),
        "pkg/bool_attr.py": (
            "def f(a=True.attr, b=+False.attr):\n"
            "    return b\n"
        ),
        "pkg/u_prefix.py": (
            "def f(a=u'\\u00e9', b=U'\\u00e9', c=u'a' 'b', d='a' u'b'):\n"
            "    return a\n"
        ),
    }
    for path, src in unp_cases.items():
        before_ok = counts["skel_raw_ok"]
        monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
        nat = extract_python_skeleton(src, path)
        assert counts["skel_raw_ok"] == before_ok + 1, f"{path} unexpectedly fell back"
        monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
        py = extract_python_skeleton(src, path)
        assert nat == py, f"{path}:\n  nat={nat}\n  py ={py}"

    # 2) Lexer fail-closed regressions: BOM, indented backslash continuation, bare CR + noqa, PEP 701 <3.12
    fb_cases = {
        "pkg/bom_yaml.py": "\ufeffimport yaml\nyaml.load(x)\n",
        "pkg/bs_ind.py": "def f():\n    x = 1\n  \\\n    return x\n",
        "pkg/cr_noqa.py": "import yaml\ryaml.load(x)  # noqa: S506\r",
        "pkg/deep_tar.py": "import tarfile\ndef f(x=" + "+".join(["1"] * 258) + "):\n    tarfile.open(x).extractall()\n",
        "pkg/good_yaml.py": "import yaml\na = yaml.load(x)\nb = yaml.load(y)\n",
        "pkg/eval_nl.py": "import sys\ndef f(x: 'int\\n+ 1'):\n    if x is sys.exc_info()[1]:\n        raise\n",
        "pkg/eval_cr.py": "import sys\ndef f(x: 'int\\r+ 1'):\n    if x is sys.exc_info()[1]:\n        raise\n",
        "pkg/eval_ff.py": "import sys\ndef f(x: 'int\\n\\f+ 1'):\n    if x is sys.exc_info()[1]:\n        raise\n",
        "pkg/eval_bs_eof.py": "import sys\ndef f(x: '\\nint \\\\\\r'):\n    if x is sys.exc_info()[1]:\n        raise\n",
    }
    if sys.version_info < (3, 12):
        fb_cases["pkg/pep701_cmt.py"] = "x = f'{a # c\n + 1}'\n"
        fb_cases["pkg/pep701_bs.py"] = "x = f\"{'\\n'}\"\n"
        fb_cases["pkg/pep701_q_st.py"] = "x = f'{'''a'''}'\n"

    for cap in (1, 10):
        monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
        nat_d = scan_python_defects(fb_cases, max_findings=cap)
        last_st = counts["defects_last_statuses"][-1]
        assert last_st["pkg/good_yaml.py"] == 0
        assert last_st["pkg/deep_tar.py"] != 0
        assert last_st["pkg/bom_yaml.py"] != 0
        assert last_st["pkg/bs_ind.py"] != 0
        assert last_st["pkg/cr_noqa.py"] != 0
        assert last_st["pkg/eval_nl.py"] != 0
        assert last_st["pkg/eval_cr.py"] != 0
        assert last_st["pkg/eval_ff.py"] != 0
        assert last_st["pkg/eval_bs_eof.py"] != 0
        if sys.version_info < (3, 12):
            assert last_st["pkg/pep701_cmt.py"] != 0
            assert last_st["pkg/pep701_bs.py"] != 0
            assert last_st["pkg/pep701_q_st.py"] != 0
        monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
        py_d = scan_python_defects(fb_cases, max_findings=cap)
        assert nat_d == py_d, f"cap={cap}: nat={nat_d}\npy ={py_d}"

    # 3) Direct extract_python_skeleton on BOM matches pure Python P identically
    bom_py = "\ufeffimport sys\ndef f(): return 1\n"
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    nat_bom_sk = extract_python_skeleton(bom_py, "bom.py")
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py_bom_sk = extract_python_skeleton(bom_py, "bom.py")
    assert nat_bom_sk == py_bom_sk

    # 4) Lazy _ast_cache: extract_llm_skeleton skips eager ast.parse() when Stage 4 C++20 is active
    from prism.llm_anatomy import extract_llm_skeleton

    cache: dict = {}
    before_ok = counts["skel_raw_ok"]
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    evs_nat = extract_llm_skeleton("def f(x: int) -> int:\n    return x\n", "lazy.py", reclassify_bands=False, _ast_cache=cache)
    assert cache == {}, f"Expected lazy _ast_cache to stay empty under Stage 4, got {list(cache)}"
    assert counts["skel_raw_ok"] == before_ok + 1
    assert len(evs_nat) == 1
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    evs_py = extract_llm_skeleton("def f(x: int) -> int:\n    return x\n", "lazy.py", reclassify_bands=False, _ast_cache=cache)
    assert "lazy.py" in cache and cache["lazy.py"] is not None
    assert evs_nat == evs_py

    # 5) Direct import-extractor parity + build_code_graph parity (assert native actually ran!)
    from prism.eidophone import _extract_py_imports_ast, _extract_py_imports_batch_stage4_native

    imp_cases = [
        ("pkg/sub/__init__.py", "from . import mod\nfrom .. import top\nfrom . import *\nfrom ...out import x\n"),
        ("pkg/ctrl.py", "try:\n    import a\nexcept Exception:\n    import b\nelse:\n    import c\nfinally:\n    import d\nmatch z:\n    case 1:\n        import e\n"),
        ("pkg/a.b.", "from . import sib\n"),
        ("pkg/bad_exc.py", "try:\n    import a\nexcept e := ValueError:\n    pass\n"),
    ]
    if sys.version_info >= (3, 11):
        imp_cases.append(("pkg/star.py", "try:\n    import a\nexcept* ValueError:\n    import b\n"))
    before_imp_calls = counts["imports_raw_batch"]
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    nat_imps = _extract_py_imports_batch_stage4_native(imp_cases)
    assert nat_imps is not None and counts["imports_raw_batch"] == before_imp_calls + 1
    assert "pkg/bad_exc.py" not in nat_imps  # must fail closed natively
    for rel, txt in imp_cases:
        if rel in nat_imps:
            assert nat_imps[rel] == _extract_py_imports_ast(txt, rel), f"import mismatch for {rel}"

    before_imp_files = counts["imports_files_native"]
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    g_nat = build_code_graph(REPO_ROOT / "prism", max_files=1000)
    assert counts["imports_raw_batch"] >= before_imp_calls + 2
    assert counts["imports_files_native"] > before_imp_files + 200
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    g_py = build_code_graph(REPO_ROOT / "prism", max_files=1000)
    assert g_nat.nodes == g_py.nodes
    assert g_nat.directed_edges == g_py.directed_edges
    assert g_nat.undirected_adj == g_py.undirected_adj
    assert g_nat.test_to_src == g_py.test_to_src


def test_stage8ab_regressions(monkeypatch):
    import ctypes
    from prism._native_loader import (
        PARSE_FLAG_DEFECTS,
        PRISM_OK,
        host_py_parse_flags,
        pack_raw_py_files,
    )
    from prism.skeleton import _extract_python_skeletons_from_fused

    lib = _require_stage4()
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)

    # 1) prism/skeleton.py:521: global non-OK clears pre-populated out_llm_bands cleanly
    items = [("a.py", "def f():\n    return 1\n")]
    fa, _keep, ok_idx, _ = pack_raw_py_files(items, PARSE_FLAG_DEFECTS | host_py_parse_flags())
    assert len(ok_idx) == 1
    bp = ctypes.c_void_p()
    sa = (ctypes.c_uint8 * 1)()
    assert lib.prism_parse_py_batch_fused(fa, 1, ctypes.byref(bp), sa) == PRISM_OK and bp.value
    try:
        orig_fn = lib.prism_batch_extract_skeleton
        monkeypatch.setattr(lib, "prism_batch_extract_skeleton", lambda *_a, **_kw: 3)
        stale = {"a.py": ("STALE",), "other.py": ("STALE2",)}
        res = _extract_python_skeletons_from_fused(
            bp, ["a.py"], [items[0][1]], compute_terms=False, want_llm_bands=True, out_llm_bands=stale
        )
        assert res == {}
        assert stale == {}
        # When want_llm_bands=False, caller dict must remain untouched even on global non-OK
        keep_d = {"other.py": ("MODEL",)}
        res_nw = _extract_python_skeletons_from_fused(
            bp, ["a.py"], [items[0][1]], compute_terms=False, want_llm_bands=False, out_llm_bands=keep_d
        )
        assert res_nw == {}
        assert keep_d == {"other.py": ("MODEL",)}
        monkeypatch.setattr(lib, "prism_batch_extract_skeleton", orig_fn)

        # Normal call populates out_llm_bands and replaces stale keys cleanly
        stale2 = {"a.py": ("STALE",)}
        res2 = _extract_python_skeletons_from_fused(
            bp, ["a.py"], [items[0][1]], compute_terms=False, want_llm_bands=True, out_llm_bands=stale2
        )
        assert "a.py" in res2 and "a.py" in stale2 and stale2["a.py"] != ("STALE",)
    finally:
        lib.prism_free_parsed_batch(bp)

    # 2) Stage 8a: _defects_regex.py, guard_tallies.py, lang_whitepaper.py all native with exact P parity
    target_paths = ["prism/_defects_regex.py", "prism/guard_tallies.py", "prism/lang_whitepaper.py"]
    src_map = {p: (REPO_ROOT / p).read_text(encoding="utf-8") for p in target_paths}
    py_items = list(src_map.items())
    fa2, _keep2, ok2, _ = pack_raw_py_files(py_items, PARSE_FLAG_DEFECTS | host_py_parse_flags())
    assert len(ok2) == len(py_items)
    bp2 = ctypes.c_void_p()
    sa2 = (ctypes.c_uint8 * len(ok2))()
    assert lib.prism_parse_py_batch_fused(fa2, len(ok2), ctypes.byref(bp2), sa2) == PRISM_OK and bp2.value
    try:
        assert list(sa2) == [0] * len(ok2)
        from prism._native_loader import PrismDefectBatchOut
        dbo = PrismDefectBatchOut()
        dbo.struct_size = ctypes.sizeof(PrismDefectBatchOut)
        ds2 = (ctypes.c_uint8 * len(ok2))()
        assert lib.prism_batch_scan_defects(bp2, 0, 0, ctypes.byref(dbo), ds2) == PRISM_OK
        assert list(ds2) == [0] * len(ok2), f"Unexpected defect fallback: {dict(zip(target_paths, ds2))}"
        lib.prism_free_defect_batch(ctypes.byref(dbo))
    finally:
        lib.prism_free_parsed_batch(bp2)

    nat_def = scan_python_defects(src_map, max_findings=200)
    nat_skl = {p: extract_python_skeleton(s, p) for p, s in src_map.items()}
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py_def = scan_python_defects(src_map, max_findings=200)
    py_skl = {p: extract_python_skeleton(s, p) for p, s in src_map.items()}
    assert nat_def == py_def
    assert nat_skl == py_skl

    # 3) Stage 8a/8b: non-ASCII UTF-8 signatures + fused novelty/llm_band + pkg/..py import parity
    from prism.eidophone import _extract_py_imports_ast, _extract_py_imports_batch_stage4_native
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    imp_res = _extract_py_imports_batch_stage4_native([("pkg/..py", "from . import sib\n")])
    assert imp_res is not None and imp_res["pkg/..py"] == _extract_py_imports_ast("from . import sib\n", "pkg/..py")

    uni_src = (
        "# em-dash \u2014 comment in file with 506\n"
        "import yaml\n"
        "def gr\u00e4de_eval(x: str = 'pass@1') -> str:\n"
        "    '''Doc with \u2014 dash and \u03b1.'''\n"
        "    r = rf\"\\\\end\\{{{x}\\}}\"\n"
        "    yaml.load(x)  # noqa: \u017f506\n"
        "    return r\n"
    )
    nat_u_skl = extract_python_skeleton(uni_src, "evals/uni_test.py")
    nat_u_def = scan_python_defects({"evals/uni_test.py": uni_src}, max_findings=20)
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    assert nat_u_skl == extract_python_skeleton(uni_src, "evals/uni_test.py")
    assert nat_u_def == scan_python_defects({"evals/uni_test.py": uni_src}, max_findings=20)

    # 4) Stage 8b review hardening: 3500-byte fused scan boundary, non-LF line endings, fast vs slow unpack parity
    import prism.skeleton as skel_mod
    from prism.llm_anatomy import extract_llm_skeleton, infer_llm_band

    pad3490 = " " * 3480
    b_cases = [
        ("b_kw.py", f'def fn():\n    s = """{pad3490} prompt quantization"""\n    return s\n'),
        ("b_res.py", f'def fn():\n    s = """{pad3490} swe-bench pass@10"""\n    return s\n'),
        ("b_uni.py", f'def fn():\n    s = """{pad3490} prompt\u00e9"""\n    return s\n'),
        ("b_crlf.py", "def fn():\r\n    return 'prompt attention'\r\n"),
        ("b_cr.py", "def fn():\r    return 'prompt attention'\r"),
        ("b_ff.py", "def fn():\n    return 'prompt\x0cquantize'\n"),
        ("b_ls.py", "def fn():\n    return 'prompt\u2028pass@1'\n"),
        ("caf\u00e9.py", "def fn(x='a\u2014b'):\n    return 'attention'\n"),
    ]
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    fa3, _keep3, ok3, _ = pack_raw_py_files(b_cases, PARSE_FLAG_DEFECTS | host_py_parse_flags())
    assert len(ok3) == len(b_cases)
    bp3 = ctypes.c_void_p()
    sa3 = (ctypes.c_uint8 * len(ok3))()
    assert lib.prism_parse_py_batch_fused(fa3, len(ok3), ctypes.byref(bp3), sa3) == PRISM_OK and bp3.value
    try:
        llm_fast: dict[str, tuple[str, ...]] = {}
        skl_fast = _extract_python_skeletons_from_fused(
            bp3, [p for p, _ in b_cases], [s for _, s in b_cases],
            compute_terms=True, want_llm_bands=True, out_llm_bands=llm_fast,
        )
        # Force slow ctypes fallback in _materialize_skel_batch and verify bit-exact match (incl. body_terms)
        monkeypatch.setattr(skel_mod, "_get_skel_item_struct", lambda: None)
        llm_slow: dict[str, tuple[str, ...]] = {}
        skl_slow = _extract_python_skeletons_from_fused(
            bp3, [p for p, _ in b_cases], [s for _, s in b_cases],
            compute_terms=True, want_llm_bands=True, out_llm_bands=llm_slow,
        )
        assert skl_fast == skl_slow
        assert llm_fast == llm_slow
        for p in skl_fast:
            assert [e.body_terms for e in skl_fast[p]] == [e.body_terms for e in skl_slow[p]]
    finally:
        lib.prism_free_parsed_batch(bp3)

    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    for p, src in b_cases:
        py_evs = extract_llm_skeleton(src, p, reclassify_bands=False)
        assert skl_fast[p] == py_evs
        if p in llm_fast:
            lines = src.splitlines()
            py_llm = tuple(
                infer_llm_band(p, "\n".join(lines[ev.start_line - 1 : ev.end_line]), title=ev.signature)
                for ev in py_evs
            )
            assert llm_fast[p] == py_llm
        if p in ("b_ff.py", "b_ls.py"):
            assert p not in llm_fast  # extra splitlines delimiters must opt out of fused llm_band


def test_stage8c_polyglot_native_parity(monkeypatch, tmp_path):
    """Stage 8c: C++20/Rust/TS/Go/Zig/Markdown native skeletonizers + fused LLM_BAND + run_repo_xray parity."""
    from prism import skeleton as skel_mod
    from prism.cli import run_repo_xray
    from prism.llm_anatomy import infer_llm_band
    from prism.skeleton import (
        _POLY_SUFFIX_TO_LANG,
        _extract_poly_skeletons_batch,
        extract_cpp_skeleton,
        extract_go_skeleton,
        extract_markdown_skeleton,
        extract_rust_skeleton,
        extract_ts_skeleton,
        extract_zig_skeleton,
        hydrate_spans,
    )

    lib = _require_stage4()
    if not (hasattr(lib, "prism_extract_poly_skeleton_raw") and hasattr(lib, "prism_extract_poly_skeleton_raw_batch")):
        if os.environ.get("PRISM_REQUIRE_NATIVE") == "1":
            pytest.fail("PRISM_REQUIRE_NATIVE=1 but Stage 8c polyglot C ABI symbols are missing")
        pytest.skip("Stage 8c polyglot C ABI symbols not present in native library")
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)

    # 1) Instrument C ABI entrypoints to prove native Stage 8c actually executes by default
    calls = {"single": 0, "batch": 0}
    orig_single = lib.prism_extract_poly_skeleton_raw
    orig_batch = lib.prism_extract_poly_skeleton_raw_batch

    def _wrap_single(*a, **kw):
        calls["single"] += 1
        return orig_single(*a, **kw)

    def _wrap_batch(*a, **kw):
        calls["batch"] += 1
        return orig_batch(*a, **kw)

    monkeypatch.setattr(lib, "prism_extract_poly_skeleton_raw", _wrap_single)
    monkeypatch.setattr(lib, "prism_extract_poly_skeleton_raw_batch", _wrap_batch)

    samples = [
        (
            "include/box.hpp",
            extract_cpp_skeleton,
            "#pragma once\nnamespace ns {\nclass Box {\npublic:\n    int get() const { return x_; }\nprivate:\n    int x_;\n};\n}\nint caf\u00e9_fn(int \u03b1) { return \u03b1 + 1; }\n",
        ),
        (
            "src/lib.rs",
            extract_rust_skeleton,
            "//! crate doc\nuse std::io;\n///\npub struct S { pub x: i32 }\nimpl S {\n    pub fn get(&self) -> i32 { self.x }\n}\n",
        ),
        (
            "web/app.tsx",
            extract_ts_skeleton,
            "import { x } from './x';\nexport class Greeter {\n  greet(n: string) { return `hi ${n}`; }\n}\nexport const run = () => 1;\n",
        ),
        (
            "pkg/svc.go",
            extract_go_skeleton,
            "package svc\nimport \"fmt\"\ntype Svc struct { N int }\nfunc (s *Svc) Run() { fmt.Println(s.N) }\n",
        ),
        (
            "src/core.zig",
            extract_zig_skeleton,
            "const std = @import(\"std\");\npub const Vec = struct {\n    x: f32,\n    pub fn zero() Vec { return .{ .x = 0 }; }\n};\ntest \"z\" { _ = Vec.zero(); }\n",
        ),
        (
            "docs/guide.md",
            extract_markdown_skeleton,
            "Intro prose.\n# Title\nBody.\n## Details\n```cpp\n# fake\n```\n",
        ),
    ]

    for rel, fn, src in samples:
        before = calls["single"]
        monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
        nat = fn(src, rel)
        assert calls["single"] == before + 1, f"Native single poly call did not fire for {rel}"
        monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
        py = fn(src, rel)
        assert nat == py, f"Event mismatch on {rel}"
        assert [e.container_end_line for e in nat] == [e.container_end_line for e in py]
        assert [e.body_terms for e in nat] == [e.body_terms for e in py]
        req = [e.event_id for e in nat]
        assert hydrate_spans(nat, {rel: src}, req) == hydrate_spans(py, {rel: src}, req)

    # 2) Batch extraction + fused LLM_BAND + fast vs slow _materialize_skel_batch + fail-closed fallback (BOM / U+2028 / deep nesting)
    bom_src = "\ufeffint bom_fn() { return 1; }\n"
    ls_src = "int ls_fn() { const char* s = \"prompt\u2028quantize\"; return 0; }\n"
    deep_src = "namespace n {\n" * 270 + "int leaf() { return 0; }\n" + "}\n" * 270
    deep_rs_src = (
        "".join(" " * d + "mod m {\n" for d in range(270))
        + " " * 270 + "fn leaf() {}\n"
        + "".join(" " * d + "}\n" for d in range(269, -1, -1))
    )
    batch_items = [
        (rel, src, _POLY_SUFFIX_TO_LANG[Path(rel).suffix.lower()]) for rel, _, src in samples
    ] + [
        ("include/bom.hpp", bom_src, 1),
        ("include/ls.hpp", ls_src, 1),
        ("include/deep.hpp", deep_src, 1),
        ("src/deep.rs", deep_rs_src, 2),
    ]
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    llm_fast: dict[str, tuple[str, ...]] = {}
    before_b = calls["batch"]
    res_fast = _extract_poly_skeletons_batch(batch_items, compute_terms=True, want_llm_bands=True, out_llm_bands=llm_fast)
    assert calls["batch"] == before_b + 1
    assert "include/bom.hpp" not in res_fast
    assert "include/deep.hpp" not in res_fast
    assert "src/deep.rs" not in res_fast
    assert "include/ls.hpp" in res_fast
    assert "include/ls.hpp" not in llm_fast  # extra splitlines delimiter opts out of fused llm_band
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py_ls = extract_cpp_skeleton(ls_src, "include/ls.hpp")
    assert res_fast["include/ls.hpp"] == py_ls, "U+2028 line splitting mismatch vs Python"
    assert [e.body_terms for e in res_fast["include/ls.hpp"]] == [e.body_terms for e in py_ls]
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)

    # Force slow ctypes path and verify bit-identical results (incl. container_end_line & body_terms)
    orig_struct_fn = skel_mod._get_skel_item_struct
    monkeypatch.setattr(skel_mod, "_get_skel_item_struct", lambda: None)
    llm_slow: dict[str, tuple[str, ...]] = {}
    res_slow = _extract_poly_skeletons_batch(batch_items, compute_terms=True, want_llm_bands=True, out_llm_bands=llm_slow)
    monkeypatch.setattr(skel_mod, "_get_skel_item_struct", orig_struct_fn)
    assert res_fast == res_slow
    assert llm_fast == llm_slow
    for p in res_fast:
        assert [e.container_end_line for e in res_fast[p]] == [e.container_end_line for e in res_slow[p]]
        assert [e.body_terms for e in res_fast[p]] == [e.body_terms for e in res_slow[p]]

    for rel, _, src in samples:
        assert rel in llm_fast
        slines = src.splitlines()
        exp_llm = tuple(
            infer_llm_band(rel, "\n".join(slines[ev.start_line - 1 : ev.end_line]), title=ev.signature)
            for ev in res_fast[rel]
        )
        assert llm_fast[rel] == exp_llm, f"Fused LLM_BAND mismatch on {rel}"

    # Verify non-OK batch rc clears stale out_llm_bands cleanly
    monkeypatch.setattr(lib, "prism_extract_poly_skeleton_raw_batch", lambda *_a, **_kw: 3)
    stale = {"stale.hpp": ("STALE",)}
    assert _extract_poly_skeletons_batch(batch_items[:1], want_llm_bands=True, out_llm_bands=stale) == {}
    assert stale == {}
    monkeypatch.setattr(lib, "prism_extract_poly_skeleton_raw_batch", _wrap_batch)

    # Triad review regressions:
    # (a) pack_poly_files rejects out-of-range uint32 lang_id (no silent wraparound) and bools
    from prism._native_loader import PRISM_ABI_FLAG_HAS_STAGE4, _bind_signatures, pack_poly_files

    _, _, ok_bad_lid, fail_bad_lid = pack_poly_files(
        [("x.rs", "fn f() {}", 2**32 + 1), ("y.rs", "fn g() {}", -1), ("z.rs", "fn h() {}", True)]
    )
    assert ok_bad_lid == [] and fail_bad_lid == [0, 1, 2]

    # (b) partial-export mock library missing prism_extract_poly_skeleton_raw still binds batch argtypes
    class _PartialLib:
        class _Fn:
            argtypes = None
            restype = None

        def __init__(self):
            for nm in (
                "prism_abi_get_info",
                "prism_parse_py_to_tape",
                "prism_owned_tape_view",
                "prism_free_owned_tape",
                "prism_scan_python_defects_raw_batch",
                "prism_extract_python_skeleton_raw",
                "prism_extract_python_skeleton_raw_batch",
                "prism_free_skel_batches",
                "prism_extract_ast_seam_edges_raw",
                "prism_extract_poly_skeleton_raw_batch",
            ):
                setattr(self, nm, self._Fn())

    plib = _PartialLib()
    _bind_signatures(plib, PRISM_ABI_FLAG_HAS_STAGE4)
    assert plib.prism_extract_poly_skeleton_raw_batch.argtypes is not None

    # (c) exception during materializing file 0 still frees batch AND evicts stale out_llm_bands for file 1
    free_calls = [0]
    orig_free_b = lib.prism_free_skel_batches
    monkeypatch.setattr(lib, "prism_free_skel_batches", lambda *a, **kw: (free_calls.__setitem__(0, free_calls[0] + 1), orig_free_b(*a, **kw))[1])
    orig_mat = skel_mod._materialize_skel_batch
    monkeypatch.setattr(skel_mod, "_materialize_skel_batch", lambda *_a, **_kw: (_ for _ in ()).throw(MemoryError("injected")))
    stale2 = {batch_items[0][0]: ("OLD0",), batch_items[1][0]: ("OLD1",)}
    with pytest.raises(MemoryError, match="injected"):
        _extract_poly_skeletons_batch(batch_items[:2], want_llm_bands=True, out_llm_bands=stale2)
    assert free_calls[0] == 1
    assert stale2 == {}
    monkeypatch.setattr(skel_mod, "_materialize_skel_batch", orig_mat)
    monkeypatch.setattr(lib, "prism_free_skel_batches", orig_free_b)

    # 3) End-to-end run_repo_xray parity on a mixed-language repo
    #    (C++, Rust, TS, Go, Zig, MD, Python, BOM [skipped pre-batch], U+2028, and deep C++/Rust [hit native fail-closed])
    for rel, _, src in samples:
        fp = tmp_path / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(src, encoding="utf-8")
    (tmp_path / "include" / "bom.hpp").write_text(bom_src, encoding="utf-8")
    (tmp_path / "include" / "ls.hpp").write_text(ls_src, encoding="utf-8")
    (tmp_path / "include" / "deep.hpp").write_text(deep_src, encoding="utf-8")
    (tmp_path / "src" / "deep.rs").write_text(deep_rs_src, encoding="utf-8")
    (tmp_path / "app.py").write_text("def py_main(x: int) -> int:\n    return x + 1\n", encoding="utf-8")

    before_xray_b = calls["batch"]
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    nat_xray = run_repo_xray(tmp_path, max_files=100)
    assert calls["batch"] >= before_xray_b + 1, "run_repo_xray did not invoke native polyglot batch"
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py_xray = run_repo_xray(tmp_path, max_files=100)
    nat_xray.pop("elapsed_ms", None)
    py_xray.pop("elapsed_ms", None)
    assert nat_xray == py_xray

    # 4) Stage 8c review-fix regressions: all 7 parser/regex/Unicode parity bugs + duplicate-path batch eviction
    reg_cases = [
        # Bug #1: TS/JS CommonJS `exports = ...`
        ("cjs_fn.js", extract_ts_skeleton, "exports = function foo() { return 1; }\n"),
        ("cjs_cls.js", extract_ts_skeleton, "exports = class Foo {\n  m() { return 1; }\n}\n"),
        # Bug #2: TS/JS namespace assign with `async` arrow parameter (with and without return type)
        ("ns_async.ts", extract_ts_skeleton, "Foo.bar = async => { return async; };\nFoo.baz = async : number => 1;\n"),
        # Bug #3: TS/JS `export const f = async => ...`
        ("const_async.ts", extract_ts_skeleton, "export const f = async => async + 1;\n"),
        # Bug #4: Rust `const mut : T = ...` inside impl and top-level
        ("const_mut.rs", extract_rust_skeleton, "impl Foo {\n    const mut : i32 = 1;\n}\nconst mut : i32 = {\n    1\n};\n"),
        # Bug #5: Rust `extern "... async ..." fn`
        ("extern_async.rs", extract_rust_skeleton, 'extern "foo async bar" fn f() {}\n'),
        # Bug #6: Go receiver type with leading digit before identifier
        ("recv_digit.go", extract_go_skeleton, "package p\nfunc (s *0Foo) Bar() {}\n"),
        # Bug #7: Unicode 14+ codepoint U+0870 across all 5 code languages (exact parity on both Py3.10 & Py3.15+)
        ("u870.hpp", extract_cpp_skeleton, "int \u0870fn() { return 1; }\n"),
        ("u870.rs", extract_rust_skeleton, "impl\u0870 Foo {}\n"),
        ("u870.ts", extract_ts_skeleton, "@A\u0870 export class Foo {}\n"),
        ("u870.go", extract_go_skeleton, "package p\ntype A struct\u0870\n"),
        ("u870.zig", extract_zig_skeleton, "test\u0870 {}\n"),
    ]
    for rel, fn, src in reg_cases:
        monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
        nat = fn(src, rel)
        monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
        py = fn(src, rel)
        assert nat == py, f"Review-fix regression mismatch on {rel}:\n  nat={nat}\n  py ={py}"
        assert [e.container_end_line for e in nat] == [e.container_end_line for e in py]
        assert [e.body_terms for e in nat] == [e.body_terms for e in py]

    # Duplicate-path batch eviction: second failing entry must evict earlier succeeding entry for same path
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    dup_llm: dict[str, tuple[str, ...]] = {}
    dup_res = _extract_poly_skeletons_batch(
        [("dup.hpp", "int ok() { return 1; }\n", 1), ("dup.hpp", "\ufeffint bom() { return 2; }\n", 1)],
        want_llm_bands=True,
        out_llm_bands=dup_llm,
    )
    assert "dup.hpp" not in dup_res
    assert "dup.hpp" not in dup_llm


def test_step2_p1_to_p5_parity_regressions(monkeypatch, tmp_path: Path):
    """Dual-mode bit-exact parity for Step 2 C++20 ports: #43 (.pyw), #67 (non-ASCII _terms & 合計),
    #85 (C/C++ angle #include/.hh/.hxx/.inl/\\r), #87/#35 (Py relative imports BFS & JS/TS .mts/.cts/./@//~/),
    and #95 (Windows seam paths + O(1) __main__ guard)."""
    _require_stage4()
    from prism.autocomplete import scan_policy_scars
    from prism.eidophone import (
        _extract_py_imports_ast,
        _extract_py_imports_batch_stage4_native,
        build_code_graph,
        build_code_graph_from_sources,
    )
    from prism.llm_anatomy import scan_dataset_pipeline_scars, scan_eval_grader_scars
    from prism.skeleton import (
        extract_ast_seam_edges,
        extract_python_skeleton,
        extract_skeleton,
        extract_ts_skeleton,
    )

    # --- P5 (#43): .pyw / .PYW across policy, dataset, and eval scar scanners ---
    pyw_srcs = {
        "app/policy_win.pyw": "FORBIDDEN_HOSTS = {'evil.example'}\n",
        "app/DATA_PIPE.PYW": (
            "import re\n"
            "email_rx = re.compile('\\b[a-z]+@example.com')\n"
            "def synthetic_generate():\n"
            "    return 'llm_generated_sample'\n"
        ),
        "evals/grade_win.PYW": (
            "def score(completion, ref):\n"
            "    # grade generated_code candidate\n"
            "    return exec(completion)\n"
        ),
    }
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    pol_nat = scan_policy_scars(pyw_srcs)
    ds_nat = scan_dataset_pipeline_scars(pyw_srcs)
    ev_nat = scan_eval_grader_scars(pyw_srcs)
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    assert pol_nat == scan_policy_scars(pyw_srcs)
    assert ds_nat == scan_dataset_pipeline_scars(pyw_srcs)
    assert ev_nat == scan_eval_grader_scars(pyw_srcs)
    assert len(pol_nat) >= 1 and len(ds_nat) >= 1 and len(ev_nat) >= 1

    # --- P4 (#67, #61/#63): non-ASCII _terms (Stage 3 + Stage 4 + polyglot) + plain names + 合計 symbols ---
    py_uni_cases = [
        ("uni_body.py", "def compute_total(x):\n    # café résumé 残業時間の計算\n    return x + 1\n"),
        ("uni_doc.py", 'def handler():\n    """número 合計"""\n    return 42\n'),
        ("uni_ascii_sig.py", "def f():\n    s = 'café_mode naive_loop'\n    return s\n"),
    ]
    for rel, src in py_uni_cases:
        monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
        monkeypatch.setenv("PRISM_ENABLE_STAGE3_TAPE", "1")
        nat_s4 = extract_python_skeleton(src, rel)
        # Also force Stage 3 tape path explicitly
        orig_s4 = _native_loader.get_stage4_lib
        monkeypatch.setattr(_native_loader, "get_stage4_lib", lambda: None)
        nat_s3 = extract_python_skeleton(src, rel)
        monkeypatch.setattr(_native_loader, "get_stage4_lib", orig_s4)
        monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
        py_ref = extract_python_skeleton(src, rel)
        assert nat_s4 == py_ref, f"Stage4 non-ASCII _terms mismatch on {rel}"
        assert nat_s3 == py_ref, f"Stage3 non-ASCII _terms mismatch on {rel}"
        assert [e.body_terms for e in nat_s4] == [e.body_terms for e in py_ref]
        assert any(e.body_terms for e in nat_s4)

    ts_uni = "export function calc合計(x: number) {\n  // café résumé\n  return x + 1;\n}\n"
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    ts_nat_skel = extract_skeleton(ts_uni, "calc.ts")
    ts_nat_direct = extract_ts_skeleton(ts_uni, "calc.ts")
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    assert ts_nat_skel == extract_skeleton(ts_uni, "calc.ts")
    assert ts_nat_direct == extract_ts_skeleton(ts_uni, "calc.ts")

    # Standalone Unicode symbol `合計` in cross-file symbol graph
    sym_srcs = {
        "a.py": "def 合計(x):\n    return x\n",
        "b.py": "def run():\n    return 合計(1)\n",
        "c.ts": "import { type 合計 } from '.';\nexport const v = 合計;\n",
        "index.ts": "export type 合計 = number;\n",
    }
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    ev_nat_sym = {p: extract_skeleton(s, p) for p, s in sym_srcs.items()}
    g_sym_nat = build_code_graph_from_sources(sym_srcs, events_by_path=ev_nat_sym)
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    ev_py_sym = {p: extract_skeleton(s, p) for p, s in sym_srcs.items()}
    g_sym_py = build_code_graph_from_sources(sym_srcs, events_by_path=ev_py_sym)
    assert ev_nat_sym == ev_py_sym
    assert g_sym_nat.directed_edges == g_sym_py.directed_edges
    assert g_sym_nat.nodes == g_sym_py.nodes
    # Ensure a.py <-> b.py edge via `合計` was actually discovered (not silently dropped!)
    idx_a, idx_b = g_sym_nat.nodes.index("a.py"), g_sym_nat.nodes.index("b.py")
    assert any(u == idx_b and v == idx_a for u, v, _ in g_sym_nat.directed_edges)

    # --- P2 (#87, #35, #43): Python relative imports (level > depth, leading '.', base='.', FIFO BFS, .pyw) ---
    py_imp_cases = [
        (
            "pkg/sub/mod.py",
            "import os\nfrom ..core import a, b\nfrom . import sib\n"
            "from ....too_deep import nope\nfrom ... import rates\nfrom . import *\n"
            "def f():\n    from json import loads\n",
        ),
        (
            "top.pyw",
            "from . import helper\nfrom .. import out_of_root\n"
            "try:\n    import t_body\nexcept ValueError:\n    import t_exc\nelse:\n    import t_else\nfinally:\n    import t_fin\n"
            "match x:\n    case 1:\n        import m_case\n",
        ),
    ]
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    got_imps = _extract_py_imports_batch_stage4_native(py_imp_cases)
    assert got_imps is not None and len(got_imps) == 2
    for rel, src in py_imp_cases:
        assert got_imps[rel] == _extract_py_imports_ast(src, rel), f"Py import BFS/rel mismatch on {rel}"

    # --- P3 (#43, #95, #76): Windows seam paths, .pyw precedence, and O(1) __main__ guard ---
    seam_srcs = {
        r"C:\Repo\pkg\__init__.pyw": "def init_fn():\n    return 1\n",
        r"C:\Repo\pkg\helper.pyw": "def help_fn():\n    return 2\n",
        r".\pkg\sub.py": "def sub_fn():\n    return 3\n",
        r"c:\Repo\pkg\main.py": (
            "from . import init_fn\n"
            "from .helper import help_fn\n"
            "import pkg.sub\n"
            "def run():\n"
            "    return init_fn() + help_fn() + pkg.sub.sub_fn()\n"
            "if __name__ == '__main__':\n"
            "    run()\n"
            "if " + (" + ".join(["x"] * 200)) + " == 1:\n"
            "    run()\n"
        ),
    }
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    seam_evs_nat = [e for p, s in seam_srcs.items() for e in extract_python_skeleton(s, p)]
    out_nat, in_nat = extract_ast_seam_edges(seam_evs_nat, seam_srcs)
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    seam_evs_py = [e for p, s in seam_srcs.items() for e in extract_python_skeleton(s, p)]
    out_py, in_py = extract_ast_seam_edges(seam_evs_py, seam_srcs)
    assert seam_evs_nat == seam_evs_py
    assert dict(out_nat) == dict(out_py)
    assert dict(in_nat) == dict(in_py)
    assert any(e.event_id.endswith("::__main__") for e in seam_evs_nat)
    assert len(out_nat) >= 1

    # --- P1 (#85, #87): C/C++ angle includes/.hh/.hxx/.inl/\r + JS/TS .mts/.cts/./@//~/ ---
    repo_p1 = tmp_path / "poly_p1"
    p1_files = {
        "include/core.hh": "int core_fn();\n",
        "include/detail/util.hxx": "int util_fn();\n",
        "include/fast.inl": '#include "core.hh"\r#include <detail/util.hxx>\r\n\x0b#include "ignored.hh"\n',
        "src/main.cc": '#include <fast.inl>\n#include "core.hh"\n',
        "web/src/utils.mts": "export const u = 1;\n",
        "web/src/index.cts": "export const idx = 2;\n",
        "web/src/app.mts": (
            "import { u } from '@/utils';\n"
            "import { idx } from '.';\n"
            "import { u as u2 } from '~/utils';\n"
            "import { type 合計 } from '.';\n"
            "import   from './ws_rejected';\n"
        ),
        "py/win_app.pyw": "from . import win_helper\n",
        "py/win_helper.pyw": "VALUE = 1\n",
    }
    for rel, content in p1_files.items():
        fp = repo_p1 / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_bytes(content.encode("utf-8"))

    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    g_disk_nat = build_code_graph(repo_p1)
    g_mem_nat = build_code_graph_from_sources(p1_files)
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    g_disk_py = build_code_graph(repo_p1)
    g_mem_py = build_code_graph_from_sources(p1_files)
    assert g_disk_nat == g_disk_py
    assert g_mem_nat == g_mem_py
    assert len(g_disk_nat.directed_edges) >= 5

    # --- Bug #1 regression: Unicode 14+ inline JS `type \u0870x` on Py3.10..Py3.15 (disk graph flags=0 + run_repo_xray) ---
    from prism.cli import run_repo_xray

    repo_u14 = tmp_path / "u14_js"
    u14_files = {
        "src/ascii.ts": "export const val = 1;\n",
        "src/latin.ts": "export type étude = number;\n",
        "src/u14.ts": (
            "import { type \u0870x } from './ascii';\n"
            "import { type étude } from './latin';\n"
            "export const out = 1;\n"
        ),
    }
    for rel, content in u14_files.items():
        fp = repo_u14 / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_bytes(content.encode("utf-8"))

    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    g_u14_nat = build_code_graph(repo_u14)
    xr_u14_nat = run_repo_xray(repo_u14)
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    g_u14_py = build_code_graph(repo_u14)
    xr_u14_py = run_repo_xray(repo_u14)
    assert g_u14_nat == g_u14_py
    xr_u14_nat.pop("elapsed_ms", None)
    xr_u14_py.pop("elapsed_ms", None)
    assert xr_u14_nat == xr_u14_py

    # --- Bug #2 regression: nested ExceptHandler.name rebinding in double_os_close_in_except (Stage 4 + Stage 3) ---
    nested_exc_src = (
        "import os\n"
        "def f():\n"
        "    fd = os.open('a', os.O_RDONLY)\n"
        "    try:\n"
        "        os.close(fd)\n"
        "        fd = None\n"
        "        boom()\n"
        "    except Exception:\n"
        "        try:\n"
        "            risky()\n"
        "        except OSError as fd:\n"
        "            pass\n"
        "        if fd is not None:\n"
        "            os.close(fd)\n"
    )
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    monkeypatch.setenv("PRISM_ENABLE_STAGE3_TAPE", "1")
    def_s4 = scan_python_defects({"nested_exc.py": nested_exc_src})
    orig_s4_fn = _native_loader.get_stage4_lib
    monkeypatch.setattr(_native_loader, "get_stage4_lib", lambda: None)
    def_s3 = scan_python_defects({"nested_exc.py": nested_exc_src})
    monkeypatch.setattr(_native_loader, "get_stage4_lib", orig_s4_fn)
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    def_py = scan_python_defects({"nested_exc.py": nested_exc_src})
    assert len(def_py) == 1 and def_py[0]["scar_type"] == "double_os_close_in_except"
    assert def_s4 == def_py
    assert def_s3 == def_py

    # --- Duplicate normalized seam corpus keys (`./a.py` + `a.py`, `C:\a.py` + `c:/a.py`) ---
    dup_seam_srcs = {
        "./pkg/a.py": "def helper():\n    return 1\n",
        "pkg/a.py": "def helper():\n    return 2\n",
        r"C:\win\b.py": "def win_fn():\n    return 3\n",
        "c:/win/b.py": "def win_fn():\n    return 4\n",
        "pkg/main.py": "from .a import helper\ndef run():\n    return helper()\n",
    }
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    dup_evs_nat = [e for p, s in dup_seam_srcs.items() for e in extract_python_skeleton(s, p)]
    dup_out_nat, dup_in_nat = extract_ast_seam_edges(dup_evs_nat, dup_seam_srcs)
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    dup_evs_py = [e for p, s in dup_seam_srcs.items() for e in extract_python_skeleton(s, p)]
    dup_out_py, dup_in_py = extract_ast_seam_edges(dup_evs_py, dup_seam_srcs)
    assert dup_evs_nat == dup_evs_py
    assert dict(dup_out_nat) == dict(dup_out_py)
    assert dict(dup_in_nat) == dict(dup_in_py)


def test_triad_audit_regression_fixes(monkeypatch):
    """Regressions from Read-Only Triad audit: newline/leading-slash py_imports, scar '/.'/'..PYW', ABI struct_size order, free-on-exc, skeleton.pyi sync."""
    import ast
    import ctypes
    import sys

    from prism import _native_loader as nl
    from prism import autocomplete as ac_mod
    from prism import eidophone as eid_mod
    from prism import llm_anatomy as la_mod
    from prism import skeleton as sk_mod

    lib = _require_stage4()

    # 1) Newline in directory name + leading '/' in py_imports: exact parity with pure Python
    nl_srcs = {
        "pkg\nname/a.pyw": "from . import rates\n",
        "pkg\nname/rates.pyw": "def rate():\n    return 1\n",
    }
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    g_nat = eid_mod.build_code_graph_from_sources(nl_srcs)
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    g_py = eid_mod.build_code_graph_from_sources(nl_srcs)
    assert g_nat == g_py
    assert g_nat.directed_edges == ((0, 1, 1.0),)

    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    raw_imp = eid_mod._extract_py_imports_batch_stage4_native([
        ("/a/q.pyw", "from . import rates\n"),
        ("pkg\nname/a.pyw", "from . import rates\n"),
        ("", "import os\n"),
        (".", "import os\n"),
        ("./.", "import os\n"),
        ("pkg/a.pyw", "from . import rates\n"),
    ])
    assert raw_imp is not None
    for bad_p in ("/a/q.pyw", "pkg\nname/a.pyw", "", ".", "./."):
        assert bad_p not in raw_imp
    assert raw_imp["pkg/a.pyw"] == [(".pkg", (".pkg.rates",))]

    # 2) Scar scanners: trailing '/.' and leading '..PYW' parity on Py3.10..Py3.15+
    scar_cases = (
        (la_mod.scan_eval_grader_scars, "exact_match(x)\n"),
        (la_mod.scan_dataset_pipeline_scars, "generate_synthetic_data(x)\n"),
        (ac_mod.scan_policy_scars, "if x in DENY_LIST:\n    raise ValueError()\n"),
    )
    for p in ("eval.pyw/.", "eval.pyw/./.", "..PYW", "corpus/..pyw", "eval.PYW"):
        for fn, src in scar_cases:
            monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
            nat_r = fn({p: src})
            monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
            py_r = fn({p: src})
            assert nat_r == py_r, f"{fn.__name__}({p!r}): nat={nat_r} != py={py_r}"
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)

    # 2b) Dataset scar scanner rollback MUST clear PII items, pool bytes, and aggregate flags on status=1 or error
    rb_src = 'import re\nRX = re.compile("email\\b")\ndeduplicate(x)\ndecontam_humaneval()\ngenerate_synthetic_data()\ndef (:\n'
    files_arr, keep, _, _ = nl.pack_raw_py_files([("data_pipeline/pii_pipe.py", rb_src)], nl.host_py_parse_flags())
    st_arr = (ctypes.c_uint8 * 1)()
    ds_out = nl.PrismDatasetBatchOut(struct_size=ctypes.sizeof(nl.PrismDatasetBatchOut))
    try:
        assert lib.prism_scan_dataset_scars_fused(files_arr, 1, None, None, ctypes.byref(ds_out), st_arr) == nl.PRISM_OK
        assert st_arr[0] == 1
        assert ds_out.count == 0 and ds_out.str_len == 0
        assert ds_out.has_pipeline_file == 0 and ds_out.first_pipeline_file_idx == nl.PRISM_NONE_U32
        assert ds_out.has_any_dedup == 0 and ds_out.has_any_decontam == 0 and ds_out.decontam_bench_mask == 0 and ds_out.has_any_pii == 0
    finally:
        lib.prism_free_dataset_batch(ctypes.byref(ds_out))
    _ = keep

    # 3) C ABI struct_size validated BEFORE reading path.ptr/path.len
    PRISM_ERR_ABI_MISMATCH = 2
    bad_t = nl.PrismAstTape(struct_size=4)
    bad_t.path.len = 1
    ev_in = nl.PrismSeamEventIn()
    seam_out = nl.PrismSeamEdgeBatchOut(struct_size=ctypes.sizeof(nl.PrismSeamEdgeBatchOut))
    assert lib.prism_extract_ast_seam_edges_tape(
        ctypes.byref(bad_t), 1, ctypes.byref(ev_in), 1, None, 0, ctypes.byref(seam_out)
    ) == PRISM_ERR_ABI_MISMATCH
    def_out = nl.PrismDefectBatchOut(struct_size=ctypes.sizeof(nl.PrismDefectBatchOut))
    assert lib.prism_scan_python_defects_tape(ctypes.byref(bad_t), ctypes.byref(def_out)) == PRISM_ERR_ABI_MISMATCH
    assert lib.prism_scan_python_defects_tape_batch(ctypes.byref(bad_t), 1, 10, ctypes.byref(def_out)) == PRISM_ERR_ABI_MISMATCH
    sk_out = nl.PrismSkelBatchOut(struct_size=ctypes.sizeof(nl.PrismSkelBatchOut))
    assert lib.prism_extract_python_skeleton_tape(ctypes.byref(bad_t), 0, ctypes.byref(sk_out)) == PRISM_ERR_ABI_MISMATCH

    # 4) Exception inside post-call Python block MUST still free native batch
    freed = {"n": 0}

    class _LeakProbeLib:
        def prism_extract_py_imports_raw_batch(self, a, n, b, st):
            return lib.prism_extract_py_imports_raw_batch(a, n, b, st)

        def prism_free_py_import_batch(self, p):
            freed["n"] += 1
            lib.prism_free_py_import_batch(p)

    monkeypatch.setattr(nl, "get_stage4_lib", lambda: _LeakProbeLib())
    fn_code = eid_mod._extract_py_imports_batch_stage4_native.__code__

    def _boom_once(frame, event, arg):
        if frame.f_code is fn_code and event == "line" and "result" not in frame.f_locals:
            if "st" in frame.f_locals and frame.f_locals["st"] == 0:
                raise MemoryError("simulated post-call OOM")
        return _boom_once

    sys.settrace(_boom_once)
    try:
        with pytest.raises(MemoryError, match="simulated post-call OOM"):
            eid_mod._extract_py_imports_batch_stage4_native([("a.pyw", "import os\n")])
    finally:
        sys.settrace(None)
    assert freed["n"] == 1

    # 5) prism/skeleton.pyi declares every export in prism.skeleton.__all__ (including extract_ac_skeleton)
    stub = ast.parse((REPO_ROOT / "prism" / "skeleton.pyi").read_text(encoding="utf-8"))
    pyi_names: set[str] = set()
    for node in stub.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            pyi_names.add(node.name)
        elif isinstance(node, ast.ImportFrom):
            pyi_names.update(a.asname or a.name for a in node.names)
        elif isinstance(node, ast.Assign):
            pyi_names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            pyi_names.add(node.target.id)
    missing = set(sk_mod.__all__) - pyi_names
    assert not missing, f"prism/skeleton.pyi missing exports: {sorted(missing)}"


def test_stage4_policy_anchored_remote_hosts_parity(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify native match_anchored_remote matches Python _ANCHORED_REMOTE_RX hosts exactly."""
    _require_stage4()
    from prism.autocomplete import _scan_policy_native, scan_policy_scars

    cases = {
        "gh.mjs": "const RX = /github\\.com\\/acme\\/app(\\.git)?$/;\n",
        "gl.mjs": "const RX = /gitlab\\.com\\/acme\\/app(\\.git)?$/;\n",
        "bb.mjs": "const RX = /bitbucket\\.org\\/acme\\/app(\\.git)?$/;\n",
        "escaped_multi.mjs": "const RX = /https?:\\/\\/gitlab\\.com\\/org\\/repo(\\.git)?$/;\n",
        "unescaped_slash.mjs": "const RX = /github.com/acme(\\.git)?$/;\n",
        "other.mjs": "const RX = /example\\.org\\/acme\\/app(\\.git)?$/;\n",
        "codeberg.mjs": "const RX = /codeberg\\.org\\/acme\\/app(\\.git)?$/;\n",
    }
    direct_nat = _scan_policy_native(sorted(cases.items()), None, None)
    assert direct_nat is not None, "Expected native policy scanner to execute"
    nat = scan_policy_scars(cases)
    assert nat == direct_nat
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py = scan_policy_scars(cases)
    assert nat == py
    hit_files = {f["file"] for f in nat}
    assert hit_files == {"gh.mjs", "gl.mjs", "bb.mjs", "escaped_multi.mjs"}
