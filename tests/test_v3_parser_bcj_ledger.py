"""v3: Linux trailing attributes, Csound function-pointer fields, Rust impl/const, BCJ stubs, cost passthrough, ledger."""
from __future__ import annotations

from prism.dsp_fx import (
    KNOB_PRESETS,
    apply_lookahead_soft_knee,
    compute_token_ledger,
    should_passthrough_cost_based,
)
from prism.skeleton import (
    CompressedEvent,
    CompressedSkeleton,
    extract_cpp_skeleton,
    extract_rust_skeleton,
    extract_skeleton,
    render_skeleton,
)


def _by_name(events):
    return {e.event_id.split("::", 1)[1]: e for e in events}


def _comp(events, modes) -> CompressedSkeleton:
    items = tuple(
        CompressedEvent(ev, mode, {"full": ev.raw_tokens, "stub": ev.stub_tokens, "addr": ev.addr_tokens}[mode], "test")
        for ev, mode in zip(events, modes)
    )
    raw_tot = sum(ev.raw_tokens for ev in events)
    comp_tot = sum(ce.tokens_used for ce in items)
    return CompressedSkeleton(
        events=items,
        raw_total_tokens=raw_tot,
        compressed_total_tokens=comp_tot,
        compression_ratio=round(raw_tot / max(1, comp_tot), 2),
        per_band_raw={},
        per_band_compressed={},
        sidechain_active=False,
    )


# --- 1. Linux kernel trailing / leading attribute macros -------------------------------------------

LINUX_C = """#include <linux/io_uring.h>

static void io_cq_lock(struct io_ring_ctx *ctx)
\t__acquires(ctx->completion_lock)
{
\tspin_lock(&ctx->completion_lock);
}

static inline void io_cq_unlock(struct io_ring_ctx *ctx) __releases(ctx->completion_lock)
{
\tspin_unlock(&ctx->completion_lock);
}

static __cold void io_fallback(struct work_struct *work) __must_hold(&ctx->uring_lock) __latent_entropy
{
\tint x = 1;
}

__printf(2, 3) int my_log(int lvl, const char *fmt, ...)
{
\treturn 0;
}

static __printf(2, 3) void decl_log(int lvl, const char *fmt, ...);
__realloc_size(2) void *my_realloc(void *p, size_t n);
static __always_inline int __io_fast(struct io_kiocb *req) __must_hold(&req->ctx->uring_lock)
{
\treturn 1;
}

void after(void)
{
}
"""


def test_linux_trailing_attribute_macros_keep_function_boundaries() -> None:
    evs = _by_name(extract_cpp_skeleton(LINUX_C, "io_uring/io_uring.c"))
    assert (evs["io_cq_lock"].kind, evs["io_cq_lock"].start_line, evs["io_cq_lock"].end_line) == ("func", 3, 7)
    assert (evs["io_cq_unlock"].kind, evs["io_cq_unlock"].start_line, evs["io_cq_unlock"].end_line) == ("func", 9, 12)
    assert (evs["io_fallback"].kind, evs["io_fallback"].start_line, evs["io_fallback"].end_line) == ("func", 14, 17)
    # a function whose own name starts with `__` is still the function, not an attribute
    assert (evs["__io_fast"].kind, evs["__io_fast"].start_line, evs["__io_fast"].end_line) == ("func", 26, 29)
    assert (evs["after"].start_line, evs["after"].end_line) == (31, 33)
    # nothing swallowed its neighbours
    assert all(e.end_line - e.start_line < 6 for e in evs.values())


def test_linux_leading_attribute_with_parens_is_not_the_parameter_list() -> None:
    evs = _by_name(extract_cpp_skeleton(LINUX_C, "io_uring/io_uring.c"))
    assert "__printf" not in evs and "__realloc_size" not in evs
    assert (evs["my_log"].kind, evs["my_log"].start_line, evs["my_log"].end_line) == ("func", 19, 22)
    assert (evs["decl_log"].kind, evs["decl_log"].start_line) == ("func", 24)
    assert (evs["my_realloc"].kind, evs["my_realloc"].start_line) == ("func", 25)


# --- 2. Csound function-pointer struct fields ------------------------------------------------------

