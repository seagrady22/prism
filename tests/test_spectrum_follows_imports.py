"""`prism_spectrum` links files by what they import, not by the words in them, and lists files that keep changing together without a link."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from prism.eidophone import _build_symbol_graph, build_code_graph_from_sources, compute_graph_spectrum
from prism.lambdaphone import build_git_cochange
from prism.mcp_server import PrismMCPServer
from prism.skeleton import extract_skeleton


def _entries(sources: dict[str, str]) -> dict[str, tuple]:
    return {path: extract_skeleton(source, path) for path, source in sources.items()}


def _links(sources: dict[str, str]) -> set[tuple[str, str]]:
    graph = build_code_graph_from_sources(sources, events_by_path=_entries(sources))
    return {(graph.nodes[a], graph.nodes[b]) for a, b, _weight in graph.directed_edges}


def _calls(sources: dict[str, str]) -> set[tuple[str, str]]:
    graph = _build_symbol_graph(sources, _entries(sources))
    return {(graph.nodes[a], graph.nodes[b]) for a, b, _weight in graph.directed_edges}


# `only` and `when` are functions of the gate, and everyday words everywhere else
PYTHON = {
    "app/gate.py": "class Gate:\n    def only(self, x):\n        return x\n\n\ndef when(x):\n    return x\n",
    "app/clock.py": "def local(x):\n    return x\n",
    "app/pay.py": '"""Pays only when it is due."""\nfrom app.clock import local\n\n\ndef pay(x):\n    # only when it is due\n    only = local(x)\n    return only\n',
    "app/mail.py": 'from app import clock\n\n\ndef send(x):\n    """Only when asked."""\n    when = clock.local(x)\n    return when, "only when asked"\n',
    "app/night.py": "from .clock import local\n\n\ndef night(when):\n    return local(when)\n",
}
PAGES = {
    "web/gate.ts": "export function only(x: number) {\n  return x;\n}\n\nexport function when(x: number) {\n  return x;\n}\n",
    "web/clock.ts": "export function local(x: number) {\n  return x;\n}\n",
    "web/pay.ts": "import { local } from './clock';\n\n// only when it is due\nexport function pay(x: number) {\n  const only = local(x);\n  return only;\n}\n",
    "web/mail.tsx": "import * as clock from '@/clock';\n\nexport function Mail(props: { when: number }) {\n  return <p>Only when asked {clock.local(props.when)}</p>;\n}\n",
    "web/night.ts": "export const night = { when: 1, only: 2 };\n",  # it imports nothing, so it uses nothing of the others
}


@pytest.mark.parametrize(
    ("sources", "expected"),
    [
        (PYTHON, {("app/pay.py", "app/clock.py"), ("app/mail.py", "app/clock.py"), ("app/night.py", "app/clock.py")}),
        (PAGES, {("web/pay.ts", "web/clock.ts"), ("web/mail.tsx", "web/clock.ts")}),
        ({**PYTHON, **PAGES}, {("app/pay.py", "app/clock.py"), ("app/mail.py", "app/clock.py"), ("app/night.py", "app/clock.py"), ("web/pay.ts", "web/clock.ts"), ("web/mail.tsx", "web/clock.ts")}),
    ],
    ids=["Python", "TypeScript", "both in one project"],
)
def test_a_word_is_no_link_where_a_file_has_to_import(sources: dict[str, str], expected: set[tuple[str, str]]) -> None:
    assert _links(sources) == expected


@pytest.mark.parametrize(("sources", "hub"), [(PYTHON, "app/clock.py"), (PAGES, "web/clock.ts")], ids=["Python", "TypeScript"])
def test_the_hub_is_the_file_that_the_others_import(sources: dict[str, str], hub: str) -> None:
    spectrum = compute_graph_spectrum(sources, _entries(sources))
    assert spectrum["primary_oscillator"]["path"] == hub
    assert spectrum["untested_hubs"][0]["file"] == hub
    assert "gate" not in str(spectrum["untested_hubs"])
    assert spectrum["dependency_cycles_count"] == 0


def test_a_file_counts_as_tested_if_a_test_imports_it() -> None:
    test = 'from app.pay import pay\n\n\ndef test_pay():\n    """Only when it is due."""\n    assert pay(1) == 1\n'
    graph = build_code_graph_from_sources({**PYTHON, "tests/test_pay.py": test}, events_by_path=_entries(PYTHON))
    assert graph.test_to_src == {"tests/test_pay.py": ("app/pay.py",)}


GO = {
    "pay.go": "package pay\n\nfunc NightRate(x int) int {\n\treturn x\n}\n",
    "crew.go": "package pay\n\nfunc Crew(x int) int {\n\treturn NightRate(x)\n}\n",
    "mail.go": "package pay\n\n// Mail doesn't use NightRate.\nfunc Mail(x int) int {\n\t/* nor does\n\t   NightRate use it */\n\treturn x\n}\n",
}


def test_where_no_import_is_needed_a_name_in_the_code_counts_and_one_in_a_comment_does_not() -> None:
    assert _links(GO) == {("crew.go", "pay.go")}
    assert _links({"README.md": "# Pay\n\n`NightRate` is for the night.\n", **GO}) == {("crew.go", "pay.go")}


def test_scripts_of_one_page_use_each_other_by_name() -> None:
    page = {
        "rates.js": "/*\n  import this one with a script tag\n*/\nfunction nightRate(x) {\n  return x;\n}\n",
        "pay.js": "function pay(x) {\n  return nightRate(x);\n}\n",
    }
    assert _links(page) == {("pay.js", "rates.js")}


def test_a_call_in_a_string_counts() -> None:
    shell = {"lib.sh": "get_total() {\n  echo 1\n}\n", "report.sh": '# get_total is in lib.sh\nshow() {\n  echo "$(get_total)"\n}\n', "other.sh": "# get_total\nother() {\n  echo 2\n}\n"}
    assert _links(shell) == {("report.sh", "lib.sh")}


def test_a_program_reaches_native_code_by_a_name_that_is_no_everyday_word() -> None:
    native = "int pay_night_cents(int x) {\n    return x;\n}\n\nint total(int x) {\n    return x;\n}\n"
    wrapper = "import ctypes\n\nlib = ctypes.CDLL('pay.so')\n\n\ndef night(x):\n    return lib.pay_night_cents(x)\n"
    other = "def shown(rows):\n    total = len(rows)\n    return total\n"
    assert _links({"native/pay.c": native, "pay.py": wrapper, "shown.py": other}) == {("pay.py", "native/pay.c")}


def test_a_package_of_the_same_project_is_found_by_its_name_and_what_is_imported_from_it() -> None:
    pages = {
        "packages/rates/src/index.ts": "export function nightRate(x: number) {\n  return x;\n}\n",
        "packages/pages/src/Card.tsx": "function Link() {\n  return <a />;\n}\n\nexport function Card() {\n  return <Link />;\n}\n",
        "apps/web/pay.ts": "import { nightRate } from '@acme/rates';\n\nexport const pay = (x: number) => nightRate(x);\n",
        "apps/web/home.tsx": "import Link from 'next/link';\n\nexport const Home = () => <Link />;\n",  # another Link than the one in Card.tsx
        "apps/web/lost.ts": "import { nightRate } from './rates';\n\nexport const lost = nightRate;\n",  # that file isn't here
    }
    assert _links(pages) == {("apps/web/pay.ts", "packages/rates/src/index.ts")}
    python = {
        "rates.py": "def night_rate(x):\n    return x\n\n\ndef Series(x):\n    return x\n",  # as seen from the folder that is the package
        "pay.py": "from acme.shop.rates import night_rate\n\n\ndef pay(x):\n    return night_rate(x)\n",
        "crew.py": "from openpyxl.chart import Series\n\nCREW = Series\n",
    }
    assert _links(python) == {("pay.py", "rates.py")}


@pytest.mark.parametrize("name", ["App.vue", "App.svelte", "App.astro"])
def test_the_script_of_a_component_goes_by_its_imports(name: str) -> None:
    fence = ("---\n", "---\n") if name.endswith("astro") else ("<script>\n", "</script>\n")
    app = f"{fence[0]}import {{ local }} from './clock'\nconst only = local(1)\nfunction loadRates() {{\n  return only\n}}\n{fence[1]}<p>only when asked</p>\n"
    pages = {path.removeprefix("web/"): text for path, text in PAGES.items()}
    main = f"import App from './{name}';\n\nexport const boot = (loadRates: number) => [App, loadRates];\n"
    other = "export const other = (loadRates: number) => loadRates;\n"
    assert _links({**pages, name: app, "main.ts": main, "other.ts": other}) == {
        ("pay.ts", "clock.ts"), ("mail.tsx", "clock.ts"), (name, "clock.ts"), ("main.ts", name)
    }


def test_functions_are_linked_by_the_same_rule() -> None:
    assert _calls(PYTHON) == {
        ("app/pay.py::pay", "app/clock.py::local"),
        ("app/mail.py::send", "app/clock.py::local"),
        ("app/night.py::night", "app/clock.py::local"),
    }
    one_file = {"a.py": 'def rate(x):\n    return x\n\n\ndef pay(x):\n    return f"{rate(x)} due"\n\n\ndef mail(x):\n    """Not a rate."""\n    return x  # nor a rate\n'}
    assert _calls(one_file) == {("a.py::pay", "a.py::rate")}


# --- files that keep changing together ---------------------------------------------------------------------------------


def _git(folder: Path, *args: str) -> str:
    cmd = ["git", "-c", "user.name=t", "-c", "user.email=t@t.local", "-C", str(folder), *args]
    return subprocess.run(cmd, check=True, capture_output=True, encoding="utf-8").stdout.strip()


def _commit(folder: Path, step: int, *names: str) -> str:
    for name in names:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        head = {"pay.py": "import clock\n\n\n", "page.ts": "import type { Row } from './rows';\n"}.get(name, "")
        path.write_text(f"{head}def {path.stem}(x):\n    return x + {step}\n" if path.suffix == ".py" else f"{head}export const n = {step};\n", encoding="utf-8")
    _git(folder, "add", "-A")
    _git(folder, "commit", "-qm", f"step {step}")
    return _git(folder, "rev-parse", "--short=9", "HEAD")


@pytest.fixture(params=[".", "services/café"], ids=["a repository", "a folder of one"])
def shop(request: pytest.FixtureRequest, tmp_path: Path) -> Path:
    """`crew.py` and `[id].ts` change together and neither imports the other. `pay.py` imports `clock.py`, and `page.ts` the types of `rows.ts`."""
    folder = tmp_path / request.param
    folder.mkdir(parents=True, exist_ok=True)
    _git(tmp_path, "init", "-q")
    for step in range(4):
        _commit(folder, step, "crew.py", "[id].ts")
        _commit(folder, step, "clock.py", "pay.py")
        _commit(folder, step, "rows.ts", "page.ts")
    _commit(folder, 9, "crew.py", "secret.py")
    return folder


def _spectrum(folder: Path, *names: str) -> dict:
    server = PrismMCPServer(allowed_roots=[str(folder)])
    return server.tool_prism_spectrum({"paths": list(names), "audit": "xray"})["audit"]["graph_spectrum"]


def test_files_that_keep_changing_together_without_an_import_are_listed(shop: Path) -> None:
    spectrum = _spectrum(shop, "crew.py", "[id].ts", "clock.py", "pay.py", "rows.ts", "page.ts")
    [pair] = spectrum["hidden_contracts"]
    assert {pair["file_a"].rpartition("/")[2], pair["file_b"].rpartition("/")[2]} == {"crew.py", "[id].ts"}
    assert pair["cochanges"] == 4
    newest = _git(shop, "log", "-3", "--format=%H", "--", ":(literal)[id].ts").split()
    assert [sha.startswith(short) for sha, short in zip(newest, pair["commits"], strict=True)] == [True] * 3
    assert "secret" not in str(spectrum)  # it changed with crew.py too, but nobody asked about it


def test_one_file_or_none_in_git_says_so(shop: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    assert "hidden_contracts" not in _spectrum(shop, "crew.py")
    outside = tmp_path_factory.mktemp("outside")
    for name in ("a.py", "b.py"):
        (outside / name).write_text("X = 1\n", encoding="utf-8")
    spectrum = _spectrum(outside, "a.py", "b.py")
    assert "hidden_contracts" not in spectrum
    assert "not a git repository" in spectrum["cochange_error"]


def test_the_limit_counts_only_commits_that_touch_these_files(shop: Path) -> None:
    for step in range(20, 26):
        _commit(shop, step, "noise.py")
    names = frozenset({"crew.py", "[id].ts"})
    assert build_git_cochange(shop, max_commits=5, allowed_paths=names).commits_scanned == 0
    found = build_git_cochange(shop, max_commits=5, allowed_paths=names, touching_only=True)
    assert found.commits_scanned == 5 and found.pair_cochanges["crew.py"] == {"[id].ts": 4}
    # a change of many files says nothing about two of them, and is still seen as one
    _commit(shop, 30, "crew.py", "[id].ts", *(f"n{n}.py" for n in range(20)))
    assert build_git_cochange(shop, allowed_paths=names, touching_only=True).pair_cochanges["crew.py"] == {"[id].ts": 4}


def test_js_comments_strings_and_dynamic_exprs_do_not_fabricate_imports() -> None:
    from prism.eidophone import _extract_js_imports_split

    assert _extract_js_imports_split('const help = "import(\'./x\')"', "t.ts") == ([], [], set())
    assert _extract_js_imports_split("// require('./x')", "t.ts") == ([], [], set())
    assert _extract_js_imports_split("/*\nimport './x';\n*/", "t.ts") == ([], [], set())
    assert _extract_js_imports_split("const m = import('./x' + env)", "t.ts") == ([], [], set())
    assert _extract_js_imports_split("import('./x').constructor", "t.ts") == (["./x"], [], set())
    assert _extract_js_imports_split("const a = import(/* ** */'./x')", "t.ts") == (["./x"], [], set())
    assert _extract_js_imports_split("const a = import/*ok*/('./x')", "t.ts") == (["./x"], [], set())
    assert _extract_js_imports_split('import(\n  /* webpackChunkName: "p" */\n  "./page"\n)', "t.ts") == (["./page"], [], set())
    assert _extract_js_imports_split('import( /* c */ "./page")', "t.ts") == (["./page"], [], set())
    assert _extract_js_imports_split("type Row = import('./x').Row", "t.ts") == ([], ["./x"], set())

    # Block comment package import and wildcard/side-effect generic-segment imports must not fabricate links
    pkg = {"packages/rates/src/index.ts": "export function nightRate(x: number) {\n  return x;\n}\n"}
    commented = {**pkg, "app.ts": "/*\nimport { nightRate } from '@acme/rates';\n*/\nexport const x = 1;\n"}
    assert _links(commented) == set()
    generic_wild = {**pkg, "app.ts": "import * as ui from '@acme/ui/src';\nimport '@acme/polyfill/src';\nexport const x = nightRate(1);\n"}
    assert _links(generic_wild) == set()

    typed_pkg = {**pkg, "app.ts": "import type { nightRate } from '@acme/rates';\nexport type R = typeof nightRate;\n"}
    assert _links(typed_pkg) == set()
    from prism.lambdaphone import CochangeHistory

    co = CochangeHistory(
        {"app.ts": 4, "packages/rates/src/index.ts": 4},
        {"app.ts": {"packages/rates/src/index.ts": 4}, "packages/rates/src/index.ts": {"app.ts": 4}},
        4,
    )
    assert compute_graph_spectrum(typed_pkg, _entries(typed_pkg), cochange=co)["hidden_contracts"] == []

    # Classic JS script mentioning "exports" inside a string literal stays a classic script; `.mjs` is always a module
    classic = {
        "rates.js": 'function nightRate(x) {\n  return "our exports are great " + x;\n}\n',
        "pay.js": "function pay(x) {\n  return nightRate(x);\n}\n",
    }
    assert _links(classic) == {("pay.js", "rates.js")}
    mjs = {
        "a.mjs": "function nightRate() {\n  return 1;\n}\n",
        "b.js": 'const x = "nightRate";\n',
    }
    assert _links(mjs) == set()


def test_barrels_eager_import_module_and_plain_strings_in_symbol_graph() -> None:
    # Barrel re-exports preserve symbol call edges across `__init__.py`
    barrel = {
        "pkg/rates.py": "def compute_night_rate(x):\n    return x * 2\n",
        "pkg/__init__.py": "from pkg.rates import compute_night_rate\n",
        "app.py": "from pkg import compute_night_rate\n\ndef run(x):\n    return compute_night_rate(x)\n",
    }
    assert _calls(barrel) == {("app.py::run", "pkg/rates.py::compute_night_rate")}

    # Eager module-scope `importlib.import_module` creates a link; deferred function-body loader does not create a cycle
    dyn = {
        "app/boot.py": 'import importlib\nmod = importlib.import_module("app.plugin")\n',
        "app/plugin.py": 'def lazy_back():\n    import importlib\n    return importlib.import_module("app.boot")\n',
    }
    assert _links(dyn) == {("app/boot.py", "app/plugin.py")}

    # Plain non-interpolated string literals in Python/Go (including `if "only"` and `f("only")`) never fabricate links
    py_str = {
        "a.py": 'from b import rate\n\ndef mainF(x):\n    if "only":\n        return f("only")\n',
        "b.py": "def rate():\n    return 1\n\ndef only():\n    return 2\n",
    }
    assert _calls(py_str) == set()
    go_str = {
        "a.go": "package x\nfunc NightRate() int {\n\treturn 1\n}\n",
        "b.go": 'package x\nfunc Mail() string {\n\treturn "NightRate"\n}\n',
    }
    assert _links(go_str) == set()


def test_subdir_mega_commit_gate_and_windows_drive_case(tmp_path: Path) -> None:
    from types import SimpleNamespace as NS
    from unittest.mock import patch

    _git(tmp_path, "init", "-q")
    sub = tmp_path / "pkg"
    sub.mkdir()
    # Commit touching 2 files inside pkg/ plus 20 files outside pkg/ (>18 total) must be skipped even from cwd=pkg
    _commit(tmp_path, 1, "pkg/a.py", "pkg/b.py", *(f"outside/f{n}.py" for n in range(20)))
    h = build_git_cochange(sub, allowed_paths=frozenset({"a.py", "b.py"}), touching_only=True)
    assert h.commits_scanned == 0 and h.pair_cochanges == {}

    # Mixed-case Windows drive letters (`C:\proj` vs `c:\proj`) belong to the same project
    with patch("prism.mcp_server.build_git_cochange") as mock_co:
        mock_co.return_value = build_git_cochange(sub, max_commits=0)
        PrismMCPServer._changes_together(
            {"f": "a.py", "g": "b.py"},
            [NS(label="f", real_path=r"C:\proj\a.py"), NS(label="g", real_path=r"c:\proj\b.py")],
        )
        assert mock_co.called
