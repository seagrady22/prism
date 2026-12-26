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
CORE = ("prism/skeleton_types.py", "prism/skeleton.py", "prism/bands.py", "prism/hub.py", "docs/how-prism-works.md")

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
    # Unambiguous short suffix emitted under `## path` headers hydrates identically
    hydrated_short = hydrate_spans(ranked, sources, ["::helper_boilerplate"])
    assert len(hydrated_short) == 1 and hydrated_short[0].source == hydrated[0].source
    rendered = render_skeleton(comp, sources)
    assert "## core/records.py" in rendered
    assert "[MODEL:full] ::parse_record" in rendered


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
    # Default path grouping (`## path` + `::symbol`) strictly saves tokens over flat per-line paths.
    flat = render_skeleton(comp, sources, suppress_repeat_headers=False)
    flat_shown = estimate_tokens(flat)
    assert shown < flat_shown
    assert abs(comp.compressed_total_tokens - flat_shown) <= 0.02 * flat_shown
    for ce in comp.events:
        ev = ce.event
        short_id = ev.event_id[len(ev.path):] if ev.event_id.startswith(ev.path) and len(ev.event_id) > len(ev.path) else ev.event_id
        assert f"## {ev.path}" in text
        assert f"[{ev.band}:{ce.mode}] {short_id} (L{ev.start_line}-L{ev.end_line})" in text
        assert f"[{ev.band}:{ce.mode}] {ev.event_id} (L{ev.start_line}-L{ev.end_line})" in flat


def test_hydrate_spans_short_suffix_and_fail_closed_ambiguity():
    src_a = "def shared() -> int:\n    return 1\n\ndef unique_a() -> int:\n    return 2\n"
    src_b = "def shared() -> int:\n    return 9\n"
    evs = extract_python_skeleton(src_a, "a.py") + extract_python_skeleton(src_b, "b.py")
    sources = {"a.py": src_a, "b.py": src_b}
    # Unique short suffix resolves cleanly; ambiguous `::shared` fails closed (never guesses!)
    got_unique = hydrate_spans(evs, sources, ["::unique_a"])
    assert len(got_unique) == 1 and got_unique[0].event_id == "a.py::unique_a"
    assert hydrate_spans(evs, sources, ["::shared"]) == ()
    # Full canonical ID disambiguates cleanly
    got_exact = hydrate_spans(evs, sources, ["b.py::shared"])
    assert len(got_exact) == 1 and "return 9" in got_exact[0].source


def test_a_task_shows_the_entries_it_names_in_full():
    _, events = _core()
    modes = {ce.event.event_id: ce.mode for ce in compress_skeleton(events, task="where are tokens estimated?").events}
    assert modes["prism/skeleton_types.py::estimate_tokens"] == "full"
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
    assert "## pkg/rec.py" in out
    assert "[MODEL:full] ::parse (L33-L37)" in out
    assert "## README.md" in out
    assert "#usage-2" in out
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


CPP_HEADER = r'''#pragma once

// Exact IEEE-754 header preamble comment.
// Second preamble line.
#pragma STDC FP_CONTRACT OFF

#include <array>
#include <cstdint>
#include <optional>
#include <span>
#include <string_view>

namespace demo::math {

enum class Mode : std::uint8_t {
    Exact = 0,
    Fast = 1,
};

struct Pair {
    double hi;
    double lo;
};

inline constexpr std::size_t kTableLen = 2;
inline constexpr std::array<Pair, kTableLen> kPairs = {{
    {1.0, 0.0},
    {2.0, 0.5},
}};

static_assert(kTableLen == 2, "expected two pairs");

/* Multi-line block comment with fake braces { } and fake class Fake {} */
template <typename T>
requires std::integral<T>
class Accumulator {
public:
    explicit constexpr Accumulator(T init) noexcept : acc_{init}, count_(0) {
        // String and raw string braces must never break brace matching:
        const char* s = "not { a } block // nope";
        const char ch = '}';
        const char* raw = R"tag( } { /* fake */ )tag";
        (void)s; (void)ch; (void)raw;
    }

    constexpr ~Accumulator() noexcept = default;

    constexpr void add(T x) noexcept {
        acc_ += x;
        ++count_;
    }

    constexpr T operator()(T delta) const noexcept { return acc_ + delta; }

    explicit constexpr operator bool() const noexcept { return count_ > 0; }

private:
    T acc_{};
    std::size_t count_ = 0;
};

// Multi-line free function with trailing return type.
inline auto combine_pairs(std::span<const Pair> xs,
                          Mode mode) noexcept
    -> std::optional<double> {
    if (xs.empty()) {
        return std::nullopt;
    }
    double sum = 0.0;
    for (const auto& p : xs) {
        sum += mode == Mode::Exact ? (p.hi + p.lo) : p.hi;
    }
    return sum;
}

} // namespace demo::math
'''

C_ABI_HEADER = r'''#ifndef DEMO_CABI_H
#define DEMO_CABI_H

#include <stddef.h>
#include <stdint.h>

#define DEMO_MAX_LEN 64u
#define DEMO_CLAMP(x, lo, hi) \
    ((x) < (lo) ? (lo) : ((x) > (hi) ? (hi) : (x)))

#ifdef __cplusplus
extern "C" {
#endif

typedef struct DemoState {
    double total;
    uint32_t count;
} DemoState;

typedef struct {
    int32_t code;
} DemoAnonTag;

enum DemoStatus {
    DEMO_OK = 0,
    DEMO_ERR = 1,
};

struct DemoNode;

struct DemoNode* demo_alloc_node(int32_t code);

int32_t demo_eval(const DemoState* st,
                  size_t len,
                  double* out);

#ifdef __cplusplus
}
#endif
#endif
'''

