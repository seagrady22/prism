"""End-to-end checks for portable release contracts and metest observation."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from prism.cli import main
from prism.snapshot import generate


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def run(bundle, root, *args):
    return subprocess.run(
        [sys.executable, "-I", "-S", "-B", str(bundle / "test_contracts.py"),
         "--root", str(root), *map(str, args)],
        cwd=bundle.parent, capture_output=True, text=True,
    )


def test_static_no_import_portable_moved_lines_and_drift(tmp_path):
    src = tmp_path / "source"
    src.mkdir()
    code = """raise RuntimeError('never import during discovery')
class Calc:
    @staticmethod
    def fee(x: float, /, *, tax=3) -> float: return x + tax
async def pending(): pass
"""
    path = src / "quotes.py"
    path.write_text(code)
    (src / "test_old.py").write_text("def old(): pass")
    (src / "tests").mkdir()
    (src / "tests" / "broken.py").write_text("bad syntax(")
    out = tmp_path / "release"
    assert main(["snapshot", str(src), "--out", str(out)]) == 0
    manifest = read(out / "snapshot.json")
    assert set(manifest["files"]) == {"quotes.py"}
    assert set(manifest["contracts"]) == {"quotes.py::Calc.fee", "quotes.py::pending"}
    records = read(out / "metests.json")
    for key, row in records.items():
        assert row == {"metest": {"goal": key, "expect": "1", "actual": ""}}
    other = tmp_path / "repeat"
    generate(src, other)
    assert all(p.read_bytes() == (other / p.name).read_bytes() for p in out.iterdir())
    path.write_text("\n\n" + code.replace("x + tax", "x - tax"))
    result = run(out, src)
    assert result.returncode == 0 and "unobserved" in result.stdout
    assert run(out, src, "--require-goals").returncode == 1
    path.write_text(code.replace("tax=3", "tax=4"))
    result = run(out, src)
    assert result.returncode == 1 and "Calc.fee" in result.stderr
    with pytest.raises(ValueError, match="new output"):
        generate(src, out)


def test_record_then_distinguish_result_from_path(tmp_path):
    src = tmp_path / "app"
    src.mkdir()
    workload = tmp_path / "flow.py"
    workload.write_text("from api import price\nprice(4, rate=3)\n")
    original = """def apply(x, rate): return x * rate
