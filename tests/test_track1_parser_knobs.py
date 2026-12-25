"""Track 1: C routing, macro-swallow fix, gap collapse, `::` FM modulator, S/M/L knobs, FrameStats."""
from __future__ import annotations

import inspect
import re

import pytest

from prism.dsp_fx import (
    KNOB_PRESETS,
    apply_lookahead_soft_knee,
    apply_split_band_deesser,
    compute_frame_stats,
    select_knob_preset,
)
from prism.skeleton import (
    SUPPORTED_SKELETON_SUFFIXES,
    CompressedEvent,
    CompressedSkeleton,
    collapse_elided_gap_runs,
    compress_skeleton,
    estimate_tokens,
    extract_skeleton,
    render_skeleton,
)
from prism.synth import extract_fm_modulator

GAP_RX = re.compile(r"# \[-(\d+)L: L(\d+)-L(\d+), (\d+) elided\]")


# ------------------------------------------------------------------ fixtures (>= 300 lines each)


def _c_fixture() -> str:
    parts = [
        "#include <glib.h>",
        '#include "CL/cl.h"',
        "",
        "G_DEFINE_TYPE_WITH_CODE (FooBar, foo_bar, G_TYPE_OBJECT,",
        "                         G_IMPLEMENT_INTERFACE (FOO_TYPE_IFACE, foo_iface_init))",
        "",
        "CL_API_ENTRY cl_int CL_API_CALL",
        "clSetKernelArg(cl_kernel kernel, cl_uint arg_index, size_t arg_size,",
        "               const void *arg_value) CL_API_SUFFIX__VERSION_1_0",
        "{",
        "  if (kernel == NULL)",
        "    return CL_INVALID_KERNEL;",
        "  if (arg_index > 64)",
        "    return CL_INVALID_ARG_INDEX;",
        "  return CL_SUCCESS;",
        "}",
        "",
        "POCL_EXPORT CL_API_ENTRY cl_int CL_API_CALL",
        "POname(clReleaseKernel)(cl_kernel kernel) CL_API_SUFFIX__VERSION_1_0",
        "{",
        "  return kernel ? CL_SUCCESS : CL_INVALID_KERNEL;",
        "}",
        "",
        '__attribute__((visibility("default"))) int exported_entry(int value)',
        "{",
        "  return value + 1;",
        "}",
        "",
    ]
    for i in range(40):
        parts += [
            f"static int",
            f"foo_bar_step_{i} (FooBar *self, int amount)",
            "{",
            f"  int total = amount + {i};",
            "  if (self == NULL)",
            "    return -1;",
            f"  total *= {i + 2};",
            "  return total;",
            "}",
            "",
        ]
    parts += ["G_DEFINE_QUARK (foo-bar-error, foo_bar_error)", "", "int main(void)", "{", "  return 0;", "}"]
    return "\n".join(parts) + "\n"


def _cpp_fixture() -> str:
    parts = [
        '#include "scene/node.h"',
        "",
        "class Player : public Node {",
        "\tGDCLASS(Player, Node)",
        "",
        "\tint hp = 3;",
        "",
        "public:",
    ]
    for i in range(45):
        parts += [
            f"\tint ability_{i}(int power) {{",
            f"\t\tint scaled = power * {i + 1};",
            "\t\tif (scaled > hp) {",
            "\t\t\tscaled = hp;",
            "\t\t}",
            "\t\treturn scaled;",
            "\t}",
            "",
        ]
    parts += ["};", "", "UCLASS(Blueprintable)", "class AEnemy : public Node {", "\tGENERATED_BODY()", "public:"]
    parts += ["\tvoid Tick(float dt);", "};", "", "Q_DECLARE_METATYPE(Player)", ""]
    for i in range(6):
        parts += [f"int Player::helper_{i}(int x) {{", f"\treturn x + {i};", "}", ""]
    return "\n".join(parts) + "\n"


def _py_fixture() -> str:
    parts = ['"""Fixture module."""', "import os", "import sys", ""]
    for i in range(50):
        parts += [
            f"def handler_{i}(payload, limit={i}):",
            f'    """Handle payload {i}."""',
            "    if payload is None:",
            "        return limit",
            f"    total = len(payload) + {i}",
            "    return total",
            "",
        ]
    return "\n".join(parts) + "\n"


