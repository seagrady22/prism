"""Freeze four small AC histories and compare with independent finite procedures."""
from collections import Counter
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
import prism.ac

from . import PRIVATE, digest, encode, run_dir, write_new
from .ac import parse
from .ac_releases import decode, evaluate, serial, series

LAWS = Path(__file__).with_name("laws")


def _motion():
    for time, origin, velocity, acceleration in product(range(5, 10), (-4, 5), (-3, 4), (-3, 0, 3)):
        x = dict(time=time, origin=origin, velocity=velocity, acceleration=acceleration)
        position, speed = Fraction(origin), Fraction(velocity)
        for _ in range(time):
            next_speed = speed + acceleration
            position += (speed + next_speed) / 2
            speed = next_speed
        yield x, dict(position=position, final_velocity=speed)


def _pairs():
    for vertices, directed in product(range(7, 26), (0, 1)):
        edges = 0
        for a in range(vertices):
            for b in range(vertices):
                if a < b or (directed and a > b):
                    edges += 1
        yield dict(vertices=vertices, directed=directed), dict(edges=edges)


def _pitch():
    for step in [*range(-80, -25), *range(30, 81)]:
        key, octave = step, 0
        while key < 0:
            key += 12
            octave -= 1
        while key >= 12:
            key -= 12
            octave += 1
        yield dict(step=step), dict(pitch_class=key, register=octave)


def _atoms():
    for w, c, g in product(range(1, 5), repeat=3):
        counts = Counter("HHO"*w + "COO"*c + "HHCO"*6*g)
        yield dict(water=w, carbon_dioxide=c, glucose=g), dict(
            carbon=counts["C"], hydrogen=counts["H"], oxygen=counts["O"])


PROBLEMS = {"motion": _motion, "pairs": _pairs, "pitch": _pitch, "atoms": _atoms}


def validate(result, queries):
    scores = []
    for v in result["versions"]:
        pred = [evaluate(v["program"], x) for x, y in queries]
        actual = [y for x, y in queries]
        hits = sum(p == y for p, y in zip(pred, actual))
        fields = {k: sum(k in p and p[k] == y[k] for p, y in zip(pred, actual))
                  for k in actual[0]}
        scores.append(dict(release=v["index"], hits=hits, total=len(queries), fields=fields))
    return scores


def run(dest):
    records = {}
    observations = {}
    for name, oracle in PROBLEMS.items():
        text = (LAWS/(name+".ac")).read_text(encoding="utf8")
        result = series(text)
        assert name == result["domain"]
        _, laws = parse(text)
        observations[name] = prism.ac.observations(laws)
        records[name] = {"result": result, "laws": laws, "text": text}
    frozen = {n: r["result"] for n, r in records.items()}
    data = json.dumps(frozen, default=serial, sort_keys=True)
    tables = json.dumps(observations, default=serial, sort_keys=True)
    write_new(dest/"science-observations.json", tables)
    write_new(dest/"science-programs.json", data)
    sources = [Path(__file__), *Path(prism.ac.__file__).parent.glob("*.py")]
    write_new(dest/"science-freeze.json", encode({"programs": digest(data.encode()),
              "observations": digest(tables.encode()),
              "criteria": {n: digest(r["text"].encode()) for n, r in records.items()},
              "code": {file.name: digest(file.read_bytes()) for file in sources}}))
    programs = decode((dest/"science-programs.json").read_bytes())
    scores = {}
    witnesses = {}
    for name, oracle in PROBLEMS.items():
        # The new cases have no record among the training examples.
        queries = list(oracle())
        training = [x for law in records[name]["laws"] for x, _ in law.cases]
        defaults = programs[name]["versions"][-1]["program"]["defaults"]
        assert not any({**defaults, **x} == q for q, _ in queries for x in training)
        scores[name] = validate(programs[name], queries)
        witnesses[name] = queries
        last = scores[name][-1]
        print(name, last["hits"], "/", last["total"])
    write_new(dest/"science-queries.json", json.dumps(witnesses, default=serial))
    write_new(dest/"science-results.json", encode(scores))
    return scores


if __name__ == "__main__":
    folder = run_dir(PRIVATE, "science-laws")
    run(folder)
    print(folder)
