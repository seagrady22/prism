"""Prism v4: Go and Zig skeleton extractors, plus three GIANT_CONST regressions found by the corpus crawler."""

from __future__ import annotations

import prism.skeleton as sk
from prism.skeleton import (
    SUPPORTED_SKELETON_SUFFIXES,
    extract_cpp_skeleton,
    extract_go_skeleton,
    extract_rust_skeleton,
    extract_skeleton,
    extract_zig_skeleton,
)

GO_SRC = '''// Copyright header.

// Package store keeps things.
package store

import (
\t"fmt"
\t"net/http" // server
\tjson "encoding/json"
)

import "os"

// MaxItems caps the store.
const MaxItems = 64

const (
\tStatusOK = iota
\tStatusBad
)

var (
\tErrMissing = fmt.Errorf("missing }")
\tdefaultName = `raw } string
with // no comment and { braces
`
)

var Debug = os.Getenv("DEBUG") != ""

// Store holds items.
// It is safe for concurrent use.
type Store struct {
\titems map[string]int // count {
\ttag   string `json:"tag}"`
}

type Reader interface {
\tRead(p []byte) (int, error)
}

type ID int

type Alias = Store

type (
\t// Pair is generic.
\tPair[K comparable, V any] struct {
\t\tKey K
\t\tVal V
\t}
\tHandler func(w http.ResponseWriter) error
)

// New builds a Store.
func New(name string) *Store {
\ts := "brace } in string"
\tr := '}'
\t/* block } comment
\t   spanning { lines */
\t_ = `raw
}
func Fake() {}
`
\treturn &Store{}
}

// Get is a pointer-receiver method.
func (s *Store) Get(key string) (int, bool) {
\tv, ok := s.items[key]
\treturn v, ok
}

func (s Store) Len() int { return len(s.items) }

func (p *Pair[K, V]) Swap() {}

func (Store) Anon() {}

// Map is generic.
func Map[T any, U any](
\txs []T,
\tf func(T) U,
) []U {
\treturn nil
}

func init() {}

func init() {}

func asmStub(x int) int
'''


def _by_id(events):
    return {e.event_id.split("::", 1)[1]: e for e in events}


def test_go_package_and_imports_event() -> None:
    events = extract_go_skeleton(GO_SRC, "pkg/store.go")
    first = events[0]
    assert first.event_id == "pkg/store.go::imports"
    assert first.kind == "imports"
    assert first.start_line == 3  # the package doc comment
    assert GO_SRC.splitlines()[first.end_line - 1] == 'import "os"'
    assert first.signature.startswith("package store; import fmt, net/http, encoding/json, os")


def test_go_funcs_methods_and_generics() -> None:
    ev = _by_id(extract_go_skeleton(GO_SRC, "pkg/store.go"))
    lines = GO_SRC.splitlines()
    new = ev["New"]
    assert new.kind == "func"
    assert lines[new.start_line - 1] == "// New builds a Store."
    assert lines[new.end_line - 1] == "}"
    assert lines[new.end_line - 2] == "\treturn &Store{}"  # the raw string's `}` / `func Fake` did not end it
    assert "Fake" not in ev
    assert "// New builds a Store." in new.signature and new.signature.startswith("func New(name string) *Store")

    assert ev["Store.Get"].kind == "method"
    assert lines[ev["Store.Get"].start_line - 1].startswith("// Get is")
    assert ev["Store.Len"].kind == "method"
    assert ev["Store.Len"].start_line == ev["Store.Len"].end_line
    assert ev["Pair.Swap"].kind == "method"  # `*` and `[K, V]` stripped
    assert ev["Store.Anon"].kind == "method"

    gen = ev["Map"]
    assert gen.kind == "func"
    assert lines[gen.end_line - 1] == "}" and gen.end_line - gen.start_line == 6

    init_ids = [k for k in ev if k.startswith("init")]
    assert len(init_ids) == 2 and "init" in init_ids
    assert any(k.startswith("init@L") for k in init_ids)
    assert ev["asmStub"].start_line == ev["asmStub"].end_line