FIXTURES = {
    "src/foo_bar.c": _c_fixture,
    "scene/player.cpp": _cpp_fixture,
    "app/handlers.py": _py_fixture,
}


def _syms(events) -> dict[str, object]:
    return {e.event_id.split("::", 1)[-1]: e for e in events}


def _coverage(source: str, events) -> float:
    lines = source.splitlines()
    covered: set[int] = set()
    for ev in events:
        covered.update(range(ev.start_line, max(ev.end_line, ev.container_end_line) + 1))
    non_blank = [n for n, ln in enumerate(lines, 1) if ln.strip()]
    return sum(1 for n in non_blank if n in covered) / max(1, len(non_blank))


def _comp(events, modes) -> CompressedSkeleton:
    items = []
    for ev, mode in zip(events, modes):
        cost = {"full": ev.full_tokens, "stub": ev.stub_tokens, "addr": ev.addr_tokens}[mode]
        items.append(CompressedEvent(ev, mode, cost, "multiband_limit"))
    raw = sum(e.raw_tokens for e in events)
    used = sum(i.tokens_used for i in items)
    return CompressedSkeleton(tuple(items), raw, used, round(raw / max(1, used), 2), {}, {}, False)


# ------------------------------------------------------------------ 1. suffix routing


@pytest.mark.parametrize("suffix", [".c", ".cxx", ".hxx", ".hh", ".inl"])
def test_c_family_suffixes_are_routed(suffix: str) -> None:
    assert suffix in SUPPORTED_SKELETON_SUFFIXES
    events = extract_skeleton("static int add(int a, int b)\n{\n  return a + b;\n}\n", f"lib/math{suffix}")
    assert [(e.kind, e.event_id) for e in events] == [("func", f"lib/math{suffix}::add")]


def test_existing_suffixes_still_supported() -> None:
    for suffix in (".py", ".md", ".ts", ".rs", ".sql", ".h", ".hpp", ".cpp", ".cc"):
        assert suffix in SUPPORTED_SKELETON_SUFFIXES
    assert extract_skeleton("x = 1\n", "notes.txt") == ()


# ------------------------------------------------------------------ 2. macro swallow / calling conventions


def test_semicolon_free_macro_does_not_swallow_following_functions() -> None:
    src = _c_fixture()
    syms = _syms(extract_skeleton(src, "src/foo_bar.c"))
    macro = syms["G_DEFINE_TYPE_WITH_CODE"]
    assert (macro.kind, macro.start_line, macro.end_line) == ("const", 4, 5)
    assert syms["G_DEFINE_QUARK"].start_line == syms["G_DEFINE_QUARK"].end_line
    for i in range(40):
        assert syms[f"foo_bar_step_{i}"].kind == "func"
    assert syms["main"].kind == "func"


def test_calling_convention_macro_prefixes_parse_as_functions() -> None:
    syms = _syms(extract_skeleton(_c_fixture(), "src/foo_bar.c"))
    fn = syms["clSetKernelArg"]
    assert (fn.kind, fn.start_line, fn.end_line) == ("func", 7, 16)
    assert "CL_API_ENTRY cl_int CL_API_CALL" in fn.signature
    wrapped = syms["clReleaseKernel"]  # POname(clReleaseKernel)(...) with POCL_EXPORT prefix
    assert (wrapped.kind, wrapped.start_line, wrapped.end_line) == ("func", 18, 22)
    assert syms["exported_entry"].kind == "func"  # __attribute__((...)) prefix


def test_cpp_class_and_file_scope_macros() -> None:
    src = _cpp_fixture()
    syms = _syms(extract_skeleton(src, "scene/player.cpp"))
    for i in range(45):
        assert syms[f"Player.ability_{i}"].kind == "method"
    assert syms["UCLASS"].kind == "const" and syms["UCLASS"].start_line == syms["UCLASS"].end_line
    assert syms["AEnemy"].kind == "class"
    assert syms["AEnemy.Tick"].kind == "method"
    meta = syms["Q_DECLARE_METATYPE"]
    assert meta.kind == "const" and meta.start_line == meta.end_line
    for i in range(6):
        assert syms[f"Player.helper_{i}"].kind == "func"


