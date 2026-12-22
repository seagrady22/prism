"""Which file an import names in TypeScript, JavaScript and Python, in projects that aren't laid out flat."""
from __future__ import annotations

from pathlib import Path

import pytest

from prism.eidophone import CodeGraph, build_code_graph, build_code_graph_from_sources
from prism.skeleton import extract_skeleton


def _write(top: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        (top / rel).parent.mkdir(parents=True, exist_ok=True)
        (top / rel).write_text(text, encoding="utf-8")


def _links(graph: CodeGraph) -> set[tuple[str, str]]:
    return {(graph.nodes[a], graph.nodes[b]) for a, b, _ in graph.directed_edges}


def _both(top: Path, files: dict[str, str]) -> list[CodeGraph]:
    _write(top, files)
    return [build_code_graph(top), build_code_graph_from_sources(files)]


@pytest.mark.parametrize(
    ("file", "line", "target"),
    [
        ("src/main.ts", "import { HoursService } from './hours.service';", "src/hours.service.ts"),
        ("src/main.js", "const config = require('./hours.config');", "src/hours.config.js"),
        ("src/main.ts", "import { pay } from './rates.js';", "src/rates.ts"),
        ("src/main.ts", "import { Pay } from './pay.js';", "src/pay.tsx"),
        ("src/main.tsx", "import { Pay } from './pay.jsx';", "src/pay.tsx"),
        ("src/main.mts", "import { pay } from './rates.mjs';", "src/rates.mts"),
        ("src/main.cts", "const rates = require('./rates.cjs');", "src/rates.cts"),
        ("src/main.ts", "export * from './rates';", "src/rates/index.tsx"),
        ("src/main.ts", "import { pay } from '.';", "src/index.ts"),
        ("main.ts", "import { pay } from '.';", "index.ts"),
        ("src/main.ts", "import { pay } from './Rates';", "src/rates.ts"),
        ("src/pages/main.ts", "import { pay } from '@/lib/rates';", "src/lib/rates.ts"),
        ("tools/main.ts", "import { pay } from '@/lib/rates';", "src/lib/rates.ts"),
        ("web/pages/main.ts", "import { pay } from '@/lib/rates';", "web/lib/rates.ts"),
        ("tools/main.ts", "import { pay } from '~/lib/rates';", "app/lib/rates.ts"),
        ("src/main.ts", "const { pay } = await import('./rates');", "src/rates.ts"),
        ("src/main.jsx", "const Pay = lazy(() => import(/* webpackChunkName: 'pay' */ '@/pay').then((m) => m.Pay));", "src/pay.jsx"),
        ("src/shop/main.py", "from shop.rates import pay", "src/shop/rates.py"),
        ("src/shop/main.py", "import shop.rates", "src/shop/rates.py"),
        ("tools/main.py", "from shop import rates", "src/shop/rates.py"),
        ("backend/app/main.py", "from app.db import rates", "backend/app/db/rates.py"),
        ("backend/main.py", "from shop.rates import pay", "backend/src/shop/rates.py"),
        ("tools/main.py", "import rates", "tools/rates.py"),
        ("pay/main.py", "from common.rates import night", "libs/common/common/rates.py"),
        ("shop/api/main.py", "from ..rates import pay", "shop/rates.py"),
        ("main.py", "from . import rates", "rates.py"),
    ],
)
def test_an_import_is_followed(file: str, line: str, target: str, tmp_path: Path) -> None:
    for graph in _both(tmp_path, {file: f"{line}\n", target: "", "other/any.py": "", "other/any.ts": ""}):
        assert _links(graph) == {(file, target)}


def test_the_test_of_a_package_in_src_counts_for_it(tmp_path: Path) -> None:
    for graph in _both(tmp_path, {"src/shop/rates.py": "", "src/shop/bills.py": "", "tests/test_pay.py": "from shop.rates import pay\n"}):
        assert dict(graph.test_to_src) == {"tests/test_pay.py": ("src/shop/rates.py",)}


def test_which_of_several_scripts_it_is(tmp_path: Path) -> None:
    files = {
        "a/main.ts": "import './rates.js';\n",  # compiled next to its source: TypeScript means the source
        "a/main.js": "import './rates.js';\n",
        "a/rates.ts": "",
        "a/rates.js": "",
        "b/main.ts": "import './rates';\n",
        "b/rates.js": "",
        "b/rates.tsx": "",
        "b/rates/index.ts": "",
        "c/pay/main.ts": "import '@/lib/rates';\n",
        "c/pay/lib/rates.ts": "",
        "c/lib/rates.ts": "",
        "d/index.ts": "import '.';\n",
        "e/rates.ts": "",
        "e/rates/index.ts": "",
        "e/rates/night/main.ts": "import '..';\n",  # a folder, as `./rates/` is one
        "e/main.ts": "import './rates/';\n",
        "index.ts": "",
        "main.ts": "import '..';\nimport '../index';\n",  # out of the project
    }
    for graph in _both(tmp_path, files):
        assert _links(graph) == {
            ("a/main.ts", "a/rates.ts"),
            ("a/main.js", "a/rates.js"),
            ("b/main.ts", "b/rates.tsx"),
            ("c/pay/main.ts", "c/lib/rates.ts"),
            ("e/rates/night/main.ts", "e/rates/index.ts"),
            ("e/main.ts", "e/rates/index.ts"),
        }


def test_which_of_several_modules_it_is(tmp_path: Path) -> None:
    files = {
        "pay/app/main.py": "from app.db import rates\n",
        "pay/app/db.py": "",
        "bills/app/main.py": "from app.db import rates\n",
        "bills/app/db.py": "",
        "pay/run.py": "from shop.rates import pay\n",
        "pay/src/shop/rates.py": "",
        "bills/src/shop/rates.py": "",
        "tools/any.py": "from app.db import rates\nimport logging.handlers\nimport requests\n",  # either service, Python, a library
        "tools/__init__.py": "",
        "tools/requests.py": "",
        "core/logging/handlers.py": "",
        "core/main.py": "import logging\n",
        "core/logging/__init__.py": "",
    }
    for graph in _both(tmp_path, files):
        assert _links(graph) == {
            ("pay/app/main.py", "pay/app/db.py"),
            ("bills/app/main.py", "bills/app/db.py"),
            ("pay/run.py", "pay/src/shop/rates.py"),
        }


def test_a_folder_inside_a_project(tmp_path: Path) -> None:
    """`prism xray src/shop`: imports name that folder too, and some lead out of it."""
    files = {
        "__init__.py": "",
        "rates.py": "",
        "logging.py": "",
        "a.py": "from shop.rates import pay\n",
        "b.py": "from . import rates\n",
        "c.py": "import shop\n",
        "d.py": "import logging\nfrom ..rates import pay\nimport shops.rates\n",
        "api/e.py": "from src.shop.rates import pay\n",
        "api/f.py": "from ...rates import pay\n",
        "g.py": "from shop.gone import pay\n",
        "n.py": "import rates\n",
        "rates.ts": "",
        "index.ts": "",
        "h.ts": "import '@/shop/rates';\n",
        "i.ts": "import '@/shop';\n",
        "api/j.ts": "import '../../shop/rates';\n",
        "k.ts": "import '../shop';\n",
        "l.ts": "import '../shops/rates';\nimport '@/shops/rates';\n",
        "rates.h": "",
        "api/rates.h": "",
        "m.c": '#include "../shop/rates.h"\n',
    }
    sub = tmp_path / "src" / "shop"
    _write(sub, files)
    expected = {
        ("a.py", "rates.py"),
        ("b.py", "rates.py"),
        ("c.py", "__init__.py"),
        ("api/e.py", "rates.py"),
        ("g.py", "__init__.py"),
        ("n.py", "rates.py"),
        ("h.ts", "rates.ts"),
        ("i.ts", "index.ts"),
        ("api/j.ts", "rates.ts"),
        ("k.ts", "index.ts"),
        ("m.c", "rates.h"),
    }
    for graph in (build_code_graph(sub), build_code_graph_from_sources(files, root=str(sub))):
        assert _links(graph) == expected


def test_types_through_an_alias_are_no_link() -> None:
    files = {
        "src/main.ts": "import type { Pay } from '@/rates';\nimport { type Night } from '~/rates';\nexport const all = [nightRate];\n",
        "src/rates.ts": "export function nightRate(): number {\n  return 1;\n}\n",
    }
    entries = {path: extract_skeleton(text, path) for path, text in files.items()}
    assert any("nightRate" in entry.event_id for entry in entries["src/rates.ts"])
    assert _links(build_code_graph_from_sources(files, events_by_path=entries)) == set()
    files["src/main.ts"] = "import { nightRate } from '@/rates';\nexport const all = [nightRate];\n"  # and this one is a link
    assert _links(build_code_graph_from_sources(files, events_by_path=entries)) == {("src/main.ts", "src/rates.ts")}


def test_an_import_in_a_type_or_in_a_comment_is_no_link(tmp_path: Path) -> None:
    files = {
        "main.ts": "export type Row = { pay: import('./rates').Pay; all: typeof import('./rates') };\nstart(); // then import('./rates')\n",
        "rates.ts": "",
    }
    for graph in _both(tmp_path, files):
        assert _links(graph) == set()


def test_names_as_a_caller_may_give_them() -> None:
    files = {
        "/src/shop/main.py": "from shop.rates import pay\nfrom .bills import total\nimport night\n",
        "/src/shop/rates.py": "",
        "/src/shop/bills.py": "",
        "/src/shop/night.py": "",
        "C:\\web\\src\\main.ts": "import './rates.js';\nimport '@/pay';\n",
        "C:\\web\\src\\rates.ts": "",
        "C:\\web\\src\\pay.ts": "",
    }
    assert _links(build_code_graph_from_sources(files)) == {
        ("/src/shop/main.py", "/src/shop/rates.py"),
        ("/src/shop/main.py", "/src/shop/bills.py"),
        ("/src/shop/main.py", "/src/shop/night.py"),
        ("C:\\web\\src\\main.ts", "C:\\web\\src\\rates.ts"),
        ("C:\\web\\src\\main.ts", "C:\\web\\src\\pay.ts"),
    }


def test_a_very_long_name_is_not_tried_at_every_length() -> None:
    files = {
        "main.py": "import a" + ".a" * 10_000 + "\n",  # it would come down to a.py after 10,000 tries
        "a.py": "",
        "main.ts": f"import '@/{'a/' * 10_000}';\n" + "import" + " " * 2_000 + "x\n",
        "a.ts": "",
        "/".join("a" * 100) + "/main.c": f'#include <{"a/" * 10_000}a.h>\n',
        "a/a.h": "",
    }
    assert _links(build_code_graph_from_sources(files)) == set()


def test_hardened_include_package_and_script_edges(tmp_path: Path) -> None:
    # Drive prefix with parent segments must still be rejected before normpath collapses C:/..
    drive_files = {
        "main.c": '#include "C:/../rates.h"\n#include "C:\\\\..\\\\rates.h"\n',
        "rates.h": "",
    }
    for graph in _both(tmp_path / "drive", drive_files):
        assert _links(graph) == set()

    # Deep (>16) source file still checks root header even when another folder shares the basename
    deep = "/".join(f"d{i}" for i in range(16)) + "/main.c"
    deep_files = {deep: '#include "rates.h"\n', "rates.h": "", "other/rates.h": ""}
    for graph in _both(tmp_path / "deep", deep_files):
        assert _links(graph) == {(deep, "rates.h")}

    # Local regular package beats unrelated vendor suffix match
    pkg_files = {
        "pkg/__init__.py": "",
        "pkg/main.py": "import pkg.rates\n",
        "vendor/pkg/rates.py": "",
    }
    for graph in _both(tmp_path / "pkg", pkg_files):
        assert _links(graph) == {("pkg/main.py", "pkg/__init__.py")}

    # TS declaration fallback, runtime .js precedence over .d.ts, uppercase .JS, and query/hash suffixes
    ts_files = {
        "decl/main.ts": "import './rates.js';\nimport './other';\n",
        "decl/rates.d.ts": "",
        "decl/other.d.ts": "",
        "rt/main.ts": "import './rates.js?raw';\nimport './upper.JS#hash';\n",
        "rt/rates.js": "",
        "rt/rates.d.ts": "",
        "rt/upper.ts": "",
    }
    for graph in _both(tmp_path / "ts", ts_files):
        assert _links(graph) == {
            ("decl/main.ts", "decl/rates.d.ts"),
            ("decl/main.ts", "decl/other.d.ts"),
            ("rt/main.ts", "rt/rates.js"),
            ("rt/main.ts", "rt/upper.ts"),
        }
