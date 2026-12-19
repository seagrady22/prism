"""No walk follows a link to another folder. On Windows that includes junctions, which anyone can make and which can loop."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
from typing import Any, Callable

import pytest

from prism import autocomplete, cli, eidophone, func_chem, llm_anatomy, py_to_cpp_tagger, skeleton
from prism._safe_io import safe_collect_source_files
from prism._tag_team_plan import discover_target_paths
from prism.mcp_server import PrismMCPServer


def _link(link: Path, target: Path) -> None:
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
    else:
        link.symlink_to(target, target_is_directory=True)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """app.py, sub/b.py and sub/task.yaml, with a link from sub back to the top and one out of the project."""
    root, outside = tmp_path / "project", tmp_path / "outside"
    (root / "sub").mkdir(parents=True)
    outside.mkdir()
    for file in (root / "app.py", root / "sub" / "b.py", outside / "other.py"):
        file.write_text(f"def {file.stem}(x):\n    return x + 1\n", encoding="utf-8")
    for folder in (root / "sub", outside):
        (folder / "task.yaml").write_text("task: gsm8k\n", encoding="utf-8")
    _link(root / "sub" / "loop", root)
    _link(root / "ext", outside)
    return root


PY_ONLY = {"skip_dirs": frozenset(), "allowed_suffixes": {".py"}}


def _rel_posix(project: Path, entry: Any) -> str:
    p = Path(entry)
    if p.is_absolute():
        return Path(os.path.relpath(os.path.abspath(p), os.path.abspath(project))).as_posix()
    return p.as_posix()


@pytest.mark.parametrize(
    "walk",
    [
        pytest.param(lambda root: skeleton._walk(root), id="map"),
        pytest.param(lambda root: cli._collect_xray_sources(root), id="xray"),
        pytest.param(lambda root: safe_collect_source_files([root], **PY_ONLY)[0], id="analyzers"),
        pytest.param(lambda root: discover_target_paths(root, ["."]), id="tag-team"),
        pytest.param(lambda root: autocomplete._collect_blind_sources(root), id="autocomplete"),
        pytest.param(lambda root: eidophone._iter_repo_files(root, None, 99), id="eidophone"),
        pytest.param(lambda root: PrismMCPServer(allowed_roots=[str(root)])._expand_directory_entries(str(root), 99), id="server"),
    ],
)
def test_a_walk_lists_each_file_of_the_project_once(project: Path, walk: Callable[[Path], Any]) -> None:
    assert sorted(_rel_posix(project, file) for file in walk(project) if str(file).endswith(".py")) == ["app.py", "sub/b.py"]


def test_counts_leave_linked_folders_out(project: Path) -> None:
    assert func_chem.analyze_paths_chemistry([project])["molecule_count"] == 2
    assert py_to_cpp_tagger.tag_repo_for_py_to_cpp("p", project)["py_files_scanned"] == 2
    assert llm_anatomy.audit_yaml_task_saturation(project)["total_yaml_tasks"] == 1


def test_one_unreadable_path_behind_a_loop_stops_no_analyzer(project: Path) -> None:
    assert safe_collect_source_files([project], **PY_ONLY)[1] == []


def test_junction_pruning_logic_runs_on_every_platform(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify the Windows junction check directly even on POSIX CI."""
    import stat as _stat
    import types
    from prism._safe_io import walk_folders

    root = tmp_path / "proj"
    (root / "real").mkdir(parents=True)
    (root / "junc").mkdir()
    (root / "real" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    (root / "junc" / "skip.py").write_text("x = 2\n", encoding="utf-8")

    orig_lstat = os.lstat
    tag = getattr(_stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(_stat, "IO_REPARSE_TAG_MOUNT_POINT", tag, raising=False)
    monkeypatch.setattr(
        os,
        "lstat",
        lambda p: types.SimpleNamespace(
            st_reparse_tag=tag if os.path.basename(str(p)) == "junc" else 0,
            st_mode=orig_lstat(p).st_mode,
        ),
    )
    found = [
        os.path.relpath(os.path.join(here, fn), str(root)).replace("\\", "/")
        for here, _, files in walk_folders(str(root))
        for fn in files
    ]
    assert found == ["real/ok.py"]


@pytest.mark.parametrize(
    "walk",
    [
        pytest.param(lambda root: skeleton._walk(root), id="map"),
        pytest.param(lambda root: autocomplete._collect_blind_sources(root), id="autocomplete"),
        pytest.param(lambda root: eidophone._iter_repo_files(root, None, 99), id="eidophone"),
    ],
)
def test_a_walk_never_opens_a_folder_it_leaves_out(project: Path, monkeypatch: pytest.MonkeyPatch, walk: Callable[[Path], Any]) -> None:
    """A node_modules can hold 20,000 files, and asking Windows about each of them takes seconds."""
    (project / "node_modules" / "lib").mkdir(parents=True)
    opened: list[str] = []
    scandir = os.scandir
    monkeypatch.setattr(os, "scandir", lambda folder: opened.append(str(folder)) or scandir(folder))
    list(walk(project))
    assert opened and not [folder for folder in opened if "node_modules" in folder]
