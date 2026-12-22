"""Independent post-freeze checks. This file can see the original criteria."""
from itertools import combinations

from prism.ac import syntax
from ..gaps import search
from ..gaps.experiment import wire
from . import corpus, plan


def certificate(problem, actual, require_values):
    """Shortest proof for a known target. Never visible to the learner."""
    required = problem.gaps ^ actual if require_values else 0
    others = [m ^ actual for m in problem.candidates if m != actual and not m & required]
    # Each question must distinguish the target from one or more remaining rivals.
    cuts = {sum(1 << j for j, delta in enumerate(others) if point & delta)
            for point in plan.bits(problem.gaps & ~required)}
    cuts.discard(0)
    for k in range(len(cuts)+1):
        for choice in combinations(cuts, k):
            covered = 0
            for mask in choice:
                covered |= mask
            if covered == (1 << len(others))-1:
                return k+required.bit_count()
    raise ValueError("unidentifiable target")


class Evaluator:
    """Compile the six finite for/where/expect studies once. Evaluate one input per call."""
    def __init__(self, path, names):
        self.names = names
        self.outputs = {v:k for k,v in names.items() if k.startswith("y")}
        self.laws = []
        for raw in path.read_text(encoding="utf8").splitlines():
            line = raw.strip()
            if not line or line.startswith(("#", "domain ")):
                continue
            if line.startswith("law "):
                levels, guards, outputs = {}, [], {}
                self.laws.append((levels, guards, outputs))
            elif line.startswith("for "):
                field, expr = line[4:].split(" in ")
                levels[field] = {syntax._value(v, {}) for v in syntax._expr(expr).elts}
            elif line.startswith("where "):
                guards.append(syntax._expr(line[6:]))
            elif line.startswith("expect "):
                field, expr = line[7:].split(" = ")
                outputs[self.outputs[field]] = syntax._expr(expr)
            else:
                raise ValueError(f"unsupported clause {line}")

    def __call__(self, point):
        x = {self.names[k]: v for k, v in point.items()}
        declared, out = False, {}
        for levels, guards, outputs in self.laws:
            if any(x[k] not in values for k, values in levels.items()):
                continue
            declared = True
            if all(syntax._value(test, x) for test in guards):
                out.update({k:syntax._value(node, x) for k, node in outputs.items()})
        if not declared:
            raise ValueError("outside declared grid")
        return out or None


def evaluators(tables, bindings):
    result = {}
    for path in corpus.PATHS:
        name = path.stem
        result[name] = fn = Evaluator(path, bindings[name])
        for point, expected in tables[name].items():
            x = dict(point)
            if search.key(x) != point or wire(fn(x)) != wire(expected):
                raise ValueError("on-demand evaluation differs from original AC")
    return result
