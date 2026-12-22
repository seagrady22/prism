"""Python ctypes differential test lobe for Stage 2 unwired native kernels.

Verifies exact parity between the native shared library (`libprism_native.{dylib,so}`),
live Python `P`, and the frozen kernel fixture (`native/tests/fixtures/kernels_p.json`),
plus ABI error paths, `PRISM_DISABLE_NATIVE=1` fallback, eigenvector residuals/orthonormality,
and adversarial Unicode/UTF-8/line-break/suffix/graph fuzz checks.
"""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import random
import string
import sys

import pytest

from prism._numeric import tarjan_sccs
from prism.bands import SE_BIN_KEYS, _POLES_12, _compute_text_spectrum, _stdlib_classify_pole
from prism.cli import run_repo_xray
from prism.defects import _scan_one_python_file, assess_security_posture
from prism.eidophone import (
    CodeGraph,
    _householder_tridiag,
    _jacobi_eigh,
    _tridiag_ql_eigh,
    find_rootless_cycles,
)
from prism.llm_anatomy import _count_llm_content_hits, infer_llm_band
from prism.skeleton import extract_ast_seam_edges, extract_skeleton
from prism.skeleton_types import (
    _novelty_crest,
    _stem,
    _terms,
    estimate_tokens,
    infer_se_band,
    split_source_lines,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
_LIB_EXT = "dylib" if sys.platform == "darwin" else "so"
LIB_PATH = REPO_ROOT / "native" / "build" / "release" / f"libprism_native.{_LIB_EXT}"
ORACLE_PATH = REPO_ROOT / "native" / "tests" / "fixtures" / "kernels_p.json"
TIER_NAMES = ("low", "elevated", "high")
PRESET_NAMES = ("lean_pocket", "seam_shield", "decompressed_focus")
PAIR_KEYS = (
    "MODEL/TYPES",
    "CONTROLLER/CONTRACT",
    "VIEW/INTERACTION",
    "INTEGRATION/UNIT",
    "DOMAIN/ARCH",
    "PROCESS/DEVOPS",
)
PAIR_STATUS = ("dark", "open_major_only", "minor_only", "closed")
PRISM_OK = 0
PRISM_ERR_INVALID_ARG = 1
PRISM_ERR_ABI_MISMATCH = 2
PRISM_ERR_BUFFER_TOO_SMALL = 3
PRISM_ERR_UNSUPPORTED = 8


class PrismBytes(ctypes.Structure):
    _fields_ = [("ptr", ctypes.c_void_p), ("len", ctypes.c_size_t)]


class PrismOutBuf(ctypes.Structure):
    _fields_ = [("ptr", ctypes.c_void_p), ("len", ctypes.c_size_t), ("cap", ctypes.c_size_t)]


class PrismAbiInfo(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("abi_version", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
    ]


class PrismSpectrumResult(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("lex_tokens", ctypes.c_uint32),
        ("semantic_tokens", ctypes.c_uint32),
        ("risk_tier", ctypes.c_uint8),
        ("recommended_preset", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8 * 2),
        ("shannon_entropy_h", ctypes.c_double),
        ("bnd_pct", ctypes.c_double),
        ("pressure_pct", ctypes.c_double),
        ("tru_mag_pct", ctypes.c_double),
        ("rework_risk_r", ctypes.c_double),
        ("risk_score", ctypes.c_double),
        ("est_rework_prob", ctypes.c_double),
        ("pole_shares", ctypes.c_double * 12),
    ]


class PrismChromaticPairResult(ctypes.Structure):
    _fields_ = [
        ("major_band", ctypes.c_uint8),
        ("minor_band", ctypes.c_uint8),
        ("status", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8),
        ("major_files", ctypes.c_uint32),
        ("minor_files", ctypes.c_uint32),
        ("defects", ctypes.c_uint32),
        ("major_token_pct", ctypes.c_double),
        ("minor_token_pct", ctypes.c_double),
        ("minor_share_of_pair_pct", ctypes.c_double),
        ("bnd_pct", ctypes.c_double),
        ("pressure_to_bnd_r", ctypes.c_double),
    ]


class PrismPostureHotspot(ctypes.Structure):
    _fields_ = [
        ("file_index", ctypes.c_uint32),
        ("semantic_tokens", ctypes.c_uint32),
        ("band", ctypes.c_uint8),
        ("is_trust_boundary", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8 * 6),
        ("risk_score", ctypes.c_double),
        ("pressure_to_bnd_r", ctypes.c_double),
        ("bnd_pct", ctypes.c_double),
        ("pressure_pct", ctypes.c_double),
    ]


class PrismPostureResult(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("white_light_score", ctypes.c_int32),
        ("trust_boundary_score", ctypes.c_int32),
        ("structural_integrity_score", ctypes.c_int32),
        ("white_light_grade", ctypes.c_uint8),
        ("trust_boundary_grade", ctypes.c_uint8),
        ("structural_integrity_grade", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8),
        ("trust_boundary_files", ctypes.c_uint32),
        ("prod_files", ctypes.c_uint32),
        ("dependency_cycles", ctypes.c_uint32),
        ("hotspot_count", ctypes.c_uint32),
        ("tb_hotspot_count", ctypes.c_uint32),
        ("trust_boundary_bnd_pct", ctypes.c_double),
        ("trust_boundary_r", ctypes.c_double),
        ("trust_boundary_tru_err_pct", ctypes.c_double),
        ("major_band_pct", ctypes.c_double),
        ("minor_band_pct", ctypes.c_double),
        ("shannon_entropy_h", ctypes.c_double),
        ("bnd_pct", ctypes.c_double),
        ("pressure_pct", ctypes.c_double),
        ("pressure_to_bnd_r", ctypes.c_double),
        ("tru_pct", ctypes.c_double),
        ("err_pct", ctypes.c_double),
        ("ord_pct", ctypes.c_double),
        ("mean_risk_score", ctypes.c_double),
        ("high_risk_file_pct", ctypes.c_double),
        ("elevated_risk_file_pct", ctypes.c_double),
        ("unit_band_pct", ctypes.c_double),
        ("se_band_pcts", ctypes.c_double * 12),
        ("poles_12_pct", ctypes.c_double * 12),
        ("chromatic_pairs", PrismChromaticPairResult * 6),
    ]


def _load_lib():
    if os.environ.get("PRISM_DISABLE_NATIVE") == "1":
        return None
    if not LIB_PATH.exists():
        return None
    lib = ctypes.CDLL(str(LIB_PATH))
    lib.prism_abi_get_info.argtypes = [ctypes.POINTER(PrismAbiInfo)]
    lib.prism_abi_get_info.restype = ctypes.c_int
    lib.prism_abi_version.argtypes = []
    lib.prism_abi_version.restype = ctypes.c_uint32
    lib.prism_alloc.argtypes = [ctypes.c_size_t]
    lib.prism_alloc.restype = ctypes.c_void_p
    lib.prism_free.argtypes = [ctypes.c_void_p]
    lib.prism_free.restype = None
    lib.prism_estimate_tokens_batch.argtypes = [ctypes.POINTER(PrismBytes), ctypes.c_size_t, ctypes.POINTER(ctypes.c_uint32)]
    lib.prism_estimate_tokens_batch.restype = ctypes.c_int
    lib.prism_split_lines_lf.argtypes = [PrismBytes, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t), ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    lib.prism_split_lines_lf.restype = ctypes.c_int
    lib.prism_stem_word.argtypes = [PrismBytes, ctypes.POINTER(PrismOutBuf)]
    lib.prism_stem_word.restype = ctypes.c_int
    lib.prism_novelty_crest_batch.argtypes = [ctypes.POINTER(PrismBytes), ctypes.c_size_t, ctypes.POINTER(ctypes.c_double)]
    lib.prism_novelty_crest_batch.restype = ctypes.c_int
    lib.prism_extract_terms.argtypes = [PrismBytes, ctypes.POINTER(PrismOutBuf)]
    lib.prism_extract_terms.restype = ctypes.c_int
    lib.prism_infer_se_band_batch.argtypes = [ctypes.POINTER(PrismBytes), ctypes.POINTER(PrismBytes), ctypes.c_size_t, ctypes.POINTER(ctypes.c_uint8)]
    lib.prism_infer_se_band_batch.restype = ctypes.c_int
    lib.prism_classify_pole.argtypes = [PrismBytes, ctypes.POINTER(ctypes.c_uint8)]
    lib.prism_classify_pole.restype = ctypes.c_int
    lib.prism_compute_text_spectrum.argtypes = [PrismBytes, PrismBytes, ctypes.POINTER(PrismSpectrumResult)]
    lib.prism_compute_text_spectrum.restype = ctypes.c_int
    lib.prism_compute_text_spectrum_batch.argtypes = [
        ctypes.POINTER(PrismBytes), ctypes.POINTER(PrismBytes), ctypes.c_size_t, ctypes.POINTER(PrismSpectrumResult),
    ]
    lib.prism_compute_text_spectrum_batch.restype = ctypes.c_int
    lib.prism_assess_security_posture.argtypes = [
        ctypes.POINTER(PrismBytes), ctypes.POINTER(PrismBytes), ctypes.POINTER(ctypes.c_uint32),
        ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
        ctypes.POINTER(PrismPostureResult), ctypes.POINTER(PrismPostureHotspot), ctypes.c_size_t,
        ctypes.POINTER(PrismPostureHotspot), ctypes.c_size_t,
    ]
    lib.prism_assess_security_posture.restype = ctypes.c_int
    lib.prism_count_llm_content_hits.argtypes = [PrismBytes, ctypes.POINTER(ctypes.c_uint32)]
    lib.prism_count_llm_content_hits.restype = ctypes.c_int
    lib.prism_infer_llm_band_batch.argtypes = [
        ctypes.POINTER(PrismBytes), ctypes.POINTER(PrismBytes), ctypes.POINTER(PrismBytes),
        ctypes.POINTER(PrismBytes), ctypes.c_size_t, ctypes.POINTER(ctypes.c_uint8),
    ]
    lib.prism_infer_llm_band_batch.restype = ctypes.c_int
    lib.prism_householder_tridiag.argtypes = [
        ctypes.c_size_t, ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_double),
    ]
    lib.prism_householder_tridiag.restype = ctypes.c_int
    lib.prism_eigh.argtypes = [ctypes.c_size_t, ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_double)]
    lib.prism_eigh.restype = ctypes.c_int
    lib.prism_tridiag_ql_eigh.argtypes = [
        ctypes.c_size_t, ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double), ctypes.c_int32, ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_double),
    ]
    lib.prism_tridiag_ql_eigh.restype = ctypes.c_int
    lib.prism_tarjan_sccs.argtypes = [
        ctypes.c_size_t, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_uint32), ctypes.c_size_t, ctypes.POINTER(ctypes.c_uint32), ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t),
    ]
    lib.prism_tarjan_sccs.restype = ctypes.c_int
    return lib


