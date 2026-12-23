"""Infer endpoint expressions from finite labeled examples. No runtime dependencies."""
from functools import lru_cache
from itertools import product
from operator import add, floordiv, sub


def examples():
    """Brute force all completions and all additional measurement subsets."""
    rows = []
    for n in range(1, 8):
        for mask in range(1 << n):
            marks = [-1, *(j for j in range(n) if mask >> j & 1), n]
            free = [i for i in range(1 << n) if not i & mask]
            blocks = [w for w in free if '0' not in bin(w)[2:].strip('0')]
            for d in range(1, n + 2):
                values = []
                for worlds in (blocks, free):
                    targets = [w for w in worlds if w.bit_count() >= d]
                    price = min(q.bit_count() for q in free if all(w & q for w in targets))
                    values.extend([max(w.bit_count() for w in worlds), price])
                rows.append((marks, d, *values))
    return rows


OPS = {'-': sub, '+': add, '//': floordiv, 'min': min, 'max': max}
RED = {'sum': sum, 'max': max, 'min': min}


@lru_cache(None)
def forms(size):
    if not size:
        return 'a', 'b', 'd', '1'
    return tuple((op, x, y) for op in ('-', '+', '//') for left in range(size)
                 for x in forms(left) for y in forms(size - left - 1))


def compile_term(e):
    if isinstance(e, str):
        return {'a': lambda a,b,d: a, 'b': lambda a,b,d: b,
                'd': lambda a,b,d: d, '1': lambda a,b,d: 1}[e]
    op, x, y = e
    f, g = compile_term(x), compile_term(y)
    return lambda a,b,d: OPS[op](f(a,b,d), g(a,b,d))


def search(rows, index):
    trials = 0
    for size in range(4):
        for e in forms(size):
            fn = compile_term(e)
            for op, reduce in RED.items():
                trials += 1
                try:
                    for row in rows:
                        marks, d = row[:2]
                        if reduce(fn(a, b, d) for a,b in zip(marks, marks[1:])) != row[index]:
                            break
                    else:
                        return op, e, trials
                except ZeroDivisionError:
                    pass
    raise ValueError('No interval expression')


def scalar(e, x, d):
    if isinstance(e, str):
        return {'x': x, 'd': d, '0': 0, '1': 1}[e]
    op, a, b = e
    return OPS[op](scalar(a,x,d), scalar(b,x,d))


def post(rows):
    targets = {}
    for marks, d, _, _, x, p in rows:
        assert targets.setdefault((x, d), p) == p
    want = tuple(targets.values())
    memo = set()
    buckets = [[] for _ in range(4)]
    for c in ('x', 'd', '0', '1'):
        vector = tuple(scalar(c, x, d) for x,d in targets)
        buckets[0].append((c, vector))
        memo.add(vector)
    trials = 0
    for size in range(1, 4):
        for left in range(size):
            pairs = product(buckets[left], buckets[size - left - 1])
            for (a, u), (b, v) in pairs:
                for name in ('+', '-', '//', 'min', 'max'):
                    trials += 1
                    try:
                        vector = tuple(map(OPS[name], u, v))
                    except ZeroDivisionError:
                        continue
                    term = name, a, b
                    if vector == want:
                        return term, trials
                    if vector not in memo:
                        memo.add(vector)
                        buckets[size].append((term, vector))
    raise ValueError('No scalar expression')


def fit():
    rows = examples()
    return {'training': len(rows), 'continuous': search(rows, 2),
            'cuts': search(rows, 3), 'total': search(rows, 4), 'post': post(rows)}


def predict(model):
    rules = [(RED[model[key][0]], compile_term(model[key][1]))
             for key in ('continuous', 'cuts', 'total')]

    def evaluate(marks, d):
        c, p, u = [red(f(a, b, d) for a,b in zip(marks, marks[1:])) for red,f in rules]
        return c, p, u, scalar(model['post'][0], u, d)
    return evaluate
