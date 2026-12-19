"""Prism Acoustic-Focused Thermodynamic Contention Language (Zero-Dependency Stdlib Leaf).

Unifies microfluidic Gor'kov acoustic focusing, Euclidean polyrhythmic contention pulsing,
Wien thermal blackbody fluorescence spectroscopy, Feynman-Smoluchowski flashing ratchets,
Pfann semiconductor zone refining, and Gibbs free-energy crystallization in a deterministic,
fuel-bounded 8-opcode VM:

  1. ``FOCUS(freq_mode)`` — Gor'kov acoustic radiation focusing
     ``Phi = (5*rho_p - 2*rho_0)/(2*rho_p + rho_0) - beta_p/beta_0`` bridging
     ``prism.eidophone`` standing-wave nodal lines, ``prism.lambdaphone`` task focusing,
     and ``prism.thermo`` Kolmogorov compressibility (``beta_p``): snaps dense/stiff
     streams (``Phi > 0``) onto the pressure node (prime laser/sort lane) and ejects
     compressible boilerplate (``Phi < 0``) to antinodes with zero sheath waste.
  2. ``PIN(cold_zone)`` — freeze cold reservoir (``T_c``) to maximize Carnot efficiency
     ``eta = 1 - T_c / T_h`` while protecting solidified cold items from disturbance.
  3. ``CLASH(keys, pulses, steps)`` — pulse deliberate contention onto focused hot L1 bins
     via ``prism.stoich.bjorklund_rhythm(pulses, steps)`` to raise ``T_h``.
  4. ``RADIATE(band)`` — emit Wien thermal radiation from collision energy into
     ``prism.fluor.excite_fluorophores`` + ``nnls_unmix`` so contention pulses light up
     ``GFP``/``YFP``/``CFP`` fluorophores while ``PIN`` stays optically dark.
  5. ``HARVEST(BIN_SORT|COMBINE|DEDUP)`` — trigger at collision peaks when items are
     co-located in hot L1 bins for opportunistic zero-gather micro-sorting, combining,
     or run coalescing while strictly conserving the exact multiset.
  6. ``RATCHET(asc|desc)`` — Feynman-Smoluchowski flashing ratchet: asymmetric pawl gate
     letting heated items cross downhill while blocking backward slip on quench.
  7. ``SWEEP(zone_width)`` — Pfann zone refining: slide a narrow hot contention window
     across active items so unsorted outliers sweep to the boundary.
  8. ``QUENCH(rate)`` — cool ``T_h -> T_c`` tracking the Gibbs phase flip
     ``Delta_G = Delta_H - T * Delta_S`` until sorted crystalline convergence.

Leaf-safe dependency rule: top-level imports ONLY Python stdlib (all cross-module calls
into ``prism.stoich``, ``prism.fluor``, ``prism.eidophone``, ``prism.lambdaphone``,
``prism.thermo``, and ``prism._safe_io`` are downward lazy imports -> guaranteed 0 cycles).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
import math
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any, Mapping, Sequence

__all__ = [
    "FURNACE_OPCODES",
    "HARVEST_MODES",
    "RATCHET_DIRECTIONS",
    "WIEN_B_NM_K",
    "FurnaceInstruction",
    "FocusedStream",
    "AcousticFocusReport",
    "RadiationTelemetry",
    "FurnaceTraceStep",
    "FurnaceResult",
    "ContentionBenchmarkCase",
    "ContentionBenchmarkReport",
    "WireframeNode",
    "InflatedSpan",
    "ResonantTwin",
    "InflationReport",
    "PrimeLobeIndex",
    "gorkov_contrast_factor",
    "gorkov_acoustic_focus",
    "parse_furnace_program",
    "run_furnace",
    "run_ratchet_sort",
    "run_zone_refine_sort",
    "benchmark_contention_sort",
    "analyze_paths_focus",
    "inflate_spans",
    "build_prime_lobe_index",
    "expand_lobe",
    "find_resonant_twins",
    "analyze_paths_lobe",
    "format_furnace_report",
]

FURNACE_OPCODES: tuple[str, ...] = (
    "FOCUS",
    "PIN",
    "CLASH",
    "RADIATE",
    "HARVEST",
    "RATCHET",
    "SWEEP",
    "QUENCH",
)
HARVEST_MODES: tuple[str, ...] = ("BIN_SORT", "COMBINE", "DEDUP")
RATCHET_DIRECTIONS: tuple[str, ...] = ("asc", "desc")

# Wien displacement constant b = 2.897771955e6 nm * K (CODATA 2018 exact SI)
WIEN_B_NM_K: float = 2_897_771.955

_MAX_PROGRAM_INSTRUCTIONS = 1024
_MAX_ITEMS = 4096
_MAX_FUEL_STEPS = 100_000
_MAX_CLASH_STEPS = 1024
_MAX_HOT_BINS = 1024
_MAX_ZONE_WIDTH = 4096
_MAX_FREQ_MODE = 16
_MAX_TRACE_STEPS = 4096
_MAX_TELEMETRY_EVENTS = 256

_DEFAULT_RHO_0 = 1.0
_DEFAULT_BETA_0 = 0.55
_MIN_T_COLD = 1e-12
_MAX_T_COLD = 1e150

_NAMED_FREQ_MODES: Mapping[str, tuple[str, int, float]] = MappingProxyType(
    {
        "fundamental": ("fundamental", 1, 1_000_000.0),
        "nodal": ("nodal", 1, 1_000_000.0),
        "auto": ("auto", 1, 1_000_000.0),
        "harmonic": ("harmonic", 2, 2_000_000.0),
        "overtone": ("overtone", 3, 3_000_000.0),
    }
)

_RADIATE_SPECIAL_BANDS: frozenset[str] = frozenset({"wien", "auto", "thermal", "pin", "cold"})
_RADIATE_LASER_NAMES: frozenset[str] = frozenset(
    {
        "all", "uv", "violet", "cyan", "blue", "green", "yellow", "orange", "red",
        "bfp", "cfp", "gfp", "yfp", "ofp", "rfp",
    }
)
_PIN_KEYWORDS: frozenset[str] = frozenset({"sorted", "head", "left", "tail", "right", "none"})
_CLASH_KEYWORDS: frozenset[str] = frozenset({"all", "active", "window", "focused"})

_FURNACE_SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules",
        "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
        "target", "dist", "build", ".prism_hub", ".prism_tag_team",
    }
)
_FURNACE_SOURCE_EXTS: frozenset[str] = frozenset(
    {
        ".py", ".pyi", ".rs", ".c", ".h", ".cc", ".cpp", ".cxx", ".hh", ".hpp",
        ".go", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".swift", ".java",
        ".kt", ".rb", ".php", ".sh", ".sql", ".md", ".toml", ".json",
    }
)

_CALL_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*\((.*)\)\s*$")
_FREQ_HZ_RX = re.compile(r"^([0-9]+(?:\.[0-9]+)?)\s*(hz|khz|mhz|ghz)$", re.IGNORECASE | re.ASCII)
_MODE_M_RX = re.compile(r"^m([1-9][0-9]*)$", re.IGNORECASE | re.ASCII)
_SLICE_RX = re.compile(r"^(\d+)\s*:\s*(\d+)$", re.ASCII)
_RANGE_RX = re.compile(r"^(\d+)\s*\.\.\s*(\d+)$", re.ASCII)
_INT_ASCII_RX = re.compile(r"^[+-]?\d+$", re.ASCII)
_UINT_ASCII_RX = re.compile(r"^\d+$", re.ASCII)


# ---------------------------------------------------------------------------
# Strict Numeric & Input Validators
# ---------------------------------------------------------------------------


def _finite_float(val: Any, *, label: str = "value") -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{label} must be finite numeric, got {type(val).__name__}")
    try:
        fv = float(val)
    except OverflowError as exc:
        raise ValueError(f"{label} overflows IEEE-754 float") from exc
    if not math.isfinite(fv):
        raise ValueError(f"{label} must be finite, got {val!r}")
    return fv


def _finite_pos(val: Any, *, label: str = "value") -> float:
    fv = _finite_float(val, label=label)
    if fv <= 0.0:
        raise ValueError(f"{label} must be > 0, got {fv!r}")
    return fv


def _strict_int(val: Any, *, label: str = "value") -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"{label} must be int, got {type(val).__name__}")
    return val


def _validate_items(items: Sequence[int | float]) -> list[int | float]:
    if isinstance(items, (str, bytes, bytearray)) or not isinstance(items, Sequence):
        raise ValueError("items must be a sequence of finite numbers")
    if len(items) > _MAX_ITEMS:
        raise ValueError(f"items length ({len(items)}) exceeds cap ({_MAX_ITEMS})")
    out: list[int | float] = []
    for idx, elem in enumerate(items):
        if isinstance(elem, bool) or not isinstance(elem, (int, float)):
            raise ValueError(f"items[{idx}] must be finite int or float, got {type(elem).__name__}")
        try:
            fv = float(elem)
        except OverflowError as exc:
            raise ValueError(f"items[{idx}] overflows IEEE-754 float") from exc
        if not math.isfinite(fv):
            raise ValueError(f"items[{idx}] must be finite, got {elem!r}")
        out.append(elem)
    return out


def _validate_direction(direction: str, *, label: str = "direction") -> str:
    if not isinstance(direction, str):
        raise ValueError(f"{label} must be 'asc' or 'desc'")
    low = direction.strip().lower()
    if low not in RATCHET_DIRECTIONS:
        raise ValueError(f"{label} must be 'asc' or 'desc', got {direction!r}")
    return low


def _typed_multiset(seq: Sequence[int | float]) -> Counter[tuple[type, int, int | float]]:
    """Exact typed multiset distinguishing int vs float AND -0.0 vs +0.0."""
    return Counter(
        (type(x), -1 if (isinstance(x, float) and math.copysign(1.0, x) < 0.0) else 1, x)
        for x in seq
    )


def _exact_combine_sum(vals: Sequence[int | float]) -> int | float:
    """Compute exact sum for HARVEST(COMBINE): exact int for all-int bins, Fraction for floats.

    Immune to intermediate IEEE-754 overflow (e.g. [1e308, 1e308, -1e308] -> 1e308) and
    2^53 integer precision loss ([2**53 + 1, -2**53] -> 1). Raises ValueError on true float overflow.
    """
    if all(type(v) is int for v in vals):
        return sum(int(v) for v in vals)
    total_q = sum((Fraction(v) for v in vals), Fraction(0))
    try:
        fv = float(total_q)
    except OverflowError as exc:
        raise ValueError("HARVEST(COMBINE) bin sum overflows IEEE-754 float") from exc
    if not math.isfinite(fv):
        raise ValueError("HARVEST(COMBINE) bin sum overflows IEEE-754 float")
    return fv


def _count_inversions(seq: Sequence[int | float], direction: str = "asc") -> int:
    """Exact O(n log n) inversion count with respect to `asc` or `desc`."""
    n = len(seq)
    if n < 2:
        return 0
    arr = list(seq)
    buf = [0] * n  # type: ignore[list-item]
    inv = 0
    width = 1
    desc = direction == "desc"
    while width < n:
        for left in range(0, n, 2 * width):
            mid = min(left + width, n)
            right = min(left + 2 * width, n)
            i, j, k = left, mid, left
            while i < mid and j < right:
                if (arr[i] >= arr[j]) if desc else (arr[i] <= arr[j]):
                    buf[k] = arr[i]  # type: ignore[assignment]
                    i += 1
                else:
                    buf[k] = arr[j]  # type: ignore[assignment]
                    inv += mid - i
                    j += 1
                k += 1
            while i < mid:
                buf[k] = arr[i]  # type: ignore[assignment]
                i += 1
                k += 1
            while j < right:
                buf[k] = arr[j]  # type: ignore[assignment]
                j += 1
                k += 1
            arr[left:right] = buf[left:right]
        width *= 2
    return inv


def _is_ordered(seq: Sequence[int | float], direction: str = "asc") -> bool:
    if len(seq) < 2:
        return True
    if direction == "desc":
        return all(seq[i] >= seq[i + 1] for i in range(len(seq) - 1))
    return all(seq[i] <= seq[i + 1] for i in range(len(seq) - 1))


def _simulate_cold_baseline_transport(seq: Sequence[int | float], direction: str = "asc") -> int:
    """Exact deterministic cold-gather bottom-up merge-sort memory transfer count (0 L1 reuse).

    Each pairwise comparison pays 2 cold reads; each emitted element pays 1 write to the
    merge buffer + 1 copy-back write (2 cold writes). For n <= 1 returns 0.
    """
    n = len(seq)
    if n <= 1:
        return 0
    arr = list(seq)
    buf = list(seq)
    transfers = 0
    width = 1
    desc = direction == "desc"
    while width < n:
        for left in range(0, n, 2 * width):
            mid = min(left + width, n)
            right = min(left + 2 * width, n)
            if mid >= right:
                continue
            i, j, k = left, mid, left
            while i < mid and j < right:
                transfers += 2  # 2 cold reads for comparison
                if (arr[i] >= arr[j]) if desc else (arr[i] <= arr[j]):
                    buf[k] = arr[i]
                    i += 1
                else:
                    buf[k] = arr[j]
                    j += 1
                transfers += 1  # cold write to merge buffer
                k += 1
            while i < mid:
                buf[k] = arr[i]
                transfers += 2  # cold read + cold write
                i += 1
                k += 1
            while j < right:
                buf[k] = arr[j]
                transfers += 2  # cold read + cold write
                j += 1
                k += 1
            arr[left:right] = buf[left:right]
            transfers += right - left  # copy-back writes
        width *= 2
    return transfers


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FurnaceInstruction:
    opcode: str
    args: tuple[Any, ...]
    lineno: int
    raw: str

    def to_dict(self) -> dict[str, Any]:
        norm_args: list[Any] = []
        for a in self.args:
            if isinstance(a, tuple):
                norm_args.append(list(a))
            else:
                norm_args.append(a)
        return {
            "opcode": self.opcode,
            "args": norm_args,
            "lineno": self.lineno,
            "raw": self.raw,
        }


@dataclass(frozen=True)
class FocusedStream:
    name: str
    rho_p: float
    beta_p: float
    contrast_phi: float
    lane: str  # "NODE" | "ANTINODE" | "NEUTRAL"
    gorkov_potential: float
    kolmogorov_ratio: float
    eidophone_psi: float
    lambdaphone_score: float
    acoustic_force_sign: int  # +1 -> pressure node, -1 -> antinode, 0 -> neutral

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "rho_p": self.rho_p,
            "beta_p": self.beta_p,
            "contrast_phi": self.contrast_phi,
            "lane": self.lane,
            "gorkov_potential": self.gorkov_potential,
            "kolmogorov_ratio": self.kolmogorov_ratio,
            "eidophone_psi": self.eidophone_psi,
            "lambdaphone_score": self.lambdaphone_score,
            "acoustic_force_sign": self.acoustic_force_sign,
        }


@dataclass(frozen=True)
class AcousticFocusReport:
    freq_mode: str
    mode_index: int
    frequency_hz: float
    resonant_lambda: float
    rho_0: float
    beta_0: float
    streams: tuple[FocusedStream, ...]
    node_streams: tuple[str, ...]
    antinode_streams: tuple[str, ...]
    neutral_streams: tuple[str, ...]
    separation_gap: float
    sheath_waste_ratio: float
    node_fraction: float
    eidophone_nodal_spine: tuple[str, ...]
    lambdaphone_active: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "freq_mode": self.freq_mode,
            "mode_index": self.mode_index,
            "frequency_hz": self.frequency_hz,
            "resonant_lambda": self.resonant_lambda,
            "rho_0": self.rho_0,
            "beta_0": self.beta_0,
            "streams": [s.to_dict() for s in self.streams],
            "node_streams": list(self.node_streams),
            "antinode_streams": list(self.antinode_streams),
            "neutral_streams": list(self.neutral_streams),
            "separation_gap": self.separation_gap,
            "sheath_waste_ratio": self.sheath_waste_ratio,
            "node_fraction": self.node_fraction,
            "eidophone_nodal_spine": list(self.eidophone_nodal_spine),
            "lambdaphone_active": self.lambdaphone_active,
        }


@dataclass(frozen=True)
class RadiationTelemetry:
    step: int
    band: str
    peak_wavelength_nm: float
    laser_wavelengths_nm: tuple[float, ...]
    excited_intensities: Mapping[str, float]
    detector_spectrum: tuple[float, ...]
    unmixed_abundances: Mapping[str, float]
    molar_fractions: Mapping[str, float]
    r_squared: float
    total_fluorescence: float
    cold_zone_fluorescence: float
    is_dark: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "step": self.step,
            "band": self.band,
            "peak_wavelength_nm": self.peak_wavelength_nm,
            "laser_wavelengths_nm": list(self.laser_wavelengths_nm),
            "excited_intensities": dict(self.excited_intensities),
            "detector_spectrum": list(self.detector_spectrum),
            "unmixed_abundances": dict(self.unmixed_abundances),
            "molar_fractions": dict(self.molar_fractions),
            "r_squared": self.r_squared,
            "total_fluorescence": self.total_fluorescence,
            "cold_zone_fluorescence": self.cold_zone_fluorescence,
            "is_dark": self.is_dark,
        }


@dataclass(frozen=True)
class FurnaceTraceStep:
    step: int
    pc: int
    opcode: str
    t_cold: float
    t_hot: float
    carnot_eta: float
    inversions: int
    delta_h: float
    delta_s: float
    delta_g: float
    collisions: int
    harvested_ops: int
    transport_ops: int
    pinned_count: int
    focus_node_count: int
    focus_antinode_count: int
    radiation_nm: float
    total_fluorescence: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "step": self.step,
            "pc": self.pc,
            "opcode": self.opcode,
            "t_cold": self.t_cold,
            "t_hot": self.t_hot,
            "carnot_eta": self.carnot_eta,
            "inversions": self.inversions,
            "delta_h": self.delta_h,
            "delta_s": self.delta_s,
            "delta_g": self.delta_g,
            "collisions": self.collisions,
            "harvested_ops": self.harvested_ops,
            "transport_ops": self.transport_ops,
            "pinned_count": self.pinned_count,
            "focus_node_count": self.focus_node_count,
            "focus_antinode_count": self.focus_antinode_count,
            "radiation_nm": self.radiation_nm,
            "total_fluorescence": self.total_fluorescence,
        }


@dataclass(frozen=True)
class FurnaceResult:
    program: tuple[FurnaceInstruction, ...]
    input_items: tuple[int | float, ...]
    output_items: tuple[int | float, ...]
    direction: str
    is_sorted: bool
    multiset_conserved: bool
    converged: bool
    halted_reason: str  # "CONVERGED" | "COMPLETED" | "FUEL_EXHAUSTED"
    steps_executed: int
    max_steps: int
    t_cold: float
    t_hot: float
    peak_t_hot: float
    carnot_efficiency: float
    peak_carnot_efficiency: float
    initial_inversions: int
    final_inversions: int
    delta_h: float
    delta_s: float
    delta_g: float
    gibbs_flipped: bool
    total_collisions: int
    collision_harvests: int
    hot_bin_hits: int
    ratchet_crossings: int
    ratchet_blocked_slips: int
    transport_ops: int
    cold_baseline_transport: int
    transport_savings_ratio: float
    harvest_efficiency: float
    pinned_indices: tuple[int, ...]
    focused_node_indices: tuple[int, ...]
    focused_antinode_indices: tuple[int, ...]
    combined_bins: tuple[Mapping[str, Any], ...]
    dedup_groups: tuple[tuple[int | float, int], ...]
    focus_reports: tuple[AcousticFocusReport, ...]
    radiation_events: tuple[RadiationTelemetry, ...]
    trace: tuple[FurnaceTraceStep, ...]
    trace_truncated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "program": [ins.to_dict() for ins in self.program],
            "input_items": list(self.input_items),
            "output_items": list(self.output_items),
            "direction": self.direction,
            "is_sorted": self.is_sorted,
            "multiset_conserved": self.multiset_conserved,
            "converged": self.converged,
            "halted_reason": self.halted_reason,
            "steps_executed": self.steps_executed,
            "max_steps": self.max_steps,
            "t_cold": self.t_cold,
            "t_hot": self.t_hot,
            "peak_t_hot": self.peak_t_hot,
            "carnot_efficiency": self.carnot_efficiency,
            "peak_carnot_efficiency": self.peak_carnot_efficiency,
            "initial_inversions": self.initial_inversions,
            "final_inversions": self.final_inversions,
            "delta_h": self.delta_h,
            "delta_s": self.delta_s,
            "delta_g": self.delta_g,
            "gibbs_flipped": self.gibbs_flipped,
            "total_collisions": self.total_collisions,
            "collision_harvests": self.collision_harvests,
            "hot_bin_hits": self.hot_bin_hits,
            "ratchet_crossings": self.ratchet_crossings,
            "ratchet_blocked_slips": self.ratchet_blocked_slips,
            "transport_ops": self.transport_ops,
            "cold_baseline_transport": self.cold_baseline_transport,
            "transport_savings_ratio": self.transport_savings_ratio,
            "harvest_efficiency": self.harvest_efficiency,
            "pinned_indices": list(self.pinned_indices),
            "focused_node_indices": list(self.focused_node_indices),
            "focused_antinode_indices": list(self.focused_antinode_indices),
            "combined_bins": [dict(cb) for cb in self.combined_bins],
            "dedup_groups": [[val, cnt] for val, cnt in self.dedup_groups],
            "focus_reports": [fr.to_dict() for fr in self.focus_reports],
            "radiation_events": [re_.to_dict() for re_ in self.radiation_events],
            "trace": [tr.to_dict() for tr in self.trace],
            "trace_truncated": self.trace_truncated,
        }


@dataclass(frozen=True)
class ContentionBenchmarkCase:
    name: str
    size: int
    pattern: str
    direction: str
    ratchet_sorted: bool
    ratchet_conserved: bool
    zone_refine_sorted: bool
    zone_refine_conserved: bool
    cold_baseline_transport: int
    ratchet_transport: int
    zone_refine_transport: int
    ratchet_harvests: int
    zone_refine_harvests: int
    ratchet_savings_ratio: float
    zone_refine_savings_ratio: float
    ratchet_carnot_eta: float
    zone_refine_carnot_eta: float
    ratchet_gibbs_flipped: bool
    zone_refine_gibbs_flipped: bool
    ratchet_steps: int
    zone_refine_steps: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "size": self.size,
            "pattern": self.pattern,
            "direction": self.direction,
            "ratchet_sorted": self.ratchet_sorted,
            "ratchet_conserved": self.ratchet_conserved,
            "zone_refine_sorted": self.zone_refine_sorted,
            "zone_refine_conserved": self.zone_refine_conserved,
            "cold_baseline_transport": self.cold_baseline_transport,
            "ratchet_transport": self.ratchet_transport,
            "zone_refine_transport": self.zone_refine_transport,
            "ratchet_harvests": self.ratchet_harvests,
            "zone_refine_harvests": self.zone_refine_harvests,
            "ratchet_savings_ratio": self.ratchet_savings_ratio,
            "zone_refine_savings_ratio": self.zone_refine_savings_ratio,
            "ratchet_carnot_eta": self.ratchet_carnot_eta,
            "zone_refine_carnot_eta": self.zone_refine_carnot_eta,
            "ratchet_gibbs_flipped": self.ratchet_gibbs_flipped,
            "zone_refine_gibbs_flipped": self.zone_refine_gibbs_flipped,
            "ratchet_steps": self.ratchet_steps,
            "zone_refine_steps": self.zone_refine_steps,
        }


@dataclass(frozen=True)
class ContentionBenchmarkReport:
    direction: str
    zone_width: int
    pulses: int
    steps: int
    quench_rate: float
    all_sorted: bool
    all_conserved: bool
    mean_ratchet_savings_ratio: float
    mean_zone_refine_savings_ratio: float
    total_ratchet_harvests: int
    total_zone_refine_harvests: int
    cases: tuple[ContentionBenchmarkCase, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "direction": self.direction,
            "zone_width": self.zone_width,
            "pulses": self.pulses,
            "steps": self.steps,
            "quench_rate": self.quench_rate,
            "all_sorted": self.all_sorted,
            "all_conserved": self.all_conserved,
            "mean_ratchet_savings_ratio": self.mean_ratchet_savings_ratio,
            "mean_zone_refine_savings_ratio": self.mean_zone_refine_savings_ratio,
            "total_ratchet_harvests": self.total_ratchet_harvests,
            "total_zone_refine_harvests": self.total_zone_refine_harvests,
            "cases": [c.to_dict() for c in self.cases],
        }


# ---------------------------------------------------------------------------
# 1. Gor'kov Acoustic Radiation Focusing (FOCUS Opcode & Code-Stream Separator)
# ---------------------------------------------------------------------------


def _parse_freq_mode(raw_mode: str | int) -> tuple[str, int, float]:
    """Parse acoustic standing-wave frequency mode into `(canonical_name, mode_index, frequency_hz)`."""
    if isinstance(raw_mode, bool):
        raise ValueError("freq_mode must be a mode name, integer 1..16, or Hz/kHz/MHz string, not bool")
    if isinstance(raw_mode, int):
        if raw_mode < 1 or raw_mode > _MAX_FREQ_MODE:
            raise ValueError(f"freq_mode index must be in [1, {_MAX_FREQ_MODE}], got {raw_mode}")
        return f"m{raw_mode}", raw_mode, float(raw_mode) * 1_000_000.0
    if not isinstance(raw_mode, str) or not raw_mode.strip():
        raise ValueError(f"invalid freq_mode: {raw_mode!r}")
    tok = raw_mode.strip().strip("\"'")
    low = tok.lower()
    if low in _NAMED_FREQ_MODES:
        return _NAMED_FREQ_MODES[low]
    m_mode = _MODE_M_RX.match(low)
    if m_mode:
        idx = int(m_mode.group(1))
        if idx < 1 or idx > _MAX_FREQ_MODE:
            raise ValueError(f"freq_mode index must be in [1, {_MAX_FREQ_MODE}], got {raw_mode!r}")
        return f"m{idx}", idx, float(idx) * 1_000_000.0
    if low.isascii() and low.isdigit():
        idx = int(low)
        if idx < 1 or idx > _MAX_FREQ_MODE:
            raise ValueError(f"freq_mode index must be in [1, {_MAX_FREQ_MODE}], got {raw_mode!r}")
        return f"m{idx}", idx, float(idx) * 1_000_000.0
    m_hz = _FREQ_HZ_RX.match(low)
    if m_hz:
        val = _finite_pos(float(m_hz.group(1)), label="frequency")
        unit = m_hz.group(2).lower()
        mult = {"hz": 1.0, "khz": 1_000.0, "mhz": 1_000_000.0, "ghz": 1_000_000_000.0}[unit]
        freq_hz = val * mult
        if not math.isfinite(freq_hz) or freq_hz <= 0.0:
            raise ValueError(f"frequency out of range: {raw_mode!r}")
        # Map acoustic frequency into standing-wave harmonic index 1..16 (1 MHz = fundamental, half-up)
        mode_idx = max(1, min(_MAX_FREQ_MODE, int(math.floor(freq_hz / 1_000_000.0 + 0.5)) or 1))
        return tok, mode_idx, freq_hz
    raise ValueError(
        f"unknown freq_mode {raw_mode!r}; expected fundamental|harmonic|overtone|nodal|auto|m1..m16|1..16|<num>Hz/kHz/MHz"
    )


def gorkov_contrast_factor(
    rho_p: float,
    beta_p: float,
    *,
    rho_0: float = _DEFAULT_RHO_0,
    beta_0: float = _DEFAULT_BETA_0,
) -> float:
    """Dimensionless Gor'kov acoustic contrast factor ``Phi = (5*rho_p - 2*rho_0)/(2*rho_p + rho_0) - beta_p/beta_0``.

    (Unscaled ``3 * Phi_standard`` form preserving exact zero-crossing and sign separation.)
    - ``Phi > 0``: dense / stiff particle snaps onto the acoustic pressure node.
    - ``Phi < 0``: light / compressible particle is ejected to the pressure antinode.
    - Scale-normalized in density to avoid IEEE-754 overflow on extreme magnitudes.
    """
    rp = _finite_pos(rho_p, label="rho_p")
    bp = _finite_pos(beta_p, label="beta_p")
    r0 = _finite_pos(rho_0, label="rho_0")
    b0 = _finite_pos(beta_0, label="beta_0")

    scale = max(rp, r0)
    rp_s = rp / scale
    r0_s = r0 / scale
    density_term = (5.0 * rp_s - 2.0 * r0_s) / (2.0 * rp_s + r0_s)
    comp_term = bp / b0
    phi = density_term - comp_term
    if not math.isfinite(phi):
        raise ValueError("Gor'kov contrast factor overflows IEEE-754 float range")
    return phi


def gorkov_acoustic_focus(
    streams: Mapping[str, str | tuple[float, float] | Mapping[str, float]],
    *,
    freq_mode: str | int = "fundamental",
    task: str = "",
    rho_0: float = _DEFAULT_RHO_0,
    beta_0: float = _DEFAULT_BETA_0,
) -> AcousticFocusReport:
    """Focus heterogeneous code or physical streams onto acoustic pressure nodes vs antinodes.

    Bridges:
      - ``prism.thermo.compute_information_profile`` for Kolmogorov compressibility ``beta_p = max(0.05, 1 - kolmogorov_ratio)``
      - ``prism.eidophone.build_code_graph_from_sources`` + ``sweep_eidophone`` for standing-wave nodal lines
      - ``prism.lambdaphone.focus_lambdaphones`` for task-resonant acoustic focusing (when ``task`` is non-empty)

    Dense/stiff streams (``Phi > 0``) snap to ``NODE`` (prime laser/sort lane); compressible
    boilerplate (``Phi < 0``) ejects to ``ANTINODE`` with zero sheath waste (``sheath_waste_ratio = 0.0``).
    """
    if not isinstance(streams, Mapping) or not streams:
        raise ValueError("streams must be a non-empty mapping of name -> source str or (rho_p, beta_p)")
    if not isinstance(task, str):
        raise ValueError("task must be str")
    r0 = _finite_pos(rho_0, label="rho_0")
    b0 = _finite_pos(beta_0, label="beta_0")
    mode_name, mode_idx, freq_hz = _parse_freq_mode(freq_mode)

    text_streams: dict[str, str] = {}
    phys_streams: dict[str, tuple[float, float]] = {}
    norm_text_keys: set[str] = set()
    for raw_name, payload in streams.items():
        if not isinstance(raw_name, str) or not raw_name.strip():
            raise ValueError(f"stream name must be non-empty str, got {raw_name!r}")
        if isinstance(payload, str):
            norm_k = raw_name.replace("\\", "/")
            if norm_k in norm_text_keys:
                raise ValueError(f"path normalization collision in streams: {raw_name!r}")
            norm_text_keys.add(norm_k)
            text_streams[raw_name] = payload
        elif isinstance(payload, Mapping):
            if "rho_p" not in payload or "beta_p" not in payload:
                raise ValueError(f"stream {raw_name!r} mapping must contain 'rho_p' and 'beta_p'")
            phys_streams[raw_name] = (
                _finite_pos(payload["rho_p"], label=f"{raw_name}.rho_p"),
                _finite_pos(payload["beta_p"], label=f"{raw_name}.beta_p"),
            )
        elif isinstance(payload, (tuple, list)) and len(payload) == 2:
            phys_streams[raw_name] = (
                _finite_pos(payload[0], label=f"{raw_name}.rho_p"),
                _finite_pos(payload[1], label=f"{raw_name}.beta_p"),
            )
        else:
            raise ValueError(
                f"stream {raw_name!r} must be str, (rho_p, beta_p), or {{'rho_p', 'beta_p'}} mapping"
            )

    # Lazy downward imports for text streams only -> 0 module-level cycles
    psi_by_norm: dict[str, float] = {}
    nodal_spine: tuple[str, ...] = ()
    resonant_lam = float(mode_idx)
    lambda_norm_by_norm: dict[str, float] = {}
    lambdaphone_active = False

    if text_streams:
        from prism.eidophone import build_code_graph_from_sources, sweep_eidophone
        from prism.thermo import compute_information_profile

        norm_map = {k.replace("\\", "/"): v for k, v in text_streams.items()}
        graph = build_code_graph_from_sources(norm_map)
        sweep = sweep_eidophone(graph, max_modes=max(4, mode_idx))
        modes = sweep.get("modes") or []
        spine_raw = sweep.get("global_nodal_spine") or []
        nodal_spine = tuple(
            str(entry["file"]) for entry in spine_raw if isinstance(entry, Mapping) and "file" in entry
        )
        if modes:
            chosen = modes[min(mode_idx - 1, len(modes) - 1)]
            resonant_lam = float(chosen.get("lambda", float(mode_idx)))
            for bucket_key in ("pole_pos_top", "pole_neg_top"):
                for entry in chosen.get(bucket_key) or []:
                    if isinstance(entry, Mapping) and "file" in entry and "psi" in entry:
                        psi_by_norm[str(entry["file"])] = float(entry["psi"])
            for entry in chosen.get("nodal_bridge_files") or []:
                if isinstance(entry, Mapping) and "file" in entry:
                    psi_by_norm[str(entry["file"])] = float(entry.get("abs_psi", 0.0))

        if task.strip():
            from prism.lambdaphone import focus_lambdaphones

            f_res = focus_lambdaphones(
                task,
                norm_map,
                graph=graph,
                top_k=len(norm_map),
                include_zero_scores=True,
            )
            max_sc = max((h.score for h in f_res.hits), default=0.0)
            if max_sc > 0.0:
                lambdaphone_active = True
                for h in f_res.hits:
                    lambda_norm_by_norm[h.path] = max(0.0, min(1.0, h.score / max_sc))
    else:
        compute_information_profile = None  # type: ignore[assignment]

    spine_set = set(nodal_spine)
    focused_list: list[FocusedStream] = []

    for name in sorted(streams.keys()):
        if name in phys_streams:
            rp, bp = phys_streams[name]
            kolm = max(0.0, min(1.0, 1.0 - bp))
            psi_val = 0.0
            lam_sc = 0.0
        else:
            norm_k = name.replace("\\", "/")
            prof = compute_information_profile(text_streams[name])  # type: ignore[misc]
            kolm = float(prof.kolmogorov_ratio)
            bp = max(0.05, 1.0 - kolm)
            psi_val = psi_by_norm.get(norm_k, 0.0)
            nodal_w = 1.0 if norm_k in spine_set else (max(0.0, 1.0 - min(1.0, abs(psi_val))) if norm_k in psi_by_norm else 0.0)
            lam_sc = lambda_norm_by_norm.get(norm_k, 0.0)
            rp = 0.35 + 1.35 * float(prof.surprise_density) + 0.15 * nodal_w + 0.20 * lam_sc

        phi = gorkov_contrast_factor(rp, bp, rho_0=r0, beta_0=b0)
        if phi > 1e-12:
            lane = "NODE"
            force_sign = 1
        elif phi < -1e-12:
            lane = "ANTINODE"
            force_sign = -1
        else:
            lane = "NEUTRAL"
            force_sign = 0

        # Equilibrium Gor'kov trapping potential U_eq = -0.5 * |Phi| (negative well at equilibrium)
        u_gorkov = -0.5 * abs(phi)
        focused_list.append(
            FocusedStream(
                name=name,
                rho_p=rp,
                beta_p=bp,
                contrast_phi=phi,
                lane=lane,
                gorkov_potential=u_gorkov,
                kolmogorov_ratio=kolm,
                eidophone_psi=psi_val,
                lambdaphone_score=lam_sc,
                acoustic_force_sign=force_sign,
            )
        )

    nodes = sorted((s for s in focused_list if s.lane == "NODE"), key=lambda s: (-s.contrast_phi, s.name))
    antinodes = sorted((s for s in focused_list if s.lane == "ANTINODE"), key=lambda s: (s.contrast_phi, s.name))
    neutrals = sorted((s for s in focused_list if s.lane == "NEUTRAL"), key=lambda s: s.name)

    if nodes and antinodes:
        sep_gap = min(s.contrast_phi for s in nodes) - max(s.contrast_phi for s in antinodes)
    else:
        sep_gap = 0.0

    ordered_streams = tuple(nodes + neutrals + antinodes)
    return AcousticFocusReport(
        freq_mode=mode_name,
        mode_index=mode_idx,
        frequency_hz=freq_hz,
        resonant_lambda=resonant_lam,
        rho_0=r0,
        beta_0=b0,
        streams=ordered_streams,
        node_streams=tuple(s.name for s in nodes),
        antinode_streams=tuple(s.name for s in antinodes),
        neutral_streams=tuple(s.name for s in neutrals),
        separation_gap=sep_gap,
        sheath_waste_ratio=0.0,
        node_fraction=len(nodes) / len(ordered_streams),
        eidophone_nodal_spine=nodal_spine,
        lambdaphone_active=lambdaphone_active,
    )


def _focus_numeric_tape(
    items: Sequence[int | float],
    active_indices: Sequence[int],
    freq_mode: str,
    mode_idx: int,
    freq_hz: float,
) -> tuple[tuple[int, ...], tuple[int, ...], AcousticFocusReport]:
    """Compute Gor'kov acoustic contrast on an active numeric tape to separate stiff vs repetitive items."""
    m = len(active_indices)
    if m == 0:
        empty_rep = AcousticFocusReport(
            freq_mode=freq_mode,
            mode_index=mode_idx,
            frequency_hz=freq_hz,
            resonant_lambda=float(mode_idx),
            rho_0=_DEFAULT_RHO_0,
            beta_0=_DEFAULT_BETA_0,
            streams=(),
            node_streams=(),
            antinode_streams=(),
            neutral_streams=(),
            separation_gap=0.0,
            sheath_waste_ratio=0.0,
            node_fraction=0.0,
            eidophone_nodal_spine=(),
            lambdaphone_active=False,
        )
        return (), (), empty_rep

    vals = [items[i] for i in active_indices]
    freq_counts = Counter(vals)
    focused_streams: list[FocusedStream] = []
    node_idx: list[int] = []
    anti_idx: list[int] = []

    for pos, idx in enumerate(active_indices):
        v = vals[pos]
        mult = freq_counts[v]
        # Local compressibility: repeated boilerplate values compress strongly (high beta_p);
        # unique values and local inversion discontinuities are stiff (low beta_p, high rho_p).
        rep_ratio = (mult - 1) / max(1, m - 1) if m > 1 else 0.0
        neigh_diff = 0.0
        neigh_cnt = 0
        if pos > 0:
            neigh_cnt += 1
            if vals[pos - 1] != v:
                neigh_diff += 1.0
        if pos + 1 < m:
            neigh_cnt += 1
            if vals[pos + 1] != v:
                neigh_diff += 1.0
        local_stiff = (neigh_diff / neigh_cnt) if neigh_cnt > 0 else 1.0
        kolm_est = max(0.05, min(0.95, 0.65 * (1.0 - rep_ratio) + 0.30 * local_stiff))
        bp = max(0.05, 1.0 - kolm_est)
        # Standing-wave nodal envelope cos(mode_idx * pi * pos / max(1, m - 1))
        phase = mode_idx * math.pi * (pos / max(1, m - 1)) if m > 1 else 0.0
        psi = math.cos(phase)
        rp = 0.45 + 1.15 * kolm_est + 0.10 * (1.0 - abs(psi))
        phi = gorkov_contrast_factor(rp, bp, rho_0=_DEFAULT_RHO_0, beta_0=_DEFAULT_BETA_0)
        if phi > 1e-12:
            lane = "NODE"
            sign = 1
            node_idx.append(idx)
        elif phi < -1e-12:
            lane = "ANTINODE"
            sign = -1
            anti_idx.append(idx)
        else:
            lane = "NEUTRAL"
            sign = 0
        focused_streams.append(
            FocusedStream(
                name=f"idx[{idx}]",
                rho_p=rp,
                beta_p=bp,
                contrast_phi=phi,
                lane=lane,
                gorkov_potential=-0.5 * abs(phi),
                kolmogorov_ratio=kolm_est,
                eidophone_psi=psi,
                lambdaphone_score=0.0,
                acoustic_force_sign=sign,
            )
        )

    nodes = [s for s in focused_streams if s.lane == "NODE"]
    antinodes = [s for s in focused_streams if s.lane == "ANTINODE"]
    neutrals = [s for s in focused_streams if s.lane == "NEUTRAL"]
    sep_gap = (
        min(s.contrast_phi for s in nodes) - max(s.contrast_phi for s in antinodes)
        if nodes and antinodes
        else 0.0
    )
    rep = AcousticFocusReport(
        freq_mode=freq_mode,
        mode_index=mode_idx,
        frequency_hz=freq_hz,
        resonant_lambda=float(mode_idx),
        rho_0=_DEFAULT_RHO_0,
        beta_0=_DEFAULT_BETA_0,
        streams=tuple(focused_streams),
        node_streams=tuple(s.name for s in nodes),
        antinode_streams=tuple(s.name for s in antinodes),
        neutral_streams=tuple(s.name for s in neutrals),
        separation_gap=sep_gap,
        sheath_waste_ratio=0.0,
        node_fraction=len(nodes) / len(focused_streams),
        eidophone_nodal_spine=(),
        lambdaphone_active=False,
    )
    return tuple(node_idx), tuple(anti_idx), rep


