"""Generate observation requests from an adaptive forecast and a cutoff family."""
from __future__ import annotations

from itertools import product
import json

from .adaptive import forecast
from .bridge import _digest
from .planner import _label


def horizon(report: dict, *, through: int, sources: dict) -> dict:
    """Build a bridge for possible expiration of a trusted local adapt forecast.

    Within this supplied model a positive can turn off permanently after a
    length cutoff. The goal is the last reachable positive length, or depth
    if no future positive is enabled. A cutoff beyond the horizon is equivalent
    to one at the horizon for this finite decision.
    """
    depth, alphabet = report["depth"], report["alphabet"]
    if type(through) is not int or not depth < through <= depth+15:
        raise ValueError("expected 1 to 15 additional lengths")
    lengths = range(depth+1, through+1)
    if sum(len(alphabet)**n for n in lengths) > 100_000:
        raise ValueError("more than 100000 possible future words")
    if not isinstance(sources, dict) or len(sources) > 8:
        raise ValueError("expected at most eight named sources")
    owners = {}
    for source, available in sources.items():
        if _label(source) in ("target", "observer"):
            raise ValueError("source name is reserved")
        if (not isinstance(available, list) or len(available) > 15
                or any(type(n) is not int or n not in lengths for n in available)):
            raise ValueError("invalid source coverage")
        for n in available:
            owners.setdefault(n, []).append(source)

    witnesses = {}
    for n in lengths:
        for word in product(alphabet, repeat=n):
            answer = forecast(report, list(word))["answer"]
            if answer is None:
                raise ValueError("expiration needs a defined local forecast")
            if answer:
                witnesses.setdefault(n, word)
    goals = {str(c): max([depth] + [n for n in witnesses if n <= c])
             for c in range(depth, through+1)}
    questions = []
    for n, word in witnesses.items():
        if n in owners:
            prompt = _label(json.dumps(word, ensure_ascii=False, separators=(",", ":")))
            questions.append(dict(id=f"length-{n}", prompt=prompt, source=min(owners[n]),
                                  answers={h: cap >= n for h, cap in goals.items()}))
    binding = {k: report[k] for k in ("scope", "alphabet", "depth", "machine", "status", "rules")}
    return dict(family="target", authority="observer", revision=_digest(binding),
                goals=goals, questions=questions)
