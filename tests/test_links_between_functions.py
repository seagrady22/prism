"""A function is linked to the ones it calls, whatever its name looks like. `topo`, `kinetics`, `field` and X-Ray build on these links."""
from __future__ import annotations

import re
from pathlib import Path
from unicodedata import normalize

import pytest

from prism.eidophone import _build_symbol_graph, build_code_graph_from_sources
from prism.skeleton import extract_ast_seam_edges, extract_call_edges, extract_skeleton

PRISM = Path(__file__).resolve().parents[1] / "prism"


def _entries(sources: dict[str, str]) -> dict[str, tuple]:
    return {path: extract_skeleton(source, path) for path, source in sources.items()}


def _links(sources: dict[str, str]) -> set[tuple[str, str]]:
    entries = [entry for found in _entries(sources).values() for entry in found]
    return {(a, b) for a, called in extract_call_edges(entries, sources, directed=True).items() for b in called}


def _links_between_files(sources: dict[str, str]) -> set[tuple[str, str]]:
    graph = build_code_graph_from_sources(sources, events_by_path=_entries(sources))
    return {(graph.nodes[a], graph.nodes[b]) for a, b, _weight in graph.directed_edges}


VB = "{0} Function GetTotal(a As {1}) As {1}\n    {2}\nEnd Function\n\nPublic Sub WriteReport()\n    {3} GetTotal(1)\nEnd Sub\n"
VBA = VB.format("Private", "Long", "GetTotal = a", "Debug.Print")


@pytest.mark.parametrize(
    ("path", "source", "link"),
    [
        (
            "orders.ps1",
            "function Get-OrderTotal($Lines) {\n    $Lines.Count\n}\n\nfunction Write-Report($Lines) {\n    Get-OrderTotal -Lines $Lines\n}\n",
            ("Write-Report", "Get-OrderTotal"),
        ),
        ("build.cmd", "@echo off\n:build-all\ncall :copy-files\nexit /b\n\n:copy-files\necho copy\nexit /b\n", ("build-all", "copy-files")),
        ("Module1.bas", f'Attribute VB_Name = "Module1"\n{VBA}', ("sub:WriteReport", "function:GetTotal")),
        (
            "Orders.cls",
            f'VERSION 1.0 CLASS\nBEGIN\n  MultiUse = -1\nEND\nAttribute VB_Name = "Orders"\n{VBA}',
            ("sub:WriteReport", "function:GetTotal"),
        ),
        (
            "Orders.vb",
            "Module Orders\n" + VB.format("Private", "Integer", "Return a", "Console.WriteLine") + "End Module\n",
            ("Sub:WriteReport", "Function:GetTotal"),
        ),
        (
            "orders.prg",
            "FUNCTION GetTotal(a)\n   RETURN a\n\nPROCEDURE WriteReport\n   ? GetTotal(1)\n   RETURN\n",
            ("PROCEDURE:WriteReport", "FUNCTION:GetTotal"),
        ),
        (
            "ORDERS.cbl",
            "       PROCEDURE DIVISION.\n       MAIN-PARA.\n           PERFORM CALC-ORDER-TOTAL.\n           STOP RUN.\n       CALC-ORDER-TOTAL.\n           DISPLAY 'X'.\n",
            ("MAIN-PARA", "CALC-ORDER-TOTAL"),
        ),
        (
            "order.rb",
            "class Order\n  def valid?\n    true\n  end\n\n  def save!\n    raise unless valid?\n  end\nend\n",
            ("Order.save!", "Order.valid?"),
        ),
        ("orders.clj", "(ns orders)\n\n(defn get-total [a]\n  (inc a))\n\n(defn write-report [a]\n  (println (get-total a)))\n", ("write-report", "get-total")),
        ("orders.sh", "get-total() {\n  echo 1\n}\n\nwrite-report() {\n  get-total\n}\n", ("write-report", "get-total")),
        ("stunden.py", "def überstunden(a):\n    return a\n\n\ndef bericht(a):\n    return überstunden(a)\n", ("bericht", "überstunden")),
        ("stunden.js", "function 合計(a) {\n  return a;\n}\n\nfunction 表示(a) {\n  console.log(合計(a));\n}\n", ("表示", "合計")),
        (
            "Stunden.ps1",
            "function Get-Überstunden($a) {\n    $a\n}\n\nfunction Write-Bericht($a) {\n    Get-Überstunden $a\n}\n",
            ("Write-Bericht", "Get-Überstunden"),
        ),
    ],
)
def test_a_function_is_linked_to_the_one_it_calls(path: str, source: str, link: tuple[str, str]) -> None:
    assert _links({path: source}) == {tuple(f"{path}::{name}" for name in link)}