def _csound_header(typedef: bool) -> str:
    fields = [
        "    /** @name Attributes */",
        "    MYFLT (*GetSr)(CSOUND *);",
        "    const OPARMS *(*GetOParms)(CSOUND *);",
        "    const char *(*GetEnv)(CSOUND *, const char *name);",
        "    CS_PRINTF2 void (*Message)(CSOUND *, const char *fmt, ...);",
        "    int (*Set_KeyCallback)(CSOUND *, int (*func)(void *, void *, unsigned int),",
        "                           void *userData, unsigned int typeMask);",
    ]
    fields += [f"    int (*Opcode{i})(CSOUND *, void *p);" for i in range(120)]
    private = [
        "#ifdef __BUILDING_LIBCSOUND",
        "    struct lineventStatics__ {",
        "      char    *Linep, *Linebufend;",
        "      int     stdmode;",
        "    } lineventStatics;",
    ]
    private += [f"    int (*private_cb{i})(CSOUND *);" for i in range(120)]
    private += ["    int           spare;", "#endif  /* __BUILDING_LIBCSOUND */"]
    open_line, close_line = ("typedef struct CSOUND_ {", "} CSOUND;") if typedef else ("struct CSOUND_ {", "};")
    tail = ["", "int csoundAfter(CSOUND *c)", "{", "    return 0;", "}"]
    return "\n".join([open_line, *fields, *private, close_line, *tail]) + "\n"


def test_csound_function_pointer_fields_do_not_swallow_the_struct() -> None:
    for typedef in (False, True):
        src = _csound_header(typedef)
        total = len(src.splitlines())
        evs = extract_cpp_skeleton(src, "include/csoundCore.h")
        name = "CSOUND" if typedef else "CSOUND_"
        by = _by_name(evs)
        # no event (least of all a `const`) covers hundreds of lines
        widest = max(evs, key=lambda e: e.end_line - e.start_line)
        assert widest.end_line - widest.start_line + 1 <= 12, (widest.event_id, widest.start_line, widest.end_line)
        assert not any(e.kind == "const" and e.end_line - e.start_line > 20 for e in evs)
        # each function pointer is its own member, named by the pointer, with exact one/two-line spans
        get = by[f"{name}.GetOParms"]
        assert (get.kind, get.start_line, get.end_line) == ("method", 4, 4)
        assert "(*GetOParms)(CSOUND *)" in get.signature
        key = by[f"{name}.Set_KeyCallback"]
        assert (key.start_line, key.end_line) == (7, 8)
        assert f"{name}.private_cb119" in by and f"{name}.Opcode0" in by
        # the struct header stays a container, and the code after the struct is intact
        assert by[name].kind == "class" and by[name].start_line == 1
        after = by["csoundAfter"]
        assert (after.kind, after.start_line, after.end_line) == ("func", total - 3, total)


def test_small_struct_with_function_pointers_stays_one_event_and_globals_are_named() -> None:
    src = (
        "struct ops {\n    int (*open)(void *);\n    const char *(*name)(void);\n    int flags;\n};\n"
        "const OPARMS *(*GetOParms)(CSOUND *);\n"
    )
    evs = extract_cpp_skeleton(src, "ops.h")
    assert [(e.event_id, e.kind, e.start_line, e.end_line) for e in evs] == [
        ("ops.h::ops", "class", 1, 5),
        ("ops.h::GetOParms", "const", 6, 6),
    ]


# --- 3. Rust multi-line impl<...> + pub const / static ---------------------------------------------

RUST_SEARCH = """use crate::Step;

/// Iterates over programs.
impl<
        Insn: Clone + Step,
        S: Callable<Insn>,
    > Iterator for Search<Insn, S>
{
    type Item = Vec<Insn>;

    /// Advance to the next candidate.
    fn next(&mut self) -> Option<Self::Item> {
        loop {
            let brace = '{';
            self.step("}");
        }
    }

    #[inline]
    pub fn other(&self) -> u8 {
        1
    }
}

impl<T> Search<T> {
    pub const fn new() -> Self { Self {} }
}

pub fn free() {}
"""

RUST_DATA = """pub const MAX_LEN: usize = 4;

/// Opcode table.
pub static INSTRUCTIONS: &[(u8, &str)] = &[
    (0x00, "nop"),
    (0x01, "ld bc, {};"),
    (0x02, "ld (bc), a"),
];

pub(crate) static mut COUNTER: u32 = 0;
const INNER: [u8; 2] = [
    1,
    2,
];
pub const fn helper() -> u8 { 1 }
"""


