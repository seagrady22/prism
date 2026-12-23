"""Exact exclusion certificates for a finite quiet record. See docs/glue.md."""
from __future__ import annotations

from collections.abc import Sequence


def _positive(name: str, n: int) -> None:
    if type(n) is not int or not 1 <= n <= 2**63 - 1:
        raise ValueError(f"{name} must be a positive 63-bit integer")


def _budget(gaps, k, d):
    """Minimize cuts over thresholds. One compact (stride, count) per gap."""
    if k == 1:
        return d, [g // d for g in gaps]
    if k >= d:
        # At D ticks any set of D positions has at most D components.
        left = sum(gaps) - d + 1
        counts = []
        for g in gaps:
            q = min(g, left)
            counts.append(q)
            left -= q
        return 1, counts

    limit = (d - 1) // k
    if (limit + 1) * len(gaps) > 2_000_000:
        raise ValueError("intermediate run budget exceeds 2,000,000 threshold-gap pairs")
    best = None
    for t in range(limit + 1):
        step = t + 1
        # Each cut removes at most step units of excess above t.
        need = k * t - d + 1
        full = 0
        residues = []
        for i, g in enumerate(gaps):
            excess = max(0, g - t)
            need += excess
            q, r = divmod(excess, step)
            full += q
            if r:
                residues.append((r, i))
        if need <= full * step:
            price = (need + step - 1) // step
            selected = []
        else:
            need -= full * step
            selected = []
            for r, i in sorted(residues, reverse=True):
                selected.append(i)
                need -= r
                if need <= 0:
                    break
            price = full + len(selected)
        if best is None or price < best[0]:
            best = price, step, selected
    price, step, selected = best
    left = price - len(selected)
    counts = []
    for g in gaps:
        q = min(max(0, g - step + 1) // step, left)
        counts.append(q)
        left -= q
    for i in selected:
        counts[i] += 1
    return step, counts


def window(length: int, duration: int, zeros: Sequence[int] = (), runs: int | None = None) -> dict:
    """Plan a minimum set of additional points on the all-zero branch.

    Positions are zero based. None permits arbitrarily many runs. A witness
    describes one compatible hypothetical signal with half-open intervals.
    Plans use start + j * step for 0 <= j < count. Stop and reassess on a hit.
    """
    _positive("length", length)
    _positive("duration", duration)
    if runs is not None:
        _positive("runs", runs)
    if not isinstance(zeros, (tuple, list)) or len(zeros) > 100_000:
        raise ValueError("zeros must be a list or tuple of at most 100,000 positions")
    if any(type(p) is not int or not 0 <= p < length for p in zeros):
        raise ValueError("each zero position must be an integer in the recording")
    k = min(length, duration if runs is None else runs)
    marks = [-1, *sorted(set(zeros)), length]
    spaces = [(a + 1, b - a - 1) for a, b in zip(marks, marks[1:]) if b > a + 1]
    # The unrestricted capacity is independent of D, even when D is small.
    largest = sorted(spaces, key=lambda x: -x[1])[:runs]
    capacity = sum(g for _, g in largest)
    witness, plan = [], []
    if capacity >= duration:
        remaining = duration
        for start, size in largest:
            count = min(remaining, size)
            witness.append([start, start + count])
            remaining -= count
            if not remaining:
                break
        step, counts = _budget([g for _, g in spaces], k, duration)
        for (start, _), q in zip(spaces, counts):
            if q:
                plan.append(dict(start=start + step - 1, step=step, count=q))
    return dict(length=length, duration=duration, runs=runs, measured=len(marks) - 2,
                capacity=capacity, excluded=capacity < duration, witness=sorted(witness),
                additional=sum(item["count"] for item in plan), plan=plan)


def witness(runs: int = 1) -> dict:
    """Shortest zero history separating at most k from at most k+1 runs."""
    _positive("runs", runs)
    if runs > 100_000:
        raise ValueError("witness exceeds 100,000 measured zeros")
    length, duration = 2 * runs + 1, runs + 1
    zeros = list(range(1, length, 2))
    return dict(zeros=zeros, duration=duration, length=length,
                question=f"Can {duration} isolated changes separated by zeros count together?",
                alternatives=[window(length, duration, zeros, k) for k in (runs, runs + 1)])
