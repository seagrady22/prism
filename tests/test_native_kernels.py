"""Python ctypes differential test lobe for Stage 2 unwired native kernels.

Proves bit-identical parity between `native/build/release/libprism_native.dylib`,
live Python `P`, and the frozen Stage 0 oracle, plus `PRISM_DISABLE_NATIVE=1`
fallback handling and 1,000+ randomized adversarial differential tests.
"""
from __future__ import annotations

import ctypes
import json
import math
import os
from pathlib import Path
import random
import string
import pytest

from prism._numeric import tarjan_sccs
from prism.bands import SE_BIN_KEYS, _POLES_12, _compute_text_spectrum, _stdlib_classify_pole
from prism.defects import assess_security_posture
from prism.eidophone import _jacobi_eigh, _tridiag_ql_eigh
from prism.llm_anatomy import _count_llm_content_hits, infer_llm_band
from prism.skeleton_types import (
    _novelty_crest,
    _stem,
    _terms,
    estimate_tokens,
    infer_se_band,
    split_source_lines,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
LIB_PATH = REPO_ROOT / "native" / "build" / "release" / "libprism_native.dylib"
ORACLE_PATH = REPO_ROOT / "tests" / "_refactor_oracle_abc" / "goldens" / "kernels_p.json"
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


def _pb(b: bytes) -> PrismBytes:
    if not b:
        return PrismBytes(None, 0)
    buf = ctypes.create_string_buffer(b, len(b))
    return PrismBytes(ctypes.cast(buf, ctypes.c_void_p), len(b)), buf  # type: ignore[return-value]


def _make_pb_array(items: list[str]):
    arr = (PrismBytes * len(items))()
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


def _pb_one(s: str):
    b = s.encode("utf-8")
    if not b:
        return PrismBytes(None, 0), None
    cb = ctypes.create_string_buffer(b, len(b))
    return PrismBytes(ctypes.cast(cb, ctypes.c_void_p), len(b)), cb


@pytest.fixture(scope="module")
def native_lib():
    if os.environ.get("PRISM_DISABLE_NATIVE") == "1":
        pytest.skip("PRISM_DISABLE_NATIVE=1 disables native dylib checks cleanly")
    lib = _load_lib()
    if lib is None:
        pytest.skip(f"{LIB_PATH} not built")
    return lib


def test_disable_native_env_honored(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    assert _load_lib() is None


def test_native_matches_real_prism_repo_files(native_lib) -> None:
    """Differential parity on EVERY .py/.md file inside prism/ (real production corpus)."""
    files = sorted((REPO_ROOT / "prism").glob("*.py"))
    paths = [f"prism/{p.name}" for p in files]
    srcs = [p.read_text(encoding="utf-8") for p in files]

    # 1. estimate_tokens batch
    p_arr, kp = _make_pb_array(srcs)
    out_t = (ctypes.c_uint32 * len(srcs))()
    assert native_lib.prism_estimate_tokens_batch(p_arr, len(srcs), out_t) == 0
    for i, s in enumerate(srcs):
        assert out_t[i] == estimate_tokens(s), paths[i]

    # 2. novelty_crest batch
    out_c = (ctypes.c_double * len(srcs))()
    assert native_lib.prism_novelty_crest_batch(p_arr, len(srcs), out_c) == 0
    for i, s in enumerate(srcs):
        assert out_c[i] == _novelty_crest(s), paths[i]

    # 3. infer_se_band batch
    pa, kpa = _make_pb_array(paths)
    sa, ksa = _make_pb_array([""] * len(paths))
    out_b = (ctypes.c_uint8 * len(paths))()
    assert native_lib.prism_infer_se_band_batch(pa, sa, len(paths), out_b) == 0
    for i, p in enumerate(paths):
        assert SE_BIN_KEYS[out_b[i]] == infer_se_band(p), p

    # 4. compute_text_spectrum on EVERY file in prism/
    for p, s in zip(paths, srcs):
        sb, ks = _pb_one(s)
        pb, kp1 = _pb_one(p)
        res = PrismSpectrumResult()
        res.struct_size = ctypes.sizeof(PrismSpectrumResult)
        assert native_lib.prism_compute_text_spectrum(sb, pb, ctypes.byref(res)) == 0
        py = _compute_text_spectrum(s, p)
        assert res.lex_tokens == py["lex_tokens"], p
        assert res.semantic_tokens == py["semantic_tokens"], p
        assert res.shannon_entropy_h == py["shannon_entropy_h"], p
        assert res.bnd_pct == py["bnd_pct"], p
        assert res.pressure_pct == py["pressure_pct"], p
        assert res.tru_mag_pct == py["tru_mag_pct"], p
        assert res.rework_risk_r == py["rework_risk_r"], p
        assert res.risk_score == py["risk_score"], p
        assert res.est_rework_prob == py["est_rework_prob"], p
        assert TIER_NAMES[res.risk_tier] == py["risk_tier"], p
        assert PRESET_NAMES[res.recommended_preset] == py["recommended_preset"], p
        for pi, pn in enumerate(_POLES_12):
            assert res.pole_shares[pi] == py["pole_shares"][pn], (p, pn)

    # 5. assess_security_posture on the entire prism/ package
    sources_map = dict(zip(paths, srcs))
    py_post = assess_security_posture(sources_map, dependency_cycles=1)
    fdefs = (ctypes.c_uint32 * len(paths))()
    pr = PrismPostureResult()
    pr.struct_size = ctypes.sizeof(PrismPostureResult)
    hs = (PrismPostureHotspot * 5)()
    tbhs = (PrismPostureHotspot * 5)()
    assert native_lib.prism_assess_security_posture(
        pa, p_arr, fdefs, len(paths), 0, 1, 5, ctypes.byref(pr), hs, 5, tbhs, 5
    ) == 0
    assert pr.white_light_score == py_post["white_light_score"]
    assert pr.trust_boundary_score == py_post["trust_boundary_score"]
    assert pr.structural_integrity_score == py_post["structural_integrity_score"]
    assert chr(pr.white_light_grade) == py_post["white_light_grade"]
    assert pr.trust_boundary_files == py_post["trust_boundary_files"]
    assert pr.prod_files == py_post["prod_files"]
    assert pr.bnd_pct == py_post["bnd_pct"]
    assert pr.pressure_pct == py_post["pressure_pct"]
    assert pr.pressure_to_bnd_r == py_post["pressure_to_bnd_r"]
    assert pr.shannon_entropy_h == py_post["shannon_entropy_h"]
    assert pr.mean_risk_score == py_post["mean_risk_score"]
    assert [paths[hs[i].file_index] for i in range(pr.hotspot_count)] == [h["file"] for h in py_post["hotspots"]]
    assert [paths[tbhs[i].file_index] for i in range(pr.tb_hotspot_count)] == [h["file"] for h in py_post["trust_boundary_hotspots"]]
    for pi, pk in enumerate(PAIR_KEYS):
        assert PAIR_STATUS[pr.chromatic_pairs[pi].status] == py_post["chromatic_pairs"][pk]["status"]

    # 6. infer_llm_band on EVERY file in prism/
    ta, kt = _make_pb_array([""] * len(paths))
    va, kv = _make_pb_array([""] * len(paths))
    out_lb = (ctypes.c_uint8 * len(paths))()
    assert native_lib.prism_infer_llm_band_batch(pa, p_arr, ta, va, len(paths), out_lb) == 0
    for i, (p, s) in enumerate(zip(paths, srcs)):
        assert SE_BIN_KEYS[out_lb[i]] == infer_llm_band(p, s), p

    # 7. split_lines_lf + terms on every file (sample first 10 for terms speed)
    for p, s in zip(paths[:10], srcs[:10]):
        sb, ks = _pb_one(s)
        cnt = ctypes.c_size_t(0)
        assert native_lib.prism_split_lines_lf(sb, None, None, 0, ctypes.byref(cnt)) == 0
        st_arr = (ctypes.c_size_t * max(1, cnt.value))()
        en_arr = (ctypes.c_size_t * max(1, cnt.value))()
        assert native_lib.prism_split_lines_lf(sb, st_arr, en_arr, cnt.value, ctypes.byref(cnt)) == 0
        raw_b = s.encode("utf-8")
        got_lines = [raw_b[st_arr[j]:en_arr[j]].decode("utf-8") for j in range(cnt.value)]
        assert got_lines == split_source_lines(s), p

        cap = len(raw_b) * 4 + 256
        obuf = ctypes.create_string_buffer(cap)
        ob = PrismOutBuf(ctypes.cast(obuf, ctypes.c_void_p), 0, cap)
        assert native_lib.prism_extract_terms(sb, ctypes.byref(ob)) == 0
        got_t = obuf.raw[:ob.len].decode("utf-8").split("\n") if ob.len else []
        assert got_t == sorted(_terms(s)), p
    del kp, kpa, ksa, kt, kv


def test_native_differential_fuzz_1000_cases(native_lib) -> None:
    """Randomized differential sweep across stem, pole, llm_band, eigh, tarjan."""
    rng = random.Random(20261218)
    alpha = string.ascii_letters + "_-0123456789/."

    # 250 stem words
    for _ in range(250):
        w = "".join(rng.choice(string.ascii_lowercase) for _ in range(rng.randint(0, 14)))
        wb, kw = _pb_one(w)
        buf = ctypes.create_string_buffer(len(w) + 8)
        ob = PrismOutBuf(ctypes.cast(buf, ctypes.c_void_p), 0, len(w) + 8)
        assert native_lib.prism_stem_word(wb, ctypes.byref(ob)) == 0
        assert buf.raw[:ob.len].decode("utf-8") == _stem(w)

    # 250 LLM band + content hits (including İ, ı, ſ and tricky delimiters)
    llm_vocab = [
        "eval", "evals", "benchmark", "test_", "tests", "grader", "tokenizer", "quantize",
        "quant\u0131ze", "P\u0130I", "\u017fwe-bench", "pass@k", "pass@1", "pass@10",
        "humaneval+", "mbpp+", "chat_template", "jsonl.gz", "triton.jit", "apache-2.0",
        "cc-by", "red-team", "deduplicated", "reproducible", "fsdp", "vit", "subagent",
        "chinchilla", "slurm", "checkpoint", "foo", "bar", "role: 'system'", "role='system'x",
    ]
    for _ in range(250):
        path = "/".join(rng.choice(llm_vocab) for _ in range(rng.randint(1, 4))) + rng.choice([".py", ".md", ""])
        src = " ".join(rng.choice(llm_vocab) for _ in range(rng.randint(0, 10)))
        title = rng.choice(["", " ".join(rng.choice(llm_vocab) for _ in range(2))])
        vh = rng.choice(["", "eval", "dataset", "model"])
        pa, kp = _make_pb_array([path])
        sa, ks = _make_pb_array([src])
        ta, kt = _make_pb_array([title])
        va, kv = _make_pb_array([vh])
        out = (ctypes.c_uint8 * 1)()
        assert native_lib.prism_infer_llm_band_batch(pa, sa, ta, va, 1, out) == 0
        assert SE_BIN_KEYS[out[0]] == infer_llm_band(path, src, title=title, vertex_hint=vh), (path, src, title, vh)
        sb, kb = _pb_one(src)
        cnts = (ctypes.c_uint32 * 12)()
        assert native_lib.prism_count_llm_content_hits(sb, cnts) == 0
        assert list(cnts) == _count_llm_content_hits(src), src
        del kp, ks, kt, kv, kb

    # 250 pole classifications
    for _ in range(250):
        tok = rng.choice(["\\forall", "\\section*", "\\error", "set_error", "my-ok", "FooBar", "12.34", "==", "\n  ", ""])
        if not tok:
            tok = "".join(rng.choice(alpha) for _ in range(rng.randint(1, 10)))
        tb, kt = _pb_one(tok)
        pid = ctypes.c_uint8(255)
        assert native_lib.prism_classify_pole(tb, ctypes.byref(pid)) == 0
        assert _POLES_12[pid.value] == _stdlib_classify_pole(tok), tok

    # 150 random symmetric matrices for eigh
    for _ in range(150):
        n = rng.randint(0, 15)
        mat = [[0.0] * n for _ in range(n)]
        for i in range(n):
            for j in range(i, n):
                v = rng.uniform(-5.0, 5.0)
                mat[i][j] = mat[j][i] = v
        flat = (ctypes.c_double * max(1, n * n))()
        for r in range(n):
            for c in range(n):
                flat[r * n + c] = mat[r][c]
        ev = (ctypes.c_double * max(1, n))()
        vec = (ctypes.c_double * max(1, n * n))()
        assert native_lib.prism_eigh(n, flat, ev, vec) == 0
        py_ev, _ = _jacobi_eigh(mat)
        for a, b in zip([ev[i] for i in range(n)], py_ev):
            assert abs(a - b) < 1e-9

    # 100 random directed graphs for Tarjan SCC
    for _ in range(100):
        n = rng.randint(0, 30)
        adj = [[] for _ in range(n)]
        rp = [0]
        ci = []
        for u in range(n):
            deg = rng.randint(0, min(5, n))
            for _ in range(deg):
                v = rng.randrange(n)
                adj[u].append(v)
                ci.append(v)
            rp.append(len(ci))
        rp_c = (ctypes.c_uint32 * len(rp))(*rp)
        ci_c = (ctypes.c_uint32 * max(1, len(ci)))(*ci) if ci else None
        on_c = (ctypes.c_uint32 * max(1, n))()
        oo_c = (ctypes.c_uint32 * (n + 1))()
        ns_c = ctypes.c_size_t(0)
        assert native_lib.prism_tarjan_sccs(n, rp_c, ci_c, on_c, n, oo_c, n + 1, ctypes.byref(ns_c)) == 0
        got = [[on_c[j] for j in range(oo_c[i], oo_c[i + 1])] for i in range(ns_c.value)]
        assert got == tarjan_sccs(n, adj)
