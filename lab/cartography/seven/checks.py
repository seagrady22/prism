"""Independent synthetic checks. Only load after freezing each candidate."""
from fractions import Fraction
from itertools import product
from collections import Counter


def conversion():
    scale = {"m": ("length", 100), "cm": ("length", 1),
             "s": ("time", 1000), "ms": ("time", 1)}
    for amount, source, target in product([0, Fraction(1, 2), 3, 8, 17], scale, scale):
        a, p = scale[source]
        b, q = scale[target]
        value = Fraction(amount)*p/q if a == b else None
        yield dict(amount=amount, source=source, target=target), dict(result=value)


def window():
    half = Fraction(1, 2)
    offsets = [-10, -9, -4, -3, -1, -half, 0, half, 1, 3, 4, 9, 10]
    for center, width, offset in product([-41, 17, 93], [0, half, 3, 9], offsets):
        yield dict(predicted=center, radius=width, measured=center+offset), dict(accepted=abs(offset) <= width)


def rotate(x, n):
    ring = list(range(x["period"]))
    # Independent, single-position moves on a circular list.
    pos = x["phase"]
    for _ in range(n*abs(x["advance"])):
        if x["advance"] > 0:
            pos = ring[0] if pos == ring[-1] else pos+1
        else:
            pos = ring[-1] if pos == ring[0] else pos-1
    return pos


def phase():
    for period in (11, 13):
        for pos, step in product(range(period), [-26, -5, 0, 1, 15, 37]):
            x = dict(phase=pos, advance=step, period=period)
            # AC stores all numeric observations as exact fractions, including whole numbers.
            yield x, dict(after_one=Fraction(rotate(x, 1)), after_two=Fraction(rotate(x, 2)))


def transfer():
    for a, b, c, d in product(range(3, 7), repeat=4):
        yield dict(a=a, b=b, c=c, d=d), dict(valid=(a-c == d-b))


def draw():
    for red, blue in product(range(11), repeat=2):
        if max(red, blue) < 5:
            continue
        tickets = ["red"]*red + ["blue"]*blue
        count = Counter(tickets)
        yield dict(red=red, blue=blue), {f"p_{c}": Fraction(count[c], len(tickets)) for c in ("red", "blue")}


CHECKS = {"conversion": conversion, "window": window, "phase": phase,
          "transfer": transfer, "draw": draw}