FORM = 'VERSION 5.00\nBegin VB.Form {0}\nEnd\nAttribute VB_Name = "{0}"\nPrivate Sub Form_Load()\n    Caption = "{0}"\nEnd Sub\n'


@pytest.mark.parametrize(
    "sources",
    [
        {"A.bas": f'Attribute VB_Name = "A"\n{VBA}', "B.bas": f'Attribute VB_Name = "B"\n{VBA}'},
        {"A.frm": FORM.format("A"), "B.frm": FORM.format("B")},
        {"a.ps1": "Function Write-Log($Text) {\n    $Text\n}\n", "b.ps1": "Function Write-Log($Text) {\n    Add-Content log.txt $Text\n}\n"},
        {"a.clj": "(defn get-total [a]\n  (inc a))\n", "b.clj": "(defn get-total [a]\n  (dec a))\n"},
    ],
    ids=["VBA", "VB6 form", "PowerShell", "Clojure"],
)
def test_a_function_of_that_name_in_another_file_is_another_one(sources: dict[str, str]) -> None:
    assert not {(a, b) for a, b in _links(sources) if a.split("::")[0] != b.split("::")[0]}


def test_both_halves_of_a_vb_class_are_linked() -> None:
    sources = {"Form1.vb": "Public Class Form1\nEnd Class\n", "Form1.Designer.vb": "Partial Public Class Form1\nEnd Class\n"}
    halves = ("Form1.vb::Class:Form1", "Form1.Designer.vb::Class:Form1")
    assert _links(sources) == {halves, halves[::-1]}


def test_a_name_with_a_hyphen_is_one_name_only_where_a_function_has_it() -> None:
    script = "class Order {\n    [int] $Total\n}\n\nfunction Get-Order {\n    1\n}\n\nfunction Write-Report {\n    Get-Order\n}\n"
    assert _links({"orders.ps1": script}) == {("orders.ps1::Write-Report", "orders.ps1::Get-Order")}
    sources = {"rest.py": "def rest(a):\n    return total()-tax()\\\n        -a\n\n\ndef less(a):\n    return total-tax\n", "total.py": "def total():\n    return 2\n\n\ndef tax():\n    return 1\n"}
    called = {("rest.py::rest", "total.py::total"), ("rest.py::rest", "total.py::tax"), ("rest.py::less", "total.py::total"), ("rest.py::less", "total.py::tax")}
    assert _links(sources) == called
    assert _links({**sources, "orders.ps1": script}) == called | {("orders.ps1::Write-Report", "orders.ps1::Get-Order")}


def test_a_key_of_a_file_format_is_no_function() -> None:
    sources = {"prism.eb": "name = 'prism'\nversion = '1.0'\n", "a.py": "def shown(name, version):\n    return name + version\n"}
    assert [entry.event_id for entry in _entries(sources)["prism.eb"]] == ["prism.eb::pkg:name", "prism.eb::pkg:version"]
    assert not _links(sources)


