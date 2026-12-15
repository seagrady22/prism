"""Prism 3-Space Case Study: Old vs. Modern C++ Stdlib -> Assembly -> Binary Executable.

Compiles 8 paired Old-C++ (C++98/03 style: virtual/dynamic_cast, raw pointers, new/delete,
sentinel out-params, unconstrained templates, manual iterators, C-strings, unchecked signed UB)
vs. Modern-C++ (C++17/20 style: std::variant/visit, std::span, std::unique_ptr, std::optional,
C++20 concepts/constexpr, ranges/lambdas, std::string_view, checked overflow/clamp) programs
through the host C++ compiler (clang++/g++) into three spaces:

  Space 1 — Problem Domain (C++ OOP / Value-Typed Source)
  Space 2 — Machine Code   (Compiled Assembly Instructions, -O0 and -O2)
  Space 3 — Binary         (Executable .text Bytes & 32-bit Instruction Words + .o size)

Applies Prism's zero-LLM spectroscopy (`lab.spectrum`) across all three spaces to measure:
  - How 12-pole `BND` (type/boundary walls) rises in Modern C++ yet evaporates during lowering
  - How zero-cost abstractions compress vs. how `dynamic_cast` / RTTI leaks into binary
  - How compiler UB assumptions literally erase bounds checks from ASM and Binary at -O2
  - How Wiener-Khinchin octave spectra transform from Phase III (C++ conceptual cloud) ->
    Phase II (ASM crystal) -> ARM64 period-4 binary lattice & Shannon entropy compression.

Usage:
    python -m lab.cpp_study [--opt O2] [--both] [--json]
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import statistics
import subprocess
import tempfile
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Sequence

import numpy as np

from lab.spectrum import (
    assess_rework_risk,
    classify_bands,
    octave_spectrum,
    tokenize,
)

# ---------------------------------------------------------------------------
# 8 Paired Old (C++98/03) vs. Modern (C++17/20) Stdlib Benchmarks
# Each pair performs the EXACT same computation so comparisons across the
# 3 spaces isolate language/stdlib semantics rather than algorithmic noise.
# ---------------------------------------------------------------------------

CPP_PAIRS: tuple[dict[str, str], ...] = (
    {
        "id": "01_dispatch",
        "title": "Polymorphic Dispatch & Casting",
        "old_label": "virtual + dynamic_cast + new/delete",
        "new_label": "std::variant + std::visit + overloaded",
        "old_cpp": r"""
#include <cstddef>

struct UnitBase {
    virtual ~UnitBase() {}
    virtual double to_gal() const = 0;
};
struct GalUnit : UnitBase {
    double qty;
    explicit GalUnit(double q) : qty(q) {}
    double to_gal() const override { return qty; }
};
struct MGalUnit : UnitBase {
    double qty;
    explicit MGalUnit(double q) : qty(q) {}
    double to_gal() const override { return qty * 1000.0; }
};
struct TonUnit : UnitBase {
    double qty;
    explicit TonUnit(double q) : qty(q) {}
    double to_gal() const override { return 0.0; }
};

double sum_water_old(UnitBase* const* items, std::size_t n) {
    double total = 0.0;
    for (std::size_t i = 0; i < n; ++i) {
        if (!items[i]) continue;
        if (const GalUnit* g = dynamic_cast<const GalUnit*>(items[i])) {
            total += g->qty;
        } else if (const MGalUnit* m = dynamic_cast<const MGalUnit*>(items[i])) {
            total += m->qty * 1000.0;
        } else if (dynamic_cast<const TonUnit*>(items[i])) {
            continue;
        }
    }
    return total;
}

double run_dispatch_old(double a, double b) {
    UnitBase* arr[3];
    arr[0] = new GalUnit(a);
    arr[1] = new MGalUnit(b);
    arr[2] = new TonUnit(5.0);
    double res = sum_water_old(arr, 3);
    for (int i = 0; i < 3; ++i) delete arr[i];
    return res;
}
""",
        "new_cpp": r"""
