"""Local only. No external checkout, VM, archived catalog or network required."""
import json
import math
import shutil
import sys

import pytest

from lab.cartography import atlas, growth, lessons, mechanics, replay
from lab.cartography.cases import Case, LIGHT, PROBLEMS, controls, references, source_map
from lab.cartography.chords import chord_cases, repair_alias
from lab.cartography.dictionary import OFFSETS, RESERVED, TRAIN
from lab.cartography.forms import carbons, rhythms, fibonacci, pitch, perihelion
from lab.cartography.history import cases
from lab.cartography.rhythm import infer


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def test_contracts_and_spans():
    bindings = atlas.interfaces()
    assert set(bindings) == {row.problem for row in controls()} == set(PROBLEMS)
    for name, entry in bindings.items():
        for (lang, binding), symbol in zip(entry["bindings"].items(), PROBLEMS[name][2], strict=True):
            assert binding["path"] == atlas.FORMS[lang]
            assert symbol == binding["symbol"]
            assert 0 < binding["lines"][0] <= binding["lines"][1]
            assert symbol in binding["terms"]


def test_probes_are_separate_even_after_offsets():
    def covered(points):
        return {n + delta for n in points for delta in OFFSETS}
    assert covered(TRAIN).isdisjoint(covered(RESERVED))
    assert max(covered(RESERVED)) <= 46


@pytest.mark.parametrize("problem,args", [
    ("atoms", ("Ca(OH)2",)), ("atoms", ("C0",)), ("atoms", ("C100000",)), ("atoms", ("C\n",)),
    ("orbit", (1, 1)), ("orbit", (1,)), ("pitch", (0,)), ("energy", (-1,)),
    ("energy", (math.inf,)), ("fib", (47,)), ("rhythm", (3.5,)), ("other", (1,))])
def test_outside_contract_rejected(problem, args):
    with pytest.raises(ValueError):
        Case("test", problem, args, 0)


def test_observables():
    assert [carbons(x) for x in ("CoCl2", "CaCO3", "CH3COOH", "C12H22O11")] == [0, 1, 2, 12]
    assert all(rhythms(n) == fibonacci(n + 1) for n in range(46))
    assert pitch(440) == 69 and perihelion(4, 0.25) == 3
    assert [r.expected for r in controls() if r.key == "kg-1"] == [LIGHT**2]


def test_decimal_comparison_preserves_large_integer():
    n = LIGHT**2
    rows = [Case("one", "energy", (1,), n, 3)]
    result = atlas.measure({"Python": [sys.executable, "-I", "-c", f"print({n+4})"]}, rows,
                           atlas.interfaces())[0]
    assert result["absolute_error"]["Python"] == "4"
    assert result["failed"] == ["Python"]


def test_reference_scope_and_absence(tmp_path):
    sources = {}
    assert not list(references(tmp_path, sources))
    assert all(s["status"] == "unavailable" for s in sources.values())
    assert not source_map(tmp_path / "missing")["pairs"]
    (tmp_path / "chemistry").mkdir()
    records = [{"CID": i, "MolecularFormula": f, "SMILES": s} for i, f, s in [
        (3, "CH3Cl", "CCl"), (3, "CH3Cl", "CCl"), (4, "C2H6", "[CH3]C"), (5, "C6H6", "c1ccccc1")]]
    (tmp_path / "chemistry/pubchem_t.json").write_text(json.dumps({"PropertyTable": {"Properties": records}}))
    assert [(r.key, r.expected) for r in references(tmp_path, sources)] == [("PubChem-3", 1), ("PubChem-5", 6)]


def test_rule_family_rejects_empty_continuation():
    row = {"goal": "example", "kwargs": {"line_uom": "Ton", "uses_vendor_scales": True,
           "measured_units": "12", "outlier_cap": 100, "base_vol_rate": 12, "material_default": None,
           "qty_per_unit": None}, "expect": [12, "measured_units"]}
    space = growth.initial([row])
    growth.learn(space, [row], [], 1)
    assert "allowance" in next(iter(space.values()))
    growth.learn(space, [row], [])
    assert "allowance" not in next(iter(space.values()))
    with pytest.raises(ValueError, match="No continuation"):
        growth.learn(space, [row | {"expect": [3, "unattested"]}], [])