def price(x, *, rate): return apply(x, rate)
def unused(): pass
"""
    api = src / "api.py"
    api.write_text(original)
    out = tmp_path / "release"
    stats = generate(src, out, record=workload, capture=["api.py::price"])
    assert stats == {"contracts": 2, "metests": 3, "cases": 1, "files": 1}
    cases = read(out / "snapshot.json")["cases"]
    assert cases[0]["expect"] == 12 and cases[0]["origin"] == "recorded"
    observed = tmp_path / "result.json"
    result = run(out, src, "--exercise", workload, "--results", observed, "--require-goals")
    assert result.returncode == 0, result.stderr
    assert read(observed)[cases[0]["goal"]]["metest"]["actual"] == "12"
    assert all(x["metest"]["actual"] == x["metest"]["expect"] for x in read(observed).values())
    assert all(x["metest"]["actual"] == "" for x in read(out / "metests.json").values())
    # Same calls, wrong result.
    api.write_text(original.replace("x * rate", "x + rate"))
    result = run(out, src, "--exercise", workload)
    assert result.returncode == 1 and "2/3" in result.stdout and "recorded:" in result.stderr
    # Same result, different route. Unit calls must not fill missing scenario goals.
    api.write_text(original.replace("return apply(x, rate)", "return x * rate"))
    assert run(out, src).returncode == 0
    result = run(out, src, "--exercise", workload, "--require-goals")
    assert result.returncode == 1 and "Unmet goal: api.py::apply" in result.stderr


def test_independent_data_checks_basis_even_when_quantity_matches(tmp_path):
    path = tmp_path / "quantity.py"
    path.write_text("def choose(value): return value, 'weight', 'debug'\n")
    cases = tmp_path / "input.json"
    cases.write_text(json.dumps([dict(goal="ton", entry="quantity.py::choose",
                                     args=[12], select=[0, 1], expect=[12, "weight"])]))
    out = tmp_path / "release"
    generate(path, out, cases=cases)
    assert read(out / "snapshot.json")["cases"][0]["origin"] == "supplied"
    assert run(out, tmp_path, "--require-goals").returncode == 0
    path.write_text("def choose(value): return value, 'allowance', 'debug'\n")
    result = run(out, tmp_path)
    assert result.returncode == 1 and "allowance" in result.stderr and "ton" in result.stderr


def test_bad_sources_and_unsampled_capture_leave_no_bundle(tmp_path):
    out = tmp_path / "release"
    path = tmp_path / "app.py"
    path.write_text("def broken(")
    with pytest.raises(SyntaxError):
        generate(path, out)
    path.write_text("def f(): return None\n")
    scenario = tmp_path / "flow.py"
    scenario.write_text("from app import f\nf()\n")
    with pytest.raises(subprocess.CalledProcessError):
        generate(path, out, record=scenario, capture=["app.py::f"])
    assert not out.exists()


def test_capture_deduplicates_identical_calls_and_rejects_ambiguous_outputs(tmp_path):
    mod = tmp_path / "api.py"
    mod.write_text("def quote(x): return x, 'measured'\n")
    flow = tmp_path / "scenario.py"
    flow.write_text("from api import quote\nquote(12)\nquote(17.5)\nquote(12)\n")
    out = tmp_path / "release"
    generate(mod, out, record=flow, capture=["api.py::quote"])
    rows = read(out / "snapshot.json")["cases"]
    assert [r["expect"] for r in rows] == [[12, "measured"], [17.5, "measured"]]
    assert run(out, tmp_path, "--require-goals").returncode == 1
    assert run(out, tmp_path, "--exercise", flow, "--require-goals").returncode == 0
    mod.write_text("i = 0\ndef quote(x):\n    global i\n    i += 1\n    return i\n")
    with pytest.raises(subprocess.CalledProcessError):
        generate(mod, tmp_path / "conflict", record=flow, capture=["api.py::quote"])
    assert not (tmp_path / "conflict").exists()


def test_valid_replacement_character_and_invalid_utf8(tmp_path):
    from prism._safe_io import safe_read_regular_file

    source = tmp_path / "unicode.py"
    source.write_text("def text(): return '\ufffd'\n", encoding="utf-8")
    generate(tmp_path, tmp_path / "bundle")
    source.write_bytes(b"def text(): return '\xff'\n")
    assert safe_read_regular_file(source)[2] is None  # Other Prism clients keep tolerant decoding.
    with pytest.raises(ValueError, match="UnicodeDecodeError"):
        generate(source, tmp_path / "invalid")


def test_cell_trace_tracks_thread_overlap_and_real_branch(tmp_path):
    mod = tmp_path / "api.py"
    mod.write_text("""
def enter(sync, data):
    sync.wait(timeout=5)
    return accept() if data else refuse()
def accept(): return True
def refuse(): return False
""")
    flow = tmp_path / "scenario.py"
    flow.write_text("""
from threading import Thread, Barrier
from api import enter
gate = Barrier(2)
workers = [Thread(target=enter, args=(gate, "private input"), name="private worker")
           for _ in range(2)]
for worker in workers: worker.start()
for worker in workers: worker.join()
""")
    out = tmp_path / "release"
    generate(mod, out)
    dest = tmp_path / "trace.json"
    assert run(out, tmp_path, "--trace", dest).returncode != 0
    result = run(out, tmp_path, "--exercise", flow, "--trace", dest)
    assert result.returncode == 0, result.stderr
    trace = read(dest)
    assert trace["schema"] == "prism-cell/1"
    assert "private" not in dest.read_text()
    assert trace["goals"]["api.py::refuse"]["metest"]["actual"] == "0"
    calls = trace["calls"]
    assert len(calls) == 4
    a, b = [c for c in calls if c["parent"] is None]
    assert a["lane"] != b["lane"] and a["start"] <= b["start"] < min(a["end"], b["end"])
    for c in calls:
        if c["parent"] is not None:
            parent = calls[c["parent"]]
            assert c["entry"] == "api.py::accept" and c["lane"] == parent["lane"]
            assert parent["start"] <= c["start"] <= c["end"] <= parent["end"]
    recorded = tmp_path / "recorded"
    assert generate(mod, recorded, record=flow)["metests"] == 2
    assert run(recorded, tmp_path, "--exercise", flow, "--require-goals").returncode == 0
