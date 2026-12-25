"""Stage 8d differential fuzzer & parity verifier: native ON vs PRISM_DISABLE_NATIVE=1.

Verifies 0 diffs across:
  1. Randomized low-level regex parity (JS/TS, C/C++, Rust, Swift, _SYM_WORD_RX) + Go C-ABI imports
  2. Synthetic polyglot repos (Python valid/broken/Py2/cookiecutter/BOM/CRLF/bare-CR/>260KB/bad-UTF8,
     JS/TS runtime vs type-only & inline type specifiers, Swift vis/types/comments, Rust mod/use,
     C/C++ #include & symlinked dirs, Go cross-file symbol graph) via build_code_graph,
     build_code_graph_from_sources, audit_triad_repo_spectral, scan_open_triads, and run_repo_xray
  3. All 6 real corpora (prism-30f, prism-full, pip-200f, pip-700f, fmt-5f, fmt-full)
"""
from __future__ import annotations

import math
import os
from pathlib import Path
import random
import sys
import tempfile
from typing import Any

from prism import _native_loader
from prism.autocomplete import scan_open_triads
from prism.cli import _collect_xray_sources, _init_xray_fused, run_repo_xray
from prism.eidophone import (
    _CPP_INCLUDE_RX,
    _RUST_MOD_RX,
    _RUST_USE_RX,
    _SWIFT_IDENT_RX,
    _SWIFT_LINE_COMMENT_RX,
    _SYM_WORD_RX,
    _extract_graph_imports_batch_stage8d,
    _extract_js_imports_split,
    _extract_swift_declared_types,
    _strip_js_type_only_imports,
    _tridiag_ql_eigh,
    build_code_graph,
    build_code_graph_from_sources,
)
from prism.llm_anatomy import audit_triad_repo_spectral, extract_llm_skeleton

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRATCH_OSS = Path(os.environ["PRISM_OSS_CORPUS"]) if os.environ.get("PRISM_OSS_CORPUS") else (REPO_ROOT / ".local_oss_corpus")


def _check(cond: bool, msg: str = "assertion failed") -> None:
    if not cond:
        raise AssertionError(msg)


def _assert_graph_eq(label: str, g_nat: Any, g_py: Any) -> None:
    fields = (
        "nodes",
        "test_nodes",
        "directed_edges",
        "undirected_adj",
        "test_to_src",
        "components",
        "isolated_indices",
    )
    for f in fields:
        a = getattr(g_nat, f)
        b = getattr(g_py, f)
        if a != b:
            raise AssertionError(f"[{label}] CodeGraph.{f} mismatch:\n  nat={a!r}\n  py ={b!r}")


def _assert_dict_eq(label: str, a: Any, b: Any, path: str = "") -> None:
    if type(a) is not type(b):
        raise AssertionError(f"[{label}] type mismatch at {path}: {type(a)} vs {type(b)} ({a!r} vs {b!r})")
    if isinstance(a, dict):
        if set(a.keys()) != set(b.keys()):
            raise AssertionError(f"[{label}] keys mismatch at {path}: {set(a.keys()) ^ set(b.keys())}")
        for k in sorted(a.keys()):
            if k == "elapsed_ms":
                continue
            _assert_dict_eq(label, a[k], b[k], f"{path}.{k}")
    elif isinstance(a, (list, tuple)):
        if len(a) != len(b):
            raise AssertionError(f"[{label}] len mismatch at {path}: {len(a)} vs {len(b)}")
        for i, (x, y) in enumerate(zip(a, b)):
            _assert_dict_eq(label, x, y, f"{path}[{i}]")
    elif a != b:
        raise AssertionError(f"[{label}] value mismatch at {path}: nat={a!r} vs py={b!r}")


