"""The defect scan goes over the same trees dozens of times. Its walk is remembered, and must stay the one of ``ast``."""
from __future__ import annotations

import ast
from collections import Counter
import gc
from pathlib import Path

import pytest

from prism import _tree_walk
from prism.defects import scan_python_defects

SOURCE = (Path(_tree_walk.__file__).parent / "_defects_flow.py").read_text(encoding="utf-8")


def test_the_remembered_walk_is_the_one_of_ast(monkeypatch: pytest.MonkeyPatch) -> None:
    tree = ast.parse(SOURCE)
    every = list(ast.walk(tree))
    some = [(node, list(ast.walk(node)), list(ast.iter_child_nodes(node))) for node in every[::200]]
    assert list(_tree_walk.walk(tree)) == every  # nodes are equal only when they are the same one

    monkeypatch.setattr(ast, "iter_child_nodes", None)  # from here on all of it is remembered
    assert list(_tree_walk.walk(tree)) == every
    for node, below, children in some:
        assert list(_tree_walk.walk(node)) == below
        assert list(_tree_walk.iter_child_nodes(node)) == children


def test_the_scan_asks_a_node_for_its_children_only_once(monkeypatch: pytest.MonkeyPatch) -> None:
    ask, asked, kept = ast.iter_child_nodes, Counter(), []

    def counted(node: ast.AST):
        kept.append(node)  # so that no other node gets its id
        asked[id(node)] += 1
        return ask(node)

    monkeypatch.setattr(ast, "iter_child_nodes", counted)
    scan_python_defects({"pay.py": SOURCE})
    assert set(asked.values()) == {1}


def test_what_is_remembered_goes_away_with_the_tree() -> None:
    """The MCP server runs for days. It must not have to wait for the garbage collector here."""

    def left() -> int:
        return sum(isinstance(thing, ast.Name) and thing.id == "only_in_this_test" for thing in gc.get_objects())

    gc.disable()
    try:
        tree = ast.parse("def pay(hours):\n    return only_in_this_test + hours\n" * 5)
        for node in _tree_walk.walk(tree):
            list(_tree_walk.walk(node))
        assert left() == 5
        del tree, node
        assert left() == 0
    finally:
        gc.enable()
