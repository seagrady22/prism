"""Platonic Harmonic Transform (3D Icosahedral Laplacian) & 1D Sequence FFT Binning.

Unifies Prism's frequency-domain (Hz) architecture across three dimensions with
zero external dependencies (Python 3.10+ stdlib only):

  - **1D (Sequence / Line Stream):** Pure-stdlib Cooley-Tukey radix-2 FFT over
    per-line token/complexity density to measure spectral centroid (cycles/line)
    and high-Hz Nyquist aliasing risk.
  - **2D (Codebase Graph):** ``prism.eidophone`` solves ``L_sym u = lambda u``
    for resonant subsystems and nodal bridge interfaces.
  - **3D (12-Bin Spectral Space):** Maps Prism's 6 antipodal pairs (12 chromatic
    SE bins in ``SE_BIN_KEYS`` or 12 semantic poles in ``POLES_12``) onto the 12
    vertices (6 antipodal pairs ``+v <-> -v``) of the unit Regular Icosahedron.

The Regular Icosahedron's 5-regular Graph Laplacian ``L = 5I - A`` has only
four exact degenerate harmonic shells (discrete Spherical Harmonics):

  - ``l = 0`` (``lambda = 0``,            mult 1, even): DC total mass
  - ``l = 1`` (``lambda = 5 - sqrt(5)``,  mult 3, odd):  Dipole (Major <-> Minor skew)
  - ``l = 2`` (``lambda = 6``,            mult 5, even): Quadrupole (axis spread)
  - ``l = 3`` (``lambda = 5 + sqrt(5)``,  mult 3, odd):  Octupole / Nyquist oscillation

Because ``1 + 3 + 5 + 3 = 12``, the four closed-form projectors decompose any
12-bin vector orthogonally with exact Parseval energy conservation.
"""
from __future__ import annotations

import cmath
from dataclasses import dataclass
import math
from typing import Mapping, Sequence

from prism.bands import SE_BIN_KEYS

__all__ = [
    "ICOSAHEDRON_VERTICES",
    "ICOSAHEDRON_ADJACENCY",
    "PLATONIC_SHELL_LAMBDAS",
    "PlatonicSpectrum",
    "SequenceFFTSpectrum",
    "platonic_harmonic_transform",
    "fft_bin_signal",
    "line_density_signal",
    "analyze_source_fft",
]

_PHI: float = (1.0 + math.sqrt(5.0)) / 2.0
_INV_NORM: float = 1.0 / math.sqrt(1.0 + _PHI * _PHI)
_SQRT5: float = math.sqrt(5.0)
_UPRIGHT_TILT: float = -math.atan2(_PHI, 1.0)


def _rot_x(v: tuple[float, float, float], angle: float) -> tuple[float, float, float]:
    c, s = math.cos(angle), math.sin(angle)
    return (v[0], v[1] * c - v[2] * s, v[1] * s + v[2] * c)


def _build_antipodal_icosahedron() -> tuple[tuple[tuple[float, float, float], ...], tuple[tuple[int, ...], ...]]:
    """Build 12 unit icosahedron vertices ordered as 6 exact antipodal pairs (2k, 2k+1),
    rigidly stood upright on its 5-fold polar axis (+Y / -Y)."""
    a, b = _INV_NORM, _PHI * _INV_NORM
    # Six antipodal axes of the canonical golden-rectangle icosahedron.
    half_axes = (
        (0.0,  a,  b),  # Pair 0: MODEL <-> TYPES       (poles +Y / -Y after upright tilt)
        ( a,  b, 0.0),  # Pair 1: CONTROLLER <-> CONTRACT
        (-a,  b, 0.0),  # Pair 2: VIEW <-> INTERACTION
        ( b, 0.0,  a),  # Pair 3: INTEGRATION <-> UNIT
        (-b, 0.0,  a),  # Pair 4: DOMAIN <-> ARCH
        (0.0, -a,  b),  # Pair 5: PROCESS <-> DEVOPS
    )
    verts: list[tuple[float, float, float]] = []
    for vx, vy, vz in half_axes:
        pos = _rot_x((vx, vy, vz), _UPRIGHT_TILT)
        neg = (-pos[0], -pos[1], -pos[2])
        verts.append(pos)
        verts.append(neg)

    edge_len = 2.0 * a
    adj: list[tuple[int, ...]] = []
    for i in range(12):
        nbrs = tuple(
            j for j in range(12)
            if j != i and abs(math.dist(verts[i], verts[j]) - edge_len) < 1e-6
        )
        adj.append(nbrs)
    return tuple(verts), tuple(adj)


#: 12 unit-sphere Regular Icosahedron vertices ordered as 6 antipodal pairs ``(2k, 2k+1)``.
ICOSAHEDRON_VERTICES, ICOSAHEDRON_ADJACENCY = _build_antipodal_icosahedron()