#include <cstddef>
#include <span>
#include <variant>

struct Gal { double qty; };
struct MGal { double qty; };
struct Ton { double qty; };
using BillingUnit = std::variant<Gal, MGal, Ton>;

template <class... Ts> struct overloaded : Ts... { using Ts::operator()...; };

double sum_water_new(std::span<const BillingUnit> items) {
    double total = 0.0;
    for (const auto& item : items) {
        total += std::visit(overloaded{
            [](const Gal& g)  { return g.qty; },
            [](const MGal& m) { return m.qty * 1000.0; },
            [](const Ton&)    { return 0.0; },
        }, item);
    }
    return total;
}

double run_dispatch_new(double a, double b) {
    const BillingUnit arr[3] = {Gal{a}, MGal{b}, Ton{5.0}};
    return sum_water_new(arr);
}
""",
    },
    {
        "id": "02_bounds",
        "title": "Sequence Bounds & Slicing",
        "old_label": "raw const int* + size_t ptr arithmetic",
        "new_label": "std::span<const int> + std::clamp",
        "old_cpp": r"""
#include <cstddef>

int sum_clamped_old(const int* data, std::size_t n, int lo, int hi) {
    if (!data || n == 0) return 0;
    int acc = 0;
    for (std::size_t i = 0; i < n; ++i) {
        int v = *(data + i);
        if (v < lo) v = lo;
        else if (v > hi) v = hi;
        acc += v;
    }
    return acc;
}

int slice_window_old(const int* data, std::size_t n, std::size_t off, std::size_t count) {
    if (!data || off >= n) return 0;
    std::size_t take = (off + count <= n) ? count : (n - off);
    return sum_clamped_old(data + off, take, 0, 1000);
}
""",
        "new_cpp": r"""
#include <algorithm>
#include <cstddef>
#include <span>

int sum_clamped_new(std::span<const int> data, int lo, int hi) {
    int acc = 0;
    for (int v : data) {
        acc += std::clamp(v, lo, hi);
    }
    return acc;
}

int slice_window_new(std::span<const int> data, std::size_t off, std::size_t count) {
    if (off >= data.size()) return 0;
    const auto take = std::min(count, data.size() - off);
    return sum_clamped_new(data.subspan(off, take), 0, 1000);
}
""",
    },
    {
        "id": "03_ownership",
        "title": "Resource Ownership & Lifetime",
        "old_label": "raw new[] / delete[] + manual cleanup",
        "new_label": "std::unique_ptr<int[]> + RAII move",
        "old_cpp": r"""
#include <cstddef>

int transform_buf_old(const int* src, std::size_t n, int factor) {
    if (!src || n == 0) return 0;
    int* buf = new int[n];
    for (std::size_t i = 0; i < n; ++i) {
        if (src[i] < 0) {
            delete[] buf;
            return -1;
        }
        buf[i] = src[i] * factor;
    }
    int sum = 0;
    for (std::size_t i = 0; i < n; ++i) sum += buf[i];
    delete[] buf;
    return sum;
}
""",
        "new_cpp": r"""
#include <cstddef>
#include <memory>
#include <span>

int transform_buf_new(std::span<const int> src, int factor) {
    if (src.empty()) return 0;
    auto buf = std::make_unique<int[]>(src.size());
    for (std::size_t i = 0; i < src.size(); ++i) {
        if (src[i] < 0) return -1;
        buf[i] = src[i] * factor;
    }
    int sum = 0;
    for (std::size_t i = 0; i < src.size(); ++i) sum += buf[i];
    return sum;
}
""",
    },
    {
        "id": "04_optional",
        "title": "Missing Values & Error Channels",
        "old_label": "sentinel -1 / nullptr bool out-param",
        "new_label": "std::optional<int> tagged sum type",
        "old_cpp": r"""
#include <cstddef>