@pytest.mark.parametrize("letter", ["é", normalize("NFD", "é"), "合"], ids=["accent", "accent of its own", "Japanese"])
@pytest.mark.parametrize("suffix", [".py", ".js"])
def test_names_with_other_letters_are_linked_like_plain_ones(letter: str, suffix: str) -> None:
    if suffix == ".py":
        sources = {name: (PRISM / name).read_text(encoding="utf-8") for name in ("_tag_team_plan.py", "_workers.py", "_plain_names.py")}
        letter = normalize("NFC", letter)  # Python itself joins the two
    else:
        sources = {
            "a.js": "function load_all(x) {\n  return x;\n}\n\nfunction show_all(x) {\n  load_all(x);\n}\n\nclass Own_orders {\n  go(x) {\n    show_all(x);\n  }\n}\n",
            "b.js": "function load_all(x) {\n  return x + 1;\n}\n\nfunction sum_all(x) {\n  return load_all(x) + new Own_orders().go(x);\n}\n",
        }
    names = {name for source in sources.values() for name in re.findall(r"^ *(?:def|class|function) (_?\w+_\w+)", source, re.MULTILINE)}
    assert len(names) > 3
    name_rx = re.compile(rf"(?<!\w)(?:{'|'.join(names)})(?!\w)")
    twins = {path: name_rx.sub(lambda m: f"{m[0]}_{letter}", source) for path, source in sources.items()}
    plain, other = _links({path: name_rx.sub(r"\g<0>_e", source) for path, source in sources.items()}), _links(twins)
    assert {(a.replace(letter, "e"), b.replace(letter, "e")) for a, b in other} == plain
    assert len(plain) > 2


def test_a_plain_name_beside_another_sign_is_still_found() -> None:
    sources = {"a.py": 'def get_total():\n    return 1\n\n\ndef shown():\n    print("»get_total«")\n'}
    assert _links(sources) == {("a.py::shown", "a.py::get_total")}


PS_TOTAL, BAS_TOTAL = "function {0}($x) {{\n    $x\n}}\n", "Public Function {0}(x)\n    {0} = x\nEnd Function\n"


def _calls(suffix: str, function: str, line: str) -> bool:
    """Whether ``line`` in one file calls ``function`` in another."""
    if suffix == ".ps1":
        sources = {"a.ps1": PS_TOTAL.format(function), "b.ps1": f"function Show-All {{\n    {line}\n}}\n"}
    else:
        sources = {f"a{suffix}": BAS_TOTAL.format(function), f"b{suffix}": f"Sub ShowAll()\n    {line}\nEnd Sub\n"}
    links = _links(sources)
    assert links <= {(a, b) for a, b in links if a.startswith("b.") and b.startswith("a.") and b.endswith(function)}
    return bool(links)


@pytest.mark.parametrize(
    ("suffix", "function", "line"),
    [
        (".ps1", "Get-Total", "get-total 5"),
        (".ps1", "Get-Météo", "Get-météo 5"),
        (".ps1", "Get-Météo", "GET-MÉTÉO 5"),
        (".ps1", normalize("NFD", "Get-Météo"), normalize("NFD", "get-météo 5")),
        (".ps1", "Get-Οδός", "GET-ΟΔΌΣ 5"),
        (".ps1", "Get-Total", '"sum: $(get-total 5)"'),
        (".ps1", "Get-Total", "\"don't $(get-total 5)\""),
        (".ps1", "Total", "total 5"),
        (".ps1", "Total", "$x = total 5"),
        (".ps1", "Total", "$x | total"),
        (".ps1", "Total", "if (total) { 1 }"),
        (".ps1", "Total", "return total 5"),
        (".ps1", "ＦＯＯ", "ｆｏｏ 5"),
        *((suffix, name, line.format(name.upper())) for suffix in (".bas", ".vb", ".vbs") for name in ("Total", "Prüfsumme")
          for line in ("y = {}(5)", "Call {}", "{} 5", "If y Then {} 5")),
    ],
)
def test_powershell_and_vb_find_a_function_in_any_letter_case(suffix: str, function: str, line: str) -> None:
    assert _calls(suffix, function, line)


@pytest.mark.parametrize(
    ("suffix", "function", "line"),
    [
        (".ps1", "Get-Total", "# get-total"),
        (".ps1", "Get-Total", "<# get-total #> 5"),
        (".ps1", "Get-Total", "$s = 'get-total'"),
        (".ps1", "Get-Total", "Get-Total! 5"),
        (".ps1", "Get-Total", "& .\\get-total; tool --get-total"),
        (".ps1", "Total", "$total = $x.total; -total; 'total'"),
        (".ps1", "Total", "@{ total = 5 }"),
        (".ps1", "Total", "C:\\tools\\total.exe; total.exe 5"),
        (".ps1", "Foo", "ｆｏｏ 5"),  # full-width letters are other letters
        (".ps1", "Get-Maße", "Get-MASSE 5"),
        (".vb", "Cafe", "Cafe\u0301 = 42"),
        *((suffix, "Total", line) for suffix in (".bas", ".vb", ".vbs")
          for line in ("' total(5)", 'y = "total(5)"', "Dim total(5)", "total = 5", "total.Text = 5")),
    ],
)
def test_another_letter_case_counts_only_in_a_call(suffix: str, function: str, line: str) -> None:
    assert not _calls(suffix, function, line)


