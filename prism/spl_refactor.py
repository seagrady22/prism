"""One command for a test-first refactor, with all project commands run in SPL."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Sequence

from ._spl_git import Refactor, read_files
from ._spl_job import digest, run_job
from .skeleton import compress_skeleton, extract_skeleton, hydrate_spans, render_skeleton

_TEST_DIR = "current_refactor_tests"
_REQUEST = "prism_request.json"
_COMMANDS = ("generate", "edit", "check", "retained")
_WIN_RESERVED = frozenset({
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
})


def _paths(values: list[str]) -> set[str]:
    if not isinstance(values, list):
        raise ValueError("File lists must be JSON arrays")
    for name in values:
        if not isinstance(name, str) or not all(
            re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]*", part)
            and not part.endswith(".")
            and part.split(".", 1)[0].upper() not in _WIN_RESERVED
            for part in name.split("/")
        ):
            raise ValueError(f"Expected a plain repository-relative file name, got {name!r}")
    return set(values)


def _validate(plan: dict, tree: dict) -> tuple[set[str], set[str], set[str], set[str]]:
    roles = ("sources", "add", "context", "tests")
    if not isinstance(plan, dict) or set(plan) - {"task", *_COMMANDS, *roles}:
        raise ValueError("Expected a refactor plan with known fields only")
    for key in ("task", *_COMMANDS):
        if not isinstance(plan.get(key), str) or not plan[key].strip():
            raise ValueError(f"Missing {key} in plan")
    sources, add, context, tests = (_paths(plan.get(k, [])) for k in roles)
    if not sources or not tests:
        raise ValueError("At least one source and one generated test are required")
    if len(sources | add | context) != sum(len(plan.get(k, [])) for k in roles[:3]):
        raise ValueError("Select each input or output once")
    if len(tests) != len(plan["tests"]):
        raise ValueError("Duplicate test name")
    reserved = {_TEST_DIR, _REQUEST}
    if any(p.split("/")[0].casefold() in reserved for p in tree.keys() | add):
        raise ValueError("The test directory and request file must be unused")
    paths = [*tree, *add, *(f"{_TEST_DIR}/{p}" for p in tests)]
    seen: set[str] = set()
    for path in sorted(p.casefold() for p in paths):
        parts = path.split("/")
        if path in seen or any("/".join(parts[:i]) in seen for i in range(1, len(parts))):
            raise ValueError(f"Conflicting paths in refactor: {path}")
        seen.add(path)
    return sources, add, context, tests


def _request(plan: dict, source: dict[str, bytes], attempt: int, feedback: dict) -> bytes:
    texts = {name: data.decode("utf-8") for name, data in sorted(source.items())}
    events = [entry for name, text in texts.items() for entry in extract_skeleton(text, name)]
    skeleton = render_skeleton(compress_skeleton(events, task=plan["task"]), texts)
    spans = hydrate_spans(events, texts, [e.event_id for e in events])
    return json.dumps(dict(task=plan["task"], sources=plan["sources"], add=plan.get("add", []),
                           tests=plan["tests"], attempt=attempt, feedback=feedback,
                           skeleton=skeleton, spans=[asdict(s) for s in spans])).encode()


def refactor(plan: dict, *, host: Path, branch: str, attempts: int,
             resume: bool, flavor: str) -> dict:
    operation = Refactor(branch, resume)
    sources, add, context, names = _validate(plan, operation.tree)
    original = read_files(operation.tree, sources)
    support = read_files(operation.tree, context)
    key = digest(json.dumps([plan, flavor], sort_keys=True).encode())
    task = plan["task"].strip()
    product = original
    feedback = {}
    prior = 0

    def job(stage, inputs, outputs=None):
        return run_job(host, flavor, stage, {**support, **inputs}, plan[stage], outputs)

    if resume:
        tests = operation.restore(operation.pin, {f"{_TEST_DIR}/{n}" for n in names}, key)
        if operation.tip:
            product = operation.restore(operation.tip, sources | add, key)
            prior = operation.saved_attempt()
    else:
        request = _request(plan, original, 0, {})
        generated, _ = job("generate", {**original, _REQUEST: request}, names)
        if not all(content.strip() for content in generated.values()):
            raise ValueError("Empty generated test")
        tests = {f"{_TEST_DIR}/{n}": data for n, data in generated.items()}
        operation.freeze(tests, key)
    print(f"Frozen {operation.tests} {operation.pin}", file=sys.stderr, flush=True)
    _, failure = job("check", {**original, **tests})
    if failure is not None:
        raise ValueError("Generated tests fail on the original code. No edits attempted")

    # A saved candidate can have been interrupted between any two gates.
    for attempt in range(0 if operation.tip else 1, attempts + 1):
        if attempt:
            request = _request(plan, product, prior + attempt, feedback)
            product, _ = job("edit", {**product, **tests, _REQUEST: request}, sources | add)
            for name, data in product.items():
                try:
                    data.decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise ValueError(f"Editable output is not valid UTF-8: {name}") from exc
            if product == original:
                feedback = {"stage": "edit", "output": "No product change"}
                continue
            operation.save_edit(product, key, prior + attempt)
            print(f"Candidate {operation.candidate} {operation.tip}", file=sys.stderr, flush=True)
        for stage, inputs in (("check", {**product, **tests}), ("retained", product)):
            _, failure = job(stage, inputs)
            if failure is not None:
                feedback = {"stage": stage, "output": failure}
                break
        else:
            commit = operation.publish(product, task)
            return dict(branch=branch, base=operation.base, commit=commit, attempts=prior + attempt)
    raise ValueError(f"Exhausted {attempts} attempts at {feedback['stage']}. "
                     f"Tests preserved at {operation.tests}. Retry with --resume")


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="prism spl")
    sub = parser.add_subparsers(required=True)
    action = sub.add_parser("refactor", help="Freeze tests, iterate in SPL, publish only a green product tree")
    action.add_argument("plan", type=Path, help="JSON plan with selected paths and guest commands")
    action.add_argument("--branch", required=True, help="New local result branch")
    action.add_argument("--host", required=True, type=Path, help="Trusted spl_host_v2.py path")
    action.add_argument("--flavor", default="python-dev", help="Installed SPL job flavor")
    action.add_argument("--attempts", type=int, default=3, help="Maximum edit attempts per invocation")
    action.add_argument("--resume", action="store_true", help="Reuse the saved test commit and candidate")
    args = parser.parse_args(argv)
    if args.attempts < 1:
        action.error("--attempts must be positive")
    try:
        result = refactor(json.loads(args.plan.read_bytes()), host=args.host.resolve(strict=True),
                          branch=args.branch, attempts=args.attempts, resume=args.resume,
                          flavor=args.flavor)
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        print(f"prism spl refactor: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0
