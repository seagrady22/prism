"""Unit tests for private multi-repo Tree Climber and toggleable Independence Knobs (H-19)."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from lab.tree_climb import (
    _blind_hydrate_workspace,
    _cap_packet,
    _extract_step_spec,
    _hydrate_requested_spans,
    _list_repo_prod_py,
    _parse_pytest_failed_nodeids,
    _prism_modulated_one_shot_patch,
    apply_alpha_blind_text,
    apply_alpha_blind_workspace,
    build_alpha_blind_map,
    classify_climb_failure,
    compute_oss_lwr_drift,
    discover_climb_chain,
    extract_trunk_seams,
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
    assert classify_climb_failure(False, "no_edits_returned", {}, cli_error="Command timed out after 180s") == "TIMEOUT"
    assert apply_alpha_blind_text("x = _a() + _ab()", {"_a": "_pfn_1", "_ab": "_pfn_2"}) == "x = _pfn_1() + _pfn_2()"


def test_extract_step_spec_handles_deleted_test_file_without_crashing(tmp_path: Path) -> None:
    repo = tmp_path / "repo_del"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=repo, check=True)

    (repo / "app.py").write_text("def f(x): return x\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_old.py").write_text("def test_old(): assert True\n", encoding="utf-8")
    (repo / "tests" / "test_keep.py").write_text("def test_keep(): assert True\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)

    # Commit modifies app.py + test_keep.py AND deletes test_old.py
    (repo / "app.py").write_text("def f(x): return x + 1\n", encoding="utf-8")
    (repo / "tests" / "test_keep.py").write_text("def test_keep(): assert True\ndef test_new(): assert True\n", encoding="utf-8")
    (repo / "tests" / "test_old.py").unlink()
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "drop old test"], cwd=repo, check=True)

    sha = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    spec = _extract_step_spec(repo, sha)
    assert spec["test_files"] == ["tests/test_keep.py"]
    assert spec["deleted_test_files"] == ["tests/test_old.py"]
    assert "tests/test_keep.py" in spec["test_payloads"]


def test_modulator_preserves_json_schema_tail_on_huge_packet_and_scores_dfr(monkeypatch) -> None:
    import lab.tree_climb as tc

    captured_prompts: list[str] = []

    def _fake_mod(spec: str, prompt: str, *, timeout_s: int = 180):
        captured_prompts.append(prompt)
        # Ensure the trailing JSON schema + missing lens keys were NOT truncated away!
        assert "Return STRICT JSON ONLY" in prompt
        assert '"white_light"' in prompt
        assert '"edits"' in prompt
        payload = {
            "inferred_ac": "Stakeholders: caller | Invariant: no crash | Premise: input type",
            "craft": "Keep the patch minimal, concise, readable, and easy to ship quickly.",
            "law": "Contract boundary: enforce an explicit guard and never silently swallow ValueError.",
            "art": "Step up one level: unify the framing with a prism mental model across stakeholder trees.",
            "white_light": "Keep minimal fix with explicit contract guard.",
            "changed_cold_patch": False,
            "edits": [{"path": "app.py", "target": "x", "replacement": "y"}],
        }
        return "agy", "gemini-mock", json.dumps(payload)

    monkeypatch.setattr(tc, "invoke_cold_prompt", _fake_mod)
    huge_packet = ("def helper_line():\n    return 42\n" * 2500)  # > 75 KB
    assert len(huge_packet) > 70000
    assert len(_cap_packet(huge_packet, 16000)) < 16200

    step_spec = {"message": "Fix parser edge case", "test_files": [], "test_diffs": {}}
    cold_obj = {
        "reasoning": "Empirical benchmark tests verify latency metrics and baseline evidence.",
        "edits": [{"path": "app.py", "target": "x", "replacement": "y"}],
    }
    mod_obj, audit, _ = _prism_modulated_one_shot_patch(
        "agy:gemini-mock", step_spec, huge_packet, "claude", "opus", cold_obj
    )
    assert len(captured_prompts) == 1
    assert len(captured_prompts[0]) < 24000
    assert audit["pool_spectrum"]["verdict"] == "FULL_SPECTRUM"
    assert audit["pool_spectrum"]["mean_lens_dfr"] >= 0.25
    assert mod_obj["edits"][0]["replacement"] == "y"


def test_parse_pytest_failed_nodeids_and_drift_scoring(tmp_path: Path) -> None:
    out = (
        "FAILED tests/test_a.py::test_ssl[0] - FileNotFoundError\n"
        "ERROR tests/test_b.py::test_cli\n"
        "2 failed, 10 passed in 0.2s\n"
    )
    assert _parse_pytest_failed_nodeids(out) == {"tests/test_a.py::test_ssl[0]", "tests/test_b.py::test_cli"}

    repo = tmp_path / "drift_repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=repo, check=True)
    (repo / "mod_a.py").write_text("def alpha(): return 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)
    (repo / "mod_a.py").write_text("def alpha(): return 2\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "fix"], cwd=repo, check=True)
    sha = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()

    drift = compute_oss_lwr_drift(
        repo,
        sha,
        [{"path": "mod_b.py", "target": "x", "replacement": "def completely_different_guard(): return 99"}],
        cold_pass=False,
        lwr_pass=True,
        lwr_changed_cold=True,
    )
    assert drift["significant_drift"] is True
    assert any(r.startswith("LWR_RESCUED") for r in drift["reasons"])
    assert any(r.startswith("DIFFERENT_FILES") for r in drift["reasons"])
    assert any(r.startswith("STRUCTURAL_DIVERGENCE") for r in drift["reasons"])


def test_extract_trunk_seams_climbs_inheritance_and_shared_context() -> None:
    from prism.skeleton import extract_file_skeleton

    sources = {
        "pkg/base.py": (
            "class BaseTransport:\n"
            "    def wait_closed(self):\n"
            "        return True\n"
            "    def _receive_loop(self, msg):\n"
            "        return self._parse_answer(msg)\n"
        ),
        "pkg/context.py": (
            "class ParseContext:\n"
            "    def __init__(self):\n"
            "        self.end_of_day = False\n"
            "    def update(self, other):\n"
            "        self.end_of_day = self.end_of_day or other.end_of_day\n"
        ),
        "pkg/leaf.py": (
            "from pkg.base import BaseTransport\n"
            "from pkg.context import ParseContext\n"
            "class LeafTransport(BaseTransport):\n"
            "    def _parse_answer(self, msg):\n"
            "        ctx = ParseContext()\n"
            "        return msg, ctx\n"
        ),
    }
    all_events = []
    for rel, src in sources.items():
        all_events.extend(extract_file_skeleton(src, rel))

    trunk_txt, trunk_ids = extract_trunk_seams(sources, all_events, ["pkg/leaf.py::LeafTransport._parse_answer"])
    assert "ARCHITECTURAL MEMBRANE MAP" in trunk_txt
    assert "LeafTransport -> BaseTransport" in trunk_txt
    assert "pkg/base.py::BaseTransport._receive_loop" in trunk_ids
    assert "pkg/base.py::BaseTransport.wait_closed" in trunk_ids
    assert "pkg/context.py" in trunk_ids


def test_membrane_mode_withholds_raw_cold_diff_and_surfaces_abi_contracts(monkeypatch) -> None:
    import lab.tree_climb as tc
    from prism.skeleton import extract_file_skeleton

    # 1. Verify @abstractmethod ABI surfacing in extract_trunk_seams
    sources = {
        "pkg/base.py": (
            "from abc import ABC, abstractmethod\n"
            "class Base(ABC):\n"
            "    @abstractmethod\n"
            "    def _parse(self, x):\n"
            "        raise NotImplementedError\n"
            "    def _loop(self, x):\n"
            "        return self._parse(x)\n"
        ),
        "pkg/sub.py": (
            "from pkg.base import Base\n"
            "class Sub(Base):\n"
            "    def _parse(self, x):\n"
            "        return int(x)\n"
        ),
    }
    all_events = [e for rel, src in sources.items() for e in extract_file_skeleton(src, rel)]
    trunk_txt, _ = extract_trunk_seams(sources, all_events, ["pkg/sub.py::Sub._parse"])
    assert "Boundary ABI contracts (∂M" in trunk_txt
    assert "Base._parse" in trunk_txt

    # 2. Verify membrane mode strips Proposed edits JSON (no wax anchor) and parses membrane_partition
    seen_prompts: list[str] = []

    def _fake_mod(spec: str, prompt: str, *, timeout_s: int = 240):
        seen_prompts.append(prompt)
        assert "UNPRIVILEGED COLD LEAF DRAFT" in prompt
        assert "short-circuit above child validation" in prompt
        assert "membrane_partition" in prompt
        payload = {
            "inferred_ac": "Guard base loop and reject bools in Sub._parse.",
            "membrane_partition": "E_M: Base._loop | dM: preserve Base._parse | I_M: reject bool in Sub._parse",
            "craft": "Keep the patch minimal, concise, and readable.",
            "law": "Contract boundary: enforce an explicit guard against bool coercion.",
            "art": "Step up to the owning Base._loop seam across all sibling subclasses.",
            "white_light": "Combine E_M Base._loop catch-all with I_M bool rejection.",
            "changed_cold_patch": True,
            "edits": [{"path": "pkg/base.py", "target": "x", "replacement": "y"}],
        }
        return "codex", "mock", json.dumps(payload)

    monkeypatch.setattr(tc, "invoke_cold_prompt", _fake_mod)
    step_spec = {"message": "Fix subparser", "test_files": [], "test_diffs": {}}
    cold_obj = {
        "reasoning": "Empirical test benchmark found bool coercion.",
        "edits": [{"path": "pkg/sub.py", "target": "SENTINEL_LEAF_DIFF_SHOULD_NOT_LEAK", "replacement": "z"}],
    }
    mod_obj, audit, _ = _prism_modulated_one_shot_patch(
        "codex:mock", step_spec, trunk_txt, "agy", "gemini", cold_obj, lwr_mode="membrane"
    )
    assert len(seen_prompts) == 1
    assert "E_M:" in mod_obj.get("membrane_partition", "")
    assert audit["pool_spectrum"]["verdict"] == "FULL_SPECTRUM"


def test_zone_budgeted_packet_and_large_file_on_demand_hydration(tmp_path: Path) -> None:
    # 1. Verify >60 files are NOT clipped and core pkg files sort ahead of lab/
    pkg = tmp_path / "pkg"
    lab_dir = tmp_path / "lab"
    pkg.mkdir()
    lab_dir.mkdir()
    for i in range(70):
        (lab_dir / f"a_exp_{i:03d}.py").write_text(f"def exp_{i}():\n    return {i}\n", encoding="utf-8")
    # Big 360-line core module (must NOT return empty on on-demand file request!)
    big_lines = [f"def filler_{i}():\n    return {i}\n" for i in range(175)]
    big_lines.append("def target_special_decoder(raw_bytes):\n    return raw_bytes.decode('utf-8')\n")
    (pkg / "z_decoder.py").write_text("\n".join(big_lines), encoding="utf-8")

    listed = _list_repo_prod_py(tmp_path)
    assert "pkg/z_decoder.py" in listed
    assert listed.index("pkg/z_decoder.py") < listed.index("lab/a_exp_000.py")

    # 2. Verify Zone 2 Hydrated Spans sit BEFORE Zone 3 Skeletons and survive _cap_packet(18500)!
    pkt, _, _, _ = _blind_hydrate_workspace(tmp_path, "Fix target_special_decoder UTF-8 decoding", include_trunk_seams=True)
    capped = _cap_packet(pkt, 18500)
    assert "### Hydrated Span: pkg/z_decoder.py::target_special_decoder" in capped
    assert capped.find("### Hydrated Span:") < capped.find("### Skeleton:")

    # 3. Verify on-demand request for a >300-line file hydrates its top matching function (NOT empty!)
    extra = _hydrate_requested_spans(tmp_path, ["pkg/z_decoder.py"], spec_text="Fix target_special_decoder")
    assert "target_special_decoder" in extra
    assert "On-Demand Hydrated Span: pkg/z_decoder.py::target_special_decoder" in extra


def test_zero_repo_specific_overfit_in_membrane_and_trunk_extractor() -> None:
    import inspect
    import lab.tree_climb as tc
    import prism.membrane as pm
    import prism.spectrum_mod as sm

    src = (
        inspect.getsource(pm.extract_membrane)
        + "\n"
        + inspect.getsource(sm.build_modulation_prompt)
        + "\n"
        + inspect.getsource(tc.extract_trunk_seams)
        + "\n"
        + inspect.getsource(tc._prism_modulated_one_shot_patch)
    )
    forbidden = (
        "_receive_data_loop",
        "wait_closed",
        "re_values",
        "updateAccuracy",
        "pdt_locales",
        "_get_fragment",
        "GraphQLError",
        "evalRanges",
        "int(True)",
        "ACU_DAY",
    )
    leaked = [tok for tok in forbidden if tok in src]
    assert leaked == [], f"Repo-specific overfit tokens leaked into general Membrane code: {leaked}"