def _fuzz_random_extractors() -> None:
    rng = random.Random(20260804)
    os.environ.pop("PRISM_DISABLE_NATIVE", None)

    # 1. JS/TS randomized differential fuzz (600 cases)
    js_frags = [
        "import a from './a'",
        "import './side'",
        "export { x } from './b'",
        "import type { FooBar, BazQux } from './types'",
        "export type * from './reexp'",
        "import { type AlphaSym, type BetaSym } from './inline'",
        "import { type GammaSym, DeltaSym } from './mixed'",
        "import {} from './empty'",
        "import { , } from './comma'",
        "import type from './kwtype'",
        "import   from './spaces'",
        "import  from './two_spaces'",
        "import a from 'bare_pkg'",
        "import type{ BracedType } from './brace'",
        "import type* as StarType from './star'",
        "require('./req1')",
        "foo_require ( \"./req2\" )",
        "import x = require('./ts_req')",
        "import a from './unterminated",
        "import a from '.'",
        "import u from '@/utils'",
        "import t from '~/theme'",
        "import bad1 from '@/'",
        "import bad2 from '~/'",
        "import { type 合計 } from '.'",
        "import { type \u0870x } from './u14'",
        "import { type étude } from './latin'",
        "import a\nimport b from './multi'",
        "import type\u00a0NbspType from './nbsp'",
        "const KeepSym = FooBar + BetaSym + RuntimeCall;",
        ";",
        "\n",
        " ",
        "\t",
        "// comment café 🚀\n",
        "ExtraWord",
    ]
    js_cases = ["".join(rng.choices(js_frags, k=rng.randint(1, 10))) for _ in range(600)]
    js_in = [
        (f"f{i}.tsx", txt, _native_loader.GRAPH_LANG_JS, _native_loader.GRAPH_F_JS_SPLIT | _native_loader.GRAPH_F_SYM_WORDS)
        for i, txt in enumerate(js_cases)
    ]
    got_js = _extract_graph_imports_batch_stage8d(js_in)
    _check(got_js is not None, "got_js is None")
    ascii_js = sum(1 for t in js_cases if t.isascii())
    _check(len(got_js) == ascii_js, f"JS ASCII native coverage mismatch: {len(got_js)} vs {ascii_js}")
    js_native_n = len(got_js)
    for i, txt in enumerate(js_cases):
        key = f"f{i}.tsx"
        if not txt.isascii():
            _check(key not in got_js, f"non-ASCII JS with SYM_WORDS must fail closed: {txt!r}")
            continue
        b = got_js[key]
        rt_py, tp_py, tsym_py = _extract_js_imports_split(txt)
        rt_nat = b.get(_native_loader.GRAPH_TOK_JS_RUNTIME_SPEC, [])
        tp_nat = b.get(_native_loader.GRAPH_TOK_JS_TYPE_SPEC, [])
        tsym_nat = set(b.get(_native_loader.GRAPH_TOK_JS_TYPE_SYM, []))
        sym_nat = set(b.get(_native_loader.GRAPH_TOK_SYM_WORD, []))
        sym_py = set(_SYM_WORD_RX.findall(_strip_js_type_only_imports(txt))) - tsym_py
        _check(rt_nat == rt_py, f"JS rt diff on {txt!r}: {rt_nat} vs {rt_py}")
        _check(tp_nat == tp_py, f"JS tp diff on {txt!r}: {tp_nat} vs {tp_py}")
        _check(tsym_nat == tsym_py, f"JS tsym diff on {txt!r}: {tsym_nat} vs {tsym_py}")
        _check(sym_nat == sym_py, f"JS sym diff on {txt!r}: {sym_nat} vs {sym_py}")

    # 1b. JS/TS runtime-only (no SYM_WORDS) across all 600 cases including Unicode inline `type 合計`/`\u0870`/`café`
    uni_flags = _native_loader.host_poly_unicode_flags()
    js_rt_in = [(f"r{i}.mts", txt, _native_loader.GRAPH_LANG_AUTO, 0) for i, txt in enumerate(js_cases)]
    got_js_rt = _extract_graph_imports_batch_stage8d(js_rt_in)
    _check(got_js_rt is not None, "got_js_rt is None")
    if uni_flags == 0:
        _check(len(got_js_rt) == len(js_cases), f"JS runtime-only coverage mismatch: {len(got_js_rt)} vs {len(js_cases)}")
    else:
        # On Python < 3.15 (LEGACY_UNICODE), files without inline >=U+0870 `type` specs must still stay native.
        safe_cnt = sum(1 for t in js_cases if "合計" not in t and "\u0870" not in t)
        _check(len(got_js_rt) >= safe_cnt, f"JS runtime-only legacy coverage too low: {len(got_js_rt)} < {safe_cnt}")
    for i, txt in enumerate(js_cases):
        key = f"r{i}.mts"
        if key not in got_js_rt:
            _check(uni_flags != 0, f"Unexpected JS runtime-only fallback on Unicode 17.0 host: {txt!r}")
            continue
        rt_py, _, _ = _extract_js_imports_split(txt)
        rt_nat = got_js_rt[key].get(_native_loader.GRAPH_TOK_JS_RUNTIME_SPEC, [])
        _check(rt_nat == rt_py, f"JS runtime-only diff on {txt!r}: {rt_nat} vs {rt_py}")

    # 2. C/C++ randomized differential fuzz (400 cases, quoted + angle + \r/\r\n + [ \t]* only)
    cpp_frags = [
        '#include "a.h"\n',
        '  \t # \u00a0 include   "sub/b.hpp"\n',
        '#include <vector>\n',
        '#\tinclude\t<sys/types.hh>\r\n',
        '  # include "win.inl"\r',
        '\x0b#include "vtab.h"\n',
        '#include <>\n',
        '#include <unclosed\n',
        '#\ninclude\n"multi.h"\n',
        '#\n#include "after_hash.h"\n',
        '#include ""\n',
        '#include "unclosed\n',
        '#define X 1\n',
        '// comment résumé\n',
        '\n\n',
        'int x = 1; #include "not_col0.h"\n',
    ]
    cpp_cases = ["".join(rng.choices(cpp_frags, k=rng.randint(1, 10))) for _ in range(400)]
    cpp_in = [(f"c{i}.hxx", txt, _native_loader.GRAPH_LANG_AUTO, 0) for i, txt in enumerate(cpp_cases)]
    got_cpp = _extract_graph_imports_batch_stage8d(cpp_in)
    _check(got_cpp is not None, "got_cpp is None")
    for i, txt in enumerate(cpp_cases):
        key = f"c{i}.hxx"
        _check(key in got_cpp, f"{key} missing in got_cpp")
        norm_txt = txt.replace("\r", "\n") if "\r" in txt else txt
        nat_q = got_cpp[key].get(_native_loader.GRAPH_TOK_CPP_INCLUDE, [])
        nat_a = got_cpp[key].get(_native_loader.GRAPH_TOK_CPP_ANGLE_INCLUDE, [])
        py_q = [m.group(1) for m in _CPP_INCLUDE_RX.finditer(norm_txt) if m.group(1) is not None]
        py_a = [m.group(2) for m in _CPP_INCLUDE_RX.finditer(norm_txt) if m.group(2) is not None]
        _check(nat_q == py_q, f"C++ quoted diff on {txt!r}: {nat_q} vs {py_q}")
        _check(nat_a == py_a, f"C++ angle diff on {txt!r}: {nat_a} vs {py_a}")

    # 3. Rust randomized differential fuzz (400 cases)
    rs_frags = [
        "mod foo;\n",
        "  pub   mod   bar ;\n",
        "pub\nmod baz;\n",
        "pub\nstruct X;\nmod qux;\n",
        "mod a; mod b;\n",
        "use crate::alpha::beta;\n",
        "use super::gamma;\n",
        "use crate::::empty;\n",
        "use use crate::dup;\n",
        "my_use crate::nope;\n",
        "  use\t\nsuper::ws_ok;\n",
        "// comment\n",
    ]
    rs_cases = ["".join(rng.choices(rs_frags, k=rng.randint(1, 10))) for _ in range(400)]
    rs_in = [(f"r{i}.rs", txt, _native_loader.GRAPH_LANG_RUST, 0) for i, txt in enumerate(rs_cases)]
    got_rs = _extract_graph_imports_batch_stage8d(rs_in)
    _check(got_rs is not None, "got_rs is None")
    for i, txt in enumerate(rs_cases):
        key = f"r{i}.rs"
        _check(key in got_rs, f"{key} missing in got_rs")
        nat_m = got_rs[key].get(_native_loader.GRAPH_TOK_RUST_MOD, [])
        nat_u = got_rs[key].get(_native_loader.GRAPH_TOK_RUST_USE_TOP, [])
        py_m = [m.group(1) for m in _RUST_MOD_RX.finditer(txt)]
        py_u = [m.group(1).split("::", 1)[0] for m in _RUST_USE_RX.finditer(txt)]
        _check(nat_m == py_m, f"Rust mod diff on {txt!r}: {nat_m} vs {py_m}")
        _check(nat_u == py_u, f"Rust use diff on {txt!r}: {nat_u} vs {py_u}")

    # 4. Swift randomized differential fuzz (400 cases)
    sw_frags = [
        "@MainActor\npublic final class MyViewModel {}\n",
        "private struct HiddenOne {}\n",
        "fileprivate enum HiddenTwo {}\n",
        "open actor NetEngine {}\n",
        "internal protocol DataStore {}\n",
        "struct View {}\n",
        "  public struct IndentedNotCol0 {}\n",
        "@Attr(a, b)\n@Attr2\nnonisolated required class DeepType {}\n",
        "@Bad(\npublic struct AfterUnclosed {}\n",
        "public\nfinal\nprivate struct PrivAfterPub {}\n",
        "public\nstruct\nAfterKwType {}\n",
        "let x = MyViewModel() // CommentedOutType\n",
        "let y = fooBar + A1 + " + ("A" * 65) + " + NetEngine\n",
        "typealias AliasType = NetEngine\n",
    ]
    sw_cases = ["".join(rng.choices(sw_frags, k=rng.randint(1, 10))) for _ in range(400)]
    sw_in = [
        (f"s{i}.swift", txt, _native_loader.GRAPH_LANG_SWIFT, _native_loader.GRAPH_F_SWIFT_DECLS | _native_loader.GRAPH_F_SWIFT_REFS)
        for i, txt in enumerate(sw_cases)
    ]
    got_sw = _extract_graph_imports_batch_stage8d(sw_in)
    _check(got_sw is not None, "got_sw is None")
    for i, txt in enumerate(sw_cases):
        key = f"s{i}.swift"
        _check(key in got_sw, f"{key} missing in got_sw")
        nat_d = set(got_sw[key].get(_native_loader.GRAPH_TOK_SWIFT_DECL, []))
        nat_r = set(got_sw[key].get(_native_loader.GRAPH_TOK_SWIFT_REF, []))
        py_d = _extract_swift_declared_types(txt, "s")
        py_r = set(_SWIFT_IDENT_RX.findall(_SWIFT_LINE_COMMENT_RX.sub("", txt)))
        _check(nat_d == py_d, f"Swift decl diff on {txt!r}: {nat_d} vs {py_d}")
        _check(nat_r == py_r, f"Swift ref diff on {txt!r}: {nat_r} vs {py_r}")

    # 5. Go imports C-ABI sanity check (including Unicode `package πimport`, alias `import π "math"`,
    #    escaped newline in malformed string, `/* ) */` & raw `` `)` `` in group error recovery, Unicode digit alias)
    go_txt = (
        '\ufeffpackage πimport\n'
        '// import "fake/line"\n'
        '/* import "fake/block" */\n'
        'import "bad\\\n'
        'import "fmt"\n'
        'import π "math"\n'
        'import alias "net/http"\n'
        'import (\n'
        '    123 /* ) */\n'
        '    456 `)`\n'
        '    ٠ "bad/uni_digit"\n'
        '    Ⅷ "bad/uni_nl"\n'
        '    "os"\n'
        '    . "pkg/dot"\n'
        '    _ `raw/pkg`\n'
        ')\n'
        'func main() { _ = "import \\"nope\\""; _ = π.Pi }\n'
    )
    got_go = _extract_graph_imports_batch_stage8d([
        ("main.go", go_txt, _native_loader.GRAPH_LANG_GO, 0),
        (".ts", "import a from './dotfile';\n", _native_loader.GRAPH_LANG_AUTO, 0),
        ("dir/.cpp", '#include "dotfile.h"\n', _native_loader.GRAPH_LANG_AUTO, 0),
    ])
    _check(
        got_go is not None and got_go["main.go"][_native_loader.GRAPH_TOK_GO_IMPORT] == [
            "fmt", "math", "net/http", "os", "pkg/dot", "raw/pkg"
        ],
        f"Go imports mismatch: {got_go}",
    )
    _check(got_go.get(".ts") == {} and got_go.get("dir/.cpp") == {}, f"Dotfile AUTO misclassified: {got_go}")
    # 6. Explicit Unicode boundary checks: leading/trailing non-ASCII fallback (JS/Rust/Swift)
    #    + multibyte `\s` (`\u2003`, `\u3000`) native acceptance + malformed UTF-8 native rejection
    edge_fb = _extract_graph_imports_batch_stage8d([
        ("fb_js_lead.tsx", "const x = 🚀ExtraWord;\n", _native_loader.GRAPH_LANG_JS, _native_loader.GRAPH_F_SYM_WORDS),
        ("fb_js_trail.tsx", "const x = KeepWordé;\n", _native_loader.GRAPH_LANG_JS, _native_loader.GRAPH_F_SYM_WORDS),
        ("fb_rs_lead.rs", "éuse crate::engine;\n", _native_loader.GRAPH_LANG_RUST, 0),
        ("fb_sw_decl.swift", "public struct FooBaré {}\n", _native_loader.GRAPH_LANG_SWIFT, _native_loader.GRAPH_F_SWIFT_DECLS),
        ("fb_sw_ref.swift", "let x = FooBaré()\n", _native_loader.GRAPH_LANG_SWIFT, _native_loader.GRAPH_F_SWIFT_REFS),
        ("ok_ws.rs", "\u2003use\u3000crate::engine;\n", _native_loader.GRAPH_LANG_RUST, 0),
        ("ok_ws.swift", "public struct FooBar\u3000{}\nlet y = \u2003FooBar\u3000()\n", _native_loader.GRAPH_LANG_SWIFT, _native_loader.GRAPH_F_SWIFT_DECLS | _native_loader.GRAPH_F_SWIFT_REFS),
        ("fb_ws_sym.tsx", "const x = \u2003KeepWord\u3000;\n", _native_loader.GRAPH_LANG_JS, _native_loader.GRAPH_F_SYM_WORDS),
        ("fb_cjk_sym.py", "def f(): return 合計()\n", _native_loader.GRAPH_LANG_GENERIC, _native_loader.GRAPH_F_SYM_WORDS),
        ("bad_utf8.ts", b"import a from './ok';\n\xff\xfe", _native_loader.GRAPH_LANG_JS, _native_loader.GRAPH_F_JS_SPLIT),
    ])
    _check(edge_fb is not None, "edge_fb native call returned None")
    for fb_k in ("fb_js_lead.tsx", "fb_js_trail.tsx", "fb_rs_lead.rs", "fb_sw_decl.swift", "fb_sw_ref.swift", "fb_ws_sym.tsx", "fb_cjk_sym.py", "bad_utf8.ts"):
        _check(fb_k not in edge_fb, f"expected fail-closed fallback for {fb_k}, got {edge_fb.get(fb_k)}")
    _check(edge_fb.get("ok_ws.rs", {}).get(_native_loader.GRAPH_TOK_RUST_USE_TOP) == ["engine"], f"ok_ws.rs mismatch: {edge_fb.get('ok_ws.rs')}")
    _check(edge_fb.get("ok_ws.swift", {}).get(_native_loader.GRAPH_TOK_SWIFT_DECL) == ["FooBar"], f"ok_ws.swift decl mismatch: {edge_fb.get('ok_ws.swift')}")
    _check(edge_fb.get("ok_ws.swift", {}).get(_native_loader.GRAPH_TOK_SWIFT_REF) == ["FooBar"], f"ok_ws.swift ref mismatch: {edge_fb.get('ok_ws.swift')}")
    print(f"[fuzz_extractors] PASS: 2,400 randomized cases (JS ASCII={js_native_n}/600 + JS rt 600/600, C++/Rust/Swift 1200/1200) + Go/Unicode/UTF-8 guards, 0 diffs")


