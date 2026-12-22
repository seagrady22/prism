"""Independent Python realizations of the small, bounded study domains."""
import math
import re
import sys


def fibonacci(index):
    prev, value = 0, 1
    for _ in range(int(index)):
        prev, value = value, prev + value
    return prev


def carbons(formula):
    return sum(int(count or 1) for atom, count in re.findall(r"([A-Z][a-z]?)(\d*)", formula)
               if atom == "C")


def rest_energy(kilograms):
    return float(kilograms) * 299792458 ** 2


def pitch(hertz):
    return 69 + 12 * math.log2(float(hertz) / 440)


def perihelion(major_radius, eccentricity):
    return float(major_radius) * (1 - float(eccentricity))


def rhythms(beats):
    # Ordered partitions using one or two beats, including the empty pattern.
    counts = [1, 1]
    for _ in range(2, int(beats) + 1):
        counts.append(sum(counts[-2:]))
    return counts[int(beats)]


def compose(beats, allowed):
    ways = [1]
    for t in range(1, int(beats) + 1):
        ways.append(sum(ways[t-d] for d in map(int, allowed) if d <= t))
    return ways[-1]


if __name__ == "__main__":
    functions = {fn.__name__: fn for fn in
                 (fibonacci, carbons, rest_energy, pitch, perihelion, rhythms, compose)}
    for line in sys.stdin:
        key, *values = line.strip().split()
        print(functions[key](*values))
