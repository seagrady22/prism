"""Tests for Prism Protein Fluorescence Tagging, FRET Molecular Ruler & NNLS Flow Cytometry."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
from unittest.mock import patch

import pytest

import prism
from prism.cli import main as cli_main
from prism.fluor import (
    DETECTOR_CHANNELS_NM,
    FLUOROPHORE_PANEL,
    LASER_PRESETS_NM,
    FluorophoreSpec,
    FretPair,
    ProteinFoldReport,
    TaggedCodeProfile,
    UnmixReport,
    analyze_paths_fluor,
    build_spillover_matrix,
    compute_fret_efficiency,
    excite_fluorophores,
    format_fluor_report,
    gaussian_spectral_response,
    identify_protein_fold,
    nnls_unmix,
    tag_source_fluorophores,
)


# ---------------------------------------------------------------------------
# 1. Exact Lawson-Hanson NNLS Cytometry Unmixing & Spectral Spillover
# ---------------------------------------------------------------------------


def test_nnls_unmix_exact_recovery_and_autofluorescence_detection() -> None:
    M = build_spillover_matrix(DETECTOR_CHANNELS_NM, FLUOROPHORE_PANEL)
    assert len(M) == 12 and len(M[0]) == 6

    # Exact recovery of sparse overlapping fluorophores (CFP/GFP/YFP overlap strongly!)
    true_a = [2.5, 0.0, 4.0, 1.5, 0.0, 3.0]
    y = [sum(M[i][j] * true_a[j] for j in range(6)) for i in range(12)]
    rep = nnls_unmix(M, y)
    assert isinstance(rep, UnmixReport)
    assert rep.r_squared >= 0.999999
    assert rep.autofluorescence_ratio < 1e-6
    for tag, exp in zip(rep.tags, true_a):
        assert math.isclose(rep.abundances[tag], exp, abs_tol=1e-5)

    # Pure non-physical flat white background produces measurable autofluorescence residual
    flat_bg = [1.0] * 12
    rep_bg = nnls_unmix(M, flat_bg)
    assert all(v >= 0.0 for v in rep_bg.abundances.values())
    assert rep_bg.autofluorescence_ratio > 0.05

    # Scale invariance across extreme orders of magnitude
    y_tiny = [v * 1e-200 for v in y]
    rep_tiny = nnls_unmix(M, y_tiny)
    assert rep_tiny.r_squared >= 0.99999

    # Zero observation & validation
    rep_z = nnls_unmix(M, [0.0] * 12)
    assert rep_z.residual_norm == 0.0 and all(v == 0.0 for v in rep_z.abundances.values())
    with pytest.raises(ValueError):
        nnls_unmix(M, [-1.0] + [0.0] * 11)
    with pytest.raises(ValueError):
        nnls_unmix(M, [1.0, 2.0])


# ---------------------------------------------------------------------------
# 2. FRET Inverse-Sixth-Power Molecular Ruler & Selective Laser Excitation
# ---------------------------------------------------------------------------


def test_fret_inverse_sixth_ruler_and_selective_laser_bands() -> None:
    assert compute_fret_efficiency(0.0, 12.0) == 1.0
    assert math.isclose(compute_fret_efficiency(12.0, 12.0), 0.5, rel_tol=1e-12)
    assert math.isclose(compute_fret_efficiency(24.0, 12.0), 1.0 / 65.0, rel_tol=1e-12)
    assert compute_fret_efficiency(1e100, 12.0) == 0.0

    assert gaussian_spectral_response(488.0, 488.0, 26.0) == 1.0
    assert gaussian_spectral_response(10000.0, 488.0, 26.0) == 0.0

    # Shooting a pure-BFP + pure-RFP sample with RED laser (584 nm) lights up RFP and leaves BFP dark!
    wls_r, exc_r, _det_r = excite_fluorophores({"BFP": 10, "RFP": 10}, laser="584nm")
    assert wls_r == (584.0,)
    assert exc_r["RFP"] > 5.0
    assert exc_r["BFP"] < 0.01

    # Shooting the same sample with UV/BFP laser (380 nm) lights up BFP and leaves RFP dark!
    wls_b, exc_b, _det_b = excite_fluorophores({"BFP": 10, "RFP": 10}, laser="BFP")
    assert wls_b == (380.0,)
    assert exc_b["BFP"] > 5.0
    assert exc_b["RFP"] < 0.01

    with pytest.raises(ValueError):
        excite_fluorophores({"BFP": 1}, laser="not_a_laser")
    with pytest.raises(ValueError):
        compute_fret_efficiency(-1.0, 12.0)
    with pytest.raises(ValueError):
        compute_fret_efficiency(1.0, 0.0)


# ---------------------------------------------------------------------------
# 3. Wild-Code Protein Fold & Chemical Composition Identification
# ---------------------------------------------------------------------------


def test_protein_fold_classification_wild_toxin_vs_chaperone_vs_crystal_vs_gate() -> None:
    # Unshielded execution sink -> TOXIN_UNCAGED!
    src_toxin = (
        "import os\n"
        "def wild_exec(cmd):\n"
        "    os.system(cmd)\n"
        "    return eval(cmd)\n"
    )
    p_tox = tag_source_fluorophores(src_toxin, "wild_a.py")
    assert isinstance(p_tox, TaggedCodeProfile)
    assert isinstance(p_tox.protein_fold, ProteinFoldReport)
    assert p_tox.protein_fold.fold_class == "TOXIN_UNCAGED"
    assert p_tox.protein_fold.shielded_sink_ratio == 0.0
    assert "R" in p_tox.protein_fold.chemical_formula

    # Guarded execution sink within Forster radius -> CHAPERONE_GUARD with high BFP->RFP FRET!
    src_chap = (
        "import hashlib, os\n"
        "def safe_exec(cmd, expected):\n"
        "    assert hashlib.sha256(cmd.encode()).hexdigest() == expected\n"
        "    return os.system(cmd)\n"
    )
    p_chap = tag_source_fluorophores(src_chap, "wild_b.py")
    assert p_chap.protein_fold.fold_class == "CHAPERONE_GUARD"
    assert p_chap.protein_fold.shielded_sink_ratio == 1.0
    fret_br = [fp for fp in p_chap.protein_fold.fret_pairs if fp.donor == "BFP" and fp.acceptor == "RFP"]
    assert fret_br and isinstance(fret_br[0], FretPair) and fret_br[0].efficiency > 0.9

    # Pure math/crypto transform -> CRYSTAL_KERNEL!
    src_crys = (
        "import math\n"
        "def mix(a, b):\n"
        "    x = (a ^ b) ^ ((a << 3) & 0xff)\n"
        "    return math.sqrt(math.hypot(x, b) + math.log2(a + 1) + math.sin(b) + math.cos(a))\n"
    )
    p_crys = tag_source_fluorophores(src_crys, "math_kern.py")
    assert p_crys.protein_fold.fold_class == "CRYSTAL_KERNEL"
    assert "O" in p_crys.protein_fold.chemical_formula

    # Rust boundary wire verifier -> TRANSMEMBRANE_GATE (and Rust lifetimes don't corrupt lexing!)
    src_gate = (
        "pub fn verify_wire<'a>(buf: &'a [u8]) -> bool {\n"
        "    let h = sha256(buf);\n"
        "    let v = le32(buf, 0);\n"
        "    let s = KIND_SEAL_LATCH;\n"
        "    ct_eq(h, v) && validate(buf) && unpack(buf) && from_le_bytes(buf)\n"
        "}\n"
    )
    p_gate = tag_source_fluorophores(src_gate, "wire.rs")
    assert p_gate.protein_fold.fold_class == "TRANSMEMBRANE_GATE"

    # Empty inert file -> SCAFFOLD_FIBROUS
    p_empty = tag_source_fluorophores("# just a comment\nX = 1\n", "const.py")
    assert p_empty.protein_fold.fold_class == "SCAFFOLD_FIBROUS"


# ---------------------------------------------------------------------------
# 4. End-to-End CLI `prism fluor`, Atomic FIFO Safety & Package Exports
# ---------------------------------------------------------------------------


def test_fluor_cli_fifo_safety_and_exports(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    f_tox = tmp_path / "wild_tox.py"
    f_tox.write_text("import os\ndef boom(c):\n    os.system(c)\n    eval(c)\n", encoding="utf-8")
    fifo = tmp_path / "trap_fifo.py"
    if hasattr(os, "mkfifo"):  # Windows has no named pipes in folders
        os.mkfifo(fifo)

    # CLI `prism fluor --json` skips FIFO safely & catches uncaged toxin
    rc = cli_main(["fluor", str(tmp_path), "--laser", "all", "--json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert out["files_analyzed"] == 1
    assert f_tox.as_posix() in out["uncaged_toxins"]

    # Alias `prism stain --laser 584nm` (red laser!)
    rc_a = cli_main(["stain", str(f_tox), "--laser", "584nm"])
    assert rc_a == 0
    assert "PRISM FLUORESCENCE PROTEIN TAGGING" in capsys.readouterr().out

    # Invalid laser / r0 / top-k / missing path -> exit 2
    for bad_args in (
        ["fluor", str(f_tox), "--laser", "bogus"],
        ["fluor", str(f_tox), "--r0", "0"],
        ["fluor", str(f_tox), "--top-k", "0"],
        ["fluor", str(tmp_path / "missing.py")],
    ):
        with pytest.raises(SystemExit) as exc:
            cli_main(bad_args)
        assert exc.value.code == 2

    # Unreadable file -> exit 1
    with patch("os.open", side_effect=PermissionError("denied")):
        rc_err = cli_main(["fluor", str(f_tox)])
    assert rc_err == 1
    assert "unreadable" in capsys.readouterr().err.lower()

    # Lazy exports on prism package
    assert len(FLUOROPHORE_PANEL) == 6
    assert isinstance(FLUOROPHORE_PANEL[0], FluorophoreSpec)
    assert "GFP" in LASER_PRESETS_NM
    for sym in (
        "FLUOROPHORE_PANEL",
        "DETECTOR_CHANNELS_NM",
        "LASER_PRESETS_NM",
        "FluorophoreSpec",
        "FretPair",
        "UnmixReport",
        "ProteinFoldReport",
        "TaggedCodeProfile",
        "gaussian_spectral_response",
        "build_spillover_matrix",
        "compute_fret_efficiency",
        "nnls_unmix",
        "excite_fluorophores",
        "tag_source_fluorophores",
        "identify_protein_fold",
        "analyze_paths_fluor",
        "format_fluor_report",
    ):
        assert hasattr(prism, sym)


# ---------------------------------------------------------------------------
# 5. Skeptic Audit Regression Tests (v0.15.0 Opus + Astra P0/P1/P2 Hardening)
# ---------------------------------------------------------------------------


def test_skeptic_p0_single_line_toxin_post_sink_guard_and_single_laser() -> None:
    # P0-1: 1-line `eval(input())` MUST be TOXIN_UNCAGED (never SCAFFOLD_FIBROUS!)
    p_one = tag_source_fluorophores("eval(input())\n", "one.py")
    assert p_one.protein_fold.fold_class == "TOXIN_UNCAGED"

    # P0-2: Guard AFTER sink MUST NOT shield it!
    p_after = tag_source_fluorophores("eval(x)\nassert x.isdigit()\n", "after.py")
    assert p_after.protein_fold.shielded_sink_ratio == 0.0
    assert p_after.protein_fold.fold_class == "TOXIN_UNCAGED"

    # Half-guarded (1 guarded + 1 unguarded) MUST stay TOXIN_UNCAGED (not CHAPERONE_GUARD!)
    p_half = tag_source_fluorophores(
        "assert verify_signature(a)\neval(a)\n" + ("\n" * 20) + "eval(b)\n",
        "half.py",
        forster_radius=5.0,
    )
    assert p_half.protein_fold.shielded_sink_ratio == 0.5
    assert p_half.protein_fold.fold_class == "TOXIN_UNCAGED"

    # P0-3: Shooting toxin with UV/blue laser must NOT hide TOXIN_UNCAGED!
    p_uv = tag_source_fluorophores("eval(x)\neval(y)\n", "tox_uv.py", laser="uv")
    assert p_uv.protein_fold.fold_class == "TOXIN_UNCAGED"
    assert p_uv.excited_intensities["RFP"] < 1e-6  # laser physics still faithful!


def test_skeptic_p1_nnls_scale_invariance_kkt_precision_and_overflow() -> None:
    # Scale disparity [1e12, 1] -> exact KKT recovery of BOTH components!
    r1 = nnls_unmix([[1.0, 0.0], [0.0, 1.0]], [1e12, 1.0], tags=["a", "b"])
    assert math.isclose(r1.abundances["a"], 1e12, rel_tol=1e-12)
    assert math.isclose(r1.abundances["b"], 1.0, rel_tol=1e-9)

    # Extreme column scales: 1e308 and 1e-11
    r_big = nnls_unmix([[1e308]], [1e308], tags=["a"])
    assert math.isclose(r_big.abundances["a"], 1.0, rel_tol=1e-12)

    r_sm = nnls_unmix([[1e-11]], [5.0], tags=["a"])
    assert math.isclose(r_sm.abundances["a"], 5e11, rel_tol=1e-12)

    # Mixed tiny/unit column with tol=0
    r_mix = nnls_unmix([[1e-15, 0.0], [0.0, 1.0]], [1e17, 1.0], tags=["a", "b"], tol=0.0)
    assert math.isclose(r_mix.abundances["b"], 1.0, rel_tol=1e-9)
    assert r_mix.abundances["a"] > 1e30

    # Full unrounded precision: M=[[1e7]], y=[1] -> 1e-7; M=[[3]], y=[1] -> exact KKT
    r_prec = nnls_unmix([[1e7]], [1.0], tags=["a"])
    assert math.isclose(r_prec.abundances["a"], 1e-7, rel_tol=1e-12)
    r_third = nnls_unmix([[3.0]], [1.0], tags=["a"])
    assert abs(3.0 * (1.0 - 3.0 * r_third.abundances["a"])) < 1e-12

    # Overflow-safe molar fractions on [1e308, 1e308] & strict JSON rejection of unrepresentable overflow
    r_308 = nnls_unmix([[1.0, 0.0], [0.0, 1.0]], [1e308, 1e308], tags=["a", "b"])
    assert math.isclose(r_308.molar_fractions["a"], 0.5, rel_tol=1e-12)
    json.dumps(r_308.to_dict(), allow_nan=False)

    with pytest.raises(ValueError, match="overflows"):
        nnls_unmix([[0.5]], [1e308], tags=["a"])
    with pytest.raises(ValueError, match="duplicate"):
        nnls_unmix([[1.0, 0.0], [0.0, 1.0]], [1.0, 2.0], tags=["x", "x"])
    with pytest.raises(ValueError):
        nnls_unmix([[1.0]], [1.0], tags=["a"], tol=-1.0)


def test_skeptic_ast_polyglot_fret_and_safe_io_edges() -> None:
    # Bitwise AST BinOp registers OFP; qualified os.kill & subprocess.Popen register RFP; model.eval() does NOT!
    p_ast = tag_source_fluorophores(
        "import os, subprocess\n"
        "def f(a, b, model, pid, cmd):\n"
        "    if not verify_signature(cmd):\n"
        "        raise ValueError('bad')\n"
        "    x = a ^ b\n"
        "    model.eval()\n"
        "    os.kill(pid, 9)\n"
        "    subprocess.Popen(cmd)\n",
        "ast_edges.py",
    )
    assert p_ast.raw_epitope_counts["OFP"] == 1
    assert p_ast.raw_epitope_counts["RFP"] == 2  # os.kill + subprocess.Popen (NOT model.eval!)
    assert p_ast.raw_epitope_counts["BFP"] >= 2  # verify_signature + if-raise guard!

    # JS single-quoted URL 'http://x' MUST NOT swallow eval(p)!
    p_js = tag_source_fluorophores("const u = 'http://x'; eval(p);\n", "app.js")
    assert p_js.raw_epitope_counts["RFP"] == 1

    # Unparseable Python fallback MUST strip # comments!
    p_syn = tag_source_fluorophores("def broken(:\n# never eval() or os.system()\n", "bad.py")
    assert p_syn.raw_epitope_counts["RFP"] == 0

    # Reciprocal sixth power FRET preserves tiny representable efficiency at r=1e26, r0=1
    e_far = compute_fret_efficiency(1e26, 1.0)
    assert e_far > 0.0 and math.isclose(e_far, 1e-156, rel_tol=1e-6)

    # Overflow-safe excite_fluorophores & spillover zero-response validation & bare Path rejection
    with pytest.raises(ValueError, match="overflows"):
        excite_fluorophores({sp.tag: 1e308 for sp in FLUOROPHORE_PANEL}, detectors_nm=[520.0])
    with pytest.raises(ValueError, match="zero observable"):
        build_spillover_matrix([1e308])
    with pytest.raises(ValueError, match="bare str/bytes/Path"):
        analyze_paths_fluor(Path("."))  # type: ignore[arg-type]