def test_a_function_of_the_same_file_comes_first_in_any_letter_case() -> None:
    other = {"a.ps1": PS_TOTAL.format("Get-Total")}
    for call in ("Get-Total", "get-total", "GET-TOTAL"):
        own = f"function get-total($x) {{\n    $x\n}}\n\nfunction Show-All {{\n    {call} 5\n}}\n"
        assert _links({**other, "b.ps1": own}) == {("b.ps1::Show-All", "b.ps1::get-total")}
    again = "function get-total($x) {\n    Get-Total ($x - 1)\n}\n"  # it calls itself
    assert not _links({**other, "b.ps1": again})
    # `param` is no function, and Python tells `Rate` from `rate`
    assert not _links({"a.ps1": "param ( )\n5\n", "b.ps1": "function Show-All {\n    Param\n    ($x)\n    5\n}\n"})
    assert not _links({"a.py": "def Rate(x):\n    return x\n", "b.py": "def pay():\n    return rate(5)\n"})


def test_to_python_full_width_letters_are_plain_ones() -> None:
    sources = {"a.py": "def ｆｏｏ(x):\n    return x\n", "b.py": "def foo(x):\n    return -x\n", "c.py": "def pay(x):\n    return ｆｏｏ(x)\n"}
    assert _links(sources) == {("c.py::pay", "a.py::foo"), ("c.py::pay", "b.py::foo")}


@pytest.mark.parametrize("line", ["from .helper import rate", "from pkg.helper import rate", "from . import helper"])
@pytest.mark.parametrize("suffix", [".py", ".pyw"])
def test_a_windows_path_is_found_like_any_other(line: str, suffix: str) -> None:
    def links(sep: str) -> tuple[dict, dict]:
        call = "helper.rate(x)" if line.endswith("helper") else "rate(x)"
        sources = {
            f"pkg{sep}helper{suffix}": "def rate(x):\n    return x\n",
            f"pkg{sep}main{suffix}": f"{line}\n\n\ndef twice(x):\n    return 2 * x\n\n\ndef pay(x):\n    return twice({call})\n",
            f"lib{sep}helper{suffix}": "def rate(x):\n    return -x\n",
        }
        entries = [entry for found in _entries(sources).values() for entry in found]
        return extract_ast_seam_edges(entries, sources)

    called, callers = links("/")
    assert {target for target, _why in called[f"pkg/main{suffix}::pay"]} == {f"pkg/helper{suffix}::rate", f"pkg/main{suffix}::twice"}
    assert {caller for caller, _why in callers[f"pkg/helper{suffix}::rate"]} == {f"pkg/main{suffix}::pay"}
    for plain, windows in zip((called, callers), links("\\")):
        assert {a.replace("\\", "/"): [(b.replace("\\", "/"), why) for b, why in found] for a, found in windows.items()} == plain


