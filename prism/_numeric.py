"""Zero-dependency stdlib-only numeric, graph, and entropy primitives for Prism lenses.

Leaf module: imports ONLY Python stdlib (``math``, ``typing``) so every analysis
lens (``bands``, ``binary_xray``, ``fingerprints``, ``fluor``, ``func_chem``,
``harmonics``, ``isomers``, ``kinetics``, ``psycho``, ``recursive``, ``resonance``,
``thermo``) can share exact validation, Tarjan SCC, edge normalization, and
Shannon entropy kernels with zero cycles.
"""
from __future__ import annotations

import math
from typing import Any, Iterable, Mapping, Sequence

__all__ = [
    "require_finite_float",
    "require_finite_nonneg",
    "try_finite_float",
    "is_finite_nonneg",
    "is_finite_pos",
    "normalize_edges",
    "tarjan_sccs",
    "shannon_entropy_counts",
]


def require_finite_float(val: Any, *, label: str = "value") -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{label} must be finite numeric, got {type(val).__name__}")
    try:
        fv = float(val)
    except OverflowError as exc:
        raise ValueError(f"{label} overflows float") from exc
    if not math.isfinite(fv):
        raise ValueError(f"{label} must be finite, got {val!r}")
    return fv


def require_finite_nonneg(val: Any, *, label: str = "value") -> float:
    fv = require_finite_float(val, label=label)
    if fv < 0.0:
        raise ValueError(f"{label} must be >= 0, got {fv!r}")
    return fv


def try_finite_float(x: Any) -> float | None:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    try:
        v = float(x)
    except OverflowError:
        return None
    return v if math.isfinite(v) else None


def is_finite_nonneg(x: Any) -> bool:
    v = try_finite_float(x)
    return v is not None and v >= 0.0


def is_finite_pos(x: Any) -> bool:
    v = try_finite_float(x)
    return v is not None and v > 0.0


def normalize_edges(
    edges: Mapping[str, Iterable[str]],
    *,
    key_label: str = "edge key",
    neighbors_label: str = "neighbors",
    item_label: str = "str",
) -> dict[str, tuple[str, ...]]:
    """Materialize an adjacency mapping once (iterator-safe) and reject bare str/bytes values."""
    out: dict[str, tuple[str, ...]] = {}
    for src, dsts in edges.items():
        if not isinstance(src, str):
            raise ValueError(f"{key_label} must be str, got {type(src).__name__}")
        if dsts is None:
            out[src] = ()
            continue
        if isinstance(dsts, (str, bytes, bytearray)):
            raise ValueError(
                f"{neighbors_label} for {src!r} must be an iterable of {item_label}, not {type(dsts).__name__}"
            )
        mat: list[str] = []
        for d in dsts:
            if not isinstance(d, str):
                raise ValueError(f"neighbor of {src!r} must be str, got {type(d).__name__}")
            mat.append(d)
        out[src] = tuple(mat)
    return out


def tarjan_sccs(n: int, adj: Sequence[Sequence[int]]) -> list[list[int]]:
    """Iterative Tarjan SCC returning components in reverse topological order (sinks first)."""
    if n >= 64:
        from prism._native_loader import PRISM_OK, get_native_lib
        lib = get_native_lib()
        if lib is not None:
            import ctypes
            row_ptr = (ctypes.c_uint32 * (n + 1))()
            cols_list: list[int] = []
            valid_adj = True
            for u in range(n):
                row_ptr[u] = len(cols_list)
                for v in adj[u]:
                    if not (0 <= v < n):
                        valid_adj = False
                        break
                    cols_list.append(v)
                if not valid_adj:
                    break
            if valid_adj:
                row_ptr[n] = len(cols_list)
                col_idx = (ctypes.c_uint32 * max(1, len(cols_list)))(*cols_list) if cols_list else (ctypes.c_uint32 * 1)()
                out_nodes = (ctypes.c_uint32 * n)()
                out_offs = (ctypes.c_uint32 * (n + 1))()
                out_num = ctypes.c_size_t(0)
                if lib.prism_tarjan_sccs(n, row_ptr, col_idx, out_nodes, n, out_offs, n + 1, ctypes.byref(out_num)) == PRISM_OK:
                    return [
                        [int(out_nodes[k]) for k in range(out_offs[si], out_offs[si + 1])]
                        for si in range(out_num.value)
                    ]
    index = 0
    disc = [-1] * n
    low = [0] * n
    on_stack = [False] * n
    t_stack: list[int] = []
    sccs: list[list[int]] = []

    for start in range(n):
        if disc[start] != -1:
            continue
        call_stack: list[tuple[int, int]] = [(start, 0)]
        disc[start] = low[start] = index
        index += 1
        t_stack.append(start)
        on_stack[start] = True
        while call_stack:
            u, pos = call_stack[-1]
            nbs = adj[u]
            if pos < len(nbs):
                call_stack[-1] = (u, pos + 1)
                v = nbs[pos]
                if disc[v] == -1:
                    disc[v] = low[v] = index
                    index += 1
                    t_stack.append(v)
                    on_stack[v] = True
                    call_stack.append((v, 0))
                elif on_stack[v]:
                    if disc[v] < low[u]:
                        low[u] = disc[v]
            else:
                call_stack.pop()
                if call_stack:
                    p = call_stack[-1][0]
                    if low[u] < low[p]:
                        low[p] = low[u]
                if low[u] == disc[u]:
                    comp: list[int] = []
                    while True:
                        w = t_stack.pop()
                        on_stack[w] = False
                        comp.append(w)
                        if w == u:
                            break
                    sccs.append(comp)
    return sccs


def shannon_entropy_counts(counts: Mapping[Any, int]) -> float:
    """Exact unrounded Shannon entropy in bits over positive counts (0.0 if empty)."""
    tot = sum(v for v in counts.values() if v > 0)
    if tot <= 0:
        return 0.0
    return -sum((c / tot) * math.log2(c / tot) for c in counts.values() if c > 0)
