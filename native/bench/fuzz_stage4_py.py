"""Differential fuzzer for Stage 4 C++20 Python lexer/parser/emitter vs running CPython.

Checks two hard soundness invariants on every generated case (module + eval-mode annotations):
  1. Never silently accept invalid Python (if CPython ast.parse rejects, Stage 4 MUST return != PRISM_OK).
  2. Whenever Stage 4 returns PRISM_OK, outputs MUST match pure-Python P byte-for-byte:
     - `scan_python_defects` (exercises `ast.dump`, `code_no_comments`, `noqa_s506_lines`, eval-mode annotations)
     - `extract_python_skeleton` (exercises `ast.unparse`, cleandoc `DOC_FIRST`, line numbers, CRLF/CR/LF)
     - `code_no_comments` vs `prism.skeleton_types.strip_py_comments`
     - `noqa_s506_lines` vs `prism._defects_regex._comment_noqa_s506_lines`

Run on both Python 3.15.1 and Python 3.10.9:
    PYTHONPATH=. .venv/bin/python native/bench/fuzz_stage4_py.py --iters 4000 --seed 20261219
    PYTHONPATH=. /Users/seangrady/miniforge3/bin/python3.10 native/bench/fuzz_stage4_py.py --iters 4000 --seed 20261219
"""
from __future__ import annotations

import argparse
import ast
import ctypes
import os
import random
import sys
from typing import Any

from prism import _native_loader
from prism._defects_regex import _comment_noqa_s506_lines
from prism.defects import scan_python_defects
from prism.eidophone import _extract_py_imports_ast, _extract_py_imports_batch_stage4_native
from prism.skeleton import extract_python_skeleton, extract_skeleton
from prism.skeleton_types import strip_py_comments


def _parse_raw_status(lib: Any, src: str, flags: int, path: str = "fuzz.py") -> tuple[int, str | None, list[int] | None]:
    try:
        pb, pk = _native_loader.make_prism_bytes(path.encode("utf-8"))
        sb, sk = _native_loader.make_prism_bytes(src.encode("utf-8"))
    except UnicodeEncodeError:
        return -1, None, None
    tp = ctypes.c_void_p()
    st = int(lib.prism_parse_py_to_tape(pb, sb, flags, 0, ctypes.byref(tp)))
    if st != 0:
        return st, None, None
    try:
        tv = lib.prism_owned_tape_view(tp).contents
        code_nc = None
        if tv.flags & _native_loader.TAPE_F_HAS_CODE_LINES:
            raw_nc = ctypes.string_at(tv.code_no_comments.ptr, tv.code_no_comments.len) if tv.code_no_comments.len else b""
            code_nc = raw_nc.decode("utf-8")
        noqa = [int(tv.noqa_s506_lines[i]) for i in range(tv.noqa_s506_count)]
        return st, code_nc, noqa
    finally:
        lib.prism_free_owned_tape(tp)
        _ = (pk, sk)