def test_macro_fix_keeps_ordinary_declarations() -> None:
    src = (
        'MODULE_LICENSE("GPL");\n'
        "static const int TABLE[] = {1, 2, 3};\n"
        "void DO_WORK(int n);\n"
        "int MAX_OF(int a, int b) { return a > b ? a : b; }\n"
        "static Foo instance(1, 2);\n"
    )
    syms = _syms(extract_skeleton(src, "k.c"))
    assert syms["MODULE_LICENSE"].end_line == 1
    assert syms["TABLE"].kind == "const"
    assert syms["DO_WORK"].kind == "func"
    assert syms["MAX_OF"].kind == "func"
    assert syms["instance"].kind == "const"


def test_no_silent_parser_drop() -> None:
    sources = {path: make() for path, make in FIXTURES.items()}
    all_events = []
    for path, src in sources.items():
        n_lines = len(src.splitlines())
        assert n_lines >= 300, (path, n_lines)
        events = extract_skeleton(src, path)
        assert events, f"{path}: parser produced no entries"
        assert _coverage(src, events) >= 0.70, (path, _coverage(src, events))
        for ev in events:
            if ev.kind == "const":
                span = ev.end_line - ev.start_line + 1
                assert span <= 0.10 * n_lines, f"{ev.event_id} swallows {span}/{n_lines} lines"
        all_events.extend(events)

    # A file the parser cannot read yields nothing; its tokens must not count as "compressed away".
    unparsed_src = "opaque payload line\n" * 2000
    assert extract_skeleton(unparsed_src, "blob/data.bin") == ()
    comp = compress_skeleton(all_events)
    clean = compute_frame_stats(comp, sources)
    dirty = compute_frame_stats(comp, {**sources, "blob/data.bin": unparsed_src})
    assert clean["unparsed_raw_tokens"] == 0
    assert dirty["unparsed_raw_tokens"] == estimate_tokens(unparsed_src)
    assert dirty["parsed_raw_tokens"] == clean["parsed_raw_tokens"] == sum(estimate_tokens(s) for s in sources.values())
    assert dirty["effective_compression_ratio"] == clean["effective_compression_ratio"]
    explicit = compute_frame_stats(comp, sources, unparsed_raw_tokens=123_456)
    assert explicit["unparsed_raw_tokens"] == 123_456
    assert explicit["effective_compression_ratio"] == clean["effective_compression_ratio"]


# ------------------------------------------------------------------ 3. gap collapse


def test_collapse_elided_gap_runs_groups_contiguous_elisions() -> None:
    src = _py_fixture()
    events = list(extract_skeleton(src, "app/handlers.py"))
    funcs = [e for e in events if e.kind == "func"]
    kept = [funcs[0], funcs[10], funcs[11]]
    runs = collapse_elided_gap_runs(kept, {"app/handlers.py": events})["app/handlers.py"]
    before_first = [e for e in events if e.start_line < funcs[0].start_line]
    expected = []
    if before_first:
        expected.append((before_first[0].start_line, before_first[-1].end_line, len(before_first)))
    expected.append((funcs[1].start_line, funcs[9].end_line, 9))
    expected.append((funcs[12].start_line, funcs[-1].end_line, len(funcs) - 12))
    assert runs == expected
    assert collapse_elided_gap_runs(events, {"app/handlers.py": events}) == {}


def test_render_skeleton_default_is_unchanged_and_collapse_is_opt_in() -> None:
    src = _py_fixture()
    events = list(extract_skeleton(src, "app/handlers.py"))
    funcs = [e for e in events if e.kind == "func"]
    modes = ["stub" if e in (funcs[0], funcs[10]) else "addr" for e in events]
    comp = _comp(events, modes)
    sources = {"app/handlers.py": src}

    plain = render_skeleton(comp, sources)
    assert not GAP_RX.search(plain)
    assert plain.count(":addr]") == len(events) - 2
    assert "collapse_gaps" in inspect.signature(render_skeleton).parameters
    assert inspect.signature(render_skeleton).parameters["collapse_gaps"].default is False
    assert inspect.signature(render_skeleton).parameters["suppress_repeat_headers"].default is True

    collapsed = render_skeleton(comp, sources, collapse_gaps=True)
    markers = [tuple(map(int, m.groups())) for m in GAP_RX.finditer(collapsed)]
    assert (funcs[9].end_line - funcs[1].start_line + 1, funcs[1].start_line, funcs[9].end_line, 9) in markers
    assert (funcs[-1].end_line - funcs[11].start_line + 1, funcs[11].start_line, funcs[-1].end_line, len(funcs) - 11) in markers
    assert sum(m[3] for m in markers) + collapsed.count(":addr]") == len(events) - 2
    assert collapsed.count(":stub]") == 2
    assert estimate_tokens(collapsed) < estimate_tokens(plain) / 3
    # the stub entries keep their order and the marker follows the entry it trails
    assert collapsed.index("handler_0 (L") < collapsed.index(f"L{funcs[1].start_line}-L{funcs[9].end_line}") < collapsed.index("handler_10 (L")