CPP_IMPL = r'''#include "demo_cabi.h"

namespace {

inline double helper_scale(double x) noexcept {
    return x * 2.0;
}

} // namespace

class Widget {
public:
    void reset() noexcept;
};

void Widget::reset() noexcept {
    const int n = 1'000;
    (void)n;
}

void RemoteWidget::ping() noexcept {
    return;
}

extern "C" {

int32_t demo_eval(const DemoState* st,
                  size_t len,
                  double* out) {
    if (!st || !out) {
        return DEMO_ERR;
    }
    *out = helper_scale(st->total) + static_cast<double>(len);
    return DEMO_OK;
}

} // extern "C"
'''


def test_cpp_header_extracts_all_constructs_with_exact_non_overlapping_spans():
    from prism import SUPPORTED_SKELETON_SUFFIXES, extract_cpp_skeleton

    assert {".h", ".hpp", ".cpp", ".cc"} <= SUPPORTED_SKELETON_SUFFIXES
    events = extract_skeleton(CPP_HEADER, "include/demo/math_core.hpp")
    assert events == extract_cpp_skeleton(CPP_HEADER, "include/demo/math_core.hpp")

    by_short = {e.event_id.split("::", 1)[1]: e for e in events}
    expected_syms = {
        "__doc__",
        "imports",
        "demo.math",
        "demo.math.Mode",
        "demo.math.Pair",
        "demo.math.kTableLen",
        "demo.math.kPairs",
        "demo.math.Accumulator",
        "demo.math.Accumulator.Accumulator",
        "demo.math.Accumulator.~Accumulator",
        "demo.math.Accumulator.add",
        "demo.math.Accumulator.operator()",
        "demo.math.Accumulator.operator_bool",
        "demo.math.Accumulator._fields",
        "demo.math.combine_pairs",
    }
    assert expected_syms <= set(by_short)
    assert any(s.startswith("demo.math.static_assert@L") for s in by_short)

    # Exact kinds & bands
    assert by_short["__doc__"].kind == "doc"
    assert by_short["imports"].kind == "imports"
    assert by_short["demo.math"].kind == "block"
    assert by_short["demo.math.Mode"].kind == "class" and by_short["demo.math.Mode"].band == "TYPES"
    assert by_short["demo.math.Pair"].kind == "class" and by_short["demo.math.Pair"].band == "TYPES"
    assert by_short["demo.math.kPairs"].kind == "const"
    assert by_short["demo.math.Accumulator"].kind == "class"
    assert by_short["demo.math.Accumulator.add"].kind == "method"
    assert by_short["demo.math.combine_pairs"].kind == "func"

    # Zero line overlaps across all emitted spans
    covered = [ln for e in events for ln in range(e.start_line, e.end_line + 1)]
    assert len(covered) == len(set(covered)), "C++ spans must never overlap"

    # Exact lossless hydration for class (including trailing private fields & closing `};`),
    # namespace (including closing brace), multi-line constexpr, and multi-line function
    lines = CPP_HEADER.splitlines()
    for ev in events:
        (sp,) = hydrate_spans(events, {"include/demo/math_core.hpp": CPP_HEADER}, [ev.event_id])
        assert sp.source == "\n".join(lines[sp.start_line - 1 : sp.end_line])

    (acc_span,) = hydrate_spans(events, {"include/demo/math_core.hpp": CPP_HEADER}, ["include/demo/math_core.hpp::demo.math.Accumulator"])
    assert "/* Multi-line block comment" in acc_span.source
    assert "std::size_t count_ = 0;" in acc_span.source
    assert acc_span.source.rstrip().endswith("};")

    (ns_span,) = hydrate_spans(events, {"include/demo/math_core.hpp": CPP_HEADER}, ["include/demo/math_core.hpp::demo.math"])
    assert ns_span.source.startswith("namespace demo::math {")
    assert ns_span.source.rstrip().endswith("} // namespace demo::math")

    (fn_span,) = hydrate_spans(events, {"include/demo/math_core.hpp": CPP_HEADER}, ["include/demo/math_core.hpp::demo.math.combine_pairs"])
    assert "// Multi-line free function" in fn_span.source
    assert "return sum;" in fn_span.source and fn_span.source.rstrip().endswith("}")