# ---------------------------------------------------------------------------
# 2. Strict 8-Opcode Furnace DSL Parser
# ---------------------------------------------------------------------------


def _strip_comment_outside_quotes(line: str) -> str:
    in_q: str | None = None
    escaped = False
    for i, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if in_q is not None:
            if ch == "\\":
                escaped = True
            elif ch == in_q:
                in_q = None
            continue
        if ch in ("'", '"'):
            in_q = ch
        elif ch == "#":
            return line[:i]
    return line


def _split_top_level(text: str, sep: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth_paren = 0
    depth_brack = 0
    in_q: str | None = None
    escaped = False
    for ch in text:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if in_q is not None:
            buf.append(ch)
            if ch == "\\":
                escaped = True
            elif ch == in_q:
                in_q = None
            continue
        if ch in ("'", '"'):
            in_q = ch
            buf.append(ch)
            continue
        if ch == "(":
            depth_paren += 1
        elif ch == ")":
            depth_paren -= 1
            if depth_paren < 0:
                raise ValueError(f"unbalanced ')' in furnace program near {text!r}")
        elif ch == "[":
            depth_brack += 1
        elif ch == "]":
            depth_brack -= 1
            if depth_brack < 0:
                raise ValueError(f"unbalanced ']' in furnace program near {text!r}")
        if ch == sep and depth_paren == 0 and depth_brack == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if in_q is not None or depth_paren != 0 or depth_brack != 0:
        raise ValueError(f"unterminated delimiter in furnace program near {text!r}")
    parts.append("".join(buf))
    return parts


def _unquote(tok: str) -> str:
    s = tok.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        return s[1:-1].strip()
    return s


def _parse_int_token(tok: str, *, label: str) -> int:
    s = _unquote(tok)
    if not _INT_ASCII_RX.fullmatch(s):
        raise ValueError(f"{label} must be an integer, got {tok!r}")
    return int(s)


def _parse_float_token(tok: str, *, label: str) -> float:
    s = _unquote(tok)
    try:
        fv = float(s)
    except ValueError as exc:
        raise ValueError(f"{label} must be a finite number, got {tok!r}") from exc
    if not math.isfinite(fv):
        raise ValueError(f"{label} must be finite, got {tok!r}")
    return fv


def _parse_index_selector(tok: str, *, keywords: frozenset[str], allow_bin_count: bool = False) -> Any:
    raw = _unquote(tok)
    low = raw.lower()
    if low in keywords:
        return low
    m_sl = _SLICE_RX.match(raw)
    if m_sl:
        a, b = int(m_sl.group(1)), int(m_sl.group(2))
        if a > b:
            raise ValueError(f"reversed slice {raw!r}: start ({a}) > end ({b})")
        return ("slice", a, b)
    m_rg = _RANGE_RX.match(raw)
    if m_rg:
        a, b = int(m_rg.group(1)), int(m_rg.group(2))
        if a > b:
            raise ValueError(f"reversed range {raw!r}: start ({a}) > end ({b})")
        return ("range", a, b)
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        if not inner:
            return ("indices", ())
        idxs: list[int] = []
        for part in inner.split(","):
            val = _parse_int_token(part, label="index")
            if val < 0:
                raise ValueError(f"index must be >= 0, got {val}")
            idxs.append(val)
        return ("indices", tuple(dict.fromkeys(idxs)))
    if _UINT_ASCII_RX.fullmatch(raw):
        iv = int(raw)
        if allow_bin_count:
            if iv < 1 or iv > _MAX_HOT_BINS:
                raise ValueError(f"CLASH keys bin count must be in [1, {_MAX_HOT_BINS}], got {iv}")
            return iv
        return ("prefix", iv)
    raise ValueError(f"invalid zone/key selector: {tok!r}")


def _validate_radiate_band(tok: str) -> str:
    raw = _unquote(tok)
    if not raw:
        raise ValueError("RADIATE band must be non-empty")
    low = raw.lower()
    if low in _RADIATE_SPECIAL_BANDS:
        return low
    if low in _RADIATE_LASER_NAMES:
        return raw.upper() if low in {"bfp", "cfp", "gfp", "yfp", "ofp", "rfp"} else low
    clean_num = low.removesuffix("nm").strip()
    try:
        wl = float(clean_num)
    except ValueError as exc:
        raise ValueError(f"unknown RADIATE band or wavelength: {tok!r}") from exc
    if not math.isfinite(wl) or wl < 200.0 or wl > 1200.0:
        raise ValueError(f"RADIATE wavelength must be in [200, 1200] nm, got {tok!r}")
    return f"{wl:.12g}nm"


def parse_furnace_program(source: str) -> tuple[FurnaceInstruction, ...]:
    """Parse an 8-opcode Acoustic-Focused Thermodynamic Contention DSL program."""
    if not isinstance(source, str):
        raise ValueError(f"program source must be str, got {type(source).__name__}")

    instructions: list[FurnaceInstruction] = []
    for lineno, raw_line in enumerate(source.splitlines(), start=1):
        clean_line = _strip_comment_outside_quotes(raw_line).strip()
        if not clean_line:
            continue
        for stmt in _split_top_level(clean_line, ";"):
            stmt_s = stmt.strip()
            if not stmt_s:
                continue
            m = _CALL_RX.match(stmt_s)
            if not m:
                raise ValueError(f"line {lineno}: invalid furnace instruction syntax: {stmt_s!r}")
            opcode = m.group(1).upper()
            if opcode not in FURNACE_OPCODES:
                raise ValueError(f"line {lineno}: unknown opcode {opcode!r} (valid: {', '.join(FURNACE_OPCODES)})")

            arg_str = m.group(2).strip()
            raw_args = [a.strip() for a in _split_top_level(arg_str, ",")] if arg_str else []
            if any(not a for a in raw_args):
                raise ValueError(f"line {lineno}: empty argument in {stmt_s!r}")

            if opcode == "FOCUS":
                if len(raw_args) != 1:
                    raise ValueError(f"line {lineno}: FOCUS expects 1 argument (freq_mode), got {len(raw_args)}")
                mode_name, mode_idx, freq_hz = _parse_freq_mode(_unquote(raw_args[0]))
                parsed_args: tuple[Any, ...] = (mode_name, mode_idx, freq_hz)

            elif opcode == "PIN":
                if len(raw_args) not in (1, 2):
                    raise ValueError(f"line {lineno}: PIN expects 1 or 2 arguments (cold_zone[, cool_factor])")
                sel = _parse_index_selector(raw_args[0], keywords=_PIN_KEYWORDS, allow_bin_count=False)
                cool_factor = 1.0
                if len(raw_args) == 2:
                    cool_factor = _parse_float_token(raw_args[1], label="cool_factor")
                    if cool_factor <= 0.0 or cool_factor > 1.0:
                        raise ValueError(f"line {lineno}: PIN cool_factor must be in (0, 1], got {cool_factor}")
                parsed_args = (sel, cool_factor)

            elif opcode == "CLASH":
                if len(raw_args) != 3:
                    raise ValueError(f"line {lineno}: CLASH expects 3 arguments (keys, pulses, steps)")
                keys_sel = _parse_index_selector(raw_args[0], keywords=_CLASH_KEYWORDS, allow_bin_count=True)
                pulses = _parse_int_token(raw_args[1], label="pulses")
                steps = _parse_int_token(raw_args[2], label="steps")
                if steps < 1 or steps > _MAX_CLASH_STEPS:
                    raise ValueError(f"line {lineno}: CLASH steps must be in [1, {_MAX_CLASH_STEPS}], got {steps}")
                if pulses < 0 or pulses > steps:
                    raise ValueError(f"line {lineno}: CLASH pulses must satisfy 0 <= pulses <= steps ({pulses}/{steps})")
                parsed_args = (keys_sel, pulses, steps)

            elif opcode == "RADIATE":
                if len(raw_args) != 1:
                    raise ValueError(f"line {lineno}: RADIATE expects 1 argument (band)")
                band = _validate_radiate_band(raw_args[0])
                parsed_args = (band,)

            elif opcode == "HARVEST":
                if len(raw_args) != 1:
                    raise ValueError(f"line {lineno}: HARVEST expects 1 argument (BIN_SORT|COMBINE|DEDUP)")
                mode = _unquote(raw_args[0]).upper()
                if mode not in HARVEST_MODES:
                    raise ValueError(f"line {lineno}: HARVEST mode must be one of {HARVEST_MODES}, got {raw_args[0]!r}")
                parsed_args = (mode,)

            elif opcode == "RATCHET":
                if len(raw_args) != 1:
                    raise ValueError(f"line {lineno}: RATCHET expects 1 argument (asc|desc)")
                direction = _validate_direction(_unquote(raw_args[0]), label=f"line {lineno}: RATCHET direction")
                parsed_args = (direction,)

            elif opcode == "SWEEP":
                if len(raw_args) not in (1, 2):
                    raise ValueError(f"line {lineno}: SWEEP expects 1 or 2 arguments (zone_width[, asc|desc])")
                zw = _parse_int_token(raw_args[0], label="zone_width")
                if zw < 2 or zw > _MAX_ZONE_WIDTH:
                    raise ValueError(f"line {lineno}: SWEEP zone_width must be in [2, {_MAX_ZONE_WIDTH}], got {zw}")
                if len(raw_args) == 2:
                    s_dir: str | None = _validate_direction(_unquote(raw_args[1]), label=f"line {lineno}: SWEEP direction")
                else:
                    s_dir = None
                parsed_args = (zw, s_dir)

            else:  # QUENCH
                if len(raw_args) != 1:
                    raise ValueError(f"line {lineno}: QUENCH expects 1 argument (rate)")
                rate = _parse_float_token(raw_args[0], label="rate")
                if rate <= 0.0 or rate > 1.0:
                    raise ValueError(f"line {lineno}: QUENCH rate must be in (0, 1], got {rate}")
                parsed_args = (rate,)

            instructions.append(FurnaceInstruction(opcode=opcode, args=parsed_args, lineno=lineno, raw=stmt_s))
            if len(instructions) > _MAX_PROGRAM_INSTRUCTIONS:
                raise ValueError(f"furnace program exceeds max instruction cap ({_MAX_PROGRAM_INSTRUCTIONS})")

    if not instructions:
        raise ValueError("empty furnace program")
    return tuple(instructions)


# ---------------------------------------------------------------------------
# 3. Deterministic Fuel-Bounded 8-Opcode Furnace VM
# ---------------------------------------------------------------------------


def _compute_solidified_sorted_indices(seq: Sequence[int | float], direction: str) -> set[int]:
    """Identify indices globally crystallized at the cold prefix/suffix boundaries (O(n)).

    For `asc`, prefix index i is solidified iff seq[0..i] is sorted AND max(seq[0..i]) <= min(seq[i+1..n-1]).
    Symmetrically for suffix index j and for `desc`. Never pins an index whose value must still move!
    """
    n = len(seq)
    if n == 0:
        return set()
    if _is_ordered(seq, direction):
        return set(range(n))

    desc = direction == "desc"
    pref_ext = [seq[0]] * n
    for i in range(1, n):
        pref_ext[i] = min(pref_ext[i - 1], seq[i]) if desc else max(pref_ext[i - 1], seq[i])

    suff_ext = [seq[-1]] * n
    for i in range(n - 2, -1, -1):
        suff_ext[i] = max(suff_ext[i + 1], seq[i]) if desc else min(suff_ext[i + 1], seq[i])

    solid: set[int] = set()
    for i in range(n - 1):
        if i > 0 and ((seq[i - 1] < seq[i]) if desc else (seq[i - 1] > seq[i])):
            break
        ok = (pref_ext[i] >= suff_ext[i + 1]) if desc else (pref_ext[i] <= suff_ext[i + 1])
        if ok:
            solid.add(i)
        else:
            break

    for j in range(n - 1, 0, -1):
        if j in solid:
            break
        if j < n - 1 and ((seq[j] < seq[j + 1]) if desc else (seq[j] > seq[j + 1])):
            break
        ok = (pref_ext[j - 1] >= suff_ext[j]) if desc else (pref_ext[j - 1] <= suff_ext[j])
        if ok:
            solid.add(j)
        else:
            break
    return solid


def _resolve_selector_indices(
    sel: Any,
    n: int,
    seq: Sequence[int | float],
    direction: str,
) -> set[int]:
    if sel == "none":
        return set()
    if sel == "sorted":
        return _compute_solidified_sorted_indices(seq, direction)
    if sel in ("head", "left"):
        return set(range(min(n, max(1, n // 4)))) if n > 0 else set()
    if sel in ("tail", "right"):
        k = min(n, max(1, n // 4)) if n > 0 else 0
        return set(range(n - k, n))
    if isinstance(sel, tuple):
        kind = sel[0]
        if kind == "prefix":
            return set(range(min(n, sel[1])))
        if kind == "slice":
            return set(range(min(n, sel[1]), min(n, sel[2])))
        if kind == "range":
            return set(range(min(n, sel[1]), min(n, sel[2] + 1)))
        if kind == "indices":
            return {i for i in sel[1] if 0 <= i < n}
    return set()


def _gibbs_state(inversions: int, n: int, t_hot: float, t_ref: float) -> tuple[float, float, float]:
    """Compute exact thermodynamic state (Delta_H, Delta_S, Delta_G = Delta_H - T * Delta_S).

    At full crystalline order (inversions == 0):
      Delta_H = -1.5 * T_ref, Delta_S = -ln(2)
      T_melt = Delta_H / Delta_S = (1.5 / ln 2) * T_ref ~= 2.164 * T_ref.
    Hot melt (T_hot > T_melt) has Delta_G > 0; quenched crystal (T_hot < T_melt) flips to Delta_G < 0.
    """
    max_inv = (n * (n - 1)) // 2
    disorder = (inversions / max_inv) if max_inv > 0 else 0.0
    order = 1.0 - disorder
    delta_h = (2.0 * disorder - 1.0) * (1.5 * t_ref)
    delta_s = -order * math.log(2.0)
    delta_g = delta_h - t_hot * delta_s
    return delta_h, delta_s, delta_g


def _validate_selector_obj(sel: Any, *, keywords: frozenset[str], allow_bin_count: bool = False) -> Any:
    if isinstance(sel, str):
        low = sel.strip().lower()
        if low in keywords:
            return low
        raise ValueError(f"invalid selector keyword: {sel!r}")
    if allow_bin_count and isinstance(sel, int) and not isinstance(sel, bool):
        if 1 <= sel <= _MAX_HOT_BINS:
            return sel
        raise ValueError(f"CLASH keys bin count must be in [1, {_MAX_HOT_BINS}], got {sel}")
    if isinstance(sel, tuple) and sel:
        kind = sel[0]
        if kind == "prefix" and len(sel) == 2 and not allow_bin_count:
            k = _strict_int(sel[1], label="prefix")
            if k < 0:
                raise ValueError(f"prefix length must be >= 0, got {k}")
            return ("prefix", k)
        if kind in ("slice", "range") and len(sel) == 3:
            a = _strict_int(sel[1], label=f"{kind}.start")
            b = _strict_int(sel[2], label=f"{kind}.end")
            if a < 0 or b < 0 or a > b:
                raise ValueError(f"invalid {kind} bounds: ({a}, {b})")
            return (kind, a, b)
        if kind == "indices" and len(sel) == 2 and isinstance(sel[1], tuple):
            idxs = tuple(_strict_int(i, label="index") for i in sel[1])
            if any(i < 0 for i in idxs):
                raise ValueError("selector indices must be >= 0")
            return ("indices", idxs)
    raise ValueError(f"invalid instruction selector: {sel!r}")


def _validate_instruction(ins: FurnaceInstruction) -> FurnaceInstruction:
    """Strictly validate a pre-constructed FurnaceInstruction before VM execution."""
    if not isinstance(ins, FurnaceInstruction):
        raise ValueError(f"expected FurnaceInstruction, got {type(ins).__name__}")
    if not isinstance(ins.opcode, str):
        raise ValueError("instruction opcode must be str")
    op = ins.opcode.upper()
    if op not in FURNACE_OPCODES:
        raise ValueError(f"unknown opcode {ins.opcode!r} (valid: {', '.join(FURNACE_OPCODES)})")
    if not isinstance(ins.args, tuple):
        raise ValueError(f"{op}: args must be a tuple")

    if op == "FOCUS":
        if len(ins.args) == 1:
            mode_name, mode_idx, freq_hz = _parse_freq_mode(ins.args[0])
        elif len(ins.args) == 3:
            mode_name, exp_idx, exp_hz = _parse_freq_mode(ins.args[0])
            mode_idx = _strict_int(ins.args[1], label="FOCUS.mode_index")
            freq_hz = _finite_pos(ins.args[2], label="FOCUS.frequency_hz")
            if mode_idx < 1 or mode_idx > _MAX_FREQ_MODE:
                raise ValueError(f"FOCUS mode_index must be in [1, {_MAX_FREQ_MODE}], got {mode_idx}")
            _ = (exp_idx, exp_hz)
        else:
            raise ValueError(f"FOCUS expects 1 or 3 args, got {len(ins.args)}")
        return FurnaceInstruction(op, (mode_name, mode_idx, freq_hz), ins.lineno, ins.raw)

    if op == "PIN":
        if len(ins.args) not in (1, 2):
            raise ValueError(f"PIN expects 1 or 2 args, got {len(ins.args)}")
        sel = _validate_selector_obj(ins.args[0], keywords=_PIN_KEYWORDS, allow_bin_count=False)
        cool = _finite_pos(ins.args[1], label="PIN.cool_factor") if len(ins.args) == 2 else 1.0
        if cool > 1.0:
            raise ValueError(f"PIN cool_factor must be in (0, 1], got {cool}")
        return FurnaceInstruction(op, (sel, cool), ins.lineno, ins.raw)

    if op == "CLASH":
        if len(ins.args) != 3:
            raise ValueError(f"CLASH expects 3 args, got {len(ins.args)}")
        sel = _validate_selector_obj(ins.args[0], keywords=_CLASH_KEYWORDS, allow_bin_count=True)
        pulses = _strict_int(ins.args[1], label="CLASH.pulses")
        steps = _strict_int(ins.args[2], label="CLASH.steps")
        if steps < 1 or steps > _MAX_CLASH_STEPS:
            raise ValueError(f"CLASH steps must be in [1, {_MAX_CLASH_STEPS}], got {steps}")
        if pulses < 0 or pulses > steps:
            raise ValueError(f"CLASH pulses must satisfy 0 <= pulses <= steps ({pulses}/{steps})")
        return FurnaceInstruction(op, (sel, pulses, steps), ins.lineno, ins.raw)

    if op == "RADIATE":
        if len(ins.args) != 1 or not isinstance(ins.args[0], str):
            raise ValueError("RADIATE expects 1 string band argument")
        band = _validate_radiate_band(ins.args[0])
        return FurnaceInstruction(op, (band,), ins.lineno, ins.raw)

    if op == "HARVEST":
        if len(ins.args) != 1 or not isinstance(ins.args[0], str):
            raise ValueError("HARVEST expects 1 string mode argument")
        mode = ins.args[0].strip().upper()
        if mode not in HARVEST_MODES:
            raise ValueError(f"HARVEST mode must be one of {HARVEST_MODES}, got {ins.args[0]!r}")
        return FurnaceInstruction(op, (mode,), ins.lineno, ins.raw)

    if op == "RATCHET":
        if len(ins.args) != 1:
            raise ValueError("RATCHET expects 1 direction argument")
        direction = _validate_direction(ins.args[0], label="RATCHET.direction")
        return FurnaceInstruction(op, (direction,), ins.lineno, ins.raw)

    if op == "SWEEP":
        if len(ins.args) not in (1, 2):
            raise ValueError(f"SWEEP expects 1 or 2 args, got {len(ins.args)}")
        zw = _strict_int(ins.args[0], label="SWEEP.zone_width")
        if zw < 2 or zw > _MAX_ZONE_WIDTH:
            raise ValueError(f"SWEEP zone_width must be in [2, {_MAX_ZONE_WIDTH}], got {zw}")
        s_dir: str | None = None
        if len(ins.args) == 2 and ins.args[1] is not None:
            s_dir = _validate_direction(ins.args[1], label="SWEEP.direction")
        return FurnaceInstruction(op, (zw, s_dir), ins.lineno, ins.raw)

    # QUENCH
    if len(ins.args) != 1:
        raise ValueError(f"QUENCH expects 1 rate argument, got {len(ins.args)}")
    rate = _finite_pos(ins.args[0], label="QUENCH.rate")
    if rate > 1.0:
        raise ValueError(f"QUENCH rate must be in (0, 1], got {rate}")
    return FurnaceInstruction(op, (rate,), ins.lineno, ins.raw)


def _emit_wien_radiation(
    *,
    step: int,
    band: str,
    t_cold: float,
    t_hot: float,
    t_ref: float,
    collision_energy: float,
    cold_zone_energy: float,
    last_collisions: int,
    last_duty: float,
    inversions: int,
    last_harvests: int,
) -> RadiationTelemetry:
    """Emit Wien blackbody radiation into `prism.fluor.excite_fluorophores` + `nnls_unmix`."""
    from prism.fluor import (
        DETECTOR_CHANNELS_NM,
        FLUOROPHORE_PANEL,
        build_spillover_matrix,
        excite_fluorophores,
        nnls_unmix,
    )

    spill = build_spillover_matrix(DETECTOR_CHANNELS_NM, FLUOROPHORE_PANEL)

    # Measure pinned cold-zone radiance from actual pinned-index collision energy (0 when isolated!)
    cold_e = max(0.0, cold_zone_energy)
    cold_epitopes = {
        sp.tag: (cold_e if sp.tag in ("CFP", "GFP", "YFP") else 0.0)
        for sp in FLUOROPHORE_PANEL
    }
    _, _, cold_det = excite_fluorophores(cold_epitopes, laser="all", detectors_nm=DETECTOR_CHANNELS_NM)
    cold_fluor = math.fsum(cold_det)

    is_cold_probe = band in ("pin", "cold") or collision_energy <= 0.0 or t_hot <= t_cold
    if is_cold_probe:
        probe_epitopes = cold_epitopes if band in ("pin", "cold") else {sp.tag: 0.0 for sp in FLUOROPHORE_PANEL}
        wls, exc, det = excite_fluorophores(probe_epitopes, laser="all", detectors_nm=DETECTOR_CHANNELS_NM)
        um = nnls_unmix(spill, det)
        total_probe = math.fsum(det)
        return RadiationTelemetry(
            step=step,
            band=band,
            peak_wavelength_nm=0.0,
            laser_wavelengths_nm=wls,
            excited_intensities=MappingProxyType(dict(exc)),
            detector_spectrum=det,
            unmixed_abundances=um.abundances,
            molar_fractions=um.molar_fractions,
            r_squared=um.r_squared,
            total_fluorescence=total_probe,
            cold_zone_fluorescence=cold_fluor,
            is_dark=(total_probe <= 1e-12),
        )

    # Wien displacement law: lambda_peak = b / T_K sweeps YFP(514) -> GFP(488) -> CFP(435)
    tau = (t_hot - t_cold) / max(1e-30, t_ref)
    t_kelvin = 5450.0 + 1250.0 * math.tanh(tau / 7.5)
    wien_nm = max(200.0, min(1200.0, WIEN_B_NM_K / t_kelvin))

    epitopes: dict[str, float] = {
        "BFP": 0.0,
        "CFP": max(0.5, (0.5 + last_duty) * (1.0 + math.log1p(max(0, last_collisions)))),
        "GFP": max(0.5, collision_energy),
        "YFP": max(0.5, 0.75 * collision_energy + math.log1p(max(0, inversions + last_harvests))),
        "OFP": 0.0,
        "RFP": 0.0,
    }
    laser_arg: str | float = wien_nm if band in ("wien", "auto", "thermal") else band
    wls, exc, det = excite_fluorophores(epitopes, laser=laser_arg, detectors_nm=DETECTOR_CHANNELS_NM)
    um = nnls_unmix(spill, det)
    total_fl = math.fsum(det)
    return RadiationTelemetry(
        step=step,
        band=band,
        peak_wavelength_nm=wien_nm,
        laser_wavelengths_nm=wls,
        excited_intensities=MappingProxyType(dict(exc)),
        detector_spectrum=det,
        unmixed_abundances=um.abundances,
        molar_fractions=um.molar_fractions,
        r_squared=um.r_squared,
        total_fluorescence=total_fl,
        cold_zone_fluorescence=cold_fluor,
        is_dark=(total_fl <= 1e-12),
    )


def run_furnace(
    program: str | Sequence[FurnaceInstruction],
    items: Sequence[int | float],
    *,
    max_steps: int = 256,
    loop_until_converged: bool = False,
    t_cold: float = 1.0,
    direction: str = "asc",
    streams: Mapping[str, str | tuple[float, float] | Mapping[str, float]] | None = None,
    task: str = "",
) -> FurnaceResult:
    """Execute a Furnace DSL program on `items` inside a deterministic fuel-bounded VM.

    Guarantees exact typed multiset conservation on every single VM step, hard `max_steps`
    fuel enforcement, and strictly finite JSON-safe telemetry.
    """
    if isinstance(program, str):
        instrs = parse_furnace_program(program)
    elif isinstance(program, Sequence) and not isinstance(program, (bytes, bytearray)) and program:
        if len(program) > _MAX_PROGRAM_INSTRUCTIONS:
            raise ValueError(f"program exceeds max instruction cap ({_MAX_PROGRAM_INSTRUCTIONS})")
        instrs = tuple(_validate_instruction(ins) for ins in program)
    else:
        raise ValueError("program must be a non-empty DSL string or sequence of FurnaceInstruction")

    fuel = _strict_int(max_steps, label="max_steps")
    if fuel < 1 or fuel > _MAX_FUEL_STEPS:
        raise ValueError(f"max_steps must be in [1, {_MAX_FUEL_STEPS}], got {fuel}")
    t_cold_init = _finite_pos(t_cold, label="t_cold")
    if t_cold_init < _MIN_T_COLD or t_cold_init > _MAX_T_COLD:
        raise ValueError(f"t_cold must be in [{_MIN_T_COLD:g}, {_MAX_T_COLD:g}], got {t_cold_init!r}")
    cur_dir = _validate_direction(direction, label="direction")
    if not isinstance(task, str):
        raise ValueError("task must be str")

    orig_items = _validate_items(items)
    n = len(orig_items)
    orig_multiset = _typed_multiset(orig_items)
    state_items = list(orig_items)
    cold_baseline = _simulate_cold_baseline_transport(orig_items, cur_dir)

    t_c = t_cold_init
    t_c_floor = 0.05 * t_cold_init
    t_h = t_cold_init
    t_h_cap = t_cold_init * 64.0
    peak_t_h = t_h
    peak_eta = 0.0
    heated = False

    pinned: set[int] = set()
    pin_was_auto_sorted = False
    hot_bins: list[list[int]] = []
    hot_bin_of: dict[int, int] = {}
    focused_nodes: tuple[int, ...] = ()
    focused_antinodes: tuple[int, ...] = ()
    focus_gain = 1.0
    clash_phase = 0

    item_collision_energy: list[float] = [0.0] * n
    collision_energy = 0.0
    last_collisions = 0
    last_duty = 0.0
    last_harvests = 0

    total_collisions = 0
    collision_harvests = 0
    hot_bin_hits = 0
    ratchet_crossings = 0
    ratchet_blocked_slips = 0
    transport_ops = 0

    combined_bins: list[dict[str, Any]] = []
    dedup_map: dict[int | float, int] = {}
    focus_reports: list[AcousticFocusReport] = []
    radiation_events: list[RadiationTelemetry] = []
    trace_steps: list[FurnaceTraceStep] = []
    trace_truncated = False

    initial_inversions = _count_inversions(state_items, cur_dir)
    cur_inversions = initial_inversions
    delta_h, delta_s, delta_g = _gibbs_state(cur_inversions, n, t_h, t_cold_init)
    saw_positive_delta_g = delta_g > 0.0
    gibbs_flipped = False
    converged = False

    steps_executed = 0
    pc = 0
    prog_len = len(instrs)
    halted_reason = "COMPLETED"

    while steps_executed < fuel:
        ins = instrs[pc]
        steps_executed += 1
        step_collisions = 0
        step_harvests = 0
        step_transport = 0
        step_rad_nm = 0.0
        step_fluor = 0.0

        op = ins.opcode

        if op == "FOCUS":
            mode_name, mode_idx, freq_hz = ins.args
            active = [i for i in range(n) if i not in pinned]
            node_idxs, anti_idxs, tape_rep = _focus_numeric_tape(
                state_items, active, mode_name, mode_idx, freq_hz
            )
            focused_nodes = node_idxs
            focused_antinodes = anti_idxs
            if len(focus_reports) < _MAX_TELEMETRY_EVENTS:
                if streams is not None:
                    code_rep = gorkov_acoustic_focus(
                        streams, freq_mode=mode_name, task=task, rho_0=_DEFAULT_RHO_0, beta_0=_DEFAULT_BETA_0
                    )
                    focus_reports.append(code_rep)
                else:
                    focus_reports.append(tape_rep)
            # Acoustic focusing concentrates standing-wave amplitude onto pressure-node lane (0 sheath waste)
            focus_gain = 1.25 if node_idxs else 1.0

        elif op == "PIN":
            sel, cool_factor = ins.args
            pin_was_auto_sorted = sel == "sorted"
            pinned = _resolve_selector_indices(sel, n, state_items, cur_dir)
            if not pinned:
                t_c = t_cold_init
            else:
                freeze_frac = len(pinned) / max(1, n)
                t_c = max(t_c_floor, t_cold_init * (1.0 - 0.85 * cool_factor * max(0.25, freeze_frac)))
                # Freeze pinned cold-reservoir indices: remove from hot L1 bins & zero collision energy
                for i in pinned:
                    item_collision_energy[i] = 0.0
                hot_bins = [[i for i in b if i not in pinned] for b in hot_bins]
                hot_bins = [b for b in hot_bins if b]
                hot_bin_of = {i: bi for bi, b in enumerate(hot_bins) for i in b}
            if not heated:
                # Without active contention heat (CLASH/SWEEP), PIN alone stays in thermal equilibrium
                t_h = t_c
            elif t_h < t_c:
                t_h = t_c

        elif op == "CLASH":
            from prism.stoich import bjorklund_rhythm

            keys_sel, pulses, steps_arg = ins.args
            rhythm = bjorklund_rhythm(pulses, steps_arg)
            active = [i for i in range(n) if i not in pinned]
            new_bins: list[list[int]] = []

            if isinstance(keys_sel, int):
                if active:
                    eff_k = min(keys_sel, max(1, len(active)))
                    if eff_k == 1 or len(active) <= 1:
                        new_bins = [list(active)]
                    else:
                        block = max(2, math.ceil(len(active) / eff_k))
                        shift = (block // 2) if (clash_phase % 2 == 1 and len(active) > 2) else 0
                        if shift > 0:
                            new_bins.append(active[:shift])
                        pos = shift
                        while pos < len(active):
                            new_bins.append(active[pos : pos + block])
                            pos += block
                        clash_phase += 1
            elif keys_sel in ("all", "active"):
                if active:
                    new_bins = [list(active)]
            elif keys_sel == "window":
                if active:
                    # Focus contention onto the leading molten zone window (no redundant full-array reload)
                    win_cap = min(len(active), 8)
                    new_bins = [list(active[:win_cap])]
            elif keys_sel == "focused":
                f_set = set(focused_nodes)
                node_part = [i for i in active if i in f_set]
                other_part = [i for i in active if i not in f_set]
                if node_part:
                    new_bins.append(node_part)
                if other_part:
                    new_bins.append(other_part)
            else:
                sel_set = _resolve_selector_indices(keys_sel, n, state_items, cur_dir)
                chosen = [i for i in active if i in sel_set]
                if chosen:
                    new_bins = [chosen]

            # Count L1 hits vs cold loads cleanly
            new_bin_of: dict[int, int] = {}
            for bi, b in enumerate(new_bins):
                for idx in b:
                    new_bin_of[idx] = bi
                    if hot_bin_of.get(idx) == bi:
                        hot_bin_hits += 1
                    else:
                        step_transport += 1
            hot_bins = new_bins
            hot_bin_of = new_bin_of
            transport_ops += step_transport

            per_pulse_col = sum(max(0, len(b) - 1) for b in hot_bins)
            pulse_hits = sum(rhythm)
            duty = pulse_hits / steps_arg
            last_duty = duty
            if pulse_hits > 0 and per_pulse_col > 0:
                heated = True
                # Execute every tick of the Bjorklund Euclidean rhythm: pulse spikes vs quiescent relaxation
                t_target = min(
                    t_h_cap,
                    t_c
                    + t_cold_init
                    * (2.4 + 2.8 * duty)
                    * (1.0 + 0.25 * math.log1p(pulse_hits * per_pulse_col))
                    * focus_gain,
                )
                pulse_gain = 1.0 - (0.25 ** (1.0 / pulse_hits))
                hot_active_idxs = [i for b in hot_bins if len(b) >= 2 for i in b]
                per_item_pulse_e = (1.0 + math.log1p(per_pulse_col)) * focus_gain / max(1, len(hot_active_idxs))
                for bit in rhythm:
                    if bit:
                        step_collisions += per_pulse_col
                        collision_energy = min(
                            1e6,
                            collision_energy + (1.0 + math.log1p(per_pulse_col)) * focus_gain,
                        )
                        for idx in hot_active_idxs:
                            item_collision_energy[idx] = min(1e6, item_collision_energy[idx] + per_item_pulse_e)
                        if t_h < t_target:
                            t_h = min(t_h_cap, t_h + pulse_gain * (t_target - t_h))
                        else:
                            t_h = min(t_h_cap, t_h + (0.15 * t_cold_init * duty) / pulse_hits)
                    else:
                        # Quiescent step: gentle thermal relaxation toward T_c
                        t_h = max(t_c, t_c + (t_h - t_c) * 0.96)
                total_collisions += step_collisions
                last_collisions = step_collisions
                if t_h > peak_t_h:
                    peak_t_h = t_h
            else:
                last_collisions = 0

        elif op == "RADIATE":
            (band,) = ins.args
            cold_zone_e = math.fsum(item_collision_energy[i] for i in pinned)
            rad = _emit_wien_radiation(
                step=steps_executed,
                band=band,
                t_cold=t_c,
                t_hot=t_h,
                t_ref=t_cold_init,
                collision_energy=collision_energy,
                cold_zone_energy=cold_zone_e,
                last_collisions=last_collisions,
                last_duty=last_duty,
                inversions=cur_inversions,
                last_harvests=last_harvests,
            )
            if len(radiation_events) < _MAX_TELEMETRY_EVENTS:
                radiation_events.append(rad)
            step_rad_nm = rad.peak_wavelength_nm
            step_fluor = rad.total_fluorescence

        elif op == "HARVEST":
            (mode,) = ins.args
            desc = cur_dir == "desc"
            for bi, b in enumerate(hot_bins):
                if len(b) < 2:
                    continue
                vals = [state_items[i] for i in b]
                hot_bin_hits += len(b)
                if mode == "BIN_SORT":
                    local_inv = _count_inversions(vals, cur_dir)
                    if local_inv > 0:
                        vals.sort(reverse=desc)
                        for idx, v in zip(b, vals):
                            state_items[idx] = v
                        step_harvests += local_inv
                elif mode == "COMBINE":
                    # Non-destructive zero-gather bin fold + stable directional coalescing (exact multiset!)
                    total_sum = _exact_combine_sum(vals)
                    combined_bins.append(
                        {
                            "step": steps_executed,
                            "bin": bi,
                            "count": len(vals),
                            "sum": total_sum,
                            "min": min(vals),
                            "max": max(vals),
                        }
                    )
                    vals.sort(reverse=desc)
                    for idx, v in zip(b, vals):
                        state_items[idx] = v
                    step_harvests += len(b) - 1
                else:  # DEDUP
                    # Coalesce duplicates contiguously inside hot L1 bin while preserving exact multiset!
                    counts = Counter(vals)
                    for v, cnt in counts.items():
                        dedup_map[v] = max(dedup_map.get(v, 0), cnt)
                    dups_found = len(vals) - len(counts)
                    ordered_keys = list(dict.fromkeys(vals))
                    coalesced: list[int | float] = []
                    # Preserve exact typed instances per key
                    buckets: dict[int | float, list[int | float]] = {k: [] for k in ordered_keys}
                    for v in vals:
                        buckets[v].append(v)
                    for k in ordered_keys:
                        coalesced.extend(buckets[k])
                    for idx, v in zip(b, coalesced):
                        state_items[idx] = v
                    step_harvests += max(dups_found, 0)
            collision_harvests += step_harvests
            last_harvests = step_harvests

        elif op == "RATCHET":
            (new_dir,) = ins.args
            if new_dir != cur_dir:
                cur_dir = new_dir
                cold_baseline = _simulate_cold_baseline_transport(orig_items, cur_dir)
                if pin_was_auto_sorted:
                    pinned = set()
                    t_c = t_cold_init
                    if t_h < t_c:
                        t_h = t_c
            desc = cur_dir == "desc"
            active = [i for i in range(n) if i not in pinned]
            m = len(active)
            if m >= 2:
                if t_h <= t_c or not heated:
                    # Second Law: at thermal equilibrium (eta == 0), pawl blocks slips with 0 net crossings
                    ratchet_blocked_slips += m - 1
                else:
                    ratio = t_h / max(1e-30, t_c)
                    stride = max(1, min(m // 2, int(round(ratio))))
                    gaps = (stride, 1) if stride > 1 else (1,)
                    for gap in gaps:
                        for k in range(m - gap):
                            ia = active[k]
                            ib = active[k + gap]
                            va, vb = state_items[ia], state_items[ib]
                            downhill = (va < vb) if desc else (va > vb)
                            if downhill:
                                state_items[ia], state_items[ib] = vb, va
                                ratchet_crossings += 1
                                if hot_bin_of.get(ia) is not None and hot_bin_of.get(ia) == hot_bin_of.get(ib):
                                    hot_bin_hits += 2
                                    step_harvests += 1
                                else:
                                    step_transport += 2
                            else:
                                ratchet_blocked_slips += 1
                    collision_harvests += step_harvests
                    transport_ops += step_transport

        elif op == "SWEEP":
            zone_w, sweep_dir = ins.args
            if sweep_dir is not None and sweep_dir != cur_dir:
                cur_dir = sweep_dir
                cold_baseline = _simulate_cold_baseline_transport(orig_items, cur_dir)
                if pin_was_auto_sorted:
                    pinned = set()
                    t_c = t_cold_init
                    if t_h < t_c:
                        t_h = t_c
            desc = cur_dir == "desc"
            active = [i for i in range(n) if i not in pinned]
            m = len(active)
            if m >= 2:
                heated = True
                w = min(zone_w, m)
                prev_hot_set = set(hot_bin_of.keys())
                # Slide narrow molten zone across active sequence: carries w-1 outliers to boundary in 1 pass
                for pos in range(0, m - w + 1):
                    win_idxs = active[pos : pos + w]
                    if pos == 0:
                        for idx in win_idxs:
                            if idx in prev_hot_set:
                                hot_bin_hits += 1
                            else:
                                step_transport += 1
                    else:
                        hot_bin_hits += w - 1
                        step_transport += 1
                    vals = [state_items[i] for i in win_idxs]
                    local_inv = _count_inversions(vals, cur_dir)
                    step_collisions += w - 1
                    if local_inv > 0:
                        vals.sort(reverse=desc)
                        for idx, v in zip(win_idxs, vals):
                            state_items[idx] = v
                        step_harvests += local_inv
                total_collisions += step_collisions
                collision_harvests += step_harvests
                transport_ops += step_transport
                last_collisions = step_collisions
                last_harvests = step_harvests
                # Update molten zone location at boundary & raise thermal agitation slightly
                tail_win = list(active[m - w :])
                hot_bins = [tail_win]
                hot_bin_of = {i: 0 for i in tail_win}
                sweep_e = 1.0 + math.log1p(step_collisions)
                collision_energy = min(1e6, collision_energy + sweep_e)
                for idx in active:
                    item_collision_energy[idx] = min(1e6, item_collision_energy[idx] + sweep_e / m)
                t_h = min(t_h_cap, max(t_h, t_c + t_cold_init * 1.6))
                if t_h > peak_t_h:
                    peak_t_h = t_h

        elif op == "QUENCH":
            (rate,) = ins.args
            t_h_new = t_c + (t_h - t_c) * (1.0 - rate)
            if rate >= 1.0 or (t_h_new - t_c) <= 1e-9 * t_cold_init:
                t_h_new = t_c
            t_h = t_h_new
            if t_h <= t_c:
                heated = False
                collision_energy = 0.0
                for idx in range(n):
                    item_collision_energy[idx] = 0.0
            else:
                collision_energy *= 1.0 - rate
                for idx in range(n):
                    item_collision_energy[idx] *= 1.0 - rate
            # Quench locks ratchet pawl over cooled elements
            active_cnt = n - len(pinned)
            if active_cnt >= 2:
                ratchet_blocked_slips += active_cnt - 1
        else:
            raise ValueError(f"unknown opcode: {op!r}")

        # Exact typed + signed-zero multiset conservation invariant on EVERY VM step
        if len(state_items) != n or _typed_multiset(state_items) != orig_multiset:
            raise RuntimeError(f"multiset conservation violated at step {steps_executed} ({op})")

        cur_inversions = _count_inversions(state_items, cur_dir)
        delta_h, delta_s, delta_g = _gibbs_state(cur_inversions, n, t_h, t_cold_init)
        if not (math.isfinite(t_c) and math.isfinite(t_h) and math.isfinite(delta_h) and math.isfinite(delta_s) and math.isfinite(delta_g)):
            raise ValueError("thermodynamic state overflowed IEEE-754 float range")
        if delta_g > 0.0:
            saw_positive_delta_g = True
        elif saw_positive_delta_g and delta_g < 0.0:
            gibbs_flipped = True

        eta = max(0.0, 1.0 - (t_c / t_h)) if t_h > 0.0 else 0.0
        if eta > peak_eta:
            peak_eta = eta

        if len(trace_steps) < _MAX_TRACE_STEPS:
            trace_steps.append(
                FurnaceTraceStep(
                    step=steps_executed,
                    pc=pc,
                    opcode=op,
                    t_cold=t_c,
                    t_hot=t_h,
                    carnot_eta=eta,
                    inversions=cur_inversions,
                    delta_h=delta_h,
                    delta_s=delta_s,
                    delta_g=delta_g,
                    collisions=step_collisions,
                    harvested_ops=step_harvests,
                    transport_ops=step_transport,
                    pinned_count=len(pinned),
                    focus_node_count=len(focused_nodes),
                    focus_antinode_count=len(focused_antinodes),
                    radiation_nm=step_rad_nm,
                    total_fluorescence=step_fluor,
                )
            )
        else:
            trace_truncated = True

        # Always compute current convergence strictly from live state (never stale across subsequent ops!)
        now_converged = cur_inversions == 0 and delta_g < 0.0
        pc += 1
        if op == "QUENCH" and now_converged and loop_until_converged:
            converged = True
            halted_reason = "CONVERGED"
            break

        if pc >= prog_len:
            if not loop_until_converged:
                converged = now_converged
                halted_reason = "CONVERGED" if now_converged else "COMPLETED"
                break
            if now_converged:
                converged = True
                halted_reason = "CONVERGED"
                break
            pc = 0
    else:
        converged = False
        halted_reason = "FUEL_EXHAUSTED"

    final_sorted = _is_ordered(state_items, cur_dir)
    conserved = len(state_items) == n and _typed_multiset(state_items) == orig_multiset
    final_eta = max(0.0, 1.0 - (t_c / t_h)) if t_h > 0.0 else 0.0
    savings_ratio = (
        (cold_baseline - transport_ops) / cold_baseline
        if cold_baseline > 0
        else 0.0
    )
    harvest_eff = (
        collision_harvests / (collision_harvests + transport_ops)
        if (collision_harvests + transport_ops) > 0
        else 0.0
    )
    dedup_tuple = tuple(sorted(dedup_map.items(), key=lambda kv: kv[0]))

    return FurnaceResult(
        program=instrs,
        input_items=tuple(orig_items),
        output_items=tuple(state_items),
        direction=cur_dir,
        is_sorted=final_sorted,
        multiset_conserved=conserved,
        converged=converged,
        halted_reason=halted_reason,
        steps_executed=steps_executed,
        max_steps=fuel,
        t_cold=t_c,
        t_hot=t_h,
        peak_t_hot=peak_t_h,
        carnot_efficiency=final_eta,
        peak_carnot_efficiency=peak_eta,
        initial_inversions=initial_inversions,
        final_inversions=cur_inversions,
        delta_h=delta_h,
        delta_s=delta_s,
        delta_g=delta_g,
        gibbs_flipped=gibbs_flipped,
        total_collisions=total_collisions,
        collision_harvests=collision_harvests,
        hot_bin_hits=hot_bin_hits,
        ratchet_crossings=ratchet_crossings,
        ratchet_blocked_slips=ratchet_blocked_slips,
        transport_ops=transport_ops,
        cold_baseline_transport=cold_baseline,
        transport_savings_ratio=savings_ratio,
        harvest_efficiency=harvest_eff,
        pinned_indices=tuple(sorted(pinned)),
        focused_node_indices=focused_nodes,
        focused_antinode_indices=focused_antinodes,
        combined_bins=tuple(MappingProxyType(cb) for cb in combined_bins),
        dedup_groups=dedup_tuple,
        focus_reports=tuple(focus_reports),
        radiation_events=tuple(radiation_events),
        trace=tuple(trace_steps),
        trace_truncated=trace_truncated,
    )


# ---------------------------------------------------------------------------
# 4. Exact Contention-Harvest Sorting Kernels & Benchmark Suite
# ---------------------------------------------------------------------------


def run_ratchet_sort(
    items: Sequence[int | float],
    *,
    direction: str = "asc",
    bin_count: int | None = None,
    pulses: int = 5,
    steps: int = 8,
    quench_rate: float = 0.5,
    freq_mode: str | int = "fundamental",
    max_steps: int | None = None,
    emit_radiation: bool = True,
) -> FurnaceResult:
    """Sort `items` deterministically via Acoustic-Focused Feynman-Smoluchowski Ratchet cycles.

    Uses alternating-phase L1 bin contention (`CLASH` + `HARVEST(BIN_SORT)`), flashing
    asymmetric ratchet sweeps (`RATCHET`), cold-crystal boundary freezing (`PIN(sorted)`),
    Wien fluorescence telemetry (`RADIATE(wien)`), and Gibbs quench (`QUENCH`).
    """
    validated = _validate_items(items)
    cur_dir = _validate_direction(direction)
    p = _strict_int(pulses, label="pulses")
    s = _strict_int(steps, label="steps")
    if s < 1 or s > _MAX_CLASH_STEPS or p < 1 or p > s:
        raise ValueError(f"ratchet sort requires 1 <= pulses <= steps <= {_MAX_CLASH_STEPS}, got {p}/{s}")
    qr = _finite_pos(quench_rate, label="quench_rate")
    if qr > 1.0:
        raise ValueError(f"quench_rate must be in (0, 1], got {qr}")
    mode_name, _, _ = _parse_freq_mode(freq_mode)

    n = len(validated)
    if bin_count is None:
        eff_bins = max(1, min(8, (n + 7) // 8)) if n > 0 else 1
    else:
        eff_bins = _strict_int(bin_count, label="bin_count")
        if eff_bins < 1 or eff_bins > _MAX_HOT_BINS:
            raise ValueError(f"bin_count must be in [1, {_MAX_HOT_BINS}], got {eff_bins}")

    auto_fuel = max(512, min(_MAX_FUEL_STEPS, 16 * max(n, eff_bins) + 256))
    fuel = auto_fuel if max_steps is None else _strict_int(max_steps, label="max_steps")

    lines = [
        f"FOCUS({mode_name})",
        "PIN(sorted)",
        f"CLASH({eff_bins}, {p}, {s})",
    ]
    if emit_radiation:
        lines.append("RADIATE(wien)")
    lines.extend(
        [
            "HARVEST(BIN_SORT)",
            f"RATCHET({cur_dir})",
            f"QUENCH({qr})",
        ]
    )
    return run_furnace(
        "\n".join(lines),
        validated,
        max_steps=fuel,
        loop_until_converged=True,
        direction=cur_dir,
    )


def run_zone_refine_sort(
    items: Sequence[int | float],
    *,
    direction: str = "asc",
    zone_width: int = 4,
    pulses: int = 3,
    steps: int = 8,
    quench_rate: float = 0.5,
    freq_mode: str | int = "fundamental",
    max_steps: int | None = None,
    emit_radiation: bool = True,
) -> FurnaceResult:
    """Sort `items` deterministically via Pfann Zone Refining (`SWEEP`) + Cold Crystallization (`PIN`).

    Slides a molten hot contention window of width `zone_width` across active items, carrying
    at least `zone_width - 1` global outliers to the boundary per pass and solidifying them
    into the cold reservoir until exact crystalline convergence (`ceil((n-1)/(w-1))` sweeps).
    """
    validated = _validate_items(items)
    cur_dir = _validate_direction(direction)
    zw = _strict_int(zone_width, label="zone_width")
    if zw < 2 or zw > _MAX_ZONE_WIDTH:
        raise ValueError(f"zone_width must be in [2, {_MAX_ZONE_WIDTH}], got {zw}")
    p = _strict_int(pulses, label="pulses")
    s = _strict_int(steps, label="steps")
    if s < 1 or s > _MAX_CLASH_STEPS or p < 1 or p > s:
        raise ValueError(f"zone refine sort requires 1 <= pulses <= steps <= {_MAX_CLASH_STEPS}, got {p}/{s}")
    qr = _finite_pos(quench_rate, label="quench_rate")
    if qr > 1.0:
        raise ValueError(f"quench_rate must be in (0, 1], got {qr}")
    mode_name, _, _ = _parse_freq_mode(freq_mode)

    n = len(validated)
    needed_sweeps = (max(1, n - 1) + (zw - 2)) // (zw - 1) + 16
    auto_fuel = max(512, min(_MAX_FUEL_STEPS, needed_sweeps * 8 + 128))
    fuel = auto_fuel if max_steps is None else _strict_int(max_steps, label="max_steps")

    lines = [
        f"FOCUS({mode_name})",
        "PIN(sorted)",
        f"CLASH(window, {p}, {s})",
    ]
    if emit_radiation:
        lines.append("RADIATE(wien)")
    lines.extend(
        [
            f"SWEEP({zw}, {cur_dir})",
            "HARVEST(BIN_SORT)",
            f"QUENCH({qr})",
        ]
    )
    return run_furnace(
        "\n".join(lines),
        validated,
        max_steps=fuel,
        loop_until_converged=True,
        direction=cur_dir,
    )


def _deterministic_workload(size: int, pattern: str) -> list[int]:
    """Generate deterministic benchmark workloads without mutating global RNG state."""
    if pattern == "reversed":
        return list(range(size - 1, -1, -1))
    if pattern == "nearly_sorted":
        arr = list(range(size))
        for i in range(0, size - 1, 5):
            arr[i], arr[i + 1] = arr[i + 1], arr[i]
        return arr
    if pattern == "few_unique":
        # Deterministic LCG values mod 5
        state = 0x5A17_0160 ^ size
        out: list[int] = []
        for _ in range(size):
            state = (1103515245 * state + 12345) & 0x7FFF_FFFF
            out.append((state >> 16) % 5)
        return out
    # "shuffled": deterministic Fisher-Yates using local LCG
    arr = list(range(size))
    state = 0x1357_9BDF ^ (size * 2654435761 & 0xFFFF_FFFF)
    for i in range(size - 1, 0, -1):
        state = (1103515245 * state + 12345) & 0x7FFF_FFFF
        j = (state >> 8) % (i + 1)
        arr[i], arr[j] = arr[j], arr[i]
    return arr


def benchmark_contention_sort(
    items: Sequence[int | float] | None = None,
    *,
    sizes: Sequence[int] = (16, 32, 64),
    direction: str = "asc",
    zone_width: int = 4,
    pulses: int = 5,
    steps: int = 8,
    quench_rate: float = 0.5,
    max_steps: int | None = None,
) -> ContentionBenchmarkReport:
    """Benchmark `run_ratchet_sort` and `run_zone_refine_sort` against cold-gather baseline transport."""
    cur_dir = _validate_direction(direction)
    zw = _strict_int(zone_width, label="zone_width")
    if zw < 2 or zw > _MAX_ZONE_WIDTH:
        raise ValueError(f"zone_width must be in [2, {_MAX_ZONE_WIDTH}], got {zw}")
    p = _strict_int(pulses, label="pulses")
    s = _strict_int(steps, label="steps")
    if s < 1 or s > _MAX_CLASH_STEPS or p < 1 or p > s:
        raise ValueError(f"benchmark requires 1 <= pulses <= steps <= {_MAX_CLASH_STEPS}")
    qr = _finite_pos(quench_rate, label="quench_rate")
    if qr > 1.0:
        raise ValueError(f"quench_rate must be in (0, 1], got {qr}")

    workloads: list[tuple[str, int, str, Sequence[int | float]]] = []
    if items is not None:
        v_items = _validate_items(items)
        workloads.append((f"custom_n{len(v_items)}", len(v_items), "custom", v_items))
    else:
        if isinstance(sizes, (str, bytes, bytearray)) or not isinstance(sizes, Sequence) or not sizes:
            raise ValueError("sizes must be a non-empty sequence of positive integers")
        for sz_raw in sizes:
            sz = _strict_int(sz_raw, label="size")
            if sz < 2 or sz > _MAX_ITEMS:
                raise ValueError(f"benchmark size must be in [2, {_MAX_ITEMS}], got {sz}")
            for pat in ("reversed", "shuffled", "nearly_sorted", "few_unique"):
                workloads.append((f"{pat}_n{sz}", sz, pat, _deterministic_workload(sz, pat)))

    cases: list[ContentionBenchmarkCase] = []
    for name, sz, pat, seq in workloads:
        r_res = run_ratchet_sort(
            seq,
            direction=cur_dir,
            pulses=p,
            steps=s,
            quench_rate=qr,
            max_steps=max_steps,
            emit_radiation=True,
        )
        z_res = run_zone_refine_sort(
            seq,
            direction=cur_dir,
            zone_width=zw,
            pulses=min(p, s),
            steps=s,
            quench_rate=qr,
            max_steps=max_steps,
            emit_radiation=True,
        )
        cases.append(
            ContentionBenchmarkCase(
                name=name,
                size=sz,
                pattern=pat,
                direction=cur_dir,
                ratchet_sorted=r_res.is_sorted,
                ratchet_conserved=r_res.multiset_conserved,
                zone_refine_sorted=z_res.is_sorted,
                zone_refine_conserved=z_res.multiset_conserved,
                cold_baseline_transport=r_res.cold_baseline_transport,
                ratchet_transport=r_res.transport_ops,
                zone_refine_transport=z_res.transport_ops,
                ratchet_harvests=r_res.collision_harvests,
                zone_refine_harvests=z_res.collision_harvests,
                ratchet_savings_ratio=r_res.transport_savings_ratio,
                zone_refine_savings_ratio=z_res.transport_savings_ratio,
                ratchet_carnot_eta=r_res.peak_carnot_efficiency,
                zone_refine_carnot_eta=z_res.peak_carnot_efficiency,
                ratchet_gibbs_flipped=r_res.gibbs_flipped,
                zone_refine_gibbs_flipped=z_res.gibbs_flipped,
                ratchet_steps=r_res.steps_executed,
                zone_refine_steps=z_res.steps_executed,
            )
        )

    n_cases = len(cases)
    return ContentionBenchmarkReport(
        direction=cur_dir,
        zone_width=zw,
        pulses=p,
        steps=s,
        quench_rate=qr,
        all_sorted=all(c.ratchet_sorted and c.zone_refine_sorted for c in cases),
        all_conserved=all(c.ratchet_conserved and c.zone_refine_conserved for c in cases),
        mean_ratchet_savings_ratio=math.fsum(c.ratchet_savings_ratio for c in cases) / n_cases,
        mean_zone_refine_savings_ratio=math.fsum(c.zone_refine_savings_ratio for c in cases) / n_cases,
        total_ratchet_harvests=sum(c.ratchet_harvests for c in cases),
        total_zone_refine_harvests=sum(c.zone_refine_harvests for c in cases),
        cases=tuple(cases),
    )


def analyze_paths_focus(
    paths: Sequence[str],
    *,
    freq_mode: str | int = "fundamental",
    task: str = "",
    rho_0: float = _DEFAULT_RHO_0,
    beta_0: float = _DEFAULT_BETA_0,
) -> dict[str, Any]:
    """Safely collect regular source files from `paths` and apply Gor'kov acoustic focusing."""
    from prism._safe_io import safe_collect_source_files

    sources, unreadable = safe_collect_source_files(
        paths,
        skip_dirs=_FURNACE_SKIP_DIRS,
        allowed_suffixes=_FURNACE_SOURCE_EXTS,
    )
    if not sources:
        return {
            "ok": len(unreadable) == 0,
            "mode": "acousto",
            "files_analyzed": 0,
            "unreadable_paths": unreadable,
            "focus": None,
        }
    rep = gorkov_acoustic_focus(sources, freq_mode=freq_mode, task=task, rho_0=rho_0, beta_0=beta_0)
    return {
        "ok": len(unreadable) == 0,
        "mode": "acousto",
        "files_analyzed": len(sources),
        "unreadable_paths": unreadable,
        "focus": rep.to_dict(),
    }


# ---------------------------------------------------------------------------
# 5. Wire-Frame-Gated Thermodynamic Context Inflation (Hydration -> Inflation)
# ---------------------------------------------------------------------------

_INFLATE_OBLIGATION_RX = re.compile(
    r"\b(?:raise|except|assert|verify|validate|isfinite|OverflowError|ValueError|"
    r"PermissionError|OSError|fstat|lstat|O_NOFOLLOW|O_NONBLOCK|eval|exec|system|"
    r"lock|mutex|atomic|guard|sanitize|overflow|bounds|check|cap|limit|Fraction|fsum)\b"
)
_INFLATE_IO_SEAM_RX = re.compile(
    r"\b(?:os\.open|os\.fstat|os\.lstat|os\.walk|O_NOFOLLOW|O_NONBLOCK|subprocess|"
    r"unreadable_paths|safe_read_regular_file|safe_collect_source_files|open|socket|eval|exec)\b"
)
_INFLATE_FORMATTER_RX = re.compile(r"^(?:format_|render_|to_dict|__repr__|__str__)", re.IGNORECASE)
_INFLATE_WORD_RX = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")


@dataclass(frozen=True)
class WireframeNode:
    """Lightweight structural skeleton node on the crystal wire-frame mesh plane."""

    event_id: str
    path: str
    start_line: int
    end_line: int
    hop: int
    tokens: int
    signature: str
    state: str  # "PINNED" | "INFLATED_FULL" | "INFLATED_SLICE" | "MESH_ONLY" | "EJECTED_ANTINODE"
    gorkov_phi: float
    seam_tension: float
    next_layer_seams: tuple[str, ...]
    fluor_tags: tuple[str, ...]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "path": self.path,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "hop": self.hop,
            "tokens": self.tokens,
            "signature": self.signature,
            "state": self.state,
            "gorkov_phi": self.gorkov_phi,
            "seam_tension": self.seam_tension,
            "next_layer_seams": list(self.next_layer_seams),
            "fluor_tags": list(self.fluor_tags),
            "reason": self.reason,
        }


@dataclass(frozen=True)
class InflatedSpan:
    """Byte-exact full or wire-frame-sliced code span emitted by `inflate_spans`."""

    event_id: str
    path: str
    start_line: int
    end_line: int
    role: str  # "PIN_SEED" | "INFLATED_FULL" | "INFLATED_SLICE"
    hop: int
    tokens: int
    is_slice: bool
    line_ranges: tuple[tuple[int, int], ...]
    text: str
    gorkov_phi: float
    seam_tension: float
    fluor_tags: tuple[str, ...]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "path": self.path,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "role": self.role,
            "hop": self.hop,
            "tokens": self.tokens,
            "is_slice": self.is_slice,
            "line_ranges": [[a, b] for a, b in self.line_ranges],
            "text": self.text,
            "gorkov_phi": self.gorkov_phi,
            "seam_tension": self.seam_tension,
            "fluor_tags": list(self.fluor_tags),
            "reason": self.reason,
        }


@dataclass(frozen=True)
class ResonantTwin:
    """Structural twin sharing a rare-prime chord with the Core outside the direct call lobe."""

    event_id: str
    path: str
    start_line: int
    end_line: int
    resonance_score: float
    shared_primes: int
    tokens: int
    signature: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "path": self.path,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "resonance_score": self.resonance_score,
            "shared_primes": self.shared_primes,
            "tokens": self.tokens,
            "signature": self.signature,
        }


@dataclass(frozen=True)
class InflationReport:
    """Result of wire-frame-gated thermodynamic inflation or bounded-plasma prime-lobe expansion."""

    seed_ids: tuple[str, ...]
    missing_seed_ids: tuple[str, ...]
    inflated_ids: tuple[str, ...]
    sliced_ids: tuple[str, ...]
    mesh_only_ids: tuple[str, ...]
    ejected_antinode_ids: tuple[str, ...]
    spans: tuple[InflatedSpan, ...]
    wireframe_mesh: tuple[WireframeNode, ...]
    seed_tokens: int
    delta_tokens: int
    total_tokens: int
    delta_budget_tokens: int
    max_hops: int
    steps_executed: int
    max_steps: int
    initial_tension: float
    final_tension: float
    delta_g_final: float
    quench_reason: str
    mode: str = "tension"
    knob: float = 1.0
    negative_space_ratio: float = 0.0
    composites_admitted: int = 0
    primes_admitted: int = 0
    resonant_twins: tuple[ResonantTwin, ...] = ()

    def render_text(self) -> str:
        """Render verbatim inflated spans followed by the next-layer wire-frame mesh boundary."""
        parts: list[str] = []
        for sp in self.spans:
            if sp.fluor_tags:
                tag_s = f" fluor={','.join(sp.fluor_tags)}"
            elif sp.role == "PIN_SEED":
                tag_s = " DARK(PIN)"
            else:
                tag_s = " DARK"
            rng_s = (
                ",".join(f"L{a}-{b}" for a, b in sp.line_ranges)
                if sp.line_ranges
                else f"L{sp.start_line}-{sp.end_line}(truncated)"
            )
            parts.append(
                f"### [{sp.role} hop={sp.hop}] {sp.event_id} ({rng_s}, {sp.tokens} tok{tag_s})\n{sp.text}"
            )
        mesh_tail = [w for w in self.wireframe_mesh if w.state in ("MESH_ONLY", "EJECTED_ANTINODE")]
        if mesh_tail:
            mesh_lines = ["### [WIREFRAME MESH BOUNDARY — next-layer skeleton plane]"]
            for w in mesh_tail:
                nxt = f" -> {', '.join(w.next_layer_seams[:3])}" if w.next_layer_seams else ""
                mesh_lines.append(
                    f"  [{w.state:16s} h{w.hop}] {w.event_id} ({w.tokens}t, Phi={w.gorkov_phi:+.2f}): {w.signature}{nxt}"
                )
            parts.append("\n".join(mesh_lines))
        if self.resonant_twins:
            res_lines = ["### [RARE-PRIME CHORD RESONANCE TWINS — zero direct call edge]"]
            for tw in self.resonant_twins:
                res_lines.append(
                    f"  [RESONANCE cos={tw.resonance_score:.2f} shared={tw.shared_primes}] "
                    f"{tw.event_id} ({tw.tokens}t): {tw.signature}"
                )
            parts.append("\n".join(res_lines))
        return "\n\n".join(parts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "seed_ids": list(self.seed_ids),
            "missing_seed_ids": list(self.missing_seed_ids),
            "inflated_ids": list(self.inflated_ids),
            "sliced_ids": list(self.sliced_ids),
            "mesh_only_ids": list(self.mesh_only_ids),
            "ejected_antinode_ids": list(self.ejected_antinode_ids),
            "spans": [sp.to_dict() for sp in self.spans],
            "wireframe_mesh": [w.to_dict() for w in self.wireframe_mesh],
            "seed_tokens": self.seed_tokens,
            "delta_tokens": self.delta_tokens,
            "total_tokens": self.total_tokens,
            "delta_budget_tokens": self.delta_budget_tokens,
            "max_hops": self.max_hops,
            "steps_executed": self.steps_executed,
            "max_steps": self.max_steps,
            "initial_tension": self.initial_tension,
            "final_tension": self.final_tension,
            "delta_g_final": self.delta_g_final,
            "quench_reason": self.quench_reason,
            "mode": self.mode,
            "knob": self.knob,
            "negative_space_ratio": self.negative_space_ratio,
            "composites_admitted": self.composites_admitted,
            "primes_admitted": self.primes_admitted,
            "resonant_twins": [tw.to_dict() for tw in self.resonant_twins],
        }


_AT_LINE_RX = re.compile(r"@L\d+")
_INFLATE_LANG_FAMILIES: Mapping[str, str] = MappingProxyType(
    {
        ".py": "python", ".pyi": "python", ".pyw": "python",
        ".js": "js_ts", ".jsx": "js_ts", ".mjs": "js_ts", ".cjs": "js_ts",
        ".ts": "js_ts", ".tsx": "js_ts", ".mts": "js_ts", ".cts": "js_ts",
        ".c": "c_cpp", ".h": "c_cpp", ".cc": "c_cpp", ".cpp": "c_cpp", ".cxx": "c_cpp", ".hh": "c_cpp", ".hpp": "c_cpp",
        ".rs": "rust", ".go": "go", ".java": "java", ".kt": "kotlin", ".swift": "swift", ".rb": "ruby", ".cs": "csharp",
    }
)


def _inflate_short_name(ev: Any) -> str:
    eid = str(ev.event_id)
    fp = str(getattr(ev, "path", "") or "")
    if fp and eid.startswith(f"{fp}#"):
        return _AT_LINE_RX.sub("", eid[len(fp) + 1 :])
    if "::" in eid:
        return _AT_LINE_RX.sub("", eid.rsplit("::", 1)[1])
    return _AT_LINE_RX.sub("", eid.rsplit("#", 1)[-1])  # a Markdown heading: README.md#install


def _inflate_lang_family(path: str) -> str:
    ext = Path(path).suffix.lower()
    return _INFLATE_LANG_FAMILIES.get(ext, ext)


def _inflate_span_bounds(
    ev: Any,
    events_by_path: Mapping[str, Sequence[Any]],
    total_lines: int,
) -> tuple[int, int]:
    start = max(1, int(ev.start_line))
    end = max(start, int(ev.end_line))
    if getattr(ev, "kind", "") == "class" or int(getattr(ev, "container_end_line", 0)) > end:
        end = max(
            [end, int(getattr(ev, "container_end_line", end))]
            + [
                int(m.end_line)
                for m in events_by_path.get(ev.path, ())
                if str(m.event_id).startswith(str(ev.event_id) + ".")
            ]
        )
    return start, min(total_lines, end)


def _join_raw_span_lines(raw_lines: Sequence[str]) -> str:
    """Join lines from `str.splitlines(keepends=True)` preserving every internal LF/CRLF/CR ending verbatim
    while stripping only the final line's trailing line break."""
    if not raw_lines:
        return ""
    head = "".join(raw_lines[:-1])
    last = raw_lines[-1]
    if last.endswith("\r\n"):
        last = last[:-2]
    elif last.endswith(("\n", "\r")):
        last = last[:-1]
    return head + last


def _build_ast_scoped_seam_edges(
    events: Sequence[Any],
    sources_by_path: Mapping[str, str],
) -> tuple[dict[str, list[tuple[str, str]]], dict[str, list[tuple[str, str]]]]:
    """Delegate to the shared cross-file AST-scoped seam resolver in `prism.skeleton` (0 cycles)."""
    from prism.skeleton import extract_ast_seam_edges

    return extract_ast_seam_edges(events, sources_by_path)


def _slice_monolith_span(
    body_lines: Sequence[str],
    start_line: int,
    *,
    max_slice_tokens: int,
    seam_names: Sequence[str],
    task_terms: set[str],
    newline: str = "\n",
    comment_prefix: str = "#",
    excluded_rel_lines: set[int] | None = None,
    raw_body_lines: Sequence[str] | None = None,
) -> tuple[str, tuple[tuple[int, int], ...], int]:
    """Extract byte-exact signature + hot colliding sub-spans strictly within `max_slice_tokens`."""
    from prism.skeleton import estimate_tokens

    total = len(body_lines)
    if total == 0:
        return "", (), 0
    excl = excluded_rel_lines or set()

    # 1) Anchor actual declaration header (skip leading comments/decorators before finding signature end!)
    decl_start = 0
    for idx in range(min(total, 20)):
        st_l = body_lines[idx].strip()
        if not st_l or st_l.startswith(("#", "//", "/*", "*")):
            continue
        if st_l.startswith("@"):
            continue
        decl_start = idx
        break
    hdr_end = decl_start
    for idx in range(decl_start, min(total, decl_start + 16)):
        hdr_end = idx
        stripped = body_lines[idx].strip()
        if stripped.endswith((":", "{")):
            break

    # 2) Score body lines for seam/obligation/call/task collision hotness
    seam_rx_parts = [re.escape(s) for s in seam_names if len(s) >= 3][:24]
    seam_rx = re.compile(r"\b(?:" + "|".join(seam_rx_parts) + r")\b") if seam_rx_parts else None

    line_scores: list[tuple[float, int]] = []
    for idx in range(hdr_end + 1, total):
        if idx in excl:
            continue
        ln = body_lines[idx]
        s = ln.strip()
        if not s or s.startswith(("#", "//")):
            continue
        score = 0.0
        if _INFLATE_IO_SEAM_RX.search(ln):
            score += 3.0
        if _INFLATE_OBLIGATION_RX.search(ln):
            score += 2.0
        if seam_rx is not None and seam_rx.search(ln):
            score += 2.2
        if task_terms:
            toks = {t.lower() for t in _INFLATE_WORD_RX.findall(ln)}
            score += 2.5 * len(toks & task_terms)
        if score == 0.0:
            if s.startswith(("return ", "return\n")) or s == "return":
                score = 0.6
            elif s.startswith(("if ", "elif ", "for ", "while ", "match ", "try:")):
                score = 0.35
        if score > 0.0:
            line_scores.append((score, idx))

    line_scores.sort(key=lambda t: (-t[0], t[1]))

    def _split_excl(a: int, b: int) -> list[tuple[int, int]]:
        if not excl:
            return [(a, b)]
        segs: list[tuple[int, int]] = []
        seg_s: int | None = None
        for i in range(a, b + 1):
            if i in excl:
                if seg_s is not None:
                    segs.append((seg_s, i - 1))
                    seg_s = None
            elif seg_s is None:
                seg_s = i
        if seg_s is not None:
            segs.append((seg_s, b))
        return segs

    chosen_ranges: list[tuple[int, int]] = _split_excl(decl_start, hdr_end)
    if not chosen_ranges:
        if line_scores:
            chosen_ranges = [(line_scores[0][1], line_scores[0][1])]
        else:
            first_avail = next((i for i in range(total) if i not in excl and body_lines[i].strip()), None)
            if first_avail is None:
                first_avail = next((i for i in range(total) if i not in excl), None)
            if first_avail is None:
                return "", (), 0
            chosen_ranges = [(first_avail, first_avail)]

    def _merge(rngs: list[tuple[int, int]]) -> list[tuple[int, int]]:
        if not rngs:
            return []
        srt = sorted(rngs)
        merged = [srt[0]]
        for a, b in srt[1:]:
            pa, pb = merged[-1]
            # Never bridge across explicitly excluded (already-admitted) lines
            if a <= pb + 2 and not any(k in excl for k in range(pb + 1, a)):
                merged[-1] = (pa, max(pb, b))
            else:
                merged.append((a, b))
        return merged

    def _render(rngs: list[tuple[int, int]]) -> tuple[str, int]:
        if raw_body_lines is not None and len(raw_body_lines) == total:
            seg_texts: list[str] = []
            for idx_r, (a, b) in enumerate(rngs):
                if idx_r > 0:
                    gap = a - rngs[idx_r - 1][1] - 1
                    if gap > 0:
                        seg_texts.append(f"    {comment_prefix} ... [{gap} lines elided on wire-frame mesh] ...")
                seg_texts.append(_join_raw_span_lines(raw_body_lines[a : b + 1]))
            txt = newline.join(seg_texts)
            return txt, estimate_tokens(txt)
        chunks: list[str] = []
        for idx_r, (a, b) in enumerate(rngs):
            if idx_r > 0:
                gap = a - rngs[idx_r - 1][1] - 1
                if gap > 0:
                    chunks.append(f"    {comment_prefix} ... [{gap} lines elided on wire-frame mesh] ...")
            chunks.extend(body_lines[a : b + 1])
        txt = newline.join(chunks)
        return txt, estimate_tokens(txt)

    cur_text, cur_toks = _render(chosen_ranges)
    if cur_toks > max_slice_tokens:
        anchor_idx = chosen_ranges[0][0]
        chosen_ranges = [(anchor_idx, anchor_idx)]
        cur_text, cur_toks = _render(chosen_ranges)
    if cur_toks > max_slice_tokens:
        # Hard-cap even an ultra-long single signature line (e.g. 100 params on 1 line) to <= max_slice_tokens!
        max_chars = max(16, max_slice_tokens * 3)
        trimmed = cur_text[:max_chars].rstrip()
        while estimate_tokens(trimmed + " ..."):
            if estimate_tokens(trimmed + " ...") <= max_slice_tokens or len(trimmed) <= 8:
                break
            trimmed = trimmed[: max(8, int(len(trimmed) * 0.8))].rstrip()
        cur_text = trimmed + " ..."
        cur_toks = estimate_tokens(cur_text)
        if cur_toks > max_slice_tokens:
            return "", (), 0
        # Character-truncated single line emits zero complete verbatim lines; do not mark full line covered!
        return cur_text, (), cur_toks

    # Greedily add +/-2 line hot slices strictly within max_slice_tokens
    for _score, idx in line_scores:
        cand_a = max(0, idx - 1)
        cand_b = min(total - 1, idx + 2)
        add_segs = _split_excl(cand_a, cand_b)
        if not add_segs:
            continue
        trial = _merge(chosen_ranges + add_segs)
        t_txt, t_toks = _render(trial)
        if t_toks <= max_slice_tokens:
            chosen_ranges = trial
            cur_text, cur_toks = t_txt, t_toks
        if cur_toks >= max_slice_tokens - 16:
            break

    abs_ranges = tuple((start_line + a, start_line + b) for a, b in chosen_ranges)
    return cur_text, abs_ranges, cur_toks


def _dedup_partial_seed_span(
    body_lines: Sequence[str],
    raw_body_lines: Sequence[str] | None,
    start_line: int,
    excl_rel: set[int],
    *,
    newline: str = "\n",
    comment_prefix: str = "#",
) -> tuple[str, tuple[tuple[int, int], ...], int]:
    """Emit only non-excluded line ranges of a partially overlapping pinned seed."""
    from prism.skeleton import estimate_tokens

    total = len(body_lines)
    segs: list[tuple[int, int]] = []
    seg_s: int | None = None
    for i in range(total):
        if i in excl_rel:
            if seg_s is not None:
                segs.append((seg_s, i - 1))
                seg_s = None
        elif seg_s is None:
            seg_s = i
    if seg_s is not None:
        segs.append((seg_s, total - 1))
    if not segs:
        return "", (), 0

    use_raw = raw_body_lines is not None and len(raw_body_lines) == total
    parts: list[str] = []
    for idx_r, (a, b) in enumerate(segs):
        if idx_r > 0:
            gap = a - segs[idx_r - 1][1] - 1
            if gap > 0:
                parts.append(f"    {comment_prefix} ... [{gap} lines elided on wire-frame mesh] ...")
        if use_raw:
            parts.append(_join_raw_span_lines(raw_body_lines[a : b + 1]))  # type: ignore[index]
        else:
            parts.append(newline.join(body_lines[a : b + 1]))
    txt = newline.join(parts)
    abs_ranges = tuple((start_line + a, start_line + b) for a, b in segs)
    return txt, abs_ranges, estimate_tokens(txt)


def inflate_spans(
    events: Sequence[Any],
    sources_by_path: Mapping[str, str],
    seed_ids: Sequence[str],
    *,
    delta_budget_tokens: int = 2400,
    max_hops: int = 2,
    max_steps: int = 16,
    max_single_span_tokens: int = 1200,
    max_slice_tokens: int = 550,
    min_tension: float = 1.5,
    task: str = "",
    include_callers: bool = False,
    mode: str = "tension",
    knob: float = 0.5,
    include_resonance: bool = False,
    resonance_threshold: float = 0.35,
    max_resonance: int = 5,
) -> InflationReport:
    """Wire-frame-gated thermodynamic context inflation (`mode="tension"`) or bounded-plasma
    prime-lobe expansion (`mode="lobe"`, space/time `knob` in `[0.0, 1.0]`).

    Starts from cold-pinned `seed_ids`, maps the next-layer structural wire-frame / Roche lobe
    BEFORE expanding solid bodies, slices giant monolith callees (`> max_single_span_tokens`)
    into byte-exact hot sub-spans, ejects compressible boilerplate to `ANTINODE` mesh stubs
    via Gor'kov `FOCUS`, and halts cleanly on equilibrium or budget/step cap.
    """
    if mode not in ("tension", "lobe"):
        raise ValueError(f"mode must be 'tension' or 'lobe', got {mode!r}")
    if not isinstance(include_resonance, bool):
        raise ValueError("include_resonance must be bool")
    # Unconditionally validate shared parameters regardless of active mode/flags!
    min_t = _finite_float(min_tension, label="min_tension")
    if min_t < 0.0:
        raise ValueError("min_tension must be >= 0")
    knob_v = _finite_float(knob, label="knob")
    if not (0.0 <= knob_v <= 1.0):
        raise ValueError("knob must be a finite float in [0.0, 1.0]")
    res_thr = _finite_float(resonance_threshold, label="resonance_threshold")
    if not (0.0 < res_thr <= 1.0):
        raise ValueError("resonance_threshold must be in (0, 1]")
    max_res = _strict_int(max_resonance, label="max_resonance")
    if max_res < 0 or max_res > 64:
        raise ValueError("max_resonance must be in [0, 64]")

    if mode == "lobe":
        return expand_lobe(
            events,
            sources_by_path,
            seed_ids,
            delta_budget_tokens=delta_budget_tokens,
            knob=knob_v,
            max_hops=max_hops,
            max_steps=max_steps,
            max_single_span_tokens=max_single_span_tokens,
            max_slice_tokens=max_slice_tokens,
            task=task,
            include_callers=include_callers,
            include_resonance=include_resonance,
            resonance_threshold=res_thr,
            max_resonance=max_res,
        )

    from prism.fluor import tag_source_fluorophores
    from prism.skeleton import estimate_tokens, split_source_lines
    from prism.thermo import compute_information_profile

    if isinstance(events, (str, bytes, bytearray)) or not isinstance(events, Sequence):
        raise ValueError("events must be a sequence of SkeletonEvent objects")
    if not isinstance(sources_by_path, Mapping):
        raise ValueError("sources_by_path must be a mapping of path -> source text")
    if isinstance(seed_ids, (str, bytes, bytearray)) or not isinstance(seed_ids, Sequence) or not seed_ids:
        raise ValueError("seed_ids must be a non-empty sequence of event_id strings")
    if any(not isinstance(s, str) or not s.strip() for s in seed_ids):
        raise ValueError("seed_ids must contain only non-empty strings")

    delta_budget = _strict_int(delta_budget_tokens, label="delta_budget_tokens")
    if delta_budget < 0 or delta_budget > 1_000_000:
        raise ValueError("delta_budget_tokens must be in [0, 1_000_000]")
    hops_cap = _strict_int(max_hops, label="max_hops")
    if hops_cap < 0 or hops_cap > 6:
        raise ValueError("max_hops must be in [0, 6]")
    steps_cap = _strict_int(max_steps, label="max_steps")
    if steps_cap < 1 or steps_cap > 256:
        raise ValueError("max_steps must be in [1, 256]")
    single_cap = _strict_int(max_single_span_tokens, label="max_single_span_tokens")
    if single_cap < 32:
        raise ValueError("max_single_span_tokens must be >= 32")
    slice_cap = _strict_int(max_slice_tokens, label="max_slice_tokens")
    if slice_cap < 32:
        raise ValueError("max_slice_tokens must be >= 32")
    if not isinstance(task, str):
        raise ValueError("task must be str")
    if not isinstance(include_callers, bool):
        raise ValueError("include_callers must be bool")

    ev_by_id: dict[str, Any] = {e.event_id: e for e in events}
    events_by_path: dict[str, list[Any]] = defaultdict(list)
    suffix_matches: dict[str, list[Any]] = defaultdict(list)
    for e in events:
        events_by_path[e.path].append(e)
        if e.event_id.startswith(e.path):
            suf = e.event_id[len(e.path) :]
            if suf:
                suffix_matches[suf].append(e)

    lines_by_path: dict[str, list[str]] = {
        p: split_source_lines(src) for p, src in sources_by_path.items()
    }
    raw_lines_by_path: dict[str, list[str]] = {
        p: src.splitlines(keepends=True) for p, src in sources_by_path.items()
    }
    newline_by_path: dict[str, str] = {
        p: ("\r\n" if "\r\n" in src else "\n") for p, src in sources_by_path.items()
    }
    comment_prefix_by_path: dict[str, str] = {
        p: ("#" if _inflate_lang_family(p) in ("python", "ruby") else "//")
        for p in sources_by_path
    }

    # Resolve seed_ids (supports exact IDs and unambiguous ::suffix IDs just like hydrate_spans)
    pinned_ids: list[str] = []
    missing_seeds: list[str] = []
    seen_seeds: set[str] = set()
    for raw_sid in seed_ids:
        ev = ev_by_id.get(raw_sid)
        if ev is None and raw_sid in suffix_matches and len(suffix_matches[raw_sid]) == 1:
            ev = suffix_matches[raw_sid][0]
        if ev is None or ev.path not in lines_by_path:
            missing_seeds.append(raw_sid)
            continue
        if ev.event_id not in seen_seeds:
            seen_seeds.add(ev.event_id)
            pinned_ids.append(ev.event_id)

    if not pinned_ids:
        raise ValueError(f"none of seed_ids resolved in events/sources_by_path: {list(seed_ids)!r}")

    out_edges, in_edges = _build_ast_scoped_seam_edges(events, sources_by_path)
    task_terms = {t.lower() for t in _INFLATE_WORD_RX.findall(task)} if task.strip() else set()

    body_cache: dict[str, tuple[list[str], str, int, int, int]] = {}
    parent_except_cache: dict[str, bool] = {}

    def _get_span(eid: str) -> tuple[list[str], str, int, int, int]:
        cached = body_cache.get(eid)
        if cached is not None:
            return cached
        ev = ev_by_id[eid]
        flines = lines_by_path.get(ev.path, [])
        raw_flines = raw_lines_by_path.get(ev.path, [])
        st, en = _inflate_span_bounds(ev, events_by_path, len(flines))
        blines = flines[st - 1 : en]
        raw_blines = raw_flines[st - 1 : en]
        if raw_blines and len(raw_blines) == len(blines):
            text = _join_raw_span_lines(raw_blines)
        else:
            nl = newline_by_path.get(ev.path, "\n")
            text = nl.join(blines)
        toks = estimate_tokens(text)
        res = (blines, text, st, en, toks)
        body_cache[eid] = res
        return res

    def _parent_has_except(pid: str) -> bool:
        val = parent_except_cache.get(pid)
        if val is None:
            val = "except " in _get_span(pid)[1]
            parent_except_cache[pid] = val
        return val

    # Track admitted full-span line intervals per file to prevent overlapping class/method double-charging
    admitted_full_intervals: dict[str, list[tuple[int, int]]] = defaultdict(list)

    def _mark_covered_children(path: str, ranges: Sequence[tuple[int, int]], hop: int) -> None:
        """Any event strictly contained inside already-emitted line ranges is covered at 0 extra tokens."""
        if not ranges:
            return
        for a, b in ranges:
            admitted_full_intervals[path].append((a, b))
        for other in events_by_path.get(path, ()):
            oid = other.event_id
            if oid in admitted:
                continue
            oblines, _, ost, oen, _ = _get_span(oid)
            if oblines and len(_overlapping_excluded_rel(path, ost, oen)) >= len(oblines):
                admitted.add(oid)
                hop_map[oid] = hop
                if oid in mesh_by_id and mesh_by_id[oid].state in ("MESH_ONLY", "EJECTED_ANTINODE"):
                    mw = mesh_by_id[oid]
                    mesh_by_id[oid] = WireframeNode(
                        event_id=mw.event_id, path=mw.path, start_line=mw.start_line,
                        end_line=mw.end_line, hop=mw.hop, tokens=mw.tokens,
                        signature=mw.signature, state="INFLATED_FULL",
                        gorkov_phi=mw.gorkov_phi, seam_tension=mw.seam_tension,
                        next_layer_seams=mw.next_layer_seams, fluor_tags=mw.fluor_tags,
                        reason="covered_by_enclosing_span",
                    )

    def _overlapping_excluded_rel(path: str, st: int, en: int) -> set[int]:
        """Return relative 0-based line indices in `[st, en]` already covered by admitted spans in `path`."""
        excl: set[int] = set()
        for a, b in admitted_full_intervals.get(path, ()):
            ov_a = max(st, a)
            ov_b = min(en, b)
            if ov_a <= ov_b:
                for abs_ln in range(ov_a, ov_b + 1):
                    excl.add(abs_ln - st)
        return excl

    # 1. PIN(seed): freeze cold seed spans verbatim (deduplicating overlapping seeds like class + method!)
    admitted: set[str] = set(pinned_ids)
    hop_map: dict[str, int] = {sid: 0 for sid in pinned_ids}
    spans_out: list[InflatedSpan] = []
    mesh_by_id: dict[str, WireframeNode] = {}
    seed_tokens = 0

    seed_emit_order = sorted(
        pinned_ids,
        key=lambda sid: (
            -(_get_span(sid)[3] - _get_span(sid)[2]),
            pinned_ids.index(sid),
        ),
    )
    for sid in seed_emit_order:
        ev = ev_by_id[sid]
        blines, text, st, en, toks = _get_span(sid)
        nxt_seams = tuple(dict.fromkeys(cid for cid, _ in out_edges.get(sid, ()) if cid in ev_by_id))
        excl_seed = _overlapping_excluded_rel(ev.path, st, en)
        if blines and len(excl_seed) >= len(blines):
            # Strictly contained inside an enclosing pinned seed (e.g. ::C and ::C.f): avoid duplicate text/tokens!
            mesh_by_id[sid] = WireframeNode(
                event_id=sid, path=ev.path, start_line=st, end_line=en,
                hop=0, tokens=toks, signature=ev.signature, state="PINNED",
                gorkov_phi=0.0, seam_tension=0.0, next_layer_seams=nxt_seams,
                fluor_tags=(), reason="pinned_seed_covered",
            )
            continue
        if blines and excl_seed:
            raw_blines = raw_lines_by_path.get(ev.path, [])[st - 1 : en]
            nl = newline_by_path.get(ev.path, "\n")
            cp = comment_prefix_by_path.get(ev.path, "#")
            d_text, d_ranges, d_toks = _dedup_partial_seed_span(
                blines, raw_blines, st, excl_seed, newline=nl, comment_prefix=cp
            )
            seed_tokens += d_toks
            spans_out.append(
                InflatedSpan(
                    event_id=sid, path=ev.path, start_line=st, end_line=en,
                    role="PIN_SEED", hop=0, tokens=d_toks, is_slice=True,
                    line_ranges=d_ranges, text=d_text, gorkov_phi=0.0,
                    seam_tension=0.0, fluor_tags=(), reason="pinned_seed_dedup",
                )
            )
            mesh_by_id[sid] = WireframeNode(
                event_id=sid, path=ev.path, start_line=st, end_line=en,
                hop=0, tokens=toks, signature=ev.signature, state="PINNED",
                gorkov_phi=0.0, seam_tension=0.0, next_layer_seams=nxt_seams,
                fluor_tags=(), reason="pinned_seed_dedup",
            )
            _mark_covered_children(ev.path, d_ranges, 0)
            continue
        seed_tokens += toks
        spans_out.append(
            InflatedSpan(
                event_id=sid,
                path=ev.path,
                start_line=st,
                end_line=en,
                role="PIN_SEED",
                hop=0,
                tokens=toks,
                is_slice=False,
                line_ranges=((st, en),),
                text=text,
                gorkov_phi=0.0,
                seam_tension=0.0,
                fluor_tags=(),
                reason="pinned_seed",
            )
        )
        mesh_by_id[sid] = WireframeNode(
            event_id=sid,
            path=ev.path,
            start_line=st,
            end_line=en,
            hop=0,
            tokens=toks,
            signature=ev.signature,
            state="PINNED",
            gorkov_phi=0.0,
            seam_tension=0.0,
            next_layer_seams=nxt_seams,
            fluor_tags=(),
            reason="pinned_seed",
        )
        _mark_covered_children(ev.path, ((st, en),), 0)

    # Cache intrinsic per-candidate scores so frontier loops don't recompute thermo/fluor profiles repeatedly
    static_score_cache: dict[
        str,
        tuple[float, int, int, int, bool, bool, bool, bool, bool, bool, tuple[str, ...], float, float],
    ] = {}

    def _get_static_score(
        cand_id: str,
    ) -> tuple[float, int, int, int, bool, bool, bool, bool, bool, bool, tuple[str, ...], float, float]:
        cached = static_score_cache.get(cand_id)
        if cached is not None:
            return cached
        ev = ev_by_id[cand_id]
        name = _inflate_short_name(ev)
        blines, body, _st, _en, toks = _get_span(cand_id)
        toks = max(1, toks)
        non_empty_cnt = sum(1 for ln in blines if ln.strip() and not ln.strip().startswith("#"))

        # FOCUS(gorkov): per-function stiffness vs compressible boilerplate/formatter/dataclass
        prof = compute_information_profile(body)
        n_obl = len(_INFLATE_OBLIGATION_RX.findall(body))
        is_formatter = bool(_INFLATE_FORMATTER_RX.match(name))
        is_dataclass_stub = (
            ev.kind == "class"
            and "@dataclass" in body
            and "def " not in body.replace("def to_dict", "")
        )
        beta_p = max(0.08, 1.0 - float(prof.kolmogorov_ratio))
        logic_boost = min(0.55, 0.08 * n_obl + (0.15 if non_empty_cnt >= 15 else 0.0))
        rho_p = max(0.15, 0.45 + 1.05 * float(prof.surprise_density) + logic_boost)
        if is_formatter or is_dataclass_stub:
            beta_p = max(0.85, min(1.0, beta_p + 0.35))
            rho_p = min(0.75, max(0.15, rho_p - 0.35))
        phi = gorkov_contrast_factor(rho_p, beta_p, rho_0=1.0, beta_0=0.65)

        has_io_seam = bool(_INFLATE_IO_SEAM_RX.search(body))
        cand_has_raise = bool(re.search(r"\b(?:raise|fsum|OverflowError|ValueError|OSError)\b", body))
        is_private_helper = name.startswith("_") and not name.startswith("__")
        has_fraction = "Fraction" in body

        # RADIATE: fluorophore epitopes on candidate
        fp = tag_source_fluorophores(body, ev.path)
        active_tags = tuple(
            tag for tag in ("BFP", "CFP", "GFP", "YFP", "OFP", "RFP")
            if fp.raw_epitope_counts.get(tag, 0) > 0
        )
        fluor_weight = (
            0.35 * min(4, fp.raw_epitope_counts.get("BFP", 0))
            + 0.45 * min(4, fp.raw_epitope_counts.get("YFP", 0))
            + 0.55 * min(3, fp.raw_epitope_counts.get("RFP", 0))
            + 0.20 * min(4, fp.raw_epitope_counts.get("GFP", 0))
            + 0.25 * min(3, fp.raw_epitope_counts.get("CFP", 0))
        )

        task_bonus = 0.0
        if task_terms:
            cand_toks = {t.lower() for t in _INFLATE_WORD_RX.findall(name + " " + ev.signature)}
            task_bonus = 1.2 * min(3, len(cand_toks & task_terms))

        res = (
            phi, toks, non_empty_cnt, n_obl, is_formatter, is_dataclass_stub,
            has_io_seam, cand_has_raise, is_private_helper, has_fraction,
            active_tags, fluor_weight, task_bonus,
        )
        static_score_cache[cand_id] = res
        return res

    def _score_candidate(
        cand_id: str,
        parents: Sequence[tuple[str, str]],
        hop: int,
    ) -> tuple[float, float, int, tuple[str, ...], tuple[str, ...], str]:
        ev = ev_by_id[cand_id]
        (
            phi, toks, non_empty_cnt, n_obl, is_formatter, is_dataclass_stub,
            has_io_seam, cand_has_raise, is_private_helper, has_fraction,
            active_tags, fluor_weight, task_bonus,
        ) = _get_static_score(cand_id)

        # Next-layer wire-frame seams visible from this candidate (crystal mesh plane!)
        nxt_seams = tuple(
            dict.fromkeys(
                cid for cid, _ in out_edges.get(cand_id, ()) if cid in ev_by_id and cid not in admitted
            )
        )

        # CLASH: seam tension across parent <-> candidate boundary
        cross_file = any(ev_by_id[pid].path != ev.path for pid, _ in parents)
        parent_has_except = any(_parent_has_except(pid) for pid, _ in parents)
        exception_seam = 1.5 if (parent_has_except and (cand_has_raise or has_io_seam)) else 0.0
        io_bonus = 1.4 if has_io_seam else 0.0

        # Distinguish private short scalar helpers (_finite_float) from public domain formulas (gorkov_contrast_factor)
        if (
            is_private_helper
            and non_empty_cnt <= 12
            and not cross_file
            and not has_io_seam
            and n_obl <= 3
            and not has_fraction
        ):
            helper_scale = 0.25
        else:
            helper_scale = 1.0

        # Wire-frame bridge bonus: if next-layer mesh connects to a cross-file seam, surface the bridge!
        next_cross = any(ev_by_id[ns].path != ev.path for ns in nxt_seams)
        bridge_bonus = 0.55 if (hop < hops_cap and next_cross) else 0.0

        base_seam = (1.8 if cross_file else 1.0) * (1.0 + 0.35 * (len(parents) - 1))
        seam_tension = (
            (base_seam + exception_seam + io_bonus + fluor_weight + task_bonus + bridge_bonus)
            * (0.78 ** (hop - 1))
            * helper_scale
        )
        if is_formatter or is_dataclass_stub:
            seam_tension *= 0.2

        reason = ",".join(dict.fromkeys(r for _, r in parents))
        if exception_seam > 0.0:
            reason += "+exc_seam"
        if has_io_seam:
            reason += "+io_seam"
        if cross_file:
            reason += "+cross_file"
        return phi, seam_tension, toks, active_tags, nxt_seams, reason

    def _build_frontier() -> dict[str, list[tuple[str, str]]]:
        fr: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for aid in sorted(admitted):
            h = hop_map[aid]
            if h >= hops_cap:
                continue
            for cid, rsn in out_edges.get(aid, ()):
                if cid not in admitted and cid not in ejected_ids and cid in ev_by_id:
                    fr[cid].append((aid, rsn))
            if include_callers:
                for cid, rsn in in_edges.get(aid, ()):
                    if cid not in admitted and cid not in ejected_ids and cid in ev_by_id:
                        fr[cid].append((aid, rsn))
        return fr

    delta_used = 0
    ejected_ids: set[str] = set()  # Strictly intrinsic ANTINODEs (phi <= 0); below_pawl stays reconsiderable!
    sliced_ids: list[str] = []
    inflated_ids: list[str] = []
    initial_tension = 0.0
    final_tension = 0.0
    delta_g = -1.0
    quench_reason = "QUENCH_SELF_CONTAINED"
    steps_executed = 0

    # Iterative Wire-Frame-Gated Furnace Inflation Loop
    while steps_executed < steps_cap:
        steps_executed += 1

        frontier = _build_frontier()
        if not frontier:
            final_tension = 0.0
            delta_g = -1.0
            quench_reason = "QUENCH_CLOSED_SEAMS" if (inflated_ids or sliced_ids) else "QUENCH_SELF_CONTAINED"
            break

        # Score frontier and populate the Wire-Frame Mesh Plane BEFORE inflating solid volume!
        nodes: list[tuple[float, float, float, int, str, int, tuple[str, ...], tuple[str, ...], str]] = []
        total_node_tension = 0.0

        for cid, parents in sorted(frontier.items()):
            hop = min(hop_map[pid] for pid, _ in parents) + 1
            phi, tension, toks, tags, nxt_seams, rsn = _score_candidate(cid, parents, hop)
            ev = ev_by_id[cid]
            _, _, st, en, _ = _get_span(cid)

            if phi <= 0.0:
                ejected_ids.add(cid)
                mesh_by_id[cid] = WireframeNode(
                    event_id=cid, path=ev.path, start_line=st, end_line=en, hop=hop,
                    tokens=toks, signature=ev.signature, state="EJECTED_ANTINODE",
                    gorkov_phi=phi, seam_tension=tension, next_layer_seams=nxt_seams,
                    fluor_tags=tags, reason=f"antinode({rsn})",
                )
                continue

            if tension < min_t:
                # Keep out of `ejected_ids` so additional admitted parents can raise its tension later!
                mesh_by_id[cid] = WireframeNode(
                    event_id=cid, path=ev.path, start_line=st, end_line=en, hop=hop,
                    tokens=toks, signature=ev.signature, state="MESH_ONLY",
                    gorkov_phi=phi, seam_tension=tension, next_layer_seams=nxt_seams,
                    fluor_tags=tags, reason=f"below_pawl({rsn})",
                )
                continue

            total_node_tension += tension
            # Effective cost for utility ranking recognizes monolith slicing cap!
            eff_toks = min(toks, slice_cap) if toks > single_cap else toks
            util = tension / (1.0 + math.log2(max(2.0, eff_toks / 40.0)))
            nodes.append((util, tension, phi, toks, cid, hop, tags, nxt_seams, rsn))
            mesh_by_id[cid] = WireframeNode(
                event_id=cid, path=ev.path, start_line=st, end_line=en, hop=hop,
                tokens=toks, signature=ev.signature, state="MESH_ONLY",
                gorkov_phi=phi, seam_tension=tension, next_layer_seams=nxt_seams,
                fluor_tags=tags, reason=rsn,
            )

        if steps_executed == 1:
            initial_tension = total_node_tension
        final_tension = total_node_tension

        if not nodes:
            delta_g = -max(0.5, 1.0 - (delta_used / max(1, delta_budget)) if delta_budget > 0 else 1.0)
            quench_reason = "QUENCH_SELF_CONTAINED" if not (inflated_ids or sliced_ids) else "QUENCH_PAWL_CONVERGED"
            break

        if delta_budget == 0:
            delta_g = -1.0
            quench_reason = "QUENCH_BUDGET_CAP"
            break

        # RATCHET: pick highest utility-per-token NODE; monoliths (> single_cap or > remaining) get wire-frame sliced!
        nodes.sort(key=lambda t: (-t[0], -t[1], t[4]))
        admitted_this_step = False

        for util, tension, phi, toks, cid, hop, tags, nxt_seams, rsn in nodes:
            remaining = delta_budget - delta_used
            if remaining <= 0:
                break
            ev = ev_by_id[cid]
            blines, body, st, en, _ = _get_span(cid)
            nl = newline_by_path.get(ev.path, "\n")
            cp = comment_prefix_by_path.get(ev.path, "#")
            excl_rel = _overlapping_excluded_rel(ev.path, st, en)

            # If this span is empty, skip without admitting; if completely covered by an enclosing span, mark covered!
            if not blines:
                continue
            if len(excl_rel) >= len(blines):
                admitted.add(cid)
                hop_map[cid] = hop
                continue

            if not excl_rel and toks <= single_cap and toks <= remaining:
                # Full solid inflation inside the wire-frame plane
                admitted.add(cid)
                hop_map[cid] = hop
                inflated_ids.append(cid)
                delta_used += toks
                spans_out.append(
                    InflatedSpan(
                        event_id=cid, path=ev.path, start_line=st, end_line=en,
                        role="INFLATED_FULL", hop=hop, tokens=toks, is_slice=False,
                        line_ranges=((st, en),), text=body, gorkov_phi=phi,
                        seam_tension=tension, fluor_tags=tags, reason=rsn,
                    )
                )
                mesh_by_id[cid] = WireframeNode(
                    event_id=cid, path=ev.path, start_line=st, end_line=en, hop=hop,
                    tokens=toks, signature=ev.signature, state="INFLATED_FULL",
                    gorkov_phi=phi, seam_tension=tension, next_layer_seams=nxt_seams,
                    fluor_tags=tags, reason=rsn,
                )
                _mark_covered_children(ev.path, ((st, en),), hop)
                admitted_this_step = True
            else:
                # Monolith, tight-budget, or partially overlapping parent -> Wire-Frame Hot Sub-Span Slicing!
                target_slice_budget = min(remaining, slice_cap)
                if target_slice_budget < 8:
                    continue
                seam_short = [_inflate_short_name(ev_by_id[ns]) for ns in nxt_seams if ns in ev_by_id]
                raw_blines = raw_lines_by_path.get(ev.path, [])[st - 1 : en]
                sl_text, sl_ranges, sl_toks = _slice_monolith_span(
                    blines, st, max_slice_tokens=target_slice_budget,
                    seam_names=seam_short, task_terms=task_terms,
                    newline=nl, comment_prefix=cp, excluded_rel_lines=excl_rel,
                    raw_body_lines=raw_blines,
                )
                if not sl_text or sl_toks <= 0 or sl_toks > target_slice_budget or sl_toks > remaining:
                    continue
                admitted.add(cid)
                hop_map[cid] = hop
                sliced_ids.append(cid)
                delta_used += sl_toks
                sl_reason = f"dedup_slice({rsn})" if excl_rel else f"monolith_slice({rsn})"
                spans_out.append(
                    InflatedSpan(
                        event_id=cid, path=ev.path, start_line=st, end_line=en,
                        role="INFLATED_SLICE", hop=hop, tokens=sl_toks, is_slice=True,
                        line_ranges=sl_ranges, text=sl_text, gorkov_phi=phi,
                        seam_tension=tension, fluor_tags=tags, reason=sl_reason,
                    )
                )
                mesh_by_id[cid] = WireframeNode(
                    event_id=cid, path=ev.path, start_line=st, end_line=en, hop=hop,
                    tokens=toks, signature=ev.signature, state="INFLATED_SLICE",
                    gorkov_phi=phi, seam_tension=tension, next_layer_seams=nxt_seams,
                    fluor_tags=tags, reason=sl_reason,
                )
                _mark_covered_children(ev.path, sl_ranges, hop)
                admitted_this_step = True

            if admitted_this_step:
                # Attach next-layer (hop + 1) skeleton anchors onto the wire-frame mesh plane (never solid!)
                if hop >= hops_cap:
                    for ns in nxt_seams:
                        if ns not in mesh_by_id and ns not in admitted and ns in ev_by_id:
                            nev = ev_by_id[ns]
                            _, _, nst, nen, ntok = _get_span(ns)
                            mesh_by_id[ns] = WireframeNode(
                                event_id=ns, path=nev.path, start_line=nst, end_line=nen,
                                hop=hop + 1, tokens=ntok, signature=nev.signature,
                                state="MESH_ONLY", gorkov_phi=0.0, seam_tension=0.0,
                                next_layer_seams=(), fluor_tags=(), reason="next_layer_wireframe",
                            )
                budget_frac = delta_used / max(1, delta_budget)
                rem_tension = max(0.0, total_node_tension - tension)
                delta_g = rem_tension - 3.5 * budget_frac
                if hop >= hops_cap and delta_g < 0.0 and rem_tension < min_t:
                    final_tension = rem_tension
                    quench_reason = "QUENCH_GIBBS_CONVERGED"
                break

        if not admitted_this_step:
            delta_g = -(delta_used / max(1, delta_budget))
            quench_reason = "QUENCH_BUDGET_CAP"
            break
        if quench_reason == "QUENCH_GIBBS_CONVERGED":
            break
    else:
        # Verify whether the final step actually closed all remaining seams before labeling QUENCH_STEP_CAP!
        post_frontier = _build_frontier()
        if not post_frontier:
            final_tension = 0.0
            delta_g = -1.0
            quench_reason = "QUENCH_CLOSED_SEAMS"
        else:
            rem_post_tension = 0.0
            rem_eligible = 0
            for cid, parents in sorted(post_frontier.items()):
                hop = min(hop_map[pid] for pid, _ in parents) + 1
                phi, tension, toks, tags, nxt_seams, rsn = _score_candidate(cid, parents, hop)
                ev = ev_by_id[cid]
                _, _, st, en, _ = _get_span(cid)
                if phi <= 0.0:
                    mesh_by_id[cid] = WireframeNode(
                        event_id=cid, path=ev.path, start_line=st, end_line=en, hop=hop,
                        tokens=toks, signature=ev.signature, state="EJECTED_ANTINODE",
                        gorkov_phi=phi, seam_tension=tension, next_layer_seams=nxt_seams,
                        fluor_tags=tags, reason=f"antinode({rsn})",
                    )
                    continue
                if tension < min_t:
                    mesh_by_id[cid] = WireframeNode(
                        event_id=cid, path=ev.path, start_line=st, end_line=en, hop=hop,
                        tokens=toks, signature=ev.signature, state="MESH_ONLY",
                        gorkov_phi=phi, seam_tension=tension, next_layer_seams=nxt_seams,
                        fluor_tags=tags, reason=f"below_pawl({rsn})",
                    )
                    continue
                rem_eligible += 1
                rem_post_tension += tension
                mesh_by_id[cid] = WireframeNode(
                    event_id=cid, path=ev.path, start_line=st, end_line=en, hop=hop,
                    tokens=toks, signature=ev.signature, state="MESH_ONLY",
                    gorkov_phi=phi, seam_tension=tension, next_layer_seams=nxt_seams,
                    fluor_tags=tags, reason=rsn,
                )
            final_tension = rem_post_tension
            if rem_eligible == 0:
                delta_g = -1.0
                quench_reason = "QUENCH_PAWL_CONVERGED"
            else:
                quench_reason = "QUENCH_STEP_CAP"

    ordered_mesh = tuple(
        sorted(mesh_by_id.values(), key=lambda w: (w.hop, w.state != "PINNED", -w.seam_tension, w.event_id))
    )
    mesh_only = tuple(w.event_id for w in ordered_mesh if w.state == "MESH_ONLY")
    ejected_anti = tuple(w.event_id for w in ordered_mesh if w.state == "EJECTED_ANTINODE")
    lobe_non_seed = sum(1 for w in ordered_mesh if w.state != "PINNED")
    solid_n = len(inflated_ids) + len(sliced_ids)
    neg_ratio = (
        max(0.0, min(1.0, 1.0 - (solid_n / lobe_non_seed)))
        if lobe_non_seed > 0
        else 1.0
    )
    comp_cnt = sum(1 for sid_ad in (*inflated_ids, *sliced_ids) if out_edges.get(sid_ad))
    prime_cnt = solid_n - comp_cnt
    res_twins: tuple[ResonantTwin, ...] = ()
    if include_resonance:
        res_twins = build_prime_lobe_index(events, sources_by_path).find_resonant_twins(
            pinned_ids,
            min_cosine=res_thr,
            max_results=max_res,
            exclude_lobe_hops=max(1, hops_cap),
        )

    return InflationReport(
        seed_ids=tuple(pinned_ids),
        missing_seed_ids=tuple(missing_seeds),
        inflated_ids=tuple(inflated_ids),
        sliced_ids=tuple(sliced_ids),
        mesh_only_ids=mesh_only,
        ejected_antinode_ids=ejected_anti,
        spans=tuple(spans_out),
        wireframe_mesh=ordered_mesh,
        seed_tokens=seed_tokens,
        delta_tokens=delta_used,
        total_tokens=seed_tokens + delta_used,
        delta_budget_tokens=delta_budget,
        max_hops=hops_cap,
        steps_executed=steps_executed,
        max_steps=steps_cap,
        initial_tension=initial_tension,
        final_tension=final_tension,
        delta_g_final=delta_g,
        quench_reason=quench_reason,
        mode="tension",
        knob=1.0,
        negative_space_ratio=neg_ratio,
        composites_admitted=comp_cnt,
        primes_admitted=prime_cnt,
        resonant_twins=res_twins,
    )


# ---------------------------------------------------------------------------
# 5b. Bounded-Plasma Prime-Lobe Index & Space/Time Spectrum Expansion (v0.18.0)
# ---------------------------------------------------------------------------


class PrimeLobeIndex:
    """Pre-condensed spinning-core index combining cross-file AST seams, Gor'kov acoustic
    stiffness (`Phi`), eigen-prime signatures, Aufbau shell layering, and rare-prime IDF
    chord resonance.

    Build ONCE per codebase snapshot via `build_prime_lobe_index(events, sources_by_path)`
    and issue amortized sub-millisecond `expand_lobe(..., knob=...)` or `find_resonant_twins(...)`
    queries across any seed set.
    """

    def __init__(self, events: Sequence[Any], sources_by_path: Mapping[str, str]) -> None:
        from prism.skeleton import estimate_tokens, extract_ast_seam_edges, split_source_lines
        from prism.thermo import compute_information_profile

        if isinstance(events, (str, bytes, bytearray)) or not isinstance(events, Sequence):
            raise ValueError("events must be a sequence of SkeletonEvent objects")
        if not isinstance(sources_by_path, Mapping):
            raise ValueError("sources_by_path must be a mapping of path -> source text")

        self._ev_by_id: dict[str, Any] = {e.event_id: e for e in events}
        self._events_by_path: dict[str, list[Any]] = defaultdict(list)
        self._suffix_matches: dict[str, list[Any]] = defaultdict(list)
        for e in events:
            self._events_by_path[e.path].append(e)
            if e.event_id.startswith(e.path):
                suf = e.event_id[len(e.path) :]
                if suf:
                    self._suffix_matches[suf].append(e)

        self._lines_by_path: dict[str, list[str]] = {
            p: split_source_lines(src) for p, src in sources_by_path.items()
        }
        self._raw_lines_by_path: dict[str, list[str]] = {
            p: src.splitlines(keepends=True) for p, src in sources_by_path.items()
        }
        self._newline_by_path: dict[str, str] = {
            p: ("\r\n" if "\r\n" in src else "\n") for p, src in sources_by_path.items()
        }
        self._comment_prefix_by_path: dict[str, str] = {
            p: ("#" if _inflate_lang_family(p) in ("python", "ruby") else "//")
            for p in sources_by_path
        }

        self._out_edges, self._in_edges = extract_ast_seam_edges(events, sources_by_path)
        self._out_reason: dict[tuple[str, str], str] = {}
        for src_id, edges in self._out_edges.items():
            for dst_id, rsn in edges:
                self._out_reason.setdefault((src_id, dst_id), rsn)

        self._span_cache: dict[str, tuple[list[str], str, int, int, int]] = {}
        self._phi: dict[str, float] = {}
        self._has_io_or_raise: dict[str, bool] = {}
        self._is_tiny_priv_guard: dict[str, bool] = {}
        self._self_prime_id: dict[str, int] = {}
        self._df_prime: Counter[int] = Counter()

        next_pid = 1
        for ev in events:
            eid = ev.event_id
            flines = self._lines_by_path.get(ev.path, [])
            raw_flines = self._raw_lines_by_path.get(ev.path, [])
            st, en = _inflate_span_bounds(ev, self._events_by_path, len(flines))
            blines = flines[st - 1 : en]
            raw_blines = raw_flines[st - 1 : en]
            if raw_blines and len(raw_blines) == len(blines):
                body = _join_raw_span_lines(raw_blines)
            else:
                nl = self._newline_by_path.get(ev.path, "\n")
                body = nl.join(blines)
            toks = max(1, estimate_tokens(body)) if body else 0
            self._span_cache[eid] = (blines, body, st, en, toks)

            name = _inflate_short_name(ev)
            non_empty = sum(1 for ln in blines if ln.strip() and not ln.strip().startswith("#"))
            prof = compute_information_profile(body)
            n_obl = len(_INFLATE_OBLIGATION_RX.findall(body))
            is_fmt = bool(_INFLATE_FORMATTER_RX.match(name))
            is_dto = (
                getattr(ev, "kind", "") == "class"
                and "@dataclass" in body
                and "def " not in body.replace("def to_dict", "")
            )
            beta_p = max(0.08, 1.0 - float(prof.kolmogorov_ratio))
            logic_boost = min(0.55, 0.08 * n_obl + (0.15 if non_empty >= 15 else 0.0))
            rho_p = max(0.15, 0.45 + 1.05 * float(prof.surprise_density) + logic_boost)
            if is_fmt or is_dto:
                beta_p = max(0.85, min(1.0, beta_p + 0.35))
                rho_p = min(0.75, max(0.15, rho_p - 0.35))
            phi = gorkov_contrast_factor(rho_p, beta_p, rho_0=1.0, beta_0=0.65)
            self._phi[eid] = phi

            has_io = bool(_INFLATE_IO_SEAM_RX.search(body))
            has_raise = bool(re.search(r"\b(?:raise|fsum|OverflowError|ValueError|OSError)\b", body))
            self._has_io_or_raise[eid] = has_io or has_raise

            is_priv = name.startswith("_") and not name.startswith("__")
            tiny_priv = (
                is_priv and non_empty <= 12 and not has_io and n_obl <= 3 and "Fraction" not in body
            )
            self._is_tiny_priv_guard[eid] = tiny_priv

            if phi > 0.0 and not tiny_priv:
                self._self_prime_id[eid] = next_pid
                next_pid += 1
            else:
                self._self_prime_id[eid] = 0

        # Direct stiff callees & callers + Depth-1 / Depth-2 cross-file prime patterns
        self._stiff_callees: dict[str, tuple[str, ...]] = {}
        self._stiff_callers: dict[str, tuple[str, ...]] = {}
        self._is_composite: dict[str, bool] = {}
        self._pattern_d1: dict[str, frozenset[int]] = {}
        self._pattern_d2: dict[str, frozenset[int]] = {}

        for eid in self._ev_by_id:
            sc = tuple(
                dict.fromkeys(
                    d for d, _ in self._out_edges.get(eid, ())
                    if d in self._ev_by_id and self._self_prime_id.get(d, 0) > 0
                )
            )
            self._stiff_callees[eid] = sc
            self._stiff_callers[eid] = tuple(
                dict.fromkeys(
                    s for s, _ in self._in_edges.get(eid, ())
                    if s in self._ev_by_id and self._self_prime_id.get(s, 0) > 0
                )
            )
            self._is_composite[eid] = len(sc) > 0
            sp = self._self_prime_id[eid]
            d1_atoms: set[int] = {sp} if sp > 0 else set()
            for c1 in sc:
                d1_atoms.add(self._self_prime_id[c1])
            self._pattern_d1[eid] = frozenset(d1_atoms)

        for eid in self._ev_by_id:
            d2_atoms = set(self._pattern_d1[eid])
            for c1 in self._stiff_callees[eid]:
                d2_atoms |= self._pattern_d1[c1]
            self._pattern_d2[eid] = frozenset(d2_atoms)
            for pid in d2_atoms:
                self._df_prime[pid] += 1

        self._total_nodes = max(1, len(self._ev_by_id))
        self._idf_cache: dict[int, float] = {
            pid: math.log((self._total_nodes + 1.0) / (df + 1.0)) + 1.0
            for pid, df in self._df_prime.items()
        }
        self._pattern_norm: dict[str, float] = {
            eid: math.sqrt(sum(self._idf_cache.get(p, 1.0) ** 2 for p in pat))
            for eid, pat in self._pattern_d2.items()
        }

    def stats(self) -> dict[str, Any]:
        """Return JSON-safe summary metrics of the condensed Prime-Lobe Index."""
        stiff_n = sum(1 for v in self._self_prime_id.values() if v > 0)
        comp_n = sum(1 for eid, is_c in self._is_composite.items() if is_c and self._self_prime_id.get(eid, 0) > 0)
        anti_n = sum(1 for phi in self._phi.values() if phi <= 0.0)
        return {
            "total_events": len(self._ev_by_id),
            "total_files": len(self._lines_by_path),
            "stiff_primes": stiff_n,
            "stiff_composites": comp_n,
            "stiff_leaves": max(0, stiff_n - comp_n),
            "antinode_events": anti_n,
        }

    def _resolve_seeds(self, seed_ids: Sequence[str]) -> tuple[list[str], list[str]]:
        if isinstance(seed_ids, (str, bytes, bytearray)) or not isinstance(seed_ids, Sequence) or not seed_ids:
            raise ValueError("seed_ids must be a non-empty sequence of event_id strings")
        if any(not isinstance(s, str) or not s.strip() for s in seed_ids):
            raise ValueError("seed_ids must contain only non-empty strings")
        pinned: list[str] = []
        missing: list[str] = []
        seen: set[str] = set()
        for raw_sid in seed_ids:
            ev = self._ev_by_id.get(raw_sid)
            if ev is None and raw_sid in self._suffix_matches and len(self._suffix_matches[raw_sid]) == 1:
                ev = self._suffix_matches[raw_sid][0]
            if ev is None or ev.path not in self._lines_by_path:
                missing.append(raw_sid)
                continue
            if ev.event_id not in seen:
                seen.add(ev.event_id)
                pinned.append(ev.event_id)
        if not pinned:
            raise ValueError(f"none of seed_ids resolved in events/sources_by_path: {list(seed_ids)!r}")
        return pinned, missing

    def find_resonant_twins(
        self,
        seed_ids: Sequence[str],
        *,
        min_cosine: float = 0.35,
        max_results: int = 8,
        exclude_lobe_hops: int = 2,
    ) -> tuple[ResonantTwin, ...]:
        """Project the Core's rare-prime chord across the codebase via IDF-weighted cosine
        similarity to find distant structural twins with zero direct call edge."""
        min_cos = _finite_float(min_cosine, label="min_cosine")
        if not (0.0 < min_cos <= 1.0):
            raise ValueError("min_cosine must be in (0, 1]")
        max_res = _strict_int(max_results, label="max_results")
        if max_res < 0 or max_res > 64:
            raise ValueError("max_results must be in [0, 64]")
        excl_hops = _strict_int(exclude_lobe_hops, label="exclude_lobe_hops")
        if excl_hops < 0 or excl_hops > 6:
            raise ValueError("exclude_lobe_hops must be in [0, 6]")

        pinned, _ = self._resolve_seeds(seed_ids)
        if max_res == 0:
            return ()

        core_pat: set[int] = set()
        for sid in pinned:
            core_pat |= self._pattern_d2.get(sid, frozenset())
        if not core_pat:
            return ()

        # Exclude seeds, any nested members strictly inside a pinned seed's span, AND both
        # outgoing callees (`_out_edges`) and incoming callers (`_in_edges`) within `exclude_lobe_hops`!
        excluded: set[str] = set(pinned)
        for sid in pinned:
            sev = self._ev_by_id[sid]
            _, _, sst, sen, _ = self._span_cache[sid]
            for other in self._events_by_path.get(sev.path, ()):
                oid = other.event_id
                if oid in excluded:
                    continue
                _, _, ost, oen, _ = self._span_cache[oid]
                if sst <= ost and oen <= sen:
                    excluded.add(oid)

        frontier = set(excluded)
        for _ in range(excl_hops):
            nxt: set[str] = set()
            for cur in frontier:
                for dst, _ in self._out_edges.get(cur, ()):
                    if dst in self._ev_by_id and dst not in excluded:
                        excluded.add(dst)
                        nxt.add(dst)
                for src, _ in self._in_edges.get(cur, ()):
                    if src in self._ev_by_id and src not in excluded:
                        excluded.add(src)
                        nxt.add(src)
            if not nxt:
                break
            frontier = nxt

        core_norm = math.sqrt(sum(self._idf_cache.get(p, 1.0) ** 2 for p in core_pat))
        if core_norm <= 0.0:
            return ()

        hits: list[ResonantTwin] = []
        for eid, pat in sorted(self._pattern_d2.items()):
            if eid in excluded or not pat or self._self_prime_id.get(eid, 0) == 0:
                continue
            inter = core_pat & pat
            if not inter:
                continue
            enorm = self._pattern_norm.get(eid, 0.0)
            if enorm <= 0.0:
                continue
            dot = sum(self._idf_cache.get(p, 1.0) ** 2 for p in inter)
            cos = max(0.0, min(1.0, dot / (core_norm * enorm)))
            if cos >= min_cos:
                ev = self._ev_by_id[eid]
                _, _, st, en, toks = self._span_cache[eid]
                hits.append(
                    ResonantTwin(
                        event_id=eid,
                        path=ev.path,
                        start_line=st,
                        end_line=en,
                        resonance_score=round(cos, 6),
                        shared_primes=len(inter),
                        tokens=toks,
                        signature=ev.signature,
                    )
                )
        hits.sort(key=lambda t: (-t.resonance_score, -t.shared_primes, t.event_id))
        return tuple(hits[:max_res])

    def expand_lobe(
        self,
        seed_ids: Sequence[str],
        *,
        delta_budget_tokens: int = 2400,
        knob: float = 0.5,
        max_hops: int = 2,
        max_steps: int = 16,
        max_single_span_tokens: int = 1200,
        max_slice_tokens: int = 550,
        task: str = "",
        include_callers: bool = False,
        include_resonance: bool = False,
        resonance_threshold: float = 0.35,
        max_resonance: int = 5,
    ) -> InflationReport:
        """Grow the minimum sum of Primes & Composites from the spinning Core into its
        ellipsoidal Roche Lobe, controlled by the space/time spectrum `knob` in `[0.0, 1.0]`:

          - `knob = 0.0`: Space-constrained minimum Prime+Composite cover (maximum negative space).
          - `knob = 0.5`: Balanced Aufbau shell order + thin cross-file `L1` wrapper fission.
          - `knob = 1.0`: Max-recall full Depth-`max_hops` pattern fission inside the lobe.
        """
        delta_budget = _strict_int(delta_budget_tokens, label="delta_budget_tokens")
        if delta_budget < 0 or delta_budget > 1_000_000:
            raise ValueError("delta_budget_tokens must be in [0, 1_000_000]")
        k = _finite_float(knob, label="knob")
        if not (0.0 <= k <= 1.0):
            raise ValueError("knob must be a finite float in [0.0, 1.0]")
        hops_cap = _strict_int(max_hops, label="max_hops")
        if hops_cap < 0 or hops_cap > 6:
            raise ValueError("max_hops must be in [0, 6]")
        steps_cap = _strict_int(max_steps, label="max_steps")
        if steps_cap < 1 or steps_cap > 256:
            raise ValueError("max_steps must be in [1, 256]")
        single_cap = _strict_int(max_single_span_tokens, label="max_single_span_tokens")
        if single_cap < 32:
            raise ValueError("max_single_span_tokens must be >= 32")
        slice_cap = _strict_int(max_slice_tokens, label="max_slice_tokens")
        if slice_cap < 32:
            raise ValueError("max_slice_tokens must be >= 32")
        if not isinstance(task, str):
            raise ValueError("task must be str")
        if not isinstance(include_callers, bool):
            raise ValueError("include_callers must be bool")
        if not isinstance(include_resonance, bool):
            raise ValueError("include_resonance must be bool")
        res_thr = _finite_float(resonance_threshold, label="resonance_threshold")
        if not (0.0 < res_thr <= 1.0):
            raise ValueError("resonance_threshold must be in (0, 1]")
        max_res = _strict_int(max_resonance, label="max_resonance")
        if max_res < 0 or max_res > 64:
            raise ValueError("max_resonance must be in [0, 64]")

        pinned_ids, missing_seeds = self._resolve_seeds(seed_ids)
        task_terms = {t.lower() for t in _INFLATE_WORD_RX.findall(task)} if task.strip() else set()
        seed_paths = {self._ev_by_id[sid].path for sid in pinned_ids}

        admitted: set[str] = set(pinned_ids)
        hop_map: dict[str, int] = {sid: 0 for sid in pinned_ids}
        spans_out: list[InflatedSpan] = []
        mesh_by_id: dict[str, WireframeNode] = {}
        admitted_full_intervals: dict[str, list[tuple[int, int]]] = defaultdict(list)
        seed_tokens = 0

        def _mark_covered_children(path: str, ranges: Sequence[tuple[int, int]], hop: int) -> list[str]:
            if not ranges:
                return []
            newly_covered: list[str] = []
            for a, b in ranges:
                admitted_full_intervals[path].append((a, b))
            for other in self._events_by_path.get(path, ()):
                oid = other.event_id
                if oid in admitted:
                    continue
                oblines, _, ost, oen, _ = self._span_cache[oid]
                if oblines and len(_overlapping_excluded_rel(path, ost, oen)) >= len(oblines):
                    admitted.add(oid)
                    hop_map[oid] = hop
                    newly_covered.append(oid)
            return newly_covered

        def _overlapping_excluded_rel(path: str, st: int, en: int) -> set[int]:
            excl: set[int] = set()
            for a, b in admitted_full_intervals.get(path, ()):
                ov_a = max(st, a)
                ov_b = min(en, b)
                if ov_a <= ov_b:
                    for abs_ln in range(ov_a, ov_b + 1):
                        excl.add(abs_ln - st)
            return excl

        # 1) PIN(Core): lock seeds as cold immutable crystal core (dedup overlapping seeds like ::C + ::C.f!)
        seed_emit_order = sorted(
            pinned_ids,
            key=lambda sid: (
                -(self._span_cache[sid][3] - self._span_cache[sid][2]),
                pinned_ids.index(sid),
            ),
        )
        for sid in seed_emit_order:
            ev = self._ev_by_id[sid]
            blines, text, st, en, toks = self._span_cache[sid]
            nxt_seams = tuple(dict.fromkeys(cid for cid, _ in self._out_edges.get(sid, ()) if cid in self._ev_by_id))
            excl_seed = _overlapping_excluded_rel(ev.path, st, en)
            if blines and len(excl_seed) >= len(blines):
                mesh_by_id[sid] = WireframeNode(
                    event_id=sid, path=ev.path, start_line=st, end_line=en,
                    hop=0, tokens=toks, signature=ev.signature, state="PINNED",
                    gorkov_phi=0.0, seam_tension=0.0, next_layer_seams=nxt_seams,
                    fluor_tags=(), reason="pinned_seed_covered",
                )
                continue
            if blines and excl_seed:
                raw_blines = self._raw_lines_by_path.get(ev.path, [])[st - 1 : en]
                nl = self._newline_by_path.get(ev.path, "\n")
                cp = self._comment_prefix_by_path.get(ev.path, "#")
                d_text, d_ranges, d_toks = _dedup_partial_seed_span(
                    blines, raw_blines, st, excl_seed, newline=nl, comment_prefix=cp
                )
                seed_tokens += d_toks
                spans_out.append(
                    InflatedSpan(
                        event_id=sid, path=ev.path, start_line=st, end_line=en,
                        role="PIN_SEED", hop=0, tokens=d_toks, is_slice=True,
                        line_ranges=d_ranges, text=d_text, gorkov_phi=0.0,
                        seam_tension=0.0, fluor_tags=(), reason="pinned_seed_dedup",
                    )
                )
                mesh_by_id[sid] = WireframeNode(
                    event_id=sid, path=ev.path, start_line=st, end_line=en,
                    hop=0, tokens=toks, signature=ev.signature, state="PINNED",
                    gorkov_phi=0.0, seam_tension=0.0, next_layer_seams=nxt_seams,
                    fluor_tags=(), reason="pinned_seed_dedup",
                )
                _mark_covered_children(ev.path, d_ranges, 0)
                continue
            seed_tokens += toks
            spans_out.append(
                InflatedSpan(
                    event_id=sid, path=ev.path, start_line=st, end_line=en,
                    role="PIN_SEED", hop=0, tokens=toks, is_slice=False,
                    line_ranges=((st, en),), text=text, gorkov_phi=0.0,
                    seam_tension=0.0, fluor_tags=(), reason="pinned_seed",
                )
            )
            mesh_by_id[sid] = WireframeNode(
                event_id=sid, path=ev.path, start_line=st, end_line=en,
                hop=0, tokens=toks, signature=ev.signature, state="PINNED",
                gorkov_phi=0.0, seam_tension=0.0, next_layer_seams=nxt_seams,
                fluor_tags=(), reason="pinned_seed",
            )
            _mark_covered_children(ev.path, ((st, en),), 0)

        # 2) Build discrete ellipsoidal Roche Lobe shells 1..hops_cap from all covered core nodes
        lobe_hop: dict[str, int] = {}
        lobe_parent_reason: dict[str, str] = {}
        raw_lobe_nodes: set[str] = set()
        frontier_ids: list[str] = sorted(admitted)

        for cur_hop in range(1, hops_cap + 1):
            next_frontier: list[str] = []
            for src_id in frontier_ids:
                nbrs: list[tuple[str, str]] = list(self._out_edges.get(src_id, ()))
                if include_callers:
                    nbrs.extend(self._in_edges.get(src_id, ()))
                for dst_id, rsn in nbrs:
                    if dst_id not in self._ev_by_id or dst_id in admitted:
                        continue
                    raw_lobe_nodes.add(dst_id)
                    if dst_id in lobe_hop:
                        continue
                    lobe_hop[dst_id] = cur_hop
                    lobe_parent_reason[dst_id] = rsn
                    ev = self._ev_by_id[dst_id]
                    _, _, st, en, toks = self._span_cache[dst_id]
                    phi = self._phi[dst_id]
                    nxt_s = tuple(
                        dict.fromkeys(
                            c for c, _ in self._out_edges.get(dst_id, ())
                            if c in self._ev_by_id and c not in admitted
                        )
                    )
                    if phi <= 0.0:
                        mesh_by_id[dst_id] = WireframeNode(
                            event_id=dst_id, path=ev.path, start_line=st, end_line=en,
                            hop=cur_hop, tokens=toks, signature=ev.signature,
                            state="EJECTED_ANTINODE", gorkov_phi=phi, seam_tension=0.0,
                            next_layer_seams=nxt_s, fluor_tags=(), reason=f"antinode({rsn})",
                        )
                    elif self._self_prime_id.get(dst_id, 0) == 0:
                        mesh_by_id[dst_id] = WireframeNode(
                            event_id=dst_id, path=ev.path, start_line=st, end_line=en,
                            hop=cur_hop, tokens=toks, signature=ev.signature,
                            state="MESH_ONLY", gorkov_phi=phi, seam_tension=0.0,
                            next_layer_seams=nxt_s, fluor_tags=(), reason=f"negative_space_guard({rsn})",
                        )
                    else:
                        mesh_by_id[dst_id] = WireframeNode(
                            event_id=dst_id, path=ev.path, start_line=st, end_line=en,
                            hop=cur_hop, tokens=toks, signature=ev.signature,
                            state="MESH_ONLY", gorkov_phi=phi, seam_tension=0.0,
                            next_layer_seams=nxt_s, fluor_tags=(), reason=rsn,
                        )
                        next_frontier.append(dst_id)
            if not next_frontier:
                break
            frontier_ids = sorted(next_frontier)

        # 3) Derive Core's open prime obligations according to space/time knob k in [0.0, 1.0]
        #    k=0.0 -> Shell-1 direct stiff obligations (minimum Prime+Composite cover, max negative space)
        #    k in (0, 0.8) -> Shell 1 + cross-file / I/O-seam outer shell obligations
        #    k >= 0.8 -> Full stiff prime closure across shells 1..hops_cap
        stiff_lobe: list[str] = sorted(
            [nid for nid, h in lobe_hop.items() if self._self_prime_id.get(nid, 0) > 0],
            key=lambda nid: (lobe_hop[nid], nid),
        )
        target_atoms: set[int] = set()
        for nid in stiff_lobe:
            h = lobe_hop[nid]
            pid = self._self_prime_id[nid]
            if h == 1:
                target_atoms.add(pid)
            elif k > 0.0:
                is_cross = self._ev_by_id[nid].path not in seed_paths
                if k >= 0.8 or is_cross or self._has_io_or_raise[nid]:
                    target_atoms.add(pid)

        res_twins: tuple[ResonantTwin, ...] = ()
        if include_resonance:
            res_twins = self.find_resonant_twins(
                pinned_ids, min_cosine=res_thr, max_results=max_res, exclude_lobe_hops=max(1, hops_cap)
            )

        if not target_atoms:
            ordered_mesh = tuple(
                sorted(mesh_by_id.values(), key=lambda w: (w.hop, w.state != "PINNED", -w.seam_tension, w.event_id))
            )
            return InflationReport(
                seed_ids=tuple(pinned_ids),
                missing_seed_ids=tuple(missing_seeds),
                inflated_ids=(),
                sliced_ids=(),
                mesh_only_ids=tuple(w.event_id for w in ordered_mesh if w.state == "MESH_ONLY"),
                ejected_antinode_ids=tuple(w.event_id for w in ordered_mesh if w.state == "EJECTED_ANTINODE"),
                spans=tuple(spans_out),
                wireframe_mesh=ordered_mesh,
                seed_tokens=seed_tokens,
                delta_tokens=0,
                total_tokens=seed_tokens,
                delta_budget_tokens=delta_budget,
                max_hops=hops_cap,
                steps_executed=0,
                max_steps=steps_cap,
                initial_tension=0.0,
                final_tension=0.0,
                delta_g_final=-1.0,
                quench_reason="EQUILIBRATE_SELF_CONTAINED",
                mode="lobe",
                knob=k,
                negative_space_ratio=1.0,
                composites_admitted=0,
                primes_admitted=0,
                resonant_twins=res_twins,
            )

        cands = [nid for nid in stiff_lobe if lobe_hop[nid] == 1 or k > 0.0]
        cand_atoms: dict[str, set[int]] = {}
        for cid in cands:
            if k == 0.0:
                cand_atoms[cid] = set(self._pattern_d1[cid]) & target_atoms
            elif k < 0.8:
                c_path = self._ev_by_id[cid].path
                absorbed = {self._self_prime_id[cid]}
                for sub in self._stiff_callees.get(cid, ()):
                    if (
                        self._ev_by_id[sub].path == c_path
                        and not self._is_composite[sub]
                        and not self._has_io_or_raise[sub]
                    ):
                        absorbed.add(self._self_prime_id[sub])
                cand_atoms[cid] = absorbed & target_atoms
            else:
                cand_atoms[cid] = {self._self_prime_id[cid]} & target_atoms

        # 4) Grow Minimum Sum of Primes + Composites in Aufbau shell order up to Roche Lobe
        uncovered: set[int] = set(target_atoms)
        initial_tension = float(len(uncovered))
        inflated_ids: list[str] = []
        sliced_ids: list[str] = []
        delta_used = 0
        composites_admitted = 0
        primes_admitted = 0
        steps_executed = 0
        quench_reason = "QUENCH_BUDGET_CAP"

        if delta_budget > 0:
            while uncovered and steps_executed < steps_cap:
                remaining = delta_budget - delta_used
                if remaining <= 0:
                    quench_reason = "QUENCH_BUDGET_CAP"
                    break

                best_choice: tuple[Any, str, set[int], float] | None = None
                for cid in cands:
                    if cid in admitted:
                        continue
                    cov = cand_atoms[cid] & uncovered
                    if not cov:
                        continue
                    ev = self._ev_by_id[cid]
                    blines, _body, st, en, toks = self._span_cache[cid]
                    if not blines:
                        continue
                    excl_rel = _overlapping_excluded_rel(ev.path, st, en)
                    if len(excl_rel) >= len(blines):
                        # Already completely covered by an admitted enclosing span
                        admitted.add(cid)
                        hop_map[cid] = lobe_hop[cid]
                        uncovered -= cov
                        uncovered.discard(self._self_prime_id.get(cid, 0))
                        if cid in mesh_by_id and mesh_by_id[cid].state in ("MESH_ONLY", "EJECTED_ANTINODE"):
                            mw = mesh_by_id[cid]
                            mesh_by_id[cid] = WireframeNode(
                                event_id=mw.event_id, path=mw.path, start_line=mw.start_line,
                                end_line=mw.end_line, hop=mw.hop, tokens=mw.tokens,
                                signature=mw.signature, state="INFLATED_FULL",
                                gorkov_phi=mw.gorkov_phi, seam_tension=mw.seam_tension,
                                next_layer_seams=mw.next_layer_seams, fluor_tags=mw.fluor_tags,
                                reason="covered_by_enclosing_span",
                            )
                        continue

                    eff_cost = min(toks, slice_cap) if (excl_rel or toks > single_cap or toks > remaining) else toks
                    if eff_cost > remaining:
                        if remaining >= 8 and toks > remaining:
                            eff_cost = min(remaining, slice_cap)
                        else:
                            continue

                    h = lobe_hop[cid]
                    is_cross = 1 if ev.path not in seed_paths else 0
                    is_c = 1 if self._is_composite[cid] else 0
                    phi = max(0.05, self._phi[cid])
                    gain = len(cov)
                    seam_w = 1.0 + 0.65 * is_cross + 0.45 * (1 if self._has_io_or_raise[cid] else 0)
                    if task_terms:
                        cand_words = {t.lower() for t in _INFLATE_WORD_RX.findall(_inflate_short_name(ev) + " " + ev.signature)}
                        seam_w += 0.45 * min(3, len(cand_words & task_terms))
                    shell_decay = 0.55 ** (h - 1)
                    score = (gain * seam_w * shell_decay * (1.0 + 0.4 * phi)) / (
                        1.0 + math.log2(max(2.0, eff_cost / 40.0))
                    )
                    if gain >= 2 and is_c:
                        score *= 1.35
                    # Aufbau order: close Shell h before fissioning Shell h+1
                    rank_key = (-h, score, gain, is_c, -eff_cost, cid)
                    if best_choice is None or rank_key > best_choice[0]:
                        best_choice = (rank_key, cid, cov, score)

                if not uncovered:
                    quench_reason = "EQUILIBRATE_EXACT_COVER"
                    break
                if best_choice is None:
                    quench_reason = "QUENCH_BUDGET_CAP"
                    break

                _rk, cid, cov, score = best_choice
                ev = self._ev_by_id[cid]
                blines, body, st, en, toks = self._span_cache[cid]
                h = lobe_hop[cid]
                phi = self._phi[cid]
                rsn = lobe_parent_reason.get(cid, "lobe_seam")
                nxt_seams = tuple(
                    dict.fromkeys(
                        c for c, _ in self._out_edges.get(cid, ())
                        if c in self._ev_by_id and c not in admitted
                    )
                )
                excl_rel = _overlapping_excluded_rel(ev.path, st, en)
                nl = self._newline_by_path.get(ev.path, "\n")
                cp = self._comment_prefix_by_path.get(ev.path, "#")
                kind_tag = "composite" if self._is_composite[cid] else "prime"

                admitted_ok = False
                newly_covered: list[str] = []
                if not excl_rel and toks <= single_cap and toks <= remaining:
                    admitted.add(cid)
                    hop_map[cid] = h
                    inflated_ids.append(cid)
                    delta_used += toks
                    spans_out.append(
                        InflatedSpan(
                            event_id=cid, path=ev.path, start_line=st, end_line=en,
                            role="INFLATED_FULL", hop=h, tokens=toks, is_slice=False,
                            line_ranges=((st, en),), text=body, gorkov_phi=phi,
                            seam_tension=round(score, 6), fluor_tags=(),
                            reason=f"lobe_{kind_tag}({rsn})",
                        )
                    )
                    mesh_by_id[cid] = WireframeNode(
                        event_id=cid, path=ev.path, start_line=st, end_line=en,
                        hop=h, tokens=toks, signature=ev.signature, state="INFLATED_FULL",
                        gorkov_phi=phi, seam_tension=round(score, 6), next_layer_seams=nxt_seams,
                        fluor_tags=(), reason=f"lobe_{kind_tag}({rsn})",
                    )
                    newly_covered = _mark_covered_children(ev.path, ((st, en),), h)
                    admitted_ok = True
                else:
                    target_slice_budget = min(remaining, slice_cap)
                    if target_slice_budget >= 8:
                        seam_short = [_inflate_short_name(self._ev_by_id[ns]) for ns in nxt_seams if ns in self._ev_by_id]
                        raw_blines = self._raw_lines_by_path.get(ev.path, [])[st - 1 : en]
                        sl_text, sl_ranges, sl_toks = _slice_monolith_span(
                            blines, st, max_slice_tokens=target_slice_budget,
                            seam_names=seam_short, task_terms=task_terms,
                            newline=nl, comment_prefix=cp, excluded_rel_lines=excl_rel,
                            raw_body_lines=raw_blines,
                        )
                        if sl_text and 0 < sl_toks <= target_slice_budget and sl_toks <= remaining:
                            admitted.add(cid)
                            hop_map[cid] = h
                            sliced_ids.append(cid)
                            delta_used += sl_toks
                            sl_lbl = "dedup_slice" if excl_rel else "lobe_slice"
                            spans_out.append(
                                InflatedSpan(
                                    event_id=cid, path=ev.path, start_line=st, end_line=en,
                                    role="INFLATED_SLICE", hop=h, tokens=sl_toks, is_slice=True,
                                    line_ranges=sl_ranges, text=sl_text, gorkov_phi=phi,
                                    seam_tension=round(score, 6), fluor_tags=(),
                                    reason=f"{sl_lbl}_{kind_tag}({rsn})",
                                )
                            )
                            mesh_by_id[cid] = WireframeNode(
                                event_id=cid, path=ev.path, start_line=st, end_line=en,
                                hop=h, tokens=toks, signature=ev.signature, state="INFLATED_SLICE",
                                gorkov_phi=phi, seam_tension=round(score, 6), next_layer_seams=nxt_seams,
                                fluor_tags=(), reason=f"{sl_lbl}_{kind_tag}({rsn})",
                            )
                            newly_covered = _mark_covered_children(ev.path, sl_ranges, h)
                            admitted_ok = True

                if not admitted_ok:
                    # Candidate could not fit within remaining budget even after slicing; remove from candidates
                    cands = [x for x in cands if x != cid]
                    continue

                steps_executed += 1
                uncovered -= cov
                # Clear obligations & mesh state for any child events fully covered inside this admitted span!
                for oid in newly_covered:
                    uncovered.discard(self._self_prime_id.get(oid, 0))
                    if oid in cand_atoms:
                        uncovered -= cand_atoms[oid]
                    if oid in mesh_by_id and mesh_by_id[oid].state in ("MESH_ONLY", "EJECTED_ANTINODE"):
                        mw = mesh_by_id[oid]
                        mesh_by_id[oid] = WireframeNode(
                            event_id=mw.event_id, path=mw.path, start_line=mw.start_line,
                            end_line=mw.end_line, hop=mw.hop, tokens=mw.tokens,
                            signature=mw.signature, state="INFLATED_FULL",
                            gorkov_phi=mw.gorkov_phi, seam_tension=mw.seam_tension,
                            next_layer_seams=mw.next_layer_seams, fluor_tags=mw.fluor_tags,
                            reason="covered_by_enclosing_span",
                        )
                if self._is_composite[cid]:
                    composites_admitted += 1
                else:
                    primes_admitted += 1

                # Attach next-layer boundary anchors (hop + 1) strictly as MESH_ONLY (never solid!)
                if h >= hops_cap:
                    for ns in nxt_seams:
                        if ns not in mesh_by_id and ns not in admitted and ns in self._ev_by_id:
                            nev = self._ev_by_id[ns]
                            _, _, nst, nen, ntok = self._span_cache[ns]
                            mesh_by_id[ns] = WireframeNode(
                                event_id=ns, path=nev.path, start_line=nst, end_line=nen,
                                hop=h + 1, tokens=ntok, signature=nev.signature,
                                state="MESH_ONLY", gorkov_phi=self._phi.get(ns, 0.0), seam_tension=0.0,
                                next_layer_seams=(), fluor_tags=(), reason="next_layer_lobe_anchor",
                            )
            else:
                quench_reason = "EQUILIBRATE_EXACT_COVER" if not uncovered else "QUENCH_STEP_CAP"

        final_tension = float(len(uncovered))
        if not uncovered:
            quench_reason = "EQUILIBRATE_EXACT_COVER"
            delta_g = -1.0
        else:
            delta_g = round(final_tension - 3.5 * (delta_used / max(1, delta_budget)), 6)

        ordered_mesh = tuple(
            sorted(mesh_by_id.values(), key=lambda w: (w.hop, w.state != "PINNED", -w.seam_tension, w.event_id))
        )
        covered_in_lobe = sum(1 for n in raw_lobe_nodes if n in admitted)
        neg_ratio = (
            max(0.0, min(1.0, 1.0 - (covered_in_lobe / len(raw_lobe_nodes))))
            if raw_lobe_nodes
            else 1.0
        )

        return InflationReport(
            seed_ids=tuple(pinned_ids),
            missing_seed_ids=tuple(missing_seeds),
            inflated_ids=tuple(inflated_ids),
            sliced_ids=tuple(sliced_ids),
            mesh_only_ids=tuple(w.event_id for w in ordered_mesh if w.state == "MESH_ONLY"),
            ejected_antinode_ids=tuple(w.event_id for w in ordered_mesh if w.state == "EJECTED_ANTINODE"),
            spans=tuple(spans_out),
            wireframe_mesh=ordered_mesh,
            seed_tokens=seed_tokens,
            delta_tokens=delta_used,
            total_tokens=seed_tokens + delta_used,
            delta_budget_tokens=delta_budget,
            max_hops=hops_cap,
            steps_executed=steps_executed,
            max_steps=steps_cap,
            initial_tension=initial_tension,
            final_tension=final_tension,
            delta_g_final=delta_g,
            quench_reason=quench_reason,
            mode="lobe",
            knob=k,
            negative_space_ratio=round(neg_ratio, 6),
            composites_admitted=composites_admitted,
            primes_admitted=primes_admitted,
            resonant_twins=res_twins,
        )


def build_prime_lobe_index(
    events: Sequence[Any],
    sources_by_path: Mapping[str, str],
) -> PrimeLobeIndex:
    """Condense a codebase snapshot once into a reusable `PrimeLobeIndex`."""
    return PrimeLobeIndex(events, sources_by_path)


def expand_lobe(
    events: Sequence[Any],
    sources_by_path: Mapping[str, str],
    seed_ids: Sequence[str],
    *,
    delta_budget_tokens: int = 2400,
    knob: float = 0.5,
    max_hops: int = 2,
    max_steps: int = 16,
    max_single_span_tokens: int = 1200,
    max_slice_tokens: int = 550,
    task: str = "",
    include_callers: bool = False,
    include_resonance: bool = False,
    resonance_threshold: float = 0.35,
    max_resonance: int = 5,
) -> InflationReport:
    """One-shot bounded-plasma prime-lobe expansion with space/time `knob` in `[0.0, 1.0]`."""
    idx = build_prime_lobe_index(events, sources_by_path)
    return idx.expand_lobe(
        seed_ids,
        delta_budget_tokens=delta_budget_tokens,
        knob=knob,
        max_hops=max_hops,
        max_steps=max_steps,
        max_single_span_tokens=max_single_span_tokens,
        max_slice_tokens=max_slice_tokens,
        task=task,
        include_callers=include_callers,
        include_resonance=include_resonance,
        resonance_threshold=resonance_threshold,
        max_resonance=max_resonance,
    )


def find_resonant_twins(
    events: Sequence[Any],
    sources_by_path: Mapping[str, str],
    seed_ids: Sequence[str],
    *,
    min_cosine: float = 0.35,
    max_results: int = 8,
    exclude_lobe_hops: int = 2,
) -> tuple[ResonantTwin, ...]:
    """Find distant cross-file structural twins sharing rare-prime chords with `seed_ids`."""
    idx = build_prime_lobe_index(events, sources_by_path)
    return idx.find_resonant_twins(
        seed_ids,
        min_cosine=min_cosine,
        max_results=max_results,
        exclude_lobe_hops=exclude_lobe_hops,
    )


def analyze_paths_lobe(
    paths: Sequence[str | Path],
    seed_ids: Sequence[str],
    *,
    delta_budget_tokens: int = 2400,
    knob: float = 0.5,
    max_hops: int = 2,
    max_steps: int = 16,
    max_single_span_tokens: int = 1200,
    max_slice_tokens: int = 550,
    task: str = "",
    include_callers: bool = False,
    include_resonance: bool = False,
    resonance_threshold: float = 0.35,
    max_resonance: int = 5,
) -> dict[str, Any]:
    """Safely collect files from `paths` via atomic FD-pinned I/O, build a `PrimeLobeIndex`,
    and run bounded-plasma lobe expansion for `seed_ids`."""
    from prism._safe_io import safe_collect_source_files
    from prism.skeleton import SUPPORTED_SKELETON_SUFFIXES, extract_skeleton

    # Unconditionally validate arguments BEFORE touching filesystem (even if paths is empty!)
    if isinstance(seed_ids, (str, bytes, bytearray)) or not isinstance(seed_ids, Sequence) or not seed_ids:
        raise ValueError("seed_ids must be a non-empty sequence of event_id strings")
    if any(not isinstance(s, str) or not s.strip() for s in seed_ids):
        raise ValueError("seed_ids must contain only non-empty strings")
    delta_budget = _strict_int(delta_budget_tokens, label="delta_budget_tokens")
    if delta_budget < 0 or delta_budget > 1_000_000:
        raise ValueError("delta_budget_tokens must be in [0, 1_000_000]")
    k = _finite_float(knob, label="knob")
    if not (0.0 <= k <= 1.0):
        raise ValueError("knob must be a finite float in [0.0, 1.0]")
    hops_cap = _strict_int(max_hops, label="max_hops")
    if hops_cap < 0 or hops_cap > 6:
        raise ValueError("max_hops must be in [0, 6]")
    steps_cap = _strict_int(max_steps, label="max_steps")
    if steps_cap < 1 or steps_cap > 256:
        raise ValueError("max_steps must be in [1, 256]")
    single_cap = _strict_int(max_single_span_tokens, label="max_single_span_tokens")
    if single_cap < 32:
        raise ValueError("max_single_span_tokens must be >= 32")
    slice_cap = _strict_int(max_slice_tokens, label="max_slice_tokens")
    if slice_cap < 32:
        raise ValueError("max_slice_tokens must be >= 32")
    if not isinstance(task, str):
        raise ValueError("task must be str")
    if not isinstance(include_callers, bool):
        raise ValueError("include_callers must be bool")
    if not isinstance(include_resonance, bool):
        raise ValueError("include_resonance must be bool")
    res_thr = _finite_float(resonance_threshold, label="resonance_threshold")
    if not (0.0 < res_thr <= 1.0):
        raise ValueError("resonance_threshold must be in (0, 1]")
    max_res = _strict_int(max_resonance, label="max_resonance")
    if max_res < 0 or max_res > 64:
        raise ValueError("max_resonance must be in [0, 64]")

    sources, unreadable = safe_collect_source_files(
        paths,
        skip_dirs=_FURNACE_SKIP_DIRS,
        allowed_suffixes=SUPPORTED_SKELETON_SUFFIXES,
    )
    if not sources:
        return {
            "paths": [],
            "unreadable_paths": list(unreadable),
            "index_stats": {
                "total_events": 0,
                "total_files": 0,
                "stiff_primes": 0,
                "stiff_composites": 0,
                "stiff_leaves": 0,
                "antinode_events": 0,
            },
            "report": None,
        }
    events: list[Any] = []
    for p in sorted(sources):
        events.extend(extract_skeleton(sources[p], p))
    idx = build_prime_lobe_index(events, sources)
    rep = idx.expand_lobe(
        seed_ids,
        delta_budget_tokens=delta_budget_tokens,
        knob=knob,
        max_hops=max_hops,
        max_steps=max_steps,
        max_single_span_tokens=max_single_span_tokens,
        max_slice_tokens=max_slice_tokens,
        task=task,
        include_callers=include_callers,
        include_resonance=include_resonance,
        resonance_threshold=resonance_threshold,
        max_resonance=max_resonance,
    )
    return {
        "paths": sorted(sources),
        "unreadable_paths": list(unreadable),
        "index_stats": idx.stats(),
        "report": rep.to_dict(),
    }


# ---------------------------------------------------------------------------
# 6. Human-Readable Report Formatter
# ---------------------------------------------------------------------------


def format_furnace_report(
    report: FurnaceResult | ContentionBenchmarkReport | AcousticFocusReport | InflationReport | Mapping[str, Any],
) -> str:
    """Format a FurnaceResult, ContentionBenchmarkReport, AcousticFocusReport, or InflationReport as readable text."""
    if isinstance(report, FurnaceResult):
        d: Mapping[str, Any] = report.to_dict()
        kind = "furnace"
    elif isinstance(report, ContentionBenchmarkReport):
        d = report.to_dict()
        kind = "bench"
    elif isinstance(report, AcousticFocusReport):
        d = report.to_dict()
        kind = "focus"
    elif isinstance(report, InflationReport):
        d = report.to_dict()
        kind = "inflate"
    elif isinstance(report, Mapping):
        d = report
        if "cases" in d:
            kind = "bench"
        elif "report" in d and "index_stats" in d:
            inner = d.get("report")
            d = inner if isinstance(inner, Mapping) else {}
            kind = "inflate"
        elif "wireframe_mesh" in d or "quench_reason" in d:
            kind = "inflate"
        elif "focus" in d and "output_items" not in d:
            inner = d.get("focus")
            d = inner if isinstance(inner, Mapping) else {}
            kind = "focus"
        elif "contrast_phi" in d or "node_streams" in d:
            kind = "focus"
        else:
            kind = "furnace"
    else:
        raise ValueError(f"unsupported report type: {type(report).__name__}")

    lines: list[str] = ["=== PRISM ACOUSTIC-FOCUSED THERMODYNAMIC CONTENTION FURNACE ==="]

    if kind == "inflate":
        if not d:
            lines.append("No readable source files found for lobe expansion.")
            return "\n".join(lines)
        mode_s = str(d.get("mode", "tension"))
        knob_v = float(d.get("knob", 1.0))
        neg_pct = 100.0 * float(d.get("negative_space_ratio", 0.0))
        lines.append(
            f"Inflation Quench   : {d['quench_reason']}  mode={mode_s}(k={knob_v:.2f})  "
            f"steps={d['steps_executed']}/{d['max_steps']}  hops<={d['max_hops']}  dG={d['delta_g_final']:+.3f}"
        )
        lines.append(
            f"Token Envelope     : seed={d['seed_tokens']}  delta={d['delta_tokens']}/{d['delta_budget_tokens']}  "
            f"total={d['total_tokens']}  negative_space={neg_pct:.1f}%"
        )
        lines.append(
            f"Crystal Layers     : pinned={len(d['seed_ids'])}  full={len(d['inflated_ids'])}  "
            f"sliced={len(d['sliced_ids'])}  basis={d.get('composites_admitted', 0)}C+{d.get('primes_admitted', 0)}P  "
            f"mesh_only={len(d['mesh_only_ids'])}  ejected_antinode={len(d['ejected_antinode_ids'])}"
        )
        if d.get("missing_seed_ids"):
            lines.append(f"Missing Seeds      : {', '.join(d['missing_seed_ids'])}")
        for sp in d.get("spans", []):
            if sp["role"] == "PIN_SEED":
                continue
            tags = ",".join(sp.get("fluor_tags") or ())
            lines.append(
                f"  [{sp['role']:14s} h{sp['hop']}] {sp['event_id']} ({sp['tokens']}t, "
                f"Phi={sp['gorkov_phi']:+.2f}, T={sp['seam_tension']:.2f}, fluor={tags or 'DARK'})"
            )
        mesh_tail = [w for w in d.get("wireframe_mesh", []) if w["state"] in ("MESH_ONLY", "EJECTED_ANTINODE")]
        if mesh_tail:
            lines.append("Wire-Frame Mesh Boundary:")
            for w in mesh_tail[:10]:
                lines.append(f"  [{w['state']:16s} h{w['hop']}] {w['event_id']} ({w['tokens']}t, Phi={w['gorkov_phi']:+.2f})")
        res_twins = d.get("resonant_twins") or ()
        if res_twins:
            lines.append("Rare-Prime Chord Resonance Twins:")
            for tw in res_twins[:8]:
                lines.append(
                    f"  [RESONANCE cos={tw['resonance_score']:.2f} shared={tw['shared_primes']}] "
                    f"{tw['event_id']} ({tw['tokens']}t)"
                )
        return "\n".join(lines)

    if kind == "focus":
        if not d:
            lines.append("No readable streams found for Gor'kov acoustic focusing.")
            return "\n".join(lines)
        lines.append(
            f"Gor'kov Focus Mode : {d['freq_mode']} (m={d['mode_index']}, f={d['frequency_hz']:.0f} Hz, "
            f"lambda={d['resonant_lambda']:.4f})"
        )
        lines.append(
            f"Separation         : NODE={len(d['node_streams'])}  ANTINODE={len(d['antinode_streams'])}  "
            f"NEUTRAL={len(d['neutral_streams'])}  gap={d['separation_gap']:+.4f}  sheath_waste={d['sheath_waste_ratio']:.1%}"
        )
        if d.get("node_streams"):
            lines.append(f"Pressure Node Lane : {', '.join(d['node_streams'][:8])}")
        if d.get("antinode_streams"):
            lines.append(f"Antinode Ejected   : {', '.join(d['antinode_streams'][:8])}")
        for st in d.get("streams", [])[:12]:
            lines.append(
                f"  [{st['lane']:8s}] Phi={st['contrast_phi']:+.4f}  rho={st['rho_p']:.3f}  "
                f"beta={st['beta_p']:.3f}  K={st['kolmogorov_ratio']:.3f}  {st['name']}"
            )
        return "\n".join(lines)

    if kind == "bench":
        lines.append(
            f"Contention Benchmark (dir={d['direction']}, zone_width={d['zone_width']}, "
            f"E({d['pulses']},{d['steps']}), quench={d['quench_rate']})"
        )
        lines.append(
            f"Exact Invariants   : all_sorted={d['all_sorted']}  all_conserved={d['all_conserved']}"
        )
        lines.append(
            f"Mean Savings vs Cold: Ratchet={d['mean_ratchet_savings_ratio']:+.1%}  "
            f"Zone-Refine={d['mean_zone_refine_savings_ratio']:+.1%}  "
            f"Harvests(R/Z)={d['total_ratchet_harvests']}/{d['total_zone_refine_harvests']}"
        )
        lines.append("Cases:")
        for c in d.get("cases", []):
            lines.append(
                f"  {c['name']:18s} cold={c['cold_baseline_transport']:5d}  "
                f"ratchet={c['ratchet_transport']:4d} ({c['ratchet_savings_ratio']:+.1%}, H={c['ratchet_harvests']})  "
                f"zone={c['zone_refine_transport']:4d} ({c['zone_refine_savings_ratio']:+.1%}, H={c['zone_refine_harvests']})"
            )
        return "\n".join(lines)

    # FurnaceResult
    lines.append(
        f"Status             : {d['halted_reason']}  sorted={d['is_sorted']}  "
        f"conserved={d['multiset_conserved']}  dir={d['direction']}  steps={d['steps_executed']}/{d['max_steps']}"
    )
    lines.append(
        f"Carnot Engine      : T_c={d['t_cold']:.4f}  T_h={d['t_hot']:.4f}  "
        f"peak_T_h={d['peak_t_hot']:.4f}  eta={d['carnot_efficiency']:.4f} (peak={d['peak_carnot_efficiency']:.4f})"
    )
    lines.append(
        f"Gibbs Free Energy  : dH={d['delta_h']:+.4f}  dS={d['delta_s']:+.4f}  "
        f"dG={d['delta_g']:+.4f}  gibbs_flip={d['gibbs_flipped']}  inv={d['initial_inversions']}->{d['final_inversions']}"
    )
    lines.append(
        f"Contention/Transport: collisions={d['total_collisions']}  harvests={d['collision_harvests']}  "
        f"L1_hits={d['hot_bin_hits']}  transport={d['transport_ops']} vs cold={d['cold_baseline_transport']} "
        f"({d['transport_savings_ratio']:+.1%})"
    )
    lines.append(
        f"Ratchet & Focus    : crossings={d['ratchet_crossings']}  blocked_slips={d['ratchet_blocked_slips']}  "
        f"pinned={len(d['pinned_indices'])}  node={len(d['focused_node_indices'])}  antinode={len(d['focused_antinode_indices'])}"
    )
    rads = d.get("radiation_events") or []
    lit = [r for r in rads if not r.get("is_dark")]
    if lit:
        peak_r = max(lit, key=lambda r: r.get("total_fluorescence", 0.0))
        ab = peak_r.get("unmixed_abundances") or {}
        top_tags = ", ".join(f"{t}={ab.get(t, 0.0):.3f}" for t in ("GFP", "YFP", "CFP") if ab.get(t, 0.0) > 1e-4)
        lines.append(
            f"Wien Fluorescence  : peak={peak_r['peak_wavelength_nm']:.1f}nm  "
            f"unmixed=[{top_tags}]  R2={peak_r['r_squared']:.6f}  PIN_cold={peak_r['cold_zone_fluorescence']:.1f} (DARK)"
        )
    elif rads:
        lines.append("Wien Fluorescence  : DARK (0.0 fluorescence)")
    return "\n".join(lines)