def test_go_types_consts_and_vars() -> None:
    ev = _by_id(extract_go_skeleton(GO_SRC, "pkg/store.go"))
    lines = GO_SRC.splitlines()
    store = ev["Store"]
    assert store.kind == "class" and store.band == "TYPES"
    assert lines[store.start_line - 1] == "// Store holds items."
    assert lines[store.end_line - 1] == "}"
    assert store.end_line - store.start_line == 5
    assert ev["Reader"].kind == "class"
    assert ev["ID"].kind == "const"
    assert ev["Alias"].kind == "const"
    pair = ev["Pair"]
    assert pair.kind == "class"
    assert lines[pair.start_line - 1].strip() == "// Pair is generic."
    assert lines[pair.end_line - 1] == "\t}"
    assert ev["Handler"].kind == "const"

    assert ev["MaxItems"].kind == "const"
    assert lines[ev["MaxItems"].start_line - 1] == "// MaxItems caps the store."
    grp = ev["StatusOK"]
    assert grp.kind == "const" and grp.signature == "const ( StatusOK, StatusBad )"
    assert lines[grp.end_line - 1] == ")"
    var_grp = ev["ErrMissing"]
    assert var_grp.kind == "const"
    assert lines[var_grp.start_line - 1] == "var (" and lines[var_grp.end_line - 1] == ")"
    assert "defaultName" in var_grp.signature
    assert ev["Debug"].kind == "const"


def test_go_events_are_ordered_and_disjoint() -> None:
    events = extract_go_skeleton(GO_SRC, "pkg/store.go")
    prev_end = 0
    for e in events:
        assert e.start_line > prev_end, e.event_id
        assert e.end_line >= e.start_line
        prev_end = e.end_line
    assert len({e.event_id for e in events}) == len(events)


def test_go_routing_and_exports() -> None:
    assert ".go" in SUPPORTED_SKELETON_SUFFIXES and ".zig" in SUPPORTED_SKELETON_SUFFIXES
    assert "extract_go_skeleton" in sk.__all__ and "extract_zig_skeleton" in sk.__all__
    assert extract_skeleton(GO_SRC, "pkg/store.go") == extract_go_skeleton(GO_SRC, "pkg/store.go")
    assert extract_go_skeleton("", "x.go") == ()
    only_pkg = extract_skeleton("package main\n", "main.go")
    assert [(e.kind, e.signature) for e in only_pkg] == [("imports", "package main")]


ZIG_SRC = '''//! Module doc.
const std = @import("std");
pub const max_len: usize = 16;
var counter: u32 = 0;

const banner =
    \\\\line one { not a brace
    \\\\line two } "unterminated
;

/// A 2D point.
pub const Point = struct {
    x: i32,
    y: i32,

    pub const zero = Point{ .x = 0, .y = 0 };

    /// Adds two points.
    pub fn add(a: Point, b: Point) Point {
        const c = '}';
        return .{ .x = a.x + b.x, .y = a.y + b.y }; // }
    }

    fn norm(self: Point) i32 {
        return self.x * self.x;
    }
};

pub const Color = enum(u8) {
    red,
    green,

    pub fn isRed(self: Color) bool {
        return self == .red;
    }
};

const Raw = packed struct { a: u4, b: u4 };

pub const Value = union(enum) {
    int: i64,
    none,
};

/// Adds.
pub fn add(a: i32, b: i32) i32 {
    const s = "} not the end {";
    return a + b;
}

fn alloc(n: usize) error{OutOfMemory}!void {
    _ = n;
}

pub inline fn fast(x: u8) u8 {
    return x;
}

export fn c_entry() void {}

pub export fn c_entry2() callconv(.C) void {}

extern "c" fn puts(s: [*:0]const u8) c_int;
pub extern fn getpid() c_int;

test "adds two numbers: ok!" {
    try std.testing.expect(add(1, 2) == 3);
}

test add {
    _ = add;
}

test {
    _ = Point;
}
'''


