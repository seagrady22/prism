"""``ast.walk`` and ``ast.iter_child_nodes`` for a scan that goes over the same trees dozens of times.

Every non-leaf node remembers its children and all that lies below it, so only the first walk costs something.
The tree must be acyclic and must not be changed in between. Leaf nodes (including CPython's shared operator and
context singletons) have no fields and are never mutated. No node remembers itself, so there is no cycle, and
the memory goes when the tree goes.
"""
from __future__ import annotations

import ast
from collections.abc import Iterator
from itertools import chain


def iter_child_nodes(node: ast.AST) -> tuple[ast.AST, ...]:
    if not node._fields:
        return ()
    try:
        return node._prism_children  # type: ignore[attr-defined]
    except AttributeError:
        children = tuple(ast.iter_child_nodes(node))
        try:
            node._prism_children = children  # type: ignore[attr-defined]
        except (AttributeError, TypeError):
            pass
        return children


def walk(node: ast.AST) -> Iterator[ast.AST]:
    """The same nodes in the same order as ``ast.walk``."""
    if not node._fields:
        return iter((node,))
    try:
        below = node._prism_below  # type: ignore[attr-defined]
    except AttributeError:
        below = list(iter_child_nodes(node))
        for inner in below:  # it grows while this runs
            below.extend(iter_child_nodes(inner))
        try:
            node._prism_below = below  # type: ignore[attr-defined]
        except (AttributeError, TypeError):
            pass
    return chain((node,), below)