def test_rust_multiline_generic_impl_and_inner_methods() -> None:
    evs = extract_rust_skeleton(RUST_SEARCH, "strop/src/search.rs")
    by = _by_name(evs)
    impl = by["Iterator_for_Search"]
    assert impl.kind == "class" and impl.start_line == 3
    assert "Iterator for Search<Insn, S>" in impl.signature
    nxt = by["Iterator_for_Search.next"]
    assert (nxt.kind, nxt.start_line, nxt.end_line) == ("method", 11, 17)
    assert "Advance to the next candidate" in nxt.signature
    other = by["Iterator_for_Search.other"]
    assert (other.kind, other.start_line, other.end_line) == ("method", 19, 22)
    assert (by["Search.new"].kind, by["Search.new"].start_line) == ("method", 26)
    assert (by["free"].kind, by["free"].start_line, by["free"].end_line) == ("func", 29, 29)
    assert by["imports"].kind == "imports" and by["imports"].start_line == 1
    assert len(evs) == 7
    # the extension dispatcher reaches the same parser
    assert len(extract_skeleton(RUST_SEARCH, "strop/src/search.rs")) == 7


def test_rust_pub_const_and_static_tables_are_const_events() -> None:
    evs = extract_rust_skeleton(RUST_DATA, "strop/src/backends/z80/data.rs")
    assert [(e.event_id.split("::", 1)[1], e.kind, e.start_line, e.end_line) for e in evs] == [
        ("MAX_LEN", "const", 1, 1),
        ("INSTRUCTIONS", "const", 3, 8),
        ("COUNTER", "const", 10, 10),
        ("INNER", "const", 11, 14),
        ("helper", "func", 15, 15),
    ]


def test_rust_single_line_items_unchanged() -> None:
    src = "pub struct Budget {\n    pub max: u32,\n}\n\npub fn apply_budget(b: &Budget) -> u32 {\n    b.max\n}\n"
    evs = extract_rust_skeleton(src, "src/budget.rs")
    assert [(e.event_id, e.kind, e.start_line, e.end_line) for e in evs] == [
        ("src/budget.rs::Budget", "class", 1, 3),
        ("src/budget.rs::apply_budget", "func", 5, 7),
    ]


# --- 4. BCJ position-independent stubs -------------------------------------------------------------

PY_SRC = "import os\n\n\n" + "".join(
    f"def worker_{i}(payload, scale={i}):\n    \"\"\"Worker {i}.\"\"\"\n    return payload * scale\n\n\n" for i in range(6)
) + "class Engine:\n    def run(self, job):\n        return job\n"


def _render(source: str, **kw) -> str:
    evs = extract_skeleton(source, "pkg/mod.py")
    modes = ["stub" if i % 2 == 0 else "addr" for i in range(len(evs))]
    return render_skeleton(_comp(evs, modes), {"pkg/mod.py": source}, **kw)


def test_position_independent_stubs_are_byte_identical_after_inserting_lines() -> None:
    shifted_src = "".join(f"# inserted line {i}\n" for i in range(10)) + PY_SRC
    base = _render(PY_SRC, position_independent=True).splitlines()[1:]
    shifted = _render(shifted_src, position_independent=True).splitlines()[1:]
    assert base and base == shifted
    assert "## pkg/mod.py" in base
    assert any(line.startswith("[") and ":stub] ::worker_1: def worker_1" in line for line in base)
    assert any(":addr] ::" in line for line in base)
    assert not any("(L" in line for line in base)
    # the default rendering carries line numbers, so the same insertion moves every line
    assert _render(PY_SRC).splitlines()[1:] != _render(shifted_src).splitlines()[1:]


def test_position_independent_default_off_and_compact_modes() -> None:
    assert _render(PY_SRC) == _render(PY_SRC, position_independent=False)
    assert "(L" in _render(PY_SRC)
    compact = _render(PY_SRC, position_independent=True, suppress_repeat_headers=True)
    assert "## pkg/mod.py" in compact and ":stub] ::worker_1: def worker_1" in compact
    assert "(L" not in compact
    # `full` entries keep their range: the body they print is tied to those lines
    evs = extract_skeleton(PY_SRC, "pkg/mod.py")
    full = render_skeleton(_comp(evs, ["full"] * len(evs)), {"pkg/mod.py": PY_SRC}, position_independent=True)
    short0 = evs[0].event_id[len(evs[0].path):]
    assert "## pkg/mod.py" in full
    assert f":full] {short0} (L{evs[0].start_line}-L{evs[0].end_line})" in full
    flat_full = render_skeleton(
        _comp(evs, ["full"] * len(evs)), {"pkg/mod.py": PY_SRC}, position_independent=True, suppress_repeat_headers=False
    )
    assert f":full] {evs[0].event_id} (L{evs[0].start_line}-L{evs[0].end_line})" in flat_full