def test_zig_functions() -> None:
    ev = _by_id(extract_zig_skeleton(ZIG_SRC, "src/geo.zig"))
    lines = ZIG_SRC.splitlines()
    add = ev["add"]
    assert add.kind == "func"
    assert lines[add.start_line - 1] == "/// Adds."
    assert lines[add.end_line - 1] == "}" and lines[add.end_line - 2] == "    return a + b;"
    assert "// Adds." in add.signature
    alloc = ev["alloc"]  # the `error{...}` set in the return type is not the body
    assert lines[alloc.end_line - 1] == "}" and alloc.end_line - alloc.start_line == 2
    for name in ("fast", "c_entry", "c_entry2", "puts", "getpid"):
        assert ev[name].kind == "func", name
    assert ev["puts"].start_line == ev["puts"].end_line
    assert ev["c_entry"].start_line == ev["c_entry"].end_line


def test_zig_tests_blocks() -> None:
    events = extract_zig_skeleton(ZIG_SRC, "src/geo.zig")
    lines = ZIG_SRC.splitlines()
    tests = [e for e in events if e.event_id.split("::", 1)[1].startswith("test_")]
    assert len(tests) == 3 and all(e.kind == "func" for e in tests)
    named = tests[0]
    assert named.event_id == f"src/geo.zig::test_adds_two_numbers_ok@L{named.start_line}"
    assert lines[named.start_line - 1].startswith('test "adds two numbers')
    assert lines[named.end_line - 1] == "}"
    assert tests[1].event_id.startswith("src/geo.zig::test_add@L")
    assert tests[2].event_id.startswith("src/geo.zig::test_anon@L")


def test_zig_containers_and_methods() -> None:
    ev = _by_id(extract_zig_skeleton(ZIG_SRC, "src/geo.zig"))
    lines = ZIG_SRC.splitlines()
    point = ev["Point"]
    assert point.kind == "class" and point.band == "TYPES"
    assert lines[point.start_line - 1] == "/// A 2D point."
    assert lines[point.container_end_line - 1] == "};"
    assert point.end_line < ev["Point.add"].start_line
    padd = ev["Point.add"]
    assert padd.kind == "method"
    assert lines[padd.start_line - 1].strip() == "/// Adds two points."
    assert lines[padd.end_line - 1] == "    }"
    assert ev["Point.norm"].kind == "method"
    assert ev["Point.norm"].end_line < point.container_end_line
    assert ev["Color"].kind == "class" and ev["Color.isRed"].kind == "method"
    raw = ev["Raw"]
    assert raw.kind == "class" and raw.start_line == raw.end_line and raw.container_end_line == 0
    val = ev["Value"]
    assert val.kind == "class" and lines[val.end_line - 1] == "};"
    assert "zero" not in ev  # nested constants stay inside the container head


def test_zig_consts_and_multiline_strings() -> None:
    ev = _by_id(extract_zig_skeleton(ZIG_SRC, "src/geo.zig"))
    lines = ZIG_SRC.splitlines()
    assert ev["std"].kind == "const" and ev["max_len"].kind == "const" and ev["counter"].kind == "const"
    banner = ev["banner"]
    assert banner.kind == "const"
    assert lines[banner.start_line - 1] == "const banner =" and lines[banner.end_line - 1] == ";"
    assert banner.end_line - banner.start_line == 3


def test_zig_ordered_disjoint_and_routing() -> None:
    events = extract_zig_skeleton(ZIG_SRC, "src/geo.zig")
    prev_end = 0
    for e in events:
        assert e.start_line > prev_end, e.event_id
        prev_end = e.end_line
    assert len({e.event_id for e in events}) == len(events)
    assert extract_skeleton(ZIG_SRC, "src/geo.zig") == events
    assert extract_zig_skeleton("", "x.zig") == ()


