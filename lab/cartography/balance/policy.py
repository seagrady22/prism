"""One choice per request. Feedback consists of that choice's elapsed CPU only."""
from __future__ import annotations

from collections import OrderedDict
from itertools import combinations
from time import process_time_ns

from prism.ac.syntax import _identity
from ..gaps import search
from ..question_sets import plan

ARMS = ("scan", "fixed", "adaptive")


class History:
    """Discount older costs and periodically revisit a neglected alternative."""
    def __init__(self, refresh=24):
        self.refresh = refresh
        self.since = [0, 0, 0]
        self.cost = [None, None, None]

    def choose(self):
        if None in self.cost:
            return self.cost.index(None)
        if max(self.since) >= self.refresh:
            return self.since.index(max(self.since))
        return self.cost.index(min(self.cost))

    def observe(self, arm, elapsed, rate=None):
        old = self.cost[arm]
        # An old price can trap us on the wrong method after a sudden drop.
        if old is None or self.since[arm] >= self.refresh:
            self.cost[arm] = elapsed
        else:
            self.cost[arm] = (3*old+elapsed)/4
        for i in range(len(self.since)):
            self.since[i] = 0 if i == arm else min(self.refresh, self.since[i]+1)


class Paced(History):
    """Back off repeated probes, but reopen choices when answers get cheaper."""
    def __init__(self, refresh=24):
        super().__init__(refresh)
        self.wait = [refresh]*3
        self.rates = [None]*3

    def choose(self):
        if None in self.cost:
            return self.cost.index(None)
        for i in range(3):
            if self.since[i] >= self.wait[i]:
                return i
        return self.cost.index(min(self.cost))

    def observe(self, arm, elapsed, rate):
        old = self.cost[arm]
        stale = self.since[arm] >= self.wait[arm]
        rate_before = self.rates[arm]
        # Resolution includes following the tree and collecting outputs.
        # Compare like methods so different bookkeeping is not a price signal.
        discount = rate_before is not None and 2*rate < rate_before and not stale
        self.rates[arm] = rate
        self.cost[arm] = elapsed if old is None or stale or discount else (3*old+elapsed)/4
        if discount:
            self.wait = [self.refresh]*3
            self.since = [self.refresh]*3
        elif stale and old is not None and self.cost[arm] > min(self.cost):
            self.wait[arm] = min(16*self.refresh, 2*self.wait[arm])
        else:
            self.wait[arm] = self.refresh
        for i in range(3):
            self.since[i] = 0 if i == arm else min(self.wait[i], self.since[i]+1)


class Selector:
    """The table depends on the public request and grid, never the missing count."""
    def __init__(self, limit=32, refresh=24, history=History):
        self.history = history
        self.contexts = OrderedDict()
        self.limit = limit
        self.refresh = refresh

    def choose(self, gaps, records):
        key = (gaps.bit_length(), records)
        if key not in self.contexts:
            if len(self.contexts) >= self.limit:
                self.contexts.popitem(last=False)
            self.contexts[key] = self.history(self.refresh)
        self.contexts.move_to_end(key)
        state = self.contexts[key]
        return state.choose(), state


def compile_masks(axes, points):
    """Same vocabulary as gaps.search.predicates, grouped by distinct thresholds."""
    universe = (1 << len(points))-1
    masks = {0}
    def add(values, compare=False):
        groups = {}
        for i, v in enumerate(values):
            groups[v] = groups.get(v, 0) | (1 << i)
        if compare:
            groups.setdefault(0, 0)  # Include direct comparisons of the two fields.
        lower = 0
        for v, equal in sorted(groups.items()):
            upper = lower | equal
            masks.update((equal, lower, upper, universe^equal, universe^lower, universe^upper))
            lower = upper
    numeric = [k for k, values in axes.items() if search.numeric(values)]
    for k in numeric:
        add(x[k] for x in points)
    for a, b in combinations(numeric, 2):
        add(x[a]+x[b] for x in points)
        add((x[a]-x[b] for x in points), compare=True)
    return masks


class Engine:
    """Bound historical state. Only a finite declared grid enters each request."""
    def __init__(self, method="online", max_grids=8, refresh=24):
        if method not in (*ARMS, "online", "periodic"):
            raise ValueError("unknown method")
        self.method = method
        self.grids = OrderedDict()
        self.max_grids = max_grids
        self.selector = Selector(refresh=refresh, history=Paced if method == "online" else History)

    def solve(self, visible, lookup, *, records, closed=False):
        # AC distinguishes false from 0 and true from 1. Preserve that
        # distinction both within a grid and when reusing cached grids.
        rows = [_identity(row["inputs"]) for row in visible]
        columns = {name: set() for name, _, _ in rows[0]}
        for row in rows:
            for name, kind, value in row:
                columns[name].add((kind, value))
        levels = tuple((name, tuple(sorted(values))) for name, values in columns.items())
        if levels not in self.grids:
            if len(self.grids) >= self.max_grids:
                self.grids.popitem(last=False)
            axes = {name: [v for _, v in values] for name, values in levels}
            grid = search.grid(axes)
            self.grids[levels] = [grid, {_identity(x): 1 << i for i, x in enumerate(grid)}, None, axes]
        self.grids.move_to_end(levels)
        entry = self.grids[levels]
        grid, ids, masks, axes = entry
        gaps = (1 << len(grid))-1
        for row in rows:
            gaps &= ~ids[row]
        state = None
        count = gaps.bit_count()
        # Unknown exceptions require direct observation. Decline expensive
        # enumeration on oversized problems, even if the language is closed.
        if not closed or not count or len(grid)>512 or len(axes)>6:
            arm = 0
        elif self.method in ("online", "periodic"):
            arm, state = self.selector.choose(count, records)
        else:
            arm = ARMS.index(self.method)
        requested = arm
        if arm and masks is None:
            entry[2] = masks = compile_masks(axes, grid)
        # The outer benchmark charges all preparation and selection time.
        # The predictor uses recurring costs only, excluding one-time setup.
        if state:
            start = process_time_ns()
        policy = None
        if arm:
            possible = tuple(sorted({m for m in masks if m & ~gaps == 0} | {gaps}))
            p = plan.Problem(grid, gaps, possible)
            if len(possible)>32 or (count>14 and len(plan.columns(p))>14):
                arm = 0
            else:
                policy = plan.minimum(p) if arm == 1 else plan.adaptive(p)
        else:
            p = plan.Problem(grid, gaps, ())
        if self.method == "online" and state:
            resolution = process_time_ns()
        result = plan.resolve(p, policy, lookup, payloads=records)
        if state:
            # A declined plan pays for trying it plus the fallback scan.
            end = process_time_ns()
            rate = ((end-resolution)/max(1, result["fetched"].bit_count())
                    if self.method == "online" else None)
            state.observe(requested, end-start, rate)
        return ARMS[arm], result
