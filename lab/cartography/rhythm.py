"""Change the duration vocabulary and learn it again from short examples."""
from itertools import combinations
from math import comb

from . import encode, run_program, write_new

NAMES = {"Python": "compose", "JavaScript": "extendPatterns", "C": "arrange"}
CANDIDATES = tuple("".join(parts) for k in range(1, 7) for parts in combinations("123456", k))


def enumerate_patterns(n, allowed):
    """Exhaustive prefix tree for the small cases. No cached subcounts."""
    if n == 0:
        return 1
    return sum(enumerate_patterns(n-d, allowed) for d in allowed if d <= n)


def count_by_multiplicity(n, triples):
    """Independently count permutations of each multiset of ones, twos and threes."""
    total = 0
    for three in range(n // 3 + 1 if triples else 1):
        for two in range((n - 3*three) // 2 + 1):
            one = n - 3*three - 2*two
            total += comb(one + two + three, three) * comb(one + two, two)
    return total


def infer(profiles, examples):
    remaining = list(profiles)
    trace = []
    for i, expected in enumerate(examples):
        guesses = {profiles[s][i] for s in remaining}
        if expected not in guesses:
            raise ValueError(f"No compatible rhythm grammar at length {i}")
        if len(guesses) > 1:
            remaining = [s for s in remaining if profiles[s][i] == expected]
            trace.append({"beats": i, "count": expected, "surviving": len(remaining)})
    if len(remaining) != 1:
        raise ValueError("Duration set is ambiguous")
    return {"durations": remaining[0], "trace": trace}


def sample(command, symbol, options, length):
    wire = "".join(f"{symbol} {n} {s}\n" for s in options for n in range(length))
    out = [int(x) for x in run_program(command, wire).splitlines()]
    if len(out) != len(options) * length:
        raise ValueError("Incomplete rhythm observations")
    return {s: out[i*length:(i+1)*length] for i, s in enumerate(options)}


def run(root, commands):
    profiles = sample(commands["Python"], NAMES["Python"], CANDIDATES, 7)
    lessons = {"original": (1, 2), "extended": (1, 2, 3)}
    rules = {k: infer(profiles, [enumerate_patterns(n, durations) for n in range(7)])
             for k, durations in lessons.items()}
    write_new(root / "rhythm-frozen.json", encode(rules))
    selected = [r["durations"] for r in rules.values()]
    if len(set(selected)) != len(lessons):
        raise ValueError("The new vocabulary was not distinguished")
    expected = {}
    for key, durations in lessons.items():
        reference = [count_by_multiplicity(i, 3 in durations) for i in range(31)]
        if reference[:17] != [enumerate_patterns(i, durations) for i in range(17)]:
            raise ValueError("Exhaustive enumeration and multiset totals disagree")
        expected[rules[key]["durations"]] = reference
    a, b = selected
    first = next(i for i in range(31) if expected[a][i] != expected[b][i])
    observed = {lang: sample(cmd, NAMES[lang], selected, 31) for lang, cmd in commands.items()}
    result = {"candidate_count": len(profiles), "first_difference": first,
              "expected": expected, "actual": observed,
              "failures": [lang for lang, rows in observed.items() if rows != expected]}
    write_new(root / "rhythm.json", encode(result))
    return result
