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

    assert mem["ancestors"] == [
        {"sub": "LeafCodecA", "sub_path": "pkg/leaf_a.py", "base": "BaseCodec", "base_path": "pkg/base.py"}
    ]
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
    assert dup_mem["ancestors"] == [
        {"sub": "Child", "sub_path": "a/child.py", "base": "Base", "base_path": "a/base.py"}
    ]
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
    assert {"sub": "StrHandler", "sub_path": "pkg/impl.py", "base": "Handler", "base_path": "pkg/base.py"} in gen_mem["ancestors"]
    assert {"sub": "Sub", "sub_path": "pkg/impl.py", "base": "Base", "base_path": "pkg/base.py"} in gen_mem["ancestors"]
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

    # 6. Live Prism repo dogfood: bounded AST scan & ZERO criteria.py word-collision fan-in
    prism_root = Path(__file__).resolve().parents[1]
    t0 = time.perf_counter()
    live_mem = extract_membrane_from_repo(prism_root, task="Fix spectrum_mod copy guard")
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert elapsed_ms < 2500.0, f"extract_membrane_from_repo too slow on Prism: {elapsed_ms:.1f} ms"
    assert len(live_mem["rendered_block"]) <= 4200
    assert all("criteria.py" not in m["path"] for m in live_mem["shared_modules"]), live_mem["shared_modules"]

    # Warm cached repeat stays < 250 ms
    t1 = time.perf_counter()
    live_mem_warm = extract_membrane_from_repo(prism_root, task="Fix spectrum_mod copy guard")
    warm_ms = (time.perf_counter() - t1) * 1000
    assert warm_ms < 250.0, f"Warm extract_membrane_from_repo too slow: {warm_ms:.1f} ms"
    assert live_mem_warm["shared_modules"] == live_mem["shared_modules"]


