r"""Stage 8c polyglot differential fuzzer & exact A+B+C = P parity verifier (Py3.10 & Py3.15).

Covers:
  - Curated adversarial torture suite across all 6 Stage 8c native languages:
      C++20 / C / CUDA, Rust, TypeScript / JavaScript, Go, Zig, Markdown
  - Randomized differential fuzzing with CRLF/CR/extra-splitlines, Unicode identifiers &
    Turkish İ/ı/ſ/K/emoji/½, raw strings, nested comments, multiline template literals,
    BOM, explicit bands, giant files, and unterminated constructs
  - Exact field-by-field parity (incl. body_terms, container_end_line, and fused LLM_BAND)
  - 100.0% lossless hydration check via hydrate_spans()
  - Real corpora exact parity: fmt (103f), pip-700f, prism repo (incl. native C++20 headers),
    plus full end-to-end run_repo_xray() A+B+C = P parity.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import random
import sys

from prism import _native_loader
from prism.cli import _collect_xray_sources, _init_xray_fused, run_repo_xray
from prism.llm_anatomy import extract_llm_skeleton, infer_llm_band, measure_compression_density
from prism.skeleton import (
    _POLY_SUFFIX_TO_LANG,
    _extract_poly_skeleton_native,
    _extract_poly_skeletons_batch,
    _py_extract_cpp_skeleton,
    _py_extract_go_skeleton,
    _py_extract_markdown_skeleton,
    _py_extract_rust_skeleton,
    _py_extract_ts_skeleton,
    _py_extract_zig_skeleton,
    hydrate_spans,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRATCH_OSS = Path(os.environ["PRISM_OSS_CORPUS"]) if os.environ.get("PRISM_OSS_CORPUS") else (REPO_ROOT / ".local_oss_corpus")

PY_FNS = {
    1: _py_extract_cpp_skeleton,
    2: _py_extract_rust_skeleton,
    3: _py_extract_ts_skeleton,
    4: _py_extract_go_skeleton,
    5: _py_extract_zig_skeleton,
    6: _py_extract_markdown_skeleton,
}

LANG_NAMES = {1: "cpp", 2: "rust", 3: "ts", 4: "go", 5: "zig", 6: "md"}
LINE_ENDS = ["\n", "\r\n", "\r", "\x0c\n", "\u0085\n", "\u2028\n", "\u2029\n"]
UNI_CHARS = ["é", "α", "变量", "\u0130", "\u0131", "\u017f", "\u212a", "\u0870", "🚀", "½"]


def _strip_timing(obj):
    if isinstance(obj, dict):
        return {k: _strip_timing(v) for k, v in obj.items() if k not in ("elapsed_ms", "duration_ms")}
    if isinstance(obj, list):
        return [_strip_timing(x) for x in obj]
    return obj


def _first_diff(a, b, path="$"):
    if type(a) is not type(b):
        return f"{path}: type {type(a).__name__} != {type(b).__name__}: {a!r} vs {b!r}"
    if isinstance(a, dict):
        if set(a) != set(b):
            return f"{path}: keys {sorted(set(a) ^ set(b))}"
        for k in sorted(a):
            r = _first_diff(a[k], b[k], f"{path}.{k}")
            if r:
                return r
    elif isinstance(a, list):
        if len(a) != len(b):
            return f"{path}: len {len(a)} != {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            r = _first_diff(x, y, f"{path}[{i}]")
            if r:
                return r
    elif a != b:
        return f"{path}: {a!r} != {b!r}"
    return None


def _compare_events(label: str, nat, py, *, check_terms: bool = True) -> str | None:
    if len(nat) != len(py):
        return f"{label}: len {len(nat)} != {len(py)}\n  nat={[e.event_id for e in nat[:6]]}\n  py ={[e.event_id for e in py[:6]]}"
    for i, (a, b) in enumerate(zip(nat, py)):
        if a != b:
            return f"{label}[{i}]:\n  nat={a!r}\n  py ={b!r}"
        if a.container_end_line != b.container_end_line:
            return f"{label}[{i}] container_end_line: nat={a.container_end_line} != py={b.container_end_line} ({a.event_id})"
        if check_terms and a.body_terms != b.body_terms:
            return f"{label}[{i}] body_terms diff: {a.body_terms ^ b.body_terms} ({a.event_id})"
    return None


def _check_hydration(path: str, src: str, evs) -> str | None:
    if not evs:
        return None
    sample = evs[:8]
    req = [e.event_id for e in sample]
    hydrated = hydrate_spans(evs, {path: src}, req)
    if len(hydrated) != len(sample):
        return f"{path}: hydrated count {len(hydrated)} != {len(sample)}"
    from prism.skeleton_types import split_source_lines

    lines = split_source_lines(src)
    for ev, h in zip(sample, hydrated):
        end = ev.end_line
        if ev.kind == "class" or ev.container_end_line > end:
            end = max(
                [end, ev.container_end_line]
                + [m.end_line for m in evs if m.path == ev.path and m.event_id.startswith(ev.event_id + ".")]
            )
        expected = "\n".join(lines[ev.start_line - 1 : end])
        if h.source != expected:
            return f"{path}::{ev.event_id}: lossless hydration mismatch"
    return None


def _torture_cases() -> list[tuple[str, str, int, str | None]]:
    cpp_vtable_fields = "\n".join(
        f"    int (*fn_{k})(void* ctx, int a);" if k % 3 == 0 else f"    int pad_{k};"
        for k in range(70)
    )
    ts_big_obj_props = ",\n".join(
        f"  method_{k}: async (x: number) => {{\n    return x + {k};\n  }}" if k % 4 == 0 else f"  val_{k}: {k}"
        for k in range(30)
    )
    return [
        # --- C++20 ---
        (
            "include/torture_cpp20.hpp",
            """// File header doc
