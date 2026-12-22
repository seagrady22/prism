"""History-free AC fitting and restoration of the caller's field names."""
from fractions import Fraction
import json

import pytest

from prism import ac
from prism.ac import compiler
from prism.cli import main


def laws(source):
    return ac.parse(source)[1]


def test_different_histories_and_expressions_reach_the_same_learner(monkeypatch):
    one = laws("""domain lengths
law zero
    given side = 0
    expect area = 0
law more
    for side in [1, 2, 3]
    expect area = side * side
""")
    two = laws("""domain unrelated
law all_cases
    for quantity in [3, 1, 0, 2]
    expect total = 9 if quantity == 3 else (4 if quantity == 2 else quantity)
""")
    expected = [({"x0": i}, i*i) for i in range(4)]
    seen = []
    original = compiler.induce

    def inspect(rows):
        seen.append(rows)
        return original(rows)

    monkeypatch.setattr(compiler, "induce", inspect)
    assert ac.observations(one) == ac.observations(two)
    p, q = ac.compile_release(one), ac.compile_release(two)
    assert seen == [expected, expected]
    assert p["bindings"] == {"area": ["side"]}
    assert ac.evaluate(p, {"side": 11}) == {"area": 121}
    assert ac.evaluate(q, {"quantity": 11}) == {"total": 121}


def test_observations_cli_merges_defaults_and_preserves_absence(tmp_path, capsys):
    source = tmp_path / "contract.ac"
    source.write_text("""domain sample
law initial
    for value in [2, 1]
    expect amount = value / 2
law extra
    given flag = false
    default flag = false
    given value = 2
    expect basis = null
""")
    assert main(["ac", "observations", str(source)]) == 0
    assert json.loads(capsys.readouterr().out) == [
        {"inputs": {"x0": False, "x1": 1}, "expected": {"y0": {"$rational": "1/2"}}},
        {"inputs": {"x0": False, "x1": 2}, "expected": {"y0": 1, "y1": None}},
    ]
    assert ac.observations(laws(source.read_text()))[0]["expected"]["y0"] == Fraction(1, 2)
    with pytest.raises(ValueError, match="disagree"):
        ac.observations(laws(source.read_text().replace("basis", "amount")))


def test_rebinding_preserves_text_literals_and_exact_record_guards():
    model = ac.compile_release(laws("""domain names
law labels
    for label in ["x0", "else", "y0"]
    expect name = label
    expect verdict = "y0" if label == "x0" else "x0"
law single
    given label = "else"
    expect extra = "x0"
"""))
    assert ac.evaluate(model, {"label": "x0"}) == {"name": "x0", "verdict": "y0"}
    assert ac.evaluate(model, {"label": "else"}) == {
        "name": "else", "verdict": "x0", "extra": "x0"}
    assert model["bindings"] == {k: ["label"] for k in ("name", "verdict", "extra")}


def test_typed_records_and_parsed_text_survive_rebinding():
    examples = laws("""domain distinguish
law cases
    for key in [true, 1, null, "1"]
    expect observed = key
""")
    assert len(ac.observations(examples)) == 4
    model = ac.compile_release(examples)
    assert ac.evaluate(model, {"key": True})["observed"] is True
    assert type(ac.evaluate(model, {"key": 1})["observed"]) is Fraction
    assert ac.evaluate(model, {"key": None})["observed"] is None
    assert ac.evaluate(model, {"key": "1"})["observed"] == "1"
    model = ac.compile_release(laws("""domain parse_values
law numbers
    for reading in ["1", "2", "3"]
    expect parsed = 1 if reading == "1" else (2 if reading == "2" else 3)
"""))
    assert ac.evaluate(model, {"reading": "17"}) == {"parsed": 17}


def test_column_order_and_two_operand_comparisons():
    source = "domain limits\nlaw compare\n"
    source += "".join(f"given fixed_{i} = 0\n" for i in range(11))
    source += """for low in [0, 2, 4]
for high in [1, 3, 5]
expect ordered = low < high
"""
    rows = ac.observations(laws(source))
    assert list(rows[0]["inputs"]) == [f"x{i:02d}" for i in range(13)]
    model = ac.compile_release(laws(source))
    assert model["bindings"] == {"ordered": ["high", "low"]}
    assert ac.evaluate(model, {"high": 20, "low": 19}) == {"ordered": True}
    assert ac.evaluate(model, {"high": 19, "low": 20}) == {"ordered": False}
