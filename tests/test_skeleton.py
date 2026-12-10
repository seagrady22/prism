"""The token skeleton: its entries and their spans, compression, sidechain keys, the task, the header, hydration."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from prism.skeleton import (
    assign_relative_tiers,
    compress_skeleton,
    estimate_tokens,
    extract_markdown_skeleton,
    extract_python_skeleton,
    extract_skeleton,
    hydrate_spans,
    infer_se_band,
    main,
    render_skeleton,
)

REPO = Path(__file__).resolve().parents[1]
CORE = ("prism/skeleton.py", "prism/bands.py", "prism/hub.py", "docs/how-prism-works.md")

RECORDS = '''"""Records: parse and keep."""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

LIMIT = 10
PATTERN: str = "[0-9]+"


# Which records count.
@dataclass
class Record:
    """One parsed record."""

    name: str
    size: int = 0

    @property
    def big(self) -> bool:
        return self.size > LIMIT

    @big.setter
    def big(self, value: bool) -> None:
        raise AttributeError("read only")

    class Meta:
        def label(self) -> str:
            return "meta"


@lru_cache(maxsize=None)
def parse(text: str) -> Record:
    """Parse one record."""
    name, size = text.split(":")
    return Record(name, int(size))


if __name__ == "__main__":
    print(parse("a:1"))
'''

DOC = """Intro text before any heading.

# Title

Some prose.

```bash
# not a heading
echo hi
```

## Usage

Run it.

## Usage

Again.
"""


def _core() -> tuple[dict[str, str], list]:
    sources = {rel: (REPO / rel).read_text(encoding="utf-8") for rel in CORE}
    return sources, [e for rel, txt in sources.items() for e in extract_skeleton(txt, rel)]


def test_every_statement_is_an_entry_with_its_decorators_and_comments():
    events = extract_python_skeleton(RECORDS, "rec.py")
    assert [(e.event_id.split("::")[1], e.start_line, e.end_line, e.kind) for e in events] == [
        ("__doc__", 1, 1, "doc"),
        ("imports", 2, 6, "imports"),
        ("LIMIT", 8, 8, "const"),
        ("PATTERN", 9, 9, "const"),
        ("Record", 12, 18, "class"),
        ("Record.big", 20, 22, "method"),
        ("Record.big@L24", 24, 26, "method"),
        ("Record.Meta", 28, 28, "class"),
        ("Record.Meta.label", 29, 30, "method"),
        ("parse", 33, 37, "func"),
        ("__main__", 40, 41, "block"),
    ]
    covered = [n for e in events for n in range(e.start_line, e.end_line + 1)]
    assert len(covered) == len(set(covered)), "a line is in two entries"
    non_blank = {n for n, ln in enumerate(RECORDS.splitlines(), 1) if ln.strip()}
    assert non_blank <= set(covered), "a line is in no entry"


def test_a_comment_above_a_def_never_reaches_into_the_statement_before():
    src = 'NOTE = """\n# not a comment"""\ndef f():\n    return 1\n'
    events = extract_python_skeleton(src, "m.py")
    assert [(e.event_id, e.start_line, e.end_line) for e in events] == [("m.py::NOTE", 1, 2), ("m.py::f", 3, 4)]


def test_a_class_defined_twice_keeps_its_methods_apart():
    src = "class A:\n    def f(self):\n        return 1\n\n\nclass A:\n    def f(self):\n        return 2\n"
    ids = [e.event_id for e in extract_python_skeleton(src, "m.py")]
    assert ids == ["m.py::A", "m.py::A.f", "m.py::A@L6", "m.py::A@L6.f"]


def test_a_file_that_does_not_parse_is_one_entry():
    (ev,) = extract_python_skeleton("def broken(:\n    pass\n", "bad.py")
    assert (ev.event_id, ev.kind, ev.start_line, ev.end_line) == ("bad.py::__file__", "file", 1, 2)


def test_markdown_sections_skip_fenced_code_and_keep_ids_unique():
    events = extract_markdown_skeleton(DOC, "doc.md")
    assert [(e.event_id, e.start_line, e.end_line) for e in events] == [
        ("doc.md#preamble", 1, 2),
        ("doc.md#title", 3, 11),
        ("doc.md#usage", 12, 15),
        ("doc.md#usage-2", 16, 18),
    ]
    assert events[1].signature == "# Title — Some prose."


def test_hydrating_a_class_gives_it_whole():
    events = extract_python_skeleton(RECORDS, "rec.py")
    (span,) = hydrate_spans(events, {"rec.py": RECORDS}, ["rec.py::Record"])
    assert (span.start_line, span.end_line) == (12, 30)
    assert span.source.startswith("# Which records count.\n@dataclass\nclass Record:")
    assert span.source.endswith('return "meta"')


