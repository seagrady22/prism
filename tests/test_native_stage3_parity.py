"""Stage 3 differential parity & edge-case suite: Native ON vs PRISM_DISABLE_NATIVE=1."""
from __future__ import annotations

import os
from pathlib import Path
import random
import subprocess
import sys

import pytest

from prism import _native_loader
from prism._numeric import tarjan_sccs
from prism.cli import run_repo_xray
from prism.defects import assess_security_posture, scan_python_defects
from prism.eidophone import CodeGraph, _jacobi_eigh, find_rootless_cycles
from prism.guard_tallies import GuardLedger
from prism.llm_anatomy import extract_llm_skeleton
from prism.skeleton import extract_ast_seam_edges, extract_python_skeleton

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRATCH_OSS = Path(os.environ["PRISM_OSS_CORPUS"]) if os.environ.get("PRISM_OSS_CORPUS") else (REPO_ROOT / ".local_oss_corpus")


def _require_stage3():
    if os.environ.get("PRISM_DISABLE_NATIVE") == "1":
        pytest.skip("PRISM_DISABLE_NATIVE=1 active")
    lib = _native_loader.get_stage3_lib()
    if lib is None:
        if os.environ.get("PRISM_REQUIRE_NATIVE") == "1":
            pytest.fail("PRISM_REQUIRE_NATIVE=1 but Stage 3 native library failed to load")
        pytest.skip("Stage 3 native library not built")
    return lib


def _load_py_sources(root: Path, limit: int | None = None) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in sorted(root.rglob("*.py")):
        if any(part in {".git", ".venv", "__pycache__"} for part in p.parts):
            continue
        try:
            out[p.relative_to(root).as_posix()] = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if limit is not None and len(out) >= limit:
            break
    return out


def _assert_events_exact(a, b, label: str) -> None:
    assert len(a) == len(b), f"{label}: len mismatch {len(a)} != {len(b)}"
    for i, (ea, eb) in enumerate(zip(a, b)):
        assert ea == eb, f"{label}[{i}]:\n  native={ea!r}\n  python={eb!r}"
        assert ea.body_terms == eb.body_terms, (
            f"{label}[{i}] body_terms diff:\n"
            f"  only_native={sorted(ea.body_terms - eb.body_terms)}\n"
            f"  only_python={sorted(eb.body_terms - ea.body_terms)}"
        )
        assert ea.container_end_line == eb.container_end_line, f"{label}[{i}] container_end_line"


def test_stage3_lib_loaded_and_abi_flags():
    lib = _require_stage3()
    import ctypes

    info = _native_loader.PrismAbiInfo(struct_size=ctypes.sizeof(_native_loader.PrismAbiInfo))
    assert lib.prism_abi_get_info(ctypes.byref(info)) == _native_loader.PRISM_OK
    assert info.abi_version == 1
    assert info.flags & _native_loader.PRISM_ABI_FLAG_HAS_KERNELS
    assert info.flags & _native_loader.PRISM_ABI_FLAG_HAS_STAGE3
    assert info.flags & _native_loader.PRISM_ABI_FLAG_NO_EXCEPTIONS
    assert info.flags & _native_loader.PRISM_ABI_FLAG_LIBC_ONLY


def _instrument_native(monkeypatch, lib):
    monkeypatch.setattr(_native_loader, "get_stage4_lib", lambda: None)
    counts = {
        "defects_tape_batch": 0,
        "skel_tape": 0,
        "seam_tape": 0,
        "posture": 0,
    }
    orig_d = lib.prism_scan_python_defects_tape_batch
    orig_sk = lib.prism_extract_python_skeleton_tape
    orig_sm = lib.prism_extract_ast_seam_edges_tape
    orig_po = lib.prism_assess_security_posture

    def wrap_d(*args):
        counts["defects_tape_batch"] += 1
        return orig_d(*args)

    def wrap_sk(*args):
        counts["skel_tape"] += 1
        return orig_sk(*args)

    def wrap_sm(*args):
        counts["seam_tape"] += 1
        return orig_sm(*args)

    def wrap_po(*args):
        counts["posture"] += 1
        return orig_po(*args)

    monkeypatch.setattr(lib, "prism_scan_python_defects_tape_batch", wrap_d)
    monkeypatch.setattr(lib, "prism_extract_python_skeleton_tape", wrap_sk)
    monkeypatch.setattr(lib, "prism_extract_ast_seam_edges_tape", wrap_sm)
    monkeypatch.setattr(lib, "prism_assess_security_posture", wrap_po)
    return counts


def test_stage3_tape_opt_in_and_stage2_default_on(monkeypatch):
    lib = _require_stage3()
    counts = _instrument_native(monkeypatch, lib)
    srcs = {"pkg/a.py": "import yaml\ndef f(x):\n    return yaml.load(x)\n"}
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    monkeypatch.delenv("PRISM_ENABLE_STAGE3_TAPE", raising=False)
    scan_python_defects(srcs, max_findings=10)
    extract_python_skeleton(srcs["pkg/a.py"], "pkg/a.py")
    assess_security_posture(srcs, defects=(), top_hotspots=2)
    assert counts["defects_tape_batch"] == 0
    assert counts["skel_tape"] == 0
    assert counts["posture"] == 1


