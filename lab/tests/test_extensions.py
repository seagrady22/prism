"""Round trips and admission gates for the AC abbreviation experiment."""
import json
import zlib

import pytest

from lab.cartography.extensions import grammar as g
from lab.cartography.extensions import experiment as study
from prism import ac


def test_multiple_calls_and_nonrecursive_substitution():
    defs = ["$0 + $0", "    given $0 = $1\n    expect $2 = $0"]
    body = "# @@0(x)\n@1(value,3,answer)\n    expect twice = @0(value)"
    assert g.expand(defs, body) == ("# @0(x)\n    given value = 3\n"
                                    "    expect answer = value\n    expect twice = value + value")
    for bad in ("@0(a,b)", "@1(a,b)", "@2(x)", "@0()"):
        with pytest.raises(ValueError):
            g.expand(defs, bad)


def test_preserve_comments_literal_text_repeated_names_and_unicode():
    text = ('# @0(x) never expands here\r\ndomain example\r\nlaw a\r\n'
            '    for value in [1, 2]\r\n    expect actual = value + value\r\n'
            '    expect label = "µ@7(x) $0"\r\n')
    p = "$0 + $0"
    docs = [text, text.replace("value", "reading")]
    lib = g.collect(docs)
    bodies, live = g.render(docs, lib, [p])
    assert len(live) == 2
    assert "@0(reading)" in bodies[1]
    decoded = g.unpack(g.pack([p], bodies))
    assert decoded == docs
    assert ac.parse(decoded[0]) == ac.parse(text)


def test_trivial_repetition_and_overlapping_uses():
    text = "domain m\nlaw test\n    for a in [1, 2]\n    expect b = a + a\n"
    spec, packet = g.learn([text]*4)
    assert not spec["rules"] and g.unpack(packet) == [text]*4
    body, calls = g.render([text], g.collect([text]), ["$0 + $0", "    expect $0 = $1 + $1"])
    assert len(calls) == 1 and "@1(b,a)" in body[0]
    assert g.expand(["$0 + $0", "    expect $0 = $1 + $1"], body[0]) == text


def test_charged_cost_is_exact_and_not_worse_than_plain_archive():
    docs = list(study.sources_for(study.TRAIN+study.PROBES).values())
    summary, packet = g.learn(docs)
    assert summary["raw"] == len(zlib.compress(g.wire(docs), 9))
    assert summary["bytes"] == len(packet) <= summary["raw"]
    assert study.verify(docs, packet) == {"studies": 22, "laws": 48, "records": 1293}
    assert all(r["marginal"] > 0 for r in summary["rules"])
    assert study.measure(docs, g.collect(docs), study.definitions(summary))["encoded"] == len(packet)
    assert summary == g.learn(docs)[0]


def test_generalizes_without_any_known_science_names():
    docs = [f"domain d{i}\nlaw a\n    for v{i} in [0, 1, 2]\n"
            f"    expect out{i} = (v{i} + v{i}) * (v{i} + v{i})\n" for i in range(9)]
    spec, packet = g.learn(docs, mode="text")
    assert spec["rules"] and spec["bytes"] < spec["raw"]
    assert g.unpack(packet) == docs
    # The shared compressor is allowed to prefer literal source even after a text win.
    assert study.shuffle_test(docs, study.definitions(spec), repeats=2)["trials"] == 2


def test_refit_can_retire_every_macro():
    docs = ["domain empty\nlaw simple\n    expect flag = true\n"]
    spec, encoded = g.learn(docs)
    assert spec["rules"] == []
    assert json.loads(zlib.decompress(encoded)) == docs


def test_apply_positional_rules_to_new_names_and_boundary_inputs():
    # Illustrate how to use discovered syntax independently of a specific zlib build.
    defs = ["$0 - $1 <= $2 and $2 <= $0 + $1",
            "    where $0 + $1 > 0\n    expect $2 = $0 / ($0 + $1)\n    expect $3 = $1 / ($0 + $1)"]
    doc = ("domain meter\nlaw band\n    given target = 7\n    given width = 2\n"
           "    for level in [4, 5, 7, 9, 10]\n    expect correct = @0(target,width,level)\n")
    _, rows = ac.combine(ac.parse(g.expand(defs, doc))[1])
    assert {x["level"]: y["correct"] for x, y in rows} == {4: False, 5: True, 7: True, 9: True, 10: False}
    doc = ("domain pool\nlaw fractions\n    for hot in [0, 1]\n    for cold in [0, 3]\n"
           "@1(hot,cold,warm,cool)\n")
    _, rows = ac.combine(ac.parse(g.expand(defs, doc))[1])
    assert {(x["hot"], x["cold"]) for x, _ in rows} == {(0, 3), (1, 0), (1, 3)}
    for x, y in rows:
        assert y["warm"] + y["cool"] == 1
        assert y["warm"] * (x["hot"] + x["cold"]) == x["hot"]


def test_replay_is_standalone_and_quotes_inline_code(tmp_path):
    row = {"study": "</script><test>", "studies": 1}
    for name in ["progression.json", "reconstructed-progress.json"]:
        (tmp_path/name).write_text(json.dumps([row]), encoding="utf8")
    section = {"verified": {"studies": 1, "laws": 1, "records": 1}}
    study.replay(tmp_path, {"objectives": {"archive": section}, "reconstructed": section})
    page = (tmp_path/"MAP.html").read_text(encoding="utf8")
    assert "__TRACE__" not in page and row["study"] not in page
    data = json.loads(page.split("const data = ", 1)[1].split(";\n", 1)[0])
    assert data["rebuilt"] == data["authored"] == [row]