def _build_synthetic_polyglot_repo(root: Path) -> None:
    # Python: valid, broken, Py2, cookiecutter, BOM, CRLF, bare CR, >260KB valid, >260KB broken, nested f-spec, star comp
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "__init__.py").write_text("from .core import run_engine\n", encoding="utf-8")
    (root / "pkg" / "core.py").write_text(
        "import os\nfrom . import utils\n"
        "def run_engine(x, w, items):\n"
        "    s = f'{x:{w}d}'\n"
        "    ys = [a for a, *rest in items]\n"
        "    return utils.helper(s, ys)\n",
        encoding="utf-8",
    )
    (root / "pkg" / "utils.py").write_bytes(b"import sys\r\ndef helper(a, b):\r\n    return (a, b)\r\n")
    (root / "pkg" / "bare_cr.py").write_bytes(b"from . import core\rx = 1\r")
    (root / "pkg" / "bom_file.py").write_bytes("\ufefffrom . import core\nx = 2\n".encode("utf-8"))
    (root / "pkg" / "broken_py.py").write_text("import pkg.core\ndef broken(:\n    pass\n", encoding="utf-8")
    (root / "pkg" / "py2_legacy.py").write_text("import pkg.core\nprint 'hello py2'\n", encoding="utf-8")
    (root / "pkg" / "cookiecutter_tpl.py").write_text("import pkg.core\nNAME = '{{ cookiecutter.pkg }}'\n{{% if x %}}\n", encoding="utf-8")
    (root / "pkg" / "bad_utf8.py").write_bytes(b"from . import core\n# \xff\xfe bad bytes\nx = 1\n")
    # Invalid Python cases (separate fixtures so none masks another) that must fail closed identically to ast.parse:
    (root / "pkg" / "bigint_py.py").write_text("import pkg.core\nN = " + ("9" * 4500) + "\n", encoding="utf-8")
    (root / "pkg" / "bad_match_py.py").write_text("import pkg.core\nmatch x:\n    case a as _:\n        pass\n", encoding="utf-8")
    (root / "pkg" / "bad_ret_walrus_py.py").write_text("import pkg.core\ndef f() -> a := b: pass\n", encoding="utf-8")
    (root / "pkg" / "bad_dict_walrus_py.py").write_text("import pkg.core\nd = {a := 1: 2}\n", encoding="utf-8")
    (root / "pkg" / "bad_paren_walrus_py.py").write_text("import pkg.core\nd = {(x) := 1: 2}\n", encoding="utf-8")
    (root / "pkg" / "bad_slice_walrus_py.py").write_text("import pkg.core\ny = xs[(x) := 1:]\n", encoding="utf-8")
    big_pad = "# " + ("a" * 98) + "\n"
    (root / "pkg" / "big_valid.py").write_text("from . import core\n" + (big_pad * 2700) + "X = 1\n", encoding="utf-8")
    (root / "pkg" / "big_broken.py").write_text("from . import core\n" + (big_pad * 2700) + "def oops(:\n", encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "test_core.py").write_text("from pkg.core import run_engine\nfrom pkg.utils import helper\n", encoding="utf-8")

    # JS/TS
    (root / "web").mkdir()
    (root / "web" / "types.ts").write_text("export interface WidgetSpec { id: string; }\n", encoding="utf-8")
    (root / "web" / "runtime.ts").write_text("export function makeWidget() { return 1; }\n", encoding="utf-8")
    (root / "web" / "app.tsx").write_text(
        "import type { WidgetSpec } from './types';\n"
        "import { type UnusedT, makeWidget } from './runtime';\n"
        "const cfg = require('./runtime');\n"
        "export const out = makeWidget();\n",
        encoding="utf-8",
    )
    (root / "web" / "app.test.tsx").write_text("import { out } from './app';\n", encoding="utf-8")

    # C/C++
    (root / "cpp").mkdir()
    (root / "cpp" / "base.hpp").write_text("#pragma once\ninline int base_val() { return 1; }\n", encoding="utf-8")
    (root / "cpp" / "engine.cpp").write_text('#include "base.hpp"\n#include <vector>\nint run() { return base_val(); }\n', encoding="utf-8")

    # Rust
    (root / "rs").mkdir()
    (root / "rs" / "net.rs").write_text("pub fn connect() -> i32 { 1 }\n", encoding="utf-8")
    (root / "rs" / "lib.rs").write_text("pub mod net;\nuse crate::net::connect;\n", encoding="utf-8")

    # Swift
    (root / "ios").mkdir()
    (root / "ios" / "Store.swift").write_text(
        "@MainActor\npublic final class WidgetStore {}\nprivate struct SecretHelper {}\n",
        encoding="utf-8",
    )
    (root / "ios" / "Controller.swift").write_text(
        "public class WidgetController {\n  let s = WidgetStore()\n  // SecretHelper\n}\n",
        encoding="utf-8",
    )

    # Go (for in-memory graph + xray)
    (root / "go_svc").mkdir()
    (root / "go_svc" / "store.go").write_text('package go_svc\nimport "fmt"\nfunc WidgetFetchGo() { fmt.Println(1) }\n', encoding="utf-8")
    (root / "go_svc" / "main.go").write_text('package go_svc\nimport (\n  "os"\n)\nfunc main() { _ = os.Args; WidgetFetchGo() }\n', encoding="utf-8")