def _make_pb_array(items: list[str]):
    arr = (PrismBytes * max(1, len(items)))()
    keep = []
    for i, s in enumerate(items):
        b = s.encode("utf-8")
        if b:
            cb = ctypes.create_string_buffer(b, len(b))
            keep.append(cb)
            arr[i] = PrismBytes(ctypes.cast(cb, ctypes.c_void_p), len(b))
        else:
            arr[i] = PrismBytes(None, 0)
    return arr, keep


def _pb_raw(b: bytes):
    if not b:
        return PrismBytes(None, 0), None
    cb = ctypes.create_string_buffer(b, len(b))
    return PrismBytes(ctypes.cast(cb, ctypes.c_void_p), len(b)), cb


def _pb_one(s: str):
    return _pb_raw(s.encode("utf-8"))


def _assert_posture_equal(pr: PrismPostureResult, py_post: dict, hs, tbhs, paths: list[str]) -> None:
    assert pr.white_light_score == py_post["white_light_score"]
    assert pr.trust_boundary_score == py_post["trust_boundary_score"]
    assert pr.structural_integrity_score == py_post["structural_integrity_score"]
    assert chr(pr.white_light_grade) == py_post["white_light_grade"]
    assert chr(pr.trust_boundary_grade) == py_post["trust_boundary_grade"]
    assert chr(pr.structural_integrity_grade) == py_post["structural_integrity_grade"]
    assert pr.trust_boundary_files == py_post["trust_boundary_files"]
    assert pr.prod_files == py_post["prod_files"]
    assert pr.dependency_cycles == py_post["dependency_cycles"]
    assert pr.trust_boundary_bnd_pct == py_post["trust_boundary_bnd_pct"]
    assert pr.trust_boundary_r == py_post["trust_boundary_r"]
    assert pr.trust_boundary_tru_err_pct == py_post["trust_boundary_tru_err_pct"]
    assert pr.major_band_pct == py_post["major_band_pct"]
    assert pr.minor_band_pct == py_post["minor_band_pct"]
    assert pr.shannon_entropy_h == py_post["shannon_entropy_h"]
    assert pr.bnd_pct == py_post["bnd_pct"]
    assert pr.pressure_pct == py_post["pressure_pct"]
    assert pr.pressure_to_bnd_r == py_post["pressure_to_bnd_r"]
    assert pr.tru_pct == py_post["tru_pct"]
    assert pr.err_pct == py_post["err_pct"]
    assert pr.ord_pct == py_post["ord_pct"]
    assert pr.mean_risk_score == py_post["mean_risk_score"]
    assert pr.high_risk_file_pct == py_post["high_risk_file_pct"]
    assert pr.elevated_risk_file_pct == py_post["elevated_risk_file_pct"]
    assert pr.unit_band_pct == py_post["unit_band_pct"]
    for bi, bk in enumerate(SE_BIN_KEYS):
        assert pr.se_band_pcts[bi] == py_post["se_band_pcts"][bk], bk
    for pi, pn in enumerate(_POLES_12):
        assert pr.poles_12_pct[pi] == py_post["poles_12_pct"][pn], pn
    for pi, pk in enumerate(PAIR_KEYS):
        got_p = pr.chromatic_pairs[pi]
        exp_p = py_post["chromatic_pairs"][pk]
        assert SE_BIN_KEYS[got_p.major_band] == exp_p["major_band"]
        assert SE_BIN_KEYS[got_p.minor_band] == exp_p["minor_band"]
        assert PAIR_STATUS[got_p.status] == exp_p["status"]
        assert got_p.major_files == exp_p["major_files"]
        assert got_p.minor_files == exp_p["minor_files"]
        assert got_p.defects == exp_p["defects"]
        assert got_p.major_token_pct == exp_p["major_token_pct"]
        assert got_p.minor_token_pct == exp_p["minor_token_pct"]
        assert got_p.minor_share_of_pair_pct == exp_p["minor_share_of_pair_pct"]
        assert got_p.bnd_pct == exp_p["bnd_pct"]
        assert got_p.pressure_to_bnd_r == exp_p["pressure_to_bnd_r"]
    assert pr.hotspot_count == len(py_post["hotspots"])
    for i, exp_h in enumerate(py_post["hotspots"]):
        gh = hs[i]
        assert paths[gh.file_index] == exp_h["file"]
        assert SE_BIN_KEYS[gh.band] == exp_h["band"]
        assert bool(gh.is_trust_boundary) == exp_h["is_trust_boundary"]
        assert gh.risk_score == exp_h["risk_score"]
        assert gh.pressure_to_bnd_r == exp_h["pressure_to_bnd_r"]
        assert gh.bnd_pct == exp_h["bnd_pct"]
        assert gh.pressure_pct == exp_h["pressure_pct"]
        assert gh.semantic_tokens == exp_h["semantic_tokens"]
    assert pr.tb_hotspot_count == len(py_post["trust_boundary_hotspots"])
    for i, exp_h in enumerate(py_post["trust_boundary_hotspots"]):
        assert paths[tbhs[i].file_index] == exp_h["file"]
        assert tbhs[i].risk_score == exp_h["risk_score"]