def test_mask_code_keeps_shape() -> None:
    src = ['a := "x{" // c }', "b := `r{", "}` + '}'", "/* { */ c()"]
    masked = sk._mask_code(src, sk._GO_MASK_RX)
    assert [len(m) for m in masked] == [len(s) for s in src]
    assert "".join(masked).count("{") == 0 and "".join(masked).count("}") == 0
    assert masked[3].strip() == "c()"
    zig = sk._mask_code(["const s =", "    \\\\ { text", "; const c = '\\'';"], sk._ZIG_MASK_RX)
    assert zig[1].strip() == "" and zig[2].count(";") == 2


# --- Bug A: systemd `_attr_` / `_attr_(...)` macros before a C function -------------------------

SYSTEMD_SRC = '''#include "unit.h"

_printf_(7, 8)
static int log_unit_internal(void *userdata, int level, const char *format, ...) {
        return 0;
}

_pure_ static bool unit_is_ok(Unit *u) {
        return true;
}

_public_ int sd_foo(void) {
        return 1;
}

_noreturn_
static void die(void) {
        abort();
}

_sentinel_ _nonnull_(1)
static char *strjoin_all(const char *a, ...) {
        return NULL;
}

_malloc_ _alloc_(1) void *xalloc(size_t n) {
        return malloc(n);
}

static void fatal(const char *m) _noreturn_ {
        abort();
}

int tail_fn(int a) {
        return a;
}
'''


def test_bug_a_systemd_single_underscore_attribute_macros() -> None:
    events = extract_cpp_skeleton(SYSTEMD_SRC, "src/core/unit.c")
    ev = _by_id(events)
    lines = SYSTEMD_SRC.splitlines()
    names = ("log_unit_internal", "unit_is_ok", "sd_foo", "die", "strjoin_all", "xalloc", "fatal", "tail_fn")
    for name in names:
        assert name in ev, (name, sorted(ev))
        assert ev[name].kind == "func", name
        assert lines[ev[name].end_line - 1] == "}", name
    log = ev["log_unit_internal"]
    assert lines[log.start_line - 1] == "_printf_(7, 8)" and log.end_line - log.start_line == 3
    assert lines[ev["die"].start_line - 1] == "_noreturn_"
    assert not [e for e in events if e.kind == "const"]
    assert max(e.end_line - e.start_line for e in events) <= 4


# --- Bug B: constructor with a trailing ALL-CAPS specifier macro before `:` ----------------------

OPENCV_SRC = '''namespace cv {

UMat::UMat(UMatUsageFlags _usageFlags) CV_NOEXCEPT
: flags(MAGIC_VAL), dims(0), rows(0)
{}

UMat::UMat(int _rows, int _cols) CV_NOEXCEPT : flags(0), dims(0) {
    create(_rows, _cols);
}

Mat::Mat() CV_NOEXCEPT
    : flags(MAGIC_VAL), dims(0)
{}

void UMat::release() CV_OVERRIDE
{
    x = 1;
}

int UMat::type() const CV_NOEXCEPT CV_OVERRIDE { return 0; }

bool UMat::empty() const NOEXCEPT FINAL
{
    return true;
}

Mat::~Mat() noexcept(true) {}

int after(int a) { return a; }

}
'''


def test_bug_b_ctor_trailing_caps_macro_before_member_init_list() -> None:
    events = extract_cpp_skeleton(OPENCV_SRC, "modules/core/src/umatrix.cpp")
    lines = OPENCV_SRC.splitlines()
    ids = [e.event_id.split("::", 1)[1] for e in events]
    assert "cv.UMat.UMat" in ids
    assert "cv.Mat.Mat" in ids and "cv.UMat.release" in ids and "cv.after" in ids
    assert "cv.UMat.type" in ids and "cv.UMat.empty" in ids
    ctor = next(e for e in events if e.event_id.endswith("::cv.UMat.UMat"))
    assert ctor.kind in ("func", "method")
    assert lines[ctor.start_line - 1].startswith("UMat::UMat(UMatUsageFlags") and lines[ctor.end_line - 1] == "{}"
    assert len([i for i in ids if i.startswith("cv.UMat.UMat")]) == 2
    assert not [e for e in events if e.kind == "const"]
    assert max(e.end_line - e.start_line for e in events if e.kind != "block") <= 3