bool find_rate_old(const int* keys, const int* vals, std::size_t n, int target, int* out) {
    if (!keys || !vals || !out) return false;
    for (std::size_t i = 0; i < n; ++i) {
        if (keys[i] == target) {
            *out = vals[i];
            return true;
        }
    }
    return false;
}

int safe_div_old(int num, int den, bool* ok) {
    if (den == 0) {
        if (ok) *ok = false;
        return -1;
    }
    if (ok) *ok = true;
    return num / den;
}

int bill_line_old(const int* keys, const int* vals, std::size_t n, int target, int qty) {
    int rate = 0;
    if (!find_rate_old(keys, vals, n, target, &rate)) return 0;
    bool ok = false;
    int unit = safe_div_old(rate, qty, &ok);
    return ok ? unit : 0;
}
""",
        "new_cpp": r"""
#include <cstddef>
#include <optional>
#include <span>

std::optional<int> find_rate_new(std::span<const int> keys, std::span<const int> vals, int target) {
    const std::size_t n = keys.size() < vals.size() ? keys.size() : vals.size();
    for (std::size_t i = 0; i < n; ++i) {
        if (keys[i] == target) return vals[i];
    }
    return std::nullopt;
}

std::optional<int> safe_div_new(int num, int den) {
    if (den == 0) return std::nullopt;
    return num / den;
}

int bill_line_new(std::span<const int> keys, std::span<const int> vals, int target, int qty) {
    const auto rate = find_rate_new(keys, vals, target);
    if (!rate) return 0;
    return safe_div_new(*rate, qty).value_or(0);
}
""",
    },
    {
        "id": "05_concepts",
        "title": "Generic Constraints & Compile-Time Bounds",
        "old_label": "unconstrained C++98 template duck-typing",
        "new_label": "C++20 concepts (std::integral) + constexpr",
        "old_cpp": r"""
#include <cstddef>

template <typename T>
T bounded_acc_old(const T* arr, std::size_t n, T init, T cap) {
    T acc = init;
    for (std::size_t i = 0; i < n; ++i) {
        acc += arr[i];
        if (acc > cap) acc = cap;
    }
    return acc;
}

int eval_int_old(const int* arr, std::size_t n) {
    return bounded_acc_old<int>(arr, n, 0, 50000);
}

long long eval_i64_old(const long long* arr, std::size_t n) {
    return bounded_acc_old<long long>(arr, n, 0LL, 5000000LL);
}
""",
        "new_cpp": r"""
#include <concepts>
#include <cstddef>
#include <span>

template <std::integral T>
constexpr T bounded_acc_new(std::span<const T> arr, T init, T cap) noexcept {
    T acc = init;
    for (T v : arr) {
        acc += v;
        if (acc > cap) acc = cap;
    }
    return acc;
}

int eval_int_new(std::span<const int> arr) noexcept {
    return bounded_acc_new<int>(arr, 0, 50000);
}

long long eval_i64_new(std::span<const long long> arr) noexcept {
    return bounded_acc_new<long long>(arr, 0LL, 5000000LL);
}
""",
    },
    {
        "id": "06_algorithms",
        "title": "Iteration, Functors vs. Lambdas",
        "old_label": "manual iterator loop + functor struct",
        "new_label": "std::accumulate + inline lambda",
        "old_cpp": r"""
#include <vector>

struct PositiveSquareSum {
    long long acc;
    PositiveSquareSum() : acc(0) {}
    void operator()(int x) {
        if (x > 0) acc += static_cast<long long>(x) * static_cast<long long>(x);
    }
};

long long filter_sq_old(const std::vector<int>& xs) {
    PositiveSquareSum fn;
    for (std::vector<int>::const_iterator it = xs.begin(); it != xs.end(); ++it) {
        fn(*it);
    }
    return fn.acc;
}
""",
        "new_cpp": r"""
#include <numeric>
#include <span>