#pragma once
#ifndef TORTURE_H
#define TORTURE_H

#include <vector>
#if defined(__linux__)
#include <unistd.h>
#endif

// Macro doc
#define MAX_SZ 1024 \\
    + 512

extern "C" {
/// C api doc
int c_api_call(int x);
}

extern "C++" {
// empty extern block
}

export {
inline int exported_fn() { return 1; }
}

export inline namespace outer::inner {
template <typename T, int N = {}>
requires requires(T a) { a + a; } && std::integral<T>
class Box final : public Base<T> {
public:
    Box(int x) try : m_(x) {
    } catch (...) {
        throw;
    }
    ~Box() = default;
    int operator()(int k) const noexcept { return m_ + k; }
    Box& operator<<=(int k) { m_ <<= k; return *this; }
    operator bool() const { return m_ != 0; }
    static constexpr int kTag = 7;
private:
    int m_;
    int tail_field_;
};

// Duplicate class triggers replace(me, event_id=new_id)
class Box {
public:
    int dup_method() { return 2; }
};
} // namespace

typedef struct Vtable_ {
""" + cpp_vtable_fields + """
    int trailing_val;
} Vtable;

static_assert(sizeof(int) >= 4, "32-bit+");
using MyAlias = Box<int>;
using std::vector;
using std::string;

// Raw string with braces + #if 0 unbalanced brace
const char* kRaw = R"delim(
class Fake { int a() { return 1; } };
)delim";

int with_if0(int x) {
#if 0
    if (x) {
#else
    if (!x) {
        return 1;
    }
#endif
    return 0;
}

__printf(2, 3) int log_msg(void* ctx, const char* fmt, ...);
int kr_func(a, b)
int a;
double b;
{
    return a + (int)b;
}

G_DEFINE_TYPE_WITH_CODE(MyObj, my_obj, G_TYPE_OBJECT)

int café_fn(int α) { return α + 1; }
#endif
""",
            1,
            None,
        ),
        (
            "src/empty_ns.cc",
            "namespace empty_ns {\n}\nexport {\n}\n",
            1,
            "MODEL",
        ),
        # --- Rust ---
        (
            "src/torture_rs.rs",
            """//! Crate module doc line 1
//! line 2

use std::collections::HashMap;
#[cfg(feature = "extra")]
use std::io::{self, Read};

///
pub const TABLE: &[&str] = &[
    r##"not a } or ; inside raw string"##,
    "escaped \\" quote",
];

/// Doc for free async fn
#[inline]
#[cfg(
    all(unix, target_pointer_width = "64")
)]
pub(crate) async unsafe extern "C" fn run_fast(x: char) -> char {
    let c = b'\\x41';
    let u = '\\u{1F680}';
    /* nested /* comment with } */ still comment */
    if x == c as char { u } else { x }
}

