"""Define independent trials. Only visible rows are sent to the planner."""
from __future__ import annotations

from dataclasses import dataclass
import random

from prism import ac
from ..extensions.experiment import TRAIN, PROBES
from ..gaps import search
from ..gaps.experiment import anonymize

PATHS = [p for p in TRAIN+PROBES if p.stem in {"phase", "dial", "rhythm", "draw", "optics", "occupancy"}]
DEPTHS = (0, 1, 2, 3, 4, 6, 8, 10)


@dataclass
class Trial:
    study: str
    hidden: tuple
    visible: list


def samples(rows, count, repeats):
    if count == 0:
        yield (), rows
        return
    axes = search.axes_of(rows)
    rng = random.Random(0)
    seen = set()
    attempts = range(len(rows)) if count == 1 else range(50000)
    for i in attempts:
        omit = (i,) if count == 1 else tuple(sorted(rng.sample(range(len(rows)), count)))
        if omit in seen:
            continue
        visible = [r for j, r in enumerate(rows) if j not in omit]
        if visible and search.axes_of(visible) == axes:
            yield omit, visible
            seen.add(omit)
            if count != 1 and len(seen) == repeats:
                return
    if count != 1:
        raise ValueError("too few supported masks")


def trials(depths=DEPTHS, repeats=32):
    all_trials, bindings = [], {}
    for path in PATHS:
        rows, names, _ = anonymize(ac.parse(path.read_text(encoding="utf8"))[1])
        bindings[path.stem] = names
        for count in depths:
            for omit, visible in samples(rows, count, repeats):
                all_trials.append(Trial(path.stem, omit, visible))
    # Trial order carries no depth signal. Cache by levels only.
    random.Random(1).shuffle(all_trials)
    return all_trials, bindings
