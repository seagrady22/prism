"""Maintain a minimum set of observed checks for a fixed guard vocabulary."""
from __future__ import annotations

from itertools import combinations
from pathlib import Path
import sys

from .. import write_new
from ..gaps.experiment import wire
from ..question_sets import plan, checks
from . import experiment, stream


class Witnesses:
    """Retain one example per maximal set of contradicted candidates.

    The source AC remain available for replay if the vocabulary changes.
    """
    def __init__(self, candidates):
        self.candidates = tuple(candidates)
        self.rejected = 0
        self.examples = {}
        self.selected = 0

    @property
    def survivors(self):
        return ((1 << len(self.candidates))-1) ^ self.rejected

    def add(self, point, excluded):
        """A point is one bit of the current grid. Consume one definite answer."""
        if point <= 0 or point & (point-1) or type(excluded) is not bool:
            raise ValueError("expected a single point and a known answer")
        cut = sum(1 << i for i, h in enumerate(self.candidates) if bool(h & point) != excluded)
        # A contradiction invalidates the previous minimum. Even repeated
        # observations must fail until the caller rebuilds from the archive.
        if not (self.survivors & ~cut):
            self.rejected |= cut
            self.selected = 0
            self.examples.clear()
            raise ValueError("no candidate survives, reopen the vocabulary and replay evidence")
        if not cut or any(cut & other == cut for other in self.examples):
            return self.selected
        # A strict superset is an equally priced, stronger witness. Retain
        # incomparable alternatives even if the current minimum omits them.
        self.examples = {m:x for m,x in self.examples.items() if m & cut != m}
        self.examples[cut] = point
        self.rejected |= cut
        self.selected = self._minimum()
        return self.selected

    def _minimum(self):
        for size in range(1, len(self.examples)+1):
            for subset in combinations(self.examples, size):
                cover = 0
                for m in subset:
                    cover |= m
                if cover == self.rejected:
                    return sum(self.examples[m] for m in subset)
        raise AssertionError("missing evidence")


def replay(p, truth):
    basis = Witnesses(p.candidates)
    seen = peak = reductions = 0
    for point in plan.bits(p.gaps):
        seen |= point
        old = basis.selected.bit_count()
        selected = basis.add(point, bool(truth & point))
        reductions += int(selected.bit_count() < old)
        peak = max(peak, len(basis.examples))
        if selected & ~seen or any(((h ^ truth) & selected == 0) != ((h ^ truth) & seen == 0)
                                   for h in p.candidates):
            raise AssertionError("a distinction was lost")
    size = basis.selected.bit_count()
    if truth not in p.candidates or size != checks.certificate(p, truth, False):
        raise AssertionError("incorrect final witness set")

    # Introduce a previously impossible exception at one omitted point.
    # Rebuild from all answers. Reusing only the old minimum would miss it.
    unused = p.gaps & ~basis.selected
    exception = unused & -unused
    if exception:
        rival = truth ^ exception
        revised = Witnesses((*p.candidates, rival))
        for point in plan.bits(p.gaps):
            revised.add(point, bool(truth & point))
        if not revised.selected & exception or revised.survivors.bit_count() != 1:
            raise AssertionError("replay missed new exception")
    return dict(gaps=seen.bit_count(), active=size, selected=basis.selected,
                kept=len(basis.examples), peak=peak, reductions=reductions, exception=exception)


def run(dest):
    experiment.verify(dest)
    planner = plan.Planner()
    rows = []
    for req in stream.original()["stored"]:
        p = planner.prepare(req.visible)
        rows.append(dict(study=req.label, **replay(p, req.expected)))
    totals = {k:sum(row[k] for row in rows) for k in ("gaps","active","kept","reductions")}
    totals.update(trials=len(rows), peak=max(row["peak"] for row in rows),
                  reopened=sum(bool(row["exception"]) for row in rows))
    experiment.verify(dest)
    write_new(dest/"witnesses.json", wire(dict(totals=totals, rows=rows)))
    print(totals)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