long long filter_sq_new(std::span<const int> xs) noexcept {
    return std::accumulate(xs.begin(), xs.end(), 0LL, [](long long acc, int x) noexcept {
        return x > 0 ? acc + static_cast<long long>(x) * static_cast<long long>(x) : acc;
    });
}
""",
    },
    {
        "id": "07_strings",
        "title": "String Slicing & Tag Matching",
        "old_label": "const char* + strlen/strncmp null-scan",
        "new_label": "std::string_view length-bounded slice",
        "old_cpp": r"""
#include <cstddef>
#include <cstring>

int classify_unit_old(const char* raw) {
    if (!raw) return 0;
    std::size_t len = std::strlen(raw);
    if (len == 3 && std::strncmp(raw, "GAL", 3) == 0) return 1;
    if (len == 4 && std::strncmp(raw, "MGAL", 4) == 0) return 1000;
    if (len == 3 && std::strncmp(raw, "TON", 3) == 0) return -1;
    return 0;
}
""",
        "new_cpp": r"""
#include <string_view>

constexpr int classify_unit_new(std::string_view raw) noexcept {
    if (raw == "GAL")  return 1;
    if (raw == "MGAL") return 1000;
    if (raw == "TON")  return -1;
    return 0;
}

int classify_unit_entry(std::string_view raw) noexcept {
    return classify_unit_new(raw);
}
""",
    },
    {
        "id": "08_overflow_ub",
        "title": "Signed Overflow UB vs. Checked Bounds",
        "old_label": "unchecked signed int UB check (erased at -O2!)",
        "new_label": "numeric_limits + __builtin_mul_overflow checked",
        "old_cpp": r"""
#include <climits>

// Classic C++ UB trap: signed overflow is UB, so an optimizing compiler is
// legally allowed to assume (a + b >= a) for b >= 0 and DELETE the guard!
int checked_scale_ub(int qty, int bonus, bool* overflowed) {
    int scaled = qty * 1000;
    if (qty > 0 && scaled < 0) {
        *overflowed = true;
        return INT_MAX;
    }
    int total = scaled + bonus;
    if (bonus > 0 && total < scaled) {
        *overflowed = true;
        return INT_MAX;
    }
    *overflowed = false;
    return total;
}
""",
        "new_cpp": r"""
#include <limits>
#include <optional>