#: Exact Graph Laplacian eigenvalues ``L = 5I - A`` for the 4 Platonic harmonic shells.
PLATONIC_SHELL_LAMBDAS: Mapping[str, float] = {
    "dc": 0.0,
    "dipole": 5.0 - _SQRT5,
    "quadrupole": 6.0,
    "octupole": 5.0 + _SQRT5,
}


@dataclass(frozen=True)
class PlatonicSpectrum:
    """Exact 4-shell Platonic Harmonic decomposition of a 12-bin vector on the Regular Icosahedron."""

    keys: tuple[str, ...]
    raw_values: tuple[float, ...]
    total_energy: float
    dc_energy: float
    dipole_energy: float
    quadrupole_energy: float
    octupole_energy: float
    shell_shares: Mapping[str, float]
    ac_shell_shares: Mapping[str, float]
    even_share: float
    odd_share: float
    ac_odd_share: float
    spectral_centroid_lambda: float
    dipole_vector: tuple[float, float, float]
    dominant_pair: str
    shell_projections: Mapping[str, tuple[float, ...]]
    parseval_error: float

    def to_dict(self) -> dict[str, object]:
        return {
            "keys": list(self.keys),
            "total_energy": round(self.total_energy, 6),
            "energies": {
                "dc": round(self.dc_energy, 6),
                "dipole": round(self.dipole_energy, 6),
                "quadrupole": round(self.quadrupole_energy, 6),
                "octupole": round(self.octupole_energy, 6),
            },
            "shell_shares": {k: round(v, 4) for k, v in self.shell_shares.items()},
            "ac_shell_shares": {k: round(v, 4) for k, v in self.ac_shell_shares.items()},
            "even_share": round(self.even_share, 4),
            "odd_share": round(self.odd_share, 4),
            "ac_odd_share": round(self.ac_odd_share, 4),
            "spectral_centroid_lambda": round(self.spectral_centroid_lambda, 4),
            "dipole_vector": [round(c, 4) for c in self.dipole_vector],
            "dominant_pair": self.dominant_pair,
            "shell_projections": {
                k: [round(v, 5) for v in vec] for k, vec in self.shell_projections.items()
            },
            "parseval_error": self.parseval_error,
        }