def _gen_expr(rng: random.Random, depth: int = 0) -> str:
    if depth >= 3:
        return rng.choice([
            "x", "y", "z", "0", "1", "2", "123", "True", "False", "None", "...",
            "'a'", '"b"', "'a\"b'", "\"a'b\"", "'\\n\\t'", "'\\x1f'", "r'\\n'",
            "b'ab'", "b'\\x00\\xff'", "1.0", "1e0", "1j", "1.0j", "()", "[]", "{}",
        ])
    choice = rng.randrange(20)
    if choice == 0:
        op = rng.choice(["+", "-", "*", "/", "//", "%", "**", "|", "&", "^", "<<", ">>", "@"])
        return f"({_gen_expr(rng, depth + 1)} {op} {_gen_expr(rng, depth + 1)})"
    if choice == 1:
        op = rng.choice(["+", "-", "*", "|", "&", "and", "or"])
        return f"{_gen_expr(rng, depth + 1)} {op} {_gen_expr(rng, depth + 1)}"
    if choice == 2:
        op = rng.choice(["not ", "-", "+", "~"])
        return f"{op}{_gen_expr(rng, depth + 1)}"
    if choice == 3:
        op = rng.choice(["==", "!=", "<", "<=", ">", ">=", "is", "is not", "in", "not in"])
        return f"{_gen_expr(rng, depth + 1)} {op} {_gen_expr(rng, depth + 1)}"
    if choice == 4:
        return f"{_gen_expr(rng, depth + 1)} if {_gen_expr(rng, depth + 1)} else {_gen_expr(rng, depth + 1)}"
    if choice == 5:
        body = _gen_expr(rng, depth + 1)
        args = rng.choice(["", "a", "a, b", "a=1", "*a", "**k", "a, /, b=2, *, c=3"])
        return f"lambda {args}: {body}"
    if choice == 6:
        args = [
            rng.choice([
                _gen_expr(rng, depth + 1),
                f"*{_gen_expr(rng, depth + 1)}",
                f"**{_gen_expr(rng, depth + 1)}",
                f"k={_gen_expr(rng, depth + 1)}",
                "(i for i in y)",
            ])
            for _ in range(rng.randint(0, 3))
        ]
        # avoid duplicate kw/gen syntax explosion occasionally (still valid to test fail-closed!)
        return f"f({', '.join(args)})"
    if choice == 7:
        return f"[{_gen_expr(rng, depth + 1)}, *{_gen_expr(rng, depth + 1)}]"
    if choice == 8:
        return f"({_gen_expr(rng, depth + 1)},)"
    if choice == 9:
        return f"{{'k': {_gen_expr(rng, depth + 1)}, **{_gen_expr(rng, depth + 1)}}}"
    if choice == 10:
        return f"{{*{_gen_expr(rng, depth + 1)}, {_gen_expr(rng, depth + 1)}}}"
    if choice == 11:
        sl = rng.choice(["1", "1:2", ":2", "1:", "::2", "1:5:2", ":"])
        return f"{_gen_expr(rng, depth + 1)}[{sl}]"
    if choice == 12:
        return f"{_gen_expr(rng, depth + 1)}.attr"
    if choice == 13:
        return f"await {_gen_expr(rng, depth + 1)}"
    if choice == 14:
        tgt = rng.choice(["a", "a, b", "(a, b)"])
        async_kw = rng.choice(["", "async "])
        cond = rng.choice(["", f" if {_gen_expr(rng, depth + 1)}"])
        wrap = rng.choice([("[", "]"), ("{", "}"), ("(", ")")])
        elt = "(a, b)" if "b" in tgt else "a"
        return f"{wrap[0]}{elt} {async_kw}for {tgt} in y{cond}{wrap[1]}"
    if choice == 15:
        return f"{{a: b for a, b in y}}"
    if choice == 16:
        return f"(n := {_gen_expr(rng, depth + 1)})"
    if choice == 17:
        return f"f'{_gen_expr(rng, depth + 1)}'"
    if choice == 18:
        return _gen_fstring(rng, depth + 1)
    return f"{rng.choice(['1', '2'])}.real"