def test_qualified_vb_calls_combining_mark_speed_and_windows_dot_drive_seams() -> None:
    import time
    from prism._plain_names import calls_in_one_case

    # Combining-mark runs must scan linearly (not O(N^2)) in PowerShell/VB
    t0 = time.perf_counter()
    assert list(calls_in_one_case("$a" + "\u0301" * 4_000, "powershell")) == []
    assert time.perf_counter() - t0 < 0.5

    # Explicit module-qualified VB calls reach the external target even when a same-file or self-named sub exists,
    # while `Me.` stays scoped to the same-file sub.
    vb_sources = {
        "First.vb": (
            "Sub Helper()\nEnd Sub\n\n"
            "Sub RunTask()\n    Second.runtask()\n    Second.HELPER()\nEnd Sub\n\n"
            "Sub LocalTask()\n    Me.HELPER()\nEnd Sub\n"
        ),
        "Second.vb": "Sub HELPER()\nEnd Sub\n\nSub runtask()\nEnd Sub\n",
    }
    assert _links(vb_sources) == {
        ("First.vb::Sub:RunTask", "Second.vb::Sub:HELPER"),
        ("First.vb::Sub:RunTask", "Second.vb::Sub:runtask"),
        ("First.vb::Sub:LocalTask", "First.vb::Sub:Helper"),
    }

    # Leading `.\` prefers `.py` over `.pyw`, and mixed Windows drive-letter case still links
    dot_sources = {
        r".\pkg\caller.py": "from .target import rate\n\ndef pay():\n    return rate()\n",
        r".\pkg\target.py": "def rate():\n    return 1\n",
        r"pkg\target.pyw": "def rate():\n    return 2\n",
    }
    dot_entries = [e for found in _entries(dot_sources).values() for e in found]
    dot_out, _ = extract_ast_seam_edges(dot_entries, dot_sources)
    assert {dst for dst, _ in dot_out[r".\pkg\caller.py::pay"]} == {r".\pkg\target.py::rate"}

    drive_sources = {
        r"C:\pkg\caller.py": "from .target import rate\n\ndef pay():\n    return rate()\n",
        r"c:\pkg\target.py": "def rate():\n    return 1\n",
    }
    drive_entries = [e for found in _entries(drive_sources).values() for e in found]
    drive_out, _ = extract_ast_seam_edges(drive_entries, drive_sources)
    assert {dst for dst, _ in drive_out[r"C:\pkg\caller.py::pay"]} == {r"c:\pkg\target.py::rate"}


@pytest.mark.parametrize("module", ["overtime", "überstunden"])
def test_a_private_function_is_linked_where_its_module_is_imported(module: str) -> None:
    sources = {f"{module}.py": "def _rate():\n    return 2\n", "a.py": f"from {module} import _rate\n\n\ndef pay():\n    return _rate()\n", "b.py": "def other():\n    return _rate()\n"}
    assert _links(sources) == {(f"a.py::{place}", f"{module}.py::_rate") for place in ("imports", "pay")}


def test_files_with_module_exports_are_not_linked_by_it() -> None:
    sources = {
        "pay.js": "function rate(x) {\n  return x\n}\n\nmodule.exports = function (x) {\n  return rate(x)\n}\n",
        "mail.js": "module.exports = async (x) => {\n  return x\n}\n",
        "stock.js": "exports.count = function (x) {\n  return x\n}\n",
    }
    assert _links(sources) == {("pay.js::module.exports", "pay.js::rate")}
    assert not _links_between_files(sources)
    sym_graph = _build_symbol_graph(sources, _entries(sources))
    assert {(sym_graph.nodes[a], sym_graph.nodes[b]) for a, b, _w in sym_graph.directed_edges} == {
        ("pay.js::module.exports", "pay.js::rate")
    }
    python = "class module:\n    def exports(self):\n        return 1\n\n\ndef go():\n    return module().exports()\n"
    assert ("a.py::go", "a.py::module.exports") in _links({"a.py": python})


def test_an_at_sign_in_a_folder_changes_nothing() -> None:
    sources = {"lib/a.kt": "fun load(x: Int) = x\n", "lib/b.kt": "fun load(x: Int) = other.load(x)\n"}
    moved = {f"@{path}": source for path, source in sources.items()}
    assert _links(sources)
    assert _links(moved) == {(f"@{a}", f"@{b}") for a, b in _links(sources)}


@pytest.mark.parametrize(
    ("sources", "link"),
    [
        (
            {"orders.ps1": "function Get-OrderTotal {\n    1\n}\n", "mail.ps1": "function Send-Orders {\n    Get-OrderTotal\n}\n"},
            ("mail.ps1", "orders.ps1"),
        ),
        ({"Module1.bas": VBA, "Module2.bas": "Sub Mail()\n    Debug.Print GetTotal(2)\nEnd Sub\n"}, ("Module2.bas", "Module1.bas")),
        ({"orders.js": "function 合計(a) {\n  return a;\n}\n", "mail.js": "function send(a) {\n  合計(a);\n}\n"}, ("mail.js", "orders.js")),
        ({"orders.js": "function getTotal(a) {\n  return a;\n}\n", "mail.js": "// für alle\nfunction send(a) {\n  getTotal(a);\n}\n"}, ("mail.js", "orders.js")),
    ],
    ids=["PowerShell", "VBA", "Japanese", "an accent elsewhere"],
)
def test_xray_links_files_by_such_names(sources: dict[str, str], link: tuple[str, str]) -> None:
    assert _links_between_files(sources) == {link}
    graph = _build_symbol_graph(sources, _entries(sources))
    links = {(graph.nodes[a].split("::")[0], graph.nodes[b].split("::")[0]) for a, b, _weight in graph.directed_edges}
    assert {(a, b) for a, b in links if a != b} == {link}