@pytest.mark.skipif(not (shutil.which("node") and shutil.which("cc")), reason="needs Node and C11")
def test_offline_run_and_evidence_growth(tmp_path):
    studies = tmp_path / "studies"
    parent = tmp_path / "runs"
    (studies / "mathematics").mkdir(parents=True)
    data = ",".join(str(fibonacci(i)) for i in range(30))
    (studies / "mathematics/oeis_A000045.json").write_text(json.dumps([{"number": 45, "data": data}]))
    run = atlas.run(parent, studies, tmp_path)
    record = read(run / "frozen.json")
    assert not any(r["failed"] for r in record["anchors"])
    assert not record["regressions"]
    assert len(record["searched"]) == 192
    result = read(run / "observations.json")
    assert len(result["dictionary"]) == 18
    assert not any(r["first_difference"] for r in result["dictionary"])
    assert not any(r["failed"] for r in result["rows"])
    assert len(result["rows"]) == 59
    patterns = read(run / "rhythm.json")
    assert patterns["failures"] == [] and patterns["first_difference"] == 3
    assert patterns["expected"]["12"][3] == 3 and patterns["expected"]["123"][3] == 4
    assert patterns["candidate_count"] == 63
    assert read(run / "rhythm-frozen.json")["extended"]["durations"] == "123"
    learned = read(run / "lessons.json")["after_archive"]
    assert learned["fib"]["C"]["witnesses"]["unsigned 16-bit"]["case"]["key"] == "OEIS-F25"
    assert "unsigned 16-bit" in record["alternatives"]["fib"]["C"]["survivors"]
    assert all(x["offset"] == 1 for x in result["alignment"] if x["consistent"])
    versions = read(run / "growth.json")["versions"]
    assert versions["v2"]["survivors"] == 64 and versions["v3"]["survivors"] == 1
    assert versions["v2"]["failures"]["H16"] == []
    assert len(versions["v2"]["failures"]["reserve"]) == 18
    assert not any(versions["v3"]["failures"].values())
    assert len(versions["v3"]["trace"]) == 6
    assert versions["v0"]["values"]["weight-Ton-12"] != versions["v1"]["values"]["weight-Ton-12"]
    for rev in versions:
        assert all((run / rev / ("bill." + ext)).stat().st_size for ext in ("c", "js", "py"))
    prior, saved = lessons.previous(parent)
    assert prior["run"] == run.name
    assert any(row.key == "OEIS-F25" for row in saved)
    again = atlas.run(parent, tmp_path / "empty", tmp_path)
    assert again != run and read(again / "observations.json")["rows"] == []
    assert not any(row["failed"] for row in read(again / "frozen.json")["regressions"])
    assert len(read(again / "lessons.json")["regressions"]) == len(saved)


def test_ambiguous_and_impossible_rhythm_grammars():
    profiles = {"1": [1, 1], "2": [1, 0]}
    with pytest.raises(ValueError, match="ambiguous"):
        infer(profiles, [1])
    with pytest.raises(ValueError, match="No compatible"):
        infer(profiles, [1, 2])


def test_chords_and_repair():
    tests = {r["goal"]: r for r in chord_cases()}
    assert len(tests) == 330 and tests["vii7/C"]["expect"] == list("BDFA")
    assert tests["vii7/Db"]["expect"] == ["C", "Eb", "Gb", "Bb"]
    text = "def vii(key): return seventh(key)\ndef VII7(key): return seventh7(key)\ndef vii7(key): return seventh(key)\n"
    corrected, patch = repair_alias(text, {"vii7"})
    assert corrected.endswith("def vii7(key): return seventh7(key)\n")
    assert "-def vii7" in patch
    with pytest.raises(ValueError):
        repair_alias(corrected, {"vii7"})
    with pytest.raises(ValueError):
        repair_alias(text, set())


def test_mechanics_criteria_and_historical_grid():
    assert all(mechanics.criteria(3, 4, 2, 1, [3, 4, -6, -8]).values())
    assert not mechanics.criteria(3, 4, 2, 1, [3, 0, -6, 0])["radial"]
    assert not mechanics.criteria(0, 1, 1, 1, [0, 0, 0, 0])["attraction"]
    assert len({r["goal"] for r in cases()}) == 32


def test_freeze_compare_and_watch(tmp_path):
    spec = {"case_id": "x", "base_revision": "base", "requirement": "one",
            "binding": "integer", "interface": "f(x)", "provenance": "synthetic",
            "cases": [{"goal": "g", "input": 1, "expect": 1},
                      {"goal": "u", "input": 2}, {"goal": "absent", "input": 3, "expect": 4}]}
    folder = replay.freeze(tmp_path, spec, {"g": True}, {"g": 1, "u": 0}, "diff", "reason")
    record = replay.load(folder)
    waiting = replay.compare(record, None)
    assert waiting["state"] == "waiting"
    assert waiting["changes"] == {"unobserved": 1, "unresolved": 1, "repaired": 1}
    identity = {"contract_sha256": record["contract_sha256"]}
    closed = replay.compare(record, identity | {"state": "closed_without_fix"})
    assert not closed["disagreements"] and closed["counts"]["later"]["unobserved"] == 2
    resolution = identity | {"state": "fixed", "revision": "other", "observations": {"g": 1, "u": 2}}
    for bad in ({"revision": "base"}, {"observations": {}}, {"state": "duplicate"},
                {"contract_sha256": "wrong"}, {"observations": {"alien": 0}}):
        with pytest.raises(ValueError):
            replay.compare(record, resolution | bad)
    (folder / "resolution-one.json").write_text(json.dumps(resolution))
    first = list(replay.watch(tmp_path))
    assert len(first) == 1 and first[0][1]["disagreements"] == ["u"]
    assert first == list(replay.watch(tmp_path))
    (folder / "candidate.patch").write_text("changed")
    with pytest.raises(ValueError, match="patch changed"):
        replay.load(folder)
