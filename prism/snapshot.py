"""Build portable contract tests and metest goalposts from a Python source snapshot."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Sequence

from prism import _snapshot_runner as runner
from prism._safe_io import safe_collect_source_files
from prism.eidophone import _is_test_rel
from prism.skeleton import extract_python_skeleton

_SKIP = frozenset({"build", "dist", "venv", "env", "node_modules", "vendor", "__pycache__",
                   "tests", "test", "spec", "__tests__"})


def snapshot(path: Path) -> dict:
    """Collect source identities and callable interfaces without importing the project."""
    root = path if path.is_dir() else path.parent
    sources, errors = safe_collect_source_files(
        [path], skip_dirs=_SKIP, allowed_suffixes={".py"}, max_bytes=32 * 1024 * 1024,
        strict_utf8=True,
    )
    if errors:
        raise ValueError("Could not read source: " + ", ".join(errors))
    files, contracts = {}, {}
    for filename, source in sorted(sources.items()):
        rel = Path(filename).relative_to(root).as_posix()
        if not rel.endswith(".py") or _is_test_rel(rel):
            continue
        text = source.removeprefix("\ufeff")
        tree = ast.parse(text, filename=rel)
        events = extract_python_skeleton(text, rel)
        # Use Prism's callable spans, preserving overloads without locking line numbers.
        spans = (e for e in events if e.kind in ("func", "async_func", "method"))
        for event, (name, line, signature) in zip(spans, runner.declarations(tree), strict=True):
            if not event.start_line <= line <= event.end_line:
                raise ValueError(f"{rel}:{line}: missing Prism span for {name}")
            contracts[f"{event.path}::{name}"] = signature
        files[rel] = hashlib.sha256(source.encode()).hexdigest()
    if not contracts:
        raise ValueError("No Python function or method contracts found")
    fingerprint = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    return {"version": 1, "source_sha256": fingerprint, "files": files,
            "contracts": contracts, "cases": []}


def validate_entry(entry: str, contracts: dict) -> None:
    if entry not in contracts or "." in entry.split("::", 1)[1] or "#" in entry:
        raise ValueError(f"Expected a top-level callable such as app.py::total, got {entry!r}")
    if entry + "#2" in contracts or "async def " in contracts[entry]:
        raise ValueError(f"Expected a unique synchronous function: {entry}")


def read_cases(path: Path, contracts: dict) -> list[dict]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty array of acceptance cases")
    goals = set()
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or not {"entry", "expect", "goal"} <= row.keys():
            raise ValueError(f"Case {i} requires entry, goal and expect")
        if not isinstance(row["goal"], str) or not row["goal"] or row["goal"] in goals:
            raise ValueError(f"Case {i} requires a unique, nonempty goal")
        if not isinstance(row["entry"], str):
            raise ValueError(f"Case {i} requires a string entry")
        validate_entry(row["entry"], contracts)
        if not isinstance(row.get("args", []), list) or not isinstance(row.get("kwargs", {}), dict):
            raise ValueError(f"Case {i} requires array args and object kwargs")
        if "select" in row and not (isinstance(row["select"], list) and row["select"]
                                    and all(type(k) in (int, str) for k in row["select"])):
            raise ValueError(f"Case {i} requires nonempty select keys")
        if not isinstance(row.get("sets", []), list) or not all(
            isinstance(k, str) and isinstance(row.get("kwargs", {}).get(k), list)
            for k in row.get("sets", [])
        ):
            raise ValueError(f"Case {i} requires sets to name array-valued kwargs")
        row["origin"] = "supplied"
        goals.add(row["goal"])
    return rows


def generate(path: Path, out: Path, *, cases: Path | None = None, record: Path | None = None,
             capture: Sequence[str] = ()) -> dict:
    """Stage a new bundle. Only --record runs target code, in a separate process."""
    if out.exists() or out.is_symlink():
        raise ValueError(f"Choose a new output directory: {out}")
    if capture and not record:
        raise ValueError("--capture requires --record")
    path = path.resolve()
    root = path if path.is_dir() else path.parent
    data = snapshot(path)
    contracts = data["contracts"]
    if cases:
        data["cases"] = read_cases(cases, contracts)
    for entry in capture:
        validate_entry(entry, contracts)
    goals = {key: {"metest": {"goal": key, "expect": "1", "actual": ""}} for key in contracts}
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "bundle"
        stage.mkdir()
        script = stage / "test_contracts.py"
        shutil.copyfile(runner.__file__, script)
        manifest = stage / "snapshot.json"
        goalfile = stage / "metests.json"
        runner.write_json(manifest, data)
        runner.write_json(goalfile, goals)
        if record:
            observations = Path(tmp) / "run.json"
            cmd = [sys.executable, "-I", "-B", str(script.resolve()), "--root", str(root),
                   "--exercise", str(record.resolve()), "--record", str(observations.resolve())]
            for entry in capture:
                cmd.extend(["--capture", entry])
            subprocess.run(cmd, cwd=root, check=True)
            observed = runner.read_json(observations)
            goals = {key: goals[key] for key in observed["hits"]}
            if {row["goal"] for row in data["cases"]} & {row["goal"] for row in observed["cases"]}:
                raise ValueError("Supplied and recorded cases must use distinct goals")
            data["cases"].extend(observed["cases"])
            keep = set(goals) | {row["entry"] for row in data["cases"]}
            data["contracts"] = {key: contracts[key] for key in sorted(keep)}
            files = {key.split("::", 1)[0] for key in keep}
            data["files"] = {key: data["files"][key] for key in sorted(files)}
            for case in observed["cases"]:
                key = case["goal"]
                expected = json.dumps(case["expect"], sort_keys=True)
                goals[key] = {"metest": {"goal": key, "expect": expected, "actual": ""}}
            data["recorded"] = True
            manifest.unlink()
            goalfile.unlink()
            runner.write_json(manifest, data)
            runner.write_json(goalfile, goals)
        stage.rename(out)
    return {"files": len(data["files"]), "contracts": len(data["contracts"]),
            "metests": len(goals), "cases": len(data["cases"])}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="prism snapshot", description=__doc__)
    parser.add_argument("path", nargs="?", type=Path, default=Path.cwd(), help="Source root or Python file")
    parser.add_argument("--out", required=True, type=Path, help="New release bundle directory")
    parser.add_argument("--cases", type=Path, help="JSON array of independent acceptance cases")
    parser.add_argument("--record", type=Path, help="Execute a trusted scenario and retain only reached goals")
    parser.add_argument("--capture", action="append", default=[], metavar="FILE.py::FUNCTION",
                        help="With --record, save distinct replayable JSON calls as regression tests")
    args = parser.parse_args(argv)
    try:
        stats = generate(**vars(args))
    except (OSError, ValueError, SyntaxError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(f"{args.out}: {stats['files']} files, {stats['contracts']} interface contracts, "
          f"{stats['cases']} behavior cases, {stats['metests']} metest goals")
    return 0
