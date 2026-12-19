"""Which file an `#include` names. It is looked up among the project's own files, never on the disk."""
from __future__ import annotations

from pathlib import Path

import pytest

from prism.eidophone import CodeGraph, build_code_graph, build_code_graph_from_sources


def _graphs(top: Path, files: dict[str, str]) -> list[CodeGraph]:
    for rel, text in files.items():
        (top / rel).parent.mkdir(parents=True, exist_ok=True)
        (top / rel).write_text(text, encoding="utf-8")
    return [build_code_graph(top), build_code_graph_from_sources(files)]


def _links(graph: CodeGraph) -> set[tuple[str, str]]:
    return {(graph.nodes[a], graph.nodes[b]) for a, b, _ in graph.directed_edges}


@pytest.mark.parametrize(
    ("line", "header"),
    [
        ('#include "../Common/Rates.h"', "Common/Rates.h"),
        ('#include "..\\Common\\Rates.h"', "Common/Rates.h"),
        ('#include "Common\\rates.h"', "Common/Rates.h"),
        ('#include "RATES.H"', "Common/Rates.h"),
        ('#include "StdAfx.h"', "App/stdafx.h"),
        ("#include <Common/Rates.h>", "Common/Rates.h"),
        (" #\tinclude <common\\rates.h>", "Common/Rates.h"),
        ('#include "Rates.hh"', "Common/Rates.hh"),
        ('#include "Rates.hxx"', "Common/Rates.hxx"),
        ('#include "Rates.inl"', "Common/Rates.inl"),
    ],
)
def test_an_include_is_found_however_a_windows_project_writes_it(line: str, header: str, tmp_path: Path) -> None:
    files = {"App/main.cpp": f"#pragma once\n\n{line}\nint main() {{ return 0; }}\n", header: "int pay(int hours);\n", "Common/other.h": "int other();\n"}
    for graph in _graphs(tmp_path, files):
        assert _links(graph) == {("App/main.cpp", header)}


def test_several_headers_of_one_name(tmp_path: Path) -> None:
    files = {
        "AppA/stdafx.h": "int a();\n",
        "AppB/stdafx.h": "int b();\n",
        "AppA/Dialogs/Pay.cpp": '#include "stdafx.h"\n',
        "AppB/Main.cpp": '#include "StdAfx.h"\n',
        "Lib/Any.cpp": '#include "stdafx.h"\n',  # it could be either
        "include/pay/rates.h": '#include "rates.h"\n',  # not itself
        "old/rates.h": "int old();\n",
        "Lib/Pay.cpp": '#include "Pay\\Rates.h"\n',
        "Lib/Old.cpp": '#include "../../old/rates.h"\n',  # `..` leads out of the folder that Prism was given
    }
    for graph in _graphs(tmp_path, files):
        assert _links(graph) == {
            ("AppA/Dialogs/Pay.cpp", "AppA/stdafx.h"),
            ("AppB/Main.cpp", "AppB/stdafx.h"),
            ("include/pay/rates.h", "old/rates.h"),
            ("Lib/Pay.cpp", "include/pay/rates.h"),
            ("Lib/Old.cpp", "old/rates.h"),
        }


def test_two_headers_that_differ_only_in_case() -> None:
    files = {"a.c": '#include "rates.h"\n', "b.c": '#include "Rates.h"\n', "c.c": '#include "RATES.h"\n', "rates.h": "", "Rates.h": ""}
    assert _links(build_code_graph_from_sources(files)) == {("a.c", "rates.h"), ("b.c", "Rates.h")}


def test_the_headers_of_the_system_are_not_the_projects(tmp_path: Path) -> None:
    files = {"main.c": "#include <string.h>\n#include <sys/types.h>\n", "util/string.h": "int s();\n", "util/types.h": "int t();\n", "string.h": "int u();\n"}
    for graph in _graphs(tmp_path, files):
        assert _links(graph) == set()


def test_no_path_in_the_source_is_asked_of_the_disk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows would sign in to `server` when it is asked for a file there."""
    named = ["\\\\server\\share\\a.h", "//server/share/b.h", "C:\\Windows\\c.h", "/etc/d.h", "../../../e.h"]
    real, asked = Path.resolve, []

    def resolve(path: Path, strict: bool = False) -> Path:
        if path != tmp_path and tmp_path not in path.parents or ".." in path.parts:
            asked.append(path)
            return path
        return real(path, strict)

    monkeypatch.setattr(Path, "resolve", resolve)
    files = {
        "src/main.c": "".join(f'#include "{path}"\n#include <{path}>\n' for path in named)
        + '#include "\\\\server\\share\\rates.h"\n#include "C:\\Windows\\rates.h"\n#include "/etc/rates.h"\n',
        "src/rates.h": "int pay();\n",
    }
    for graph in _graphs(tmp_path, files):
        assert len(graph.nodes) == 2
        assert _links(graph) == set()
    assert asked == []


def test_include_edge_cases_mismatched_delimiters_hidden_dirs_case_suffix_and_rooted_keys() -> None:
    # Leading-slash source key must terminate cleanly (no infinite dirname("/") loop)
    assert _links(build_code_graph_from_sources({"/src/main.cpp": '#include "absent.h"\n'})) == set()
    # Mismatched delimiters do not match; bare CR line endings do match
    assert _links(
        build_code_graph_from_sources(
            {
                "bad.c": '#include "rates.h>\n#include <lib/rates.h"\n',
                "cr.c": '#pragma once\r#include "rates.h"\r',
                "lib/rates.h": "int r();\n",
            }
        )
    ) == {("cr.c", "lib/rates.h")}
    # Dot-prefixed folder names are preserved (no lstrip("./") corruption)
    assert _links(
        build_code_graph_from_sources(
            {
                "app/main.c": '#include <.hidden/rates.h>\n',
                "a/.hidden/rates.h": "int a();\n",
                "b/hidden/rates.h": "int b();\n",
            }
        )
    ) == {("app/main.c", "a/.hidden/rates.h")}
    # Exact-case suffix tie-breaking when two headers differ only in case
    assert _links(
        build_code_graph_from_sources(
            {
                "app/main.c": '#include <inc/Rates.h>\n',
                "a/inc/Rates.h": "int a();\n",
                "b/inc/rates.h": "int b();\n",
            }
        )
    ) == {("app/main.c", "a/inc/Rates.h")}