@pytest.mark.parametrize("name", ["Overtime", "Überstunden", "合計"])
@pytest.mark.parametrize("line", ["import type {{ {0} }} from './types';", "import {{ type {0} }} from './types';"])
def test_xray_sees_that_only_a_type_is_imported(name: str, line: str) -> None:
    sources = {"types.ts": f"export interface {name} {{\n  hours: number;\n}}\n", "a.ts": f"{line.format(name)}\n\nexport function show(a: {name}) {{\n  return a;\n}}\n"}
    assert not _links_between_files(sources)
    assert _links_between_files({**sources, "a.ts": sources["a.ts"].replace("type ", "")}) == {("a.ts", "types.ts")}
    passed_on = {**sources, "index.ts": f"export type {{ {name} }} from './types';\n", "a.ts": sources["a.ts"].replace("./types", "./index")}
    assert not _links_between_files(passed_on)


def test_combining_marks_in_signed_names_and_python_nfd() -> None:
    hi_ps = "function Get-हिंदी($a) {\n    $a\n}\n\nfunction Write-Report($a) {\n    Get-हिंदी $a\n}\n"
    assert _links({"hi.ps1": hi_ps}) == {("hi.ps1::Write-Report", "hi.ps1::Get-हिंदी")}

    nfd_ps = normalize("NFD", "Get-Überstunden")
    ps = f"function {nfd_ps}($a) {{\n    $a\n}}\n\nfunction Write-Bericht($a) {{\n    {nfd_ps} $a\n}}\n"
    assert _links({"nfd.ps1": ps}) == {("nfd.ps1::Write-Bericht", f"nfd.ps1::{nfd_ps}")}

    cafe_nfd = normalize("NFD", "Get-Café")
    prefix_ps = f"function Get-Cafe($a) {{\n    $a\n}}\n\nfunction Write-Report($a) {{\n    {cafe_nfd} $a\n}}\n"
    assert not _links({"p.ps1": prefix_ps})

    rb = "class Order\n  def हिंदी?\n    true\n  end\n\n  def save!\n    raise unless हिंदी?\n  end\nend\n"
    assert _links({"order.rb": rb}) == {("order.rb::Order.save!", "order.rb::Order.हिंदी?")}

    nfd_py = normalize("NFD", "café")
    py = f"def {nfd_py}():\n    return 1\n\n\ndef run():\n    return {nfd_py}()\n"
    assert _links({"a.py": py}) == {("a.py::run", "a.py::café")}


def test_signed_names_do_not_hijack_operators_or_other_languages() -> None:
    rb = "class Order\n  def save\n    1\n  end\n\n  def save!\n    2\n  end\n\n  def run\n    return if save!=nil || save!!\n  end\nend\n"
    assert _links({"order.rb": rb}) == {("order.rb::Order.run", "order.rb::Order.save")}

    poly_js = {
        "order.rb": "class Order\n  def ready?\n    true\n  end\nend\n",
        "a.js": "function ready() {\n  return 1;\n}\n\nfunction caller() {\n  return ready?.() || (ready? 1 : 0);\n}\n",
    }
    assert _links(poly_js) == {("a.js::caller", "a.js::ready")}
    assert not _links_between_files(poly_js)

    poly_py = {
        "a.ps1": "function total-count {\n    1\n}\n",
        "b.py": "def total():\n    return 2\n\n\ndef count():\n    return 1\n\n\ndef diff():\n    return total-count\n",
    }
    assert _links(poly_py) == {("b.py::diff", "b.py::total"), ("b.py::diff", "b.py::count")}
    assert not _links_between_files(poly_py)