def test_collapse_gaps_reports_gated_events_and_keeps_lone_addr() -> None:
    src = _py_fixture()
    events = list(extract_skeleton(src, "app/handlers.py"))
    funcs = [e for e in events if e.kind == "func"]
    shown = [funcs[0], funcs[1], funcs[2]]  # stub, lone addr, stub; everything else was gated
    comp = _comp(shown, ["stub", "addr", "stub"])
    text = render_skeleton(comp, {"app/handlers.py": src}, collapse_gaps=True, all_events_by_path={"app/handlers.py": events})
    assert text.count(":addr]") == 1 and "handler_1 (L" in text
    tail = (funcs[-1].end_line - funcs[3].start_line + 1, funcs[3].start_line, funcs[-1].end_line, len(funcs) - 3)
    assert tail in [tuple(map(int, m.groups())) for m in GAP_RX.finditer(text)]

    # Contiguous kept `addr` entries MUST all stay visible (never swallowed into gap markers) when all_events_by_path is supplied!
    multi_addr_shown = [funcs[0], funcs[1], funcs[2], funcs[3], funcs[5]]
    multi_addr_comp = _comp(multi_addr_shown, ["stub", "addr", "addr", "addr", "stub"])
    multi_text = render_skeleton(
        multi_addr_comp,
        {"app/handlers.py": src},
        collapse_gaps=True,
        all_events_by_path={"app/handlers.py": events},
    )
    assert multi_text.count(":addr]") == 3
    for fn in (funcs[1], funcs[2], funcs[3]):
        assert f"::{fn.event_id.split('::', 1)[1]} (L" in multi_text
    # Truly dropped funcs[4] and funcs[6:] still collapse cleanly
    multi_markers = [tuple(map(int, m.groups())) for m in GAP_RX.finditer(multi_text)]
    assert (funcs[4].end_line - funcs[4].start_line + 1, funcs[4].start_line, funcs[4].end_line, 1) in multi_markers
    assert (funcs[-1].end_line - funcs[6].start_line + 1, funcs[6].start_line, funcs[-1].end_line, len(funcs) - 6) in multi_markers


def test_suppress_repeat_headers_emits_one_path_header_per_file_run() -> None:
    py_src, c_src = _py_fixture(), _c_fixture()
    py_events = list(extract_skeleton(py_src, "app/handlers.py"))[:6]
    c_events = list(extract_skeleton(c_src, "src/foo_bar.c"))[:6]
    comp = _comp(py_events + c_events, ["stub"] * 12)
    sources = {"app/handlers.py": py_src, "src/foo_bar.c": c_src}

    plain = render_skeleton(comp, sources, suppress_repeat_headers=False)
    assert plain.count("app/handlers.py::") == 6
    compact = render_skeleton(comp, sources)
    assert compact.count("## app/handlers.py") == 1 and compact.count("## src/foo_bar.c") == 1
    assert compact.count("app/handlers.py") == 1 and compact.count("src/foo_bar.c") == 1
    assert "] ::clSetKernelArg (L7-L16)" in compact
    assert estimate_tokens(compact) < estimate_tokens(plain)

    both = render_skeleton(_comp(py_events + c_events, ["stub", "addr", "addr", "addr", "stub", "stub"] * 2), sources,
                           collapse_gaps=True, suppress_repeat_headers=True)
    assert len(GAP_RX.findall(both)) == 2 and ":addr]" not in both
    assert all(line.endswith("elided]") for line in both.splitlines() if line.startswith("# [-"))


# ------------------------------------------------------------------ 4. FM modulator `::`