def test_bug_b_bare_snippet() -> None:
    src = "UMat::UMat(UMatUsageFlags f) CV_NOEXCEPT\n: flags(0), dims(0)\n{}\n\nint next_fn() { return 1; }\n"
    events = extract_cpp_skeleton(src, "umatrix.cpp")
    assert [(e.event_id, e.kind, e.start_line, e.end_line) for e in events] == [
        ("umatrix.cpp::UMat.UMat", "func", 1, 3),
        ("umatrix.cpp::next_fn", "func", 5, 5),
    ]


# --- Bug C: Rust inline `mod name { ... }` -------------------------------------------------------

RUST_SRC = '''pub fn top() {}

#[cfg(test)]
mod tests {
    use super::*;

    /// Checks it.
    #[test]
    fn it_works() {
        assert_eq!(1, 1);
    }

    struct Helper { a: u32 }

    impl Helper {
        fn go(&self) {}
    }

    const LIMIT: usize = 3;

    mod inner {
        fn deep() {}
    }
}

pub mod foo {
    pub fn bar() {}
}

mod decl;
mod empty {}
fn after() {}
'''


def test_bug_c_rust_inline_mod_is_a_container() -> None:
    events = extract_rust_skeleton(RUST_SRC, "crates/ignore/src/walk.rs")
    ev = _by_id(events)
    lines = RUST_SRC.splitlines()
    tests = ev["tests"]
    assert tests.kind == "class"
    assert lines[tests.start_line - 1] == "#[cfg(test)]"
    assert lines[tests.container_end_line - 1] == "}" and tests.container_end_line == 24
    assert tests.end_line < ev["tests.it_works"].start_line
    works = ev["tests.it_works"]
    assert works.kind == "func"
    assert lines[works.start_line - 1].strip() == "/// Checks it." and lines[works.end_line - 1] == "    }"
    assert ev["tests.Helper"].kind == "class"
    assert any(k.startswith("tests.Helper") and k.endswith(".go") and ev[k].kind == "method" for k in ev)
    assert ev["tests.LIMIT"].kind == "const"
    assert ev["tests.inner"].kind == "class" and ev["tests.inner.deep"].kind == "func"
    assert ev["foo"].kind == "class" and ev["foo.bar"].kind == "func"
    assert ev["decl"].kind == "const"  # `mod decl;` is a declaration, not a container
    assert ev["empty"].kind == "class" and ev["empty"].container_end_line == 0
    assert ev["top"].kind == "func" and ev["after"].kind == "func"
    prev_end = 0
    for e in events:
        assert e.start_line > prev_end, e.event_id
        prev_end = e.end_line
    assert not [e for e in events if e.kind == "const" and e.end_line - e.start_line > 2]


def test_bug_c_large_test_mod_is_not_one_giant_event() -> None:
    body = "".join(f"    #[test]\n    fn case_{n}() {{\n        assert!(true);\n    }}\n\n" for n in range(200))
    src = f"fn real() {{}}\n\n#[cfg(test)]\nmod tests {{\n    use super::*;\n\n{body}}}\n"
    events = extract_skeleton(src, "walk.rs")
    assert len(events) == 203  # real + mod tests + tests.imports + 200 test cases
    assert max(e.end_line - e.start_line for e in events) <= 4
    assert events[1].kind == "class" and events[1].container_end_line == len(src.splitlines())
    assert events[-1].event_id == "walk.rs::tests.case_199"
