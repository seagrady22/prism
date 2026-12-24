"""Corroborate a binary reading under a bounded number of wrong origins."""
from __future__ import annotations

from functools import lru_cache
from itertools import combinations

from .bridge import _digest
from .planner import _fields, _label


def _graph(history, exclusive):
    # A positive on an exclusive event can come from at most one origin.
    # This can tie records transitively, even with gaps in different places.
    groups = []
    first = {}
    traces = {}
    for name in sorted(history):
        bits = history[name]
        yes = int(bits.replace("?", "0") or "0", 2)
        known = int("".join("0" if b == "?" else "1" for b in bits) or "0", 2)
        traces[name] = (yes, known ^ yes)
        component = {name}
        for k in exclusive:
            if bits[k] == "1":
                component.add(first.setdefault(k, name))
        remaining = []
        for group in groups:
            if group & component:
                component.update(group)
            else:
                remaining.append(group)
        groups = remaining + [component]

    groups = sorted(sorted(group) for group in groups)
    masks = []
    for group in groups:
        ones = zeros = 0
        for name in group:
            a, b = traces[name]
            ones |= a
            zeros |= b
        if ones & zeros:
            raise ValueError("exclusive links contradict historical observations")
        masks.append((ones, zeros))
    edges = [0]*len(groups)
    for i, j in combinations(range(len(groups)), 2):
        a, b = masks[i]
        c, d = masks[j]
        if (a & d) or (b & c):
            edges[i] |= 1 << j
            edges[j] |= 1 << i
    return groups, edges


def _decision(edges, faults, zero, one):
    """Exact minimax over live readings. State and caches last one call."""
    n = len(edges)
    full = (1 << n)-1

    @lru_cache(None)
    def independent(mask):
        if not mask:
            return True
        bit = mask & -mask
        return not (edges[bit.bit_length()-1] & mask) and independent(mask ^ bit)

    @lru_cache(None)
    def fits(mask, k):
        # Could these witnesses represent at most k origins? Assign the
        # lowest vertex one color and enumerate its possible companions.
        if mask.bit_count() <= k:
            return True
        if k == 0:
            return False
        if k == 1:
            return independent(mask)
        bit = mask & -mask
        available = (mask ^ bit) & ~edges[bit.bit_length()-1]
        peers = available
        while True:
            if independent(peers) and fits(mask ^ bit ^ peers, k-1):
                return True
            if not peers:
                return False
            peers = (peers-1) & available

    def subsets(mask, size):
        active = [i for i in range(n) if mask & (1 << i)]
        for group in combinations(active, size):
            yield sum(1 << i for i in group)

    def certificate(mask):
        for size in range(faults+1, mask.bit_count()+1):
            for part in subsets(mask, size):
                if not fits(part, faults):
                    return part
        return 0

    @lru_cache(None)
    def solve(a, b):
        if not fits(a, faults) or not fits(b, faults):
            return 0, None
        asked = a | b
        pending = full ^ asked
        if fits(a | pending, faults) and fits(b | pending, faults):
            return 0, None  # No completion can rule out either bit.

        # Completing a clique of 2f+1 vertices attains the lower bound:
        # an adversary can keep both counts <= f through 2f readings.
        need = 2*faults+1-asked.bit_count()
        if 0 < need <= pending.bit_count():
            for extra in subsets(pending, need):
                clique = asked | extra
                if all((edges[i] & clique).bit_count() == 2*faults
                       for i in range(n) if clique & (1 << i)):
                    return need, (extra & -extra).bit_length()-1

        best = (n+1, None)
        for i in range(n):
            bit = 1 << i
            if pending & bit:
                depth = 1 + max(solve(a | bit, b)[0], solve(a, b | bit)[0])
                if depth < best[0]:
                    best = depth, i
        return best

    certified = [b for b, mask in enumerate((zero, one)) if not fits(mask, faults)]
    if len(certified) == 2:
        return "conflict", None, 0, 0, None
    if certified:
        value = certified[0]
        return "resolved", value, certificate((zero, one)[value]), 0, None
    depth, index = solve(zero, one)
    return "ask" if depth else "unknown", None, 0, depth, index


def corroborate(request: dict) -> dict:
    """Plan a minimum worst-case interrogation with partially known ancestry.

    Histories use 0, 1 and ? on a common event axis. Each source relays one
    stable origin exactly. The caller supplies a fault bound and verifies any
    exclusive events. Agreement on ordinary events never proves a shared origin.
    """
    if not isinstance(request, dict):
        raise ValueError("expected a corroboration request")
    req = {"exclusive": [], "evidence": [], **request}
    _fields(req, ("family", "revision", "question", "history", "exclusive", "faults", "evidence"))
    meta = {k: _label(req[k]) for k in ("family", "revision", "question")}
    history, faults, exclusive = req["history"], req["faults"], req["exclusive"]
    if not isinstance(history, dict) or not 1 <= len(history) <= 9:
        raise ValueError("expected one to nine witness histories")
    for name, bits in history.items():
        _label(name)
        if not isinstance(bits, str) or len(bits) > 4096 or set(bits) - set("01?"):
            raise ValueError("expected at most 4096 binary or missing readings")
    width = len(next(iter(history.values())))
    if any(len(bits) != width for bits in history.values()):
        raise ValueError("expected aligned histories of equal length")
    if type(faults) is not int or not 0 <= faults <= len(history):
        raise ValueError("expected a nonnegative fault bound up to the witness count")
    if (not isinstance(exclusive, list) or len(exclusive) > width
            or any(type(i) is not int or not 0 <= i < width for i in exclusive)
            or len(set(exclusive)) != len(exclusive)):
        raise ValueError("expected distinct exclusive event positions")
    scope = _digest(dict(**meta, experiment="corroborate-v1", history=history,
                         faults=faults, exclusive=sorted(exclusive)))
    groups, edges = _graph(history, exclusive)
    ids = {s: i for i, group in enumerate(groups) for s in group}
    records = req["evidence"]
    if not isinstance(records, list) or len(records) > 256:
        raise ValueError("expected at most 256 evidence records")
    seen, ignored = {}, 0
    masks = [0, 0]
    for record in records:
        _fields(record, ("question", "scope", "source", "answer"))
        name, q, digest = (_label(record[k]) for k in ("source", "question", "scope"))
        value = record["answer"]
        if type(value) is not int or value not in (0, 1):
            raise ValueError("expected a binary integer answer")
        if digest != scope or q != meta["question"] or name not in ids:
            ignored += 1
            continue
        i = ids[name]
        masks[value] |= 1 << i
        seen.setdefault(i, name)
    if masks[0] & masks[1]:
        status, value, proof, depth, index = "conflict", None, 0, 0, None
    else:
        status, value, proof, depth, index = _decision(edges, faults, *masks)
    ask = None if index is None else dict(question=meta["question"], scope=scope,
                                           source=groups[index][0])
    separated = [[groups[i][0], groups[j][0]] for i, j in combinations(range(len(groups)), 2)
                 if edges[i] & (1 << j)]
    rejected = [] if value is None else sorted(
        name for name, i in ids.items() if masks[1-value] & (1 << i))
    return dict(scope=scope, status=status, answer=value, next=ask, worst_case=depth,
                groups=groups, separated=separated, ignored=ignored, rejected=rejected,
                certificate=[seen[i] for i in sorted(seen) if proof & (1 << i)])
