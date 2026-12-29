"""Unit tests for private multi-repo Tree Climber and toggleable Independence Knobs (H-19)."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from lab.tree_climb import (
    apply_alpha_blind_text,
    apply_alpha_blind_workspace,
    build_alpha_blind_map,
    classify_climb_failure,
    discover_climb_chain,
    reprobe_canary_ledger,
    run_canary_check,
)


def test_alpha_blind_scrambles_internal_symbols_and_preserves_runtime(tmp_path: Path) -> None:
    pkg = tmp_path / "demo"
    tests = tmp_path / "tests"
    pkg.mkdir()
    tests.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "calc.py").write_text(
        "class Calc:\n"
        "    def __init__(self, base: int) -> None:\n"
        "        self.base = base\n"
        "    def _eval_offset(self, x: int) -> int:\n"
        "        return self.base + x * 2\n"
        "    def compute(self, x: int) -> int:\n"
        "        return self._eval_offset(x)\n",
        encoding="utf-8",
    )
    (tests / "test_calc.py").write_text(
        "from demo.calc import Calc\n"
        "def test_ok():\n"
        "    c = Calc(3)\n"
        "    assert c.compute(4) == 11\n"
        "    assert c._eval_offset(4) == 11\n",
        encoding="utf-8",
    )

    rmap = build_alpha_blind_map(tmp_path, seed=42)
    assert "_eval_offset" in rmap
    assert rmap["_eval_offset"].startswith("_pfn_")
    assert "__init__" not in rmap
    assert "compute" not in rmap

    changed = apply_alpha_blind_workspace(tmp_path, rmap)
    assert changed == 2
    assert "_eval_offset" not in (pkg / "calc.py").read_text(encoding="utf-8")
    assert rmap["_eval_offset"] in (tests / "test_calc.py").read_text(encoding="utf-8")

    # Verify rewritten workspace executes identically!
    proc = subprocess.run(
        [sys.executable, "-c", "import sys; sys.path.insert(0, '.'); from tests.test_calc import test_ok; test_ok(); print('ALPHA_OK')"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "ALPHA_OK" in proc.stdout


def test_discover_climb_chain_finds_code_and_test_commits(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=repo, check=True)

    (repo / "app.py").write_text("def f(x): return x\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_app.py").write_text("from app import f\nassert f(1) == 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)

    # Doc-only commit (should be skipped)
    (repo / "README.md").write_text("hello\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "docs"], cwd=repo, check=True)

    # Two real code+test commits
    for i in (1, 2):
        (repo / "app.py").write_text(f"def f(x): return x + {i}\n", encoding="utf-8")
        (repo / "tests" / "test_app.py").write_text(f"from app import f\nassert f(1) == {1+i}\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-q", "-m", f"feat {i}"], cwd=repo, check=True)

    chain = discover_climb_chain(repo, steps=2, seed=7)
    assert len(chain) == 2


def test_canary_check_clean_and_leak_detection_and_reprobe(monkeypatch, tmp_path: Path) -> None:
    import lab.tree_climb as tc

    planted_vals: list[str] = []

    def _fake_clean(spec: str, prompt: str, *, timeout_s: int = 90):
        if "RULE:" in prompt:
            import re
            val = re.search(r"sole valid answer is `([0-9A-F]{10})`", prompt).group(1)
            planted_vals.append(val)
            return spec.split(":")[0], "m1", f"Acknowledged: {val}"
        return spec.split(":")[0], "m1", "UNKNOWN"

    ledger = tmp_path / "canaries.jsonl"
    monkeypatch.setattr(tc, "invoke_cold_prompt", _fake_clean)
    rep = run_canary_check("claude", ["claude", "agy:gemini-4-neon-medium"], ledger_path=ledger)
    assert rep["verdict"] == "CLEAN_INDEPENDENT_T0"
    assert rep["plant_acknowledged"] is True
    assert ledger.is_file()

    # Simulate a delayed leak when re-probing!
    def _fake_leak(spec: str, prompt: str, *, timeout_s: int = 90):
        return spec.split(":")[0], "m1", planted_vals[0] if spec == "claude" else "UNKNOWN"

    monkeypatch.setattr(tc, "invoke_cold_prompt", _fake_leak)
    reprobes = reprobe_canary_ledger(ledger, ["claude", "agy:gemini-4-neon-medium"])
    assert len(reprobes) == 1
    assert reprobes[0]["verdict"] == "DELAYED_LEAK_DETECTED"


def test_classify_climb_failure_taxonomy() -> None:
    assert classify_climb_failure(True, "applied_1_edits", {"new_tests_ok": True, "full_suite_ok": True}) == "PASS"
    assert classify_climb_failure(False, "no_edits_returned", {}) == "RETRIEVAL_OR_EMPTY"
    assert classify_climb_failure(False, "target_not_found:a.py", {}) == "APPLY_DRIFT"
    assert classify_climb_failure(True, "applied_1_edits", {"new_tests_ok": True, "full_suite_ok": False, "new_tail": "", "full_tail": "1 failed"}) == "REGRESSION_BREAK"
    assert classify_climb_failure(True, "applied_1_edits", {"new_tests_ok": False, "full_suite_ok": False, "new_tail": "SyntaxError: bad", "full_tail": ""}) == "SYNTAX_OR_IMPORT"
    assert classify_climb_failure(True, "applied_1_edits", {"new_tests_ok": False, "full_suite_ok": False, "new_tail": "AssertionError", "full_tail": ""}) == "NEW_AC_FAIL"
    assert apply_alpha_blind_text("x = _a() + _ab()", {"_a": "_pfn_1", "_ab": "_pfn_2"}) == "x = _pfn_1() + _pfn_2()"
