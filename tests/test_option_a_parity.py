"""Parity, AST immutability, adversarial import, eigensolver, and Boundary Invariant tests for Option A."""
from __future__ import annotations

import ast
import inspect
import json
from pathlib import Path
import random
import subprocess
import sys

import pytest

from prism.autocomplete import (
    _scan_python_policy_deny_list_ast,
    scan_open_triads,
    scan_policy_scars,
)
from prism.bands import _compute_text_spectrum, _stdlib_classify_pole
from prism.cli import run_repo_xray
from prism.defects import _scan_one_python_file, scan_python_defects
import prism.eidophone as eidophone_mod
from prism.eidophone import (
    _PY_IMPORT_AST_MAX_CHARS,
    _extract_py_imports,
    _extract_py_imports_ast,
    _extract_py_imports_fast,
    _extract_py_imports_from_tree,
    _jacobi_eigh,
    _jacobi_eigh_dense,
    _tridiag_ql_eigh,
    build_code_graph,
    build_code_graph_from_sources,
    solve_laplacian_modes,
    sweep_eidophone,
)
from prism.llm_anatomy import (
    _LLM_BAND_RULES,
    audit_triad_repo_spectral,
    infer_llm_band,
    scan_dataset_pipeline_scars,
    scan_eval_grader_scars,
)
from prism.mcp_server import PrismMCPServer
from prism.skeleton import extract_python_skeleton, extract_skeleton

PRISM_ROOT = Path(__file__).resolve().parents[1]


