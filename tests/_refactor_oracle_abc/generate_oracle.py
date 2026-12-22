"""Stage 0 frozen oracle generator for the Prism A+B+C=P native refactor.

Generates immutable JSON baselines directly from the merged pure-Python baseline `P`
(`4279d39`, merging `origin/main` `1b11e08` into `feat/native-engine-v020` + Step 1 review fixes).
Run once at oracle refresh; do NOT mutate `tests/_refactor_oracle_abc/` during Step 2 & Step 3.
"""
from __future__ import annotations

import ast
import hashlib
import json
import math
from pathlib import Path
import random
import sys
import tempfile
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from prism._numeric import tarjan_sccs  # noqa: E402
from prism.autocomplete import scan_non_atomic_writes, scan_policy_scars  # noqa: E402
from prism.bands import _POLES_12, _compute_text_spectrum, _stdlib_classify_pole  # noqa: E402
from prism.cli import _collect_xray_sources, run_repo_xray  # noqa: E402
from prism.defects import _scan_one_python_file, assess_security_posture, scan_python_defects  # noqa: E402
from prism.eidophone import (  # noqa: E402
    CodeGraph,
    _householder_tridiag,
    _jacobi_eigh,
    _tridiag_ql_eigh,
    find_rootless_cycles,
)
from prism.llm_anatomy import (  # noqa: E402
    _count_llm_content_hits,
    extract_llm_skeleton,
    infer_llm_band,
)
from prism.mcp_server import PrismMCPServer, TOOL_DEFINITIONS  # noqa: E402
from prism.skeleton import extract_ast_seam_edges, extract_skeleton  # noqa: E402
from prism.skeleton_types import (  # noqa: E402
    _novelty_crest,
    _stem,
    _terms,
    estimate_tokens,
    infer_se_band,
    split_source_lines,
)

ORACLE_DIR = Path(__file__).resolve().parent
GOLDENS_DIR = ORACLE_DIR / "goldens"
OSS_DIR = Path("/Users/seangrady/.gemini/antigravity/brain/c94cd5df-8e7d-4c04-9f1f-5e5decafc537/scratch/oss")


def _normalize_xray(rep: dict[str, Any], target_label: str) -> dict[str, Any]:
    out = dict(rep)
    out.pop("elapsed_ms", None)
    out["target"] = target_label
    return out