def test_python_and_markdown_skeleton_compression_and_exact_span_hydration():
    py_src = '''"""Example module."""
def parse_record(raw: str) -> dict:
    """Parse a raw record string into normalized fields."""
    parts = [p.strip() for p in raw.split("|")]
    return {"id": parts[0], "val": float(parts[1]) if len(parts) > 1 else 0.0}

def helper_boilerplate(x: int) -> int:
    a = x + 1
    b = a + 2
    c = b + 3
    d = c + 4
    e = d + 5
    return e
'''
    md_src = """# Architecture Notes

## Big Monolith Runbook
""" + ("Repeated operational checklist line about deployment and server restarts.\n" * 60) + """
## Core Invariant
Zero-net credits must resolve to neutral state before invoicing.
"""

    events = (
        extract_python_skeleton(py_src, "core/records.py")
        + extract_markdown_skeleton(md_src, "docs/infra_deploy.md")
    )
    ranked = assign_relative_tiers(events)
    assert {e.relative_tier for e in ranked} <= {"high", "mid", "low"}

    # The DEVOPS band's big runbook is cut down while the focused function stays whole.
    comp = compress_skeleton(ranked, focus_ids=("core/records.py::parse_record",))
    assert comp.compression_ratio > 2.0
    modes = {ce.event.event_id: ce.mode for ce in comp.events}
    assert modes["core/records.py::parse_record"] == "full"
    assert modes["docs/infra_deploy.md#big-monolith-runbook"] in ("stub", "addr")

    sources = {"core/records.py": py_src, "docs/infra_deploy.md": md_src}
    hydrated = hydrate_spans(ranked, sources, ["core/records.py::helper_boilerplate"])
    assert len(hydrated) == 1
    assert "return e" in hydrated[0].source
    rendered = render_skeleton(comp, sources)
    assert "[MODEL:full] core/records.py::parse_record" in rendered


def test_without_a_task_imports_and_constants_are_never_full():
    _, events = _core()
    kinds = {ce.event.kind for ce in compress_skeleton(events).events if ce.mode == "full"}
    assert kinds and kinds <= {"func", "async_func", "method", "class", "heading"}


def test_sidechain_key_ducks_background_events_to_clear_headroom():
    _, events = _core()
    normal = compress_skeleton(events)
    key_id = "prism/skeleton.py::compress_skeleton"
    ducked = compress_skeleton(events, sidechain_key_ids=(key_id,))

    assert ducked.sidechain_active is True
    assert ducked.compressed_total_tokens < normal.compressed_total_tokens
    assert ducked.compression_ratio >= 4.0
    by_id = {ce.event.event_id: ce for ce in ducked.events}
    assert by_id[key_id].mode == "full" and by_id[key_id].reason == "sidechain_key"
    assert [ce for ce in ducked.events if ce.event.event_id != key_id and ce.mode == "full"] == []


def test_a_key_on_a_class_keeps_its_methods_full_and_ducks_the_rest():
    comp = compress_skeleton(extract_python_skeleton(RECORDS, "rec.py"), sidechain_key_ids=("rec.py::Record",))
    assert {ce.event.event_id for ce in comp.events if ce.mode == "full"} == {
        "rec.py::Record",
        "rec.py::Record.big",
        "rec.py::Record.big@L24",
        "rec.py::Record.Meta",
        "rec.py::Record.Meta.label",
    }


def test_the_header_counts_the_text_it_heads():
    sources, events = _core()
    comp = compress_skeleton(events)
    text = render_skeleton(comp, sources)
    shown = estimate_tokens(text)
    in_files = sum(estimate_tokens(t) for t in sources.values())
    assert text.startswith(f"# PRISM SKELETON: {in_files:,} tok in the files -> {shown:,} tok here")
    # The entries' own counts add up to the text, give or take the line breaks between them.
    assert abs(comp.compressed_total_tokens - shown) <= 0.02 * shown
    for ce in comp.events:
        ev = ce.event
        assert f"[{ev.band}:{ce.mode}] {ev.event_id} (L{ev.start_line}-L{ev.end_line})" in text


def test_a_task_shows_the_entries_it_names_in_full():
    _, events = _core()
    modes = {ce.event.event_id: ce.mode for ce in compress_skeleton(events, task="where are tokens estimated?").events}
    assert modes["prism/skeleton.py::estimate_tokens"] == "full"
    assert list(modes.values()).count("full") <= 5
    # "refuses" meets `_Refused`: words match by their stems.
    modes = {ce.event.event_id: ce.mode for ce in compress_skeleton(events, task="what the hub refuses").events}
    assert modes["prism/hub.py::_Refused"] == "full"
    # A task that names nothing here changes nothing.
    assert compress_skeleton(events, task="zebra quokka") == compress_skeleton(events)


@pytest.mark.parametrize(
    ("path", "band"),
    [
        ("prism/skeleton.py", "MODEL"),
        ("contest.py", "MODEL"),
        ("tests/test_hub.py", "UNIT"),
        ("lab/tests/test_knobs.py", "UNIT"),
        ("tests/e2e/test_flow.py", "INTEGRATION"),
        ("src/api/handlers.py", "CONTROLLER"),
        ("app/routers/rows.py", "CONTRACT"),
        ("web/app.tsx", "VIEW"),
        ("docs/ci.md", "DEVOPS"),
        ("docs/special-decisions.md", "ARCH"),
        ("skills/prism/SKILL.md", "PROCESS"),
    ],
)
def test_bands_come_from_whole_words_of_the_path(path, band):
    assert infer_se_band(path) == band