def test_shared_ast_immutability_across_all_xray_consumers() -> None:
    """Every AST consumer sharing `ast_cache` must leave `ast.Module` strictly unmutated."""
    src = (
        "import os, tarfile, yaml\n"
        "from pathlib import Path\n"
        "FORBIDDEN_HOSTS = {'evil.example'}\n"
        "def run_all(p, s, archive):\n"
        "    if p:\n"
        "        x = os.path.realpath(os.path.abspath(p))\n"
        "    elif p:\n"
        "        x = 1\n"
        "    archive.extractall(p)\n"
        "    return yaml.load(s)\n"
    )
    tree = ast.parse(src, filename="sample.py")
    before = ast.dump(tree, include_attributes=True)
    cache: dict[str, ast.Module | None] = {"sample.py": tree}

    evs = extract_python_skeleton(src, "sample.py", tree=tree)
    assert evs
    assert ast.dump(tree, include_attributes=True) == before

    defects = _scan_one_python_file("sample.py", src, _ast_cache=cache)
    assert defects
    assert ast.dump(tree, include_attributes=True) == before

    deny = _scan_python_policy_deny_list_ast(src, tree=tree)
    assert deny == (3, "FORBIDDEN_HOSTS")
    assert ast.dump(tree, include_attributes=True) == before

    imps = _extract_py_imports_from_tree(tree, "sample.py")
    assert len(imps) == 4
    assert ast.dump(tree, include_attributes=True) == before

    scan_eval_grader_scars({"eval_grader.py": src}, _ast_cache={"eval_grader.py": tree})
    assert ast.dump(tree, include_attributes=True) == before

    scan_dataset_pipeline_scars({"sample.py": src}, _ast_cache=cache)
    assert ast.dump(tree, include_attributes=True) == before


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("triple_in_comment", '# """\nimport real_mod\n'),
        ("triple_in_single_quote", 'x = \'"""\'\nimport real_mod\n'),
        ("escaped_triple", 'x = """hello \\""" import fake """\nimport real_mod\n'),
        ("raw_triple", 'x = r"""hello\nimport fake\n"""\nimport real_mod\n'),
        ("fstr_nested_same_quote", 's = f"a {"; import fake "} b"\nimport real_mod\n'),
        pytest.param(
            "fstr_multiline_312",
            's = f"a {\n1\n}"\nimport real_mod\n',
            marks=pytest.mark.skipif(
                sys.version_info < (3, 12),
                reason="PEP 701 multiline single-quoted f-string requires Python 3.12+",
            ),
        ),
        ("bs_continued_str", 's = "hello \\\nimport fake"\nimport real_mod\n'),
        ("bs_continued_import", "from \\\n  pkg.sub \\\n  import a, b as c\n"),
        ("multiline_paren_comments", "from pkg.sub import (\n  # comment\n  a,\n  b as c, # trailing\n)\n"),
        ("semicolon_chain", "x = 1; import a; from b import c, d\n"),
        ("colon_inline", "if cond: import a\ntry: from b import c\nexcept ImportError: import d\n"),
        ("yield_and_raise_from", "def f():\n    yield from g()\n    raise ValueError() from None\n"),
        ("ident_substring", "important = 1\ndef import_x(): pass\nobj.import_y = 2\n"),
        ("nested_in_class_def", "class C:\n    def m(self):\n        from . import sibling\n        from ..up import x\n"),
        ("wildcard_relative", "from .pkg import *\nfrom .. import a, b\n"),
        ("multi_import_as", "import a.b as ab, c.d, e as f\n"),
        ("bom_import", "\ufeffimport bom_mod\n"),
        ("docstring_fake", '"""Example:\n    import fake_doc\n    from fake import x\n"""\nimport real_mod\n'),
        ("single_quote_fake", "x = 'import fake1'; y = \"from fake2 import z\"\nimport real_mod\n"),
        ("comment_fake", "# import fake1\n# from fake2 import z\nimport real_mod\n"),
        ("escaped_quote_before_import", 'x = "abc\\"" ; import real_mod\n'),
        ("dict_colon_not_import", 'd = {"k": from_val, "m": import_val}\n'),
        ("triple_then_same_line_import", 'x = """a"""; import real_mod\n'),
        ("raw_escaped_quote", 'x = r"\\"" ; import real_mod\n'),
        ("fstr_normal", 'x = f"val={y}"; import real_mod\n'),
        ("empty_file", ""),
        ("no_imports", "x = 1 + 2\n"),
        ("match_case_import", "match x:\n    case 1:\n        from pkg import matched_mod\n"),
        ("comment_trailing_bs_before_import", "# path C:\\\nimport real_mod\n"),
        ("comment_trailing_bs_before_triple", '# path C:\\\n"""\nimport fake\n"""\nimport real_mod\n'),
        ("inline_comment_trailing_bs_before_import", "x = 1  # path C:\\\nimport real_mod\n"),
        ("cr_only_comment_before_import", "# comment\rimport real_mod\r"),
        ("cr_only_stmt_before_import", "x = 1\rimport real_mod\r"),
        ("cr_only_triple_quote", '"""doc\rimport fake\r"""\rimport real_mod\r'),
        ("fstr_312_balanced_brace_inner_quote", 's = f"{\'}\' + "a; import fake"}"\n'),
        ("fstr_312_triple_balanced_brace", 's = f"""{\'}\' + """\nimport fake\n"""}"""\n'),
        ("fstr_312_comment_brace", 's = f"""{\n# }\n"""\nimport fake\n"""}"""\n'),
        ("fstr_312_double_brace_trick", 's = f"{ {{1}: "a; import fake\n"} }"\n'),
        ("fstr_312_double_brace_valid", 's = f"{ {{1}: "a; import fake"} }"\nimport real_mod\n'),
        ("fstr_312_multiline_after_brace_semi", 's = f"a {\n1\n}; import fake; {\n2\n}"\nimport real_mod\n'),
        ("fstr_312_multiline_after_brace_from", 's = f"a {\n1\n}; from fake import x; {\n2\n}"\nimport real_mod\n'),
        ("fstr_312_multiline_fmt_spec_colon", 's = f"a {\n1\n: import fake; }"\nimport real_mod\n'),
        ("fstr_312_multiline_fmt_spec_hash", 's = f"a {\n1\n: import fake # }"\nimport real_mod\n'),
        ("fstr_312_multiline_triple_after_brace", 's1 = f"a {\n1\n} """\nimport real_mod\ns2 = f"b {\n2\n} """\n'),
        ("fstr_312_multiline_triple_in_fmt_spec", 's1 = f\'a {\n1\n: """}\'\nimport real_mod\ns2 = f\'b {\n2\n: """}\'\n'),
        ("fstr_312_multiline_hash_before_real", "s = f'a {\n1\n} # '; import real_mod\n"),
        ("fstr_312_multiline_fmtspec_hash_before_real", "s = f'a {\n1\n: #}'; import real_mod\n"),
        ("fstr_312_multiline_quote_before_real", 's = f\'a {\n1\n} "\'; import real_mod; x = "hi"\n'),
        ("fstr_312_multiline_fmtspec_quote_before_real", 's = f\'a {\n1\n: "}\'; import real_mod; x = "hi"\n'),
        (
            "fstr_312_multiline_fmtspec_quote_before_triple",
            's1 = f\'a {\n1\n: "}\' + "x" + """\nimport fake\n"""\nimport real_mod\n',
        ),
        ("tstr_314_multiline_after_brace_semi", 's = t"a {\n1\n}; import fake; {\n2\n}"\nimport real_mod\n'),
        ("fstr_312_fmtspec_quote_desync_comment", 's = f"{1:\'{\'}\' + " # "}\'}"; import real_mod\n'),
        ("fstr_312_fmtspec_quote_desync_triple", 's = f"{1:\'{\'}\' + " \'\'\' "}\'}"\nimport real_mod\n# \'\'\'\n'),
        ("fstr_312_triple_fmtspec_desync_nested", 's = f"""{1:\'{\'}\' + """\nimport fake\n"""}\'}"""\nimport real_mod\n'),
        ("fstr_312_debug_eq_fmtspec_desync", 's = f"{1=:\'{\'}\' + " # "}\'}"; import real_mod\n'),
        (
            "fstr_312_multiline_fmtspec_hash_fake_then_real_triple",
            's = f\'a {\n1\n: # """ } \' + """\nimport fake\n"""\nimport real_mod\n# """\n',
        ),
        (
            "fstr_312_multiline_fmtspec_paren_hash_then_real_triple",
            's = f\'a {\n1\n: (1) # """ }\' + """\nimport fake\n"""\nimport real_mod\n# """\n',
        ),
        ("tstr_314_fmtspec_quote_desync_comment", 's = t"{1:\'{\'}\' + " # "}\'}"; import real_mod\n'),
        ("fstr_py310_fmtspec_hash_and_quotes", 's = f"{1:#x} {2:\'a\'}"; import real_mod\n'),
        ("fstr_triple_unmatched_rbrace", 's = f"""a}"""\nimport real_mod\n'),
        ("bs_continued_str_with_hash_line_semi", 's = "hello \\\n# \\\nimport fake; "\nimport real_mod\n'),
        ("bs_continued_str_with_hash_line_hash", 's = "hello \\\n# \\\nimport fake # \\\n"\nimport real_mod\n'),
        ("bs_after_colon_import", "if True: \\\n    import real_mod\n"),
        ("bs_after_semi_import", "x = 1; \\\n    import real_mod\n"),
        ("leading_bs_before_import", "\\\nimport real_mod\n"),
        ("leading_bs_indented_error", "\\\n    import real_mod\n"),
        ("bs_after_colon_from", "if True: \\\n    from pkg import mod\n"),
        ("form_feed_before_import", "\x0cimport real_mod\n"),
        ("from_with_form_feed", "from\x0cpkg\x0cimport\x0cmod\n"),
        ("top_level_tab_indent_error", "\tfrom\tpkg\timport\tmod\n"),
        ("nul_byte_fast", "import real_mod\n\x00\n"),
    ],
)
def test_fast_py_import_extractor_matches_ast_adversarial(name: str, code: str) -> None:
    """Both `_extract_py_imports_fast` and `_extract_py_imports` must match `ast.parse` on adversarial constructs."""
    got_fast = sorted(_extract_py_imports_fast(code, "pkg/sub/mod.py"))
    got_pub = sorted(_extract_py_imports(code, "pkg/sub/mod.py"))
    ref = sorted(_extract_py_imports_ast(code, "pkg/sub/mod.py"))
    assert got_fast == ref, f"{name} (fast): got={got_fast!r} != ref={ref!r}"
    assert got_pub == ref, f"{name} (public): got={got_pub!r} != ref={ref!r}"


