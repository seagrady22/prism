"""Only anonymous visible records enter planning. No count, labels or oracle."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations

from ..gaps import search


def bits(mask):
    while mask:
        bit = mask & -mask
        yield bit
        mask ^= bit


@dataclass
class Problem:
    points: list
    gaps: int
    candidates: tuple[int, ...]  # bit set means the point is excluded


class Planner:
    """Cache grids and possible guards, never earlier conversations or answers."""
    def __init__(self):
        self.grids = {}

    def prepare(self, rows, *, scan=False):
        axes = search.axes_of(rows)
        levels = tuple((k, tuple(v)) for k, v in axes.items())
        if levels not in self.grids:
            points = search.grid(axes)
            ids = {search.key(p): 1 << i for i, p in enumerate(points)}
            self.grids[levels] = points, ids, {}
        points, ids, choices = self.grids[levels]
        gaps = (1 << len(points))-1
        for row in rows:
            gaps &= ~ids[search.key(row["inputs"])]
        if scan:
            return Problem(points, gaps, ())
        if not choices:
            for expr, accepted in search.predicates(axes, points):
                mask = sum(1 << i for i, ok in enumerate(accepted) if not ok)
                if mask not in choices or (len(expr), expr) < (len(choices[mask]), choices[mask]):
                    choices[mask] = expr
        viable = {mask for mask in choices if mask & ~gaps == 0}
        # Keep both extremes, even when no single expression spells them.
        viable.update((0, gaps))
        return Problem(points, gaps, tuple(sorted(viable)))


def columns(problem):
    """Points with identical votes always supply the same distinction."""
    representatives = {}
    for point in bits(problem.gaps):
        votes = sum(1 << i for i, mask in enumerate(problem.candidates) if mask & point)
        if votes and votes.bit_count() < len(problem.candidates):
            representatives.setdefault(votes, point)
    return representatives


def minimum(problem):
    """A shortest fixed list separating all candidate behaviors, with a lower bound."""
    reps = tuple(columns(problem).values())
    universe = sum(reps)
    must = 0
    for a, b in combinations(problem.candidates, 2):
        delta = (a ^ b) & universe
        if not delta:
            raise ValueError("indistinguishable duplicate candidates")
        if delta.bit_count() == 1:
            must |= delta
    rest = tuple(p for p in reps if not p & must)
    lower = max(must.bit_count(), (len(problem.candidates)-1).bit_length())
    examined = 0
    for count in range(lower-must.bit_count(), len(rest)+1):
        for extra in combinations(rest, count):
            examined += 1
            asked = must | sum(extra)
            if len({m & asked for m in problem.candidates}) == len(problem.candidates):
                return dict(ask=asked, mandatory=must, classes=len(reps), examined=examined)
    raise AssertionError("the full grid must distinguish distinct masks")


def adaptive(problem):
    """Minimize worst-case depth over both possible answers at every split."""
    tests = tuple(columns(problem).items())

    @lru_cache(None)
    def choose(active):
        if active.bit_count() == 1:
            return 0, 0, None
        best = None
        for votes, bit in tests:
            no = votes & active
            yes = active ^ no
            if not no or not yes:
                continue
            dn, cn, left = choose(no)
            dy, cy, right = choose(yes)
            # Prefer less total path length among locally depth-optimal choices.
            key = (1+max(dn, dy), active.bit_count()+cn+cy)
            if best is None or key < best[:2]:
                best = (*key, (bit, left, right))
        if best is None:
            raise ValueError("no separating question")
        return best

    depth, _, tree = choose((1 << len(problem.candidates))-1)
    return dict(tree=tree, depth=depth, states=choose.cache_info().currsize)


def resolve(problem, policy, lookup, *, payloads=False):
    """Ask for records. None means explicitly excluded, not an unobserved reply."""
    asked, denied, values = 0, 0, {}

    def query(bit):
        nonlocal asked, denied
        if asked & bit or not bit & problem.gaps:
            raise ValueError("duplicate or already visible input")
        asked |= bit
        record = lookup(problem.points[bit.bit_length()-1])
        if record is None:
            denied |= bit
            return False
        if not isinstance(record, dict):
            raise ValueError("unavailable evidence cannot establish an exclusion")
        values[bit] = record
        return True

    if policy is None:
        for bit in bits(problem.gaps):
            query(bit)
        winner = denied
    else:
        if "tree" in policy:
            node = policy["tree"]
            while node is not None:
                bit, no, yes = node
                node = yes if query(bit) else no
        else:
            for bit in bits(policy["ask"]):
                query(bit)
        remaining = [m for m in problem.candidates if m & asked == denied]
        if len(remaining) != 1:
            raise ValueError("evidence incompatible with the frozen decision")
        winner, = remaining
    distinguishing = asked
    if payloads:
        for bit in bits(problem.gaps & ~winner & ~asked):
            if not query(bit):
                raise ValueError("predicted admission contradicted by payload lookup")
    return dict(excluded=winner, questions=distinguishing, fetched=asked, values=values)
