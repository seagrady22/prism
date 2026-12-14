"""Tests for Prism Python<->C++ Prime Promotion Tagger."""
from __future__ import annotations

from pathlib import Path

from prism.py_to_cpp_tagger import (
    TAG_ALREADY_NATIVE,
    TAG_PRIME_FOR_CPP,
    TAG_SPLIT_HYBRID,
    TAG_STAY_PYTHON,
    tag_python_file_for_cpp,
    tag_repo_for_py_to_cpp,
)

SAMPLE_PY = '''
import ctypes

def call_native_kernel(buf, n):
    lib = ctypes.CDLL("libfast.so")
    view = memoryview(buf)
    return lib.compute(view, n)

def floyd_warshall_dense(dist, n):
    """Pure O(n^3) dense shortest-path kernel — prime C++ promotion target."""
    out = [row[:] for row in dist]
    for k in range(n):
        row_k = out[k]
        for i in range(n):
            row_i = out[i]
            dik = row_i[k]
            if dik == 0:
                continue
            for j in range(n):
                cand = dik + row_k[j]
                if cand < row_i[j]:
                    row_i[j] = cand
    return out

def mixed_fetch_and_score(path, matrix, n):
    raw = open(path).read()
    print("loaded", len(raw))
    total = 0.0
    for i in range(n):
        row = matrix[i]
        for j in range(n):
            val = row[j] * 1.5 + i - j
            if val > 0.0:
                total += val * val
                total -= (val / (j + 1))
    for i in range(n):
        for j in range(n):
            matrix[i][j] = matrix[i][j] * 0.5 + total
    log_msg = f"done {total}"
    print(log_msg)
    open(path + ".out", "w").write(log_msg)
    return total

async def http_route_handler(req):
    data = await req.get("items")
    return {"count": len(data)}
'''


def test_py_to_cpp_tagger_separates_all_four_tiers() -> None:
    tagged = {r["name"]: r for r in tag_python_file_for_cpp(SAMPLE_PY, "alg/paths.py")}
    assert tagged["call_native_kernel"]["tag"] == TAG_ALREADY_NATIVE
    assert tagged["floyd_warshall_dense"]["tag"] == TAG_PRIME_FOR_CPP
    assert tagged["floyd_warshall_dense"]["max_loop_depth"] >= 3
    assert tagged["mixed_fetch_and_score"]["tag"] == TAG_SPLIT_HYBRID
    assert tagged["http_route_handler"]["tag"] == TAG_STAY_PYTHON


def test_tag_repo_identifies_hybrid_vs_pure_python(tmp_path: Path) -> None:
    (tmp_path / "fast.cpp").write_text("extern \"C\" int fast_add(int a, int b) { return a + b; }\n")
    (tmp_path / "alg.py").write_text(SAMPLE_PY)
    res = tag_repo_for_py_to_cpp("demo_hybrid", tmp_path)
    assert res["repo_kind"] == "hybrid_py_cpp"
    assert res["tag_counts"][TAG_PRIME_FOR_CPP] == 1
    assert res["tag_counts"][TAG_ALREADY_NATIVE] == 1
    assert res["top_cpp_primes"][0]["name"] == "floyd_warshall_dense"
