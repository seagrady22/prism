"""Comprehensive & Skeptic-Hardened Tests for `prism/lambdaphone.py`."""
from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

import prism
from prism.bio_primitives import compute_git_evolutionary_ms
from prism.cli import main as cli_main
from prism.eidophone import _is_test_rel, build_code_graph, find_rootless_cycles
from prism.lambdaphone import (
    DEFAULT_LAMBDAPHONES,
    CochangeHistory,
    FocusContext,
    LambdaphoneSpec,
    build_git_cochange,
    focus_lambdaphones,
    focus_repo,
    score_bm25_lexical,
    score_cosine_cochange,
    score_norm_adj_d12,
    score_test_sibling,
    tokenize_code_terms,
)
from prism.mcp_server import PrismMCPServer
from prism.tag_team import main as tag_team_main


def test_tokenize_code_terms_handles_polyglot_snake_camel_acronyms_and_kebab() -> None:
    toks = tokenize_code_terms("Fix FieldDevice token_sha256 HTTPServer HTTP2Server cache-control")
    for expected in (
        "fielddevice", "field", "device",
        "token_sha256", "token", "sha256",
        "http", "server", "http2server",
        "cache", "control",
    ):
        assert toks[expected] >= 1, f"Missing token {expected!r} in {toks}"
    # Stop terms stripped
    assert "fix" not in toks
    assert tokenize_code_terms("") == {}


def test_norm_adj_d12_strictly_ranks_tight_helper_above_degree_21_hub() -> None:
    """Symmetric degree normalization D^{-1/2} A D^{-1/2} must assign strictly higher raw
    and calibrated propagation to a tight 1:1 helper than to a degree-21 shared hub."""
    sources: dict[str, str] = {
        "pkg/shared_hub.py": "SHARED_TOKEN = 1\n",
        "pkg/tight_helper.py": "def compute_tariff():\n    return 42\n",
        "pkg/invoice_engine.py": (
            "from pkg import shared_hub, tight_helper\n"
            "def reconcile_invoice_ledger():\n"
            "    return tight_helper.compute_tariff() + shared_hub.SHARED_TOKEN\n"
        ),
    }
    for i in range(20):
        sources[f"pkg/unrelated_{i}.py"] = f"from pkg import shared_hub\nX_{i} = shared_hub.SHARED_TOKEN\n"

    res = focus_lambdaphones("reconcile_invoice_ledger bug", sources, top_k=10)
    hits_by_path = {h.path: h for h in res.hits}
    assert res.hits[0].path == "pkg/invoice_engine.py"
    # Unconditional assertions: BOTH neighbors must appear and tight_helper must strictly beat hub!
    assert "pkg/tight_helper.py" in hits_by_path
    assert "pkg/shared_hub.py" in hits_by_path
    tight_score = hits_by_path["pkg/tight_helper.py"].channel_scores["norm_adj_d12"]
    hub_score = hits_by_path["pkg/shared_hub.py"].channel_scores["norm_adj_d12"]
    assert tight_score > hub_score * 3.0
    assert hits_by_path["pkg/tight_helper.py"].rank < hits_by_path["pkg/shared_hub.py"].rank