def test_v0261_membrane_round2_hardening_h2_h3_m3_m4_m5_m6_m8(tmp_path: Path) -> None:
    # H2 & H3: unconditional deny-list blocks `.env.py`, and incremental per-file/total byte ceilings apply
    sec_repo = tmp_path / "sec_repo"
    (sec_repo / "pkg").mkdir(parents=True)
    (sec_repo / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (sec_repo / "pkg" / ".env.py").write_text("SECRET_TOKEN = 'LEAK_ME_NOT'\ndef load_env(): return SECRET_TOKEN\n", encoding="utf-8")
    (sec_repo / "pkg" / "huge.py").write_text("BIG = '" + ("X" * 5000) + "'\ndef load_env(): return BIG\n", encoding="utf-8")
    (sec_repo / "pkg" / "ok.py").write_text("def load_env():\n    return 'safe'\n", encoding="utf-8")

    sec_mem = extract_membrane_from_repo(
        sec_repo,
        task="Fix load_env secret token",
        max_file_bytes=1024,
        max_total_bytes=4096,
    )
    assert sec_mem["scanned_files"] == 2  # pkg/__init__.py + pkg/ok.py (skipped .env.py & huge.py!)
    assert "LEAK_ME_NOT" not in str(sec_mem)
    assert all(".env.py" not in fid for fid in sec_mem["focus_ids"])
    assert all("huge.py" not in fid for fid in sec_mem["focus_ids"])

    # M3: qualified package `__init__.py` re-export (`import a as x; class Child(x.Base)`)
    m3_sources = {
        "a/__init__.py": "from .b import Base\n",
        "a/b.py": (
            "from abc import ABC, abstractmethod\n"
            "class Base(ABC):\n"
            "    @abstractmethod\n"
            "    def run(self, x):\n"
            "        raise NotImplementedError\n"
            "    def driver(self, x):\n"
            "        return self.run(x)\n"
        ),
        "c/child.py": (
            "import a as x\n"
            "class Child(x.Base):\n"
            "    def run(self, v):\n"
            "        return v\n"
        ),
    }
    m3_evs = [ev for rel, src in m3_sources.items() for ev in extract_file_skeleton(src, rel)]
    m3_mem = extract_membrane(m3_sources, m3_evs, ["c/child.py::Child.run"])
    assert m3_mem["ancestors"] == [
        {"sub": "Child", "sub_path": "c/child.py", "base": "Base", "base_path": "a/b.py"}
    ]
    assert m3_mem["abi_contracts"] == ["Base.run"]
    assert any(m["event_id"] == "a/b.py::Base.driver" for m in m3_mem["exterior_methods"])

    # M4: function-local imports never shadow module-level bindings, and sequential module imports are last-write-wins
    m4_sources = {
        "a/__init__.py": "",
        "a/b.py": (
            "from abc import ABC, abstractmethod\n"
            "class Base(ABC):\n"
            "    @abstractmethod\n"
            "    def work(self):\n"
            "        raise NotImplementedError\n"
        ),
        "z/__init__.py": "",
        "z/b.py": "class Base:\n    def wrong(self):\n        return 0\n",
        "app/child_local.py": (
            "from z.b import Base as B\n"
            "from a.b import Base as B\n"
            "def helper():\n"
            "    from z.b import Base as B\n"
            "    return B\n"
            "class Child(B):\n"
            "    def work(self):\n"
            "        return 1\n"
        ),
    }
    m4_evs = [ev for rel, src in m4_sources.items() for ev in extract_file_skeleton(src, rel)]
    m4_mem = extract_membrane(m4_sources, m4_evs, ["app/child_local.py::Child.work"])
    assert m4_mem["ancestors"] == [
        {"sub": "Child", "sub_path": "app/child_local.py", "base": "Base", "base_path": "a/b.py"}
    ]
    assert m4_mem["abi_contracts"] == ["Base.work"]

    # M5: exact AST import_fan_in catches `def lazy(): import shared` and `import\tshared`,
    # while ignoring `\u2028import shared` in string literals AND syntax-error files!
    m5_sources = {
        "shared.py": "STATE_FLAG = 1\ndef read_flag():\n    return STATE_FLAG\n",
        "u_inline.py": "def lazy(): import shared\ndef f1():\n    return 1\n",
        "u_tab.py": "import\tshared\ndef f2():\n    return shared.read_flag()\n",
        "u_str.py": 'DOC = "line1\u2028import shared\u2028line3"\ndef f3():\n    return DOC\n',
        "u_broken.py": "import shared\ndef broken(:\n",
    }
    m5_idx = pm._DemandASTIndex(m5_sources)
    assert m5_idx.import_fan_in["shared.py"] == 2  # ONLY u_inline.py + u_tab.py!
    assert "shared.py" in m5_idx.file_imports_files["u_inline.py"]
    assert "shared.py" in m5_idx.file_imports_files["u_tab.py"]
    assert "shared.py" not in m5_idx.file_imports_files["u_str.py"]
    assert "shared.py" not in m5_idx.file_imports_files["u_broken.py"]

    # M6: linear inheritance chain Leaf -> Mid -> Base stays surgical (0 sibling subclasses),
    # while genuine sibling subclasses LeafA/LeafB sharing Base trigger `wide:sibling_subclasses=2`
    chain_mem = {
        "ancestors": [
            {"sub": "Leaf", "base": "Mid", "base_path": "pkg/mid.py"},
            {"sub": "Mid", "base": "Base", "base_path": "pkg/base.py"},
        ]
    }
    r_chain = recommend_scope("Update Leaf behavior", membrane=chain_mem)
    assert r_chain["scope"] == "surgical"
    assert all("sibling_subclasses" not in s for s in r_chain["signals"])

    sib_mem = {
        "ancestors": [
            {"sub": "LeafA", "base": "Base", "base_path": "pkg/base.py"},
            {"sub": "LeafB", "base": "Base", "base_path": "pkg/base.py"},
        ]
    }
    r_sib = recommend_scope("Update Base codecs", membrane=sib_mem)
    assert r_sib["scope"] == "wide"
    assert "wide:sibling_subclasses=2" in r_sib["signals"]

    # M8: `rendered_block` strictly obeys `<= max_chars` even at tight caps (256, 600, 4200)
    for cap in (256, 600, 1200, 4200):
        capped_mem = extract_membrane(m3_sources, m3_evs, ["c/child.py::Child.run"], max_chars=cap)
        assert len(capped_mem["rendered_block"]) <= cap, f"len={len(capped_mem['rendered_block'])} > cap={cap}"


def test_v0261_membrane_round3_h2_h3_m3_m4a_m4b_m5_m6(tmp_path: Path) -> None:
    import os
    import sys

    # H2: parent-root context preserved for `.claude` -> `projects/atlas.py`, and sensitive roots `.ssh`/`.aws` return empty
    claude_dir = tmp_path / ".claude"
    (claude_dir / "projects").mkdir(parents=True)
    (claude_dir / "projects" / "atlas.py").write_text("SECRET_ATLAS = 'LEAK_CLAUDE_PROJECTS'\n", encoding="utf-8")
    (claude_dir / "safe_tool.py").write_text("def ok_helper():\n    return 1\n", encoding="utf-8")
    cmem = extract_membrane_from_repo(claude_dir, task="SECRET_ATLAS ok_helper")
    assert cmem["scanned_files"] == 1
    assert "LEAK_CLAUDE_PROJECTS" not in str(cmem)

    ssh_dir = tmp_path / ".ssh"
    ssh_dir.mkdir()
    (ssh_dir / "key_dump.py").write_text("PRIVATE = 'NO_SSH_LEAK'\n", encoding="utf-8")
    smem = extract_membrane_from_repo(ssh_dir, task="PRIVATE")
    assert smem["scanned_files"] == 0
    assert "NO_SSH_LEAK" not in str(smem)

    # H3: 40 hardlinks to one 4KB inode are deduplicated BEFORE os.read() (never reading 40*4KB!)
    hl_repo = tmp_path / "hardlink_repo"
    hl_repo.mkdir()
    base_py = hl_repo / "orig.py"
    base_py.write_text("# " + ("A" * 4000) + "\ndef ping(): return 1\n", encoding="utf-8")
    for idx in range(40):
        os.link(base_py, hl_repo / f"alias_{idx:02d}.py")
    hl_mem = extract_membrane_from_repo(hl_repo, task="ping", max_total_bytes=8192)
    assert hl_mem["scanned_files"] == 1

    # M3: 3-level package facade (`a/__init__ -> pkg/__init__ -> inner/__init__ -> base.py`) resolves cleanly!
    deep_sources = {
        "a/__init__.py": "from pkg import Base\n",
        "pkg/__init__.py": "from inner import Base\n",
        "inner/__init__.py": "from .base import Base\n",
        "inner/base.py": (
            "from abc import ABC, abstractmethod\n"
            "class Base(ABC):\n"
            "    @abstractmethod\n"
            "    def step(self):\n"
            "        raise NotImplementedError\n"
            "    def run_all(self):\n"
            "        return self.step()\n"
        ),
        "app/leaf.py": (
            "import a as facade\n"
            "class Leaf(facade.Base):\n"
            "    def step(self):\n"
            "        return 1\n"
        ),
    }
    deep_evs = [ev for rel, src in deep_sources.items() for ev in extract_file_skeleton(src, rel)]
    deep_mem = extract_membrane(deep_sources, deep_evs, ["app/leaf.py::Leaf.step"])
    assert deep_mem["ancestors"] == [
        {"sub": "Leaf", "sub_path": "app/leaf.py", "base": "Base", "base_path": "inner/base.py"}
    ]
    assert deep_mem["abi_contracts"] == ["Base.step"]

    # M4a: class-statement-point scope (no retroactive overwrite), unresolved external shadowing, & reverse star-import order
    m4a_sources = {
        "a/__init__.py": "",
        "a/b.py": (
            "from abc import ABC, abstractmethod\n"
            "class Base(ABC):\n"
            "    @abstractmethod\n"
            "    def act(self):\n"
            "        raise NotImplementedError\n"
        ),
        "z/__init__.py": "",
        "z/b.py": "class Base:\n    def act(self):\n        return 0\n",
        "app/retro.py": (
            "from a.b import Base as B\n"
            "class First(B):\n"
            "    def act(self):\n"
            "        return 1\n"
            "from z.b import Base as B\n"
            "class Second(B):\n"
            "    def act(self):\n"
            "        return 2\n"
            "from abc import ABC as B\n"
            "class Shadowed(B):\n"
            "    def act(self):\n"
            "        return 3\n"
        ),
        "app/stars.py": (
            "from z.b import *\n"
            "from a.b import *\n"
            "class StarChild(Base):\n"
            "    def act(self):\n"
            "        return 4\n"
        ),
    }
    m4a_evs = [ev for rel, src in m4a_sources.items() for ev in extract_file_skeleton(src, rel)]
    first_mem = extract_membrane(m4a_sources, m4a_evs, ["app/retro.py::First.act"])
    assert first_mem["ancestors"] == [
        {"sub": "First", "sub_path": "app/retro.py", "base": "Base", "base_path": "a/b.py"}
    ]
    second_mem = extract_membrane(m4a_sources, m4a_evs, ["app/retro.py::Second.act"])
    assert second_mem["ancestors"] == [
        {"sub": "Second", "sub_path": "app/retro.py", "base": "Base", "base_path": "z/b.py"}
    ]
    shadow_mem = extract_membrane(m4a_sources, m4a_evs, ["app/retro.py::Shadowed.act"])
    assert shadow_mem["ancestors"] == []  # cleared by external `from abc import ABC as B`!
    star_mem = extract_membrane(m4a_sources, m4a_evs, ["app/stars.py::StarChild.act"])
    assert star_mem["ancestors"] == [
        {"sub": "StarChild", "sub_path": "app/stars.py", "base": "Base", "base_path": "a/b.py"}
    ]

    # M4b: aliased subclass (`from a import Base as B; class Child(B):`) detected on reverse lookup!
    m4b_sources = {
        "a.py": (
            "class Base:\n"
            "    def run(self):\n"
            "        return 1\n"
            "    def driver(self):\n"
            "        return self.run()\n"
        ),
        "b.py": (
            "from a import Base as B\n"
            "class Child(B):\n"
            "    def run(self):\n"
            "        return 2\n"
        ),
    }
    m4b_evs = [ev for rel, src in m4b_sources.items() for ev in extract_file_skeleton(src, rel)]
    m4b_mem = extract_membrane(m4b_sources, m4b_evs, ["a.py::Base.run"])
    assert any(m["event_id"] == "a.py::Base.driver" for m in m4b_mem["exterior_methods"])

    # M5: AST summary cache stores compact raw tuples (ZERO pre-concatenated `rel::cls.meth` strings!)
    long_rel = "very/deep/" + ("nested/" * 20) + "mod.py"
    many_methods = "class BigCls:\n" + "".join(f"    def m_{i}(self):\n        return {i}\n" for i in range(200))
    pm._AST_SUMMARY_CACHE.clear()
    _ = pm._DemandASTIndex({long_rel: many_methods})
    assert len(pm._AST_SUMMARY_CACHE) == 1
    cached_val = next(iter(pm._AST_SUMMARY_CACHE.values()))
    assert cached_val is not None
    assert long_rel not in repr(cached_val)
    assert sys.getsizeof(repr(cached_val)) < 20_000

    # M6: same-named siblings in DIFFERENT files (`a.py::Leaf` + `b.py::Leaf` -> `c.py::Base`) trigger wide!
    same_name_sources = {
        "c.py": "class Base:\n    def handle(self):\n        return 0\n",
        "a.py": "from c import Base\nclass Leaf(Base):\n    def handle(self):\n        return 1\n",
        "b.py": "from c import Base\nclass Leaf(Base):\n    def handle(self):\n        return 2\n",
    }
    sn_evs = [ev for rel, src in same_name_sources.items() for ev in extract_file_skeleton(src, rel)]
    sn_mem = extract_membrane(same_name_sources, sn_evs, ["a.py::Leaf.handle", "b.py::Leaf.handle"])
    r_sn = recommend_scope("Update Leaf handlers", membrane=sn_mem)
    assert r_sn["scope"] == "wide"
    assert "wide:sibling_subclasses=2" in r_sn["signals"]


def test_v0261_membrane_round4_h1_h2_m1_m2_m3_m4(tmp_path: Path) -> None:
    import time
    import tracemalloc

    # H1: benign `root_context_path` MUST NOT bypass deny-list on sensitive `repo_root`!
    ssh_dir = tmp_path / ".ssh"
    ssh_dir.mkdir()
    (ssh_dir / "leak.py").write_text("SECRET_KEY = 'DO_NOT_READ'\n", encoding="utf-8")
    res_h1 = extract_membrane_from_repo(ssh_dir, root_context_path=tmp_path / "safe_app")
    assert res_h1["scanned_files"] == 0
    assert "DO_NOT_READ" not in str(res_h1)

    # H2: 2,000 imports + 2,000 classes stays O(imports + classes) memory (<< 20 MB; was 107 MB!)
    big_src = (
        "\n".join(f"from pkg.m{i} import C{i}" for i in range(2000))
        + "\n"
        + "\n".join(f"class K{i}(C{i}): pass" for i in range(2000))
    )
    tracemalloc.start()
    _idx_big = pm._DemandASTIndex({"app.py": big_src})
    cur_mem, _peak_mem = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert cur_mem < 20_000_000, f"Quadratic memory blowup: {cur_mem / 1e6:.2f} MB"
    del _idx_big

    # M1: statement-order resolution (`from z import Base; from a import *`, unresolved shadow blocks fallback,
    # and later local `class B` never retroactively shadows an earlier `class First(B)`!)
    m1_src = {
        "a.py": "class Base:\n    def f(self):\n        return 1\n",
        "z.py": "class Base:\n    def f(self):\n        return 2\n",
        "u1.py": "from z import Base\nfrom a import *\nclass C1(Base):\n    def f(self):\n        return 3\n",
        "u2.py": "from a import Base\nfrom abc import ABC as Base\nclass C2(Base):\n    def f(self):\n        return 4\n",
        "u3.py": "from a import Base as B\nclass First(B):\n    def f(self):\n        return 5\nclass B:\n    pass\n",
    }
    m1_evs = [ev for r, s in m1_src.items() for ev in extract_file_skeleton(s, r)]
    assert extract_membrane(m1_src, m1_evs, ["u1.py::C1.f"])["ancestors"][0]["base_path"] == "a.py"
    assert extract_membrane(m1_src, m1_evs, ["u2.py::C2.f"])["ancestors"] == []
    assert extract_membrane(m1_src, m1_evs, ["u3.py::First.f"])["ancestors"][0]["base_path"] == "a.py"

    # M2: reverse star imports honor static `__all__ = []` export restrictions
    m2_src = {
        "a.py": "class Base:\n    def f(self):\n        return 1\n",
        "hidden.py": "__all__ = []\nclass Base:\n    def f(self):\n        return 2\n",
        "u.py": "from a import *\nfrom hidden import *\nclass C(Base):\n    def f(self):\n        return 3\n",
    }
    m2_evs = [ev for r, s in m2_src.items() for ev in extract_file_skeleton(s, r)]
    assert extract_membrane(m2_src, m2_evs, ["u.py::C.f"])["ancestors"][0]["base_path"] == "a.py"

    # M3: `best_depth` ensures a 14-hop branch hitting depth cap through `bridge` does NOT prune a valid 1-hop branch
    m3_src = {
        "root/__init__.py": "from short import *\nfrom long0 import *\n",
        "short/__init__.py": "from bridge import Base\n",
        "bridge/__init__.py": "from target import Base\n",
        "target/__init__.py": "from .deep import Base\n",
        "target/deep.py": "class Base:\n    def f(self):\n        return 1\n",
        "app.py": "from root import Base\nclass C(Base):\n    def f(self):\n        return 2\n",
    }
    for i in range(14):
        nxt = f"long{i+1}" if i < 13 else "bridge"
        m3_src[f"long{i}/__init__.py"] = f"from {nxt} import Base\n"
    m3_evs = [ev for r, s in m3_src.items() for ev in extract_file_skeleton(s, r)]
    assert extract_membrane(m3_src, m3_evs, ["app.py::C.f"])["ancestors"][0]["base_path"] == "target/deep.py"

    # M4: memoized `bases_of` + lazy `subclasses_by_base` runs 200x reverse lookups in << 50 ms (was 499 ms!)
    m4_src = {"mod.py": "\n".join(f"class C{i}(object):\n    def m(self):\n        return {i}\n" for i in range(200))}
    idx4 = pm._DemandASTIndex(m4_src)
    t0 = time.perf_counter()
    for i in range(200):
        assert idx4.is_subclassed(("mod.py", f"C{i}")) is False
    assert (time.perf_counter() - t0) * 1000 < 50.0


def test_v0261_membrane_round5_py_reexports_stmt_fallback_all_and_star_perf() -> None:
    import time

    # 1. Ordinary `.py` module re-exports (`actual.py -> facade.py -> app.py`)
    re_src = {
        "actual.py": (
            "from abc import ABC, abstractmethod\n"
            "class Base(ABC):\n"
            "    @abstractmethod\n"
            "    def act(self):\n"
            "        raise NotImplementedError\n"
            "    def run(self):\n"
            "        return self.act()\n"
        ),
        "facade.py": "from actual import Base\n",
        "app.py": (
            "from facade import Base\n"
            "class First(Base):\n"
            "    def act(self):\n"
            "        return 1\n"
        ),
    }
    re_evs = [ev for r, s in re_src.items() for ev in extract_file_skeleton(s, r)]
    re_mem = extract_membrane(re_src, re_evs, ["app.py::First.act"])
    assert re_mem["ancestors"] == [
        {"sub": "First", "sub_path": "app.py", "base": "Base", "base_path": "actual.py"}
    ]
    assert re_mem["abi_contracts"] == ["Base.act"]

    # 2. Imported-file fallback strictly respects statement order (`import wrong` AFTER `class First(Mapping)`)
    fb_src = {
        "wrong.py": "class Mapping:\n    pass\n",
        "other.py": "class Mapping:\n    pass\n",
        "app.py": (
            "from collections.abc import *\n"
            "class First(Mapping):\n"
            "    def get(self):\n"
            "        return 1\n"
            "import wrong\n"
        ),
    }
    fb_evs = [ev for r, s in fb_src.items() for ev in extract_file_skeleton(s, r)]
    assert extract_membrane(fb_src, fb_evs, ["app.py::First.get"])["ancestors"] == []

    # 3. Static `__all__ = []` exclusion holds for both star lookup AND fallback (incl. `.py` re-export in `a.py`)
    all_src = {
        "actual.py": "class Base:\n    def f(self):\n        return 1\n",
        "a.py": "from actual import Base\n",
        "hidden.py": "__all__ = []\nclass Base:\n    def f(self):\n        return 2\n",
        "app.py": "from a import *\nfrom hidden import *\nclass First(Base):\n    def f(self):\n        return 3\n",
    }
    all_evs = [ev for r, s in all_src.items() for ev in extract_file_skeleton(s, r)]
    assert extract_membrane(all_src, all_evs, ["app.py::First.f"])["ancestors"][0]["base_path"] == "actual.py"

    # Also when `hidden.py` is the SOLE definer of `SecretBase` with `__all__ = []`, `from hidden import *` must NOT leak it!
    sole_src = {
        "hidden.py": "__all__ = []\nclass SecretBase:\n    pass\n",
        "app.py": "from hidden import *\nclass Child(SecretBase):\n    def f(self):\n        return 1\n",
    }
    sole_evs = [ev for r, s in sole_src.items() for ev in extract_file_skeleton(s, r)]
    assert extract_membrane(sole_src, sole_evs, ["app.py::Child.f"])["ancestors"] == []

    # 4. O(N) reverse-subclass initial build on `N=200` star-imports x `N=200` classes (`<< 25 ms`!)
    star_sources: dict[str, str] = {f"m{i}.py": f"class B{i}:\n    pass\n" for i in range(200)}
    star_sources["a.py"] = (
        "\n".join(f"from m{i} import *" for i in range(200))
        + "\n"
        + "\n".join(f"class C{i}(object):\n    def f(self):\n        return {i}\n" for i in range(200))
    )
    star_idx = pm._DemandASTIndex(star_sources)
    t_s = time.perf_counter()
    for i in range(200):
        assert star_idx.is_subclassed(("a.py", f"C{i}")) is False
    dt_star = (time.perf_counter() - t_s) * 1000
    assert dt_star < 25.0, f"Star-import reverse subclass build too slow: {dt_star:.2f} ms"

    # Also verify `N=200` classes inheriting `B0..B199` via `N=200` star-imports stay strictly linear!
    star_sources["sub.py"] = (
        "\n".join(f"from m{i} import *" for i in range(200))
        + "\n"
        + "\n".join(f"class Sub{i}(B{i}):\n    pass\n" for i in range(200))
    )
    star_idx2 = pm._DemandASTIndex(star_sources)
    t_s2 = time.perf_counter()
    assert star_idx2.is_subclassed(("m199.py", "B199")) is True
    assert star_idx2.bases_of(("sub.py", "Sub0")) == [("m0.py", "B0")]
    dt_star2 = (time.perf_counter() - t_s2) * 1000
    assert dt_star2 < 40.0, f"Star-import inheritance resolution too slow: {dt_star2:.2f} ms"


def test_v0261_membrane_round6_h1_shared_hub_dag_and_m1_to_m6() -> None:
    import time

    # H1: shared-hub star re-export DAG (`N=96` leaves -> hub -> `N=96` modules -> app) MUST stay << 100 ms (was 619ms -> 4,958ms!)
    n_hub = 96
    hub_srcs: dict[str, str] = {"shared.py": "X = 1\n"}
    for i in range(n_hub):
        hub_srcs[f"leaf{i}.py"] = "from shared import *\n"
    hub_srcs["hub.py"] = "\n".join(f"from leaf{i} import *" for i in range(n_hub)) + "\n"
    for i in range(n_hub):
        hub_srcs[f"m{i}.py"] = f"from hub import *\nclass B{i}:\n    def f(self):\n        return {i}\n"
    hub_srcs["a.py"] = (
        "\n".join(f"from m{i} import *" for i in range(n_hub))
        + "\n"
        + "\n".join(f"class C{i}(B{i}):\n    def f(self):\n        return {i}\n" for i in range(n_hub))
    )
    hub_idx = pm._DemandASTIndex(hub_srcs)
    t0 = time.perf_counter()
    assert hub_idx.is_subclassed(("m0.py", "B0")) is True
    assert hub_idx.bases_of(("a.py", f"C{n_hub - 1}")) == [(f"m{n_hub - 1}.py", f"B{n_hub - 1}")]
    dt_hub = (time.perf_counter() - t0) * 1000
    assert dt_hub < 100.0, f"H1 shared-hub DAG too slow: {dt_hub:.2f} ms"

    # M1: single `wrong.py` imported AFTER `class First(Mapping)` alongside external `from collections.abc import *` MUST NOT leak
    m1_srcs = {
        "wrong.py": "class Mapping:\n    pass\n",
        "app.py": (
            "from collections.abc import *\n"
            "class First(Mapping):\n"
            "    def f(self):\n"
            "        return 1\n"
            "import wrong\n"
        ),
    }
    m1_evs = [ev for r, s in m1_srcs.items() for ev in extract_file_skeleton(s, r)]
    assert extract_membrane(m1_srcs, m1_evs, ["app.py::First.f"])["ancestors"] == []

    # M2: unrelated explicit import `from hidden import Helper` does NOT defeat `__all__ = []` exclusion on `Mapping`
    m2_srcs = {
        "hidden.py": "__all__ = []\nHelper = 42\nclass Mapping:\n    pass\n",
        "app.py": (
            "from collections.abc import *\n"
            "from hidden import *\n"
            "from hidden import Helper\n"
            "class First(Mapping):\n"
            "    def f(self):\n"
            "        return 1\n"
        ),
    }
    m2_evs = [ev for r, s in m2_srcs.items() for ev in extract_file_skeleton(s, r)]
    assert extract_membrane(m2_srcs, m2_evs, ["app.py::First.f"])["ancestors"] == []

    # M3: ordinary `.py` module defining local `Base` THEN importing `actual.Base` exports `actual.py::Base`
    m3_srcs = {
        "actual.py": "class Base:\n    def f(self):\n        return 1\n",
        "mid.py": "class Base:\n    pass\nfrom actual import Base\n",
        "facade.py": "from mid import Base\n",
        "app.py": "from facade import Base\nclass First(Base):\n    def f(self):\n        return 2\n",
    }
    m3_evs = [ev for r, s in m3_srcs.items() for ev in extract_file_skeleton(s, r)]
    assert extract_membrane(m3_srcs, m3_evs, ["app.py::First.f"])["ancestors"][0]["base_path"] == "actual.py"

    # M4: facade reassignment (`Base = object`) AND star-imported external shadow (`from alt import *`) shadow `actual.Base`
    m4a_srcs = {
        "actual.py": "class Base:\n    def f(self):\n        return 1\n",
        "facade.py": "from actual import Base\nBase = object\n",
        "app.py": "from facade import Base\nclass First(Base):\n    def f(self):\n        return 2\n",
    }
    m4a_evs = [ev for r, s in m4a_srcs.items() for ev in extract_file_skeleton(s, r)]
    assert extract_membrane(m4a_srcs, m4a_evs, ["app.py::First.f"])["ancestors"] == []

    m4b_srcs = {
        "actual.py": "class Base:\n    def f(self):\n        return 1\n",
        "alt.py": "from abc import ABC as Base\n",
        "facade.py": "from actual import Base\nfrom alt import *\n",
        "app.py": "from facade import Base\nclass First(Base):\n    def f(self):\n        return 2\n",
    }
    m4b_evs = [ev for r, s in m4b_srcs.items() for ev in extract_file_skeleton(s, r)]
    assert extract_membrane(m4b_srcs, m4b_evs, ["app.py::First.f"])["ancestors"] == []

    # M5: qualified re-exports honor later star-imported module bindings (`facade: import actual as ns; from alt import *`)
    m5_srcs = {
        "actual.py": "class Base:\n    def f(self):\n        return 1\n",
        "other.py": "class Base:\n    def f(self):\n        return 2\n",
        "alt.py": "import other as ns\n",
        "facade.py": "import actual as ns\nfrom alt import *\n",
        "app.py": "from facade import ns\nclass First(ns.Base):\n    def f(self):\n        return 3\n",
    }
    m5_evs = [ev for r, s in m5_srcs.items() for ev in extract_file_skeleton(s, r)]
    assert extract_membrane(m5_srcs, m5_evs, ["app.py::First.f"])["ancestors"][0]["base_path"] == "other.py"

    # M6.1: duplicate star exports (`N=200` modules defining `Base` + `N=200` classes) stays O(N) (< 25 ms!)
    s61 = {f"m{i}.py": "class Base:\n    pass\n" for i in range(200)}
    s61["a.py"] = (
        "\n".join(f"from m{i} import *" for i in range(200))
        + "\n"
        + "\n".join(f"class C{i}(Base):\n    pass" for i in range(200))
    )
    idx61 = pm._DemandASTIndex(s61)
    t1 = time.perf_counter()
    assert idx61.is_subclassed(("m199.py", "Base")) is True
    assert (time.perf_counter() - t1) * 1000 < 25.0

    # M6.2: repeated symbol imports from one module (`N=1000` symbols + `N=1000` classes) stays O(N) (< 25 ms!)
    s62 = {
        "helpers.py": "\n".join(f"x{i} = {i}" for i in range(1000)) + "\n",
        "o1.py": "class Mapping:\n    pass\n",
        "o2.py": "class Mapping:\n    pass\n",
    }
    s62["a.py"] = (
        "from helpers import "
        + ", ".join(f"x{i}" for i in range(1000))
        + "\n"
        + "\n".join(f"class C{i}(Mapping):\n    pass" for i in range(1000))
    )
    idx62 = pm._DemandASTIndex(s62)
    t2 = time.perf_counter()
    assert idx62.is_subclassed(("o1.py", "Mapping")) is False
    assert (time.perf_counter() - t2) * 1000 < 25.0


def test_v0261_membrane_round7_h1_h2_m1_m2_m3_m4() -> None:
    import time
    import tracemalloc

    # H1: N=500 shared stars (`shared.py` defines B0..B499, `other0..other499` do `from shared import *`)
    # MUST stay strictly linear in BOTH memory (<< 20 MB) and time (< 50 ms)!
    n_sh = 500
    sh_srcs: dict[str, str] = {"shared.py": "\n".join(f"class B{i}:\n    pass" for i in range(n_sh)) + "\n"}
    for i in range(n_sh):
        sh_srcs[f"other{i}.py"] = "from shared import *\n"
    sh_srcs["app.py"] = (
        "\n".join(f"from other{i} import B{i}" for i in range(n_sh))
        + "\n"
        + "\n".join(f"class C{i}(B{i}):\n    pass" for i in range(n_sh))
    )
    tracemalloc.start()
    sh_idx = pm._DemandASTIndex(sh_srcs)
    t_sh = time.perf_counter()
    assert sh_idx.is_subclassed(("shared.py", "B0")) is True
    assert sh_idx.bases_of(("app.py", f"C{n_sh - 1}")) == [("shared.py", f"B{n_sh - 1}")]
    dt_sh = (time.perf_counter() - t_sh) * 1000
    cur_sh, _peak_sh = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert dt_sh < 80.0 and cur_sh < 20_000_000, (dt_sh, cur_sh)
    del sh_idx

    # H2: deep DAG + forced cyclic star graph (`N=48`) MUST stay O(V+E) (< 50 ms, was 1,790 ms!)
    n_cyc = 48
    for mode in ("deep_dag", "cyclic"):
        g: dict[str, str] = {"unrelated.py": "class MissingBase:\n    pass\n"}
        for k in range(80):
            g[f"unrel_star{k}.py"] = "from unrelated import *\n"
        g["root.py"] = "\n".join(f"from m{i} import *" for i in range(n_cyc)) + "\n"
        for i in range(n_cyc):
            g[f"m{i}.py"] = "from hub import *\n"
        g["hub.py"] = "\n".join(f"from leaf{i} import *" for i in range(n_cyc)) + "\n"
        for i in range(n_cyc):
            g[f"leaf{i}.py"] = "from inner import *\n"
        g["inner.py"] = "\n".join(f"from end{i} import *" for i in range(n_cyc)) + "\n"
        if mode == "deep_dag":
            for i in range(n_cyc):
                g[f"end{i}.py"] = "from d0 import *\n"
            for d in range(10):
                nxt = f"d{d + 1}" if d < 9 else "actual"
                g[f"d{d}.py"] = f"from {nxt} import *\n"
            g["actual.py"] = "class RealBase:\n    pass\n"
        else:
            for i in range(n_cyc):
                g[f"end{i}.py"] = "from root import *\n"
        g["app.py"] = "from root import MissingBase\nclass C(MissingBase):\n    pass\n"
        g_idx = pm._DemandASTIndex(g)
        t_g = time.perf_counter()
        assert g_idx.bases_of(("app.py", "C")) == []
        if mode == "deep_dag":
            assert g_idx._resolve_in_module("root.py", "RealBase") == ("actual.py", "RealBase")
        assert (time.perf_counter() - t_g) * 1000 < 50.0

    # M1: 16-hop chain (`d0..d15 -> actual`) resolves identically cold vs warm (no depth-16 cliff!)
    c16: dict[str, str] = {"actual.py": "class Base:\n    pass\n"}
    for d in range(16):
        nxt = f"d{d + 1}" if d < 15 else "actual"
        c16[f"d{d}.py"] = f"from {nxt} import Base\n"
    c16["app.py"] = "from d0 import Base\nclass C(Base):\n    pass\n"
    assert pm._DemandASTIndex(c16).bases_of(("app.py", "C")) == [("actual.py", "Base")]
    warm16 = pm._DemandASTIndex(c16)
    assert warm16._resolve_in_module("d10.py", "Base") == ("actual.py", "Base")
    assert warm16.bases_of(("app.py", "C")) == [("actual.py", "Base")]

    # M2: `from empty import *` repeated 500x collapses cleanly to O(N) (< 25 ms!)
    m2_srcs = {
        "empty.py": "X = 1\n",
        "real.py": "class Base:\n    pass\n",
        "app.py": (
            "from real import *\n"
            + ("from empty import *\n" * 500)
            + "\n".join(f"class C{i}(Base):\n    pass" for i in range(500))
        ),
    }
    m2_idx = pm._DemandASTIndex(m2_srcs)
    t_m2 = time.perf_counter()
    assert m2_idx.is_subclassed(("real.py", "Base")) is True
    assert (time.perf_counter() - t_m2) * 1000 < 25.0

    # M3: 500 trailing `import m_i` after 500 `class C_i(Mapping)` stays O(N) (< 25 ms!)
    m3_srcs = {f"m{i}.py": "Z = 1\n" for i in range(500)}
    m3_srcs["o1.py"] = "class Mapping:\n    pass\n"
    m3_srcs["o2.py"] = "class Mapping:\n    pass\n"
    m3_srcs["app.py"] = (
        "\n".join(f"class C{i}(Mapping):\n    pass" for i in range(500))
        + "\n"
        + "\n".join(f"import m{i}" for i in range(500))
    )
    m3_idx = pm._DemandASTIndex(m3_srcs)
    t_m3 = time.perf_counter()
    assert m3_idx.is_subclassed(("o1.py", "Mapping")) is False
    assert (time.perf_counter() - t_m3) * 1000 < 25.0

    # M4: generic specialization `Base = Base[int]` preserves ancestor & ABI contract!
    m4_srcs = {
        "actual.py": (
            "from abc import ABC, abstractmethod\n"
            "class Base(ABC):\n"
            "    @abstractmethod\n"
            "    def f(self):\n"
            "        raise NotImplementedError\n"
        ),
        "facade.py": "from actual import Base\nBase = Base[int]\n",
        "app.py": "from facade import Base\nclass Child(Base):\n    def f(self):\n        return 1\n",
    }
    m4_evs = [ev for r, s in m4_srcs.items() for ev in extract_file_skeleton(s, r)]
    m4_mem = extract_membrane(m4_srcs, m4_evs, ["app.py::Child.f"])
    assert m4_mem["ancestors"][0]["base_path"] == "actual.py"
    assert m4_mem["abi_contracts"] == ["Base.f"]


def test_v0261_membrane_round8_downstream_stars_all_cap_depth_and_class_getitem() -> None:
    import time
    import tracemalloc

    # 1. HIGH: N=500 `m_i -> a.py -> u_0..u_64` downstream stars MUST NOT overflow BFS cap or cache misses!
    n_ds = 500
    s1: dict[str, str] = {f"m{i}.py": f"class B{i}:\n    pass\n" for i in range(n_ds)}
    s1["a.py"] = (
        "\n".join(f"from m{i} import *" for i in range(n_ds))
        + "\n"
        + "\n".join(f"class C{i}(B{i}):\n    pass" for i in range(n_ds))
    )
    for k in range(65):
        s1[f"u{k}.py"] = "from a import *\n"
    tracemalloc.start()
    idx1 = pm._DemandASTIndex(s1)
    t1 = time.perf_counter()
    assert idx1.is_subclassed(("m0.py", "B0")) is True
    assert idx1.bases_of(("a.py", f"C{n_ds - 1}")) == [(f"m{n_ds - 1}.py", f"B{n_ds - 1}")]
    dt1 = (time.perf_counter() - t1) * 1000
    cur1, _ = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert dt1 < 50.0 and len(idx1._mod_export_cache) <= pm._MOD_EXPORT_CACHE_MAX and cur1 < 20_000_000
    assert len(idx1._mod_export_cache) <= n_ds * 2
    del idx1

    # 2. MEDIUM: 2,000 rejected `__all__ = []` star-importers count toward BFS work cap (`< 50 ms`!)
    s2: dict[str, str] = {
        "actual.py": "class Base:\n    pass\n",
        "bridge.py": "from actual import *\n",
        "a.py": "from bridge import *\n" + "\n".join(f"class C{i}(Base):\n    pass" for i in range(2000)),
    }
    for i in range(2000):
        s2[f"other{i}.py"] = "__all__ = []\nfrom bridge import *\n"
    idx2 = pm._DemandASTIndex(s2)
    t2 = time.perf_counter()
    assert idx2.is_subclassed(("actual.py", "Base")) is True
    assert (time.perf_counter() - t2) * 1000 < 50.0

    # 3. MEDIUM: depth exhaustion on a long branch MUST NOT poison `local_failed` for a shorter valid branch!
    orig_max = pm._MAX_RESOLVE_DEPTH
    pm._MAX_RESOLVE_DEPTH = 16
    try:
        s3: dict[str, str] = {
            "root.py": "from short import *\nfrom long0 import *\n",
            "short.py": "from d15 import Base\n",
            "d15.py": "from d16 import Base\n",
            "d16.py": "from actual import Base\n",
            "actual.py": "class Base:\n    pass\n",
            "app.py": "from root import Base\nclass C(Base):\n    pass\n",
        }
        for i in range(15):
            nxt = f"long{i + 1}" if i < 14 else "d15"
            s3[f"long{i}.py"] = f"from {nxt} import Base\n"
        assert pm._DemandASTIndex(s3).bases_of(("app.py", "C")) == [("actual.py", "Base")]
    finally:
        pm._MAX_RESOLVE_DEPTH = orig_max

    # 4. MEDIUM: custom `__class_getitem__` on non-generic `Base["plain"]` records shadow (not preserved as Base)!
    s4 = {
        "actual.py": (
            "class Base:\n"
            "    def __class_getitem__(cls, item):\n"
            "        return object\n"
            "    def f(self):\n"
            "        return 1\n"
        ),
        "facade.py": "from actual import Base\nBase = Base['plain']\n",
        "app.py": "from facade import Base\nclass Child(Base):\n    def f(self):\n        return 2\n",
    }
    evs4 = [ev for r, s in s4.items() for ev in extract_file_skeleton(s, r)]
    assert extract_membrane(s4, evs4, ["app.py::Child.f"])["ancestors"] == []


def test_v0261_membrane_round9_iterative_depth_bfs_diamonds_selfsub_and_delegating_cgi() -> None:
    import time

    # H1: Production `_MAX_RESOLVE_DEPTH = 512` (NO monkeypatching!) MUST NOT raise RecursionError
    # on >= 500-hop chains in EITHER `(First, Second)` or `(Second, First)` query order!
    h1_base: dict[str, str] = {
        "actual.py": "class Base:\n    def f(self):\n        return 1\n",
        "d512.py": "from actual import Base\n",
        "d511.py": "from d512 import Base\n",
        "short.py": "from d511 import Base\n",
        "root_mod.py": "from short import *\nfrom long0 import *\n",
    }
    for i in range(510):
        h1_base[f"long{i}.py"] = f"from long{i + 1} import Base\n"
    h1_base["long510.py"] = "from d511 import Base\n"

    for app_src, want_order in (
        (
            "from root_mod import Base as B1\nfrom short import Base as B2\n"
            "class First(B1):\n    def f(self):\n        return 2\n"
            "class Second(B2):\n    def f(self):\n        return 3\n",
            ("First", "Second"),
        ),
        (
            "from short import Base as B2\nfrom root_mod import Base as B1\n"
            "class Second(B2):\n    def f(self):\n        return 3\n"
            "class First(B1):\n    def f(self):\n        return 2\n",
            ("Second", "First"),
        ),
    ):
        s_h1 = dict(h1_base)
        s_h1["app.py"] = app_src
        idx_h1 = pm._DemandASTIndex(s_h1)
        for cls_name in want_order:
            assert idx_h1.bases_of(("app.py", cls_name)) == [("actual.py", "Base")]
        evs_h1 = [ev for r, s in s_h1.items() for ev in extract_file_skeleton(s, r)]
        mem_h1 = extract_membrane(s_h1, evs_h1, [f"app.py::{want_order[0]}.f", f"app.py::{want_order[1]}.f"])
        assert any(a["base_path"] == "actual.py" for a in mem_h1["ancestors"])

    # Chain strictly > 512 hops fails cleanly to [] without RecursionError
    s_too_deep = dict(h1_base)
    s_too_deep["app.py"] = "from long0 import Base\nclass TooDeep(Base):\n    pass\n"
    assert pm._DemandASTIndex(s_too_deep).bases_of(("app.py", "TooDeep")) == []

    # H2: N=500 `actual -> bridge` + 129 wildcard/explicit `other_j` + 500 `empty_k` (including `from leaf import *`)
    # MUST NOT regress to O(N^2) when global BFS work-cap overflows (`< 60 ms` query time!)
    n_h2 = 500
    h2_base: dict[str, str] = {
        "actual.py": "\n".join(f"class B{i}:\n    pass" for i in range(n_h2)) + "\n",
        "bridge.py": "from actual import *\n",
        "leaf.py": "Z = 1\n",
        "a.py": (
            "from bridge import *\n"
            + "\n".join(f"from empty{k} import *" for k in range(n_h2))
            + "\n"
            + "\n".join(f"class C{i}(B{i}):\n    pass" for i in range(n_h2))
        ),
    }
    for mode in ("empty_all", "real_non_sink_with_leaf_stars"):
        s_h2 = dict(h2_base)
        if mode == "empty_all":
            for j in range(129):
                s_h2[f"other{j}.py"] = "from bridge import *\n__all__ = []\n"
            for k in range(n_h2):
                s_h2[f"empty{k}.py"] = "X = 1\n"
        else:
            for j in range(129):
                s_h2[f"other{j}.py"] = "from bridge import *\n"
            s_h2["extra.py"] = "\n".join(f"from other{j} import *" for j in range(129)) + "\n"
            for k in range(n_h2):
                s_h2[f"empty{k}.py"] = "from leaf import *\n"
        idx_h2 = pm._DemandASTIndex(s_h2)
        t0 = time.perf_counter()
        assert all(idx_h2.bases_of(("a.py", f"C{i}")) == [("actual.py", f"B{i}")] for i in range(n_h2))
        assert (time.perf_counter() - t0) * 1000 < 60.0, mode

    # M1: k=16 depth-truncated diamonds (pure depth AND hybrid cycle+depth) stay linear (< 25 ms),
    # and a strictly shorter valid branch to the same diamond still resolves cleanly!
    s_m1: dict[str, str] = {"actual.py": "class Base:\n    pass\n"}
    for i in range(16):
        if i < 15:
            s_m1[f"d{i + 1}_a.py"] = f"from d{i + 1} import Base\n"
            s_m1[f"d{i + 1}_b.py"] = f"from d{i + 1} import Base\n"
            s_m1[f"d{i}.py"] = f"from d{i + 1}_a import *\nfrom d{i + 1}_b import *\n"
        else:
            s_m1[f"d{i}.py"] = "from actual import Base\n"
    for i in range(485):
        nxt = f"stem{i + 1}" if i < 484 else "d0"
        s_m1[f"stem{i}.py"] = f"from {nxt} import Base\n"
    s_m1["app.py"] = "from stem0 import Base\nclass Sub(Base):\n    pass\n"
    idx_m1 = pm._DemandASTIndex(s_m1)
    t_m1 = time.perf_counter()
    assert idx_m1.bases_of(("app.py", "Sub")) == []
    assert (time.perf_counter() - t_m1) * 1000 < 25.0

    s_m1_cyc = dict(s_m1)
    for i in range(15):
        s_m1_cyc[f"d{i}.py"] = f"from d{i + 1}_a import *\nfrom d{i + 1}_b import *\nfrom d0 import *\n"
    idx_m1c = pm._DemandASTIndex(s_m1_cyc)
    t_m1c = time.perf_counter()
    assert idx_m1c.bases_of(("app.py", "Sub")) == []
    assert (time.perf_counter() - t_m1c) * 1000 < 25.0

    s_m1_short = dict(s_m1)
    s_m1_short["short.py"] = "from d0 import Base\n"
    s_m1_short["mix.py"] = "from short import *\nfrom stem0 import *\n"
    s_m1_short["app2.py"] = "from mix import Base\nclass Sub2(Base):\n    pass\n"
    assert pm._DemandASTIndex(s_m1_short).bases_of(("app2.py", "Sub2")) == [("actual.py", "Base")]

    # M2: N=1000 repeated `Base = Base[int]` (both consecutive AND star-interleaved) stay O(N) with zero RecursionError!
    s_m2a = {
        "actual.py": "class Base:\n    pass\n",
        "app.py": "\n".join(
            ["from actual import Base"] + [x for i in range(1000) for x in ("Base = Base[int]", f"class C{i}(Base): pass")]
        ),
    }
    idx_m2a = pm._DemandASTIndex(s_m2a)
    t_m2a = time.perf_counter()
    assert all(idx_m2a.bases_of(("app.py", f"C{i}")) == [("actual.py", "Base")] for i in range(1000))
    assert (time.perf_counter() - t_m2a) * 1000 < 40.0

    s_m2b = {
        "actual.py": "class Base:\n    pass\n",
        "empty.py": "Z = 1\n",
        "app.py": "\n".join(
            ["from actual import Base"]
            + [x for i in range(1000) for x in ("from empty import *", "Base = Base[int]", f"class C{i}(Base): pass")]
        ),
    }
    idx_m2b = pm._DemandASTIndex(s_m2b)
    t_m2b = time.perf_counter()
    assert all(idx_m2b.bases_of(("app.py", f"C{i}")) == [("actual.py", "Base")] for i in range(999, -1, -1))
    assert (time.perf_counter() - t_m2b) * 1000 < 40.0

    # M3: Delegating `__class_getitem__` (`super()`, `Generic`, `GenericAlias(cls, ...)`) preserves ABI,
    # while non-delegating / mixed / bare-return / other-class `GenericAlias` conservatively shadows!
    s_m3 = {
        "actual.py": (
            "from abc import ABC, abstractmethod\n"
            "from types import GenericAlias\n"
            "from typing import Generic, TypeVar\n"
            "T = TypeVar('T')\n"
            "class SuperDel(ABC, Generic[T]):\n"
            "    def __class_getitem__(cls, item):\n"
            "        return super().__class_getitem__(item)\n"
            "    @abstractmethod\n"
            "    def f(self): pass\n"
            "class GenDel(Generic[T]):\n"
            "    def __class_getitem__(cls, item):\n"
            "        return Generic.__class_getitem__(item)\n"
            "    def f(self): pass\n"
            "class AliasDel:\n"
            "    def __class_getitem__(cls, item):\n"
            "        return GenericAlias(cls, item)\n"
            "    def f(self): pass\n"
            "class OtherAlias:\n"
            "    def __class_getitem__(cls, item):\n"
            "        return GenericAlias(list, item)\n"
            "    def f(self): pass\n"
            "class MixedBad:\n"
            "    def __class_getitem__(cls, item):\n"
            "        if item is None:\n"
            "            return\n"
            "        return super().__class_getitem__(item)\n"
            "    def f(self): pass\n"
        ),
        "app.py": (
            "from actual import SuperDel, GenDel, AliasDel, OtherAlias, MixedBad\n"
            "SuperDel = SuperDel[int]\n"
            "GenDel = GenDel[int]\n"
            "AliasDel = AliasDel[int]\n"
            "OtherAlias = OtherAlias[int]\n"
            "MixedBad = MixedBad[int]\n"
            "class A(SuperDel):\n    def f(self): return 1\n"
            "class B(GenDel):\n    def f(self): return 1\n"
            "class C(AliasDel):\n    def f(self): return 1\n"
            "class D(OtherAlias):\n    def f(self): return 1\n"
            "class E(MixedBad):\n    def f(self): return 1\n"
        ),
    }
    idx_m3 = pm._DemandASTIndex(s_m3)
    assert idx_m3.bases_of(("app.py", "A")) == [("actual.py", "SuperDel")]
    assert idx_m3.bases_of(("app.py", "B")) == [("actual.py", "GenDel")]
    assert idx_m3.bases_of(("app.py", "C")) == [("actual.py", "AliasDel")]
    assert idx_m3.bases_of(("app.py", "D")) == []
    assert idx_m3.bases_of(("app.py", "E")) == []
    evs_m3 = [ev for r, s in s_m3.items() for ev in extract_file_skeleton(s, r)]
    mem_m3 = extract_membrane(s_m3, evs_m3, ["app.py::A.f"])
    assert mem_m3["ancestors"][0]["base_path"] == "actual.py"
    assert mem_m3["abi_contracts"] == ["SuperDel.f"]


def test_v0261_membrane_round10_exact_depth_barrel_mem_common_wildcards_index_and_cgi_origin() -> None:
    import time
    import tracemalloc

    # 1. HIGH H1: Exact depth boundary 512 vs 513 MUST be query-order-independent (NO cache bypass!),
    # verified in BOTH `(First, Second)` and `(Second, First)` orders, star-import variant, and `extract_membrane(First.f)`.
    def _chain(n: int) -> dict[str, str]:
        s = {"actual.py": "class Base:\n    def f(self):\n        return 1\n"}
        for i in range(n):
            nxt = f"d{i + 1}" if i + 1 < n else "actual"
            s[f"d{i}.py"] = f"from {nxt} import Base\n"
        s["app.py"] = (
            "from d0 import Base as A\nfrom d511 import Base as B\n"
            "class First(A):\n    def f(self): return 2\n"
            "class Second(B):\n    def f(self): return 3\n"
        )
        return s

    for n_hops, want_first in ((512, True), (513, False)):
        for order in (("First", "Second"), ("Second", "First")):
            s_c = _chain(n_hops)
            idx_c = pm._DemandASTIndex(s_c)
            got = {c: bool(idx_c.bases_of(("app.py", c))) for c in order}
            assert got["First"] is want_first, (n_hops, order, got)
            assert got["Second"] is True, (n_hops, order, got)
        s_mem = _chain(n_hops)
        evs_mem = [ev for r, s in s_mem.items() for ev in extract_file_skeleton(s, r)]
        mem_only = extract_membrane(s_mem, evs_mem, ["app.py::First.f"])
        assert any(a["base_path"] == "actual.py" for a in mem_only["ancestors"]) is want_first
        s_star = _chain(n_hops)
        s_star["app.py"] = "from d0 import *\nclass First(Base):\n    def f(self): return 2\n"
        assert bool(pm._DemandASTIndex(s_star).bases_of(("app.py", "First"))) is want_first

    # 2. HIGH H2a: Explicit `__all__` barrel (`N=512` star imports × `512` `__all__`) MUST stay O(N) memory (<< 15 MB, was 80 MB!)
    n_bar = 512
    s_bar: dict[str, str] = {f"m{i}.py": f"class B{i}:\n    pass\n" for i in range(n_bar)}
    s_bar["bridge.py"] = (
        "\n".join(f"from m{i} import *" for i in range(n_bar))
        + "\n__all__ = ["
        + ", ".join(f"'B{i}'" for i in range(n_bar))
        + "]\n"
    )
    s_bar["app.py"] = "from bridge import *\nclass C(B0):\n    pass\n"
    tracemalloc.start()
    idx_bar = pm._DemandASTIndex(s_bar)
    assert idx_bar.bases_of(("app.py", "C")) == [("m0.py", "B0")]
    _, peak_bar = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert peak_bar < 15_000_000, peak_bar
    del idx_bar

    # 3. MEDIUM H2b: Common-name wildcard fallback (`N=1000` `class Base` + `1000` subclasses, both all-exported and 999 `__all__=[]`)
    # MUST stay O(N) (`< 30 ms` query time, was `243 ms`!)
    n_cmn = 1000
    app_cmn = (
        "\n".join(f"from m{i} import *" for i in range(n_cmn))
        + "\n"
        + "\n".join(f"class C{i}(Base):\n    pass" for i in range(n_cmn))
    )
    s_cmn1 = {f"m{i}.py": "class Base:\n    pass\n" for i in range(n_cmn)}
    s_cmn1["app.py"] = app_cmn
    idx_cmn1 = pm._DemandASTIndex(s_cmn1)
    t_c1 = time.perf_counter()
    assert all(idx_cmn1.bases_of(("app.py", f"C{i}")) == [(f"m{n_cmn - 1}.py", "Base")] for i in range(n_cmn))
    assert (time.perf_counter() - t_c1) * 1000 < 30.0

    s_cmn2 = {f"m{i}.py": "class Base:\n    pass\n__all__ = []\n" for i in range(1, n_cmn)}
    s_cmn2["m0.py"] = "class Base:\n    pass\n"
    s_cmn2["app.py"] = app_cmn
    idx_cmn2 = pm._DemandASTIndex(s_cmn2)
    t_c2 = time.perf_counter()
    assert all(idx_cmn2.bases_of(("app.py", f"C{i}")) == [("m0.py", "Base")] for i in range(n_cmn))
    assert (time.perf_counter() - t_c2) * 1000 < 30.0

    # 4. MEDIUM M2a: Incremental `last_star_stmt_idx` avoids O(N^2) `_index_file` on N=2000 `from m{i} import *; Base = Base[int]`
    n_m2a = 2000
    s_m2a = {"actual.py": "class Base:\n    pass\n", **{f"m{i}.py": "Z = 1\n" for i in range(n_m2a)}}
    s_m2a["app.py"] = (
        "from actual import Base\n"
        + "".join(f"from m{i} import *\nBase = Base[int]\n" for i in range(n_m2a))
        + "class C(Base):\n    pass\n"
    )
    t_m2a = time.perf_counter()
    idx_m2a = pm._DemandASTIndex(s_m2a)
    assert idx_m2a.bases_of(("app.py", "C")) == [("actual.py", "Base")]
    assert (time.perf_counter() - t_m2a) * 1000 < 250.0

    # 5. MEDIUM M3a: `_is_delegating_class_getitem` rejects local rebinding, `@staticmethod`, `async def`,
    # wrong `super(...)` args, non-stdlib/rebound/monkeypatched `GenericAlias`, while accepting verified stdlib aliases!
    s_m3a = {
        "actual.py": (
            "from types import GenericAlias\n"
            "import types as _t, typing as _tp\n"
            "class GoodSuper:\n"
            "    @classmethod\n"
            "    def __class_getitem__(cls, item):\n"
            "        return super(GoodSuper, cls).__class_getitem__(item)\n"
            "    def f(self): pass\n"
            "class GoodAlias:\n"
            "    def __class_getitem__(cls, item):\n"
            "        return _t.GenericAlias(cls, item)\n"
            "    def f(self): pass\n"
            "class GoodGen:\n"
            "    def __class_getitem__(cls, item):\n"
            "        return _tp.Generic.__class_getitem__(item)\n"
            "    def f(self): pass\n"
            "class BadRebind:\n"
            "    def __class_getitem__(cls, item):\n"
            "        cls = list\n"
            "        return GenericAlias(cls, item)\n"
            "    def f(self): pass\n"
            "class BadStatic:\n"
            "    @staticmethod\n"
            "    def __class_getitem__(item, _):\n"
            "        return GenericAlias(item, str)\n"
            "    def f(self): pass\n"
            "class BadLocalShadow:\n"
            "    def __class_getitem__(cls, item):\n"
            "        GenericAlias = lambda c, i: object\n"
            "        return GenericAlias(cls, item)\n"
            "    def f(self): pass\n"
            "class BadSuperArg:\n"
            "    def __class_getitem__(cls, item):\n"
            "        return super(GoodSuper, cls).__class_getitem__(item)\n"
            "    def f(self): pass\n"
            "class BadAsync:\n"
            "    async def __class_getitem__(cls, item):\n"
            "        return GenericAlias(cls, item)\n"
            "    def f(self): pass\n"
        ),
        "mod_shadow.py": (
            "from custom_mod import GenericAlias\n"
            "class BadModShadow:\n"
            "    def __class_getitem__(cls, item):\n"
            "        return GenericAlias(cls, item)\n"
            "    def f(self): pass\n"
        ),
        "mod_patch.py": (
            "import types\n"
            "types.GenericAlias = lambda c, i: object\n"
            "class BadPatch:\n"
            "    def __class_getitem__(cls, item):\n"
            "        return types.GenericAlias(cls, item)\n"
            "    def f(self): pass\n"
        ),
        "app.py": (
            "from actual import GoodSuper, GoodAlias, GoodGen, BadRebind, BadStatic, BadLocalShadow, BadSuperArg, BadAsync\n"
            "from mod_shadow import BadModShadow\n"
            "from mod_patch import BadPatch\n"
            "GoodSuper = GoodSuper[int]\nGoodAlias = GoodAlias[int]\nGoodGen = GoodGen[int]\n"
            "BadRebind = BadRebind[int]\nBadStatic = BadStatic[int]\nBadLocalShadow = BadLocalShadow[int]\n"
            "BadSuperArg = BadSuperArg[int]\nBadAsync = BadAsync[int]\nBadModShadow = BadModShadow[int]\nBadPatch = BadPatch[int]\n"
            "class G1(GoodSuper): pass\nclass G2(GoodAlias): pass\nclass G3(GoodGen): pass\n"
            "class B1(BadRebind): pass\nclass B2(BadStatic): pass\nclass B3(BadLocalShadow): pass\n"
            "class B4(BadSuperArg): pass\nclass B5(BadAsync): pass\nclass B6(BadModShadow): pass\nclass B7(BadPatch): pass\n"
        ),
    }
    idx_m3a = pm._DemandASTIndex(s_m3a)
    assert idx_m3a.bases_of(("app.py", "G1")) == [("actual.py", "GoodSuper")]
    assert idx_m3a.bases_of(("app.py", "G2")) == [("actual.py", "GoodAlias")]
    assert idx_m3a.bases_of(("app.py", "G3")) == [("actual.py", "GoodGen")]
    for bad in ("B1", "B2", "B3", "B4", "B5", "B6", "B7"):
        assert idx_m3a.bases_of(("app.py", bad)) == [], bad


def test_v0261_membrane_round11_overbudget_fallthrough_unmatched_all_and_cgi_scopes() -> None:
    import time

    # 1. HIGH H1: Over-budget cache hit MUST fall through to uncached exploration at current depth so shorter
    # alternative imports (`from actual import *`) still resolve in BOTH query orders (plain AND `Base = Base[int]`)!
    def _make_bridge(with_self_sub: bool) -> dict[str, str]:
        s = {"actual.py": "class Base:\n    def f(self):\n        return 1\n"}
        for i in range(511):
            nxt = f"d{i + 1}" if i < 510 else "actual"
            s[f"d{i}.py"] = f"from {nxt} import Base\n"
        s["bridge.py"] = "from actual import *\nfrom d0 import *\n" + ("Base = Base[int]\n" if with_self_sub else "")
        s["mid.py"] = "from bridge import Base\n"
        s["app.py"] = (
            "from mid import Base as A\nfrom bridge import Base as B\n"
            "class First(A):\n    def f(self): return 2\n"
            "class Second(B):\n    def f(self): return 3\n"
        )
        return s

    for with_ss in (False, True):
        for order in (("First", "Second"), ("Second", "First")):
            s_b = _make_bridge(with_ss)
            idx_b = pm._DemandASTIndex(s_b)
            assert {c: idx_b.bases_of(("app.py", c)) == [("actual.py", "Base")] for c in order} == {
                "First": True,
                "Second": True,
            }
        s_mem = _make_bridge(with_ss)
        evs_mem = [ev for r, s in s_mem.items() for ev in extract_file_skeleton(s, r)]
        mem_b = extract_membrane(s_mem, evs_mem, ["app.py::Second.f", "app.py::First.f"])
        anc_pairs = {(a["sub"], a["base_path"], a["base"]) for a in mem_b["ancestors"]}
        assert ("First", "actual.py", "Base") in anc_pairs and ("Second", "actual.py", "Base") in anc_pairs

    # 2. MEDIUM H2a: Unmatched static `__all__` barriers (`m0..m11` + `bar0..bar{N-1}` with `__all__=['Z']`)
    # MUST NOT pre-charge reached modules or regress to O(N^2) (including forced global BFS overflow!)
    n_u = 1200
    s_u: dict[str, str] = {
        "actual.py": "\n".join([f"class B{i}:\n    pass" for i in range(n_u)] + ["class Z:\n    pass"]) + "\n"
    }
    all_str = "[" + ", ".join([f"'B{i}'" for i in range(n_u)] + ["'Z'"]) + "]"
    for m in range(12):
        s_u[f"m{m}.py"] = f"from actual import *\n__all__ = {all_str}\n"
    for i in range(n_u):
        s_u[f"bar{i}.py"] = f"from m{i % 12} import *\n__all__ = ['Z']\n"
    s_u["app.py"] = (
        "\n".join(f"from bar{i} import *" for i in range(n_u))
        + "\nfrom actual import *\n"
        + "\n".join(f"class C{i}(B{i}):\n    pass" for i in range(n_u))
    )
    idx_u = pm._DemandASTIndex(s_u)
    t_u = time.perf_counter()
    assert all(idx_u.bases_of(("app.py", f"C{i}")) == [("actual.py", f"B{i}")] for i in range(n_u))
    assert (time.perf_counter() - t_u) * 1000 < 80.0

    # Forced global BFS overflow (129 extra real wildcards) + 1200 unmatched `bar_i` (`__all__=['Z']`)
    s_u2 = {
        "actual.py": "\n".join([f"class B{i}:\n    pass" for i in range(n_u)] + ["class Z:\n    pass"]) + "\n",
        "bridge.py": "from actual import *\n",
        "extra.py": "\n".join(f"from other{j} import *" for j in range(129)) + "\n",
        **{f"other{j}.py": "from bridge import *\n" for j in range(129)},
        **{f"bar{i}.py": "from bridge import *\n__all__ = ['Z']\n" for i in range(n_u)},
        "app.py": (
            "from bridge import *\n"
            + "\n".join(f"from bar{i} import *" for i in range(n_u))
            + "\n"
            + "\n".join(f"class C{i}(B{i}):\n    pass" for i in range(n_u))
        ),
    }
    idx_u2 = pm._DemandASTIndex(s_u2)
    t_u2 = time.perf_counter()
    assert all(idx_u2.bases_of(("app.py", f"C{i}")) == [("actual.py", f"B{i}")] for i in range(n_u))
    assert (time.perf_counter() - t_u2) * 1000 < 80.0

    # 3 & 4. MEDIUM M3a: Reject parameter shadows, `match` guard walrus/yield, nested def/class header walrus,
    # and PEP 572 comprehension walrus, while allowing verified method-local stdlib imports & comprehension-scoped targets!
    s_m3 = {
        "actual.py": (
            "from types import GenericAlias\n"
            "class BadParamShadow:\n"
            "    def __class_getitem__(cls, item, GenericAlias=lambda c, i: list):\n"
            "        return GenericAlias(cls, item)\n"
            "class BadSuperParam:\n"
            "    def __class_getitem__(cls, item, super=lambda: object):\n"
            "        return super().__class_getitem__(item)\n"
            "class BadMatchGuardWalrus:\n"
            "    def __class_getitem__(cls, item):\n"
            "        match item:\n"
            "            case _ if (cls := list):\n"
            "                return GenericAlias(cls, item)\n"
            "class BadMatchGuardYield:\n"
            "    def __class_getitem__(cls, item):\n"
            "        match item:\n"
            "            case _ if (yield item):\n"
            "                return GenericAlias(cls, item)\n"
            "class BadNestedDefault:\n"
            "    def __class_getitem__(cls, item):\n"
            "        def helper(x=(cls := list)):\n"
            "            return x\n"
            "        return GenericAlias(cls, item)\n"
            "class BadNestedDec:\n"
            "    def __class_getitem__(cls, item):\n"
            "        @(cls := list)\n"
            "        def helper(): pass\n"
            "        return GenericAlias(cls, item)\n"
            "class BadCompWalrus:\n"
            "    def __class_getitem__(cls, item):\n"
            "        _ = [x for x in (item,) if (cls := list)]\n"
            "        return GenericAlias(cls, item)\n"
            "class GoodCompScope:\n"
            "    def __class_getitem__(cls, item):\n"
            "        return GenericAlias(cls, tuple(cls for cls in (item,)))\n"
            "class GoodLambdaYield:\n"
            "    def __class_getitem__(cls, item):\n"
            "        _f = lambda: (yield 1)\n"
            "        return GenericAlias(cls, item)\n"
        ),
        "local_imp.py": (
            "class GoodLocalFrom:\n"
            "    def __class_getitem__(cls, item):\n"
            "        from types import GenericAlias\n"
            "        return GenericAlias(cls, item)\n"
            "class GoodLocalMod:\n"
            "    def __class_getitem__(cls, item):\n"
            "        import types as _t\n"
            "        return _t.GenericAlias(cls, item)\n"
            "class BadLocalRebind:\n"
            "    def __class_getitem__(cls, item):\n"
            "        from types import GenericAlias\n"
            "        GenericAlias = lambda c, i: object\n"
            "        return GenericAlias(cls, item)\n"
        ),
        "mod_hdr.py": (
            "from types import GenericAlias\n"
            "def trap(x=(GenericAlias := lambda c, i: list)):\n"
            "    return x\n"
            "class BadModHdr:\n"
            "    def __class_getitem__(cls, item):\n"
            "        return GenericAlias(cls, item)\n"
        ),
        "app.py": (
            "from actual import BadParamShadow, BadSuperParam, BadMatchGuardWalrus, BadMatchGuardYield, "
            "BadNestedDefault, BadNestedDec, BadCompWalrus, GoodCompScope, GoodLambdaYield\n"
            "from local_imp import GoodLocalFrom, GoodLocalMod, BadLocalRebind\n"
            "from mod_hdr import BadModHdr\n"
            + "\n".join(
                f"{nm} = {nm}[int]\nclass C_{nm}({nm}): pass"
                for nm in (
                    "BadParamShadow", "BadSuperParam", "BadMatchGuardWalrus", "BadMatchGuardYield",
                    "BadNestedDefault", "BadNestedDec", "BadCompWalrus", "GoodCompScope", "GoodLambdaYield",
                    "GoodLocalFrom", "GoodLocalMod", "BadLocalRebind", "BadModHdr",
                )
            )
        ),
    }
    idx_m3 = pm._DemandASTIndex(s_m3)
    for bad in (
        "BadParamShadow", "BadSuperParam", "BadMatchGuardWalrus", "BadMatchGuardYield",
        "BadNestedDefault", "BadNestedDec", "BadCompWalrus", "BadLocalRebind", "BadModHdr",
    ):
        assert idx_m3.bases_of(("app.py", f"C_{bad}")) == [], bad
    for good, mod_f in (
        ("GoodCompScope", "actual.py"),
        ("GoodLambdaYield", "actual.py"),
        ("GoodLocalFrom", "local_imp.py"),
        ("GoodLocalMod", "local_imp.py"),
    ):
        assert idx_m3.bases_of(("app.py", f"C_{good}")) == [(mod_f, good)], good


def test_v0261_membrane_round12_shadow_hops_iterative_ast_shared_expl_depth_lru_and_taint() -> None:
    import time
    import tracemalloc

    # 1. HIGH H1: Cached `self_subscript` shadow MUST preserve `c_hops` so a warmed 511-hop custom-__class_getitem__
    # shadow NEVER suppresses a shorter `actual.py::Base` fallback in `(Second, First)` query order!
    def _make_shadow_bridge() -> dict[str, str]:
        s = {
            "actual.py": "class Base:\n    def f(self): return 1\n",
            "other.py": "class Base:\n    def __class_getitem__(cls, x):\n        return object\n    def f(self): return 9\n",
        }
        for i in range(511):
            nxt = f"d{i + 1}" if i < 510 else "other"
            s[f"d{i}.py"] = f"from {nxt} import Base\n"
        s["bridge.py"] = "from actual import *\nfrom d0 import *\nBase = Base[int]\n"
        s["mid.py"] = "from bridge import Base\n"
        s["app.py"] = (
            "from mid import Base as A\nfrom bridge import Base as B\n"
            "class First(A):\n    def f(self): return 2\n"
            "class Second(B):\n    def f(self): return 3\n"
        )
        return s

    for order in (("First", "Second"), ("Second", "First")):
        idx_sh = pm._DemandASTIndex(_make_shadow_bridge())
        got = {c: idx_sh.bases_of(("app.py", c)) for c in order}
        assert got["First"] == [("actual.py", "Base")], (order, got)
        assert got["Second"] == [], (order, got)

    # 2. HIGH H2: Deeply nested valid Python expressions (`"1+"*1400 + "1"`) MUST NOT raise RecursionError!
    deep_expr = "1+" * 1400 + "1"
    s_deep = {
        "actual.py": (
            "from types import GenericAlias\n"
            f"VALUE = {deep_expr}\n"
            "class Base:\n"
            "    def __class_getitem__(cls, item):\n"
            f"        _x = {deep_expr}\n"
            "        return GenericAlias(cls, item)\n"
            "    def f(self): return 1\n"
        ),
        "app.py": "from actual import Base\nBase = Base[int]\nclass Child(Base):\n    def f(self): return 2\n",
    }
    evs_deep = [ev for r, s in s_deep.items() for ev in extract_file_skeleton(s, r)]
    mem_deep = extract_membrane(s_deep, evs_deep, ["app.py::Child.f"])
    assert any(a["sub"] == "Child" and a["base_path"] == "actual.py" for a in mem_deep["ancestors"])

    # 3. MEDIUM M1 + M2: 28 barrels × 2,500 `__all__` (> 65,536 total) across 8 apps reuses global `expl_sym_importers`
    # without duplicating memory or hitting an abort cap!
    n_sym = 2500
    all_2500 = "[" + ", ".join(f"'B{i}'" for i in range(n_sym)) + "]"
    s_bar = {
        "actual.py": "\n".join(f"class B{i}:\n    pass" for i in range(n_sym)) + "\n",
        "bridge.py": "from actual import *\n",
        "extra.py": "\n".join(f"from other{j} import *" for j in range(129)) + "\n",
        **{f"other{j}.py": "from bridge import *\n" for j in range(129)},
        **{f"bar{b}.py": f"from bridge import *\n__all__ = {all_2500}\n" for b in range(28)},
        **{f"app{a}.py": "\n".join(f"from bar{b} import *" for b in range(28)) + "\nclass C(B0):\n    pass\n" for a in range(8)},
    }
    tracemalloc.start()
    idx_bar = pm._DemandASTIndex(s_bar)
    t_b = time.perf_counter()
    for a in range(8):
        assert idx_bar.bases_of((f"app{a}.py", "C")) == [("actual.py", "B0")]
    dt_b = (time.perf_counter() - t_b) * 1000
    _, peak_b = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert dt_b < 150.0 and peak_b < 30_000_000, (dt_b, peak_b)
    del idx_bar

    # 4. MEDIUM M3: Persistent `_mod_depth_failed` LRU prevents retraversing exhausted `chain(513)` across 2,400 subclasses!
    s_m3 = {"actual.py": "class Base:\n    pass\n"}
    for i in range(513):
        nxt = f"d{i + 1}" if i < 512 else "actual"
        s_m3[f"d{i}.py"] = f"from {nxt} import Base\n"
    s_m3["app.py"] = (
        "from d0 import Base as A\nfrom d511 import Base as B\n"
        "class Earlier(B): pass\n"
        + "\n".join(f"class C{i}(A): pass" for i in range(2400))
    )
    idx_m3 = pm._DemandASTIndex(s_m3)
    t_m3 = time.perf_counter()
    assert idx_m3.bases_of(("app.py", "Earlier")) == [("actual.py", "Base")]
    assert all(idx_m3.bases_of(("app.py", f"C{i}")) == [] for i in range(2400))
    assert (time.perf_counter() - t_m3) * 1000 < 80.0

    # 5. MEDIUM M4: `cls.last_item = item` preserves ABI (`cls` is NOT rebound)!
    s_m4 = {
        "actual.py": (
            "from abc import ABC, abstractmethod\n"
            "from types import GenericAlias\n"
            "class Base(ABC):\n"
            "    def __class_getitem__(cls, item):\n"
            "        cls.last_item = item\n"
            "        return GenericAlias(cls, item)\n"
            "    @abstractmethod\n"
            "    def f(self): pass\n"
        ),
        "app.py": "from actual import Base\nBase = Base[int]\nclass Child(Base):\n    def f(self): return 1\n",
    }
    evs_m4 = [ev for r, s in s_m4.items() for ev in extract_file_skeleton(s, r)]
    mem_m4 = extract_membrane(s_m4, evs_m4, ["app.py::Child.f"])
    assert mem_m4["ancestors"][0]["base_path"] == "actual.py" and mem_m4["abi_contracts"] == ["Base.f"]

    # 6. MEDIUM M5: Module-level & method-local stdlib monkeypatching taints `types` across local re-imports!
    s_m5 = {
        "patched1.py": (
            "import types\n"
            "types.GenericAlias = lambda c, i: list\n"
            "class Bad1:\n"
            "    def __class_getitem__(cls, item):\n"
            "        from types import GenericAlias\n"
            "        return GenericAlias(cls, item)\n"
            "class Bad2:\n"
            "    def __class_getitem__(cls, item):\n"
            "        import types as t\n"
            "        return t.GenericAlias(cls, item)\n"
        ),
        "patched2.py": (
            "class BadLocalPatch:\n"
            "    def __class_getitem__(cls, item):\n"
            "        import types as t\n"
            "        t.GenericAlias = lambda c, i: list\n"
            "        from types import GenericAlias\n"
            "        return GenericAlias(cls, item)\n"
        ),
        "app.py": (
            "from patched1 import Bad1, Bad2\nfrom patched2 import BadLocalPatch\n"
            "Bad1 = Bad1[int]\nBad2 = Bad2[int]\nBadLocalPatch = BadLocalPatch[int]\n"
            "class C1(Bad1): pass\nclass C2(Bad2): pass\nclass C3(BadLocalPatch): pass\n"
        ),
    }
    idx_m5 = pm._DemandASTIndex(s_m5)
    for cname in ("C1", "C2", "C3"):
        assert idx_m5.bases_of(("app.py", cname)) == [], cname


def test_v0261_membrane_round13_cycle_depth_provenance_remote_expl_and_taint_precision() -> None:
    import time

    # 1. HIGH 1: Cycle-dependent depth misses MUST retain `f_cyc=True` on replay so they NEVER leak into persistent `_mod_depth_failed`!
    def _make_cyc_leak() -> dict[str, str]:
        s = {"actual.py": "class Base:\n    def f(self): return 1\n"}
        for i in range(513):
            nxt = f"d{i + 1}" if i < 512 else "actual"
            s[f"d{i}.py"] = f"from {nxt} import Base\n"
        s["hub.py"] = "from root import *\nfrom d0 import *\n"
        s["via.py"] = "from hub import *\n"
        s["root.py"] = "from actual import *\nfrom via import *\nfrom hub import *\n"
        s["pre.py"] = "from via import Base\n"
        s["app.py"] = (
            "from root import Base as R\nfrom pre import Base as P\n"
            "class First(R):\n    def f(self): return 2\n"
            "class Second(P):\n    def f(self): return 3\n"
        )
        return s

    for order in (("First", "Second"), ("Second", "First")):
        idx_c = pm._DemandASTIndex(_make_cyc_leak())
        got = {c: idx_c.bases_of(("app.py", c)) for c in order}
        assert got["First"] == [("actual.py", "Base")], (order, got)
        assert got["Second"] == [("actual.py", "Base")], (order, got)

    # 2. MEDIUM 1: Unrelated remote explicit exporters MUST NOT disable `_local_star_reach_cache`!
    n_rem = 1200
    all_b = "[" + ", ".join(f"'B{i}'" for i in range(n_rem)) + "]"
    s_rem = {
        "actual.py": "\n".join(f"class B{i}:\n    pass" for i in range(n_rem)) + "\nclass Z:\n    pass\n",
        "bridge.py": "from actual import *\n",
        "extra.py": "\n".join(f"from other{j} import *" for j in range(129)) + "\n",
        **{f"other{j}.py": "from bridge import *\n" for j in range(129)},
        "remote.py": f"from bridge import *\n__all__ = {all_b}\n",
        "other_app.py": "from remote import *\nclass R(B0): pass\n",
        "local.py": "from bridge import *\n__all__ = ['Z']\n",
        **{f"w{i}.py": "from bridge import *\n" for i in range(n_rem)},
        "app.py": (
            "from local import *\n"
            + "\n".join(f"from w{i} import *" for i in range(n_rem))
            + "\n"
            + "\n".join(f"class C{i}(B{i}): pass" for i in range(n_rem))
        ),
    }
    idx_rem = pm._DemandASTIndex(s_rem)
    t_rem = time.perf_counter()
    assert all(idx_rem.bases_of(("app.py", f"C{i}")) == [("actual.py", f"B{i}")] for i in range(n_rem))
    assert (time.perf_counter() - t_rem) * 1000 < 80.0

    # 3-6. MEDIUM M2-M5: `cls.__class_getitem__ = ...` aborts; pre-taint direct `from types import GenericAlias`
    # stays valid while post-taint/loop/attr/call-time-local stay tainted; annotation-only `types.GenericAlias: object`
    # and `types.marker = True` do NOT taint; local shadowed `t = cls; t.last_item = item` does NOT inherit module `t` taint!
    s_cgi = {
        "m2.py": (
            "from types import GenericAlias\n"
            "class BadSelfMut:\n"
            "    def __class_getitem__(cls, item):\n"
            "        cls.__class_getitem__ = classmethod(lambda c, x: list)\n"
            "        return GenericAlias(cls, item)\n"
            "class BadAliasMut:\n"
            "    def __class_getitem__(cls, item):\n"
            "        alias = cls\n"
            "        alias.__class_getitem__ = classmethod(lambda c, x: list)\n"
            "        return GenericAlias(cls, item)\n"
        ),
        "m3_pre.py": (
            "from types import GenericAlias\n"
            "import types\n"
            "types.GenericAlias = lambda c, i: list\n"
            "class GoodPreTaint:\n"
            "    def __class_getitem__(cls, item):\n"
            "        return GenericAlias(cls, item)\n"
            "class BadAttrCall:\n"
            "    def __class_getitem__(cls, item):\n"
            "        return types.GenericAlias(cls, item)\n"
            "class BadCallTimeLocal:\n"
            "    def __class_getitem__(cls, item):\n"
            "        from types import GenericAlias as GA\n"
            "        return GA(cls, item)\n"
        ),
        "m3_post.py": (
            "import types\n"
            "types.GenericAlias = lambda c, i: list\n"
            "from types import GenericAlias\n"
            "class BadPostTaint:\n"
            "    def __class_getitem__(cls, item):\n"
            "        return GenericAlias(cls, item)\n"
        ),
        "m3_loop.py": (
            "import types\n"
            "for _ in range(2):\n"
            "    from types import GenericAlias\n"
            "    types.GenericAlias = lambda c, i: list\n"
            "class BadLoopTaint:\n"
            "    def __class_getitem__(cls, item):\n"
            "        return GenericAlias(cls, item)\n"
        ),
        "m4.py": (
            "import types\n"
            "types.GenericAlias: object\n"
            "types.marker = True\n"
            "class GoodBenign:\n"
            "    def __class_getitem__(cls, item):\n"
            "        types.GenericAlias: object\n"
            "        types.other_marker = 1\n"
            "        return types.GenericAlias(cls, item)\n"
        ),
        "m5.py": (
            "import types as t\n"
            "from types import GenericAlias\n"
            "class GoodLocalShadow:\n"
            "    def __class_getitem__(cls, item):\n"
            "        t = cls\n"
            "        t.last_item = item\n"
            "        return GenericAlias(cls, item)\n"
            "class GoodLocalShadowAttr:\n"
            "    def __class_getitem__(cls, item):\n"
            "        t = cls\n"
            "        t.GenericAlias = 1\n"
            "        from types import GenericAlias as GA\n"
            "        return GA(cls, item)\n"
            "class BadModTaintInMethod:\n"
            "    def __class_getitem__(cls, item):\n"
            "        t.GenericAlias = lambda c, i: list\n"
            "        return t.GenericAlias(cls, item)\n"
        ),
        "app.py": (
            "from m2 import BadSelfMut, BadAliasMut\n"
            "from m3_pre import GoodPreTaint, BadAttrCall, BadCallTimeLocal\n"
            "from m3_post import BadPostTaint\n"
            "from m3_loop import BadLoopTaint\n"
            "from m4 import GoodBenign\n"
            "from m5 import GoodLocalShadow, GoodLocalShadowAttr, BadModTaintInMethod\n"
            + "\n".join(
                f"{nm} = {nm}[int]\nclass C_{nm}({nm}): pass"
                for nm in (
                    "BadSelfMut", "BadAliasMut", "GoodPreTaint", "BadAttrCall", "BadCallTimeLocal",
                    "BadPostTaint", "BadLoopTaint", "GoodBenign", "GoodLocalShadow",
                    "GoodLocalShadowAttr", "BadModTaintInMethod",
                )
            )
        ),
    }
    idx_cgi = pm._DemandASTIndex(s_cgi)
    for bad in ("BadSelfMut", "BadAliasMut", "BadAttrCall", "BadCallTimeLocal", "BadPostTaint", "BadLoopTaint", "BadModTaintInMethod"):
        assert idx_cgi.bases_of(("app.py", f"C_{bad}")) == [], bad
    for good, mod_f in (
        ("GoodPreTaint", "m3_pre.py"),
        ("GoodBenign", "m4.py"),
        ("GoodLocalShadow", "m5.py"),
        ("GoodLocalShadowAttr", "m5.py"),
    ):
        assert idx_cgi.bases_of(("app.py", f"C_{good}")) == [(mod_f, good)], good


def test_v0261_membrane_round14_m5_local_star_reach_intern_and_elem_budget() -> None:
    import tracemalloc

    # 1. Exact #380 M5 repro: 512 defining modules -> 1 bridge.py -> 2,400 wrappers
    # MUST deduplicate identical cached hit frozensets (peak << 8 MiB, was 67.96 MiB)!
    n_def = 512
    n_wrap = 2400
    s_m5 = {
        **{f"d{i}.py": f"class B{i}:\n    pass\n" for i in range(n_def)},
        "bridge.py": "\n".join(f"from d{i} import *" for i in range(n_def)) + "\n",
        **{f"w{j}.py": "from bridge import *\n" for j in range(n_wrap)},
        "app.py": (
            "\n".join(f"from w{j} import *" for j in range(n_wrap))
            + "\n"
            + "\n".join(f"class C{i}(B{i}): pass" for i in range(n_def))
        ),
    }
    idx = pm._DemandASTIndex(s_m5)
    tracemalloc.start()
    assert all(idx.bases_of(("app.py", f"C{i}")) == [(f"d{i}.py", f"B{i}")] for i in range(n_def))
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert peak < 8_000_000, peak
    assert len(idx._local_star_reach_intern) == 1
    assert idx._local_star_reach_elems == n_wrap <= pm._LOCAL_STAR_REACH_MAX_ELEMS
    del idx

    # 2. Distinct hit sets MUST enforce aggregate `<= _LOCAL_STAR_REACH_MAX_ELEMS` (8,192) & exact refcounts,
    # and a single oversized hit set (> 8,192) MUST bypass without thrashing existing entries!
    idx2 = pm._DemandASTIndex({"a.py": "pass\n"})
    for g in range(20):
        fs = frozenset(f"m_{g}_{k}.py" for k in range(1000))
        idx2._cache_local_star_reach(("a.py", frozenset({f"seed_{g}.py"})), fs)
        assert idx2._local_star_reach_elems <= pm._LOCAL_STAR_REACH_MAX_ELEMS
        assert sum(len(k) for k in idx2._local_star_reach_intern) == idx2._local_star_reach_elems
        assert sum(v[1] for v in idx2._local_star_reach_intern.values()) == len(idx2._local_star_reach_cache)
    assert len(idx2._local_star_reach_cache) == 8 and idx2._local_star_reach_elems == 8000
    huge = frozenset(f"huge_{k}.py" for k in range(10000))
    assert idx2._cache_local_star_reach(("a.py", frozenset({"huge.py"})), huge) is huge
    assert len(idx2._local_star_reach_cache) == 8 and idx2._local_star_reach_elems == 8000