def test_defects_parity_on_prism_pkg(monkeypatch):
    lib = _require_stage3()
    counts = _instrument_native(monkeypatch, lib)
    srcs = _load_py_sources(REPO_ROOT / "prism")
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    monkeypatch.setenv("PRISM_ENABLE_STAGE3_TAPE", "1")
    nat = scan_python_defects(srcs, max_findings=200)
    assert counts["defects_tape_batch"] == 1
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py = scan_python_defects(srcs, max_findings=200)
    assert nat == py


@pytest.mark.parametrize("repo_name", ["pip", "fmt"])
def test_defects_and_skeleton_parity_on_oss(monkeypatch, repo_name):
    lib = _require_stage3()
    repo = SCRATCH_OSS / repo_name
    if not repo.is_dir():
        pytest.skip(f"OSS fixture missing: {repo}")
    srcs = _load_py_sources(repo, limit=250)
    if not srcs:
        pytest.skip(f"No Python files in {repo}")
    counts = _instrument_native(monkeypatch, lib)
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    monkeypatch.setenv("PRISM_ENABLE_STAGE3_TAPE", "1")
    nat_def = scan_python_defects(srcs, max_findings=200)
    nat_post = assess_security_posture(srcs, defects=nat_def, dependency_cycles=2, top_hotspots=5)
    nat_skel = {p: extract_python_skeleton(s, p) for p, s in srcs.items()}
    all_evs = [ev for evs in nat_skel.values() for ev in evs]
    nat_out, nat_in = extract_ast_seam_edges(all_evs, srcs)
    assert counts["defects_tape_batch"] == 1
    assert counts["posture"] == 1
    assert counts["skel_tape"] >= 1
    assert counts["seam_tape"] == 1

    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py_def = scan_python_defects(srcs, max_findings=200)
    py_post = assess_security_posture(srcs, defects=py_def, dependency_cycles=2, top_hotspots=5)
    py_skel = {p: extract_python_skeleton(s, p) for p, s in srcs.items()}
    py_out, py_in = extract_ast_seam_edges(all_evs, srcs)

    assert nat_def == py_def
    assert nat_post == py_post
    for p in srcs:
        _assert_events_exact(nat_skel[p], py_skel[p], f"{repo_name}:{p}")
    assert dict(nat_out) == dict(py_out)
    assert dict(nat_in) == dict(py_in)


def test_defects_torture_edge_cases(monkeypatch):
    _require_stage3()
    monkeypatch.setattr(_native_loader, "get_stage4_lib", lambda: None)
    monkeypatch.setenv("PRISM_ENABLE_STAGE3_TAPE", "1")
    srcs = {
        "pkg/yaml_cases.py": (
            "import yaml\n"
            "from yaml import SafeLoader\n"
            "class MySafe(SafeLoader):\n"
            "    pass\n"
            "class DecoratedSafe(SafeLoader):\n"
            "    pass\n"
            "def dec(c): return c\n"
            "class BadKw(SafeLoader, extra=1):\n"
            "    pass\n"
            "@dec\n"
            "class BadDec(SafeLoader):\n"
            "    pass\n"
            "def f(x):\n"
            "    a = yaml.load(x, Loader=MySafe)\n"
            "    b = yaml.load(x, Loader=BadKw)\n"
            "    c = yaml.load(x, Loader=BadDec)\n"
            "    d = yaml.load(x)  # noqa: S506\n"
            "    e = yaml.load(x)\n"
            "    return (a, b, c, d, e)\n"
            "def g(x):\n"
            "    from ruamel.yaml import YAML\n"
            "    y = YAML(typ='safe', pure=True)\n"
            "    return y.load(x)\n"
        ),
        "pkg/tar_trystar.py": (
            "import tarfile\n"
            "def f(path, dest):\n"
            "    with tarfile.open(path) as tf:\n"
            "        try:\n"
            "            tf.extractall(dest, filter='data')\n"
            "        except* Exception:\n"
            "            tf.extractall(dest)\n"
            "def g(path, dest):\n"
            "    # zipfile mention nearby for src.find(line_text) window\n"
            "    with tarfile.open(path) as tf:\n"
            "        tf.extractall(dest)\n"
        ),
        "pkg/redos_and_elif.py": (
            "import re\n"
            "R1 = re.compile(r'(a+)+$')\n"
            "R2 = re.compile(r'^(a|a?)+$')\n"
            "def branch(x):\n"
            "    if x == 1:\n"
            "        return 1\n"
            "    elif x == 1:\n"
            "        return 2\n"
            "    elif x == 2:\n"
            "        return 1\n"
            "    return 0\n"
        ),
        "pkg/sys_exc_fwd.py": (
            "import sys\n"
            "def h(err: 'None | str') -> 'Optional[int]':\n"
            "    if err:\n"
            "        raise\n"
            "    return 1\n"
            "def bad_ann(err: '((((') -> 'str':\n"
            "    if err:\n"
            "        raise\n"
            "    return 'x'\n"
            "def bare():\n"
            "    raise\n"
        ),
        "pkg/path_unicode.py": (
            "import os\n"
            "def chk(base, p):\n"
            "    rp = os.path.realpath(p)\n"
            "    if rp.startswith(base.lstrip('İıſ')):\n"
            "        return True\n"
            "    return False\n"
            "def match_cls(obj):\n"
            "    match obj:\n"
            "        case type(__file__=f):\n"
            "            return f\n"
        ),
        "pkg/broken.py": "def (:\n",
        "tests/test_ignored.py": "eval('1')\n",
        "pkg/empty.py": "",
        "pkg/surrogate.py": "x = '\ud800'\nimport yaml\nyaml.load(x)\n",
    }

    ledger = GuardLedger()
    for rule in ("data_filter_guard", "hand_tar_guard", "ruamel_safe_yaml_guard", "noqa_s506_guard"):
        ledger.record(rule, confirmed=False)

    for gl in (None, ledger):
        for cap in (0, 5, 100):
            monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
            nat = scan_python_defects(srcs, max_findings=cap, guard_ledger=gl)
            monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
            py = scan_python_defects(srcs, max_findings=cap, guard_ledger=gl)
            assert nat == py, f"Mismatch gl={gl is not None} cap={cap}:\n  nat={nat}\n  py={py}"