def test_fm_modulator_matches_cpp_qualified_symbols() -> None:
    events = extract_skeleton(_cpp_fixture(), "scene/player.cpp")
    matched, signals = extract_fm_modulator("Crash inside Player::ability_7 when hp is zero", events)
    assert matched[0] == "scene/player.cpp::Player.ability_7"
    assert signals[0] == "sym:Player::ability_7"

    matched, _ = extract_fm_modulator("godot::Player::helper_3 returns the wrong offset", events)
    assert matched[0] == "scene/player.cpp::Player.helper_3"

    c_events = extract_skeleton(_c_fixture(), "src/foo_bar.c")
    matched, signals = extract_fm_modulator("pocl::clSetKernelArg rejects valid index", c_events)
    assert matched == ["src/foo_bar.c::clSetKernelArg"]
    assert signals == ["sym-leaf:pocl::clSetKernelArg"]


def test_fm_modulator_matches_explicit_identifier_mentions() -> None:
    c_events = extract_skeleton(_c_fixture(), "src/foo_bar.c")
    matched, signals = extract_fm_modulator("why does foo_bar_step_12 overflow, and clReleaseKernel leak?", c_events)
    assert set(matched) == {"src/foo_bar.c::foo_bar_step_12", "src/foo_bar.c::clReleaseKernel"}
    assert all(s.startswith("ident:") for s in signals)
    # short or plain-word mentions are not identifiers
    assert extract_fm_modulator("the main entry returns nothing useful", c_events) == ([], [])
    assert extract_fm_modulator("", c_events) == ([], [])


def test_fm_modulator_keeps_traceback_and_file_line_tiers_on_top() -> None:
    src = _py_fixture()
    events = extract_skeleton(src, "app/handlers.py")
    by_sym = _syms(events)
    line = by_sym["handler_5"].start_line + 2
    task = (
        "handler_30 and Module::handler_31 look suspicious.\n"
        f'  File "/srv/app/handlers.py", line {line}, in handler_5\n'
        f"see also handlers.py:{by_sym['handler_9'].start_line + 1} and handler_20()"
    )
    matched, signals = extract_fm_modulator(task, events)
    assert set(matched[:2]) == {"app/handlers.py::handler_5", "app/handlers.py::handler_9"}
    assert all(re.fullmatch(r"handlers\.py:\d+", s) for s in signals[:2])
    assert matched[2:] == [
        "app/handlers.py::handler_20",   # fn() call
        "app/handlers.py::handler_31",   # qualified leaf
        "app/handlers.py::handler_30",   # bare identifier
    ]


# ------------------------------------------------------------------ 5. knobs + FrameStats


def test_knob_presets_values() -> None:
    expected = {
        "addr_floor_cap_ratio": (0.55, 0.45, 0.30),
        "addr_floor_cap_min": (240, 240, 160),
        "aa_min_headroom": (0, 120, 180),
        "collision_floor_tokens": (60, 100, 160),
        "full_promote_raw_cap": (320, 220, 140),
        "reverb_reserve_ratio": (0.05, 0.08, 0.10),
    }
    assert set(KNOB_PRESETS) == {"S", "M", "L"}
    for name, col in zip("SML", range(3)):
        assert KNOB_PRESETS[name] == {knob: vals[col] for knob, vals in expected.items()}


@pytest.mark.parametrize(
    ("raw", "name"),
    [(0, "S"), (9_999, "S"), (10_000, "M"), (50_000, "M"), (50_001, "L"), (2_000_000, "L"), (-5, "S")],
)
def test_select_knob_preset_boundaries(raw: int, name: str) -> None:
    got, knobs = select_knob_preset(raw)
    assert got == name and knobs == KNOB_PRESETS[name]
    knobs["addr_floor_cap_min"] = -1  # a copy: the shared table must not change
    assert KNOB_PRESETS[name]["addr_floor_cap_min"] != -1


def test_m_preset_equals_the_function_defaults() -> None:
    deess = inspect.signature(apply_split_band_deesser).parameters
    knee = inspect.signature(apply_lookahead_soft_knee).parameters
    assert deess["addr_floor_cap_ratio"].default == KNOB_PRESETS["M"]["addr_floor_cap_ratio"]
    assert deess["addr_floor_cap_min"].default == KNOB_PRESETS["M"]["addr_floor_cap_min"]
    assert knee["full_promote_raw_cap"].default == KNOB_PRESETS["M"]["full_promote_raw_cap"]


