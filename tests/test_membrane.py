"""Core unit tests for prism.membrane (pure-AST Membrane Detector & Valence-0 Scope Router)."""
from __future__ import annotations

import inspect
from pathlib import Path

import pytest

import prism
from prism import membrane as pm
from prism import spectrum_mod as sm
from prism.membrane import (
    SCOPE_CHOICES,
    extract_membrane,
    extract_membrane_from_repo,
    recommend_scope,
)
from prism.skeleton import extract_file_skeleton


def test_top_level_prism_exports_membrane_api() -> None:
    assert prism.SCOPE_CHOICES == ("auto", "surgical", "wide")
    assert prism.extract_membrane is extract_membrane
    assert prism.extract_membrane_from_repo is extract_membrane_from_repo
    assert prism.recommend_scope is recommend_scope


def test_extract_membrane_identifies_em_dm_and_shared_fanin_modules() -> None:
    sources = {
        "pkg/base.py": (
            "from abc import ABC, abstractmethod\n"
            "class BaseCodec(ABC):\n"
            "    @abstractmethod\n"
            "    def _decode_frame(self, raw):\n"
            "        raise NotImplementedError\n"
            "    def health_check(self):\n"
            "        return True\n"
            "    def dispatch(self, raw):\n"
            "        return self._decode_frame(raw)\n"
        ),
        "pkg/registry.py": (
            "REGISTRY_STATE = {}\n"
            "class SharedRegistry:\n"
            "    def lookup(self, key):\n"
            "        return REGISTRY_STATE.get(key)\n"
        ),
        "pkg/leaf_a.py": (
            "from pkg.base import BaseCodec\n"
            "from pkg.registry import SharedRegistry\n"
            "class LeafCodecA(BaseCodec):\n"
            "    def _decode_frame(self, raw):\n"
            "        return SharedRegistry().lookup(raw)\n"
        ),
        "pkg/leaf_b.py": (
            "from pkg.base import BaseCodec\n"
            "from pkg.registry import SharedRegistry\n"
            "class LeafCodecB(BaseCodec):\n"
            "    def _decode_frame(self, raw):\n"
            "        return SharedRegistry().lookup(raw)\n"
        ),
    }
    events = [ev for rel, src in sources.items() for ev in extract_file_skeleton(src, rel)]
    mem = extract_membrane(sources, events, ["pkg/leaf_a.py::LeafCodecA._decode_frame"])

    assert mem["ancestors"] == [{"sub": "LeafCodecA", "base": "BaseCodec", "base_path": "pkg/base.py"}]
    assert mem["abi_contracts"] == ["BaseCodec._decode_frame"]
    ext_ids = [m["event_id"] for m in mem["exterior_methods"]]
    assert "pkg/base.py::BaseCodec.dispatch" in ext_ids
    assert "pkg/base.py::BaseCodec.health_check" in ext_ids
    shared_paths = [m["path"] for m in mem["shared_modules"]]
    assert "pkg/registry.py" in shared_paths
    assert "ARCHITECTURAL MEMBRANE MAP" in mem["summary_text"]
    assert "Boundary ABI contracts (∂M" in mem["summary_text"]
    assert "pkg/base.py::BaseCodec.dispatch" in mem["hydrated_ids"]
    assert "pkg/registry.py" in mem["hydrated_ids"]


def test_extract_membrane_from_repo_auto_selects_focus_and_skips_tests(tmp_path: Path) -> None:
    pkg = tmp_path / "mylib"
    tests = tmp_path / "tests"
    pkg.mkdir()
    tests.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "base.py").write_text(
        "from abc import ABC, abstractmethod\n"
        "class BaseEngine(ABC):\n"
        "    @abstractmethod\n"
        "    def run_step(self, payload):\n"
        "        raise NotImplementedError\n"
        "    def execute(self, payload):\n"
        "        return self.run_step(payload)\n",
        encoding="utf-8",
    )
    (pkg / "worker.py").write_text(
        "from mylib.base import BaseEngine\n"
        "class WorkerEngine(BaseEngine):\n"
        "    def run_step(self, payload):\n"
        "        return payload.strip()\n",
        encoding="utf-8",
    )
    (tests / "test_worker.py").write_text("def test_noop(): assert True\n", encoding="utf-8")

    mem = extract_membrane_from_repo(tmp_path, task="Fix WorkerEngine run_step crash on empty payload")
    assert mem["scanned_files"] == 3
    assert any("worker.py::WorkerEngine.run_step" in fid for fid in mem["focus_ids"])
    assert "BaseEngine.run_step" in mem["abi_contracts"]
    assert any(m["event_id"] == "mylib/base.py::BaseEngine.execute" for m in mem["exterior_methods"])
    assert all("test_worker" not in hid for hid in mem["hydrated_ids"])


def test_recommend_scope_surgical_vs_wide_and_explicit_overrides() -> None:
    assert SCOPE_CHOICES == ("auto", "surgical", "wide")

    # Fail-closed surgical default on targeted bugfix & empty task
    r_bug = recommend_scope("Fix crash in parser when input is empty or None")
    assert r_bug["scope"] == "surgical"
    assert r_bug["overridden"] is False

    r_default = recommend_scope("Adjust formatting output")
    assert r_default["scope"] == "surgical"

    # Wide scope on deprecations, migrations, cross-module refactors, or >=3 touched files
    r_dep = recommend_scope("Deprecate legacy v1 option and migrate callers")
    assert r_dep["scope"] == "wide"

    r_ref = recommend_scope("Refactor shared registry across all subclasses")
    assert r_ref["scope"] == "wide"

    r_multi = recommend_scope("Update config loader", touched_files=["a.py", "b.py", "c.py"])
    assert r_multi["scope"] == "wide"

    # Explicit overrides win deterministically
    r_force_surgical = recommend_scope("Deprecate everything across all modules", requested_scope="surgical")
    assert r_force_surgical["scope"] == "surgical"
    assert r_force_surgical["overridden"] is True

    r_force_wide = recommend_scope("Fix one typo", requested_scope="wide")
    assert r_force_wide["scope"] == "wide"
    assert r_force_wide["overridden"] is True

    with pytest.raises(ValueError, match="Unsupported scope"):
        recommend_scope("Fix typo", requested_scope="broad")


def test_zero_repo_specific_overfit_in_prism_core_membrane_and_spectrum_mod() -> None:
    src = inspect.getsource(pm) + "\n" + inspect.getsource(sm)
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
        "do_xmlattr",
        "_truncate_visible",
        "TextWrapper",
    )
    leaked = [tok for tok in forbidden if tok in src]
    assert leaked == [], f"Repo-specific overfit tokens leaked into prism core: {leaked}"
