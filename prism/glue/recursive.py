"""Discover minimal missing Boolean combinations in a tree of aligned observations."""
from __future__ import annotations

from .planner import _fields, _label


def _read(request):
    _fields(request, ("family", "revision", "events", "leaves"))
    events, leaves = request["events"], request["leaves"]
    if (not isinstance(events, list) or not 1 <= len(events) <= 4096
            or len({_label(e) for e in events}) != len(events)):
        raise ValueError("expected 1 to 4096 distinct event IDs")
    if not isinstance(leaves, list) or not 2 <= len(leaves) <= 12:
        raise ValueError("expected 2 to 12 Boolean leaves")
    names, columns, errors = [], [], {}
    for leaf in leaves:
        _fields(leaf, ("name", "observed", "predicted"))
        name = _label(leaf["name"])
        if name in names:
            raise ValueError("duplicate leaf name")
        for k in ("observed", "predicted"):
            v = leaf[k]
            if not isinstance(v, str) or len(v) != len(events) or set(v) - {"0", "1"}:
                raise ValueError("expected one binary digit per event")
        names.append(name)
        value = int(leaf["observed"][::-1], 2)
        columns.append(value)
        errors[name] = (value ^ int(leaf["predicted"][::-1], 2)).bit_count()
    scope = (_label(request["family"]), _label(request["revision"]), tuple(names))
    return scope, tuple(events), tuple(columns), errors


def _bits(mask):
    while mask:
        bit = mask & -mask
        yield bit
        mask ^= bit


def _views(support):
    # Literal 2*i means leaf i is false. Literal 2*i+1 means true.
    # Removing one literal from a supported view always leaves a supported view.
    return [(p, mask, tuple(support[p ^ b] for b in _bits(p)))
            for p, mask in support.items() if p]


def _scan(left, right, work):
    work["comparisons"] += len(left)*len(right)
    for p, a, relax_a in left:
        for q, b, relax_b in right:
            if not a & b and all(m & b for m in relax_a) and all(m & a for m in relax_b):
                yield p | q


def _rotate(left, right, work):
    # Choose the query side with fewer relaxed views to consider.
    if sum(len(v[2]) for v in left) > sum(len(v[2]) for v in right):
        left, right = right, left
        work["swaps"] += 1
    work["indexes"] += 1
    # One bit per indexed perspective. Each event points to all its views.
    index = {}
    for j, (_, mask, _) in enumerate(right):
        flag = 1 << j
        for event in _bits(mask):
            index[event] = index.get(event, 0) | flag
    covered = {}

    def cover(mask):
        if mask not in covered:
            hits = 0
            for event in _bits(mask):
                hits |= index.get(event, 0)
            covered[mask] = hits
        return covered[mask]

    full = (1 << len(right))-1
    for p, a, relax_a in left:
        choices = full ^ cover(a)
        for m in relax_a:
            if not choices:
                break
            choices &= cover(m)
        work["comparisons"] += choices.bit_count()
        for bit in _bits(choices):
            q, _, relax_b = right[bit.bit_length()-1]
            if all(m & a for m in relax_b):
                yield p | q


def _auto(left, right, work):
    # Approximate four bit operations per index visit. This proxy ignores
    # mask widths, dictionary costs, early exits and repeated coverage hits.
    visits = sum(mask.bit_count() for side in (left, right) for _, mask, _ in side)
    if 4*visits < len(left)*len(right):
        return _rotate(left, right, work)
    work["scans"] += 1
    return _scan(left, right, work)


def _describe(pattern, names):
    return {names[(bit.bit_length()-1)//2]: (bit.bit_length()-1) % 2 for bit in _bits(pattern)}


class RecursiveGlue:
    """One aligned stream. Keep the previous claims and at most one tree of summaries.

    Use independent instances for concurrent streams. The cache contains event
    masks and should be protected like the underlying data.
    """

    def __init__(self, *, rotate=True, memoize=True):
        if (type(rotate) is not bool and rotate != "auto") or type(memoize) is not bool:
            raise ValueError("expected Boolean rotation or 'auto' and Boolean memoization")
        self._rotate = rotate
        self._memoize = memoize
        self.clear()

    def clear(self):
        self._scope = None
        self._events = ()
        self._previous = ()
        self._cache = {}

    def observe(self, request: dict) -> dict:
        scope, events, columns, errors = _read(request)
        names = scope[2]
        same = scope == self._scope
        aligned = same and events == self._events
        cache = self._cache.copy() if self._memoize and aligned else {}
        full = (1 << len(events))-1
        work = dict(built=0, reused=0, comparisons=0, indexes=0, swaps=0)
        search = _rotate if self._rotate else _scan
        if self._rotate == "auto":
            work["scans"] = 0
            search = _auto

        def visit(start, end):
            key = (start, end)
            signature = columns[start:end]
            if key in cache and cache[key][0] == signature:
                work["reused"] += 2*(end-start)-1
                return cache[key][1]
            work["built"] += 1
            if end-start == 1:
                level = 0
                support = {0: full}
                gaps = []
                for y, mask in enumerate((full ^ columns[start], columns[start])):
                    p = 1 << (2*start+y)
                    if mask:
                        support[p] = mask
                    else:
                        gaps.append((0, p))
            else:
                mid = (start+end)//2
                lh, ls, lg = visit(start, mid)
                rh, rs, rg = visit(mid, end)
                level = 1+max(lh, rh)
                gaps = lg + rg
                gaps.extend((level, p) for p in search(_views(ls), _views(rs), work))
                support = {}
                if end-start < len(names):
                    # Include the empty projection of either child. Ancestors
                    # need all supported views, even those without local gaps.
                    for p, a in ls.items():
                        for q, b in rs.items():
                            if a & b:
                                support[p | q] = a & b
            result = (level, support, gaps)
            if self._memoize:
                cache[key] = (signature, result)
            return result

        height, _, gaps = visit(0, len(names))
        candidates = sorted(gaps)
        present = {p for _, p in candidates}
        refuted = []
        if same:
            for _, p in self._previous:
                if p in present:
                    continue
                mask = full
                for bit in _bits(p):
                    pos = bit.bit_length()-1
                    value = columns[pos//2]
                    mask &= value if pos % 2 else full ^ value
                if mask:
                    refuted.append(dict(values=_describe(p, names),
                                        event=events[(mask & -mask).bit_length()-1]))
        self._scope, self._events = scope, events
        self._previous, self._cache = candidates, cache
        return dict(height=height, events=len(events), errors=errors, work=work,
                    candidates=[dict(level=h, values=_describe(p, names)) for h, p in candidates],
                    refuted=refuted)


def recursive(request: dict) -> dict:
    """One-shot discovery with no retained history."""
    return RecursiveGlue(memoize=False).observe(request)