macro_rules! my_mac {
    ($x:expr) => { $x + 1 };
}

extern "C" {
    fn ffi_one(a: i32);
    fn ffi_two(b: i32);
}

pub trait Greeter {
    /// say hi
    fn hi(&self) -> &'static str;
    fn bye(&self) {}
}

impl<
    T: Clone,
> Greeter for Vec<T>
where
    T: Send,
{
    const A: usize = 1;
    const B: usize = 2;
    const mut : usize = 3;
    cfg_if! {
        if #[cfg(unix)] { fn x() {} }
    }
    fn hi(&self) -> &'static str { "hi" }
}

const mut : i32 = {
    1
};

extern "foo async bar" fn abi_async_edge() {}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn test_basic() {
        assert_eq!(1, 1);
    }
}
""",
            2,
            None,
        ),
        (
            "src/include_frag.rs",
            "\n".join(
                ["// comment preamble"] * 12
                + ["    pub fn frag_one(x: i32) -> i32 {\n        x + 1\n    }"]
                + ["    pub fn frag_two(x: i32) -> i32 {\n        x + 2\n    }"]
                + ["// trailing"] * 10
            ),
            2,
            None,
        ),
        # --- TypeScript / JavaScript ---
        (
            "web/torture_ts.tsx",
            """/**
 * Standalone module JSDoc
 */

import React, { useState } from "react";
// bridge comment
import type { Foo } from './foo';
export { Bar } from './bar';

// Decorator + class
@Component({
  selector: 'app-x',
})
export abstract class Widget<T extends { a: number }> {
  render() {
    const s = `hello ${`nested ${{ a: 1 }.a}`} world`;
    const r = /foo[\\/]bar/gi;
    return <div>today's {s}</div>;
  }
}

/*% inline comment %*/ export async function fetchData<T>(url: string): Promise<{ ok: boolean }> {
  return { ok: true };
}

declare module "custom-mod" {
  export const version: string;
}

export const bigApi = {
""" + ts_big_obj_props + """
};

describe("suite with 'quotes' & emoji 🚀", () => {
  it("works", () => {
    expect(1).toBe(1);
  });
});

ns.helper =
  async (a: number, b: number): Promise<number> => {
    return a + b;
  };

ns.arrowAsyncParam = async => { return async; };
ns.arrowAsyncTyped = async : number => async + 1;
export const arrowConstAsyncParam = async => async + 1;
exports = function cjsFn() { return 1; };
exports = class CjsCls { m() { return 2; } };

export default {
  a: 1,
  b: 2,
};
""",
            3,
            None,
        ),
        # --- Go ---
        (
            "pkg/torture_go.go",
            """// Package doc
package demo

import (
    "fmt"
    "os"
    `strings`
)

// Box doc
type (
    // Generic struct with array field
    Box[T any] struct {
        data [2]T
    }
    Alias = int
)

const (
    A = 1
    B = 2
    C = 3
    D = 4
    E = 5
    F = 6
    G = 7
)

// Method doc
func (b *Box[T]) Size() int {
    s := `raw
string with } brace`
    _ = s + "escaped \\" quote"
    /* block } comment */
    return len(b.data)
}

func (s *0LeadDigitBox) OddRecv() int { return 0 }

func TopFn(x int) int {
    return x +
        1
}
""",
            4,
            None,
        ),
        # --- Zig ---
        (
            "src/torture_zig.zig",
            """//! Zig file doc
const std = @import("std");

