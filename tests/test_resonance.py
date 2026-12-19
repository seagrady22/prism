"""Tests for Prism Coupled-Field Resonance, Jacobi Eigen-Coherence, Kuramoto Sync & FIFO-Safe Walkers."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
from unittest.mock import patch

import pytest

import prism
from prism.cli import main as cli_main
from prism.harmonics import analyze_paths_harmonics
from prism.isomers import analyze_paths_isomers
from prism.kinetics import analyze_paths_kinetics
from prism.psycho import analyze_paths_psycho
from prism.resonance import (
    FIELD_AXES,
    CoupledHotspot,
    JacobiEigenReport,
    KuramotoReport,
    ResonanceReport,
    analyze_coupled_resonance,
    analyze_paths_resonance,
    compute_kuramoto_order,
    format_resonance_report,
    jacobi_symmetric_eigen,
)
from prism.stoich import analyze_paths_stoich
from prism.thermo import analyze_paths_thermo


# ---------------------------------------------------------------------------
# 1. Exact Symmetric Jacobi Eigenvalue Decomposition
# ---------------------------------------------------------------------------


def test_jacobi_symmetric_eigen_accuracy_orthonormality_and_scaling() -> None:
    # Real symmetric 3x3: [[4, 1, 1], [1, 4, 1], [1, 1, 4]] -> exact eigenvalues 6, 3, 3!
    mat = [[4.0, 1.0, 1.0], [1.0, 4.0, 1.0], [1.0, 1.0, 4.0]]
    rep = jacobi_symmetric_eigen(mat)
    assert isinstance(rep, JacobiEigenReport)
    assert rep.converged is True
    assert math.isclose(rep.eigenvalues[0], 6.0, rel_tol=1e-10)
    assert math.isclose(rep.eigenvalues[1], 3.0, rel_tol=1e-10)
    assert math.isclose(rep.eigenvalues[2], 3.0, rel_tol=1e-10)

    # Check A v_k == lambda_k v_k AND exact orthonormality V^T V == I
    for k in range(3):
        vk = rep.eigenvectors[k]
        lam = rep.eigenvalues[k]
        for i in range(3):
            av_i = sum(mat[i][j] * vk[j] for j in range(3))
            assert math.isclose(av_i, lam * vk[i], abs_tol=1e-9)
        for m in range(3):
            dot = sum(rep.eigenvectors[k][i] * rep.eigenvectors[m][i] for i in range(3))
            assert math.isclose(dot, 1.0 if k == m else 0.0, abs_tol=1e-9)

    # Participation ratio: (6 + 3 + 3)^2 / (36 + 9 + 9) = 144 / 54 = 8/3
    assert math.isclose(rep.participation_ratio, 8.0 / 3.0, rel_tol=1e-5)

    # Scale-immune extreme entries (1e300 and 1e-300)
    big = jacobi_symmetric_eigen([[2e300, 1e300], [1e300, 2e300]])
    assert big.converged and math.isclose(big.eigenvalues[0], 3e300, rel_tol=1e-10)
    tiny = jacobi_symmetric_eigen([[2e-300, 1e-300], [1e-300, 2e-300]])
    assert tiny.converged and math.isclose(tiny.eigenvalues[0], 3e-300, rel_tol=1e-10)

    # Validation
    assert jacobi_symmetric_eigen([]).dimension == 0
    with pytest.raises(ValueError):
        jacobi_symmetric_eigen([[1.0, 2.0], [0.0, 1.0]])  # asymmetric
    with pytest.raises(ValueError):
        jacobi_symmetric_eigen([[float("nan")]])


# ---------------------------------------------------------------------------
# 2. Kuramoto Coupled-Oscillator Phase Synchronization
# ---------------------------------------------------------------------------


def test_kuramoto_phase_locked_incoherent_and_empty() -> None:
    locked = compute_kuramoto_order([0.7, 0.7, 0.7, 0.7])
    assert isinstance(locked, KuramotoReport)
    assert locked.order_r == 1.0
    assert math.isclose(locked.mean_phase_rad, 0.7, abs_tol=1e-6)
    assert locked.regime == "PHASE_LOCKED"

    # Uniform roots of unity cancel identically -> R == 0 -> INCOHERENT
    spread = compute_kuramoto_order([0.0, math.pi / 2, math.pi, 3 * math.pi / 2])
    assert spread.order_r == 0.0
    assert spread.circular_variance == 1.0
    assert spread.regime == "INCOHERENT"

    assert compute_kuramoto_order([]).regime == "EMPTY"
    with pytest.raises(ValueError):
        compute_kuramoto_order([float("inf")])
    with pytest.raises(ValueError):
        compute_kuramoto_order("abc")  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 3. Coupled-Field Constructive Interference & Super-Additive Hotspot Ranking
# ---------------------------------------------------------------------------


def test_coupled_resonance_constructive_interference_beats_isolated_axis() -> None:
    # File A has 4 independent axes co-firing at 0.5 each (norm = 1.0, constructive interference!)
    # File B has 1 isolated axis at 1.0 (norm = 1.0, zero multi-field coupling!)
    scores = {
        "compound.py": {"topology": 0.5, "thermo": 0.5, "kinetics": 0.5, "stoich": 0.5},
        "isolated.py": {"topology": 1.0},
        "clean.py": {},
    }
    rep = analyze_coupled_resonance(scores)
    assert isinstance(rep, ResonanceReport)
    assert rep.coupled_hotspot_count == 1
    assert len(rep.hotspots) == 2
    assert isinstance(rep.hotspots[0], CoupledHotspot)
    assert rep.hotspots[0].path == "compound.py"
    assert rep.hotspots[0].interference_gain > 1.0
    assert rep.hotspots[0].resonance_score > rep.hotspots[1].resonance_score

    with pytest.raises(ValueError):
        analyze_coupled_resonance({"a.py": {"topology": 1.5}})


# ---------------------------------------------------------------------------
# 4. End-to-End CLI `prism field` & FIFO-Safe Hardening Across ALL 6 Walkers
# ---------------------------------------------------------------------------


def test_resonance_cli_exports_and_all_six_walkers_skip_fifos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    real_a = tmp_path / "hub.py"
    real_a.write_text(
        "import subprocess\n"
        "def leaf(x):\n    return x + 1\n"
        "def hub_run(cmd):\n    return subprocess.Popen(cmd)\n",
        encoding="utf-8",
    )
    real_b = tmp_path / "caller.py"
    real_b.write_text(
        "from hub import hub_run\n"
        "def entry(cmd):\n    return hub_run(cmd)\n",
        encoding="utf-8",
    )
    # Named pipe (FIFO) with .py suffix MUST be skipped by ALL 6 scientific walkers (zero hang!)
    fifo_py = tmp_path / "trap_fifo.py"
    if hasattr(os, "mkfifo"):  # Windows has no named pipes in folders
        os.mkfifo(fifo_py)

    for fn in (
        analyze_paths_harmonics,
        analyze_paths_thermo,
        analyze_paths_isomers,
        analyze_paths_kinetics,
        analyze_paths_stoich,
        analyze_paths_psycho,
        analyze_paths_resonance,
    ):
        r = fn([tmp_path])
        assert r["files_analyzed"] == 2, f"{fn.__name__} did not skip FIFO cleanly: {r}"

    # CLI `prism field` & `prism resonance` + strict JSON + invalid args + unreadable path
    rc = cli_main(["field", str(tmp_path), "--top-k", "5", "--json"])
    assert rc == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert cli_out["ok"] is True
    assert cli_out["files_analyzed"] == 2

    rc_alias = cli_main(["resonance", str(real_a)])
    assert rc_alias == 0
    assert "PRISM COUPLED-FIELD RESONANCE" in capsys.readouterr().out

    with pytest.raises(SystemExit) as exc_k:
        cli_main(["field", str(real_a), "--top-k", "0"])
    assert exc_k.value.code == 2

    with pytest.raises(SystemExit) as exc_m:
        cli_main(["field", str(tmp_path / "missing.py")])
    assert exc_m.value.code == 2

    with patch("os.open", side_effect=PermissionError("denied")):
        rc_err = cli_main(["field", str(real_a)])
    assert rc_err == 1
    assert "unreadable" in capsys.readouterr().err.lower()

    # Lazy exports on prism package
    assert len(FIELD_AXES) == 6
    for sym in (
        "FIELD_AXES",
        "JacobiEigenReport",
        "KuramotoReport",
        "CoupledHotspot",
        "ResonanceReport",
        "jacobi_symmetric_eigen",
        "compute_kuramoto_order",
        "analyze_coupled_resonance",
        "analyze_paths_resonance",
        "format_resonance_report",
    ):
        assert hasattr(prism, sym)


# ---------------------------------------------------------------------------
# 5. Skeptic Audit Regression Tests (v0.14.0 Opus + Astra P1/P2 Hardening)
# ---------------------------------------------------------------------------


def test_skeptic_jacobi_overflow_symmetry_tau_and_subnormal_gram() -> None:
    # 1. [[1e308]] must NOT overflow on symmetrization midpoint
    e_big = jacobi_symmetric_eigen([[1e308]])
    assert e_big.converged and e_big.eigenvalues == (1e308,)

    # 2. Relative symmetry tolerance catches small antisymmetric matrix (no floor of 1.0!)
    with pytest.raises(ValueError, match="symmetric"):
        jacobi_symmetric_eigen([[0.0, 1e-9], [-1e-9, 0.0]])

    # 3. Final sweep re-checks convergence: 2x2 with max_sweeps=1 converges cleanly!
    e_one = jacobi_symmetric_eigen([[1.0, 1.0], [1.0, 1.0]], max_sweeps=1)
    assert e_one.converged is True
    assert math.isclose(e_one.eigenvalues[0], 2.0, rel_tol=1e-11)

    # 4. Tiny off-diagonal 1e-309 vs diff=2.0 must NOT overflow tau -> inf!
    e_tiny = jacobi_symmetric_eigen([[1.0, 1e-309], [1e-309, -1.0]], tol=1e-310)
    assert e_tiny.converged is True
    assert all(math.isfinite(x) for x in e_tiny.eigenvalues)

    # 5. Subnormal/tiny scores must NOT ZeroDivisionError or underflow Gram coherence to 0!
    rep_tiny = analyze_coupled_resonance({"f": {"x": 1e-200, "y": 1e-200}}, axes=["x", "y"])
    assert rep_tiny.coherence_matrix == ((1.0, 1.0), (1.0, 1.0))

    rep_four = analyze_coupled_resonance(
        {f"f{i}": {"x": 1e-162, "y": 1e-162} for i in range(4)},
        axes=["x", "y"],
    )
    assert rep_four.coherence_matrix == ((1.0, 1.0), (1.0, 1.0))

    # 6. Validation before deduplication/sorting & positive activity guard at threshold=0
    with pytest.raises(ValueError):
        analyze_coupled_resonance({}, axes=[[]])  # type: ignore[list-item]
    with pytest.raises(ValueError):
        analyze_coupled_resonance({"f": {}, 1: {}}, axes=["x"])  # type: ignore[dict-item]
    rep_z = analyze_coupled_resonance({"f": {}}, axes=["x", "y"], active_threshold=0.0)
    assert rep_z.coupled_hotspot_count == 0 and rep_z.hotspots == ()


def test_skeptic_safe_io_symlinks_bare_str_field_errors_and_kinetics_bonus(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from prism._safe_io import safe_read_regular_file
    from prism.kinetics import compute_impulse_response

    # 1. Bare string paths MUST raise ValueError (never iterate '/' to walk root filesystem!)
    with pytest.raises(ValueError, match="bare str"):
        analyze_paths_resonance("/tmp")  # type: ignore[arg-type]

    # 2. Empty & NUL paths go cleanly to unreadable_paths with ok=False (no ValueError crash)
    rep_badp = analyze_paths_resonance(["", "a\x00b"])
    assert rep_badp["ok"] is False
    assert len(rep_badp["unreadable_paths"]) == 2

    # 3. Top-level symlink to regular file succeeds; symlink to FIFO rejected safely without hanging!
    real_f = tmp_path / "real.py"
    real_f.write_text("def ok():\n    return 1\n", encoding="utf-8")
    link_ok = tmp_path / "link_ok.py"
    link_ok.symlink_to(real_f)
    rep_sym = analyze_paths_resonance([link_ok])
    assert rep_sym["ok"] is True and rep_sym["files_analyzed"] == 1

    if hasattr(os, "mkfifo"):  # Windows has no named pipes in folders
        fifo_f = tmp_path / "p.fifo"
        os.mkfifo(fifo_f)
        link_fifo = tmp_path / "link_fifo.py"
        link_fifo.symlink_to(fifo_f)
        rep_lf = analyze_paths_resonance([link_fifo])
        assert rep_lf["ok"] is False and rep_lf["files_analyzed"] == 0

    # 4. Bounded read enforces max_bytes strictly on open descriptor
    txt_cap, _ino, err_cap = safe_read_regular_file(real_f, max_bytes=4, follow_symlink=True)
    assert txt_cap is None and err_cap is not None and "exceeds" in err_cap

    # 5. CLI `prism field` exits 1 and reports stderr when field_errors is non-empty!
    fake_err = {
        "ok": False,
        "files_analyzed": 1,
        "unreadable_paths": [],
        "field_errors": {"thermo": "ValueError"},
        "resonance": analyze_coupled_resonance({}).to_dict(),
    }
    with patch("prism.resonance.analyze_paths_resonance", return_value=fake_err):
        rc_fe = cli_main(["field", str(real_f), "--json"])
    assert rc_fe == 1
    cap = capsys.readouterr()
    assert "thermo=ValueError" in cap.err
    assert json.loads(cap.out)["field_errors"] == {"thermo": "ValueError"}

    # 6. Kinetics bonus fixes: 64-node ring with 0->sink at gain=1.02 -> UNSTABLE_FEEDBACK!
    ring64 = {f"n{i}": [f"n{(i + 1) % 64}"] for i in range(64)}
    ring64["n0"] = ["n1", "sink"]
    imp64 = compute_impulse_response(ring64, ["n0"], gain=1.02, steps=16)
    assert imp64.regime == "UNSTABLE_FEEDBACK" and imp64.bibo_stable is False

    # 7. Kinetics overflow peak_hop stays at 1 when envelope is [1, 1e308, 1e300]
    imp_ov = compute_impulse_response({"a": ["b"], "b": ["a"]}, ["a"], gain=1e308, steps=4)
    assert imp_ov.peak_hop == 1