def _gen_fstring(rng: random.Random, depth: int = 0) -> str:
    if depth >= 3:
        return rng.choice(["f'x'", "f'{x}'", 'f"{x!r}"', "f'{{}}'"])
    q = rng.choice(["'", '"', "'''", '"""'])
    pref = rng.choice(["f", "F", "rf", "fr", "RF", "fR"])
    parts = []
    for _ in range(rng.randint(1, 3)):
        k = rng.randrange(12)
        if k == 0:
            parts.append(rng.choice(["hi", " ", "\\n", "{{", "}}", "\\{{", "# noqa: S506", "é", "✓"]))
        elif k == 1:
            parts.append(f"{{{rng.choice(['x', '1 + 2', '(a := 1)', '{1: 2}[1]'])}}}")
        elif k == 2:
            conv = rng.choice(["", "!s", "!r", "!a"])
            spec = rng.choice(["", ":>5", ":02d", f":{{{rng.choice(['w', 'x'])} }}", ":a:b", ":"])
            parts.append(f"{{{rng.choice(['x', 'y'])}{conv}{spec}}}")
        elif k == 3:
            eq = rng.choice(["=", " = ", "= ", " ="])
            conv = rng.choice(["", "!r", "!s"])
            spec = rng.choice(["", ":>4"])
            parts.append(f"{{{rng.choice(['x', '1+2'])}{eq}{conv}{spec}}}")
        elif k == 4:
            # Nested same-quote or different-quote (PEP 701!)
            iq = q if rng.random() < 0.5 else ("'" if '"' in q else '"')
            parts.append(f"{{f{iq}in {{x}}{iq}}}")
        elif k == 5:
            # Comment inside PEP 701 f-string expression
            parts.append("{x # cmt\n + 1}")
        elif k == 6:
            # Backslash inside f-string expression
            parts.append("{'\\n'}")
        elif k == 7:
            # Triple/dict/list inside f-string
            parts.append("{ {1, 2} }")
        elif k == 8:
            # Format spec with colon and nested braces
            parts.append("{x:{1: '>5'}[1]}")
        elif k == 9:
            parts.append("{x!x}")  # invalid conversion
        elif k == 10:
            parts.append("{}")  # invalid empty expr
        else:
            parts.append(f"{{f'{_gen_expr(rng, depth + 1)}'}}")
    return f"{pref}{q}{''.join(parts)}{q}"