// Explicit well-defined overflow contract: no signed UB assumption allowed;
// hardware overflow flag (or explicit 64-bit limit check) MUST survive into binary!
std::optional<int> checked_scale_safe(int qty, int bonus) noexcept {
    int scaled = 0;
    if (__builtin_mul_overflow(qty, 1000, &scaled)) {
        return std::nullopt;
    }
    int total = 0;
    if (__builtin_add_overflow(scaled, bonus, &total)) {
        return std::nullopt;
    }
    if (total < 0 || total > std::numeric_limits<int>::max()) {
        return std::nullopt;
    }
    return total;
}
""",
    },
)


# ---------------------------------------------------------------------------
# Spectral & Structural Metrics Across All 3 Spaces (C++ / ASM / Binary)
# ---------------------------------------------------------------------------

_ASM_BRANCH_RX = re.compile(r"^\s*(?:b(?:\.[a-z]+)?|cbz|cbnz|tbz|tbnz|j[a-z]+|cmp|cmn|tst|subs|adds|ccmp|csel|brk)\b")
_ASM_INDIRECT_RTTI_RX = re.compile(r"\b(?:blr|br|__dynamic_cast|__cxa_|_ZTI|_ZTV|vtable)\b")
_ASM_CALL_RX = re.compile(r"^\s*(?:bl|blr|call)\b")
_ASM_DIRECTIVE_RX = re.compile(r"^\s*(?:\.|;|//|@|#)")
_ASM_LABEL_RX = re.compile(r"^\s*[A-Za-z0-9_$.]+:\s*$")


def shannon_entropy(items: Sequence[str | int]) -> float:
    """Exact Shannon entropy in bits per symbol."""
    n = len(items)
    if n == 0:
        return 0.0
    counts = Counter(items)
    return round(-sum((c / n) * math.log2(c / n) for c in counts.values()), 3)


def clean_assembly(asm_text: str) -> list[str]:
    """Keep pure executable machine instructions (drop assembler metadata, labels, comments)."""
    out: list[str] = []
    for ln in asm_text.splitlines():
        s = ln.split(";", 1)[0].split("//", 1)[0].strip()
        if not s or _ASM_DIRECTIVE_RX.match(s) or _ASM_LABEL_RX.match(s):
            continue
        out.append(s)
    return out


def extract_text_words_from_objdump(obj_path: Path) -> tuple[list[int], bytes]:
    """Extract real 32-bit machine words and raw bytes from `.text` via `objdump -d`."""
    out = subprocess.check_output(["objdump", "-d", str(obj_path)], text=True, errors="replace")
    words: list[int] = []
    raw = bytearray()
    # Apple arm64 objdump lines: "   0: d10103ff     sub sp, sp, #0x40"
    # x86_64 objdump lines:      "   0: 55 48 89 e5  push rbp"
    arm_rx = re.compile(r"^\s*[0-9a-f]+:\s+([0-9a-f]{8})\s+\S")
    x86_rx = re.compile(r"^\s*[0-9a-f]+:\s+((?:[0-9a-f]{2}\s+)+)\s*\S")
    for ln in out.splitlines():
        m = arm_rx.match(ln)
        if m:
            w = int(m.group(1), 16)
            words.append(w)
            raw.extend(w.to_bytes(4, "little"))
            continue
        m2 = x86_rx.match(ln)
        if m2:
            bxs = [int(h, 16) for h in m2.group(1).strip().split()]
            raw.extend(bxs)
    return words, bytes(raw)


def binary_byte_octave_spectrum(raw_bytes: bytes) -> dict[str, float | None]:
    """Exact permutation-normalized Wiener-Khinchin octave spectrum over a raw binary byte stream.

    Each distinct byte value (0x00..0xFF) forms an indicator wave weighted by IDF^2,
    normalized against the exact random-shuffle null (1.00 across all octaves).
    """
    n = len(raw_bytes)
    if n < 16:
        return {}
    counts = Counter(raw_bytes)
    idf = {b: -math.log2(c / n) for b, c in counts.items()}
    freqs = np.fft.rfftfreq(n, d=1.0)
    obs = np.zeros(len(freqs), dtype=np.float64)
    exp = np.zeros(len(freqs), dtype=np.float64)

    pos_map: dict[int, list[int]] = {}
    for idx, b in enumerate(raw_bytes):
        pos_map.setdefault(b, []).append(idx)

    for b, idxs in pos_map.items():
        k = len(idxs)
        if k < 2 or k >= n:
            continue
        x = np.zeros(n, dtype=np.float64)
        x[idxs] = 1.0
        x -= k / n
        X = np.fft.rfft(x)
        pwr = X.real ** 2 + X.imag ** 2
        e_null = (k * (n - k)) / (n - 1)
        w_sq = idf[b] ** 2
        obs += pwr * w_sq
        exp += e_null * w_sq

    octaves = [
        ("2-4", 2.0, 4.0), ("4-8", 4.0, 8.0), ("8-16", 8.0, 16.0),
        ("16-32", 16.0, 32.0), ("32-64", 32.0, 64.0), ("64-128", 64.0, 128.0),
        ("128-512", 128.0, 512.0),
    ]
    res: dict[str, float | None] = {}
    for lbl, p_lo, p_hi in octaves:
        mask = (freqs >= 1.0 / p_hi) & (freqs < 1.0 / p_lo) & (freqs > 0)
        if not np.any(mask) or float(np.sum(exp[mask])) < 1e-12:
            res[lbl] = None
        else:
            res[lbl] = round(float(np.sum(obs[mask]) / np.sum(exp[mask])), 2)
    return res


def arm64_period4_peak(raw_bytes: bytes) -> float:
    """Measure exact normalized spectral power at spatial period 4 bytes (frequency = 0.25 cycles/byte).

    Fixed-width 32-bit ARM64 instructions place opcode/register/immediate fields at fixed
    byte offsets mod 4, generating a sharp Phase-II crystal spike right at period = 4 bytes!
    """
    n = len(raw_bytes)
    if n < 16:
        return 0.0
    counts = Counter(raw_bytes)
    idf = {b: -math.log2(c / n) for b, c in counts.items()}
    freqs = np.fft.rfftfreq(n, d=1.0)
    obs = np.zeros(len(freqs), dtype=np.float64)
    exp = np.zeros(len(freqs), dtype=np.float64)
    pos_map: dict[int, list[int]] = {}
    for i, b in enumerate(raw_bytes):
        pos_map.setdefault(b, []).append(i)
    for b, idxs in pos_map.items():
        k = len(idxs)
        if k < 2 or k >= n:
            continue
        x = np.zeros(n, dtype=np.float64)
        x[idxs] = 1.0
        x -= k / n
        X = np.fft.rfft(x)
        obs += (X.real ** 2 + X.imag ** 2) * (idf[b] ** 2)
        exp += ((k * (n - k)) / (n - 1)) * (idf[b] ** 2)
    # Closest bin to frequency 0.25 (period = 4 bytes)
    idx4 = int(np.argmin(np.abs(freqs - 0.25)))
    if exp[idx4] < 1e-12:
        return 0.0
    return round(float(obs[idx4] / exp[idx4]), 2)


@dataclass(frozen=True)
class SpaceSnapshot:
    pair_id: str
    title: str
    variant: str          # "old" | "new"
    opt_level: str        # "O0" | "O2"
    # Space 1: C++ Source
    cpp_bytes: int
    cpp_tokens: int
    cpp_entropy_bits: float
    cpp_bnd_pct: float
    cpp_tru_mag_pct: float
    cpp_err_pct: float
    cpp_rework_ratio: float
    cpp_red_low_oct: float | None
    cpp_violet_low_oct: float | None
    # Space 2: Assembly
    asm_insns: int
    asm_tokens: int
    asm_entropy_bits: float
    asm_branches: int
    asm_calls: int
    asm_indirect_rtti: int
    asm_bnd_pct: float
    asm_red_low_oct: float | None
    asm_violet_low_oct: float | None
    # Space 3: Binary Executable
    obj_total_bytes: int
    text_bytes: int
    text_words: int
    bin_byte_entropy: float
    bin_word_entropy: float
    bin_period4_peak: float
    bin_oct_2_4: float | None
    bin_oct_16_32: float | None
    bin_oct_64_128: float | None
    src_to_bin_ratio: float


def _low_oct_mean(oct_d: dict, band: str) -> float | None:
    row = oct_d.get(band, {})
    vals = [row.get(k) for k in ("64-128", "128-512", "512+") if row.get(k) is not None]
    return round(sum(vals) / len(vals), 2) if vals else None


def analyze_cpp_snippet(
    pair_id: str,
    title: str,
    variant: str,
    cpp_src: str,
    opt_level: str,
    compiler: str,
    tmpdir: Path,
) -> SpaceSnapshot:
    stem = f"{pair_id}_{variant}_{opt_level}"
    src_path = tmpdir / f"{stem}.cpp"
    asm_path = tmpdir / f"{stem}.s"
    obj_path = tmpdir / f"{stem}.o"
    src_path.write_text(cpp_src.strip() + "\n", encoding="utf-8")

    # Compile to real Assembly (.s) and real Binary Object (.o)
    common_flags = [compiler, "-std=c++20", f"-{opt_level}", "-fno-asynchronous-unwind-tables"]
    subprocess.run([*common_flags, "-S", str(src_path), "-o", str(asm_path)], check=True)
    subprocess.run([*common_flags, "-c", str(src_path), "-o", str(obj_path)], check=True)

    # --- Space 1: Problem-Domain C++ Source ---
    cpp_toks = tokenize(cpp_src)
    cpp_rr = assess_rework_risk(cpp_src, path=f"{stem}.cpp")
    cpp_oct4 = octave_spectrum(cpp_toks, resolution=4)

    # --- Space 2: Machine-Code Assembly ---
    asm_raw = asm_path.read_text(encoding="utf-8", errors="replace")
    asm_lines = clean_assembly(asm_raw)
    asm_clean_text = "\n".join(asm_lines)
    asm_toks = tokenize(asm_clean_text)
    asm_rr = assess_rework_risk(asm_clean_text, path=f"{stem}.s")
    asm_oct4 = octave_spectrum(asm_toks, resolution=4)

    asm_branches = sum(1 for ln in asm_lines if _ASM_BRANCH_RX.match(ln))
    asm_calls = sum(1 for ln in asm_lines if _ASM_CALL_RX.match(ln))
    asm_indirect = sum(1 for ln in asm_lines if _ASM_INDIRECT_RTTI_RX.search(ln))

    # --- Space 3: Binary Executable (.o + .text machine bytes/words) ---
    obj_size = obj_path.stat().st_size
    words, raw_bytes = extract_text_words_from_objdump(obj_path)
    bin_oct = binary_byte_octave_spectrum(raw_bytes)
    p4_peak = arm64_period4_peak(raw_bytes)

    return SpaceSnapshot(
        pair_id=pair_id,
        title=title,
        variant=variant,
        opt_level=opt_level,
        cpp_bytes=len(cpp_src.encode("utf-8")),
        cpp_tokens=len(cpp_toks),
        cpp_entropy_bits=shannon_entropy(cpp_toks),
        cpp_bnd_pct=round(cpp_rr.bnd_share * 100.0, 1),
        cpp_tru_mag_pct=round(cpp_rr.mag_tru_share * 100.0, 1),
        cpp_err_pct=round(cpp_rr.pole_shares.get("ERR", 0.0) * 100.0, 1),
        cpp_rework_ratio=cpp_rr.rework_ratio,
        cpp_red_low_oct=_low_oct_mean(cpp_oct4, "red"),
        cpp_violet_low_oct=_low_oct_mean(cpp_oct4, "violet"),
        asm_insns=len(asm_lines),
        asm_tokens=len(asm_toks),
        asm_entropy_bits=shannon_entropy(asm_toks),
        asm_branches=asm_branches,
        asm_calls=asm_calls,
        asm_indirect_rtti=asm_indirect,
        asm_bnd_pct=round(asm_rr.bnd_share * 100.0, 1),
        asm_red_low_oct=_low_oct_mean(asm_oct4, "red"),
        asm_violet_low_oct=_low_oct_mean(asm_oct4, "violet"),
        obj_total_bytes=obj_size,
        text_bytes=len(raw_bytes),
        text_words=len(words),
        bin_byte_entropy=shannon_entropy(list(raw_bytes)),
        bin_word_entropy=shannon_entropy(words),
        bin_period4_peak=p4_peak,
        bin_oct_2_4=bin_oct.get("2-4"),
        bin_oct_16_32=bin_oct.get("16-32"),
        bin_oct_64_128=bin_oct.get("64-128"),
        src_to_bin_ratio=round(len(cpp_src.encode("utf-8")) / max(len(raw_bytes), 1), 2),
    )


def run_study(opt_levels: Sequence[str] = ("O0", "O2"), compiler: str | None = None) -> list[SpaceSnapshot]:
    cc = compiler or shutil.which("clang++") or shutil.which("g++")
    if not cc:
        raise RuntimeError("No C++20 compiler (clang++ or g++) found on PATH")
    snaps: list[SpaceSnapshot] = []
    with tempfile.TemporaryDirectory(prefix="prism_cpp_study_") as td:
        tmpdir = Path(td)
        for opt in opt_levels:
            for pair in CPP_PAIRS:
                snaps.append(analyze_cpp_snippet(pair["id"], pair["title"], "old", pair["old_cpp"], opt, cc, tmpdir))
                snaps.append(analyze_cpp_snippet(pair["id"], pair["title"], "new", pair["new_cpp"], opt, cc, tmpdir))
    return snaps


def format_report(snaps: Sequence[SpaceSnapshot]) -> str:
    lines: list[str] = []
    for opt in sorted({s.opt_level for s in snaps}):
        sub = [s for s in snaps if s.opt_level == opt]
        lines.append(f"\n================ PRISM 3-SPACE REPORT (-{opt}) ================")
        lines.append(
            f"{'Pair':13s} {'Var':3s} | {'C++ B':>5s} {'BND%':>5s} {'H_cpp':>5s} | "
            f"{'ASM#':>4s} {'Br':>3s} {'RTTI':>4s} {'BND%':>5s} {'H_asm':>5s} | "
            f"{'.o B':>6s} {'.txt':>4s} {'H_by':>5s} {'P4pk':>5s} {'S/B':>5s}"
        )
        lines.append("-" * 105)
        for s in sub:
            lines.append(
                f"{s.pair_id:13s} {s.variant:3s} | {s.cpp_bytes:5d} {s.cpp_bnd_pct:4.1f}% {s.cpp_entropy_bits:5.2f} | "
                f"{s.asm_insns:4d} {s.asm_branches:3d} {s.asm_indirect_rtti:4d} {s.asm_bnd_pct:4.1f}% {s.asm_entropy_bits:5.2f} | "
                f"{s.obj_total_bytes:6d} {s.text_bytes:4d} {s.bin_byte_entropy:5.2f} {s.bin_period4_peak:5.2f} {s.src_to_bin_ratio:4.2f}x"
            )
        old_s = [s for s in sub if s.variant == "old"]
        new_s = [s for s in sub if s.variant == "new"]
        lines.append("-" * 105)
        for lbl, grp in (("MEAN OLD", old_s), ("MEAN NEW", new_s)):
            lines.append(
                f"{lbl:17s} | {statistics.mean(x.cpp_bytes for x in grp):5.0f} "
                f"{statistics.mean(x.cpp_bnd_pct for x in grp):4.1f}% "
                f"{statistics.mean(x.cpp_entropy_bits for x in grp):5.2f} | "
                f"{statistics.mean(x.asm_insns for x in grp):4.1f} "
                f"{statistics.mean(x.asm_branches for x in grp):3.1f} "
                f"{statistics.mean(x.asm_indirect_rtti for x in grp):4.1f} "
                f"{statistics.mean(x.asm_bnd_pct for x in grp):4.1f}% "
                f"{statistics.mean(x.asm_entropy_bits for x in grp):5.2f} | "
                f"{statistics.mean(x.obj_total_bytes for x in grp):6.0f} "
                f"{statistics.mean(x.text_bytes for x in grp):4.0f} "
                f"{statistics.mean(x.bin_byte_entropy for x in grp):5.2f} "
                f"{statistics.mean(x.bin_period4_peak for x in grp):5.2f} "
                f"{statistics.mean(x.src_to_bin_ratio for x in grp):4.2f}x"
            )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Prism 3-Space C++ -> ASM -> Binary Case Study")
    ap.add_argument("--opt", default="O2", choices=("O0", "O2", "both"), help="Optimization level")
    ap.add_argument("--json", action="store_true", help="Emit JSON snapshots")
    args = ap.parse_args(argv)
    opts = ("O0", "O2") if args.opt == "both" else (args.opt,)
    snaps = run_study(opts)
    if args.json:
        print(json.dumps([asdict(s) for s in snaps], indent=2))
    else:
        print(format_report(snaps))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
