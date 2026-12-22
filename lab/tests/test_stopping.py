"""The interruption must have a witness, and the answer must come from evidence."""
from fractions import Fraction as F
from itertools import product

import pytest

from lab.cartography.stopping import experiment
from lab.cartography.stopping.detect import Planner
from lab.cartography.gaps import search


def table(width, dimensions, keep):
    return [dict(inputs={f"x{i}": F(value) for i, value in enumerate(point)}, expected={})
            for point in product(range(width), repeat=dimensions) if keep(*point)]


def test_single_distinction_precedes_exhaustion():
    rows = table(4, 2, lambda a, b: a < b+1 and (a, b) != (0, 2))
    calls = []
    def witness(x):
        calls.append(x)
        return "observed" if x == {"x0": 0, "x1": 2} else "excluded"
    stopped = Planner(interrupt=True, reuse=False).run(rows, witness)
    assert calls == [{"x0": 0, "x1": 2}]
    assert stopped["trigger"]["alternative"] == "table" and not stopped["exhausted"]
    assert stopped["work"]["inspected"] == stopped["trigger"]["at"]
    experiment.verify_disagreement(experiment.Trial("test", "mixed", 0, None, rows), stopped)
    full = Planner(interrupt=False, reuse=False).run(rows, witness)
    assert full["exhausted"] and full["work"]["generated"] > stopped["work"]["generated"]


def test_one_missing_point_requires_a_real_candidate():
    # Every allowed feature uses at most two fields. No predicate can isolate this point.
    rows = table(3, 3, lambda *v: any(v))
    def forbidden(_):
        pytest.fail("no viable guard")
    planner = Planner(interrupt=True, reuse=True)
    assert planner.run(rows, forbidden)["exhausted"]
    assert planner.run(rows, forbidden)["work"]["generated"] == 0
    result = planner.run(table(3, 3, lambda *v: True), forbidden)
    assert not result["trigger"] and result["work"]["inspected"] == 0


def test_ambiguity_is_not_an_answer_and_no_answers_are_cached():
    rows = table(4, 2, lambda a, b: a+b > 0)
    p = Planner(interrupt=True, reuse=True)
    for response in ("excluded", "observed", "unspecified"):
        result = p.run(rows[::-1], lambda x: response)
        assert result["trigger"]["alternative"] == "true"
        assert result["log"][0]["inputs"] == {"x0": 0, "x1": 0}
        assert result["log"][0]["response"] == response
        assert len(result["log"]) == 1
    with pytest.raises(ValueError, match="reply"):
        p.run(rows, lambda _: "uncertain")


def test_negative_answer_resumes_search_with_no_duplicate_question():
    rows = table(5, 2, lambda a, b: a <= b and (a, b) != (0, 2))
    p = Planner(interrupt=True, reuse=True)
    first = p.run(rows, lambda _: "excluded", budget=1)
    assert first["trigger"] and not first["exhausted"]
    second = p.run(rows, lambda _: "excluded", budget=2)
    assert second["trigger"] and second["exhausted"]
    assert len({search.key(q["inputs"]) for q in second["log"]}) == 2
    assert second["work"]["inspected"] > first["work"]["inspected"]
    again = p.run(rows, lambda _: "observed", budget=2)
    assert again["work"]["generated"] == 0 and not again["exhausted"]
    assert len(again["log"]) == 1


def test_replay_matches_previous_controls():
    paths = experiment.TRAIN + experiment.PROBES
    trials, bindings = experiment.corpus(paths)
    tables = experiment.evidence(paths, bindings)
    full, early = [experiment.batch(trials, tables, stop, True)[0] for stop in (False, True)]
    counts = {"false": 0, "excluded": 0, "protected": 0, "negative": 0}
    first, winners = 0, 0
    for t, old, new in zip(trials, full, early, strict=True):
        if new["trigger"]:
            experiment.verify_disagreement(t, new)
        if not old["log"]:
            assert new["log"] == []
            counts["negative"] += 1
            continue
        if t.family == "original":
            statuses = tables[t.name, t.layout]
            counts["excluded"] += sum(v == "excluded" for v in statuses.values())
            assert all(q["response"] != "observed" for q in new["log"])
        elif t.family == "control":
            counts["false"] += 1
            assert new["log"][0]["response"] == "observed"
        elif "unspecified" not in tables[t.name, t.layout].values():
            counts["protected"] += 1
            first += old["log"][0]["response"] == "observed"
            winners += new["log"][0]["response"] == "observed"
    assert counts == dict(false=36, excluded=110, protected=370, negative=745)
    assert (first, winners) == (350, 370)
    assert experiment.tally(early)["inspected"] < experiment.tally(full)["inspected"]