def _gen_lexer_torture(rng: random.Random) -> str:
    mode = rng.randrange(12)
    eol = rng.choice(["\n", "\r\n", "\r"])
    bom = "\ufeff" if rng.random() < 0.25 else ""
    if mode == 0:
        # F-string torture + trailing comment / noqa
        f1 = _gen_fstring(rng, 0)
        cmt = rng.choice(["", "  # noqa: S506", "  ## noqa: S506", "  # note # noqa: S506", "  #\x1cnoqa: S506", "  # é✓"])
        return f"{bom}import yaml{eol}x = {f1}{cmt}{eol}yaml.load(x){cmt}{eol}"
    if mode == 1:
        # PEP 750 t-strings (MUST fail closed!)
        pref = rng.choice(["t", "T", "rt", "tr", "RT", "tR"])
        q = rng.choice(["'", '"', "'''", '"""'])
        body = rng.choice(["hi", "hi {x}", "{x!r:>5}", "{x=}", ""])
        return f"{bom}x = {pref}{q}{body}{q}{eol}"
    if mode == 2:
        # Mixed EOLs, comments, noqa, control chars, Unicode comments
        lines = ["import yaml"]
        for _ in range(rng.randint(1, 5)):
            ws = rng.choice([" ", "  ", "\t", " \x1c", "\x1d", "\x1e", "\x1f"])
            cmt = rng.choice([
                "# noqa: S506", "# noqa:S506", "# noqa: E501, S506", "## noqa: S506",
                "# note # noqa: S506", "# é noqa: S506", "# \\", "# plain",
            ])
            stmt = rng.choice(["yaml.load(x)", "x = '# noqa: S506'", "x = f'{y} # noqa: S506'", "pass"])
            lines.append(stmt + ws + cmt)
        sep = rng.choice(["\n", "\r\n", "\r"])
        # Mix EOLs inside a single file
        out = bom + lines[0]
        for ln in lines[1:]:
            out += rng.choice(["\n", "\r\n", "\r", sep]) + ln
        if rng.random() < 0.7:
            out += rng.choice(["\n", "\r\n", "\r"])
        return out
    if mode == 3:
        # Backslash continuations
        cont = rng.choice([
            "x = 1 \\\n  + 2\n",
            "x = 1 \\\r\n  + 2\r\n",
            "x = 1 \\\r  + 2\r",
            "x = 1 \\",
            "x = 1 \\ \n  + 2\n",
            "  \\\n  x = 1\n",
            "if True:\\\n  x = 1\n",
            "def f():\n  \\\n  return 1\n",
            "def f():\n    x = 1\n  \\\n    return x\n",
            "x = 1 \\\f\n+ 2\n",
            "x = (\n  1 \\\n  + 2\n)\n",
            "x = 'a\\\nb'\n",
            "x = r'a\\\nb'\n",
        ])
        return bom + cont
    if mode == 4:
        # Form-feeds & vertical tabs & indentation
        ws1 = rng.choice(["", " ", "  ", "\f", " \f", "\f ", "\t", "\f\t", "\v", "  \f  "])
        ws2 = rng.choice(["", " ", "    ", "\f", "\f    ", "  \f", "\t", " \t"])
        tail_expr = rng.choice(["1", "1\f+2", 'f"a"'])
        return f"{bom}{ws1}def f():{eol}{ws2}return 1{eol}{ws1}x = {tail_expr}{eol}"
    if mode == 5:
        # Eval-mode annotation strings in function signatures (with sys.exc_info()[1] bare raise to trigger eval-ann!)
        lead = rng.choice(["", " ", "  ", "\t", "\f", " \f", "\f ", "\n", " \n", "#c\n", "  #c\n", "\f#c\n", "\ufeff", "\\\n", " \\\n"])
        ann_body = rng.choice([
            "int", "int | None", "list[int]", "x + y", "1\n2", "t'a'", "f'{x}'",
            "int\n int", "int\n#c\n", "int\n# c", "int\n+ 1", "int\r+ 1", "int\n\f+ 1",
            "int\n#c\n+ 1", "int\n  + 1", "int\n  #c\n+ 1", "int\n  ", "int\n\f",
            "int\n\f ", "int\n \f", "int \\\n+ str", "int \\", "int #c\n  ",
            "u'a' f'{x}'", "f'{x}' u'a'", "(int\n+ 1)", "int; str",
        ])
        trail = rng.choice(["", " ", "  ", "\t", "\f", "\n", "\n  ", "\n  #c\n", "\n\f", "\n\f  ", "\n \f", "\r\n", "\r", "\n+ 1"])
        ann = (lead + ann_body + trail)
        # Use repr so escapes remain literal inside Python source string
        return f"{bom}import sys{eol}def f(x: {ann!r}):{eol}    if x is sys.exc_info()[1]:{eol}        raise{eol}"
    if mode == 6:
        # Multiple BOMs / mid-file BOM
        return rng.choice([
            "\ufeff\ufeffx = 1\n",
            "x = 1\n\ufeffy = 2\n",
            "x = '\ufeff'\nimport yaml\nyaml.load(x)\n",
            "\ufeff# noqa: S506\nimport yaml\nyaml.load(x)  # noqa: S506\n",
            "\ufeff",
            "\ufeff   \n",
            "\ufeff\"\"\"doc\r\nline2\"\"\"\r\nx = 1\r",
        ])
    if mode == 7:
        # Numbers & `.attr` & underscores & invalid numbers
        num = rng.choice([
            "0", "0_0", "00", "07", "08", "0x1_f", "0X_1", "0o7_7", "0b1_0", "1_2",
            "1__2", "1_", "1._5", "1_.5", "1e_5", "1e+_5", "1e", "1.0", ".5", "5.",
            "1e-5", "1e+308", "1e309", "0j", "1.0j", "1_0j", "1 .real", "1.real",
        ])
        return f"{bom}def f(a={num}):{eol}    return a{eol}"
    if mode == 8:
        # Strings, bytes, escapes, surrogates, NUL
        lit = rng.choice([
            "'\\x00'", "b'\\x00'", "'\\ud800'", "'\\u0041'", "'\\U0001f600'",
            "'\\N{SNOWMAN}'", "'\\101'", "'\\777'", "r'\\'", "r'\\\\'",
            "b'é'", "u'\\u00e9'", "U'\\u00e9'", "u'a' 'b'", "'a' u'b'", "U'a' 'b'",
            "u'a' f'{x}'", "f'{x}' u'a'", "ur'a'", "br'a\\n'", "rb'a\\n'", "'''a\r\nb'''",
            '"""a\rb"""', "'\\x1f'", "'\\x7f'", "'\\a\\b\\f\\n\\r\\t\\v'",
            "'\x00'", "'a' 'b'", "'a'\n'b'", "(\n  'a' # c\n  'b'\n)",
        ])
        return f"{bom}def f(x={lit}):{eol}    'doc\\x1f'{eol}    return x{eol}"
    if mode == 9:
        # Unparse precedence & decorator / class / comprehension / lambda torture
        e1 = _gen_expr(rng, 0)
        e2 = _gen_expr(rng, 0)
        doc_lit = rng.choice(['"""a\r\n    b"""', '"\\x1fhi"', '"  indented\\n    line"'])
        doc = rng.choice(["", f"    {doc_lit}{eol}"])
        return f"{bom}@dec({e1}){eol}def fn(a={e1}, /, b={e2}, *args, c={e2}, **kw) -> {e1}:{eol}{doc}    return {e2}{eol}"
    if mode == 10:
        # Duplicate elif `ast.dump` torture
        e1 = _gen_expr(rng, 1)
        e2 = _gen_expr(rng, 1)
        return (
            f"{bom}def g(x, y, a, b, f):{eol}"
            f"    if {e1}:{eol}"
            f"        return 1{eol}"
            f"    elif {e2}:{eol}"
            f"        return 2{eol}"
            f"    elif {e1}:{eol}"
            f"        return 3{eol}"
            f"    return 0{eol}"
        )
    # mode 11: Nested comments/whitespace/empty/semicolons/async/match
    return rng.choice([
        f"{bom}def f(): return 1; return 2{eol}",
        f"{bom}a = 1; b = 2; c = 3{eol}",
        f"{bom}# only comment{eol}",
        f"{bom}   # only indented comment{eol}",
        f"{bom}async def f():{eol}    async with (a() as x, b() as y):{eol}        return await g(x, y){eol}",
        f"{bom}def f(x):{eol}    match x:{eol}        case [a, *b] if a:{eol}            return b{eol}        case {{'k': v}}:{eol}            return v{eol}",
        f"{bom}def f():{eol}    try:{eol}        pass{eol}    except* ValueError as e:{eol}        pass{eol}",
        f"{bom}type Alias[T: int] = list[T] | None{eol}",
        f"{bom}type Alias2[T: int = int] = list[T]{eol}",
    ])