def test_skeleton_and_seams_torture_edge_cases(monkeypatch):
    _require_stage3()
    monkeypatch.setattr(_native_loader, "get_stage4_lib", lambda: None)
    monkeypatch.setenv("PRISM_ENABLE_STAGE3_TAPE", "1")
    srcs = {
        "pkg/__init__.py": "def pkg_fn():\n    return 1\n",
        "pkg.py": "def shadowed_by_pkg():\n    return 2\n",
        "pkg/mod.py": (
            '"""Module doc with trailing spaces   \nmore lines"""\n'
            "# leading comment\n"
            "@(\n"
            "    dec1\n"
            ")\n"
            "def alpha(x: int, y=2) -> str:\n"
            '    """' + ("é" * 120) + '\nsecond"""\n'
            "    return str(x) + '\x0c' + '\u2028' + '\u2029'\n"
            "A = 1; B = 2\n"
            "def dup(): return 1\n"
            "def dup(): return 2\n"
            "class Outer(Base, metaclass=type):\n"
            "    class Inner:\n"
            "        def m(self): return 1\n"
            "    def run(self, pkg_fn):\n"
            "        return pkg_fn()\n"
            "if __name__ == '__main__':\n"
            "    alpha(1)\n"
        ),
        "pkg/caller.py": (
            "try:\n"
            "    from . import pkg_fn\n"
            "except Exception:\n"
            "    from .mod import alpha\n"
            "try:\n"
            "    from .mod import dup\n"
            "except* ValueError:\n"
            "    pass\n"
            "def go():\n"
            "    pkg_fn()\n"
            "    alpha(1)\n"
            "    dup()\n"
            "    f = lambda alpha: alpha(2)\n"
            "    return [dup for dup in range(3)]\n"
        ),
        "pkg/comments_only.py": "# just a comment\n\n# another\n",
        "pkg/empty.py": "",
        "pkg/broken.py": "def broken(:\n",
        "pkg/surrogate.py": "def s():\n    return '\ud800'\n",
        "README.md": "# Title\nSee pkg_fn() and alpha.\n",
    }

    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    nat_surr = extract_python_skeleton(srcs["pkg/surrogate.py"], "pkg/surrogate.py")
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py_surr = extract_python_skeleton(srcs["pkg/surrogate.py"], "pkg/surrogate.py")
    _assert_events_exact(nat_surr, py_surr, "surrogate")
    assert [e.event_id for e in nat_surr] == ["pkg/surrogate.py::__file__"]

    py_only_ok = {p: s for p, s in srcs.items() if p.endswith(".py") and p != "pkg/surrogate.py"}
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    nat_skels = {p: extract_python_skeleton(s, p) for p, s in py_only_ok.items()}
    nat_explicit = extract_python_skeleton(srcs["pkg/mod.py"], "pkg/mod.py", band="DOMAIN")
    all_evs = [ev for evs in nat_skels.values() for ev in evs]
    nat_out, nat_in = extract_ast_seam_edges(all_evs, srcs)

    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py_skels = {p: extract_python_skeleton(s, p) for p, s in py_only_ok.items()}
    py_explicit = extract_python_skeleton(srcs["pkg/mod.py"], "pkg/mod.py", band="DOMAIN")
    py_out, py_in = extract_ast_seam_edges(all_evs, srcs)

    for p in nat_skels:
        _assert_events_exact(nat_skels[p], py_skels[p], f"skel:{p}")
    _assert_events_exact(nat_explicit, py_explicit, "skel:explicit_band")
    assert dict(nat_out) == dict(py_out)
    assert dict(nat_in) == dict(py_in)


