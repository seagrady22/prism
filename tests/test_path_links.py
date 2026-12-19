"""Files are named with ``/`` on every platform, because that is how an import is looked up."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from prism._safe_io import safe_collect_source_files
from prism.cli import main


def test_links_between_files_do_not_depend_on_the_path_separator(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "util.py").write_text("def helper(x):\n    return x * 2\n")
    (pkg / "app.py").write_text("from .util import helper\n\n\ndef start(n):\n    return helper(n) + 1\n")
    monkeypatch.chdir(tmp_path)

    sources, _ = safe_collect_source_files(["pkg"], skip_dirs=frozenset(), allowed_suffixes={".py"})
    assert sorted(sources) == ["pkg/__init__.py", "pkg/app.py", "pkg/util.py"]

    # A seed may be typed the way the shell completes it, or the way Prism prints it.
    typed = f"{Path('pkg', 'app.py')}::start"
    for seed in (typed, "pkg/app.py::start"):
        assert main(["lobe", "pkg", "--seed", seed, "--json"]) == 0
        report = json.loads(capsys.readouterr().out)["report"]
        assert report["missing_seed_ids"] == []
        assert "pkg/util.py::helper" in report["inflated_ids"] + report["sliced_ids"]
        assert main(["kinetics", "pkg", "--seed", seed, "--json"]) == 0
        assert "pkg/app.py::start" in capsys.readouterr().out