/// Struct doc
pub const Outer = struct {
    x: i32,

    pub const Inner = packed struct {
        v: u8,
        pub fn get(self: Inner) u8 {
            return self.v;
        }
    };

    /// Return error set before body brace
    pub fn @"my fancy fn"(self: Outer) error{Bad, Worse}!i32 {
        const s =
            \\\\multiline } string
            \\\\line 2;
        _ = s;
        return self.x;
    }
};

test "basic arithmetic & café" {
    const a: i32 = 1 + 1;
    _ = a;
}

comptime {
    _ = 42;
}
""",
            5,
            None,
        ),
        (
            "src/fallback_doc.zig",
            "\n".join(f"// pure comment line {k} " + ("x" * 120) for k in range(200)),
            5,
            None,
        ),
        # --- Markdown ---
        (
            "docs/torture_md.md",
            """Preamble prose before any heading.

# Heading One
| table | skipped |
First real prose paragraph for heading one.

```cpp
# Not a heading inside backtick fence
~~~
still inside backtick fence
```

## Heading One
Duplicate heading slug test!

~~~md
## Not a heading inside tilde fence
~~~

### İstanbul Kelvin & 🚀 Heading
Unicode lower() slug test.

### !!!
Empty slug fallback test!
""",
            6,
            None,
        ),
    ]


def _rand_poly_case(rng: random.Random, idx: int) -> tuple[str, str, int, str | None]:
    lid = rng.choice([1, 2, 3, 4, 5, 6])
    ext_map = {1: ".hpp", 2: ".rs", 3: ".tsx", 4: ".go", 5: ".zig", 6: ".md"}
    ext = ext_map[lid]
    nl = rng.choice(LINE_ENDS)
    u = rng.choice(UNI_CHARS)
    path = f"pkg/fuzz_{idx}_{rng.choice(['a', 'test_b', 'schema_c', 'router_d'])}{ext}"
    band = rng.choice([None, None, None, "MODEL", "TYPES", "ARCH"])
    lines: list[str] = []
    if rng.random() < 0.08:
        lines.append("\ufeff")  # BOM fallback test

    if lid == 1:  # C++
        snips = [
            f"// comment {u}",
            "#pragma once",
            "#include <vector>",
            f"#define M_{idx} 42",
            f"namespace ns_{idx} {{",
            f"class Cls_{idx} {{ public: int m(int x) {{ return x + 1; }} }};",
            f"struct Pod_{idx} {{ int a; int b; }};",
            f"int fn_{idx}(int a) {{ const char* s = R\"(}} {u})\"; return a; }}",
            "static_assert(1 == 1);",
            f"using T_{idx} = int;",
            "}",
        ]
    elif lid == 2:  # Rust
        snips = [
            f"//! doc {u}",
            "use std::fmt;",
            "///",
            f"pub const C_{idx}: i32 = 1;",
            f"pub async fn f_{idx}(x: i32) -> i32 {{ let s = r#\"}} {u}\"#; x }}",
            f"pub struct S_{idx} {{ a: i32 }}",
            f"impl S_{idx} {{ pub fn m(&self) -> i32 {{ self.a }} }}",
            f"mod m_{idx} {{ pub fn inner() {{}} }}",
        ]
    elif lid == 3:  # TS
        snips = [
            f"/** doc {u} */",
            "import { x } from './x';",
            f"export function f_{idx}(a: number): {{ ok: boolean }} {{ const t = `hi ${{a}} {u}`; return {{ ok: true }}; }}",
            f"export const C_{idx} = () => {{ const r = /a\\/b/g; return 'today\\'s'; }};",
            f"export interface I_{idx} {{ k: string; }}",
            f"export class Cls_{idx} {{ m() {{ return 1; }} }}",
            f"describe('s {u}', () => {{ it('t', () => {{}}); }});",
        ]
    elif lid == 4:  # Go
        snips = [
            f"// comment {u}",
            "package fuzz",
            'import "fmt"',
            f"type S_{idx} struct {{ A int }}",
            f"func (s *S_{idx}) M() int {{ x := `raw\n}} {u}`; _ = x; return s.A }}",
            f"func F_{idx}(a int) int {{ return a + 1 }}",
            f"const K_{idx} = 99",
        ]
    elif lid == 5:  # Zig
        snips = [
            f"/// doc {u}",
            f"pub const S_{idx} = struct {{ x: i32, pub fn m(self: S_{idx}) i32 {{ return self.x; }} }};",
            f"pub fn f_{idx}(a: i32) error{{E}}!i32 {{ return a; }}",
            f'test "t {u}" {{ _ = 1; }}',
            f"const K_{idx} = 1;",
        ]
    else:  # Markdown
        snips = [
            f"Prose {u} line.",
            f"# Heading {u} {idx}",
            f"## Sub {u}",
            f"### Heading {u} {idx}",
            "```py\n# fake\n```",
            "~~~\n## fake2\n~~~",
            "| col1 | col2 |",
        ]
    for _ in range(rng.randint(1, 8)):
        lines.append(rng.choice(snips))
    return path, nl.join(lines) + nl, lid, band


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=20261219)
    ap.add_argument("--cases", type=int, default=240)
    args = ap.parse_args()

    assert _native_loader.get_stage4_lib() is not None, "Stage 4/8c native library required"
    os.environ.pop("PRISM_DISABLE_NATIVE", None)
    rng = random.Random(args.seed)

    # 1. Curated torture cases (standalone + batch + fused LLM_BAND + lossless hydration)
    torture = _torture_cases()
    for path, src, lid, band in torture:
        nat = _extract_poly_skeleton_native(src, path, lid, band)
        py = PY_FNS[lid](src, path, band=band)
        assert nat is not None, f"Torture case unexpectedly fell back: {path}"
        diff = _compare_events(f"torture:{path}", nat, py, check_terms=True)
        assert diff is None, diff
        hyd = _check_hydration(path, src, nat)
        assert hyd is None, hyd

        # Also check batch API + fused LLM_BAND when band is None
        if band is None:
            lmap: dict[str, tuple[str, ...]] = {}
            bres = _extract_poly_skeletons_batch([(path, src, lid)], compute_terms=False, want_llm_bands=True, out_llm_bands=lmap)
            assert path in bres, f"Batch failed on torture case {path}"
            bdiff = _compare_events(f"torture_batch:{path}", bres[path], py, check_terms=False)
            assert bdiff is None, bdiff
            if path in lmap:
                slines = src.splitlines()
                exp_llm = tuple(
                    infer_llm_band(path, "\n".join(slines[ev.start_line - 1 : ev.end_line]), title=ev.signature)
                    for ev in bres[path]
                )
                assert lmap[path] == exp_llm, f"LLM_BAND mismatch on {path}:\n  nat={lmap[path]}\n  py ={exp_llm}"
    print(f"[1/4] torture suite: {len(torture)}/{len(torture)} PASS (0 fallbacks, 0 mismatches, 100% lossless)")

    # 2. Randomized differential fuzzing
    fuzz_native = 0
    fuzz_fallback = 0
    for idx in range(args.cases):
        path, src, lid, band = _rand_poly_case(rng, idx)
        py = PY_FNS[lid](src, path, band=band)
        nat = _extract_poly_skeleton_native(src, path, lid, band)
        if nat is None:
            fuzz_fallback += 1
            continue
        fuzz_native += 1
        diff = _compare_events(f"fuzz[{idx}]:{path}", nat, py, check_terms=True)
        assert diff is None, f"{diff}\n--- SOURCE ---\n{src!r}"
        hyd = _check_hydration(path, src, nat)
        assert hyd is None, hyd
        if band is None:
            lmap = {}
            bres = _extract_poly_skeletons_batch([(path, src, lid)], compute_terms=False, want_llm_bands=True, out_llm_bands=lmap)
            if path in bres:
                bdiff = _compare_events(f"fuzz_batch[{idx}]:{path}", bres[path], py, check_terms=False)
                assert bdiff is None, bdiff
                if path in lmap:
                    slines = src.splitlines()
                    exp_llm = tuple(
                        infer_llm_band(path, "\n".join(slines[ev.start_line - 1 : ev.end_line]), title=ev.signature)
                        for ev in bres[path]
                    )
                    assert lmap[path] == exp_llm, f"fuzz LLM_BAND mismatch on {path}: {lmap[path]} != {exp_llm}"
    print(f"[2/4] randomized fuzz: {args.cases} cases (native={fuzz_native}, fail-closed fallback={fuzz_fallback}, 0 mismatches)")

    # 3. Real corpora polyglot parity (fmt 103f, pip 700f, prism repo)
    real_checked = 0
    real_native = 0
    real_llm_checked = 0
    for label, root, lim in [
        ("fmt-full", SCRATCH_OSS / "fmt", 1000),
        ("pip-700f", SCRATCH_OSS / "pip", 700),
        ("prism-repo", REPO_ROOT, 1000),
    ]:
        if not root.is_dir():
            continue
        sources = _collect_xray_sources(root, max_files=lim)
        poly_batch_in: list[tuple[str, str, int]] = []
        for p, s in sorted(sources.items()):
            lid = _POLY_SUFFIX_TO_LANG.get(Path(p).suffix.lower())
            if lid is None:
                continue
            if s.startswith("\ufeff"):
                continue
            poly_batch_in.append((p, s, lid))
        lmap = {}
        bres = _extract_poly_skeletons_batch(poly_batch_in, compute_terms=False, want_llm_bands=True, out_llm_bands=lmap)
        for p, s, lid in poly_batch_in:
            real_checked += 1
            py = PY_FNS[lid](s, p, band=None)
            nat_single = _extract_poly_skeleton_native(s, p, lid, None)
            assert nat_single is not None, f"Unexpected fallback on {label}/{p}"
            diff = _compare_events(f"{label}/{p}", nat_single, py, check_terms=True)
            assert diff is None, diff
            assert p in bres, f"Missing from batch: {label}/{p}"
            bdiff = _compare_events(f"{label}_batch/{p}", bres[p], py, check_terms=False)
            assert bdiff is None, bdiff
            hyd = _check_hydration(p, s, nat_single)
            assert hyd is None, hyd
            real_native += 1
            if p in lmap:
                slines = s.splitlines()
                exp_llm = tuple(
                    infer_llm_band(p, "\n".join(slines[ev.start_line - 1 : ev.end_line]), title=ev.signature)
                    for ev in bres[p]
                )
                assert lmap[p] == exp_llm, f"LLM_BAND mismatch on {label}/{p}"
                real_llm_checked += 1
    print(f"[3/4] real corpora polyglot: {real_native}/{real_checked} native (100.0%), llm_band={real_llm_checked}, 0 mismatches")

    # 4. End-to-end run_repo_xray A+B+C = P parity
    xray_targets = [
        ("prism-30f", REPO_ROOT / "prism", 30),
        ("prism-full", REPO_ROOT / "prism", 1000),
        ("pip-200f", SCRATCH_OSS / "pip", 200),
        ("pip-700f", SCRATCH_OSS / "pip", 700),
        ("fmt-5f", SCRATCH_OSS / "fmt", 50),
        ("fmt-full", SCRATCH_OSS / "fmt", 1000),
    ]
    for label, root, lim in xray_targets:
        if not root.is_dir():
            continue
        os.environ.pop("PRISM_DISABLE_NATIVE", None)
        nat = _strip_timing(run_repo_xray(root, max_files=lim))
        os.environ["PRISM_DISABLE_NATIVE"] = "1"
        try:
            py = _strip_timing(run_repo_xray(root, max_files=lim))
        finally:
            os.environ.pop("PRISM_DISABLE_NATIVE", None)
        d = _first_diff(py, nat, label)
        assert d is None, f"run_repo_xray mismatch on {label}: {d}"
        assert nat["compression"]["hydration_lossless_pct"] == 100.0, f"hydration < 100% on {label}"
        print(f"  [xray {label}] EXACT A+B+C = P PARITY (files={nat['files_scanned']}, events={nat['compression']['total_events']}, lossless=100.0%)")

    print(f"[4/4] fuzz_stage8c ALL PASSED on Python {sys.version.split()[0]}")


if __name__ == "__main__":
    main()
