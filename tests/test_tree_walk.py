"""The defect scan goes over the same trees dozens of times. Its walk is remembered, and must stay the one of ``ast``."""
from __future__ import annotations

import ast
from collections import Counter
import gc
from pathlib import Path
import weakref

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
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        tree = ast.parse("def pay(hours):\n    return only_in_this_test + hours\n" * 5)
        refs = [
            weakref.ref(n)
            for n in _tree_walk.walk(tree)
            if isinstance(n, ast.Name) and n.id == "only_in_this_test"
        ]
        for node in _tree_walk.walk(tree):
            list(_tree_walk.walk(node))
        assert len(refs) == 5 and all(r() is not None for r in refs)
        del tree, node
        assert all(r() is None for r in refs)
    finally:
        if was_enabled:
            gc.enable()


def test_singletons_are_not_mutated_and_readonly_nodes_still_walk() -> None:
    tree = ast.parse("x = a + b")
    for node in _tree_walk.walk(tree):
        list(_tree_walk.walk(node))

    load_ctx = tree.body[0].value.left.ctx  # type: ignore[attr-defined]
    add_op = tree.body[0].value.op  # type: ignore[attr-defined]
    assert not hasattr(load_ctx, "_prism_children") and not hasattr(load_ctx, "_prism_below")
    assert not hasattr(add_op, "_prism_children") and not hasattr(add_op, "_prism_below")

    class _ReadOnly(ast.AST):
        _fields = ("child",)

        def __init__(self, child: ast.AST) -> None:
            object.__setattr__(self, "child", child)

        def __setattr__(self, name: str, value: object) -> None:
            raise AttributeError("read-only")

    leaf = ast.Constant(1)
    readonly = _ReadOnly(leaf)
    assert list(_tree_walk.iter_child_nodes(readonly)) == [leaf]
    assert list(_tree_walk.walk(readonly)) == [readonly, leaf]