def platonic_harmonic_transform(
    values: Mapping[str, float] | Sequence[float],
    *,
    keys: Sequence[str] = SE_BIN_KEYS,
    log_scale: bool = False,
) -> PlatonicSpectrum:
    """Project a 12-bin vector onto the 4 exact Graph Laplacian shells of the Regular Icosahedron.

    Parameters
    ----------
    values:
        Either a mapping keyed by ``keys`` (default ``SE_BIN_KEYS``, ordered as 6 antipodal
        Major/Minor pairs) or a length-12 numeric sequence in the same antipodal-pair order.
    keys:
        Twelve bin labels ordered as 6 antipodal pairs ``(2k, 2k+1)``.
    log_scale:
        If True, apply ``log1p(max(0, v))`` before projection to tame multi-order-of-magnitude
        token counts across repos while preserving zero bins.
    """
    key_tuple = tuple(keys)
    if len(key_tuple) != 12:
        raise ValueError(f"Platonic icosahedron transform requires exactly 12 keys, got {len(key_tuple)}")

    if isinstance(values, Mapping):
        x = [float(values.get(k, 0.0)) for k in key_tuple]
    else:
        if len(values) != 12:
            raise ValueError(f"Expected 12 numeric values, got {len(values)}")
        x = [float(v) for v in values]

    if log_scale:
        x = [math.log1p(max(0.0, v)) for v in x]

    # Exact even/odd antipodal split: pair k = (2k, 2k+1) sits at opposite vertices (+v_k, -v_k).
    x_even = [0.0] * 12
    x_odd = [0.0] * 12
    for k in range(6):
        e = 0.5 * (x[2 * k] + x[2 * k + 1])
        o = 0.5 * (x[2 * k] - x[2 * k + 1])
        x_even[2 * k] = e
        x_even[2 * k + 1] = e
        x_odd[2 * k] = o
        x_odd[2 * k + 1] = -o

    # Shell l = 0 (DC, lambda = 0, mult 1, even) & l = 2 (Quadrupole, lambda = 6, mult 5, even).
    mean_val = sum(x) / 12.0
    p_dc = [mean_val] * 12
    p_quad = [x_even[i] - mean_val for i in range(12)]

    # Shell l = 1 (Dipole, lambda = 5 - sqrt(5), mult 3, odd) & l = 3 (Octupole, 5 + sqrt(5), odd).
    ax_odd = [sum(x_odd[j] for j in ICOSAHEDRON_ADJACENCY[i]) for i in range(12)]
    inv_sqrt5 = 1.0 / _SQRT5
    p_dip = [0.5 * (x_odd[i] + inv_sqrt5 * ax_odd[i]) for i in range(12)]
    p_oct = [0.5 * (x_odd[i] - inv_sqrt5 * ax_odd[i]) for i in range(12)]

    def _sq_norm(vec: Sequence[float]) -> float:
        return sum(v * v for v in vec)

    total_e = _sq_norm(x)
    dc_e = _sq_norm(p_dc)
    dip_e = _sq_norm(p_dip)
    quad_e = _sq_norm(p_quad)
    oct_e = _sq_norm(p_oct)
    ac_e = dip_e + quad_e + oct_e

    parseval_err = abs(total_e - (dc_e + dip_e + quad_e + oct_e))

    denom = total_e if total_e > 1e-15 else 1.0
    ac_denom = ac_e if ac_e > 1e-15 else 1.0

    shell_shares = {
        "dc": dc_e / denom,
        "dipole": dip_e / denom,
        "quadrupole": quad_e / denom,
        "octupole": oct_e / denom,
    }
    ac_shell_shares = {
        "dipole": dip_e / ac_denom,
        "quadrupole": quad_e / ac_denom,
        "octupole": oct_e / ac_denom,
    }
    even_share = (dc_e + quad_e) / denom
    odd_share = (dip_e + oct_e) / denom
    ac_odd_share = (dip_e + oct_e) / ac_denom

    # Weighted Laplacian spectral centroid across AC modes (range: 5-sqrt(5) .. 5+sqrt(5)).
    if ac_e > 1e-15:
        centroid = (
            PLATONIC_SHELL_LAMBDAS["dipole"] * dip_e
            + PLATONIC_SHELL_LAMBDAS["quadrupole"] * quad_e
            + PLATONIC_SHELL_LAMBDAS["octupole"] * oct_e
        ) / ac_e
    else:
        centroid = 0.0

    # 3D Dipole vector (points toward the net Major-vs-Minor imbalance on the sphere).
    dx = sum(x[i] * ICOSAHEDRON_VERTICES[i][0] for i in range(12)) * 0.25
    dy = sum(x[i] * ICOSAHEDRON_VERTICES[i][1] for i in range(12)) * 0.25
    dz = sum(x[i] * ICOSAHEDRON_VERTICES[i][2] for i in range(12)) * 0.25
    d_mag = math.sqrt(dx * dx + dy * dy + dz * dz)
    dipole_vec = (dx / d_mag, dy / d_mag, dz / d_mag) if d_mag > 1e-12 else (0.0, 0.0, 0.0)

    # Identify the antipodal pair carrying the largest absolute Major <-> Minor skew.
    best_pair_idx = max(range(6), key=lambda k: abs(x[2 * k] - x[2 * k + 1]))
    dominant_pair = f"{key_tuple[2 * best_pair_idx]}<->{key_tuple[2 * best_pair_idx + 1]}"

    return PlatonicSpectrum(
        keys=key_tuple,
        raw_values=tuple(x),
        total_energy=total_e,
        dc_energy=dc_e,
        dipole_energy=dip_e,
        quadrupole_energy=quad_e,
        octupole_energy=oct_e,
        shell_shares=shell_shares,
        ac_shell_shares=ac_shell_shares,
        even_share=even_share,
        odd_share=odd_share,
        ac_odd_share=ac_odd_share,
        spectral_centroid_lambda=centroid,
        dipole_vector=dipole_vec,
        dominant_pair=dominant_pair,
        shell_projections={
            "dc": tuple(p_dc),
            "dipole": tuple(p_dip),
            "quadrupole": tuple(p_quad),
            "octupole": tuple(p_oct),
        },
        parseval_error=parseval_err,
    )


# ------------------------------------------------ 1D Pure-Stdlib FFT Binning


def _fft_radix2(samples: Sequence[complex]) -> list[complex]:
    """Iterative Cooley-Tukey radix-2 FFT (power-of-two length, zero external deps)."""
    n = len(samples)
    if n <= 1:
        return list(samples)
    if n & (n - 1):
        raise ValueError(f"Radix-2 FFT requires power-of-two length, got {n}")

    a = list(samples)
    # Bit-reversal permutation.
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            a[i], a[j] = a[j], a[i]

    size = 2
    while size <= n:
        half = size >> 1
        angle = -2.0 * math.pi / size
        w_step = complex(math.cos(angle), math.sin(angle))
        for start in range(0, n, size):
            w = 1.0 + 0.0j
            for k in range(half):
                u = a[start + k]
                t = w * a[start + k + half]
                a[start + k] = u + t
                a[start + k + half] = u - t
                w *= w_step
        size <<= 1
    return a