def test_test_sibling_polyglot_same_language_and_non_generic_rules() -> None:
    """Covers .test.tsx, .spec.js, _test.go, Swift Tests, same-language guard, and generic skips."""
    for test_path in (
        "web/Button.test.tsx",
        "web/chart.spec.js",
        "web/chart.spec.cjs",
        "svc/scheduler_test.go",
        "crates/net_test.rs",
        "iosTests/ShiftViewTests.swift",
    ):
        assert _is_test_rel(test_path) is True, f"Expected test classification for {test_path}"

    sources = {
        "pkg/writeback.py": "def flush_writeback_outbox():\n    return True\n",
        "tests/test_writeback.py": "def test_placeholder():\n    assert True\n",
        # Cross-language collision with same stem `writeback` MUST NOT pair with Python!
        "web/writeback.test.ts": "it('web writeback', () => expect(1).toBe(1));\n",
        "web/Button.tsx": "export function renderActionButton() { return 1; }\n",
        "web/Button.test.tsx": "it('renders', () => expect(1).toBe(1));\n",
        "svc/scheduler.go": "func DispatchScheduler() {}\n",
        "svc/scheduler_test.go": "func TestDispatch() {}\n",
        "ios/ShiftView.swift": "struct ShiftView { var badgeCount: Int }\n",
        "iosTests/ShiftViewTests.swift": "final class ShiftViewTests {}\n",
        # Generic stem must NOT falsely pair
        "pkg/utils.py": "def helper_fn_xyz():\n    return 1\n",
        "tests/test_utils.py": "def test_u():\n    pass\n",
        # Two prod files sharing a stem (with no test file) must NOT trigger prod<->prod pairing
        "pkg/ledger_only.py": "def close_ledger_epoch():\n    return 1\n",
        "alt/ledger_only.py": "def other_place():\n    return 0\n",
    }

    res_py = focus_lambdaphones("flush_writeback_outbox", sources, top_k=10, include_zero_scores=True)
    hits_py = {h.path: h for h in res_py.hits}
    assert hits_py["tests/test_writeback.py"].channel_scores["test_sibling"] > 0.0
    # Cross-language TS test must NOT get test_sibling credit from Python seed!
    assert hits_py["web/writeback.test.ts"].channel_scores.get("test_sibling", 0.0) == 0.0

    # Assert exact `test_sibling` channel attribution for TSX, Go, and Swift (not just BM25 presence!)
    res_tsx = focus_lambdaphones("renderActionButton", sources, top_k=10)
    hits_tsx = {h.path: h for h in res_tsx.hits}
    assert hits_tsx["web/Button.test.tsx"].is_test is True
    assert hits_tsx["web/Button.test.tsx"].channel_scores["test_sibling"] > 0.0

    res_go = focus_lambdaphones("DispatchScheduler", sources, top_k=10)
    hits_go = {h.path: h for h in res_go.hits}
    assert hits_go["svc/scheduler_test.go"].is_test is True
    assert hits_go["svc/scheduler_test.go"].channel_scores["test_sibling"] > 0.0

    res_swift = focus_lambdaphones("badgeCount", sources, top_k=10)
    hits_swift = {h.path: h for h in res_swift.hits}
    assert hits_swift["iosTests/ShiftViewTests.swift"].channel_scores["test_sibling"] > 0.0

    # Generic stem `utils` must never receive test_sibling credit
    res_gen = focus_lambdaphones("helper_fn_xyz", sources, top_k=10, include_zero_scores=True)
    hits_gen = {h.path: h for h in res_gen.hits}
    assert hits_gen["tests/test_utils.py"].channel_scores.get("test_sibling", 0.0) == 0.0

    # Prod-to-prod same stem must never receive test_sibling credit
    res_p2p = focus_lambdaphones("close_ledger_epoch", sources, top_k=10, include_zero_scores=True)
    hits_p2p = {h.path: h for h in res_p2p.hits}
    assert hits_p2p["alt/ledger_only.py"].channel_scores.get("test_sibling", 0.0) == 0.0