def _manifest_digest(root: Path, max_files: int) -> str:
    sources = _collect_xray_sources(root, max_files=max_files)
    h = hashlib.sha256()
    for path in sorted(sources):
        h.update(path.encode("utf-8"))
        h.update(b"\0")
        h.update(hashlib.sha256(sources[path].encode("utf-8")).digest())
        h.update(b"\n")
    return h.hexdigest()


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _build_traps() -> dict[str, Any]:
    # Trap 1: estimate_tokens (round(utf8/4)) vs assess_security_posture (len(src)//4)
    utf8_sample = "é" * 5  # 5 code points, 10 UTF-8 bytes
    posture_single = assess_security_posture({"app.py": "é" * 100})  # 100 cp -> 25 vs 200B -> 50
    posture_mix = assess_security_posture({"app.py": "é" * 100, "b.py": "x" * 100})
    trap1 = {
        "utf8_sample": utf8_sample,
        "estimate_tokens": estimate_tokens(utf8_sample),
        "codepoint_floor_div": max(1, len(utf8_sample) // 4),
        "bankers_round_samples": {str(n): estimate_tokens("a" * n) for n in range(0, 21)},
        "posture_mix_se_band_pcts": posture_mix["se_band_pcts"],
        "posture_single_score": posture_single["white_light_score"],
    }

    # Trap 2: str.splitlines() vs split_source_lines()
    s_lines = "a\u2028b\u2029c\x85d\x0be\x0cf\x1cg\x1dh\x1ei\r\nj\rk\n"
    s_policy = "x = 1\u2028FORBIDDEN_HOSTS = {'evil'}\n"
    trap2 = {
        "sample": s_lines,
        "split_source_lines": split_source_lines(s_lines),
        "str_splitlines": s_lines.splitlines(),
        "policy_src": s_policy,
        "policy_scars": scan_policy_scars({"p.py": s_policy}),
        "non_atomic_scars": scan_non_atomic_writes({"w.py": "a = 1\u2028open('f', 'w').write('x')\n"}, {"w.py": ()}),
    }

    # Trap 3: ast.Try vs ast.TryStar asymmetry
    src_try = (
        "import os\n"
        "def f(p):\n"
        "    fd = os.open(p, os.O_RDONLY)\n"
        "    try:\n"
        "        os.write(fd, b'hi')\n"
        "        os.close(fd)\n"
        "        do_more()\n"
        "    except OSError:\n"
        "        os.close(fd)\n"
        "        raise\n"
    )
    src_trystar = src_try.replace("except OSError:", "except* OSError:")
    s_seam_try = (
        "def caller(x):\n"
        "    try:\n"
        "        from other import helper\n"
        "        helper()\n"
        "    except Exception:\n"
        "        pass\n"
        "    helper()\n"
        "def helper():\n"
        "    return 1\n"
    )
    s_seam_trystar = s_seam_try.replace("except Exception:", "except* Exception:")
    trap3 = {
        "double_close_try_src": src_try,
        "double_close_trystar_src": src_trystar,
        "double_close_try": [(d["scar_type"], d["line"]) for d in _scan_one_python_file("a.py", src_try)],
        "double_close_trystar": [(d["scar_type"], d["line"]) for d in _scan_one_python_file("a.py", src_trystar)],
        "seam_try_src": s_seam_try,
        "seam_trystar_src": s_seam_trystar,
        "seam_try_out": dict(extract_ast_seam_edges(extract_skeleton(s_seam_try, "c.py"), {"c.py": s_seam_try})[0]),
        "seam_trystar_out": dict(extract_ast_seam_edges(extract_skeleton(s_seam_trystar, "c.py"), {"c.py": s_seam_trystar})[0]),
    }

    # Trap 4: _defects_calls.py:550 flow.src.find(flow.line_text(node.lineno))
    src_t4_zip = (
        "import tarfile\n"
        'DOC = """zip\n'
        "    archive.extractall(dest)\n"
        '"""\n'
        + ("filler_var = 1\n" * 30)
        + "def f(archive, dest):\n"
        "    archive.extractall(dest)\n"
    )
    src_t4_tar = src_t4_zip.replace('DOC = """zip\n', 'DOC = """tar\n')
    trap4 = {
        "src_zip_first": src_t4_zip,
        "src_tar_first": src_t4_tar,
        "defects_zip_first": [(d["scar_type"], d["line"]) for d in _scan_one_python_file("t4.py", src_t4_zip)],
        "defects_tar_first": [(d["scar_type"], d["line"]) for d in _scan_one_python_file("t4.py", src_t4_tar)],
    }

    # Trap 5: llm_anatomy.py:577 BOM / .pyi cache bypass
    src_norm = "def foo():\n    return 1\n"
    src_bom = "\ufeffdef foo():\n    return 1\n"
    src_pyi = "def foo(): ...\n"
    trap5 = {
        "src_norm": src_norm,
        "src_bom": src_bom,
        "src_pyi": src_pyi,
        "sentinel_src": "def SENTINEL_CACHE_HIT():\n    return 99\n",
        "norm_event_ids": [
            e.event_id
            for e in extract_llm_skeleton(
                src_norm,
                "norm.py",
                _ast_cache={"norm.py": ast.parse("def SENTINEL_CACHE_HIT():\n    return 99\n")},
            )
        ],
        "bom_event_ids": [
            e.event_id
            for e in extract_llm_skeleton(
                src_bom,
                "bom.py",
                _ast_cache={"bom.py": ast.parse("def SENTINEL_CACHE_HIT():\n    return 99\n")},
            )
        ],
        "pyi_event_ids": [
            e.event_id
            for e in extract_llm_skeleton(
                src_pyi,
                "stub.pyi",
                _ast_cache={"stub.pyi": ast.parse("def SENTINEL_CACHE_HIT():\n    return 99\n")},
            )
        ],
    }

    # Trap 6: Unicode \s, re.IGNORECASE (İ/ı/ſ), PEP 3131 NFKC, banker's round, tie-breaks
    trap6 = {
        "icase_llm_band": infer_llm_band("src/unicode.py", "P\u0130I quant\u0131ze \u017fwe-bench"),
        "long_s_noqa_defects": scan_python_defects({"u.py": "import yaml\nyaml.load(x)  # noqa: \u017f506\n"}),
        "nfkc_policy_scars": scan_policy_scars({"pol.py": "\uff26\uff2f\uff32\uff22\uff29\uff24\uff24\uff25\uff2e_HOSTS = {'evil'}\n"}),
        "ws_0x1c_0x1f_policy": scan_policy_scars({"ws.py": "x = 1\n\x1cFORBIDDEN_HOSTS = {'evil'}\n"}),
        "bankers_round_6_bytes": estimate_tokens("abcdef"),
        "bankers_round_10_bytes": estimate_tokens("abcdefghij"),
        "tiebreak_llm_band": infer_llm_band("src/x.py", "exact_match lm_eval"),
    }

    # Trap 7: prism-mcp schema < 1,000 tok
    with tempfile.TemporaryDirectory() as d:
        srv = PrismMCPServer(allowed_roots=[d])
        resp = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        resp_s = json.dumps(resp, separators=(",", ":"), ensure_ascii=False)
        td_s = json.dumps(TOOL_DEFINITIONS, separators=(",", ":"), ensure_ascii=False)
    trap7 = {
        "full_resp_bytes": len(resp_s.encode("utf-8")),
        "full_resp_tokens": len(resp_s.encode("utf-8")) / 4.0,
        "tool_defs_bytes": len(td_s.encode("utf-8")),
        "tool_defs_tokens": len(td_s.encode("utf-8")) / 4.0,
    }

    return {
        "trap1_utf8_vs_codepoint": trap1,
        "trap2_splitlines_vs_split_source_lines": trap2,
        "trap3_try_vs_trystar": trap3,
        "trap4_src_find_line_text": trap4,
        "trap5_bom_pyi_cache_bypass": trap5,
        "trap6_unicode_round_tiebreak": trap6,
        "trap7_mcp_schema_tokens": trap7,
    }


def _build_kernels() -> dict[str, Any]:
    # 1. estimate_tokens
    est_inputs = [
        "", "a", "ab", "abc", "abcd", "abcde", "abcdef", "abcdefg", "abcdefgh",
        "abcdefghi", "abcdefghij", "abcdefghijk", "abcdefghijkl",
        "é", "éé", "ééé", "ééééé", "🚀", "a🚀b", "def f():\n    return 1\n",
        "日本語テスト", "mix_é_🚀_12345",
    ]
    est_cases = [{"text": s, "tokens": estimate_tokens(s)} for s in est_inputs]

    # 2. split_lines_lf
    split_inputs = [
        "", "a", "a\n", "a\nb", "a\r\nb\r\n", "a\rb\rc", "a\x0cb\x0bc",
        "a\u2028b\u2029c\x85d", "\n\n\n", "\r\n\r\n", "line1\rline2\nline3\r\n",
        "a\x1cb\x1dc\x1ed\x1fe",
    ]
    split_cases = [{"text": s, "lines": split_source_lines(s)} for s in split_inputs]

    # 3. _stem
    stem_inputs = [
        "", "a", "ab", "is", "as", "ss", "pass", "class", "classes", "refuses",
        "refused", "pages", "page", "running", "tries", "studies", "action",
        "actions", "computed", "computing", "boxes", "cats", "testing", "tested",
        "caches", "caching", "files", "bytes", "series", "ies", "ing", "ed", "es",
        "abed", "abing", "abion", "apies", "nodes", "edges", "masses", "losses",
    ]
    stem_cases = [{"word": w, "stem": _stem(w)} for w in stem_inputs]

    # 4. _novelty_crest
    crest_inputs = [
        "", "the and for with", "def f(x): return x", "alpha beta gamma delta",
        "implementation architecture reconciliation verification",
        "foo foo foo foo bar", "a b c ab cd", "supercalifragilistic expialidocious",
        "café naïve résumé algorithm", "hello_world foo_bar_baz the from",
    ]
    crest_cases = [{"text": s, "crest": _novelty_crest(s)} for s in crest_inputs]

    # 5. _terms
    terms_inputs = [
        "", "def foo_bar(camelCaseVal, HTTPServer2): return x + 1",
        "get_user_id set_max_tokens add file files",
        "a b ab xyz _private __init__ myFuncName",
        "tests_running RefusedPages ActionItem",
        "café_mode naive_loop",
    ]
    terms_cases = [{"text": s, "terms": sorted(_terms(s))} for s in terms_inputs]

    # 6. infer_se_band
    se_band_cases_in = [
        ("README.md", ""),
        ("docs/deploy_guide.md", ""),
        ("docs/BACKLOG.md", ""),
        ("docs/ui_design.markdown", ""),
        ("schema/init.sql", ""),
        ("tests/test_foo.py", ""),
        ("pkg/foo_test.py", ""),
        ("pkg/conftest.py", ""),
        ("tests/e2e/test_flow.py", ""),
        ("pkg/integration_test.py", ""),
        ("pkg/schema.py", ""),
        ("pkg/types.py", ""),
        ("pkg/mod.py", "@dataclass\nclass Foo:"),
        ("pkg/mod.py", "class Bar(TypedDict):"),
        ("pkg/mod.py", "class Baz(NamedTuple):"),
        ("pkg/router.py", ""),
        ("pkg/app.py", "@router.get('/x')"),
        ("ui/page.py", ""),
        ("web/card.tsx", ""),
        ("pkg/security/gate.py", ""),
        ("pkg/jwt.py", ""),
        ("pkg/auth_helper.py", ""),
        ("pkg/cli.py", ""),
        ("api/main.py", ""),
        (".github/workflows/ci.yml", ""),
        ("setup.py", ""),
        ("pkg/core.py", "def compute(x):"),
        ("pkg\\windows\\test_win.py", ""),
        ("pkg/schema/router.py", ""),
        ("tests/types_test.py", ""),
        ("docs/router.md", "@dataclass"),
        ("pkg/my.sql", "@router.get"),
    ]
    se_band_cases = [
        {"path": p, "signature": sig, "band": infer_se_band(p, signature=sig)}
        for p, sig in se_band_cases_in
    ]

    # 7. _stdlib_classify_pole + _compute_text_spectrum
    pole_tokens = [
        "\\", "\\forall", "\\section*", "\\section", "\\error", "\\foo", "\\Pi",
        "\n  ", "123", "3.14", "{", "}", "[", "]", "(", ")", ":", "'", '"', "`",
        ",", ";", "!=", "<", ">", "<=", ">=", ".", "==", "@", "+", "-", "=", "->",
        ":=", "*", "/", "//", "**", "%", "|", "&", "^", "~", "!",
        "error", "set_error", "my-ok-check", "FooBar", "HTTPServer", "x", "unknown_word",
        "FOOBAR", "ratio", "split_node", "alpha_beta_gamma", "café", "ab_err_ok",
        "pass", "true", "false", "time_ms",
    ]
    pole_cases = [{"tok": t, "pole": _stdlib_classify_pole(t)} for t in pole_tokens]

    spec_samples = [
        ("empty.py", ""),
        ("punct.py", "   \n()[]{}\n"),
        ("math.tex", r"\begin{theorem} \forall x \in S, \lambda x \to \bot \section*{Proof} \end{theorem}"),
        ("regex.py", "import re\nRX = re.compile(r\"\\s+\\w+\\section*\\b\")\ndef set_error(x): return x\n"),
        ("ui.tsx", "export interface Props { readonly count: number; }\nexport function View(p: Props) { return p.count; }\n"),
        ("deficit.py", " ".join(f"alpha_{i} beta_{i}" for i in range(30))),
        ("big.py", "\n".join(f"if a_{i} != b_{i}: x_{i} = y_{i} - z_{i}" for i in range(120))),
        ("num.py", "x = 1 + 2.5 * 3 // 2 ** 4; y = (x >= 10) and (x != 5)\n"),
        ("unicode.py", "café = 1\n# 日本語コメント\ndef f(x): return x + 1\n"),
    ]
    spec_cases = [{"path": p, "text": txt, "spectrum": _compute_text_spectrum(txt, p)} for p, txt in spec_samples]

    # 8. assess_security_posture
    posture_repos = [
        {"name": "empty", "sources": {}, "defects": [], "cycles": 0},
        {
            "name": "single_utf8",
            "sources": {"app.py": "é" * 120 + "\ndef f(x): return x\n"},
            "defects": [],
            "cycles": 0,
        },
        {
            "name": "mixed_tb_and_unit",
            "sources": {
                "pkg/core.py": "def compute(a, b):\n    if a != b:\n        return a - b\n    return a + b\n" * 10,
                "pkg/types.py": "from dataclasses import dataclass\n@dataclass\nclass Item:\n    id: int\n    name: str\n" * 5,
                "pkg/api/routes.py": "import tarfile, yaml\ndef load(p, s):\n    return yaml.load(s)\n" * 6,
                "pkg/security/gate.py": "import hmac, hashlib\ndef verify(a, b):\n    return hmac.compare_digest(a, b)\n" * 6,
                "tests/test_core.py": "def test_ok():\n    assert 1 == 1\n" * 8,
                "README.md": "# Project\nOverview and architecture notes.\n" * 6,
                "scripts/deploy.py": "import subprocess\ndef run():\n    subprocess.run(['echo', 'ok'])\n" * 4,
            },
            "defects": [
                {"file": "pkg/api/routes.py", "scar_type": "unsafe_yaml_load"},
                {"file": "pkg/api/routes.py", "scar_type": "tarfile_extractall_no_filter"},
                {"file": "pkg/core.py", "scar_type": "duplicate_if_elif_condition"},
            ],
            "cycles": 2,
        },
        {
            "name": "dark_and_minor_only",
            "sources": {
                "tests/test_only.py": "def test_x(): assert True\n" * 12,
                "pkg/view.tsx": "export function V() { return 1; }\n" * 12,
            },
            "defects": [],
            "cycles": 0,
        },
        {
            "name": "high_risk_tiebreak",
            "sources": {
                "b.py": "if a, b, c; d - e; f, g, h;\n" * 20,
                "a.py": "if a, b, c; d - e; f, g, h;\n" * 20,
            },
            "defects": [],
            "cycles": 0,
        },
    ]
    posture_cases = [
        {
            "name": r["name"],
            "sources": r["sources"],
            "defects": r["defects"],
            "cycles": r["cycles"],
            "posture": assess_security_posture(r["sources"], defects=r["defects"], dependency_cycles=r["cycles"]),
        }
        for r in posture_repos
    ]

    # 9. infer_llm_band + _count_llm_content_hits
    llm_cases_in = [
        ("docs/dataset_card.md", "apache-2.0 cc-by red-team redacted", "dataset_card", ""),
        ("src/pipeline_parallel.py", "triton.jit kv_cache fsdp", "def pipeline_parallel():", ""),
        ("eval/exec_eval.py", "pass@k pass@1 pass@10 swe-bench humaneval+ mbpp+", "def exec_eval():", "eval"),
        ("src/chat.py", "role: 'system' chat_template jsonl.gz deduplicated quantized", "def format():", ""),
        ("src/generic.py", "x = 1 + 2", "def helper():", "dataset"),
        ("src/generic2.py", "x = 1 + 2", "", "eval"),
        ("src/generic3.py", "x = 1 + 2", "", ""),
        ("src/model_card.py", "reproducibility checkpoint", "model_card", ""),
        ("src/unicode.py", "P\u0130I quant\u0131ze \u017fwe-bench", "", ""),
        ("src/x.py", "exact_match lm_eval", "", ""),
        ("models/attention.py", "self_attention flash_attn rmsnorm swiglu rope gqa", "class Attention:", ""),
        ("vision/siglip.py", "vit patch_embedding multimodal spectrogram", "", ""),
        ("agents/loop.py", "multi_turn trajectory rollout react_loop subagent", "", ""),
        ("theory/scaling.py", "chinchilla isoflop cosine_schedule grokking", "", ""),
        ("scripts/train.py", "slurm sbatch dockerfile wandb tensorboard", "", ""),
        ("pkg/tokenizer.py", "bpe tiktoken sentencepiece bf16 fp8 int4 gguf", "", ""),
        ("data/dedup.py", "minhash bloom_filter common_crawl datatrove fineweb", "", ""),
        ("prompts/template.py", "apply_chat_template json_schema role=\"system\" tool_call", "", ""),
        ("src/trunc.py", ("x " * 1800) + " exact_match scorer grader", "", ""),
        ("src/redteam.py", "red team red-team redteam cc by cc-by apache 2.0 apache-2.0 swe bench", "", ""),
        ("src/dedup_prefix.py", "dedup deduplicate deduplicating deduplication redact redacted reproducible", "", ""),
        ("pkg\\windows\\eval_suite.py", "humaneval mbpp+ mmlu gsm8k", "run_eval", ""),
    ]
    llm_cases = [
        {
            "path": p,
            "source": src,
            "title": title,
            "vertex_hint": hint,
            "band": infer_llm_band(p, src, title=title, vertex_hint=hint),
            "content_hits": _count_llm_content_hits(src[:3500]),
        }
        for p, src, title, hint in llm_cases_in
    ]

    # 10. Householder + Implicit QL eigensolver
    rng = random.Random(2026)
    eigh_cases: list[dict[str, Any]] = []
    for n in (0, 1, 2, 3, 5, 6, 12, 20):
        M = [[0.0] * n for _ in range(n)]
        for i in range(n):
            for j in range(i, n):
                v = round(rng.uniform(-3.0, 3.0), 6)
                M[i][j] = M[j][i] = v
        evals, _ = _jacobi_eigh(M)
        eigh_cases.append({"name": f"dense_{n}", "mat": M, "evals": evals})
    # Zero matrix
    M0 = [[0.0] * 6 for _ in range(6)]
    eigh_cases.append({"name": "zero_6", "mat": M0, "evals": _jacobi_eigh(M0)[0]})
    # Repeated eigenvalue (K_10 normalized Laplacian)
    n_k = 10
    L_k = [[1.0 if i == j else -1.0 / (n_k - 1) for j in range(n_k)] for i in range(n_k)]
    eigh_cases.append({"name": "K10_laplacian", "mat": L_k, "evals": _jacobi_eigh(L_k)[0]})

    tridiag_cases = [
        {"name": "empty", "diag": [], "off": [], "evals": _tridiag_ql_eigh([], [])[0]},
        {"name": "one", "diag": [3.5], "off": [], "evals": _tridiag_ql_eigh([3.5], [])[0]},
        {
            "name": "split_repeated",
            "diag": [2.0, 2.0, 2.0, 5.0, 5.0, 1.0, 1.0, 3.0],
            "off": [0.5, 0.0, 0.0, 1.2, 0.0, 0.7, 0.0],
            "evals": _tridiag_ql_eigh([2.0, 2.0, 2.0, 5.0, 5.0, 1.0, 1.0, 3.0], [0.5, 0.0, 0.0, 1.2, 0.0, 0.7, 0.0])[0],
        },
        {
            "name": "fallback_max_iter_1",
            "diag": [2.0, 1.5, 3.0, 0.5, 4.0, 2.5],
            "off": [0.8, 0.7, 0.9, 0.6, 0.5],
            "max_iter": 1,
            "evals": _tridiag_ql_eigh([2.0, 1.5, 3.0, 0.5, 4.0, 2.5], [0.8, 0.7, 0.9, 0.6, 0.5], max_iter=1)[0],
        },
    ]

    # 11. Tarjan SCC + find_rootless_cycles
    tarjan_graphs = [
        ("empty", 0, []),
        ("single", 1, []),
        ("self_loop", 1, [(0, 0, 1.0)]),
        ("dag_4", 4, [(0, 1, 1.0), (1, 2, 1.0), (2, 3, 1.0), (0, 2, 2.0)]),
        ("cycle_2", 2, [(0, 1, 2.0), (1, 0, 1.0)]),
        ("cycle_3_weighted", 4, [(0, 1, 3.0), (1, 2, 1.5), (2, 0, 2.0), (2, 3, 1.0)]),
        (
            "two_sccs_tie",
            6,
            [(0, 1, 1.0), (1, 0, 1.0), (2, 3, 2.0), (3, 2, 2.0), (1, 2, 1.0), (4, 5, 1.0)],
        ),
        (
            "overlapping_8",
            8,
            [
                (0, 1, 1.0), (1, 2, 1.0), (2, 0, 1.0), (2, 3, 2.0), (3, 4, 0.5), (4, 2, 1.0),
                (5, 6, 1.0), (6, 5, 1.0), (6, 7, 1.0),
            ],
        ),
    ]
    tarjan_cases = []
    for name, n, edges in tarjan_graphs:
        adj_plain = [[] for _ in range(n)]
        for u, v, _ in edges:
            adj_plain[u].append(v)
        nodes = tuple(f"m{i}.py" for i in range(n))
        g = CodeGraph(
            root="",
            nodes=nodes,
            test_nodes=(),
            directed_edges=tuple(edges),
            undirected_adj=(),
            test_to_src={},
            components=(),
            isolated_indices=(),
        )
        tarjan_cases.append({
            "name": name,
            "n": n,
            "edges": [[u, v, w] for u, v, w in edges],
            "sccs": tarjan_sccs(n, adj_plain),
            "rootless": find_rootless_cycles(g),
        })

    # 12. cli.py:278 max_files=max(max_files, 1000) freeze
    with tempfile.TemporaryDirectory() as d:
        tp = Path(d)
        (tp / "target.py").write_text("VAL = 1\n", encoding="utf-8")
        for i in range(5):
            (tp / f"c{i}.py").write_text("import target\n", encoding="utf-8")
        rep_2 = run_repo_xray(tp, max_files=2)
        rep_1000 = run_repo_xray(tp, max_files=1000)
        cli_floor = {
            "arch_at_max_files_2": rep_2["architecture"],
            "arch_at_max_files_1000": rep_1000["architecture"],
            "equal": rep_2["architecture"] == rep_1000["architecture"],
        }

    return {
        "schema_version": 1,
        "baseline_commit": "4279d39",
        "poles_12": list(_POLES_12),
        "estimate_tokens": est_cases,
        "split_lines_lf": split_cases,
        "stem": stem_cases,
        "novelty_crest": crest_cases,
        "terms": terms_cases,
        "infer_se_band": se_band_cases,
        "classify_pole": pole_cases,
        "compute_text_spectrum": spec_cases,
        "assess_security_posture": posture_cases,
        "infer_llm_band": llm_cases,
        "eigh": eigh_cases,
        "tridiag_ql": tridiag_cases,
        "tarjan": tarjan_cases,
        "cli_max_files_floor": cli_floor,
    }


def main() -> None:
    GOLDENS_DIR.mkdir(parents=True, exist_ok=True)
    _write_json(GOLDENS_DIR / "traps_p.json", _build_traps())
    _write_json(GOLDENS_DIR / "kernels_p.json", _build_kernels())

    # Immutable package-level X-Ray golden (prism/ only)
    pkg_rep = _normalize_xray(run_repo_xray(REPO_ROOT / "prism", max_files=1000), "prism_pkg")
    _write_json(
        GOLDENS_DIR / "xray_prism_pkg.json",
        {"manifest_sha256": _manifest_digest(REPO_ROOT / "prism", 1000), "report": pkg_rep},
    )

    # Repo-root X-Ray goldens (30f, 400f, full/1000f) — guarded by manifest_sha256 at max(mf, 1000)
    # matching cli.py:278's spectral graph floor.
    for mf in (30, 400, 1000):
        rep = _normalize_xray(run_repo_xray(REPO_ROOT, max_files=mf), f"prism_root_{mf}")
        _write_json(
            GOLDENS_DIR / f"xray_prism_{mf}.json",
            {
                "volatile_untracked_tree": True,
                "max_files": mf,
                "manifest_sha256": _manifest_digest(REPO_ROOT, max(mf, 1000)),
                "report": rep,
            },
        )

    # OSS external checkouts (if present)
    for name in ("pip", "fmt"):
        p = OSS_DIR / name
        if p.exists():
            rep = _normalize_xray(run_repo_xray(p, max_files=200), f"oss_{name}_200")
            _write_json(
                GOLDENS_DIR / f"xray_{name}_200.json",
                {"max_files": 200, "manifest_sha256": _manifest_digest(p, 200), "report": rep},
            )

    print("Generated Stage 0 oracle goldens in", GOLDENS_DIR)


if __name__ == "__main__":
    main()
