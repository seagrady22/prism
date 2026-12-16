"""Tests for prism.platonic_hz — Regular Icosahedron 4-shell Laplacian & 1D Radix-2 FFT."""
from __future__ import annotations

import math
import pytest

from prism.bands import SE_BIN_KEYS
from prism.platonic_hz import (
    ICOSAHEDRON_ADJACENCY,
    ICOSAHEDRON_VERTICES,
    PLATONIC_SHELL_LAMBDAS,
    analyze_source_fft,
    fft_bin_signal,
    platonic_harmonic_transform,
)


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _apply_laplacian(vec):
    return [
        5.0 * vec[i] - sum(vec[j] for j in ICOSAHEDRON_ADJACENCY[i])
        for i in range(12)
    ]


def test_icosahedron_platonic_and_antipodal_invariants():
    assert len(ICOSAHEDRON_VERTICES) == 12
    assert len(ICOSAHEDRON_ADJACENCY) == 12
    # Every vertex sits on the unit sphere and has degree 5
    for i, v in enumerate(ICOSAHEDRON_VERTICES):
        assert abs(math.sqrt(_dot(v, v)) - 1.0) < 1e-12
        assert len(ICOSAHEDRON_ADJACENCY[i]) == 5
    # Exact antipodal pairs at (2k, 2k+1) matching SE_MAJOR_MINOR_PAIRS / POLE_PAIRS_6
    for k in range(6):
        v_pos = ICOSAHEDRON_VERTICES[2 * k]
        v_neg = ICOSAHEDRON_VERTICES[2 * k + 1]
        assert abs(_dot(v_pos, v_neg) + 1.0) < 1e-12
        assert (2 * k + 1) not in ICOSAHEDRON_ADJACENCY[2 * k]
    # All 30 edges have identical length
    edges = {
        tuple(sorted((i, j))): math.dist(ICOSAHEDRON_VERTICES[i], ICOSAHEDRON_VERTICES[j])
        for i in range(12)
        for j in ICOSAHEDRON_ADJACENCY[i]
    }
    assert len(edges) == 30
    assert max(edges.values()) - min(edges.values()) < 1e-12


def test_platonic_transform_eigen_orthogonality_and_parseval():
    sample = [142.0, 38.0, 91.0, 12.0, 55.0, 77.0, 19.0, 108.0, 44.0, 63.0, 8.0, 29.0]
    spec = platonic_harmonic_transform(sample)
    assert spec.parseval_error < 1e-10
    assert abs(sum(spec.shell_shares.values()) - 1.0) < 1e-12
    assert abs(spec.even_share + spec.odd_share - 1.0) < 1e-12

    names = ("dc", "dipole", "quadrupole", "octupole")
    projs = [spec.shell_projections[n] for n in names]

    # Sum of 4 shell projections reconstructs original signal exactly
    recon = [sum(p[i] for p in projs) for i in range(12)]
    assert max(abs(recon[i] - sample[i]) for i in range(12)) < 1e-12

    # Pairwise orthogonality across all 4 shells
    for a in range(4):
        for b in range(a + 1, 4):
            assert abs(_dot(projs[a], projs[b])) < 1e-10

    # Each shell projection is an exact eigenvector of L = 5I - A with exact eigenvalue
    for name, p in zip(names, projs):
        lam = PLATONIC_SHELL_LAMBDAS[name]
        lp = _apply_laplacian(p)
        err = max(abs(lp[i] - lam * p[i]) for i in range(12))
        assert err < 1e-10, f"Shell {name} violated L*p = {lam}*p (err={err})"


def test_platonic_antipodal_parity_semantics():
    # 1. Flat constant signal -> 100% DC
    flat = platonic_harmonic_transform({k: 50.0 for k in SE_BIN_KEYS})
    assert abs(flat.shell_shares["dc"] - 1.0) < 1e-12
    assert flat.odd_share < 1e-12

    # 2. Balanced antipodal pairs (Major == Minor for every pair) -> 0% Odd (Dipole + Octupole = 0)
    even_only = {
        "MODEL": 100.0, "TYPES": 100.0,
        "CONTROLLER": 20.0, "CONTRACT": 20.0,
        "VIEW": 5.0, "INTERACTION": 5.0,
        "INTEGRATION": 60.0, "UNIT": 60.0,
        "DOMAIN": 10.0, "ARCH": 10.0,
        "PROCESS": 2.0, "DEVOPS": 2.0,
    }
    ev_spec = platonic_harmonic_transform(even_only)
    assert ev_spec.odd_share < 1e-12
    assert ev_spec.shell_shares["quadrupole"] > 0.25

    # 3. Heavy Major with zero Minor -> strong Odd share and dominant_pair == MODEL<->TYPES
    skewed = {k: 0.0 for k in SE_BIN_KEYS}
    skewed["MODEL"] = 500.0
    sk_spec = platonic_harmonic_transform(skewed)
    assert sk_spec.odd_share > 0.45
    assert sk_spec.dominant_pair == "MODEL<->TYPES"


def test_fft_bin_signal_low_vs_nyquist():
    # Low-frequency smooth wave (f = 0.05 cycles/sample)
    low = [math.sin(2.0 * math.pi * 0.05 * n) for n in range(128)]
    s_low = fft_bin_signal(low)
    assert s_low.low_hz_share > 0.85
    assert abs(s_low.peak_hz - 0.05) < 0.02

    # Pure Nyquist alternating wave (f = 0.50 cycles/sample)
    nyq = [1.0 if n % 2 == 0 else -1.0 for n in range(128)]
    s_nyq = fft_bin_signal(nyq)
    assert s_nyq.high_hz_share > 0.90
    assert s_nyq.peak_hz >= 0.45


def test_analyze_source_fft_runs_cleanly():
    code = "\n".join(
        [
            "def f(x):",
            "    if x > 0:",
            "        return (x * 2) + 1",
            "    else:",
            "        return 0",
        ]
        * 12
    )
    res = analyze_source_fft(code)
    assert res.sample_count == 60
    assert res.fft_size == 64
    assert len(res.bins_12) == 12
    assert 0.0 <= res.spectral_centroid_hz <= 0.5
    assert abs((res.low_hz_share + res.mid_hz_share + res.high_hz_share) - 1.0) < 1e-6


def test_platonic_invalid_lengths_fail_closed():
    with pytest.raises(ValueError):
        platonic_harmonic_transform([1.0, 2.0, 3.0])
    with pytest.raises(ValueError):
        platonic_harmonic_transform([1.0] * 12, keys=("A", "B"))