def test_cosine_cochange_bayesian_shrinkage_ranks_sustained_pair_over_single_commit() -> None:
    """Shrinkage prevents a 1-for-1 initial commit from beating a sustained 10-of-20 co-edit pair."""
    hist = CochangeHistory(
        file_commits={"seed.py": 20, "sustained.py": 20, "one_shot.py": 1, "solo.py": 1},
        pair_cochanges={
            "seed.py": {"sustained.py": 10},
            "sustained.py": {"seed.py": 10},
            "one_shot.py": {"solo.py": 1},
            "solo.py": {"one_shot.py": 1},
        },
        commits_scanned=21,
    )
    ctx_sust = FocusContext(
        task="t",
        query_tokens=frozenset({"t"}),
        files=("seed.py", "sustained.py", "one_shot.py", "solo.py"),
        sources_by_path={},
        graph=None,
        cochange=hist,
        bm25_scores={},
        seed_weights={"seed.py": 1.0, "one_shot.py": 1.0},
        adj={},
    )
    scores = score_cosine_cochange(ctx_sust)
    # 10 / (20 + 2) = 0.4545 > 1 / (1 + 2) = 0.3333!
    assert scores["sustained.py"] > scores["solo.py"]


def test_git_cochange_security_subdirectory_megacommit_and_json_safety(tmp_path: Path) -> None:
    """Real git repo test: verifies hostile rev rejection, subdirectory `--relative`,
    pre-allowlist mega-commit filtering, spaced paths, causal `rev`, and strict JSON."""
    def _git(*args: str) -> str:
        return subprocess.check_output(
            ["git", *args],
            cwd=str(tmp_path),
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()

    _git("init")
    _git("config", "user.email", "test@prism.local")
    _git("config", "user.name", "Prism Test")

    sub = tmp_path / "service"
    (sub / "pkg").mkdir(parents=True)
    (sub / "pkg" / "emitter.py").write_text("def emit_payload():\n    return 'v1'\n", encoding="utf-8")
    (sub / "pkg" / "hidden consumer.py").write_text("SCHEMA_VERSION = 1\n", encoding="utf-8")
    (sub / "pkg" / "noise_a.py").write_text("A = 1\n", encoding="utf-8")
    (sub / "pkg" / "noise_b.py").write_text("B = 2\n", encoding="utf-8")
    (sub / "pkg" / "noise_c.py").write_text("C = 3\n", encoding="utf-8")
    # Binary .ts file with NUL bytes must be skipped cleanly by focus_repo!
    (sub / "pkg" / "video.ts").write_bytes(b"\x00\x01\x02emit_payload\x00binary")
    _git("add", ".")
    _git("commit", "-m", "initial")
    rev1 = _git("rev-parse", "HEAD")

    # Commits 2 & 3 co-edit emitter.py + `hidden consumer.py` (ZERO static import!)
    for v in (2, 3):
        (sub / "pkg" / "emitter.py").write_text(f"def emit_payload():\n    return 'v{v}'\n", encoding="utf-8")
        (sub / "pkg" / "hidden consumer.py").write_text(f"SCHEMA_VERSION = {v}\n", encoding="utf-8")
        _git("add", ".")
        _git("commit", "-m", f"bump schema v{v}")

    # Commit 4: 5-file mega-commit touching emitter.py + noise_a..c + unrelated root file
    (tmp_path / "root_unrelated.txt").write_text("mass refactor\n", encoding="utf-8")
    for fn in ("emitter.py", "noise_a.py", "noise_b.py", "noise_c.py"):
        p = sub / "pkg" / fn
        p.write_text(p.read_text(encoding="utf-8") + "# bump\n", encoding="utf-8")
    _git("add", ".")
    _git("commit", "-m", "mega commit")

    # P0 Security: hostile git rev options MUST raise ValueError before touching disk!
    victim = tmp_path / "victim.txt"
    for bad_rev in (f"--output={victim}", "--all", "-n1", "", "HEAD\n--all", "HEAD\x00"):
        with pytest.raises(ValueError):
            build_git_cochange(tmp_path, rev=bad_rev)
    assert not victim.exists()

    # Subdirectory `--relative` check + pre-allowlist mega-commit filtering!
    # Commit 4 touched 5 files total -> MUST be rejected under max_files_per_commit=3 even when
    # `allowed_paths` only lists 2 files!
    hist_sub = build_git_cochange(
        sub,
        rev="HEAD",
        max_files_per_commit=3,
        allowed_paths=frozenset({"pkg/emitter.py", "pkg/hidden consumer.py", "pkg/noise_a.py"}),
    )
    assert hist_sub.error is None
    assert hist_sub.commits_scanned == 2  # ONLY commits 2 & 3 (initial had 6 files; mega had 5!)
    assert hist_sub.pair_cochanges["pkg/emitter.py"]["pkg/hidden consumer.py"] == 2
    assert "pkg/noise_a.py" not in hist_sub.file_commits

    # Causal rev1 check (zero future leakage)
    hist_rev1 = build_git_cochange(sub, rev=rev1, max_files_per_commit=10)
    assert hist_rev1.commits_scanned == 1
    assert hist_rev1.pair_cochanges["pkg/emitter.py"]["pkg/hidden consumer.py"] == 1

    # End-to-end `focus_repo` from subdirectory skips binary `video.ts` and surfaces `hidden consumer.py`!
    res = focus_repo(sub, "emit_payload regression", top_k=3)
    assert res.cochange_error is None
    assert "pkg/video.ts" not in [h.path for h in res.hits]
    hits_by_path = {h.path: h for h in res.hits}
    assert "pkg/emitter.py" in hits_by_path
    assert "pkg/hidden consumer.py" in hits_by_path
    assert hits_by_path["pkg/hidden consumer.py"].channel_scores["cosine_cochange"] > 0.0
    # Strict JSON serialization check (allow_nan=False!)
    encoded = json.dumps(res.to_dict(), allow_nan=False)
    assert "pkg/hidden consumer.py" in encoded


def test_git_cochange_on_non_git_dir_propagates_error_into_focus_repo(tmp_path: Path) -> None:
    (tmp_path / "mod.py").write_text("def unique_alpha_fn(): return 1\n", encoding="utf-8")
    res = focus_repo(tmp_path, "unique_alpha_fn", use_git_cochange=True)
    assert res.cochange_commits_scanned == 0
    assert res.cochange_error is not None
    assert "cochange_error" in res.to_dict()


@pytest.mark.parametrize(
    "variable, value, reason",
    [("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1", "dubious ownership"), ("PATH", "", "git is not installed")],
    ids=["another user's repository", "no git"],
)
def test_every_answer_says_why_the_git_history_was_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], variable: str, value: str, reason: str,
) -> None:
    """Git refuses a repository of another user: on Windows, one that was cloned in an administrator's window."""
    for name in ("alpha.py", "beta.py"):
        (tmp_path / name).write_text(f"def {name[:-3]}():\n    return 1\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "none"))  # one that allows every owner would hide it
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setenv(variable, value)
    assert cli_main(["focus", str(tmp_path), "--task", "alpha"]) == 0
    focus_out = capsys.readouterr().out
    assert "git history not read: " in focus_out and reason in focus_out
    assert tag_team_main(["plan", "--root", str(tmp_path), "--paths", ".", "--task", "alpha", "--focus"]) == 0
    plan_out = capsys.readouterr().out
    assert "git history not read: " in plan_out and reason in plan_out
    packet = PrismMCPServer(allowed_roots=[str(tmp_path)]).tool_prism_packet({"paths": [str(tmp_path)], "task": "alpha", "focus_top_k": 1})
    assert reason in packet["lambdaphone"]["cochange_error"]
    assert reason in compute_git_evolutionary_ms(tmp_path, ["alpha.py"])["error"]
    assert reason in str(build_git_cochange(tmp_path).error)


def test_build_git_cochange_missing_dir_does_not_claim_git_missing(tmp_path: Path) -> None:
    res = build_git_cochange(tmp_path / "does_not_exist")
    assert res.error is not None
    assert "git is not installed" not in res.error


def test_custom_replacement_graph_channel_immutability_and_min_peak() -> None:
    sources = {
        "a.py": "import b\ndef alpha_handler():\n    return b.beta_worker()\n",
        "b.py": "def beta_worker():\n    return 2\n",
        "c.py": "def gamma_audit():\n    return 3\n",
    }

    # Replacement-only custom channel declaring `requires_graph=True` MUST receive populated graph & adj
    # AND MUST NOT be able to mutate shared ctx mappings!
    saw_graph = False

    def _custom_graph_scorer(ctx: FocusContext) -> dict[str, float]:
        nonlocal saw_graph
        assert ctx.graph is not None
        assert "b.py" in ctx.adj.get("a.py", frozenset())
        with pytest.raises(TypeError):
            ctx.bm25_scores["c.py"] = 999.0  # type: ignore[index]
        saw_graph = True
        return {"c.py": 0.04}

    custom_spec = LambdaphoneSpec(
        name="custom_graph_pin",
        family="custom_family",
        weight=0.50,
        scorer=_custom_graph_scorer,
        peak_normalize=True,
        min_peak=0.20,
        requires_graph=True,
    )
    res = focus_lambdaphones("alpha_handler", sources, channels=(custom_spec,), top_k=5)
    assert saw_graph is True
    assert [h.path for h in res.hits] == ["c.py"]
    # 0.50 * (0.04 / max(0.04, 0.20)) = 0.10
    assert math.isclose(res.hits[0].channel_scores["custom_graph_pin"], 0.10, rel_tol=1e-9)
    # Channel scores dict on FocusHit is immutable too!
    with pytest.raises(TypeError):
        res.hits[0].channel_scores["custom_graph_pin"] = 0.0  # type: ignore[index]


def test_validation_guards_collisions_overflow_and_edge_cases() -> None:
    # Path normalization collision MUST raise ValueError (never silently overwrite!)
    with pytest.raises(ValueError, match="collision"):
        focus_lambdaphones("foo", {"pkg\\a.py": "foo", "pkg/a.py": "bar"})

    # Negative scorer output MUST raise ValueError
    neg_spec = LambdaphoneSpec(name="neg", family="sketch", weight=1.0, scorer=lambda _: {"a.py": -0.5})
    with pytest.raises(ValueError, match="negative"):
        focus_lambdaphones("foo", {"a.py": "foo"}, channels=(neg_spec,))

    # Overflow during weight multiplication MUST raise OverflowError
    huge_spec = LambdaphoneSpec(
        name="huge", family="sketch", weight=1e300, scorer=lambda _: {"a.py": 1e300}, peak_normalize=False
    )
    with pytest.raises(OverflowError):
        focus_lambdaphones("foo", {"a.py": "foo"}, channels=(huge_spec,))

    # CochangeHistory invariants: impossible co > file_commits or asymmetry rejected!
    with pytest.raises(ValueError, match="exceeds"):
        CochangeHistory(
            file_commits={"a.py": 1, "b.py": 1},
            pair_cochanges={"a.py": {"b.py": 2}, "b.py": {"a.py": 2}},
            commits_scanned=2,
        )
    with pytest.raises(ValueError, match="symmetric"):
        CochangeHistory(
            file_commits={"a.py": 2, "b.py": 2},
            pair_cochanges={"a.py": {"b.py": 1}},
            commits_scanned=2,
        )

    # Invalid LambdaphoneSpec & focus_lambdaphones parameters
    with pytest.raises(ValueError):
        LambdaphoneSpec(name="", family="sketch", weight=1.0, scorer=lambda _: {})
    with pytest.raises(ValueError):
        LambdaphoneSpec(name="bad_w", family="sketch", weight=-0.1, scorer=lambda _: {})
    with pytest.raises(ValueError):
        LambdaphoneSpec(name="nan_w", family="sketch", weight=float("nan"), scorer=lambda _: {})
    with pytest.raises(ValueError):
        LambdaphoneSpec(name="bool_w", family="sketch", weight=True, scorer=lambda _: {})  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        LambdaphoneSpec(name="not_call", family="sketch", weight=1.0, scorer=123)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        focus_lambdaphones("foo", {"a.py": "foo"}, top_k=-1)
    with pytest.raises(ValueError):
        focus_lambdaphones("foo", {"a.py": "foo"}, seed_count=-1)

    # Duplicate channel names
    dup = DEFAULT_LAMBDAPHONES[0]
    with pytest.raises(ValueError, match="Duplicate"):
        focus_lambdaphones("foo", {"a.py": "foo"}, channels=(dup, dup))

    # Non-finite scorer output
    bad_scorer = LambdaphoneSpec(name="nan_out", family="sketch", weight=1.0, scorer=lambda _: {"a.py": float("inf")})
    with pytest.raises(ValueError, match="non-finite"):
        focus_lambdaphones("foo", {"a.py": "foo"}, channels=(bad_scorer,))

    # Empty corpus, top_k=0, seed_count=0, empty task
    assert focus_lambdaphones("anything", {}).hits == ()
    assert focus_lambdaphones("foo", {"a.py": "foo"}, top_k=0).hits == ()
    assert focus_lambdaphones("", {"a.py": "def alpha(): pass"}, top_k=5).hits == ()

    seed0 = focus_lambdaphones("alpha_fn", {"a.py": "def alpha_fn(): pass", "tests/test_a.py": "pass"}, seed_count=0)
    assert seed0.seeds == ()
    assert [h.path for h in seed0.hits] == ["a.py"]

    # `include_zero_scores=True` deterministic alphabetical order
    zero_inc = focus_lambdaphones("zzz_missing_term", {"b.py": "x=1", "a.py": "y=2"}, include_zero_scores=True)
    assert [h.path for h in zero_inc.hits] == ["a.py", "b.py"]


def test_lazy_top_level_exports_zero_deps_and_zero_cycles() -> None:
    """Verifies top-level lazy exports (including all score_*), strict stdlib-only imports,
    and zero package dependency cycles across all of prism/."""
    assert prism.focus_lambdaphones is focus_lambdaphones
    assert prism.focus_repo is focus_repo
    assert prism.DEFAULT_LAMBDAPHONES is DEFAULT_LAMBDAPHONES
    assert prism.score_bm25_lexical is score_bm25_lexical
    assert prism.score_norm_adj_d12 is score_norm_adj_d12
    assert prism.score_test_sibling is score_test_sibling
    assert prism.score_cosine_cochange is score_cosine_cochange

    prism_root = Path(__file__).resolve().parents[1]
    g = build_code_graph(prism_root, include_subdirs=["prism"])
    assert "prism/lambdaphone.py" in g.nodes
    cyc = find_rootless_cycles(g)
    assert cyc["cycle_count"] == 0, f"Unexpected cycle(s) in prism/: {cyc['cycles']}"

    # Strict allowlist zero-deps check: ONLY Python stdlib + `prism` may be imported!
    code = """
import sys
ALLOWED = set(sys.stdlib_module_names) | {'prism', 'builtins', '__main__'}
class _StrictStdlibOnly:
    def find_spec(self, fullname, path=None, target=None):
        root = fullname.split('.')[0]
        if root not in ALLOWED:
            raise ImportError(f'Non-stdlib import blocked: {fullname}')
        return None
sys.meta_path.insert(0, _StrictStdlibOnly())
from prism import focus_lambdaphones, extract_python_skeleton, compress_skeleton
res = focus_lambdaphones('billing_fee', {'billing.py': 'def billing_fee(): return 1\\n'})
assert res.hits and res.hits[0].path == 'billing.py'
evs = extract_python_skeleton('def billing_fee(): return 1\\n', 'billing.py')
assert compress_skeleton(evs, task='billing_fee').events
print('STRICT_STDLIB_ONLY_OK')
"""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=prism_root,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "STRICT_STDLIB_ONLY_OK" in proc.stdout