def test_posture_llm_eigh_tarjan_parity(monkeypatch):
    _require_stage3()
    # Trap 1: Unicode source where len(src)//4 != round(utf8_bytes/4)
    uni_srcs = {
        "app/service.py": "def serve():\n    return '" + ("é" * 200) + " tarfile.open'\n",
        "app/empty.py": "",
        "app/surrogate.py": "x = '\ud800'\n",
        "tests/test_app.py": "def test_ok(): assert True\n",
    }
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    assert assess_security_posture({}, defects=()) is not None
    nat_p = assess_security_posture(uni_srcs, defects=[{"file": "app/service.py"}], top_hotspots=0)
    nat_p2 = assess_security_posture({k: v for k, v in uni_srcs.items() if k != "app/surrogate.py"}, top_hotspots=5)
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py_p = assess_security_posture(uni_srcs, defects=[{"file": "app/service.py"}], top_hotspots=0)
    py_p2 = assess_security_posture({k: v for k, v in uni_srcs.items() if k != "app/surrogate.py"}, top_hotspots=5)
    assert nat_p == py_p
    assert nat_p2 == py_p2

    # LLM skeleton with BOM + .pyi + Unicode İ/ı/ſ
    bom_src = "\ufeffdef f_İstanbul():\n    return 'tokenizer vocab_size'\n\n" + "\n\n".join(
        f"def fn_{i}():\n    return 'checkpoint wandb {i}'" for i in range(6)
    )
    for fname in ("model/x.py", "model/x.pyi"):
        monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
        ne = extract_llm_skeleton(bom_src, fname, reclassify_bands=True)
        monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
        pe = extract_llm_skeleton(bom_src, fname, reclassify_bands=True)
        _assert_events_exact(ne, pe, f"llm:{fname}")

    # Eigenvalues (n=6, 24)
    rng = random.Random(42)
    for n in (6, 24):
        A = [[0.0] * n for _ in range(n)]
        for i in range(n):
            for j in range(i, n):
                v = rng.uniform(-1.0, 1.0)
                A[i][j] = A[j][i] = v
        monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
        ev_n, vec_n = _jacobi_eigh(A)
        monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
        ev_p, vec_p = _jacobi_eigh(A)
        assert max(abs(a - b) for a, b in zip(ev_n, ev_p)) < 1e-10
        assert len(vec_n) == len(vec_p) == n

    # Tarjan SCCs (`_numeric.tarjan_sccs` n=80 + `find_rootless_cycles` n=40)
    n_t = 80
    adj = [[(i + 1) % 5 if i < 5 else (i + 1 if i + 1 < n_t else 10)] for i in range(n_t)]
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    sn = tarjan_sccs(n_t, adj)
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    sp = tarjan_sccs(n_t, adj)
    assert sn == sp

    nodes = [f"m{i}.py" for i in range(40)]
    dir_edges = [(i, (i + 1) % 4, 1.0) for i in range(4)] + [(i, i + 1, 2.0) for i in range(4, 39)]
    dir_edges += [(15, 10, 0.5)]
    cg = CodeGraph(
        root=".",
        nodes=tuple(nodes),
        test_nodes=(),
        directed_edges=tuple(dir_edges),
        undirected_adj=tuple(() for _ in nodes),
        test_to_src={},
        components=(),
        isolated_indices=(),
    )
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    cn = find_rootless_cycles(cg)
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    cp = find_rootless_cycles(cg)
    assert cn == cp


@pytest.mark.parametrize("max_files", [30, 400, 1000])
def test_run_repo_xray_parity_prism(monkeypatch, max_files):
    lib = _require_stage3()
    counts = _instrument_native(monkeypatch, lib)
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    monkeypatch.setenv("PRISM_ENABLE_STAGE3_TAPE", "1")
    nat = run_repo_xray(REPO_ROOT / "prism", max_files=max_files)
    assert counts["defects_tape_batch"] >= 1
    assert counts["posture"] >= 1
    assert counts["skel_tape"] >= 1
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py = run_repo_xray(REPO_ROOT / "prism", max_files=max_files)
    nat.pop("elapsed_ms", None)
    py.pop("elapsed_ms", None)
    assert nat == py


@pytest.mark.parametrize("repo_name", ["pip", "fmt"])
def test_run_repo_xray_parity_oss(monkeypatch, repo_name):
    lib = _require_stage3()
    repo = SCRATCH_OSS / repo_name
    if not repo.is_dir():
        pytest.skip(f"OSS fixture missing: {repo}")
    counts = _instrument_native(monkeypatch, lib)
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    monkeypatch.setenv("PRISM_ENABLE_STAGE3_TAPE", "1")
    nat = run_repo_xray(repo, max_files=200)
    assert counts["defects_tape_batch"] >= 1
    assert counts["posture"] >= 1
    assert counts["skel_tape"] >= 1
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py = run_repo_xray(repo, max_files=200)
    nat.pop("elapsed_ms", None)
    py.pop("elapsed_ms", None)
    assert nat == py