def test_c_abi_header_and_cpp_impl_call_edges_and_frozen_prefix():
    from prism.skeleton import FrozenPrefixSession, extract_call_edges

    h_ev = extract_skeleton(C_ABI_HEADER, "include/demo_cabi.h")
    cpp_ev = extract_skeleton(CPP_IMPL, "src/demo_cabi.cc")
    h_syms = {e.event_id.split("::", 1)[1]: e for e in h_ev}
    cpp_syms = {e.event_id.split("::", 1)[1]: e for e in cpp_ev}

    # Include guard DEMO_CABI_H is skipped; real #define constants & multi-line macro are extracted
    assert "DEMO_CABI_H" not in h_syms
    assert "DEMO_MAX_LEN" in h_syms and h_syms["DEMO_MAX_LEN"].kind == "const"
    assert "DEMO_CLAMP" in h_syms and h_syms["DEMO_CLAMP"].end_line > h_syms["DEMO_CLAMP"].start_line
    assert "extern_c" in h_syms and h_syms["extern_c"].kind == "block"
    assert {"DemoState", "DemoAnonTag", "DemoStatus"} <= set(h_syms)
    assert all(h_syms[k].band == "TYPES" for k in ("DemoState", "DemoAnonTag", "DemoStatus"))
    # Elaborated return type `struct DemoNode* demo_alloc_node(...)` is a func, NOT a struct!
    assert "demo_alloc_node" in h_syms and h_syms["demo_alloc_node"].kind == "func"
    assert "demo_eval" in h_syms and h_syms["demo_eval"].kind == "func"

    # In-class method decl + out-of-line member definitions, anonymous namespace, extern "C" in .cc
    assert "anonymous_namespace" in cpp_syms
    assert "helper_scale" in cpp_syms and cpp_syms["helper_scale"].kind == "func"
    assert "Widget" in cpp_syms and cpp_syms["Widget"].kind == "class"
    assert "Widget.reset" in cpp_syms and cpp_syms["Widget.reset"].kind == "method"
    assert "Widget.reset@L16" in cpp_syms and cpp_syms["Widget.reset@L16"].kind == "func"
    assert "RemoteWidget.ping" in cpp_syms and cpp_syms["RemoteWidget.ping"].kind == "func"
    assert "extern_c" in cpp_syms and "demo_eval" in cpp_syms

    # Cross-file call edges & FrozenPrefixSession lossless hydration
    sources = {"include/demo_cabi.h": C_ABI_HEADER, "src/demo_cabi.cc": CPP_IMPL}
    all_ev = h_ev + cpp_ev
    edges = extract_call_edges(all_ev, sources)
    assert "src/demo_cabi.cc::demo_eval" in edges["src/demo_cabi.cc::helper_scale"]
    assert "src/demo_cabi.cc::demo_eval" in edges["include/demo_cabi.h::DemoState"]

    sess = FrozenPrefixSession(all_ev, sources, sidechain_key_ids=("src/demo_cabi.cc::helper_scale",))
    t1 = sess.turn_one()
    t2 = sess.append_delta(hydrate_ids=("include/demo_cabi.h::DemoState", "src/demo_cabi.cc::demo_eval"))
    assert t1.prefix_intact and t2.prefix_intact
    assert t2.prompt_text.startswith(t1.prompt_text)
    assert "typedef struct DemoState" in t2.prompt_text
    assert "helper_scale(st->total)" in t2.prompt_text

    # C++ test file band classification
    assert infer_se_band("tests/math_core_test.cpp") == "UNIT"
    assert infer_se_band("native/billing_test.cc") == "UNIT"