def _gen_structured_unparse(rng: random.Random) -> str:
    # Higher probability of syntactically valid Python to hammer unparse & dump deeply
    e1 = _gen_expr(rng, 1)
    e2 = _gen_expr(rng, 1)
    kw = rng.choice(["def", "async def"])
    if rng.random() < 0.5:
        return f"@m({e1})\n{kw} fn(a={e1}, b={e2}):\n    return {e2}\n"
    return f"class C(B, k={e1}):\n    def m(self, x={e2}):\n        return {e1}\n"


def _check_one(lib: Any, hf: int, src: str, idx: int, stats: dict[str, int], mismatches: list[str]) -> None:
    stats["total"] += 1
    try:
        ast.parse(src, filename="fuzz.py")
        py_valid = True
    except (SyntaxError, ValueError, RecursionError):
        py_valid = False

    # 1) Module parse check (defects flags & skeleton flags)
    # Both scan_python_defects and direct extract_python_skeleton pass `src` to ast.parse (without stripping \ufeff);
    # extract_skeleton strips leading \ufeff before delegating to extract_python_skeleton.
    py_skl_valid = py_valid

    for label, pflag, valid_flag in (
        ("def", _native_loader.PARSE_FLAG_DEFECTS, py_valid),
        ("skl", _native_loader.PARSE_FLAG_SKELETON, py_skl_valid),
    ):
        st, code_nc, noqa = _parse_raw_status(lib, src, pflag | hf, "fuzz.py")
        if st == -1:
            stats["unicode_enc_skip"] += 1
            continue
        if st == 0:
            stats[f"{label}_ok"] += 1
            if not valid_flag:
                mismatches.append(f"[#{idx} {label} FALSE-ACCEPT] CPython rejected, Stage 4 returned OK!\nsrc={src!r}")
                return
            if label == "def":
                py_nc = strip_py_comments(src)
                if code_nc is not None and code_nc != py_nc:
                    mismatches.append(
                        f"[#{idx} code_no_comments MISMATCH]\nsrc={src!r}\nnat={code_nc!r}\npy ={py_nc!r}"
                    )
                    return
                py_noqa = sorted(_comment_noqa_s506_lines(src))
                if noqa != py_noqa:
                    mismatches.append(
                        f"[#{idx} noqa_s506 MISMATCH]\nsrc={src!r}\nnat={noqa!r}\npy ={py_noqa!r}"
                    )
                    return
        else:
            stats[f"{label}_fb"] += 1
            if not valid_flag:
                stats[f"{label}_inv_rejected"] += 1

    # 2) Full end-to-end defects parity (whenever defects accepted natively)
    if py_valid:
        st_d, _, _ = _parse_raw_status(lib, src, _native_loader.PARSE_FLAG_DEFECTS | hf, "fuzz.py")
        if st_d == 0:
            os.environ.pop("PRISM_DISABLE_NATIVE", None)
            nat_d = scan_python_defects({"fuzz.py": src}, max_findings=50)
            os.environ["PRISM_DISABLE_NATIVE"] = "1"
            py_d = scan_python_defects({"fuzz.py": src}, max_findings=50)
            os.environ.pop("PRISM_DISABLE_NATIVE", None)
            if nat_d != py_d:
                mismatches.append(f"[#{idx} defects MISMATCH]\nsrc={src!r}\nnat={nat_d!r}\npy ={py_d!r}")
                return

    # 3) Full end-to-end skeleton parity (whenever skeleton accepted natively)
    if py_skl_valid:
        st_s, _, _ = _parse_raw_status(lib, src, _native_loader.PARSE_FLAG_SKELETON | hf, "fuzz.py")
        if st_s == 0:
            os.environ.pop("PRISM_DISABLE_NATIVE", None)
            nat_s = extract_python_skeleton(src, "fuzz.py")
            os.environ["PRISM_DISABLE_NATIVE"] = "1"
            py_s = extract_python_skeleton(src, "fuzz.py")
            os.environ.pop("PRISM_DISABLE_NATIVE", None)
            if nat_s != py_s:
                mismatches.append(f"[#{idx} skeleton MISMATCH]\nsrc={src!r}\nnat={nat_s!r}\npy ={py_s!r}")
                return
            if src.startswith("\ufeff"):
                nat_es = extract_skeleton(src, "fuzz.py")
                os.environ["PRISM_DISABLE_NATIVE"] = "1"
                py_es = extract_skeleton(src, "fuzz.py")
                os.environ.pop("PRISM_DISABLE_NATIVE", None)
                if nat_es != py_es:
                    mismatches.append(f"[#{idx} extract_skeleton BOM MISMATCH]\nsrc={src!r}\nnat={nat_es!r}\npy ={py_es!r}")
                    return


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--iters", type=int, default=4000)
    ap.add_argument("--seed", type=int, default=20261219)
    ap.add_argument("--max-failures", type=int, default=20)
    args = ap.parse_args()

    lib = _native_loader.get_stage4_lib()
    if lib is None:
        print("ERROR: Stage 4 native lib not available", file=sys.stderr)
        return 2
    hf = _native_loader.host_py_parse_flags()
    rng = random.Random(args.seed)
    stats = {
        "total": 0, "unicode_enc_skip": 0,
        "def_ok": 0, "def_fb": 0, "def_inv_rejected": 0,
        "skl_ok": 0, "skl_fb": 0, "skl_inv_rejected": 0,
    }
    mismatches: list[str] = []
    for i in range(args.iters):
        src = _gen_lexer_torture(rng) if i % 2 == 0 else _gen_structured_unparse(rng)
        _check_one(lib, hf, src, i, stats, mismatches)
        if len(mismatches) >= args.max_failures:
            break

    # 4) Differential fuzz prism_extract_py_imports_raw_batch vs _extract_py_imports_ast
    imp_stmts = [
        "import os", "import os as o", "import a.b.c", "import os, sys as s",
        "from . import a", "from . import a as b, c", "from . import *", "from .. import a",
        "from ..sub import a, b as c", "from ...deep.x import y", "from pkg import *",
        "from pkg.sub import a, b", "from __future__ import annotations", "import a; import b",
        "from . import (\n  a,\n  b as c,\n)",
    ]
    imp_rels = [
        "mod.py", "__init__.py", "pkg/__init__.py", "pkg/mod.py",
        "pkg/sub/deep/mod.py", "pkg/a.b.py", "pkg/a.b.", "pkg/.hidden.py", "pkg/.py", "foo.",
    ]

    def _gen_imp_block(d: int = 0) -> list[str]:
        ind = "    " * d
        lines: list[str] = []
        for _ in range(rng.randint(1, 3)):
            if d < 2 and rng.random() < 0.55:
                kind = rng.choice(["if", "for", "while", "def", "async_def", "class", "with", "try", "match"] + (["try_star"] if sys.version_info >= (3, 11) else []))
                if kind == "if":
                    lines.extend([f"{ind}if cond:", *_gen_imp_block(d + 1)])
                    if rng.random() < 0.5:
                        lines.extend([f"{ind}else:", *_gen_imp_block(d + 1)])
                elif kind in ("for", "while"):
                    hdr = "for x in xs:" if kind == "for" else "while cond:"
                    lines.extend([f"{ind}{hdr}", *_gen_imp_block(d + 1)])
                    if rng.random() < 0.4:
                        lines.extend([f"{ind}else:", *_gen_imp_block(d + 1)])
                elif kind in ("def", "async_def", "class"):
                    hdr = f"{'async ' if kind == 'async_def' else ''}def fn{rng.randint(0,9)}():" if kind != "class" else f"class C{rng.randint(0,9)}:"
                    lines.extend([f"{ind}{hdr}", *_gen_imp_block(d + 1)])
                elif kind == "with":
                    lines.extend([f"{ind}with ctx():", *_gen_imp_block(d + 1)])
                elif kind in ("try", "try_star"):
                    kw = "except*" if kind == "try_star" else "except"
                    lines.extend([f"{ind}try:", *_gen_imp_block(d + 1), f"{ind}{kw} ValueError:", *_gen_imp_block(d + 1)])
                    if rng.random() < 0.5:
                        lines.extend([f"{ind}{kw} TypeError:", *_gen_imp_block(d + 1)])
                    if kind == "try" and rng.random() < 0.5:
                        lines.extend([f"{ind}else:", *_gen_imp_block(d + 1)])
                    if rng.random() < 0.5:
                        lines.extend([f"{ind}finally:", *_gen_imp_block(d + 1)])
                elif kind == "match":
                    lines.extend([f"{ind}match x:", f"{ind}    case 1:", *_gen_imp_block(d + 2), f"{ind}    case _:", *_gen_imp_block(d + 2)])
            else:
                st = rng.choice(imp_stmts)
                lines.extend(ind + sl for sl in st.splitlines())
        return lines or [f"{ind}pass"]

    imp_items = [(f"d{j}/{rng.choice(imp_rels)}", "\n".join(_gen_imp_block(0)) + "\n") for j in range(max(100, args.iters // 10))]
    imp_nat = _extract_py_imports_batch_stage4_native(imp_items) or {}
    imp_ok = 0
    for rel, isrc in imp_items:
        py_imp = _extract_py_imports_ast(isrc, rel)
        if rel not in imp_nat:
            mismatches.append(f"[imports unexpected fallback] {rel}\nsrc={isrc!r}")
            break
        imp_ok += 1
        if imp_nat[rel] != py_imp:
            mismatches.append(f"[imports MISMATCH] {rel}\nnat={imp_nat[rel]!r}\npy ={py_imp!r}\nsrc={isrc!r}")
            break

    print(
        f"Python {sys.version.split()[0]} seed={args.seed} "
        f"total={stats['total']} def_ok={stats['def_ok']} def_fb={stats['def_fb']} def_inv_rej={stats['def_inv_rejected']} "
        f"skl_ok={stats['skl_ok']} skl_fb={stats['skl_fb']} skl_inv_rej={stats['skl_inv_rejected']} "
        f"imp_ok={imp_ok}/{len(imp_items)} mismatches={len(mismatches)}"
    )
    for m in mismatches:
        print("--- MISMATCH ---")
        print(m)
    return 1 if mismatches else 0


if __name__ == "__main__":
    raise SystemExit(main())