def test_addr_floor_knobs_change_what_the_gate_drops() -> None:
    src = _py_fixture()
    events = list(extract_skeleton(src, "app/handlers.py"))
    comp = _comp(events, ["addr"] * len(events))
    floor = sum(e.addr_tokens for e in events)
    budget = int(floor / 0.50)
    assert 0.45 * budget < floor < 0.55 * budget, floor  # over the M cap, under the S cap

    _, gated_default, _ = apply_split_band_deesser(comp, budget)
    _, gated_m, _ = apply_split_band_deesser(comp, budget, addr_floor_cap_ratio=0.45, addr_floor_cap_min=240)
    assert gated_default == gated_m

    s, l = KNOB_PRESETS["S"], KNOB_PRESETS["L"]
    kept_s, gated_s, _ = apply_split_band_deesser(
        comp, budget, addr_floor_cap_ratio=s["addr_floor_cap_ratio"], addr_floor_cap_min=s["addr_floor_cap_min"]
    )
    kept_l, gated_l, _ = apply_split_band_deesser(
        comp, budget, addr_floor_cap_ratio=l["addr_floor_cap_ratio"], addr_floor_cap_min=l["addr_floor_cap_min"]
    )
    assert gated_s == [] and len(kept_s.events) == len(events)
    assert gated_l and len(gated_l) > len(gated_m)
    assert sum(ce.event.addr_tokens for ce in kept_l.events) <= 0.30 * budget + max(e.addr_tokens for e in events)


def test_full_promote_raw_cap_limits_parallel_upward_boost() -> None:
    big = "def big_worker(payload):\n" + "".join(f"    value_{i} = payload + {i}\n" for i in range(40)) + "    return payload\n"
    other = "def tiny(a):\n    return a\n\n\ndef tiny_two(b):\n    return b\n"
    ev_big = extract_skeleton(big, "pkg/big.py")[0]
    ev_other = list(extract_skeleton(other, "pkg/other.py"))
    assert 140 < ev_big.raw_tokens <= 320, ev_big.raw_tokens
    comp = _comp([ev_big, *ev_other], ["stub"] * (1 + len(ev_other)))

    def mode_of_big(cap: int) -> str:
        out, _ = apply_lookahead_soft_knee(comp, 4000, full_promote_raw_cap=cap)
        return next(ce.mode for ce in out.events if ce.event.event_id == ev_big.event_id)

    assert mode_of_big(KNOB_PRESETS["S"]["full_promote_raw_cap"]) == "full"
    assert mode_of_big(KNOB_PRESETS["L"]["full_promote_raw_cap"]) == "stub"


def test_compute_frame_stats_counts_and_anchors() -> None:
    src = _py_fixture()
    events = list(extract_skeleton(src, "app/handlers.py"))
    funcs = [e for e in events if e.kind == "func"]
    shown = funcs[:6]
    comp = _comp(shown, ["full", "full", "stub", "stub", "stub", "addr"])
    stats = compute_frame_stats(
        comp, {"app/handlers.py": src}, gated_count=len(events) - 6, anchor_ids=[funcs[0].event_id]
    )
    assert (stats["full_kept"], stats["stub_kept"], stats["addr_kept"]) == (2, 3, 1)
    assert stats["gated_count"] == len(events) - 6
    assert stats["unparsed_raw_tokens"] == 0
    assert stats["parsed_raw_tokens"] == estimate_tokens(src)
    used = sum(ce.tokens_used for ce in comp.events)
    assert stats["effective_compression_ratio"] == round(estimate_tokens(src) / used, 2)
    assert stats["peak_slew"] > 0.0
    assert stats["anchors_preserved"] is True

    gone = compute_frame_stats(comp, {"app/handlers.py": src}, anchor_ids=[funcs[20].event_id])
    assert gone["anchors_preserved"] is False
    assert compute_frame_stats(comp, {})["parsed_raw_tokens"] == sum(e.raw_tokens for e in shown)

    cpp = extract_skeleton(_cpp_fixture(), "scene/player.cpp")
    members = _comp([e for e in cpp if e.event_id.startswith("scene/player.cpp::Player.")][:3], ["stub"] * 3)
    assert compute_frame_stats(members, {}, anchor_ids=["scene/player.cpp::Player"])["anchors_preserved"] is True

    empty = CompressedSkeleton((), 0, 0, 0.0, {}, {}, False)
    stats = compute_frame_stats(empty, {"blob.bin": "x" * 4000})
    assert stats["effective_compression_ratio"] == 0.0 and stats["unparsed_raw_tokens"] == 1000
    assert stats["anchors_preserved"] is True and stats["peak_slew"] == 0.0