def test_the_command_line_walks_folders_and_skips_environments(tmp_path, capsys, monkeypatch):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "rec.py").write_text(RECORDS)
    (tmp_path / "README.md").write_text(DOC)
    (tmp_path / ".venv" / "lib").mkdir(parents=True)
    (tmp_path / ".venv" / "lib" / "dep.py").write_text("X = 1\n")
    monkeypatch.chdir(tmp_path)
    assert main([".", "--task", "parse a record"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("# PRISM SKELETON: ")
    assert "[MODEL:full] pkg/rec.py::parse (L33-L37)" in out
    assert "README.md#usage-2" in out
    assert "dep.py" not in out


def test_python_dash_m_prism_runs_without_warnings():
    run = subprocess.run(
        [sys.executable, "-m", "prism", "prism/bands.py"], cwd=REPO, capture_output=True, text=True, check=True
    )
    assert run.stdout.startswith("# PRISM SKELETON: ")
    assert run.stderr == ""


def test_polyglot_ts_rust_sql_extractors_and_call_graph_neighbor_guard():
    from prism.skeleton import (
        extract_call_edges,
        extract_rust_skeleton,
        extract_sql_skeleton,
        extract_ts_skeleton,
    )

    ts_src = (
        "export interface OrderRow {\n  id: string;\n  total: number;\n}\n\n"
        "export async function fetchOrder(id: string): Promise<OrderRow> {\n  return { id, total: 10 };\n}\n"
    )
    rs_src = (
        "/// Compute net token budget.\n"
        "pub struct Budget {\n    pub limit: usize,\n}\n\n"
        "pub fn apply_budget(b: &Budget) -> usize {\n    b.limit\n}\n"
    )
    sql_src = (
        "CREATE TABLE invoices (\n  id INTEGER PRIMARY KEY,\n  amount NUMERIC NOT NULL\n);\n"
    )
    ts_ev = extract_ts_skeleton(ts_src, "web/orders.tsx")
    rs_ev = extract_rust_skeleton(rs_src, "src/budget.rs")
    sql_ev = extract_sql_skeleton(sql_src, "db/schema.sql")
    assert {e.event_id for e in ts_ev} == {"web/orders.tsx::OrderRow", "web/orders.tsx::fetchOrder"}
    assert {e.event_id for e in rs_ev} == {"src/budget.rs::Budget", "src/budget.rs::apply_budget"}
    assert {e.event_id for e in sql_ev} == {"db/schema.sql::invoices"}
    assert sql_ev[0].band == "TYPES"

    py_src = (
        "def compute_fee(amount: int) -> int:\n    return amount * 2\n\n"
        "def settle_order(amount: int) -> int:\n    return compute_fee(amount) + 1\n\n"
        "def unrelated_helper(x: int) -> int:\n    return x - 1\n"
    )
    py_ev = extract_python_skeleton(py_src, "core/billing.py")
    edges = extract_call_edges(py_ev, {"core/billing.py": py_src})
    assert "core/billing.py::settle_order" in edges["core/billing.py::compute_fee"]

    ducked = compress_skeleton(
        py_ev,
        sidechain_key_ids=("core/billing.py::compute_fee",),
        neighbor_ids=edges["core/billing.py::compute_fee"],
    )
    by_id = {ce.event.event_id: ce for ce in ducked.events}
    assert by_id["core/billing.py::compute_fee"].mode == "full"
    assert by_id["core/billing.py::settle_order"].mode == "stub"
    assert by_id["core/billing.py::settle_order"].reason == "neighbor_guard"


def test_frozen_prefix_session_keeps_kv_cache_byte_stable_across_turns():
    from prism.skeleton import FrozenPrefixSession

    sources, events = _core()
    sess = FrozenPrefixSession(events, sources, sidechain_key_ids=("prism/skeleton.py::compress_skeleton",))
    t1 = sess.turn_one()
    t2 = sess.append_delta(hydrate_ids=("prism/bands.py::multiband_compress_bands",))
    t3 = sess.append_delta(focus_cue_ids=("prism/skeleton.py::hydrate_spans",), note="Check class span end.")

    assert t1.prefix_intact and t2.prefix_intact and t3.prefix_intact
    assert t2.prefix_sha256 == t1.prefix_sha256 == t3.prefix_sha256
    assert t2.prompt_text.startswith(t1.prompt_text)
    assert t3.prompt_text.startswith(t2.prompt_text)
    assert t2.cache_savings_ratio > 2.0
    assert t3.effective_cached_cost < t3.naive_rerender_cost

    # Intentional reset across phase switch marks prefix_intact=False and bumps prefix_busts
    t4 = sess.reset_prefix(sidechain_key_ids=("prism/skeleton.py::hydrate_spans",))
    assert t4.prefix_intact is False and sess.prefix_busts == 1
