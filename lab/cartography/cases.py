"""Data-only reference adapters. Never import, compile or evaluate corpus content."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
import re

from . import digest

# Key -> domain, observable, symbols (Python, JavaScript, C).
PROBLEMS = {
    "fib": ("Mathematics", "index n → F(n), F(0)=0", ("fibonacci", "fib", "sequence")),
    "atoms": ("Chemistry", "flat molecular formula → carbon atom count", ("carbons", "carbonCount", "count_c")),
    "energy": ("Physics", "rest mass (kg) → rest energy (J)", ("rest_energy", "joules", "mc2")),
    "pitch": ("Music", "Hz → fractional MIDI note (A4=440 Hz)", ("pitch", "midiNumber", "note")),
    "orbit": ("Astronomy", "a (AU), e → perihelion q (AU)", ("perihelion", "closestApproach", "radius_min")),
    "rhythm": ("Music", "n beats → ordered patterns of 1 and 2 beats", ("rhythms", "countPatterns", "pulse_patterns")),
}
FORMULA = re.compile(r"(?:[A-Z][a-z]?(?:[1-9][0-9]{0,4})?)+")
LIGHT = 299_792_458


@dataclass(frozen=True)
class Case:
    key: str
    problem: str
    args: tuple
    expected: float
    tolerance: float = 0.0

    def __post_init__(self):
        if not isinstance(self.key, str) or not self.key:
            raise ValueError("Missing example identifier")
        if self.problem not in PROBLEMS or len(self.args) != (2 if self.problem == "orbit" else 1):
            raise ValueError("Unknown contract or wrong arity")
        if not math.isfinite(self.expected) or not math.isfinite(self.tolerance) or self.tolerance < 0:
            raise ValueError("Invalid reference")
        if self.problem == "atoms":
            if len(self.args[0]) > 180 or not FORMULA.fullmatch(self.args[0]):
                raise ValueError("Outside flat formula grammar")
        elif not all(type(x) in (int, float) and math.isfinite(x) and len(str(x)) <= 40
                     for x in self.args):
            raise ValueError("Expected finite inputs")
        elif self.problem in ("fib", "rhythm") and (
                type(self.args[0]) is not int or not 0 <= self.args[0] <= 46):
            raise ValueError("Outside the sequence grid")
        elif self.problem == "orbit" and not (self.args[0] > 0 and 0 <= self.args[1] < 1):
            raise ValueError("Expected a bound orbit")
        elif self.problem == "pitch" and self.args[0] <= 0:
            raise ValueError("Expected a positive frequency")
        elif self.problem == "energy" and self.args[0] < 0:
            raise ValueError("Expected nonnegative mass")

    def row(self):
        return asdict(self)


def controls():
    """Hand-defined anchors and combinatorial identities precede all archive reads."""
    for n, value in [(0, 0), (1, 1), (2, 1), (8, 21), (20, 6765)]:
        yield Case(f"F{n}", "fib", (n,), value)
    for n in range(17):
        count = sum(math.comb(n - pairs, pairs) for pairs in range(n // 2 + 1))
        yield Case(f"pattern-{n}", "rhythm", (n,), count)
    for formula, carbon in [("Cl2", 0), ("CaCO3", 1), ("C12H22O11", 12), ("CH3COOH", 2), ("Co", 0)]:
        yield Case(formula, "atoms", (formula,), carbon)
    for mass in (0, 1, 2, 0.5):
        # Physical observations use binary64. Retain the exact decimal reference too.
        target = int(2 * mass) * LIGHT ** 2 // 2
        yield Case(f"kg-{mass}", "energy", (mass,), target, math.ulp(float(target)))
    for note in (0, 12, 48, 60, 68.5, 69, 70, 81, 127):
        hz = 440 * 2 ** ((note - 69) / 12)
        yield Case(f"note-{note}", "pitch", (hz,), note, 1e-10)
    for a, e, q in [(1, 0, 1), (4, 0.25, 3), (10, 0.99, 0.1)]:
        yield Case(f"orbit-{a}", "orbit", (a, e), q, 1e-12)


def references(studies, sources):
    """Only read locally staged archives. The inputs stay separate from predictions."""
    def read(name):
        path = studies / name
        if not path.is_file():
            sources[name] = {"status": "unavailable"}
            return None
        data = path.read_bytes()
        sources[name] = {"sha256": digest(data), "bytes": len(data)}
        return data.decode("utf-8")

    series = read("mathematics/oeis_A000045.json")
    if series:
        record = next(r for r in json.loads(series) if str(r["number"]) == "45")
        for n, x in enumerate(record["data"].split(",")[:47]):
            yield Case(f"OEIS-F{n}", "fib", (n,), int(x))
            if n:
                yield Case(f"OEIS-pattern-{n-1}", "rhythm", (n-1,), int(x))

    seen = set()
    for file in sorted((studies / "chemistry").glob("pubchem_*.json")):
        records = json.loads(read("chemistry/" + file.name))["PropertyTable"]["Properties"]
        for r in records:
            # Compare the formula against a different notation from the same record.
            # Restrict SMILES to a simple non-bracketed organic subset.
            formula, smiles = r.get("MolecularFormula", ""), r.get("SMILES", "")
            if (r["CID"] in seen or len(formula) > 180 or not FORMULA.fullmatch(formula)
                    or not re.fullmatch(r"(?:Cl|Br|[BCNOFPSIcnopsb0-9=#()@/\\-])+", smiles)):
                continue
            seen.add(r["CID"])
            count = smiles.replace("Cl", "").lower().count("c")
            yield Case(f"PubChem-{r['CID']}", "atoms", (formula,), count)

    constants = read("physics/codata_2022.txt")
    if constants:
        table = {}
        for line in constants.splitlines():
            if line[110:].strip() in ("J", "kg") and " mass" in line[:60]:
                table[line[:60].strip()] = tuple(float(line[i:i+25].replace(" ", ""))
                                                  for i in (60, 85))
        for name, (mass, dm) in table.items():
            target = name + " energy equivalent"
            if target in table:
                energy, de = table[target]
                yield Case("CODATA-" + name, "energy", (mass,), energy, de + dm * LIGHT ** 2)

    catalog = read("astronomy/jpl_mpc_500_asteroids.json")
    if catalog:
        db = json.loads(catalog)
        for values in db["data"]:
            r = dict(zip(db["fields"], values, strict=True))
            a, e, q = (float(r[field]) for field in ("a", "e", "q"))
            if a > 0 and 0 <= e < 1:
                # Catalog values are rounded. Assume 0.001 AU for a and q, 0.0001 for e.
                da = dq = 0.0005
                de = 0.00005
                bound = dq + da * (1-e) + a * de + da * de
                yield Case(f"JPL-{r['spkid']}", "orbit", (a, e), q, bound)


def source_map(path):
    """Read the Cartography project's pairing labels and edges without running TS."""
    if not path.is_file():
        return {"status": "unavailable", "pairs": [], "edges": []}
    data = path.read_text(encoding="utf-8")
    pair = r"id:\s*'([^']+)',\s*lang:\s*'([^']+)',\s*domain:\s*'([^']+)'"
    edge = r"\['([^']+)',\s*'([^']+)',\s*'(intra|cross)'\]"
    return {"sha256": digest(data.encode()), "pairs": re.findall(pair, data),
            "edges": re.findall(edge, data)}