def test_triad_fault_regressions(monkeypatch):
    _require_stage3()
    monkeypatch.setattr(_native_loader, "get_stage4_lib", lambda: None)
    monkeypatch.setenv("PRISM_ENABLE_STAGE3_TAPE", "1")
    # 1. Seam corpus exclusion: helper.py::run is NOT in sources_by_path -> must NOT create import_call edge
    srcs_seam = {"main.py": "from pkg.helper import run\n\ndef main():\n    run()\n"}
    helper_src = "def run():\n    pass\n"
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    evs = list(extract_python_skeleton(srcs_seam["main.py"], "main.py")) + list(
        extract_python_skeleton(helper_src, "pkg/helper.py")
    )
    nat_out, nat_in = extract_ast_seam_edges(evs, srcs_seam)
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py_out, py_in = extract_ast_seam_edges(evs, srcs_seam)
    assert dict(nat_out) == dict(py_out)
    assert dict(nat_in) == dict(py_in)

    # 2. Large hex integer (Python 3.15 int_max_str_digits ValueError on ast.unparse/dump)
    import ast as _ast
    from prism._ast_tape import build_ast_tape

    big_hex = "0x" + ("f" * 4000)
    big_src = {"pkg/big.py": f"def f(x={big_hex}):\n    if x:\n        y = {big_hex}\n    elif x == 1:\n        pass\n    return 0\n"}
    big_tree = _ast.parse(big_src["pkg/big.py"])
    assert build_ast_tape("pkg/big.py", big_src["pkg/big.py"], big_tree, include_skeleton=True) is None
    assert build_ast_tape("pkg/big.py", big_src["pkg/big.py"], big_tree, include_defects=True) is None
    # Both Native ON (via clean fallback) and pure-Python P raise the same ValueError from stdlib ast.unparse/dump.
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    with pytest.raises(ValueError):
        extract_python_skeleton(big_src["pkg/big.py"], "pkg/big.py")
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    with pytest.raises(ValueError):
        extract_python_skeleton(big_src["pkg/big.py"], "pkg/big.py")

    # 3. Unicode non-printable repr (\u2028) & Arabic-Indic \d ({٢,3}) in ReDoS + bare raise newline reset
    u_srcs = {
        "pkg/u_regex.py": (
            "import re\n"
            "A = re.compile('\u2028(a+)+$')\n"
            "B = re.compile('((a){\u0662,3})+$')\n"
            "C = re.compile('((a){1,\u0663})+$')\n"
        ),
        "pkg/u_raise.py": "raise  # note\n# noqa\n",
        "pkg/tie.py": (
            "import re, yaml\n"
            "def f(x):\n"
            "    return (yaml.load(x), re.compile(r'(a+)+$'))\n"
        ),
    }
    for cap in (1, 2, 10):
        monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
        nu = scan_python_defects(u_srcs, max_findings=cap)
        monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
        pu = scan_python_defects(u_srcs, max_findings=cap)
        assert nu == pu, f"cap={cap}:\n  nat={nu}\n  py={pu}"

    # 4. Out-of-range neighbor in tarjan_sccs falls back safely without uint32 wrap
    n_t = 70
    adj_neg = [[] for _ in range(n_t)]
    adj_neg[0] = [-1]
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    sn = tarjan_sccs(n_t, adj_neg)
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    sp = tarjan_sccs(n_t, adj_neg)
    assert sn == sp

    adj_big = [[] for _ in range(n_t)]
    adj_big[0] = [2**32 + 1]
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    with pytest.raises(IndexError):
        tarjan_sccs(n_t, adj_big)

    # 5. Loader PermissionError + Stage2-only then Stage3 candidate discovery
    class _FakeInfo:
        def __init__(self, flags):
            self.abi_version = _native_loader.PRISM_ABI_VERSION
            self.flags = flags

    class _Fn:
        def __init__(self, cb=None):
            self._cb = cb

        def __call__(self, *args):
            return self._cb(*args) if self._cb else 0

    class _FakeLib:
        def __init__(self, flags):
            self._flags = flags
            self.prism_abi_get_info = _Fn(self._info)
            for attr in (
                "prism_assess_security_posture",
                "prism_infer_llm_band_batch",
                "prism_eigh",
                "prism_tarjan_sccs",
                "prism_scan_python_defects_tape",
                "prism_scan_python_defects_tape_batch",
                "prism_free_defect_batch",
                "prism_extract_python_skeleton_tape",
                "prism_free_skel_batch",
                "prism_extract_ast_seam_edges_tape",
                "prism_free_seam_batch",
            ):
                setattr(self, attr, _Fn())

        def _info(self, ptr):
            obj = ptr._obj
            obj.abi_version = _native_loader.PRISM_ABI_VERSION
            obj.flags = self._flags
            return _native_loader.PRISM_OK

    class _PermPath:
        def is_file(self):
            raise PermissionError("blocked")

    class _OkPath:
        def __init__(self, tag):
            self.tag = tag

        def is_file(self):
            return True

        def __str__(self):
            return self.tag

    saved = (
        _native_loader._cached_attempted,
        _native_loader._cached_kern_lib,
        _native_loader._cached_stage3_lib,
        _native_loader._cached_stage4_lib,
    )
    try:
        monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
        _native_loader._cached_attempted = False
        _native_loader._cached_kern_lib = None
        _native_loader._cached_stage3_lib = None
        _native_loader._cached_stage4_lib = None
        monkeypatch.setattr(
            _native_loader,
            "_candidate_paths",
            lambda: [_PermPath(), _OkPath("s2"), _OkPath("s3")],
        )
        lib_s2 = _FakeLib(_native_loader.PRISM_ABI_FLAG_HAS_KERNELS)
        lib_s3 = _FakeLib(_native_loader.PRISM_ABI_FLAG_HAS_STAGE3)
        monkeypatch.setattr(_native_loader.ctypes, "CDLL", lambda p: lib_s2 if p == "s2" else lib_s3)
        assert _native_loader.get_native_lib() is lib_s2
        assert _native_loader.get_stage3_lib() is lib_s3
    finally:
        (
            _native_loader._cached_attempted,
            _native_loader._cached_kern_lib,
            _native_loader._cached_stage3_lib,
            _native_loader._cached_stage4_lib,
        ) = saved