def _check_eigh_matrix(native_lib, mat: list[list[float]], exp_ev: list[float], tol: float = 1e-9) -> None:
    n = len(mat)
    flat = (ctypes.c_double * max(1, n * n))()
    for r in range(n):
        for c in range(n):
            flat[r * n + c] = mat[r][c]
    ev = (ctypes.c_double * max(1, n))()
    vec = (ctypes.c_double * max(1, n * n))()
    assert native_lib.prism_eigh(n, flat, ev, vec) == PRISM_OK
    assert len(exp_ev) == n
    for a, b in zip([ev[i] for i in range(n)], exp_ev, strict=True):
        assert abs(a - b) < tol
    # Residual ||M V - V diag(ev)||_max and orthonormality ||V^T V - I||_max
    for col in range(n):
        for r in range(n):
            lhs = sum(mat[r][k] * vec[k * n + col] for k in range(n))
            assert abs(lhs - ev[col] * vec[r * n + col]) < tol
    for c1 in range(n):
        for c2 in range(n):
            dot = sum(vec[r * n + c1] * vec[r * n + c2] for r in range(n))
            assert abs(dot - (1.0 if c1 == c2 else 0.0)) < tol


@pytest.fixture(scope="module")
def native_lib():
    if os.environ.get("PRISM_DISABLE_NATIVE") == "1":
        pytest.skip("PRISM_DISABLE_NATIVE=1 disables native checks cleanly")
    lib = _load_lib()
    if lib is None:
        if os.environ.get("PRISM_REQUIRE_NATIVE") == "1":
            pytest.fail(f"PRISM_REQUIRE_NATIVE=1 but {LIB_PATH} is missing")
        pytest.skip(f"{LIB_PATH} not built")
    return lib


