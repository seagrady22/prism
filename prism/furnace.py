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

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
import math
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
    "gorkov_contrast_factor",
    "gorkov_acoustic_focus",
    "parse_furnace_program",
    "run_furnace",
    "run_ratchet_sort",
    "run_zone_refine_sort",
    "benchmark_contention_sort",
    "analyze_paths_focus",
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
# 5. Human-Readable Report Formatter
# ---------------------------------------------------------------------------


def format_furnace_report(
    report: FurnaceResult | ContentionBenchmarkReport | AcousticFocusReport | Mapping[str, Any],
) -> str:
    """Format a FurnaceResult, ContentionBenchmarkReport, or AcousticFocusReport as readable text."""
    if isinstance(report, FurnaceResult):
        d: Mapping[str, Any] = report.to_dict()
        kind = "furnace"
    elif isinstance(report, ContentionBenchmarkReport):
        d = report.to_dict()
        kind = "bench"
    elif isinstance(report, AcousticFocusReport):
        d = report.to_dict()
        kind = "focus"
    elif isinstance(report, Mapping):
        d = report
        if "cases" in d:
            kind = "bench"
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
