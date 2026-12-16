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
