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
    assert sorted(Path(file).name for file in walk(project) if str(file).endswith(".py")) == ["app.py", "b.py"]


def test_counts_leave_linked_folders_out(project: Path) -> None:
    assert func_chem.analyze_paths_chemistry([project])["molecule_count"] == 2
    assert py_to_cpp_tagger.tag_repo_for_py_to_cpp("p", project)["py_files_scanned"] == 2
    assert llm_anatomy.audit_yaml_task_saturation(project)["total_yaml_tasks"] == 1


def test_one_unreadable_path_behind_a_loop_stops_no_analyzer(project: Path) -> None:
    assert safe_collect_source_files([project], **PY_ONLY)[1] == []