def test_loader_candidate_precedence_and_require_native(monkeypatch, tmp_path):
    """Verify PRISM_NATIVE_LIB override, relative-path rejection, dev vs wheel precedence, and PRISM_REQUIRE_NATIVE=1."""
    libname = _native_loader._native_lib_filename()
    monkeypatch.setattr(_native_loader.sys, "platform", "darwin")
    assert _native_loader._native_lib_filename() == "libprism_native.dylib"
    monkeypatch.setattr(_native_loader.sys, "platform", "win32")
    assert _native_loader._native_lib_filename() == "prism_native.dll"
    monkeypatch.setattr(_native_loader.sys, "platform", "linux")
    assert _native_loader._native_lib_filename() == "libprism_native.so"
    monkeypatch.undo()

    # 1) Dev checkout precedence: PRISM_NATIVE_LIB (abs) -> native/build/release -> prism/
    abs_override = (tmp_path / "custom" / libname).resolve()
    monkeypatch.setenv("PRISM_NATIVE_LIB", str(abs_override))
    cands = _native_loader._candidate_paths()
    assert cands[0] == abs_override
    assert cands[1] == REPO_ROOT / "native" / "build" / "release" / libname
    assert cands[2] == REPO_ROOT / "prism" / libname

    # 2) Relative PRISM_NATIVE_LIB is ignored (no untrusted cwd / loader search)
    monkeypatch.setenv("PRISM_NATIVE_LIB", f"./{libname}")
    cands_rel = _native_loader._candidate_paths()
    assert cands_rel == [
        REPO_ROOT / "native" / "build" / "release" / libname,
        REPO_ROOT / "prism" / libname,
    ]
    monkeypatch.setenv("PRISM_NATIVE_LIB", libname)
    assert _native_loader._candidate_paths() == cands_rel

    # 2b) Unnormalized override resolves and deduplicates against dev_cand
    unnorm = str(REPO_ROOT / "prism" / ".." / "native" / "build" / "release" / libname)
    monkeypatch.setenv("PRISM_NATIVE_LIB", unnorm)
    assert _native_loader._candidate_paths() == cands_rel

    # 2c) Windows UNC paths are rejected so PRISM_NATIVE_LIB cannot load remote SMB DLLs
    monkeypatch.setattr(_native_loader.sys, "platform", "win32")
    monkeypatch.setenv("PRISM_NATIVE_LIB", r"\\evil-host\share\prism_native.dll")
    cands_unc = _native_loader._candidate_paths()
    assert all("evil-host" not in str(p) for p in cands_unc)
    monkeypatch.setenv("PRISM_NATIVE_LIB", "//evil-host/share/prism_native.dll")
    cands_unc2 = _native_loader._candidate_paths()
    assert all("evil-host" not in str(p) for p in cands_unc2)
    monkeypatch.undo()
    monkeypatch.delenv("PRISM_NATIVE_LIB", raising=False)

    # 3) Wheel install (no native/CMakeLists.txt): only probes site-packages/prism/<libname>
    fake_pkg = tmp_path / "site-packages" / "prism"
    fake_pkg.mkdir(parents=True)
    fake_loader = fake_pkg / "_native_loader.py"
    fake_loader.write_text("# stub\n", encoding="utf-8")
    monkeypatch.setattr(_native_loader, "__file__", str(fake_loader))
    assert _native_loader._candidate_paths() == [fake_pkg.resolve() / libname]

    # 4) PRISM_REQUIRE_NATIVE=1 raises when missing, but PRISM_DISABLE_NATIVE=1 wins
    saved = (
        _native_loader._cached_attempted,
        _native_loader._cached_kern_lib,
        _native_loader._cached_stage3_lib,
        _native_loader._cached_stage4_lib,
    )
    try:
        _native_loader._cached_attempted = False
        _native_loader._cached_kern_lib = None
        _native_loader._cached_stage3_lib = None
        _native_loader._cached_stage4_lib = None
        monkeypatch.setattr(_native_loader, "_candidate_paths", lambda: [])
        monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
        monkeypatch.delenv("PRISM_REQUIRE_NATIVE", raising=False)
        assert _native_loader.get_native_lib() is None
        assert _native_loader.get_stage3_lib() is None
        assert _native_loader.get_stage4_lib() is None

        monkeypatch.setenv("PRISM_REQUIRE_NATIVE", "1")
        with pytest.raises(RuntimeError, match="PRISM_REQUIRE_NATIVE=1"):
            _native_loader.get_native_lib()
        with pytest.raises(RuntimeError, match="PRISM_REQUIRE_NATIVE=1"):
            _native_loader.get_stage3_lib()
        with pytest.raises(RuntimeError, match="PRISM_REQUIRE_NATIVE=1"):
            _native_loader.get_stage4_lib()

        monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
        assert _native_loader.get_native_lib() is None
        assert _native_loader.get_stage3_lib() is None
        assert _native_loader.get_stage4_lib() is None
    finally:
        (
            _native_loader._cached_attempted,
            _native_loader._cached_kern_lib,
            _native_loader._cached_stage3_lib,
            _native_loader._cached_stage4_lib,
        ) = saved


