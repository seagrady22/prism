"""Stage 0 frozen oracle replay, mutation checks, and metamorphic invariants.

Keep `tests/_refactor_oracle_abc/` strictly read-only after Stage 0 commit so
`git diff <stage0_sha>..HEAD -- tests/_refactor_oracle_abc/` stays empty.
"""
from __future__ import annotations

import ast
import json
import math
from pathlib import Path
import random
import tempfile
from typing import Any

import pytest

from prism._numeric import tarjan_sccs
from prism.autocomplete import scan_non_atomic_writes, scan_policy_scars
from prism.bands import _compute_text_spectrum, _stdlib_classify_pole
from prism.cli import _collect_xray_sources, run_repo_xray
from prism.defects import _scan_one_python_file, assess_security_posture, scan_python_defects
from prism.eidophone import (
    CodeGraph,
    _householder_tridiag,
    _jacobi_eigh,
    _tridiag_ql_eigh,
    find_rootless_cycles,
)
from prism.llm_anatomy import (
    _count_llm_content_hits,
    extract_llm_skeleton,
    infer_llm_band,
    measure_compression_density,
)
from prism.mcp_server import PrismMCPServer, TOOL_DEFINITIONS
from prism.skeleton import extract_ast_seam_edges, extract_skeleton
from prism.skeleton_types import (
    _novelty_crest,
    _stem,
    _terms,
    estimate_tokens,
    infer_se_band,
    split_source_lines,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
GOLDENS_DIR = Path(__file__).resolve().parent / "goldens"
OSS_DIR = Path("/Users/seangrady/.gemini/antigravity/brain/c94cd5df-8e7d-4c04-9f1f-5e5decafc537/scratch/oss")


def _load(name: str) -> Any:
    return json.loads((GOLDENS_DIR / name).read_text(encoding="utf-8"))


def _manifest_digest(root: Path, max_files: int) -> str:
    import hashlib

    sources = _collect_xray_sources(root, max_files=max_files)
    h = hashlib.sha256()
    for path in sorted(sources):
        h.update(path.encode("utf-8"))
        h.update(b"\0")
        h.update(hashlib.sha256(sources[path].encode("utf-8")).digest())
        h.update(b"\n")
    return h.hexdigest()


def _normalize_xray(rep: dict[str, Any], target_label: str) -> dict[str, Any]:
    out = dict(rep)
    out.pop("elapsed_ms", None)
    out["target"] = target_label
    return out


# ------------------------------------------------------------------ 1. All 7 Parity Traps


def _check_all_traps(
    traps: dict[str, Any],
    *,
    est_fn=estimate_tokens,
    split_fn=split_source_lines,
    icase_fn=infer_llm_band,
    schema_budget: float = 1000.0,
) -> None:
    t1 = traps["trap1_utf8_vs_codepoint"]
    assert est_fn(t1["utf8_sample"]) == t1["estimate_tokens"]
    assert max(1, len(t1["utf8_sample"]) // 4) == t1["codepoint_floor_div"]
    for n_str, expected in t1["bankers_round_samples"].items():
        assert est_fn("a" * int(n_str)) == expected

    t2 = traps["trap2_splitlines_vs_split_source_lines"]
    assert split_fn(t2["sample"]) == t2["split_source_lines"]
    assert t2["sample"].splitlines() == t2["str_splitlines"]
    assert scan_policy_scars({"p.py": t2["policy_src"]}) == t2["policy_scars"]
    assert scan_non_atomic_writes({"w.py": "a = 1\u2028open('f', 'w').write('x')\n"}, {"w.py": ()}) == t2["non_atomic_scars"]

    t3 = traps["trap3_try_vs_trystar"]
    got_try = [[d["scar_type"], d["line"]] for d in _scan_one_python_file("a.py", t3["double_close_try_src"])]
    got_ts = [[d["scar_type"], d["line"]] for d in _scan_one_python_file("a.py", t3["double_close_trystar_src"])]
    assert got_try == t3["double_close_try"]
    assert got_ts == t3["double_close_trystar"]
    seam_try = {
        k: [[a, b] for a, b in v]
        for k, v in extract_ast_seam_edges(extract_skeleton(t3["seam_try_src"], "c.py"), {"c.py": t3["seam_try_src"]})[0].items()
    }
    seam_ts = {
        k: [[a, b] for a, b in v]
        for k, v in extract_ast_seam_edges(extract_skeleton(t3["seam_trystar_src"], "c.py"), {"c.py": t3["seam_trystar_src"]})[0].items()
    }
    assert seam_try == t3["seam_try_out"]
    assert seam_ts == t3["seam_trystar_out"]

    t4 = traps["trap4_src_find_line_text"]
    assert [[d["scar_type"], d["line"]] for d in _scan_one_python_file("t4.py", t4["src_zip_first"])] == t4["defects_zip_first"]
    assert [[d["scar_type"], d["line"]] for d in _scan_one_python_file("t4.py", t4["src_tar_first"])] == t4["defects_tar_first"]

    t5 = traps["trap5_bom_pyi_cache_bypass"]
    sent = ast.parse(t5["sentinel_src"])
    assert [e.event_id for e in extract_llm_skeleton(t5["src_norm"], "norm.py", _ast_cache={"norm.py": sent})] == t5["norm_event_ids"]
    assert [e.event_id for e in extract_llm_skeleton(t5["src_bom"], "bom.py", _ast_cache={"bom.py": sent})] == t5["bom_event_ids"]
    assert [e.event_id for e in extract_llm_skeleton(t5["src_pyi"], "stub.pyi", _ast_cache={"stub.pyi": sent})] == t5["pyi_event_ids"]

    t6 = traps["trap6_unicode_round_tiebreak"]
    assert icase_fn("src/unicode.py", "P\u0130I quant\u0131ze \u017fwe-bench") == t6["icase_llm_band"]
    assert scan_python_defects({"u.py": "import yaml\nyaml.load(x)  # noqa: \u017f506\n"}) == t6["long_s_noqa_defects"]
    assert scan_policy_scars({"pol.py": "\uff26\uff2f\uff32\uff22\uff29\uff24\uff24\uff25\uff2e_HOSTS = {'evil'}\n"}) == t6["nfkc_policy_scars"]
    assert scan_policy_scars({"ws.py": "x = 1\n\x1cFORBIDDEN_HOSTS = {'evil'}\n"}) == t6["ws_0x1c_0x1f_policy"]
    assert est_fn("abcdef") == t6["bankers_round_6_bytes"]
    assert est_fn("abcdefghij") == t6["bankers_round_10_bytes"]
    assert icase_fn("src/x.py", "exact_match lm_eval") == t6["tiebreak_llm_band"]

    t7 = traps["trap7_mcp_schema_tokens"]
    with tempfile.TemporaryDirectory() as d:
        srv = PrismMCPServer(allowed_roots=[d])
        resp = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        resp_s = json.dumps(resp, separators=(",", ":"), ensure_ascii=False)
        td_s = json.dumps(TOOL_DEFINITIONS, separators=(",", ":"), ensure_ascii=False)
    assert len(resp_s.encode("utf-8")) == t7["full_resp_bytes"]
    assert len(resp_s.encode("utf-8")) / 4.0 < schema_budget
    assert len(td_s.encode("utf-8")) == t7["tool_defs_bytes"]


def test_oracle_all_seven_parity_traps() -> None:
    _check_all_traps(_load("traps_p.json"))


# ------------------------------------------------------------------ 2. Mutation Checks (Meta-Tests)


def test_oracle_mutation_checks_catch_flipped_rules() -> None:
    """Prove the oracle harness genuinely FAILS if any parity rule is mutated."""
    traps = _load("traps_p.json")

    # Mutation 1: estimate_tokens switched to code-point floor division
    with pytest.raises(AssertionError):
        _check_all_traps(traps, est_fn=lambda s: max(1, len(s) // 4))

    # Mutation 2: estimate_tokens switched to round-half-up instead of banker's round
    def _half_up(s: str) -> int:
        return max(1, int(len(s.encode("utf-8")) / 4.0 + 0.5))

    with pytest.raises(AssertionError):
        _check_all_traps(traps, est_fn=_half_up)

    # Mutation 3: split_source_lines switched to str.splitlines()
    with pytest.raises(AssertionError):
        _check_all_traps(traps, split_fn=lambda s: s.splitlines())

    # Mutation 4: infer_llm_band drops Turkish İ/ı and long-s ſ folding
    with pytest.raises(AssertionError):
        _check_all_traps(traps, icase_fn=lambda p, src="": "MODEL")

    # Mutation 5: schema budget tightened below 997.25 tok
    with pytest.raises(AssertionError):
        _check_all_traps(traps, schema_budget=997.0)

    # Mutation 6: TryStar treated identically to Try (witnesses MUST differ)
    t3 = traps["trap3_try_vs_trystar"]
    assert t3["double_close_try"] != t3["double_close_trystar"]
    assert t3["seam_try_out"] != t3["seam_trystar_out"]

    # Mutation 7: src.find(line_text) offset mismatch (witnesses MUST differ)
    t4 = traps["trap4_src_find_line_text"]
    assert t4["defects_zip_first"] != t4["defects_tar_first"]


# ------------------------------------------------------------------ 3. Kernel Goldens Replay


def test_oracle_stage2_kernel_goldens() -> None:
    k = _load("kernels_p.json")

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
        got = assess_security_posture(row["sources"], defects=row["defects"], dependency_cycles=row["cycles"])
        assert got == row["posture"], row["name"]
    for row in k["infer_llm_band"]:
        assert infer_llm_band(row["path"], row["source"], title=row["title"], vertex_hint=row["vertex_hint"]) == row["band"]
        assert _count_llm_content_hits(row["source"][:3500]) == row["content_hits"]

    for row in k["eigh"]:
        ev, _ = _jacobi_eigh(row["mat"])
        assert len(ev) == len(row["evals"])
        for a, b in zip(ev, row["evals"]):
            assert abs(a - b) < 1e-11, row["name"]

    for row in k["tridiag_ql"]:
        kw = {"max_iter": row["max_iter"]} if "max_iter" in row else {}
        ev, _ = _tridiag_ql_eigh(row["diag"], row["off"], **kw)
        assert len(ev) == len(row["evals"])
        for a, b in zip(ev, row["evals"]):
            assert abs(a - b) < 1e-11, row["name"]

    for row in k["tarjan"]:
        n = row["n"]
        adj = [[] for _ in range(n)]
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


# ------------------------------------------------------------------ 4. Metamorphic Invariants


def test_oracle_metamorphic_invariants() -> None:
    # 1. File-dict insertion permutation invariance
    sources = {
        "z/api.py": "import yaml\ndef f(s): return yaml.load(s)\n",
        "a/core.py": "def g(x, y):\n    if x == y:\n        return x\n    return y\n",
        "tests/test_a.py": "def test_g(): assert True\n",
    }
    rev_sources = dict(reversed(list(sources.items())))
    assert scan_python_defects(sources) == scan_python_defects(rev_sources)
    assert assess_security_posture(sources) == assess_security_posture(rev_sources)
    assert measure_compression_density(sources) == measure_compression_density(rev_sources)

    # 2. estimate_tokens monotonicity + ASCII byte equivalence
    prev = 0
    for n in range(0, 64):
        cur = estimate_tokens("x" * n)
        assert cur >= prev
        prev = cur
    assert estimate_tokens("a" * 16) == 4

    # 3. Pole shares sum close to 1.0 when semantic_tokens > 0
    sp = _compute_text_spectrum("def foo(x, y): return x + y * 2\n", "app.py")
    assert sp["semantic_tokens"] > 0
    assert abs(sum(sp["pole_shares"].values()) - 1.0) < 0.005

    # 4. Orthogonal similarity invariance for Householder + Implicit QL
    rng = random.Random(42)
    n = 6
    A = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i, n):
            A[i][j] = A[j][i] = rng.uniform(-2.0, 2.0)
    ev_a, _ = _jacobi_eigh(A)
    # Signed permutation matrix P (orthogonal)
    perm = [3, 0, 5, 2, 1, 4]
    signs = [1.0, -1.0, 1.0, 1.0, -1.0, -1.0]
    B = [[signs[i] * signs[j] * A[perm[i]][perm[j]] for j in range(n)] for i in range(n)]
    ev_b, _ = _jacobi_eigh(B)
    assert max(abs(x - y) for x, y in zip(ev_a, ev_b)) < 1e-10

    # 5. Householder preserves trace
    d, _, _ = _householder_tridiag(A)
    assert abs(sum(d) - sum(A[i][i] for i in range(n))) < 1e-10

    # 6. Tarjan SCC node-relabeling invariance
    edges = [(0, 1), (1, 2), (2, 0), (2, 3), (3, 4), (4, 3)]
    adj1 = [[] for _ in range(5)]
    for u, v in edges:
        adj1[u].append(v)
    pm = [4, 2, 0, 3, 1]
    adj2 = [[] for _ in range(5)]
    for u, v in edges:
        adj2[pm[u]].append(pm[v])
    sizes1 = sorted(len(c) for c in tarjan_sccs(5, adj1))
    sizes2 = sorted(len(c) for c in tarjan_sccs(5, adj2))
    assert sizes1 == sizes2 == [2, 3]


# ------------------------------------------------------------------ 5. Frozen X-Ray Goldens


def test_oracle_xray_immutable_goldens() -> None:
    # Package-level prism/ golden
    pkg_g = _load("xray_prism_pkg.json")
    assert _manifest_digest(REPO_ROOT / "prism", 1000) == pkg_g["manifest_sha256"]
    assert _normalize_xray(run_repo_xray(REPO_ROOT / "prism", max_files=1000), "prism_pkg") == pkg_g["report"]

    # External OSS goldens (pip & fmt) if present
    for name in ("pip", "fmt"):
        g_path = GOLDENS_DIR / f"xray_{name}_200.json"
        oss_path = OSS_DIR / name
        if g_path.exists() and oss_path.exists():
            g = _load(g_path.name)
            assert _manifest_digest(oss_path, 200) == g["manifest_sha256"]
            assert _normalize_xray(run_repo_xray(oss_path, max_files=200), f"oss_{name}_200") == g["report"]

    # Repo-root goldens (30f, 400f, 1000f) verified strictly when tree manifest at max(mf, 1000) is unchanged
    for mf in (30, 400, 1000):
        g = _load(f"xray_prism_{mf}.json")
        if _manifest_digest(REPO_ROOT, max(mf, 1000)) == g["manifest_sha256"]:
            assert _normalize_xray(run_repo_xray(REPO_ROOT, max_files=mf), f"prism_root_{mf}") == g["report"]