def test_disable_native_env_honored(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    assert _load_lib() is None


def test_abi_contract_and_error_paths(native_lib) -> None:
    info = PrismAbiInfo()
    info.struct_size = ctypes.sizeof(PrismAbiInfo)
    assert native_lib.prism_abi_get_info(ctypes.byref(info)) == PRISM_OK
    assert info.abi_version == native_lib.prism_abi_version() == 1
    assert (info.flags & 0xE) == 0xE  # NO_EXCEPTIONS | LIBC_ONLY | HAS_KERNELS
    assert native_lib.prism_abi_get_info(None) == PRISM_ERR_INVALID_ARG
    info.struct_size = 4
    assert native_lib.prism_abi_get_info(ctypes.byref(info)) == PRISM_ERR_ABI_MISMATCH

    p = native_lib.prism_alloc(64)
    assert p
    native_lib.prism_free(p)
    native_lib.prism_free(None)

    tiny_sp = PrismSpectrumResult()
    tiny_sp.struct_size = 4
    assert native_lib.prism_compute_text_spectrum(PrismBytes(None, 0), PrismBytes(None, 0), ctypes.byref(tiny_sp)) == PRISM_ERR_ABI_MISMATCH

    tiny_pr = PrismPostureResult()
    tiny_pr.struct_size = 4
    assert native_lib.prism_assess_security_posture(
        None, None, None, 0, 0, 0, 5, ctypes.byref(tiny_pr), None, 0, None, 0
    ) == PRISM_ERR_ABI_MISMATCH

    # Tarjan null output guards (Triad w4 fix)
    rp = (ctypes.c_uint32 * 2)(0, 0)
    ns = ctypes.c_size_t(0)
    assert native_lib.prism_tarjan_sccs(1, rp, None, None, 1, None, 2, ctypes.byref(ns)) == PRISM_ERR_INVALID_ARG
    # split_lines_lf buffer-too-small
    sb, ks = _pb_one("a\nb\nc\n")
    st_a = (ctypes.c_size_t * 2)()
    en_a = (ctypes.c_size_t * 2)()
    cnt = ctypes.c_size_t(0)
    assert native_lib.prism_split_lines_lf(sb, st_a, en_a, 2, ctypes.byref(cnt)) == PRISM_ERR_BUFFER_TOO_SMALL
    assert cnt.value == 3
    del ks


def test_python_matches_frozen_kernel_fixtures() -> None:
    """Replay all 12 kernel groups in `native/tests/fixtures/kernels_p.json` against Python.

    Runs unconditionally (including under `PRISM_DISABLE_NATIVE=1` and pure-Python CI jobs)
    so permanent kernel fixture regression coverage is preserved after retiring the Stage 0 harness.
    """
    k = json.loads(ORACLE_PATH.read_text(encoding="utf-8"))

    for row in k["estimate_tokens"]:
        assert estimate_tokens(row["text"]) == row["tokens"]
    for row in k["split_lines_lf"]:
        assert split_source_lines(row["text"]) == row["lines"]
    for row in k["stem"]:
        assert _stem(row["word"]) == row["stem"]
    for row in k["novelty_crest"]:
        assert _novelty_crest(row["text"]) == row["crest"]
    for row in k["terms"]:
        assert sorted(_terms(row["text"])) == row["terms"]
    for row in k["infer_se_band"]:
        assert infer_se_band(row["path"], signature=row["signature"]) == row["band"]
    for row in k["classify_pole"]:
        assert _stdlib_classify_pole(row["tok"]) == row["pole"]
    for row in k["compute_text_spectrum"]:
        assert _compute_text_spectrum(row["text"], row["path"]) == row["spectrum"]
    for row in k["assess_security_posture"]:
        got = assess_security_posture(
            row["sources"], defects=row["defects"], dependency_cycles=row["cycles"]
        )
        assert got == row["posture"], row["name"]
    for row in k["infer_llm_band"]:
        assert (
            infer_llm_band(
                row["path"],
                row["source"],
                title=row["title"],
                vertex_hint=row["vertex_hint"],
            )
            == row["band"]
        )
        assert _count_llm_content_hits(row["source"][:3500]) == row["content_hits"]

    for row in k["eigh"]:
        ev, _ = _jacobi_eigh(row["mat"])
        assert len(ev) == len(row["evals"])
        for a, b in zip(ev, row["evals"], strict=True):
            assert abs(a - b) < 1e-11, row["name"]

    for row in k["tridiag_ql"]:
        kw = {"max_iter": row["max_iter"]} if "max_iter" in row else {}
        ev, _ = _tridiag_ql_eigh(row["diag"], row["off"], **kw)
        assert len(ev) == len(row["evals"])
        for a, b in zip(ev, row["evals"], strict=True):
            assert abs(a - b) < 1e-11, row["name"]

    for row in k["tarjan"]:
        n = row["n"]
        adj: list[list[int]] = [[] for _ in range(n)]
        edges = []
        for u, v, w in row["edges"]:
            adj[u].append(v)
            edges.append((u, v, float(w)))
        assert tarjan_sccs(n, adj) == row["sccs"], row["name"]
        g = CodeGraph(
            root="",
            nodes=tuple(f"m{i}.py" for i in range(n)),
            test_nodes=(),
            directed_edges=tuple(edges),
            undirected_adj=(),
            test_to_src={},
            components=(),
            isolated_indices=(),
        )
        assert find_rootless_cycles(g) == row["rootless"], row["name"]

    assert k["cli_max_files_floor"]["equal"] is True


def test_native_matches_frozen_stage0_oracle(native_lib) -> None:
    """Compare native C++ directly against frozen `native/tests/fixtures/kernels_p.json` (independent of live Python)."""
    oracle = json.loads(ORACLE_PATH.read_text(encoding="utf-8"))

    # 1. estimate_tokens
    rows = oracle["estimate_tokens"]
    arr, kp = _make_pb_array([r["text"] for r in rows])
    out = (ctypes.c_uint32 * len(rows))()
    assert native_lib.prism_estimate_tokens_batch(arr, len(rows), out) == PRISM_OK
    for i, r in enumerate(rows):
        assert out[i] == r["tokens"]
    del kp

    # 2. split_lines_lf
    for r in oracle["split_lines_lf"]:
        sb, ks = _pb_one(r["text"])
        cnt = ctypes.c_size_t(0)
        assert native_lib.prism_split_lines_lf(sb, None, None, 0, ctypes.byref(cnt)) == PRISM_OK
        assert cnt.value == len(r["lines"])
        st_a = (ctypes.c_size_t * max(1, cnt.value))()
        en_a = (ctypes.c_size_t * max(1, cnt.value))()
        assert native_lib.prism_split_lines_lf(sb, st_a, en_a, cnt.value, ctypes.byref(cnt)) == PRISM_OK
        raw = r["text"].encode("utf-8")
        assert [raw[st_a[j]:en_a[j]].decode("utf-8") for j in range(cnt.value)] == r["lines"]
        del ks

    # 3. compute_text_spectrum (batch API!)
    srows = oracle["compute_text_spectrum"]
    sa, ksa = _make_pb_array([r["text"] for r in srows])
    pa, kpa = _make_pb_array([r["path"] for r in srows])
    sres = (PrismSpectrumResult * len(srows))()
    for i in range(len(srows)):
        sres[i].struct_size = ctypes.sizeof(PrismSpectrumResult)
    assert native_lib.prism_compute_text_spectrum_batch(sa, pa, len(srows), sres) == PRISM_OK
    for i, r in enumerate(srows):
        exp = r["spectrum"]
        assert sres[i].lex_tokens == exp["lex_tokens"]
        assert sres[i].semantic_tokens == exp["semantic_tokens"]
        assert sres[i].shannon_entropy_h == exp["shannon_entropy_h"]
        assert sres[i].bnd_pct == exp["bnd_pct"]
        assert sres[i].pressure_pct == exp["pressure_pct"]
        assert sres[i].tru_mag_pct == exp["tru_mag_pct"]
        assert sres[i].rework_risk_r == exp["rework_risk_r"]
        assert sres[i].risk_score == exp["risk_score"]
        assert sres[i].est_rework_prob == exp["est_rework_prob"]
        assert TIER_NAMES[sres[i].risk_tier] == exp["risk_tier"]
        assert PRESET_NAMES[sres[i].recommended_preset] == exp["recommended_preset"]
        for pi, pn in enumerate(_POLES_12):
            assert sres[i].pole_shares[pi] == exp["pole_shares"][pn]
    del ksa, kpa

    # 4. assess_security_posture against frozen oracle
    for r in oracle["assess_security_posture"]:
        paths = sorted(r["sources"])
        srcs = [r["sources"][p] for p in paths]
        def_counts = {p: 0 for p in paths}
        for d in r["defects"]:
            def_counts[d["file"]] = def_counts.get(d["file"], 0) + 1
        pa, kpa = _make_pb_array(paths)
        sa, ksa = _make_pb_array(srcs)
        fdefs = (ctypes.c_uint32 * max(1, len(paths)))(*[def_counts[p] for p in paths])
        pr = PrismPostureResult()
        pr.struct_size = ctypes.sizeof(PrismPostureResult)
        hs = (PrismPostureHotspot * 5)()
        tbhs = (PrismPostureHotspot * 5)()
        assert native_lib.prism_assess_security_posture(
            pa if paths else None, sa if paths else None, fdefs if paths else None,
            len(paths), len(r["defects"]), r["cycles"], 5, ctypes.byref(pr), hs, 5, tbhs, 5
        ) == PRISM_OK
        _assert_posture_equal(pr, r["posture"], hs, tbhs, paths)
        del kpa, ksa

    # 5. householder_tridiag + tridiag_ql_eigh (incl. max_iter=1 fallback) + eigh
    for r in oracle["eigh"]:
        mat = r["mat"]
        n = len(mat)
        _check_eigh_matrix(native_lib, mat, r["evals"], tol=1e-10)
        if n >= 2:
            flat = (ctypes.c_double * (n * n))(*[v for row in mat for v in row])
            d_c = (ctypes.c_double * n)()
            e_c = (ctypes.c_double * (n - 1))()
            q_c = (ctypes.c_double * (n * n))()
            assert native_lib.prism_householder_tridiag(n, flat, d_c, e_c, q_c) == PRISM_OK
            py_d, py_e, _ = _householder_tridiag(mat)
            for a, b in zip([d_c[i] for i in range(n)], py_d, strict=True):
                assert abs(a - b) < 1e-10
            for a, b in zip([e_c[i] for i in range(n - 1)], py_e, strict=True):
                assert abs(a - b) < 1e-10
    for r in oracle["tridiag_ql"]:
        n = len(r["diag"])
        d_c = (ctypes.c_double * max(1, n))(*r["diag"])
        o_c = (ctypes.c_double * max(1, len(r["off"])))(*r["off"])
        ev_c = (ctypes.c_double * max(1, n))()
        vec_c = (ctypes.c_double * max(1, n * n))()
        mi = r.get("max_iter", 60)
        assert native_lib.prism_tridiag_ql_eigh(n, d_c, o_c, None, mi, ev_c, vec_c) == PRISM_OK
        for a, b in zip([ev_c[i] for i in range(n)], r["evals"], strict=True):
            assert abs(a - b) < 1e-10


def test_native_matches_real_prism_py_and_md_files(native_lib) -> None:
    """Differential parity on EVERY .py in prism/ and .md in docs/ (real production corpus)."""
    py_files = sorted((REPO_ROOT / "prism").glob("*.py"))
    md_files = sorted((REPO_ROOT / "docs").glob("*.md"))
    files = py_files + md_files
    paths = [p.relative_to(REPO_ROOT).as_posix() for p in files]
    srcs = [p.read_text(encoding="utf-8") for p in files]

    p_arr, kp = _make_pb_array(srcs)
    pa, kpa = _make_pb_array(paths)
    ea, kea = _make_pb_array([""] * len(paths))

    out_t = (ctypes.c_uint32 * len(srcs))()
    assert native_lib.prism_estimate_tokens_batch(p_arr, len(srcs), out_t) == PRISM_OK
    for i, s in enumerate(srcs):
        assert out_t[i] == estimate_tokens(s), paths[i]

    out_c = (ctypes.c_double * len(srcs))()
    assert native_lib.prism_novelty_crest_batch(p_arr, len(srcs), out_c) == PRISM_OK
    for i, s in enumerate(srcs):
        assert out_c[i] == _novelty_crest(s), paths[i]

    out_b = (ctypes.c_uint8 * len(paths))()
    assert native_lib.prism_infer_se_band_batch(pa, ea, len(paths), out_b) == PRISM_OK
    for i, p in enumerate(paths):
        assert SE_BIN_KEYS[out_b[i]] == infer_se_band(p), p

    out_lb = (ctypes.c_uint8 * len(paths))()
    assert native_lib.prism_infer_llm_band_batch(pa, p_arr, ea, ea, len(paths), out_lb) == PRISM_OK
    for i, (p, s) in enumerate(zip(paths, srcs, strict=True)):
        assert SE_BIN_KEYS[out_lb[i]] == infer_llm_band(p, s), p

    sres = (PrismSpectrumResult * len(srcs))()
    for i in range(len(srcs)):
        sres[i].struct_size = ctypes.sizeof(PrismSpectrumResult)
    assert native_lib.prism_compute_text_spectrum_batch(p_arr, pa, len(srcs), sres) == PRISM_OK
    for i, (p, s) in enumerate(zip(paths, srcs, strict=True)):
        py = _compute_text_spectrum(s, p)
        assert sres[i].lex_tokens == py["lex_tokens"], p
        assert sres[i].semantic_tokens == py["semantic_tokens"], p
        assert sres[i].shannon_entropy_h == py["shannon_entropy_h"], p
        assert sres[i].bnd_pct == py["bnd_pct"], p
        assert sres[i].pressure_pct == py["pressure_pct"], p
        assert sres[i].tru_mag_pct == py["tru_mag_pct"], p
        assert sres[i].rework_risk_r == py["rework_risk_r"], p
        assert sres[i].risk_score == py["risk_score"], p
        assert sres[i].est_rework_prob == py["est_rework_prob"], p
        assert TIER_NAMES[sres[i].risk_tier] == py["risk_tier"], p
        assert PRESET_NAMES[sres[i].recommended_preset] == py["recommended_preset"], p
        for pi, pn in enumerate(_POLES_12):
            assert sres[i].pole_shares[pi] == py["pole_shares"][pn], (p, pn)

        # split_lines_lf + terms across ALL .py and .md files
        sb, ks = _pb_one(s)
        cnt = ctypes.c_size_t(0)
        assert native_lib.prism_split_lines_lf(sb, None, None, 0, ctypes.byref(cnt)) == PRISM_OK
        st_arr = (ctypes.c_size_t * max(1, cnt.value))()
        en_arr = (ctypes.c_size_t * max(1, cnt.value))()
        assert native_lib.prism_split_lines_lf(sb, st_arr, en_arr, cnt.value, ctypes.byref(cnt)) == PRISM_OK
        raw_b = s.encode("utf-8")
        assert [raw_b[st_arr[j]:en_arr[j]].decode("utf-8") for j in range(cnt.value)] == split_source_lines(s), p

        cap = len(raw_b) * 4 + 256
        obuf = ctypes.create_string_buffer(cap)
        ob = PrismOutBuf(ctypes.cast(obuf, ctypes.c_void_p), 0, cap)
        st = native_lib.prism_extract_terms(sb, ctypes.byref(ob))
        if s.isascii():
            assert st == PRISM_OK, p
            got_t = obuf.raw[:ob.len].decode("utf-8").split("\n") if ob.len else []
            assert got_t == sorted(_terms(s)), p
        else:
            assert st == PRISM_ERR_UNSUPPORTED, p
        del ks

    sources_map = dict(zip(paths, srcs, strict=True))
    py_post = assess_security_posture(sources_map, dependency_cycles=1)
    fdefs = (ctypes.c_uint32 * len(paths))()
    pr = PrismPostureResult()
    pr.struct_size = ctypes.sizeof(PrismPostureResult)
    hs = (PrismPostureHotspot * 5)()
    tbhs = (PrismPostureHotspot * 5)()
    assert native_lib.prism_assess_security_posture(
        pa, p_arr, fdefs, len(paths), 0, 1, 5, ctypes.byref(pr), hs, 5, tbhs, 5
    ) == PRISM_OK
    _assert_posture_equal(pr, py_post, hs, tbhs, paths)
    del kp, kpa, kea


def test_native_adversarial_unicode_and_fuzz(native_lib) -> None:
    """Adversarial Unicode (İ/ı/ſ/Kelvin/NBSP/emoji/invalid UTF-8), suffix stems, line breaks, eigh, tarjan."""
    rng = random.Random(20261218)

    # Stem with real English suffixes & -ss guard
    stem_bases = ["class", "pass", "loss", "mass", "refus", "pag", "runn", "tr", "stud", "act", "comput", "box", "cach", "a", "ab"]
    stem_sufs = ["", "s", "es", "e", "ed", "ing", "ion", "ies", "ions", "ings", "inged", "sses"]
    for _ in range(250):
        w = rng.choice(stem_bases) + rng.choice(stem_sufs)
        wb, kw = _pb_one(w)
        buf = ctypes.create_string_buffer(len(w) + 8)
        ob = PrismOutBuf(ctypes.cast(buf, ctypes.c_void_p), 0, len(w) + 8)
        assert native_lib.prism_stem_word(wb, ctypes.byref(ob)) == PRISM_OK
        assert buf.raw[:ob.len].decode("utf-8") == _stem(w), w
        del kw

    # Triad w5 F1/F2/F3 regressions: emoji adjacency, NBSP/U+3000 vertex_hint trim, Kelvin sign, invalid UTF-8
    unicode_cases = [
        ("src/x.py", "prompt😀 exact_match", "", "eval\u00a0"),
        ("src/x.py", "x = 1", "", "\u3000dataset\u2028"),
        ("src/x.py", "P\u0130I quant\u0131ze \u017fwe-bench", "", ""),
        ("src/x.py", "\u212aey eval_suite", "", ""),
        ("src/x.py", "prompt\u0301 exact_match", "", "  eval  "),
    ]
    for path, src, title, vh in unicode_cases:
        pa, kp = _make_pb_array([path])
        sa, ks = _make_pb_array([src])
        ta, kt = _make_pb_array([title])
        va, kv = _make_pb_array([vh])
        out = (ctypes.c_uint8 * 1)()
        assert native_lib.prism_infer_llm_band_batch(pa, sa, ta, va, 1, out) == PRISM_OK
        assert SE_BIN_KEYS[out[0]] == infer_llm_band(path, src, title=title, vertex_hint=vh), (path, src, vh)
        del kp, ks, kt, kv

    # Invalid UTF-8 bytes must not crash or overflow (ASan/UBSan-safe handling)
    bad_utf8 = b"\xff\xfe\x80\xc0\xaf eval \xed\xa0\x80\xf4\x90\x80\x80"
    bb, kb = _pb_raw(bad_utf8)
    out_cnt = (ctypes.c_uint32 * 12)()
    assert native_lib.prism_count_llm_content_hits(bb, out_cnt) == PRISM_OK
    sp = PrismSpectrumResult()
    sp.struct_size = ctypes.sizeof(PrismSpectrumResult)
    assert native_lib.prism_compute_text_spectrum(bb, PrismBytes(None, 0), ctypes.byref(sp)) == PRISM_OK
    del kb

    # CRLF / lone-CR / Unicode line breaks
    for txt in ("a\r\nb\rc\nd\r\n", "\r\r\r", "x\x0cy\u2028z\u2029w", ""):
        sb, ks = _pb_one(txt)
        cnt = ctypes.c_size_t(0)
        assert native_lib.prism_split_lines_lf(sb, None, None, 0, ctypes.byref(cnt)) == PRISM_OK
        st_a = (ctypes.c_size_t * max(1, cnt.value))()
        en_a = (ctypes.c_size_t * max(1, cnt.value))()
        assert native_lib.prism_split_lines_lf(sb, st_a, en_a, cnt.value, ctypes.byref(cnt)) == PRISM_OK
        raw = txt.encode("utf-8")
        assert [raw[st_a[j]:en_a[j]].decode("utf-8") for j in range(cnt.value)] == split_source_lines(txt)
        del ks

    # 250 pole classifications incl. Unicode tokens
    uni_toks = ["\\forall", "\\section*", "\\error", "set_error", "my-ok", "FooBar", "12.34", "==", "\n  ", "café", "αβγ", "日本", "a\u00a0"]
    for _ in range(250):
        tok = rng.choice(uni_toks)
        tb, kt = _pb_one(tok)
        pid = ctypes.c_uint8(255)
        assert native_lib.prism_classify_pole(tb, ctypes.byref(pid)) == PRISM_OK
        assert _POLES_12[pid.value] == _stdlib_classify_pole(tok), tok
        del kt

    # 150 random symmetric matrices with eigenvector residual & orthonormality checks
    for _ in range(150):
        n = rng.randint(0, 15)
        mat = [[0.0] * n for _ in range(n)]
        for i in range(n):
            for j in range(i, n):
                v = rng.uniform(-5.0, 5.0)
                mat[i][j] = mat[j][i] = v
        py_ev, _ = _jacobi_eigh(mat)
        _check_eigh_matrix(native_lib, mat, py_ev, tol=1e-9)

    # 100 random directed graphs for Tarjan SCC + full membership relabeling invariance (Triad w2)
    for _ in range(100):
        n = rng.randint(0, 30)
        adj = [[] for _ in range(n)]
        rp = [0]
        ci = []
        for u in range(n):
            for _ in range(rng.randint(0, min(5, n))):
                v = rng.randrange(n)
                adj[u].append(v)
                ci.append(v)
            rp.append(len(ci))
        rp_c = (ctypes.c_uint32 * len(rp))(*rp)
        ci_c = (ctypes.c_uint32 * max(1, len(ci)))(*ci) if ci else None
        on_c = (ctypes.c_uint32 * max(1, n))()
        oo_c = (ctypes.c_uint32 * (n + 1))()
        ns_c = ctypes.c_size_t(0)
        assert native_lib.prism_tarjan_sccs(n, rp_c, ci_c, on_c, n, oo_c, n + 1, ctypes.byref(ns_c)) == PRISM_OK
        got = [[on_c[j] for j in range(oo_c[i], oo_c[i + 1])] for i in range(ns_c.value)]
        assert got == tarjan_sccs(n, adj)
        # Relabeling invariance on full node membership sets
        if n >= 2:
            perm = list(range(n))
            rng.shuffle(perm)
            adj2 = [[] for _ in range(n)]
            for u in range(n):
                for v in adj[u]:
                    adj2[perm[u]].append(perm[v])
            s1 = {frozenset(perm[x] for x in c) for c in got}
            s2 = {frozenset(c) for c in tarjan_sccs(n, adj2)}
            assert s1 == s2


def test_live_oracle_gap_supplements(tmp_path: Path) -> None:
    """Live regression checks for max_files floor and Try vs TryStar asymmetry."""
    # 1. Live cli.py:278 max_files=max(max_files, 1000) floor check
    (tmp_path / "target.py").write_text("VAL = 1\n", encoding="utf-8")
    for i in range(5):
        (tmp_path / f"c{i}.py").write_text("import target\n", encoding="utf-8")
    assert run_repo_xray(tmp_path, max_files=2)["architecture"] == run_repo_xray(tmp_path, max_files=1000)["architecture"]

    # 2. Live Try vs TryStar asymmetry check
    src_try = (
        "import os\ndef f(p):\n    fd = os.open(p, os.O_RDONLY)\n"
        "    try:\n        os.write(fd, b'hi')\n        os.close(fd)\n        do_more()\n"
        "    except OSError:\n        os.close(fd)\n        raise\n"
    )
    assert [d["scar_type"] for d in _scan_one_python_file("a.py", src_try)] == ["double_os_close_in_except"]
    if sys.version_info >= (3, 11):
        assert _scan_one_python_file("a.py", src_try.replace("except OSError:", "except* OSError:")) == []
    else:
        assert _scan_one_python_file("a.py", src_try.replace("except OSError:", "except* OSError:")) is None

    # 3. Live skeleton.py:1109 Try vs TryStar seam asymmetry
    s_c = "def caller(x):\n    try:\n        from other import helper\n        helper()\n    except Exception:\n        pass\n    helper()\ndef helper():\n    return 1\n"
    assert dict(extract_ast_seam_edges(extract_skeleton(s_c, "c.py"), {"c.py": s_c})[0]) == {}
    if sys.version_info >= (3, 11):
        s_cs = s_c.replace("except Exception:", "except* Exception:")
        assert dict(extract_ast_seam_edges(extract_skeleton(s_cs, "c.py"), {"c.py": s_cs})[0]) == {"c.py::caller": [("c.py::helper", "local_call:helper")]}


def test_native_review_regressions(native_lib) -> None:
    """Regressions for bugs found during skeptical review (suffixes, Unicode tables, FMA, null-ptr, CSR)."""
    # 1. infer_se_band: exact 14 test suffixes + _test.go negative check
    se_paths = [
        "a_test.py", "a_test.rs", "a_test.cpp", "a_test.cc", "a_test.h", "a_test.hpp",
        "a.test.ts", "a.test.tsx", "a.test.js", "a.test.mjs",
        "a.spec.ts", "a.spec.tsx", "a.spec.js", "a.spec.mjs",
        "a_test.go",
    ]
    pa, kp = _make_pb_array(se_paths)
    ea, ke = _make_pb_array([""] * len(se_paths))
    out_b = (ctypes.c_uint8 * len(se_paths))()
    assert native_lib.prism_infer_se_band_batch(pa, ea, len(se_paths), out_b) == PRISM_OK
    for i, p in enumerate(se_paths):
        assert SE_BIN_KEYS[out_b[i]] == infer_se_band(p), p
    del kp, ke

    # 2. assess_security_posture: C++/JS test posture parity + per-element null pointer guard
    for sources in (
        {"a_test.cc": "TEST(X, Y) { EXPECT_EQ(1, 1); }\n" * 5, "a.cc": "int f() { return 1; }\n" * 10},
        {"a.test.js": "test('x', () => expect(1).toBe(1));\n" * 5, "a.js": "export const f = () => 1;\n" * 10},
        {"a_test.go": "func TestX(t *testing.T) {}\n" * 5, "a.go": "func f() int { return 1 }\n" * 10},
    ):
        paths = sorted(sources)
        srcs = [sources[p] for p in paths]
        pa, kp = _make_pb_array(paths)
        sa, ks = _make_pb_array(srcs)
        fd = (ctypes.c_uint32 * len(paths))()
        pr = PrismPostureResult()
        pr.struct_size = ctypes.sizeof(PrismPostureResult)
        hs = (PrismPostureHotspot * 5)()
        tbhs = (PrismPostureHotspot * 5)()
        assert native_lib.prism_assess_security_posture(
            pa, sa, fd, len(paths), 0, 0, 5, ctypes.byref(pr), hs, 5, tbhs, 5
        ) == PRISM_OK
        _assert_posture_equal(pr, assess_security_posture(sources), hs, tbhs, paths)
        del kp, ks

    bad_pa = (PrismBytes * 2)(PrismBytes(None, 5), PrismBytes(None, 5))
    bad_sa = (PrismBytes * 2)(PrismBytes(None, 5), PrismBytes(None, 5))
    pr_null = PrismPostureResult()
    pr_null.struct_size = ctypes.sizeof(PrismPostureResult)
    assert native_lib.prism_assess_security_posture(
        bad_pa, bad_sa, None, 2, 0, 0, 5, ctypes.byref(pr_null), None, 0, None, 0
    ) == PRISM_ERR_INVALID_ARG

    # 3. tarjan_sccs: reject row_ptr[0] != 0
    rp_bad = (ctypes.c_uint32 * 3)(5, 5, 5)
    ci_bad = (ctypes.c_uint32 * 5)(0, 0, 0, 0, 0)
    on = (ctypes.c_uint32 * 2)()
    oo = (ctypes.c_uint32 * 3)()
    ns = ctypes.c_size_t(0)
    assert native_lib.prism_tarjan_sccs(2, rp_bad, ci_bad, on, 2, oo, 3, ctypes.byref(ns)) == PRISM_ERR_INVALID_ARG

    # 4. novelty_crest: FMA boundary regression (matches pip corpus 0.2966 and 0.7437)
    # Build exact n=2000, uniq=615, long=553 -> 0.2966 (not 0.2967 under ARM64 FMA!)
    long_uniq = [f"longword_{i:03d}" for i in range(553)]
    short_uniq = [f"s{i:02d}" for i in range(62)]
    fma_txt = " ".join(long_uniq + short_uniq + ["s00"] * (2000 - 615))
    sb, ks = _pb_one(fma_txt)
    nc_out = (ctypes.c_double * 1)()
    assert native_lib.prism_novelty_crest_batch(ctypes.byref(sb), 1, nc_out) == PRISM_OK
    assert nc_out[0] == _novelty_crest(fma_txt) == 0.2966
    del ks
    fma_txt2 = " ".join([f"longword{i}" for i in range(4)] + ["aaa", "bbb", "ccc", "ccc"])
    sb2, ks2 = _pb_one(fma_txt2)
    assert native_lib.prism_novelty_crest_batch(ctypes.byref(sb2), 1, nc_out) == PRISM_OK
    assert nc_out[0] == _novelty_crest(fma_txt2) == 0.7437
    del ks2

    # 5. compute_text_spectrum & classify_pole: Unicode decimal digits (\d) and str.isdigit()
    for txt in ("x = ၀\n", "၀၀.၁၂ + ٢ + β\n", "a = ² + ①\n"):
        sb, ks = _pb_one(txt)
        pb, kp = _pb_one("a.py")
        sp = PrismSpectrumResult()
        sp.struct_size = ctypes.sizeof(PrismSpectrumResult)
        assert native_lib.prism_compute_text_spectrum(sb, pb, ctypes.byref(sp)) == PRISM_OK
        py = _compute_text_spectrum(txt, "a.py")
        assert sp.lex_tokens == py["lex_tokens"]
        assert sp.semantic_tokens == py["semantic_tokens"]
        assert sp.shannon_entropy_h == py["shannon_entropy_h"]
        for pi, pn in enumerate(_POLES_12):
            assert sp.pole_shares[pi] == py["pole_shares"][pn], (txt, pn)
        del ks, kp
    for tok in ("၀", "٢", "²", "①"):
        tb, kt = _pb_one(tok)
        pid = ctypes.c_uint8(255)
        assert native_lib.prism_classify_pole(tb, ctypes.byref(pid)) == PRISM_OK
        assert _POLES_12[pid.value] == _stdlib_classify_pole(tok)
        del kt

    # 6. LLM content hits: exact Unicode \w (incl. BOM U+FEFF) + vertex_hint plain lowercase
    for s in (
        "ppo\ufeffeval_suite", "ppo\u0903eval_suite", "ppo\u02d8eval_suite",
        "ppo\u2160eval_suite", "ppo\u2460eval_suite", "ppo\u309b", "ppo\u0387",
        "ppo\u037e", "ppo\u104b", "ppo\u1361", "ppo\u169b", "ppo\u2e2e",
        "ppo\ua92e", "ppo\ufe50", "ppo\ufe63", "ppo\U00010100",
    ):
        sb, ks = _pb_one(s)
        out_c = (ctypes.c_uint32 * 12)()
        assert native_lib.prism_count_llm_content_hits(sb, out_c) == PRISM_OK
        assert list(out_c) == list(_count_llm_content_hits(s)), repr(s)
        del ks

    pa, kp = _make_pb_array(["a/x.py"])
    ea, ke = _make_pb_array([""])
    va, kv = _make_pb_array(["data\u017fet"])
    out_lb = (ctypes.c_uint8 * 1)()
    assert native_lib.prism_infer_llm_band_batch(pa, ea, ea, va, 1, out_lb) == PRISM_OK
    assert SE_BIN_KEYS[out_lb[0]] == infer_llm_band("a/x.py", "", vertex_hint="data\u017fet") == "MODEL"
    del kp, ke, kv