def _verify_synthetic_repo() -> None:
    with tempfile.TemporaryDirectory(prefix="prism_s8d_") as td:
        root = Path(td) / "poly_repo"
        root.mkdir()
        _build_synthetic_polyglot_repo(root)

        # 1. Disk build_code_graph + audit_triad_repo_spectral + scan_open_triads + run_repo_xray
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        g_nat = build_code_graph(root)
        sp_nat = audit_triad_repo_spectral(root, slug="poly_repo", max_files=1000)
        ot_nat = scan_open_triads(root, min_degree=1, max_findings=10)
        xr_nat = run_repo_xray(root, max_files=200)

        os.environ["PRISM_DISABLE_NATIVE"] = "1"
        g_py = build_code_graph(root)
        sp_py = audit_triad_repo_spectral(root, slug="poly_repo", max_files=1000)
        ot_py = scan_open_triads(root, min_degree=1, max_findings=10)
        xr_py = run_repo_xray(root, max_files=200)
        os.environ.pop("PRISM_DISABLE_NATIVE", None)

        _assert_graph_eq("synth-disk", g_nat, g_py)
        _assert_dict_eq("synth-spec", sp_nat, sp_py)
        _assert_dict_eq("synth-triads", ot_nat, ot_py)
        _assert_dict_eq("synth-xray", xr_nat, xr_py)

        # 2. In-memory build_code_graph_from_sources (including Go + TS type-only stripping + events_by_path)
        mem_sources: dict[str, str] = {}
        for fp in sorted(root.rglob("*")):
            if fp.is_file():
                mem_sources[fp.relative_to(root).as_posix()] = fp.read_text(encoding="utf-8", errors="replace")
        ev_by_path = {p: extract_llm_skeleton(s, p, reclassify_bands=False) for p, s in mem_sources.items()}
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        gm_nat = build_code_graph_from_sources(mem_sources, events_by_path=ev_by_path)
        os.environ["PRISM_DISABLE_NATIVE"] = "1"
        gm_py = build_code_graph_from_sources(mem_sources, events_by_path=ev_by_path)
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        _assert_graph_eq("synth-mem", gm_nat, gm_py)

        # 3. Symlinked file & symlinked directory edge cases (must match pure Python identically)
        # First test ONLY file symlinks (no dir symlinks) to cover the Triad FAULT reproducer!
        (root / "web" / "link_rt.ts").symlink_to(root / "web" / "runtime.ts")
        (root / "web" / "uses_link.ts").write_text("import { makeWidget } from './link_rt.ts';\n", encoding="utf-8")
        (root / "cpp" / "link_base.hpp").symlink_to(root / "cpp" / "base.hpp")
        (root / "cpp" / "uses_link.cpp").write_text('#include "link_base.hpp"\n#include "base.hpp/."\n', encoding="utf-8")
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        gf_nat = build_code_graph(root)
        os.environ["PRISM_DISABLE_NATIVE"] = "1"
        gf_py = build_code_graph(root)
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        _assert_graph_eq("synth-file-symlink", gf_nat, gf_py)
        # Since #85 (_FilesByName never touches the disk), file symlinks are skipped consistently in both native & Python.
        _check("web/uses_link.ts" in gf_nat.nodes and "cpp/uses_link.cpp" in gf_nat.nodes, "symlink caller missing")

        # Now also add a directory symlink, plus Round-2 Triad reproducers:
        # (a) symlink outside include_subdirs (`alias -> web`, `include_subdirs=["web"]`)
        # (b) symlink inside skipped dir (`node_modules/alias -> ../web`)
        (root / "cpp" / "link_sub").symlink_to(root / "cpp")
        (root / "alias_web").symlink_to(root / "web")
        (root / "web" / "uses_alias.ts").write_text("import { makeWidget } from '../alias_web/runtime';\n", encoding="utf-8")
        (root / "node_modules").mkdir()
        (root / "node_modules" / "nm_alias").symlink_to(root / "web")
        (root / "web" / "uses_nm_alias.ts").write_text("import { makeWidget } from '../node_modules/nm_alias/runtime';\n", encoding="utf-8")
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        gs_nat = build_code_graph(root)
        gi_nat = build_code_graph(root, include_subdirs=["web"])
        os.environ["PRISM_DISABLE_NATIVE"] = "1"
        gs_py = build_code_graph(root)
        gi_py = build_code_graph(root, include_subdirs=["web"])
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        _assert_graph_eq("synth-dir-symlink", gs_nat, gs_py)
        _assert_graph_eq("synth-include-subdirs-alias", gi_nat, gi_py)
        _check("web/uses_alias.ts" in gi_nat.nodes and "web/uses_nm_alias.ts" in gs_nat.nodes, "dir-symlink caller missing")

    # 4. Isolated repo with ONLY a symlink inside a skipped dir (`node_modules` / case-folded `Build`)
    #    so the fast-walk reports has_any_symlinks=False and exercises _resolve_rel_str_fast's _SKIP_DIRS_LOWER guard.
    with tempfile.TemporaryDirectory() as td2:
        r2 = Path(td2)
        (r2 / "web").mkdir()
        (r2 / "web" / "runtime.ts").write_text("export const x = 1;\n", encoding="utf-8")
        (r2 / "node_modules").mkdir()
        (r2 / "node_modules" / "nm_alias").symlink_to(r2 / "web")
        (r2 / "web" / "uses_nm.ts").write_text("import { x } from '../node_modules/nm_alias/runtime';\n", encoding="utf-8")
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        g2_nat = build_code_graph(r2)
        os.environ["PRISM_DISABLE_NATIVE"] = "1"
        g2_py = build_code_graph(r2)
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        _assert_graph_eq("synth-isolated-skipped-dir-symlink", g2_nat, g2_py)
        _check("web/uses_nm.ts" in g2_nat.nodes, "isolated skipped-dir caller missing")

        # Embedded NUL in JS/C++ import specifiers must never crash or create spurious basename edges
        (r2 / "web" / "nul_imp.ts").write_text("import { x } from './runtime';\nimport { y } from './bad\x00name';\n", encoding="utf-8")
        (r2 / "cpp").mkdir()
        (r2 / "cpp" / "a.hpp").write_text("#pragma once\n", encoding="utf-8")
        (r2 / "cpp" / "b.cpp").write_text('#include "bad\x00/a.hpp"\n', encoding="utf-8")
        for with_link in (False, True):
            if with_link:
                (r2 / "web" / "extra_link.txt").symlink_to(r2 / "web" / "runtime.ts")
            os.environ.pop("PRISM_DISABLE_NATIVE", None)
            gn_nul = build_code_graph(r2)
            os.environ["PRISM_DISABLE_NATIVE"] = "1"
            gp_nul = build_code_graph(r2)
            os.environ.pop("PRISM_DISABLE_NATIVE", None)
            _assert_graph_eq(f"synth-nul-imp-link={with_link}", gn_nul, gp_nul)

    # 4b. Case-folded `Build` skipped-dir fixture (exercises _SKIP_DIRS_LOWER guard on case-insensitive FS)
    with tempfile.TemporaryDirectory() as td3:
        r3 = Path(td3)
        (r3 / "web").mkdir()
        (r3 / "web" / "runtime.ts").write_text("export const x = 1;\n", encoding="utf-8")
        (r3 / "build").mkdir()
        (r3 / "build" / "b_alias").symlink_to(r3 / "web")
        (r3 / "web" / "uses_b.ts").write_text("import { x } from '../Build/b_alias/runtime';\n", encoding="utf-8")
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        g3_nat = build_code_graph(r3)
        os.environ["PRISM_DISABLE_NATIVE"] = "1"
        g3_py = build_code_graph(r3)
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        _assert_graph_eq("synth-casefolded-build-skipped-dir", g3_nat, g3_py)

    # 5. Native _tridiag_ql_eigh parity with non-symmetric orthogonal Q_cols & int32-overflowing max_iter
    rng_ql = random.Random(99)
    n_ql = 12
    q_cols: list[list[float]] = []
    for _ in range(n_ql):
        v = [rng_ql.uniform(-1.0, 1.0) for _ in range(n_ql)]
        for prev in q_cols:
            dot = sum(a * b for a, b in zip(v, prev))
            v = [a - dot * b for a, b in zip(v, prev)]
        nrm = math.sqrt(sum(a * a for a in v))
        q_cols.append([a / nrm for a in v])
    d_ql = [rng_ql.uniform(-5.0, 5.0) for _ in range(n_ql)]
    e_ql = [rng_ql.uniform(-3.0, 3.0) for _ in range(n_ql - 1)]
    for mi in (60, (1 << 32) + 1):
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        ev_n, vec_n = _tridiag_ql_eigh(d_ql, e_ql, q_cols, max_iter=mi)
        os.environ["PRISM_DISABLE_NATIVE"] = "1"
        ev_p, vec_p = _tridiag_ql_eigh(d_ql, e_ql, q_cols, max_iter=mi)
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        _check(max(abs(a - b) for a, b in zip(ev_n, ev_p)) < 1e-11, f"QL eval diff for max_iter={mi}")
        for c in range(n_ql):
            vn = [vec_n[r][c] for r in range(n_ql)]
            vp = [vec_p[r][c] for r in range(n_ql)]
            _check(
                min(max(abs(a - b) for a, b in zip(vn, vp)), max(abs(a + b) for a, b in zip(vn, vp))) < 1e-10,
                f"QL evec diff col={c} max_iter={mi}",
            )

    print("[fuzz_synthetic_repo] PASS: disk + in-memory + symlink + NUL + QL-eigh polyglot repos, 0 diffs")