@dataclass(frozen=True)
class SequenceFFTSpectrum:
    """1D FFT frequency-binned profile of a line/token density sequence (0 .. 0.5 cycles/line)."""

    sample_count: int
    fft_size: int
    spectral_centroid_hz: float
    low_hz_share: float
    mid_hz_share: float
    high_hz_share: float
    bins_12: tuple[float, ...]
    peak_hz: float

    def to_dict(self) -> dict[str, object]:
        return {
            "sample_count": self.sample_count,
            "fft_size": self.fft_size,
            "spectral_centroid_hz": round(self.spectral_centroid_hz, 4),
            "low_hz_share": round(self.low_hz_share, 4),
            "mid_hz_share": round(self.mid_hz_share, 4),
            "high_hz_share": round(self.high_hz_share, 4),
            "bins_12": [round(v, 4) for v in self.bins_12],
            "peak_hz": round(self.peak_hz, 4),
        }


def fft_bin_signal(samples: Sequence[float], *, num_bins: int = 12) -> SequenceFFTSpectrum:
    """Apply Hann-windowed radix-2 FFT to a 1D real signal and bin AC power into ``num_bins`` Hz bands."""
    n = len(samples)
    if n < 2:
        return SequenceFFTSpectrum(
            sample_count=n,
            fft_size=max(2, n),
            spectral_centroid_hz=0.0,
            low_hz_share=0.0,
            mid_hz_share=0.0,
            high_hz_share=0.0,
            bins_12=tuple(0.0 for _ in range(num_bins)),
            peak_hz=0.0,
        )

    mean = sum(samples) / n
    # Remove DC offset and apply Hann window to suppress spectral leakage at file edges.
    windowed = [
        complex((samples[i] - mean) * 0.5 * (1.0 - math.cos(2.0 * math.pi * i / (n - 1))), 0.0)
        for i in range(n)
    ]
    fft_n = 1
    while fft_n < max(32, n):
        fft_n <<= 1
    windowed.extend(0j for _ in range(fft_n - n))

    spec = _fft_radix2(windowed)
    half = fft_n // 2
    # Positive AC bins k = 1..half (normalized frequency f = k / fft_n in (0, 0.5] cycles/sample).
    powers = [(k / fft_n, abs(spec[k]) ** 2) for k in range(1, half + 1)]
    total_ac = sum(p for _, p in powers)

    if total_ac <= 1e-15:
        return SequenceFFTSpectrum(
            sample_count=n,
            fft_size=fft_n,
            spectral_centroid_hz=0.0,
            low_hz_share=0.0,
            mid_hz_share=0.0,
            high_hz_share=0.0,
            bins_12=tuple(0.0 for _ in range(num_bins)),
            peak_hz=0.0,
        )

    centroid = sum(f * p for f, p in powers) / total_ac
    peak_hz = max(powers, key=lambda item: item[1])[0]
    # Split Nyquist [0, 0.5] into Low (<= 0.08), Mid (0.08..0.25), High/Nyquist (> 0.25).
    low_p = sum(p for f, p in powers if f <= 0.08)
    mid_p = sum(p for f, p in powers if 0.08 < f <= 0.25)
    high_p = sum(p for f, p in powers if f > 0.25)

    bins = [0.0] * num_bins
    for f, p in powers:
        idx = min(num_bins - 1, int((f / 0.5) * num_bins))
        bins[idx] += p
    peak_bin = max(bins) or 1.0
    norm_bins = tuple(v / peak_bin for v in bins)

    return SequenceFFTSpectrum(
        sample_count=n,
        fft_size=fft_n,
        spectral_centroid_hz=centroid,
        low_hz_share=low_p / total_ac,
        mid_hz_share=mid_p / total_ac,
        high_hz_share=high_p / total_ac,
        bins_12=norm_bins,
        peak_hz=peak_hz,
    )


def line_density_signal(source: str) -> list[float]:
    """Convert source text into a 1D per-line structural density waveform (tokens + branch weight)."""
    lines = source.splitlines()
    if not lines:
        return []
    out: list[float] = []
    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            out.append(0.0)
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        tok = len(stripped) / 4.0
        # Weight control-flow / operator slew transitions slightly higher than plain prose lines.
        slew = sum(stripped.count(ch) for ch in ("(", "{", "[", ":", "?", "=", "->", "=>"))
        out.append(tok + 0.35 * slew + 0.15 * indent)
    return out


def analyze_source_fft(source: str, *, num_bins: int = 12) -> SequenceFFTSpectrum:
    """Compute the 1D Hz frequency-binned profile of a source file's structural density waveform."""
    return fft_bin_signal(line_density_signal(source), num_bins=num_bins)
