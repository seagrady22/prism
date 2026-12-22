"""Replay earlier AC and generate successive private instrument releases."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from itertools import count, product
from random import Random
from typing import Callable

from ..gaps import search
from ..question_sets import corpus, experiment, checks

STAGES = (0, 32, 1024, 0)
SECOND = (2048, 0, 128, 2048, 128, 0)


def shuffled():
    rng = Random(73)
    lengths = [0, 64, 256, 512, 4096]
    return tuple(rng.sample(lengths, 5) + rng.sample(lengths, 5))


@dataclass
class Request:
    visible: list
    lookup: Callable[[dict], dict | None]
    expected: int
    missing: dict
    label: str


def original():
    trials, bindings = corpus.trials()
    tables = experiment.evidence()
    live = checks.evaluators(tables, bindings)
    cached = {n: (lambda x, t=t: t[search.key(x)]) for n, t in tables.items()}
    streams = {"stored": [], "evaluated": []}
    for trial in trials:
        name = trial.study
        shown = {search.key(r["inputs"]) for r in trial.visible}
        rejected, targets = 0, {}
        for i, p in enumerate(search.grid(search.axes_of(trial.visible))):
            k = search.key(p)
            if k not in shown:
                y = tables[name][k]
                if y is None:
                    rejected |= 1 << i
                else:
                    targets[1 << i] = y
        for kind, source in (("stored", cached), ("evaluated", live)):
            streams[kind].append(Request(trial.visible, source[name], rejected, targets, name))
    return streams


def instrument(seed=41, block=128, stages=STAGES):
    """Unbounded generator of changing, finite AC tables with fresh outputs.

    A sensor alternates between level +/- amplitude. The reference follows
    from the two symmetric readings. The raw source reads a whole trace on
    each query. No elapsed-time delays or artificial CPU charges are added.
    """
    rng = Random(seed)
    if not stages or block < 1 or any(n < 0 or n % 2 for n in stages):
        raise ValueError("supply an even trace length or zero for stored answers")
    levels = tuple(range(9))
    limits = (5, 7, 9)
    offsets = tuple(range(7))
    points = [dict(x0=F, x1=L, x2=B) for F,L,B in product(
        map(Fraction, levels), map(Fraction, limits), map(Fraction, offsets))]
    good = [i for i, x in enumerate(points) if x["x0"] < x["x1"]]
    axes = search.axes_of([dict(inputs=x) for x in points])
    excluded = sum(1 << i for i, x in enumerate(points) if x["x0"] >= x["x1"])
    for revision in count():
        length = stages[(revision//block) % len(stages)]
        amplitude = 1+revision
        # Frozen AC for this release: offset = level - baseline,
        # mean square power = level^2 + amplitude^2.
        cache = {i: dict(y0=points[i]["x0"]-points[i]["x2"],
                         y1=points[i]["x0"]**2+amplitude**2) for i in good}
        while True:
            remove = rng.sample(good, rng.randint(1, 10))
            visible = [dict(inputs=points[i], expected=cache[i]) for i in good if i not in remove]
            if search.axes_of(visible) == axes:
                break
        if not length:
            index = {search.key(points[i]): y for i, y in cache.items()}
            def lookup(x, index=index):
                return index.get(search.key(x))
        else:
            series = {c: (c-amplitude, c+amplitude)*(length//2) for c in levels}
            def lookup(x, traces=series):
                samples = traces[x["x0"]]
                total = squares = 0
                for value in samples:
                    total += value
                    squares += value*value
                mean = Fraction(total, len(samples))
                if mean >= x["x1"]:
                    return None
                return dict(y0=mean-x["x2"], y1=Fraction(squares, len(samples)))
        label = f"{length} samples" if length else "stored"
        yield Request(visible, lookup, excluded, {1 << i:cache[i] for i in remove}, label)
