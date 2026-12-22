"""A finite search that can interrupt itself for one distinguishing observation."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import chain

from ..gaps import search
from ..questions.ask import distance


@dataclass
class Work:
    generated: int = 0
    cells: int = 0
    inspected: int = 0
    distances: int = 0
    lookups: int = 0


class Space:
    """Cache only grid geometry and the tested prefix, never answers or decisions."""
    def __init__(self, levels):
        axes = dict(levels)
        self.points = search.grid(axes)
        self.ids = {search.key(x): i for i, x in enumerate(self.points)}
        self.prefix = []
        self.pending = search.predicates(axes, self.points)

    def _new(self, work):
        for expr, votes in self.pending:
            work.generated += 1
            work.cells += len(votes)
            mask = frozenset(i for i, allowed in enumerate(votes) if not allowed)
            self.prefix.append((expr, mask))
            yield expr, mask

    def stream(self, work):
        # A tuple iterator over the prefix would copy the cache on every lookup.
        # Exhaust it before extending, so a new item is never visited twice.
        return chain(self.prefix, self._new(work))


class Planner:
    def __init__(self, *, interrupt, reuse, reverse=False):
        self.interrupt = interrupt
        self.reuse = reuse
        self.reverse = reverse
        self.spaces = {}

    def run(self, rows, evidence, budget=2):
        if budget < 1:
            raise ValueError("positive question budget required")
        levels = tuple((k, tuple(v)) for k, v in search.axes_of(rows).items())
        if self.reverse:
            levels = levels[::-1]
        work = Work()
        source = self.spaces.get(levels)
        if source is None:
            source = Space(levels)
            if self.reuse:
                self.spaces[levels] = source
        visible = [r["inputs"] for r in rows]
        holes = frozenset(range(len(source.points))).difference(
            source.ids[search.key(x)] for x in visible)
        remaining = set(holes)
        log = []
        reasons = {}
        distances = {}
        stopped = None
        exhausted = False
        stream = source.stream(work)

        def ask(i):
            x = source.points[i]
            work.lookups += 1
            reply = evidence(x)
            if reply not in ("observed", "excluded", "unspecified"):
                raise ValueError("unknown reply")
            log.append(dict(inputs=x, response=reply, inspected=work.inspected))
            remaining.remove(i)
            return reply

        def rank(i):
            if i not in distances:
                distances[i] = distance(source.points[i], visible)
                work.distances += 1
            return distances[i], search.key(source.points[i])

        def best():
            # Equivalent tests cast only one vote. The all-accepting and
            # strict table explanations have constant votes across all holes.
            scores = {i: sum(i in m for m in reasons) for i in remaining}
            low = min(scores.values())
            ties = [i for i in remaining if scores[i] == low]
            return ties[0] if len(ties) == 1 else min(ties, key=rank)

        while remaining and len(log) < budget:
            pick = None
            if not exhausted:
                for expr, mask in stream:
                    work.inspected += 1
                    if not mask or not mask <= holes or mask in reasons:
                        continue
                    reasons[mask] = expr
                    if self.interrupt and not log:
                        # One exact guard and unconditional admission, or the
                        # literal support table and a less restrictive rule.
                        # Require an actual non-vacuous rule in either case.
                        delta = holes if mask == holes else holes-mask
                        if len(delta) == 1:
                            pick, = delta
                            stopped = dict(rule=expr, alternative="true" if mask == holes else "table",
                                           accepts=mask != holes, at=work.inspected)
                            break
                else:
                    exhausted = True
            if pick is None:
                if not reasons:
                    break
                pick = best()
            if ask(pick) == "observed":
                break
            # The first query may have failed. With just one remaining input
            # there is no ranking decision left. Otherwise resume this iterator.
            if len(remaining) == 1 and len(log) < budget:
                ask(next(iter(remaining)))
                break
        return dict(gaps=len(holes), trigger=stopped, exhausted=exhausted, log=log,
                    work=vars(work))