# --- 5. Cost-based passthrough, zero-sum ledger, hysteresis ----------------------------------------

def test_should_passthrough_cost_based() -> None:
    small, info = should_passthrough_cost_based(300, 120)
    assert small is True
    assert info == {"seq_cost": 300, "index_cost": 120 + 105 + 180, "savings_if_indexed": 300 - 405}
    big, info = should_passthrough_cost_based(20_000, 1_500)
    assert big is False
    assert info == {"seq_cost": 20_000, "index_cost": 1_500 + 7_000 + 180, "savings_if_indexed": 11_320}
    # tie goes to the raw read; knobs move the break-even point
    assert should_passthrough_cost_based(1000, 470)[0] is True
    assert should_passthrough_cost_based(1000, 469)[0] is False
    assert should_passthrough_cost_based(1000, 469, roundtrip_overhead_tokens=181)[0] is True
    assert should_passthrough_cost_based(1000, 100, expected_hydrate_fraction=1.0)[0] is True


def test_compute_token_ledger_is_zero_sum() -> None:
    led = compute_token_ledger(10_000, full_tokens=1_200, stub_tokens=600, addr_tokens=150, unparsed_tokens=50)
    assert [(e["account"], e["signed_tokens"]) for e in led["entries"]] == [
        ("raw", 10_000), ("full", -1_200), ("stub", -600), ("addr", -150), ("unparsed", -50), ("elided", -8_000),
    ]
    assert sum(e["signed_tokens"] for e in led["entries"]) == 0
    assert led["balanced"] is True and led["elided_tokens"] == 8_000 and led["overflow_tokens"] == 0

    over = compute_token_ledger(100, full_tokens=90, stub_tokens=30, addr_tokens=5)
    assert over["elided_tokens"] == 0 and over["overflow_tokens"] == 25
    assert over["entries"][-1] == {"account": "overflow", "signed_tokens": 25}
    assert sum(e["signed_tokens"] for e in over["entries"]) == 0 and over["balanced"] is True

    for raw, full, stub, addr, unparsed in ((0, 0, 0, 0, 0), (7, 7, 0, 0, 0), (1, 0, 0, 0, 3), (5_000, 1, 2, 3, 4)):
        led = compute_token_ledger(raw, full_tokens=full, stub_tokens=stub, addr_tokens=addr, unparsed_tokens=unparsed)
        assert sum(e["signed_tokens"] for e in led["entries"]) == 0 and led["balanced"] is True


def _two_file_comp() -> CompressedSkeleton:
    big = "".join(
        f"def worker_{i}(payload):\n" + "".join(f"    value_{j} = payload + {j}\n" for j in range(12)) + "    return payload\n\n\n"
        for i in range(6)
    )
    other = "def tiny(a):\n    return a\n"
    evs = [*extract_skeleton(big, "pkg/big.py"), *extract_skeleton(other, "pkg/other.py")]
    return _comp(evs, ["full"] * len(evs))


def test_hysteresis_margin_dead_band_holds_tiers() -> None:
    comp = _two_file_comp()
    total = comp.compressed_total_tokens
    modes = [ce.mode for ce in comp.events]
    budget = total - 1  # one token over budget

    flipped, info = apply_lookahead_soft_knee(comp, budget)
    assert info["demoted_events"] >= 1 and [ce.mode for ce in flipped.events] != modes

    held, info = apply_lookahead_soft_knee(comp, budget, hysteresis_margin=0.05)
    assert info["demoted_events"] == 0 and [ce.mode for ce in held.events] == modes

    # outside the dead-band the knee still compresses, exactly as with no margin
    tight = int(total * 0.6)
    out_margin, info_margin = apply_lookahead_soft_knee(comp, tight, hysteresis_margin=0.05)
    out_plain, info_plain = apply_lookahead_soft_knee(comp, tight)
    assert info_margin["demoted_events"] >= 1
    assert [ce.mode for ce in out_margin.events] == [ce.mode for ce in out_plain.events]
    assert info_margin == info_plain


def test_knob_presets_keep_three_sizes() -> None:
    assert set(KNOB_PRESETS) == {"S", "M", "L"}
    assert KNOB_PRESETS["S"]["full_promote_raw_cap"] >= KNOB_PRESETS["M"]["full_promote_raw_cap"] >= KNOB_PRESETS["L"]["full_promote_raw_cap"]