def test_cli_walks_cpp_and_c_files_and_compresses(tmp_path, capsys, monkeypatch):
    (tmp_path / "include").mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / "include" / "math_core.hpp").write_text(CPP_HEADER, encoding="utf-8")
    (tmp_path / "include" / "demo_cabi.h").write_text(C_ABI_HEADER, encoding="utf-8")
    (tmp_path / "src" / "demo_cabi.cc").write_text(CPP_IMPL, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main(["include", "src", "--task", "combine pairs exact mode"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("# PRISM SKELETON: ")
    assert "## include/math_core.hpp" in out
    assert "[MODEL:full] ::demo.math.combine_pairs" in out
    assert "## include/demo_cabi.h" in out
    assert "::DemoState" in out
    assert "## src/demo_cabi.cc" in out
    assert "::demo_eval" in out


TSX_COMPONENT = '''import Link from "next/link";
import { type FuelContract } from "@/lib/api";

/**
 * Module doc comment describing fuel contracts UI.
 */

function money(n: number | null) {
  if (n == null) return "—";
  return `$${n.toFixed(4)}`;
}

/** Threshold near the band. */
const NEAR = 0.25;

function Standing({ c }: { c: FuelContract }) {
  const room = c.headroom ?? 0;
  const near = room <= NEAR;
  return (
    <p
      className={`mt-3 ${
        near ? "border-amber-300" : "border-gray-200"
      }`}
    >
      Today's room: {money(room)}
    </p>
  );
}

const TONE: Record<FuelContract["status"], string> = {
  billed: "emerald",
  unbilled: "red",
};

function findingTone(ok: boolean): "danger" | "warning" | "neutral" {
  return ok ? "neutral" : "danger";
}

function Group({
  title,
  items,
}: {
  title: string;
  items: FuelContract[];
}) {
  if (items.length === 0) return null;
  return (
    <section>
      <h3>{title.replace(/\\.$/, "")}</h3>
      {items.map((c) => (
        <Standing key={c.job} c={c} />
      ))}
    </section>
  );
}
'''


def test_ts_tsx_extractor_handles_destructured_typed_props_templates_and_imports():
    from prism.skeleton import extract_ts_skeleton

    evs = extract_ts_skeleton(TSX_COMPONENT, "ui/components/FuelContracts.tsx")
    by_sym = {e.event_id.split("::", 1)[1]: e for e in evs}
    assert {
        "imports",
        "__doc__",
        "money",
        "NEAR",
        "Standing",
        "TONE",
        "findingTone",
        "Group",
    } <= set(by_sym)

    # Zero line overlaps across all emitted spans
    covered = [ln for e in evs for ln in range(e.start_line, e.end_line + 1)]
    assert len(covered) == len(set(covered)), "TSX spans must never overlap"

    # Destructured typed props must NEVER truncate to 1-line stubs!
    lines = TSX_COMPONENT.splitlines()
    for sym in ("Standing", "Group", "findingTone", "money", "TONE"):
        (sp,) = hydrate_spans(evs, {"ui/components/FuelContracts.tsx": TSX_COMPONENT}, [by_sym[sym].event_id])
        assert sp.source == "\n".join(lines[sp.start_line - 1 : sp.end_line])
        assert sp.end_line > sp.start_line
        assert sp.source.rstrip().endswith(("}", "};"))

    (st_sp,) = hydrate_spans(evs, {"ui/components/FuelContracts.tsx": TSX_COMPONENT}, [by_sym["Standing"].event_id])
    assert "Today's room" in st_sp.source and "</p>" in st_sp.source
    (grp_sp,) = hydrate_spans(evs, {"ui/components/FuelContracts.tsx": TSX_COMPONENT}, [by_sym["Group"].event_id])
    assert "</section>" in grp_sp.source and "replace" in grp_sp.source


def test_extract_call_edges_blocks_to_dict_fanout_and_cross_file_private_leakage():
    from prism.skeleton import extract_call_edges

    src_a = (
        "__all__ = ['alpha']\n\n"
        "class AlphaBox:\n"
        "    def to_dict(self) -> dict:\n"
        "        return {'k': 1}\n\n"
        "def _private_check(x: int) -> int:\n"
        "    return x + 1\n\n"
        "def alpha(x: int) -> dict:\n"
        "    box = AlphaBox()\n"
        "    val = _private_check(x)\n"
        "    return box.to_dict()\n"
    )
    src_b = (
        "class BetaBox:\n"
        "    def to_dict(self) -> dict:\n"
        "        return {'b': 2}\n\n"
        "def _private_check(x: int) -> int:\n"
        "    return x * 2\n\n"
        "def beta(x: int) -> int:\n"
        "    return _private_check(x)\n"
    )
    sources = {"pkg/a.py": src_a, "pkg/b.py": src_b}
    evs = extract_python_skeleton(src_a, "pkg/a.py") + extract_python_skeleton(src_b, "pkg/b.py")
    edges = extract_call_edges(evs, sources, directed=True)

    # alpha mentions AlphaBox -> links to AlphaBox.to_dict, NEVER BetaBox.to_dict or __all__!
    alpha_out = set(edges.get("pkg/a.py::alpha", ()))
    assert "pkg/a.py::AlphaBox.to_dict" in alpha_out
    assert "pkg/b.py::BetaBox.to_dict" not in alpha_out
    assert "pkg/a.py::__all__" not in alpha_out
    # Private _private_check stays scoped to same file, never leaks across a.py <-> b.py!
    assert "pkg/a.py::_private_check" in alpha_out
    assert "pkg/b.py::_private_check" not in alpha_out
    beta_out = set(edges.get("pkg/b.py::beta", ()))
    assert "pkg/b.py::_private_check" in beta_out
    assert "pkg/a.py::_private_check" not in beta_out


def test_extract_call_edges_skeptic_regressions():
    import time
    from prism.skeleton import extract_call_edges

    # 1) Same-class method priority: self.render() inside Box links Box.render, NOT module-level render()
    src_cls = (
        "def render() -> str:\n"
        "    return 'global'\n\n"
        "class Box:\n"
        "    def render(self) -> str:\n"
        "        return 'box'\n\n"
        "    def go(self) -> str:\n"
        "        return self.render()\n"
    )
    evs_cls = extract_skeleton(src_cls, "pkg/box.py")
    edges_cls = extract_call_edges(evs_cls, {"pkg/box.py": src_cls}, directed=True)
    go_out = set(edges_cls.get("pkg/box.py::Box.go", ()))
    assert "pkg/box.py::Box.render" in go_out
    assert "pkg/box.py::render" not in go_out

    # 2) Same-named wrapper in another file does not shadow cross-file target with same name
    js_a = "function load(x) {\n  return backend.load(x);\n}\n"
    js_b = "function load(x) {\n  return x + 1;\n}\n"
    evs_js = extract_skeleton(js_a, "web/a.js") + extract_skeleton(js_b, "web/backend.js")
    edges_js = extract_call_edges(evs_js, {"web/a.js": js_a, "web/backend.js": js_b}, directed=True)
    assert "web/backend.js::load" in edges_js.get("web/a.js::load", ())

    # 3) Explicit external class Remote().render() links Remote.render, NOT unrelated sole local Local.render
    src_loc = (
        "class Local:\n"
        "    def render(self) -> int:\n"
        "        return 1\n\n"
        "def caller() -> int:\n"
        "    return Remote().render()\n"
    )
    src_rem = (
        "class Remote:\n"
        "    def render(self) -> int:\n"
        "        return 2\n"
    )
    evs_rm = extract_skeleton(src_loc, "pkg/loc.py") + extract_skeleton(src_rem, "pkg/rem.py")
    edges_rm = extract_call_edges(evs_rm, {"pkg/loc.py": src_loc, "pkg/rem.py": src_rem}, directed=True)
    caller_out = set(edges_rm.get("pkg/loc.py::caller", ()))
    assert "pkg/rem.py::Remote.render" in caller_out
    assert "pkg/loc.py::Local.render" not in caller_out

    # 4) Private helpers in pkg/__init__.py & 2-char io.py link when imported; __secret stays private
    src_init = "def _pkg_helper() -> int:\n    return 7\n"
    src_io = "def _io_read() -> int:\n    return 9\n"
    src_priv = "def __secret() -> int:\n    return 42\n"
    src_use = (
        "from pkg import _pkg_helper\n"
        "from io import _io_read\n\n"
        "def run() -> int:\n"
        "    return _pkg_helper() + _io_read() + __secret()\n"
    )
    p_srcs = {
        "pkg/__init__.py": src_init,
        "core/io.py": src_io,
        "other/vault.py": src_priv,
        "app/use.py": src_use,
    }
    p_evs = [e for p, s in p_srcs.items() for e in extract_skeleton(s, p)]
    p_edges = extract_call_edges(p_evs, p_srcs, directed=True)
    use_out = set(p_edges.get("app/use.py::run", ()))
    assert "pkg/__init__.py::_pkg_helper" in use_out
    assert "core/io.py::_io_read" in use_out
    assert "other/vault.py::__secret" not in use_out

    # 5) Comment-only `// hit();` and `/* hit(); */` in JS/C never fabricate edges
    js_caller = "function main() {\n  // hit();\n  /* hit(); */\n  return 0;\n}\n"
    js_target = "function hit() {\n  return 1;\n}\n"
    evs_c = extract_skeleton(js_caller, "app/main.js") + extract_skeleton(js_target, "app/hit.js")
    edges_c = extract_call_edges(evs_c, {"app/main.js": js_caller, "app/hit.js": js_target}, directed=True)
    assert "app/hit.js::hit" not in edges_c.get("app/main.js::main", ())

    # 6) O(N) scaling check on 400 files sharing method name `render` (no O(N^2) blowup)
    many_srcs = {
        f"mod/f{i}.py": (
            f"class Box{i}:\n"
            f"    def render(self) -> int:\n"
            f"        return {i}\n\n"
            f"    def go(self) -> int:\n"
            f"        return self.render()\n"
        )
        for i in range(400)
    }
    many_evs = [e for p, s in many_srcs.items() for e in extract_skeleton(s, p)]
    t0 = time.perf_counter()
    many_edges = extract_call_edges(many_evs, many_srcs, directed=True)
    elapsed = time.perf_counter() - t0
    assert elapsed < 2.0, f"expected linear-time extraction, took {elapsed:.2f}s"
    assert many_edges.get("mod/f0.py::Box0.go") == ("mod/f0.py::Box0.render",)
    assert many_edges.get("mod/f399.py::Box399.go") == ("mod/f399.py::Box399.render",)


def test_extract_ast_seam_edges_v18_skeptic_regressions():
    from prism.skeleton import extract_ast_seam_edges

    # 1) Dotted param shadowing, method-scope isolation, class base isolation, sequential import rebinds,
    #    local variable/lambda/comprehension shadowing, module-level If/Try imports, package __init__ precedence,
    #    dual pkg/__init__.py symbol + pkg/hit.py submodule, and last-def shadowing!
    sources = {
        "a/__init__.py": "class Base:\n    pass\n\ndef hit():\n    return 'a_pkg'\n",
        "a.py": "def hit():\n    return 'a_mod'\n",
        "b.py": "class Base:\n    pass\n\ndef hit():\n    return 'b'\n",
        "pkg/__init__.py": "def hit():\n    return 'pkg_init_hit'\n",
        "pkg/hit.py": "def other():\n    return 'pkg_sub_other'\n",
        "pkg/b.py": "def hit():\n    return 'pkg_b'\n",
        "main.py": (
            "import a\n"
            "import pkg.b\n"
            "from a import Base\n"
            "from pkg import hit as pkg_hit\n"
            "if True:\n"
            "    from b import hit as cond_hit\n\n"
            "def dotted_shadow(pkg):\n"
            "    return pkg.b.hit()\n\n"
            "def seq_rebind():\n"
            "    import a as x\n"
            "    v1 = x.hit()\n"
            "    import b as x\n"
            "    v2 = x.hit()\n"
            "    return v1, v2\n\n"
            "def last_wins_rebind():\n"
            "    import a as x\n"
            "    import b as x\n"
            "    return x.hit()\n\n"
            "def local_shadow():\n"
            "    cond_hit = lambda: 0\n"
            "    return cond_hit()\n\n"
            "def use_cond_and_pkg():\n"
            "    return cond_hit(), pkg_hit(), pkg_hit.other(), a.hit()\n\n"
            "class C(Base):\n"
            "    def f(self):\n"
            "        from b import Base\n"
            "        import a as x\n"
            "        return x.hit()\n\n"
            "    def g(self, x):\n"
            "        return x.hit()\n\n"
            "def dup():\n"
            "    return a.hit()\n\n"
            "def dup():\n"
            "    return 1\n\n"
            "def call_dup():\n"
            "    return dup()\n\n"
            "def cond_fallback(flag):\n"
            "    if flag:\n"
            "        from b import hit as opt_hit\n"
            "    else:\n"
            "        opt_hit = None\n"
            "    return opt_hit()\n"
        ),
    }
    evs = [e for p, s in sources.items() for e in extract_skeleton(s, p)]
    out_e, _ = extract_ast_seam_edges(evs, sources)
    dsts = lambda eid: {d for d, _ in out_e.get(eid, ())}

    # Dotted param shadowing blocks pkg.b.hit()
    assert "pkg/b.py::hit" not in dsts("main.py::dotted_shadow")
    # Sequential rebind resolves BOTH a and b in order; double import resolves ONLY b
    assert {"a/__init__.py::hit", "b.py::hit"} <= dsts("main.py::seq_rebind")
    assert dsts("main.py::last_wins_rebind") == {"b.py::hit"}
    # Local lambda assignment shadows module import
    assert "b.py::hit" not in dsts("main.py::local_shadow")
    # Module-level `if True:` import, package `__init__.py` precedence over `a.py`, and dual `pkg/__init__.py` + `pkg/hit.py`
    u_dsts = dsts("main.py::use_cond_and_pkg")
    assert {"b.py::hit", "pkg/__init__.py::hit", "pkg/hit.py::other", "a/__init__.py::hit"} <= u_dsts
    assert "a.py::hit" not in u_dsts
    # Class base resolves to `a/__init__.py::Base`, NOT method-local `b.py::Base`; `C.g(self, x)` is NOT polluted by `C.f`!
    assert "a/__init__.py::Base" in dsts("main.py::C")
    assert "b.py::Base" not in dsts("main.py::C")
    assert "a/__init__.py::hit" not in dsts("main.py::C.g")
    # Duplicate `def dup()` binds caller to the later `dup@L...`, NOT the superseded first one
    dup_targets = dsts("main.py::call_dup")
    assert any(t.startswith("main.py::dup@L") for t in dup_targets)
    assert "main.py::dup" not in dup_targets
    # Conditional `if flag: from b import hit else: hit = None` preserves import across branches!
    assert "b.py::hit" in dsts("main.py::cond_fallback")


def test_calls_below_700_branches_are_still_linked() -> None:
    """Each `elif` lies inside the one before. Past Python's limit for functions that call themselves, the text decides."""
    from prism.skeleton import extract_ast_seam_edges

    branches = "".join(f"    elif n == {i}:\n        return pay.rate({i})\n" for i in range(1, 700))
    sources = {
        "pay.py": "def rate(hours):\n    return hours * 40\n",
        "pick.py": f"import pay\n\n\ndef pick(n):\n    if n == 0:\n        return None\n{branches}    return last()\n\n\ndef last():\n    return pay.rate(1)\n",
    }
    out, _ = extract_ast_seam_edges([e for p, s in sources.items() for e in extract_skeleton(s, p)], sources)
    assert {callee for callee, _ in out["pick.py::pick"]} == {"pay.py::rate", "pick.py::last"}
    assert dict(out["pick.py::last"]) == {"pay.py::rate": "mod_call:pay.rate"}


def test_render_skeleton_call_edges_and_private_def_stub_priority() -> None:
    """Fix 3: optional call_edges appends compact callable edges (filtering constants) and prioritizes defs over constants."""
    from prism.skeleton import extract_call_edges

    consts_src = "\n".join(f"FLAG_{i} = {i}" for i in range(60)) + "\n\ndef _low_level_helper(x: int) -> int:\n    return x + 1\n"
    caller_src = (
        "from mod_consts import FLAG_1, _low_level_helper\n\n"
        "def _dispatch_native(n: int) -> int:\n"
        "    return _low_level_helper(n + FLAG_1)\n"
    )
    sources = {"mod_consts.py": consts_src, "mod_caller.py": caller_src}
    evs = extract_skeleton(consts_src, "mod_consts.py") + extract_skeleton(caller_src, "mod_caller.py")
    edges = extract_call_edges(evs, sources, directed=True)

    # compress_skeleton keeps private callable stubs ahead of noisy constants
    comp = compress_skeleton(evs)
    by_id = {ce.event.event_id: ce for ce in comp.events}
    assert by_id["mod_consts.py::_low_level_helper"].mode in ("stub", "full")
    assert by_id["mod_caller.py::_dispatch_native"].mode in ("stub", "full")

    # render_skeleton(call_edges=None) omits call-edge suffixes; with call_edges it appends callable targets only (no FLAG_1!)
    comp_stub = compress_skeleton(evs, sidechain_key_ids=("mod_consts.py::_low_level_helper",))
    plain = render_skeleton(comp_stub, sources)
    plain_caller = next(ln for ln in plain.splitlines() if "::_dispatch_native" in ln)
    assert "-> _low_level_helper" not in plain_caller

    with_edges = render_skeleton(comp_stub, sources, call_edges=edges)
    caller_line = next(ln for ln in with_edges.splitlines() if "::_dispatch_native" in ln)
    assert "-> mod_consts.py::_low_level_helper@L62" in caller_line
    assert "FLAG_1" not in caller_line

    # Blind mode ignores call_edges (zero identifier leakage)
    blind_out = render_skeleton(comp_stub, sources, blind=True, call_edges=edges)
    assert "_low_level_helper" not in blind_out


def test_cross_file_call_edge_qualification_disambiguates_basenames_and_respects_bcj() -> None:
    """v0.24.0 Deliverable 1: cross-file edges qualify as file::sym@Lstart (disambiguating duplicate basenames); same-file stays compact; BCJ omits @Lstart."""
    from prism.skeleton import _build_short_path_labels

    src_cli = (
        "from skel import main as skel_main\n\n"
        "def _local_helper() -> int:\n"
        "    return 1\n\n"
        "def main() -> int:\n"
        "    return skel_main() + _local_helper()\n"
    )
    src_skel = (
        "def helper() -> int:\n"
        "    return 7\n\n"
        "def main() -> int:\n"
        "    return helper()\n"
    )
    sources = {"prism/cli.py": src_cli, "prism/skel.py": src_skel}
    evs = extract_skeleton(src_cli, "prism/cli.py") + extract_skeleton(src_skel, "prism/skel.py")
    edges = {
        "prism/cli.py::main": ("prism/skel.py::main", "prism/cli.py::_local_helper"),
        "prism/skel.py::main": ("prism/skel.py::helper",),
    }
    comp = compress_skeleton(evs)
    # Force stub/addr rendering by requesting stub modes via CompressedEvent
    from prism.skeleton import CompressedEvent, CompressedSkeleton

    stub_comp = CompressedSkeleton(
        events=tuple(CompressedEvent(e, "stub", e.stub_tokens, "test") for e in evs),
        raw_total_tokens=comp.raw_total_tokens,
        compressed_total_tokens=sum(e.stub_tokens for e in evs),
        compression_ratio=1.0,
        per_band_raw={},
        per_band_compressed={},
        sidechain_active=False,
    )
    rendered = render_skeleton(stub_comp, sources, call_edges=edges)
    cli_main_line = next(ln for ln in rendered.splitlines() if "::main (L6-L7)" in ln)
    skel_main_line = next(ln for ln in rendered.splitlines() if "::main (L4-L5)" in ln)
    # Cross-file main -> skel.py::main@L4 (eliminates confusing `main -> main` self-loop!), same-file stays compact `_local_helper`
    assert "-> skel.py::main@L4, _local_helper" in cli_main_line
    assert "-> helper" in skel_main_line

    # position_independent=True (BCJ) omits volatile @Lstart while keeping cross-file qualification
    bcj = render_skeleton(stub_comp, sources, call_edges=edges, position_independent=True)
    bcj_cli = next(ln for ln in bcj.splitlines() if "::main:" in ln and "skel.py::main" in ln)
    assert "-> skel.py::main, _local_helper" in bcj_cli
    assert "@L4" not in bcj_cli

    # Colliding basenames (`pkg_a/utils.py` vs `pkg_b/utils.py`) disambiguate with shortest unique relative suffix
    src_a = "def calc() -> int:\n    return 1\n"
    src_b = "\n\ndef calc() -> int:\n    return 2\n"
    src_c = "def run() -> int:\n    return calc()\n"
    ev_a = extract_skeleton(src_a, "src/pkg_a/utils.py")
    ev_b = extract_skeleton(src_b, "src/pkg_b/utils.py")
    ev_c = extract_skeleton(src_c, "src/app/runner.py")
    all_c = ev_a + ev_b + ev_c
    comp_c = CompressedSkeleton(
        events=tuple(CompressedEvent(e, "stub", e.stub_tokens, "test") for e in all_c),
        raw_total_tokens=100,
        compressed_total_tokens=50,
        compression_ratio=2.0,
        per_band_raw={},
        per_band_compressed={},
        sidechain_active=False,
    )
    dup_edges = {"src/app/runner.py::run": ("src/pkg_a/utils.py::calc", "src/pkg_b/utils.py::calc")}
    dup_out = render_skeleton(
        comp_c,
        {"src/pkg_a/utils.py": src_a, "src/pkg_b/utils.py": src_b, "src/app/runner.py": src_c},
        call_edges=dup_edges,
    )
    run_line = next(ln for ln in dup_out.splitlines() if "::run (L1-L2)" in ln)
    assert "pkg_a/utils.py::calc@L1" in run_line
    assert "pkg_b/utils.py::calc@L3" in run_line
    # Windows backslash paths normalize cleanly during basename disambiguation
    win_lbls = _build_short_path_labels(["src\\pkg_a\\utils.py", "src\\pkg_b\\utils.py"])
    assert win_lbls == {"src\\pkg_a\\utils.py": "pkg_a/utils.py", "src\\pkg_b\\utils.py": "pkg_b/utils.py"}


def test_extract_branch_guards_and_render_skeleton_integration() -> None:
    """v0.25.0 Deliverable 3: compact AST branch-guard / early-return / except digest & render_skeleton wiring."""
    from prism.skeleton import CompressedEvent, CompressedSkeleton, extract_branch_guards

    py_src = (
        "PRISM_OK = 0\n\n"
        "def dispatch_native(lib, items: list[str], *, flag_very_long_name_enabled: bool = False) -> dict:\n"
        "    if lib is None or not hasattr(lib, 'prism_parse_py_batch_fused'):\n"
        "        return {}\n"
        "    if not items:\n"
        "        return {}\n"
        "    def _inner_helper(xs):\n"
        "        for x in xs:\n"
        "            if x == 'skip_inner':\n"
        "                continue\n"
        "        return xs\n"
        "    if flag_very_long_name_enabled:\n"
        "        for it in items:\n"
        "            if it == 'stop':\n"
        "                break\n"
        "    try:\n"
        "        st = lib.run(items)\n"
        "        if st != PRISM_OK:\n"
        "            lib.free_batch()\n"
        "    except ValueError:\n"
        "        return {}\n"
        "    return {'ok': True}\n\n"
        "class Loader:\n"
        "    async def fetch(self, ok: bool) -> int:\n"
        "        if not ok:\n"
        "            raise RuntimeError('bad')\n"
        "        return 1\n"
    )
    evs = extract_skeleton(py_src, "pkg/dispatch.py")
    guards = extract_branch_guards(py_src, evs, max_per_event=5)

    disp_id = "pkg/dispatch.py::dispatch_native"
    meth_id = "pkg/dispatch.py::Loader.fetch"
    assert disp_id in guards
    assert meth_id in guards

    disp_guards = guards[disp_id]
    # Sorted by line number; nested _inner_helper's `x == 'skip_inner'` excluded; inner loop `break` does NOT tag outer `if flag_very_long_name_enabled:`
    lines = [ln for ln, _ in disp_guards]
    assert lines == sorted(lines)
    labels = [lbl for _, lbl in disp_guards]
    assert any("if lib is None or ..." == lbl for lbl in labels)
    assert any("if not items" == lbl for lbl in labels)
    assert any("if st != PRISM_OK" == lbl for lbl in labels)
    assert any("except ValueError" == lbl for lbl in labels)
    assert all("skip_inner" not in lbl for lbl in labels)
    assert all("flag_very_long_name_enabled" not in lbl for lbl in labels)
    # Every compacted condition stays <= 28 chars (after 'if '/'except ' prefix)
    for _, lbl in disp_guards:
        cond = lbl[3:] if lbl.startswith("if ") else (lbl[7:] if lbl.startswith("except ") else lbl)
        assert len(cond) <= 28

    assert guards[meth_id] == ((27, "if not ok"),)

    # Cap max_per_event strictly respected
    capped = extract_branch_guards(py_src, evs, max_per_event=2)
    assert len(capped[disp_id]) == 2

    # Edge cases: empty source, syntax error, non-Python file, max_per_event <= 0 all return {}
    assert extract_branch_guards("", evs) == {}
    assert extract_branch_guards("def broken(:\n    pass\n", evs) == {}
    js_src = "function run(x) { if (!x) return null; return x; }\n"
    js_evs = extract_skeleton(js_src, "web/app.js")
    assert extract_branch_guards(js_src, js_evs) == {}
    assert extract_branch_guards(py_src, evs, max_per_event=0) == {}

    # render_skeleton wiring:
    # 1. branch_guards=None preserves exact baseline (no `# guards:`)
    comp_mixed = CompressedSkeleton(
        events=(
            CompressedEvent(next(e for e in evs if e.event_id == disp_id), "stub", 20, "test"),
            CompressedEvent(next(e for e in evs if e.event_id == meth_id), "full", 20, "test"),
        ),
        raw_total_tokens=100,
        compressed_total_tokens=40,
        compression_ratio=2.5,
        per_band_raw={},
        per_band_compressed={},
        sidechain_active=False,
    )
    sources = {"pkg/dispatch.py": py_src}
    plain = render_skeleton(comp_mixed, sources)
    assert "# guards:" not in plain

    # 2. branch_guards=... renders on stub/addr ONLY (never duplicated on full body)
    annotated = render_skeleton(comp_mixed, sources, branch_guards=guards)
    stub_line = next(ln for ln in annotated.splitlines() if "::dispatch_native (" in ln)
    full_head = next(ln for ln in annotated.splitlines() if "::Loader.fetch (" in ln)
    assert "# guards: L4(if lib is None or ...), L6(if not items)" in stub_line
    assert "L19(if st != PRISM_OK)" in stub_line
    assert "L21(except ValueError)" in stub_line
    assert "# guards:" not in full_head

    # 3. blind=True ignores branch_guards (zero identifier leakage)
    blind_out = render_skeleton(comp_mixed, sources, blind=True, branch_guards=guards)
    assert "# guards:" not in blind_out
    assert "PRISM_OK" not in blind_out

    # 4. position_independent=True omits volatile L<n> prefixes while preserving compact conditions
    bcj_out = render_skeleton(comp_mixed, sources, position_independent=True, branch_guards=guards)
    bcj_stub = next(ln for ln in bcj_out.splitlines() if "::dispatch_native:" in ln)
    assert "# guards: (if lib is None or ...), (if not items)" in bcj_stub
    assert "L4(" not in bcj_stub


def test_extract_branch_guards_nested_compound_if_and_else_fallbacks() -> None:
    """Compound `if` ending in `return` must NOT swallow inner guards/excepts, and `else:` fallbacks are extracted."""
    from prism.skeleton import extract_branch_guards

    src = (
        "PRISM_OK = 0\n"
        "def dispatch_compound(lib, items):\n"
        "    if lib is not None:\n"
        "        st = lib.run(items)\n"
        "        if st != PRISM_OK:\n"
        "            return None\n"
        "        return st\n"
        "    return pure_fallback(items)\n\n"
        "def try_inside_if(flag, lib):\n"
        "    if flag:\n"
        "        try:\n"
        "            res = lib.call()\n"
        "            if res != 0:\n"
        "                return None\n"
        "        except OSError:\n"
        "            pass\n"
        "        return res\n"
        "    return None\n\n"
        "def else_fallback(lib, x):\n"
        "    if lib is not None:\n"
        "        res = lib.run(x)\n"
        "    else:\n"
        "        return _py_fallback(x)\n"
        "    return res\n\n"
        "def else_raise(ok):\n"
        "    if ok:\n"
        "        val = 1\n"
        "    else:\n"
        "        raise RuntimeError('bad')\n"
        "    return val\n\n"
        "def elif_vs_else_if(in_corpus, p_evs, fallback_ok):\n"
        "    if not in_corpus:\n"
        "        return None\n"
        "    elif p_evs is not None:\n"
        "        return None\n"
        "    else:\n"
        "        if not fallback_ok:\n"
        "            return None\n"
        "    return 1\n"
    )
    evs = extract_skeleton(src, "pkg/compound.py")
    gs = extract_branch_guards(src, evs, max_per_event=5)

    disp_labels = [lbl for _, lbl in gs["pkg/compound.py::dispatch_compound"]]
    assert "if st != PRISM_OK" in disp_labels

    try_labels = [lbl for _, lbl in gs["pkg/compound.py::try_inside_if"]]
    assert "if res != 0" in try_labels
    assert "except OSError" in try_labels

    assert gs["pkg/compound.py::else_fallback"] == ((25, "else: return _py_fallback()"),)
    assert gs["pkg/compound.py::else_raise"] == ((32, "else: raise RuntimeError"),)
    assert gs["pkg/compound.py::elif_vs_else_if"] == (
        (36, "if not in_corpus"),
        (38, "elif p_evs is not None"),
        (41, "if not fallback_ok"),
    )

    # Top-level elif stays at depth 0 (+1.0) and outranks an indented else: if (depth 1: +0.5 + 0.4 concise = 0.9)
    src_depth = (
        "def depth_rank(a, very_long_condition_name_alpha, c):\n"
        "    if a:\n"
        "        return None\n"
        "    elif very_long_condition_name_alpha:\n"
        "        return None\n"
        "    else:\n"
        "        if c:\n"
        "            return None\n"
        "    return 1\n"
    )
    evs_depth = extract_skeleton(src_depth, "pkg/depth_rank.py")
    assert extract_branch_guards(src_depth, evs_depth, max_per_event=2) == {
        "pkg/depth_rank.py::depth_rank": ((2, "if a"), (4, "elif very_long_condition_name_..."))
    }

    # Every label stays compact (<= 28 chars after optional 'if '/'elif '/'except ' prefix)
    for glist in gs.values():
        for _ln, lbl in glist:
            cond = (
                lbl[5:] if lbl.startswith("elif ")
                else (lbl[3:] if lbl.startswith("if ") else (lbl[7:] if lbl.startswith("except ") else lbl))
            )
            assert len(cond) <= 28

    # Lossless hydration round-trip remains 100% exact
    spans = hydrate_spans(evs, {"pkg/compound.py": src}, ["pkg/compound.py::dispatch_compound"])
    assert len(spans) == 1
    assert "if st != PRISM_OK:" in spans[0].source
    assert spans[0].source == "\n".join(src.splitlines()[1:8])
