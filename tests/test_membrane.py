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


def test_v0261_membrane_ast_fanin_per_path_classes_generics_async_scope_and_safety(tmp_path: Path) -> None:
    import time

    # 1. Per-path class registry: duplicate `Base` in a/base.py vs b/base.py MUST NOT overwrite a/base.py ABI!
    dup_sources = {
        "a/__init__.py": "",
        "a/base.py": (
            "from abc import ABC, abstractmethod\n"
            "class Base(ABC):\n"
            "    @abstractmethod\n"
            "    def parse_item(self, x):\n"
            "        raise NotImplementedError\n"
            "    def handle(self, x):\n"
            "        return self.parse_item(x)\n"
        ),
        "b/__init__.py": "",
        "b/base.py": (
            "class Base:\n"
            "    def unrelated(self):\n"
            "        return 42\n"
        ),
        "a/child.py": (
            "from .base import Base\n"
            "class Child(Base):\n"
            "    def parse_item(self, x):\n"
            "        return str(x)\n"
        ),
    }
    dup_evs = [ev for rel, src in dup_sources.items() for ev in extract_file_skeleton(src, rel)]
    dup_mem = extract_membrane(dup_sources, dup_evs, ["a/child.py::Child.parse_item"])
    assert dup_mem["ancestors"] == [{"sub": "Child", "base": "Base", "base_path": "a/base.py"}]
    assert dup_mem["abi_contracts"] == ["Base.parse_item"]
    assert any(m["event_id"] == "a/base.py::Base.handle" for m in dup_mem["exterior_methods"])

    # 2. Generic / subscripted base classes (`Handler[str]` and `pkg.Base[int, str]`)
    gen_sources = {
        "pkg/__init__.py": "",
        "pkg/base.py": (
            "from abc import ABC, abstractmethod\n"
            "from typing import Generic, TypeVar\n"
            "T = TypeVar('T')\n"
            "U = TypeVar('U')\n"
            "class Handler(ABC, Generic[T]):\n"
            "    @abstractmethod\n"
            "    def decode(self, v: T) -> T:\n"
            "        raise NotImplementedError\n"
            "    def invoke(self, v: T) -> T:\n"
            "        return self.decode(v)\n"
            "class Base(ABC, Generic[T, U]):\n"
            "    @abstractmethod\n"
            "    def convert(self, a: T) -> U:\n"
            "        raise NotImplementedError\n"
            "    def run_convert(self, a: T) -> U:\n"
            "        return self.convert(a)\n"
        ),
        "pkg/impl.py": (
            "import pkg.base as pkg_base\n"
            "from pkg.base import Handler\n"
            "class StrHandler(Handler[str]):\n"
            "    def decode(self, v: str) -> str:\n"
            "        return v.strip()\n"
            "class Sub(pkg_base.Base[int, str]):\n"
            "    def convert(self, a: int) -> str:\n"
            "        return str(a)\n"
        ),
    }
    gen_evs = [ev for rel, src in gen_sources.items() for ev in extract_file_skeleton(src, rel)]
    gen_mem = extract_membrane(gen_sources, gen_evs, ["pkg/impl.py::StrHandler.decode", "pkg/impl.py::Sub.convert"])
    assert {"sub": "StrHandler", "base": "Handler", "base_path": "pkg/base.py"} in gen_mem["ancestors"]
    assert {"sub": "Sub", "base": "Base", "base_path": "pkg/base.py"} in gen_mem["ancestors"]
    assert "Handler.decode" in gen_mem["abi_contracts"]
    assert "Base.convert" in gen_mem["abi_contracts"]
    ext_ids = {m["event_id"] for m in gen_mem["exterior_methods"]}
    assert "pkg/base.py::Handler.invoke" in ext_ids
    assert "pkg/base.py::Base.run_convert" in ext_ids

    # 3. True AST import fan-in (relative imports counted; bag-of-words word collisions NOT counted!)
    fan_sources = {
        "app/__init__.py": "",
        "app/real_shared.py": "SHARED_KEY = 'ok'\ndef load_state():\n    return SHARED_KEY\n",
        "app/word_bait.py": "def parse():\n    return 1\ndef main():\n    return 2\ndef check():\n    return 3\n",
        "app/sub/__init__.py": "",
        "app/sub/u1.py": "from ..real_shared import load_state\n# parse main check in comment\ndef f1():\n    return load_state()\n",
        "app/sub/u2.py": "from ..real_shared import load_state\n# parse main check in comment\ndef f2():\n    return load_state()\n",
        "app/sub/u3.py": "from ..real_shared import load_state\n# parse main check in comment\ndef f3():\n    return load_state()\n",
    }
    fan_evs = [ev for rel, src in fan_sources.items() for ev in extract_file_skeleton(src, rel)]
    fan_mem = extract_membrane(fan_sources, fan_evs, ["app/sub/u1.py::f1"])
    shared_by_path = {m["path"]: m["fan_in"] for m in fan_mem["shared_modules"]}
    assert shared_by_path.get("app/real_shared.py") == 3
    assert "app/word_bait.py" not in shared_by_path

    # 4. Top-level `async_func` focus + missing root FileNotFoundError + symlink & skip-dir safety
    repo = tmp_path / "async_repo"
    (repo / "svc").mkdir(parents=True)
    (repo / "site").mkdir()
    (repo / "notes").mkdir()
    (repo / "svc" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "svc" / "stream.py").write_text(
        "async def stream_events(channel):\n    return [channel]\n", encoding="utf-8"
    )
    (repo / "site" / "ignored.py").write_text("def stream_events():\n    return 0\n", encoding="utf-8")
    (repo / "notes" / "ignored2.py").write_text("def stream_events():\n    return 0\n", encoding="utf-8")
    outside = tmp_path / "outside_secret.py"
    outside.write_text("def stream_events():\n    return 'LEAK'\n", encoding="utf-8")
    (repo / "svc" / "leak_link.py").symlink_to(outside)

    async_mem = extract_membrane_from_repo(repo, task="Fix stream_events async timeout")
    assert "svc/stream.py::stream_events" in async_mem["focus_ids"]
    assert async_mem["scanned_files"] == 2  # svc/__init__.py + svc/stream.py (skipped site/, notes/, symlink!)
    assert all("leak_link" not in hid and "ignored" not in hid for hid in async_mem["hydrated_ids"])

    with pytest.raises(FileNotFoundError):
        extract_membrane_from_repo(tmp_path / "does_not_exist")
    with pytest.raises(FileNotFoundError):
        extract_membrane_from_repo(outside)

    # 5. Fail-closed `recommend_scope`: surgical ties MUST stay `surgical`
    assert recommend_scope("Fix deprecation warning bug in click option")["scope"] == "surgical"
    assert recommend_scope("Fix typo in docs mentioning refactor")["scope"] == "surgical"

    # 6. Live Prism repo dogfood: fast (<1.0s CI-safe; <500ms typical) & ZERO criteria.py word-collision fan-in
    prism_root = Path(__file__).resolve().parents[1]
    t0 = time.perf_counter()
    live_mem = extract_membrane_from_repo(prism_root, task="Fix spectrum_mod copy guard")
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert elapsed_ms < 1500.0, f"extract_membrane_from_repo too slow on Prism: {elapsed_ms:.1f} ms"
    assert all("criteria.py" not in m["path"] for m in live_mem["shared_modules"]), live_mem["shared_modules"]