def test_extract_py_imports_invalid_syntax_ceiling_and_graph_cache_parity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`_extract_py_imports` must match `ast.parse` on broken/Py2/template files <= 260k chars and keep graph cache parity."""
    # 1. Invalid Python-2, cookiecutter/Jinja, truncated syntax, and NUL-byte files <= 260_000 chars fail closed to []
    invalid_cases = [
        ("py2_print", 'import os\nprint "hi"\n'),
        ("cookiecutter_jinja_block", "import os\n{% if cookiecutter.flag %}\nx = 1\n{% endif %}\n"),
        ("cookiecutter_class", "import os\nclass {{ cookiecutter.cls }}:\n    pass\n"),
        ("broken_def", "from pkg import mod\ndef broken(:\n"),
        ("nul_byte", "import os\n\x00\n"),
    ]
    for label, src in invalid_cases:
        assert _extract_py_imports_ast(src, "pkg/mod.py") == [], f"{label} unexpectedly parsed"
        assert _extract_py_imports(src, "pkg/mod.py") == [], f"{label} did not fail closed to []"
    # Note: bare `{{ cookiecutter.pkg }}` is valid Python syntax (nested set literal) so both match `[("os", ())]`
    cc_set_src = "import os\n{{ cookiecutter.pkg }}\n"
    assert _extract_py_imports(cc_set_src, "pkg/mod.py") == _extract_py_imports_ast(cc_set_src, "pkg/mod.py") == [("os", ())]

    # 2. Exact 260_000-char ceiling routes to `_extract_py_imports_ast`; 260_001-char valid file routes to `_extract_py_imports_fast`
    assert _PY_IMPORT_AST_MAX_CHARS == 260_000
    invalid_head = "import os\n"
    invalid_tail = 'print "hi"\n'
    pad_len = _PY_IMPORT_AST_MAX_CHARS - len(invalid_head) - len(invalid_tail)
    exact_ceiling_invalid = invalid_head + ("#" + "a" * (pad_len - 2) + "\n") + invalid_tail
    assert len(exact_ceiling_invalid) == _PY_IMPORT_AST_MAX_CHARS

    valid_head = "import os\nfrom pkg import sub\n"
    valid_pad_len = (_PY_IMPORT_AST_MAX_CHARS + 1) - len(valid_head)
    over_ceiling_valid = valid_head + ("#" + "b" * (valid_pad_len - 2) + "\n")
    assert len(over_ceiling_valid) == _PY_IMPORT_AST_MAX_CHARS + 1

    calls: list[str] = []
    orig_ast = eidophone_mod._extract_py_imports_ast
    orig_fast = eidophone_mod._extract_py_imports_fast

    def _spy_ast(txt: str, rel_posix: str) -> list[tuple[str, tuple[str, ...]]]:
        calls.append("ast")
        return orig_ast(txt, rel_posix)

    def _spy_fast(txt: str, rel_posix: str) -> list[tuple[str, tuple[str, ...]]]:
        calls.append("fast")
        return orig_fast(txt, rel_posix)

    monkeypatch.setattr(eidophone_mod, "_extract_py_imports_ast", _spy_ast)
    monkeypatch.setattr(eidophone_mod, "_extract_py_imports_fast", _spy_fast)

    assert _extract_py_imports(exact_ceiling_invalid, "pkg/mod.py") == []
    assert calls == ["ast"]

    calls.clear()
    got_over = sorted(_extract_py_imports(over_ceiling_valid, "pkg/mod.py"))
    assert calls == ["fast"]
    assert got_over == sorted(orig_ast(over_ceiling_valid, "pkg/mod.py")) == [("os", ()), ("pkg", ("pkg.sub",))]

    # Multi-byte UTF-8 file (>260_000 UTF-8 bytes, <=260_000 chars) still routes to AST and fails closed on invalid syntax
    mb_invalid = "import os\n#" + ("é" * 130_001) + '\nprint "hi"\n'
    assert len(mb_invalid.encode("utf-8")) > _PY_IMPORT_AST_MAX_CHARS
    assert len(mb_invalid) <= _PY_IMPORT_AST_MAX_CHARS
    calls.clear()
    assert _extract_py_imports(mb_invalid, "pkg/mod.py") == []
    assert calls == ["ast"]

    # Oversized (>260_000 chars) NUL-byte and leading-backslash indent-error files still fail closed to []
    over_nul = "import os\n#" + ("c" * _PY_IMPORT_AST_MAX_CHARS) + "\n\x00\n"
    calls.clear()
    assert _extract_py_imports(over_nul, "pkg/mod.py") == []
    assert calls == ["fast"]

    over_bs_indent = "\\\n    import os\n#" + ("d" * _PY_IMPORT_AST_MAX_CHARS) + "\n"
    calls.clear()
    assert _extract_py_imports(over_bs_indent, "pkg/mod.py") == []
    assert calls == ["fast", "ast"]

    # Oversized (>260_000 chars) non-import syntax error follows the documented lexical-scanner contract
    over_non_import_err = "import os\n#" + ("e" * _PY_IMPORT_AST_MAX_CHARS) + '\nprint "hi"\n'
    calls.clear()
    assert _extract_py_imports(over_non_import_err, "pkg/mod.py") == [("os", ())]
    assert calls == ["fast"]

    monkeypatch.undo()

    # 3. `build_code_graph` with full/partial/no `_ast_cache`, `build_code_graph_from_sources`, and `run_repo_xray`
    #    with truncated vs full `max_files` must agree identically on mixed valid/broken/Py2/Jinja/multi-byte repos
    files = {
        "target.py": "VAL = 1\n",
        "good.py": "import target\n",
        "py2_broken.py": 'import target\nprint "hi"\n',
        "cookiecutter_broken.py": "import target\n{% if cookiecutter.flag %}\nx = 1\n{% endif %}\n",
        "multibyte_broken.py": "import target\n#" + ("é" * 130_001) + '\nprint "hi"\n',
        "tests/test_good.py": "import target\n",
        "tests/test_unrelated_broken.py": 'import target\nprint "hi"\n',
    }
    for rel, content in files.items():
        fp = tmp_path / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")

    full_cache: dict[str, ast.Module | None] = {}
    for rel, content in files.items():
        try:
            full_cache[rel] = ast.parse(content, filename=rel)
        except (SyntaxError, ValueError):
            full_cache[rel] = None

    partial_cache: dict[str, ast.Module | None] = {
        "good.py": full_cache["good.py"],
        "py2_broken.py": full_cache["py2_broken.py"],
        "tests/test_good.py": full_cache["tests/test_good.py"],
    }

    g_nocache = build_code_graph(tmp_path)
    g_full = build_code_graph(tmp_path, _ast_cache=full_cache)
    g_partial = build_code_graph(tmp_path, _ast_cache=partial_cache)
    g_inmem = build_code_graph_from_sources(files)

    assert g_nocache.nodes == g_full.nodes == g_partial.nodes == g_inmem.nodes
    assert g_nocache.directed_edges == g_full.directed_edges == g_partial.directed_edges == g_inmem.directed_edges
    assert g_nocache.test_to_src == g_full.test_to_src == g_partial.test_to_src == g_inmem.test_to_src

    good_idx = g_nocache.nodes.index("good.py")
    target_idx = g_nocache.nodes.index("target.py")
    assert g_nocache.directed_edges == ((good_idx, target_idx, 1.0),)
    assert g_nocache.test_to_src["tests/test_good.py"] == ("target.py",)
    assert g_nocache.test_to_src["tests/test_unrelated_broken.py"] == ()

    rep_small = run_repo_xray(tmp_path, max_files=2)
    rep_full = run_repo_xray(tmp_path, max_files=400)
    assert rep_small["architecture"] == rep_full["architecture"]
    assert rep_small["architecture"]["nodes"] == 5
    assert rep_small["architecture"]["lcc_size"] == 2


def test_ql_eigensolver_residual_orthonormality_and_degenerate_parity() -> None:
    """Householder + Implicit QL must match cyclic Jacobi across dense, tridiagonal, and degenerate matrices."""
    rng = random.Random(2026)

    # 1. Random dense symmetric matrices across sizes 0..32
    for n in (0, 1, 2, 3, 5, 6, 12, 32):
        M = [[0.0] * n for _ in range(n)]
        for i in range(n):
            for j in range(i, n):
                v = rng.uniform(-3.0, 3.0)
                M[i][j] = M[j][i] = v
        ev_ql, V_ql = _jacobi_eigh(M)
        ev_j, _ = _jacobi_eigh_dense(M)
        assert len(ev_ql) == n
        if n == 0:
            continue
        assert all(ev_ql[i] <= ev_ql[i + 1] + 1e-12 for i in range(n - 1))
        assert max(abs(a - b) for a, b in zip(ev_ql, ev_j)) < 1e-10
        for col in range(n):
            res = max(
                abs(sum(M[r][k] * V_ql[k][col] for k in range(n)) - ev_ql[col] * V_ql[r][col])
                for r in range(n)
            )
            assert res < 1e-10
        for c1 in range(n):
            for c2 in range(n):
                dot = sum(V_ql[r][c1] * V_ql[r][c2] for r in range(n))
                assert abs(dot - (1.0 if c1 == c2 else 0.0)) < 1e-10

    # 2. Split tridiagonal (interior zero off-diagonal) + repeated eigenvalues
    diag = [2.0, 2.0, 2.0, 5.0, 5.0, 1.0, 1.0, 3.0]
    off = [0.5, 0.0, 0.0, 1.2, 0.0, 0.7, 0.0]
    ev_t, V_t = _tridiag_ql_eigh(diag, off)
    T = [[0.0] * len(diag) for _ in range(len(diag))]
    for i, dv in enumerate(diag):
        T[i][i] = dv
        if i < len(off):
            T[i][i + 1] = T[i + 1][i] = off[i]
    ev_ref, _ = _jacobi_eigh_dense(T)
    assert max(abs(a - b) for a, b in zip(ev_t, ev_ref)) < 1e-12
    for col in range(len(diag)):
        res = max(
            abs(sum(T[r][k] * V_t[k][col] for k in range(len(diag))) - ev_t[col] * V_t[r][col])
            for r in range(len(diag))
        )
        assert res < 1e-12

    # 3. Complete graph K_10 normalized Laplacian (9-fold repeated eigenvalue 10/9)
    n_k = 10
    k_adj = [tuple((j, 1.0) for j in range(n_k) if j != i) for i in range(n_k)]
    evals, psis, resids = solve_laplacian_modes(k_adj, num_modes=5)
    assert len(evals) == 5
    for lam, psi, res in zip(evals, psis, resids):
        assert abs(lam - (10.0 / 9.0)) < 1e-11
        assert res < 1e-11
        peak_i = max(range(n_k), key=lambda r: abs(psi[r]))
        assert psi[peak_i] > 0.0

    # 4. QL fallback (`iters > max_iter`) with Q_cols=None MUST multiply accumulated Zt @ Q_fb
    fb_diag = [2.0, 1.5, 3.0, 0.5, 4.0, 2.5]
    fb_off = [0.8, 0.7, 0.9, 0.6, 0.5]
    ev_fb, V_fb = _tridiag_ql_eigh(fb_diag, fb_off, max_iter=1)
    T_fb = [[0.0] * len(fb_diag) for _ in range(len(fb_diag))]
    for i, dv in enumerate(fb_diag):
        T_fb[i][i] = dv
        if i < len(fb_off):
            T_fb[i][i + 1] = T_fb[i + 1][i] = fb_off[i]
    for col in range(len(fb_diag)):
        res_fb = max(
            abs(sum(T_fb[r][k] * V_fb[k][col] for k in range(len(fb_diag))) - ev_fb[col] * V_fb[r][col])
            for r in range(len(fb_diag))
        )
        assert res_fb < 1e-10

    # 5. Python 3.10/3.11 `_dot` fallback (`math.fsum` when `math.sumprod` is unavailable)
    orig_sumprod = eidophone_mod._SUMPROD
    try:
        a_vec = [1.5, -2.25, 3.75, 0.125]
        b_vec = [0.5, 4.0, -1.0, 8.0]
        ref_dot = eidophone_mod._dot(a_vec, b_vec)
        eidophone_mod._SUMPROD = None
        fb_dot = eidophone_mod._dot(a_vec, b_vec)
        assert abs(fb_dot - ref_dot) < 1e-14
    finally:
        eidophone_mod._SUMPROD = orig_sumprod


def test_defects_sound_gates_preserve_cross_file_contracts_and_edge_cases() -> None:
    """Sound AST gates must never miss cross-file contracts (`rebound_top_level_names`, bare imports, string annotations)."""
    # 1. Tarfile with rebound top-level helper >25 lines above call (no yaml, no bare raise)
    filler = "x = 1\n" * 30
    src_tar_clean = (
        "import tarfile\n"
        "def safe_members(tf):\n"
        "    for m in tf.getmembers():\n"
        "        if m.isfile() and p.is_relative_to(base):\n"
        "            yield m\n"
        + filler
        + "def run(path, dest):\n"
        "    with tarfile.open(path) as tf:\n"
        "        tf.extractall(dest, members=safe_members(tf))\n"
    )
    assert not any(h["scar_type"] == "tarfile_extractall_no_filter" for h in scan_python_defects({"a.py": src_tar_clean}))
    src_tar_rebound = src_tar_clean.replace(
        "def run(path, dest):",
        "safe_members = lambda tf: tf.getmembers()\ndef run(path, dest):",
    )
    hits = scan_python_defects({"a.py": src_tar_rebound})
    assert any(h["scar_type"] == "tarfile_extractall_no_filter" for h in hits)

    # 2. Direct `from yaml import load as custom_load` (no `yaml.` attribute call!)
    src_yaml_direct = "from yaml import load as custom_load\ndef f(s):\n    return custom_load(s)\n"
    hits_y = scan_python_defects({"y.py": src_yaml_direct})
    assert any(h["scar_type"] == "unsafe_yaml_load" for h in hits_y)

    # 3. Aliased `from os.path import realpath as rp, abspath as ap`
    src_rp = "from os.path import realpath as rp, abspath as ap\ndef f(p):\n    return rp(ap(p))\n"
    hits_rp = scan_python_defects({"p.py": src_rp})
    assert any(h["scar_type"] == "realpath_wraps_abspath_or_normpath" for h in hits_rp)

    # 4. ZipFile string annotation WITHOUT `import zipfile`
    src_zip = (
        'def check(zf: "zipfile.ZipFile"):\n'
        "    for name in zf.namelist():\n"
        '        if "\\x00" in name:\n'
        "            raise ValueError('bad')\n"
    )
    hits_z = scan_python_defects({"z.py": src_zip})
    assert any(h["scar_type"] == "zipfile_nul_check_on_truncated_filename" for h in hits_z)

    # 5. Duplicate elif with distinct bodies vs identical bodies
    src_elif = (
        "def f(x):\n"
        "    if x == 1:\n"
        "        return 'a'\n"
        "    elif x == 1:\n"
        "        return 'b'\n"
    )
    hits_e = scan_python_defects({"e.py": src_elif})
    assert any(h["scar_type"] == "duplicate_if_elif_condition" for h in hits_e)

    # 6. Policy scanner PEP 3131 NFKC fullwidth identifier vs benign non-ASCII comment
    src_nfkc = "ＦＯＲＢＩＤＤＥＮ_HOSTS = {'evil'}\n"
    pol_nfkc = scan_policy_scars({"pol.py": src_nfkc})
    assert any(h["scar_type"] == "deny_list_without_allow_list" for h in pol_nfkc)
    src_emdash = "# Pure comment — no deny list here × 2\nx = 1\n"
    assert scan_policy_scars({"clean.py": src_emdash}) == []

    # 7. Unicode long-s `# noqa: ſ506` under re.IGNORECASE must still suppress unsafe_yaml_load
    src_long_s_noqa = "import yaml\nyaml.load(x)  # noqa: \u017f506\n"
    assert scan_python_defects({"u.py": src_long_s_noqa}) == []


def test_canonical_spectrum_matches_lab_spectrum_including_latex_and_precedence() -> None:
    """`prism.bands._compute_text_spectrum` must match `lab.spectrum` identically including LaTeX tokens."""
    lab_spectrum = pytest.importorskip("lab.spectrum")
    regex_py_src = (
        "import re\n"
        r'RX = re.compile(r"\s+\w+\section*\b")' + "\n"
        "def set_error(x): return x\n"
    )
    ast.parse(regex_py_src)
    samples = [
        ("math.tex", r"\begin{theorem} \forall x \in S, \lambda x \to \bot \section*{Proof} \end{theorem}"),
        ("regex.py", regex_py_src),
        ("ui.tsx", "export interface Props { readonly count: number; }\nexport function View(p: Props) { return p.count; }\n"),
        ("empty.py", "   \n()[]{}\n"),
    ]
    for path_label, sample in samples:
        got = _compute_text_spectrum(sample, path_label)
        assert got["engine"] == "prism.stdlib"
        rr = lab_spectrum.assess_rework_risk(sample, path=path_label)
        assert got["semantic_tokens"] == rr.semantic_tokens
        assert got["bnd_pct"] == round(rr.bnd_share * 100.0, 1)
        assert got["pressure_pct"] == round(rr.pressure_share * 100.0, 1)
        assert got["tru_mag_pct"] == round(rr.mag_tru_share * 100.0, 1)
        assert got["rework_risk_r"] == rr.rework_ratio
        assert got["risk_score"] == rr.risk_score
        assert got["risk_tier"] == rr.risk_tier
        assert got["est_rework_prob"] == rr.est_rework_prob
        assert got["recommended_preset"] == rr.recommended_preset
        assert got["pole_shares"] == dict(rr.pole_shares)
    # Multi-pole precedence: ERR precedes SET in lexicon order
    assert _stdlib_classify_pole("set_error") == "ERR"


def test_infer_llm_band_matches_reference_rules_on_overlaps_and_residuals() -> None:
    """Fast token-dict `infer_llm_band` must match reference 12-regex scoring on overlaps and residuals."""
    def _ref_infer(path: str, source: str = "", *, title: str = "", vertex_hint: str = "") -> str:
        p_norm = path.replace("\\", "/")
        sample = source[:3500]
        scores = {b: 0 for b, _, _ in _LLM_BAND_RULES}
        path_w = 2 if title else 4
        title_w = 5 if title else 3
        for band, path_rx, content_rx in _LLM_BAND_RULES:
            p_hits = len(path_rx.findall(p_norm))
            if p_hits:
                scores[band] += path_w * min(2 if title else 3, p_hits)
            if title:
                t_hits = len(content_rx.findall(title)) + len(path_rx.findall(title))
                if t_hits:
                    scores[band] += title_w * min(3, t_hits)
            if sample:
                c_hits = len(content_rx.findall(sample))
                if c_hits:
                    scores[band] += min(6, c_hits)
        if max(scores.values()) == 0:
            v = vertex_hint.strip().lower()
            return "INTEGRATION" if v == "eval" else ("CONTROLLER" if v == "dataset" else "MODEL")
        order = (
            "UNIT", "INTEGRATION", "TYPES", "MODEL", "CONTRACT", "CONTROLLER",
            "ARCH", "DOMAIN", "VIEW", "INTERACTION", "PROCESS", "DEVOPS",
        )
        return max(order, key=lambda b: (scores[b], -order.index(b)))

    cases = [
        ("docs/dataset_card.md", "apache-2.0 cc-by red-team redacted", "dataset_card", ""),
        ("src/pipeline_parallel.py", "triton.jit kv_cache fsdp", "def pipeline_parallel():", ""),
        ("eval/exec_eval.py", "pass@k pass@1 pass@10 swe-bench humaneval+ mbpp+", "def exec_eval():", "eval"),
        ("src/chat.py", "role: 'system' chat_template jsonl.gz deduplicated quantized", "def format():", ""),
        ("src/generic.py", "x = 1 + 2", "def helper():", "dataset"),
        ("src/model_card.py", "reproducibility checkpoint", "model_card", ""),
        ("src/unicode.py", "P\u0130I quant\u0131ze \u017fwe-bench", "", ""),
    ]
    for p, src, title, hint in cases:
        assert infer_llm_band(p, src, title=title, vertex_hint=hint) == _ref_infer(p, src, title=title, vertex_hint=hint)


def test_audit_triad_repo_spectral_does_not_reuse_truncated_graph(tmp_path: Path) -> None:
    """When `max_files < 2000` truncates `graph`, `open_triads` must still match `scan_open_triads` (2000-file default)."""
    (tmp_path / "a_test.py").write_text("import b_ok\n", encoding="utf-8")
    (tmp_path / "b_ok.py").write_text("x = 1\n", encoding="utf-8")
    for i in range(5):
        (tmp_path / f"c{i}_caller.py").write_text("import z_hub\n", encoding="utf-8")
    (tmp_path / "z_hub.py").write_text("y = 2\n", encoding="utf-8")

    rep_trunc = audit_triad_repo_spectral(tmp_path, max_files=5, min_degree=4)
    ref_triads = scan_open_triads(tmp_path, min_degree=4)
    assert len(rep_trunc["open_triads"]) == len(ref_triads) == 1
    assert rep_trunc["open_triads"][0]["file"] == "z_hub.py"


def test_boundary_invariants_zero_cycles_mcp_schema_pyi_sync_and_stdlib_parity(tmp_path: Path) -> None:
    """Verify 0 import cycles in prism/, <1,000-tok MCP schema, synced skeleton.pyi, and zero-dep xray parity."""
    # 1. Zero import cycles inside prism/
    g_prism = build_code_graph(PRISM_ROOT, include_subdirs=["prism"], max_files=2000)
    eido_prism = sweep_eidophone(g_prism, max_modes=4)
    assert eido_prism["rootless_cycles"]["cycle_count"] == 0

    # 2. < 1,000-tok compact prism-mcp schema
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    resp = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    schema_toks = len(json.dumps(resp, separators=(",", ":"), ensure_ascii=False)) / 4.0
    assert schema_toks < 1000.0

    # 3. prism/skeleton.pyi synced with extract_python_skeleton & extract_skeleton
    pyi_text = (PRISM_ROOT / "prism" / "skeleton.pyi").read_text(encoding="utf-8")
    pyi_tree = ast.parse(pyi_text)
    pyi_funcs = {n.name: n for n in pyi_tree.body if isinstance(n, ast.FunctionDef)}
    for fn_name, fn_obj in (
        ("extract_python_skeleton", extract_python_skeleton),
        ("extract_skeleton", extract_skeleton),
    ):
        assert fn_name in pyi_funcs
        pyi_kw = [a.arg for a in pyi_funcs[fn_name].args.kwonlyargs]
        rt_kw = [
            p.name
            for p in inspect.signature(fn_obj).parameters.values()
            if p.kind is inspect.Parameter.KEYWORD_ONLY
        ]
        assert pyi_kw == rt_kw

    # 4. Exact run_repo_xray parity with numpy/scipy/lab blocked (airgapped SPL equivalence)
    pkg = tmp_path / "mini"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    app_src = (
        "import re\n"
        r'RX = re.compile(r"\s+\forall\b")' + "\n"
        "def f(x: int) -> int:\n"
        "    return x + 1\n"
    )
    (pkg / "app.py").write_text(app_src, encoding="utf-8")
    app_disk_src = (pkg / "app.py").read_text(encoding="utf-8")
    assert r'r"\s+\forall\b"' in app_disk_src
    assert "\n" in app_disk_src
    app_tree = ast.parse(app_disk_src)
    assert any(isinstance(n, ast.FunctionDef) and n.name == "f" for n in app_tree.body)
    app_events = extract_python_skeleton(app_disk_src, "mini/app.py", tree=app_tree)
    assert any(ev.kind == "func" and ev.event_id.endswith("::f") for ev in app_events)
    assert any(ev.kind == "const" and ev.event_id.endswith("::RX") for ev in app_events)
    rep_venv = run_repo_xray(tmp_path)
    rep_venv.pop("elapsed_ms", None)
    assert rep_venv["compression"]["files_parsed"] == 1
    assert rep_venv["compression"]["total_events"] >= 3
    assert rep_venv["compression"]["hydration_lossless_pct"] == 100.0

    code = f"""
import json, sys
class _Block:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in ('numpy', 'scipy', 'lab'):
            raise ImportError('blocked')
        return None
sys.meta_path.insert(0, _Block())
from prism.cli import run_repo_xray
rep = run_repo_xray({str(tmp_path)!r})
rep.pop('elapsed_ms', None)
print(json.dumps(rep, sort_keys=True))
"""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=PRISM_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    rep_stdlib = json.loads(proc.stdout)
    assert rep_stdlib == rep_venv