def _verify_real_corpora() -> None:
    corpora = [
        ("prism-30f", REPO_ROOT / "prism", 30),
        ("prism-full", REPO_ROOT / "prism", 1000),
        ("pip-200f", SCRATCH_OSS / "pip", 200),
        ("pip-700f", SCRATCH_OSS / "pip", 700),
        ("fmt-5f", SCRATCH_OSS / "fmt", 50),
        ("fmt-full", SCRATCH_OSS / "fmt", 1000),
    ]
    checked = 0
    for label, root, lim in corpora:
        if not root.is_dir():
            raise RuntimeError(f"Expected corpus missing: {label} ({root})")
        max_f = max(lim, 1000)

        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        sources = _collect_xray_sources(root, max_files=lim)
        lib, batch, _fctx, _fskl, fimp = _init_xray_fused(sources)
        try:
            g_nat = build_code_graph(root.resolve(), max_files=max_f, _sources_cache=sources, _ast_cache={}, _fused_imports=fimp)
            sp_nat = audit_triad_repo_spectral(root, slug=root.name, max_files=max_f, min_degree=4, max_open_triads=10, _sources_cache=sources, _ast_cache={}, _fused_imports=fimp)
            ot_nat = scan_open_triads(root, min_degree=4, max_findings=10, graph=g_nat, _sources_cache=sources, _ast_cache={})
            xr_nat = run_repo_xray(root, max_files=lim)
        finally:
            if lib is not None and batch is not None:
                lib.prism_free_parsed_batch(batch)

        os.environ["PRISM_DISABLE_NATIVE"] = "1"
        g_py = build_code_graph(root.resolve(), max_files=max_f, _sources_cache=sources, _ast_cache={}, _fused_imports=None)
        sp_py = audit_triad_repo_spectral(root, slug=root.name, max_files=max_f, min_degree=4, max_open_triads=10, _sources_cache=sources, _ast_cache={}, _fused_imports=None)
        ot_py = scan_open_triads(root, min_degree=4, max_findings=10, graph=g_py, _sources_cache=sources, _ast_cache={})
        xr_py = run_repo_xray(root, max_files=lim)
        os.environ.pop("PRISM_DISABLE_NATIVE", None)

        _assert_graph_eq(label, g_nat, g_py)
        _assert_dict_eq(f"{label}:spec", sp_nat, sp_py)
        _assert_dict_eq(f"{label}:triads", ot_nat, ot_py)
        _assert_dict_eq(f"{label}:xray", xr_nat, xr_py)
        checked += 1
        print(f"  [corpus] {label:<11} PASS (nodes={len(g_nat.nodes)}, tests={len(g_nat.test_nodes)}, edges={len(g_nat.directed_edges)}, 0 diffs)")

    print(f"[fuzz_real_corpora] PASS: {checked}/{len(corpora)} real corpora verified on Python {sys.version.split()[0]}, 0 diffs")


def main() -> None:
    _check(_native_loader.get_stage4_lib() is not None, "Stage 4/8d native library required")
    _fuzz_random_extractors()
    _verify_synthetic_repo()
    _verify_real_corpora()
    print(f"fuzz_stage8d: ALL PASSED (Python {sys.version.split()[0]})")


if __name__ == "__main__":
    main()