def test_retag_wheel_repairs_blank_line_and_sets_platlib(tmp_path, monkeypatch):
    """Verify native/retag_wheel.py repairs wheel 0.41.3 CRLF blank-line WHEEL corruption and sets Root-Is-Purelib: false."""
    import email.parser
    import importlib.util
    import stat
    import zipfile

    spec = importlib.util.spec_from_file_location("retag_wheel", REPO_ROOT / "native" / "retag_wheel.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    # Build a synthetic wheel reproducing wheel 0.41.3's exact broken \r\n\r\nTag: + Root-Is-Purelib: true
    broken_wheel_bytes = (
        b"Wheel-Version: 1.0\r\n"
        b"Generator: bdist_wheel (0.41.3)\r\n"
        b"Root-Is-Purelib: true\r\n"
        b"\r\n"
        b"Tag: py3-none-macosx_11_0_arm64\r\n"
    )
    meta_bytes = b"Metadata-Version: 2.1\nName: prism-tokens\nVersion: 0.22.0\nRequires-Dist: pytest>=8.0 ; extra == 'dev'\n"
    files = {
        "prism/__init__.py": b"__version__ = '0.22.0'\n",
        "prism/skeleton.pyi": b"# stub\n",
        "prism/libprism_native.dylib": b"\xcf\xfa\xed\xfeFAKE",
        "prism_tokens-0.22.0.dist-info/METADATA": meta_bytes,
        "prism_tokens-0.22.0.dist-info/WHEEL": broken_wheel_bytes,
    }
    rec_lines = []
    for k, v in files.items():
        h, sz = mod._record_hash(v)
        rec_lines.append(f"{k},{h},{sz}")
    rec_name = "prism_tokens-0.22.0.dist-info/RECORD"
    rec_lines.append(f"{rec_name},,")
    files[rec_name] = ("\n".join(rec_lines) + "\n").encode("utf-8")

    whl = tmp_path / "prism_tokens-0.22.0-py3-none-macosx_11_0_arm64.whl"
    with zipfile.ZipFile(whl, "w") as zf:
        for k, v in files.items():
            zf.writestr(k, v)
    if os.name != "nt":
        os.chmod(whl, 0o644)

    # Verify the broken wheel is strictly rejected before repair
    with pytest.raises(ValueError, match="unexpected RFC 822 body"):
        mod.verify_wheel(whl, platform_tag="macosx_11_0_arm64", expect_lib="prism/libprism_native.dylib")

    # Mechanically guard against Windows WinError 5 (os.replace while zin/zout still open) on all OSes
    opened_zips: list[zipfile.ZipFile] = []
    real_zipfile = mod.zipfile.ZipFile
    real_replace = mod.os.replace

    def _tracking_zipfile(*args, **kwargs):
        zf = real_zipfile(*args, **kwargs)
        opened_zips.append(zf)
        return zf

    def _checked_replace(src, dst):
        assert opened_zips, "Expected ZipFile handles to be tracked during finalize_platform_wheel"
        open_handles = [z.filename for z in opened_zips if z.fp is not None]
        assert not open_handles, f"ZipFile handle(s) still open during os.replace (breaks Windows): {open_handles}"
        return real_replace(src, dst)

    monkeypatch.setattr(mod.zipfile, "ZipFile", _tracking_zipfile)
    monkeypatch.setattr(mod.os, "replace", _checked_replace)

    # Repair & verify
    mod.finalize_platform_wheel(whl, platform_tag="macosx_11_0_arm64")
    monkeypatch.undo()
    if os.name != "nt":
        assert stat.S_IMODE(whl.stat().st_mode) == 0o644
    info = mod.verify_wheel(whl, platform_tag="macosx_11_0_arm64", expect_lib="prism/libprism_native.dylib")
    assert info["root_is_purelib"] is False
    assert info["tag"] == "py3-none-macosx_11_0_arm64"
    assert info["binaries"] == ["prism/libprism_native.dylib"]

    with zipfile.ZipFile(whl, "r") as zf:
        msg = email.parser.BytesParser().parsebytes(zf.read("prism_tokens-0.22.0.dist-info/WHEEL"))
        assert msg.get_all("Root-Is-Purelib") == ["false"]
        assert msg.get_all("Tag") == ["py3-none-macosx_11_0_arm64"]
        assert msg.get_payload() == ""

    # Error path must clean up temporary .retag_*.whl file
    missing_wheel = tmp_path / "prism_tokens-0.22.0-py3-none-linux_x86_64.whl"
    with zipfile.ZipFile(missing_wheel, "w") as zf:
        zf.writestr("prism/__init__.py", b"__version__ = '0.22.0'\n")
    with pytest.raises(ValueError, match="Expected exactly 1"):
        mod.finalize_platform_wheel(missing_wheel, platform_tag="linux_x86_64")
    assert not list(tmp_path.glob(".retag_*.whl"))

    # Pure-wheel check must reject any native binary
    pure_bad = tmp_path / "prism_tokens-0.22.0-py3-none-any.whl"
    with zipfile.ZipFile(pure_bad, "w") as zf:
        for k, v in files.items():
            zf.writestr(k, v)
    with pytest.raises(ValueError, match="contains native binaries"):
        mod.verify_wheel(pure_bad, platform_tag="any")


def test_review_regressions(monkeypatch):
    _require_stage3()
    monkeypatch.setattr(_native_loader, "get_stage4_lib", lambda: None)
    monkeypatch.setenv("PRISM_ENABLE_STAGE3_TAPE", "1")
    import ast as _ast
    import ctypes
    from prism._ast_tape import build_ast_tape

    # 1. Valid UTF-8 file containing escaped lone surrogate literal (like pip's unistring.py)
    #    must fall back to pure-Python AST seam extraction, NEVER regex `ref_call`.
    surr_srcs = {
        "pkg/unistr.py": '"""Doc mentioning helper and target."""\nCS = "\\ud800-\\udbff"\ndef helper():\n    return CS\n',
        "pkg/other.py": "def target():\n    return 1\n",
    }
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    evs = [e for p, s in surr_srcs.items() for e in extract_python_skeleton(s, p)]
    nat_out, nat_in = extract_ast_seam_edges(evs, surr_srcs)
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    py_out, py_in = extract_ast_seam_edges(evs, surr_srcs)
    assert dict(nat_out) == dict(py_out)
    assert dict(nat_in) == dict(py_in)

    # 2. Full Unicode decimal digits (\d) in unbounded ReDoS repeat quantifiers
    uni_q_srcs = {
        "pkg/uq.py": (
            "import re\n"
            'A = re.compile("(a+){\\u0661,\\u0662\\u0660}$")\n'
            'B = re.compile("((a)+){\\u0660,}$")\n'
            'C = re.compile("((a)+){,\\u0661\\u0662}$")\n'
            'D = re.compile("((a)+){\\u0665,\\u0661\\u0664}$")\n'
            'E = re.sub("([a]+){2,\\u0662\\u0660}", "", "")\n'
            'F = re.compile("((a)+){,\\u0662}$")\n'
        )
    }
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    nq = scan_python_defects(uni_q_srcs, max_findings=50)
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    pq = scan_python_defects(uni_q_srcs, max_findings=50)
    assert nq == pq
    assert len(nq) == 5

    # 3. POSIX double-slash anchor `//` vs triple-slash `///` relative import resolution
    for prefix in ("//", "///"):
        p_srcs = {
            f"{prefix}pkg/a.py": "from .b import foo\ndef run():\n    foo()\n",
            f"{prefix}pkg/b.py": "def foo():\n    return 1\n",
        }
        monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
        pevs = [e for p, s in p_srcs.items() for e in extract_python_skeleton(s, p)]
        no, ni = extract_ast_seam_edges(pevs, p_srcs)
        monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
        po, pi = extract_ast_seam_edges(pevs, p_srcs)
        assert dict(no) == dict(po)
        assert dict(ni) == dict(pi)
        assert (f"{prefix}pkg/a.py::run" in no) == (prefix == "//")

    # 4. Unknown explicit band string must fall back cleanly to preserve verbatim band
    src_b = "def f():\n    return 1\n"
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    nb = extract_python_skeleton(src_b, "a.py", band="UNKNOWN_BAND")
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    pb = extract_python_skeleton(src_b, "a.py", band="UNKNOWN_BAND")
    _assert_events_exact(nb, pb, "unknown_explicit_band")
    assert nb[0].band == "UNKNOWN_BAND"

    # 5. Deep 300-term BinOp executes natively with PRISM_OK (no depth-256 fallback cliff)
    monkeypatch.delenv("PRISM_DISABLE_NATIVE", raising=False)
    lib = _native_loader.get_stage3_lib()
    deep_src = "def f(x):\n    return " + " + ".join(["x"] * 300) + "\n"
    b = build_ast_tape("a.py", deep_src, _ast.parse(deep_src))
    assert b is not None
    dev_s = extract_python_skeleton(deep_src, "a.py")[0]
    eb, ek = _native_loader.make_prism_bytes(dev_s.event_id.encode("utf-8"))
    sb, sk = _native_loader.make_prism_bytes(b"f")
    ev_in = _native_loader.PrismSeamEventIn(
        file_index=0, start_line=1, end_line=2, is_callable=1, is_class=0, event_id=eb, short_name=sb
    )
    out = _native_loader.PrismSeamEdgeBatchOut(struct_size=ctypes.sizeof(_native_loader.PrismSeamEdgeBatchOut))
    assert lib.prism_extract_ast_seam_edges_tape(ctypes.byref(b.tape), 1, ctypes.byref(ev_in), 1, None, 0, ctypes.byref(out)) == _native_loader.PRISM_OK
    lib.prism_free_seam_batch(ctypes.byref(out))
