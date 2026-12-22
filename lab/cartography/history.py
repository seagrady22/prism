"""Private retrospective repair of a trusted, pinned Prism release.

This is deliberately limited to the two known local Prism trees. It does not
check out HEAD, follow a moving tag, execute repository hooks, or read a remote.
"""
from __future__ import annotations

import difflib
from io import BytesIO
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

from lab.release_cases import DATA, source_excerpt
from prism.skeleton import extract_skeleton

from . import PRIVATE, ROOT, digest, encode, write_new
from .replay import compare, freeze, load

BASE = "7b3bc398687bbb1a33b20a44950e4ff5aa75061c"
LATER = "7c02bc34558317825a0c8ba47ca4cc3d6f906f7f"
TARGET = "prism/furnace.py"
SYMBOL = "_slice_monolith_span"


def materialize(revision, dest):
    if revision not in (BASE, LATER):
        raise ValueError("Only reviewed local Prism versions can run in this driver")
    data = subprocess.check_output(["git", "--no-lazy-fetch", "-C", str(ROOT), "archive",
                                    "--format=tar", revision, "prism"], timeout=30)
    with tarfile.open(fileobj=BytesIO(data)) as files:
        for item in files:
            path = Path(item.name)
            if (not item.isfile() or path.suffix != ".py" or path.parts[0] != "prism"
                    or ".." in path.parts):
                continue
            (dest / path).parent.mkdir(parents=True, exist_ok=True)
            (dest / path).write_bytes(files.extractfile(item).read())


def cases():
    table = json.loads(DATA.read_text(encoding="utf8"))["source_excerpt"]
    tests = [r | {"split": "H-16"} for r in source_excerpt(table)]
    for body, sep, skip, include in product(("return 42", "pass"), ("\n", "\r\n"), (False, True), (False, True)):
        lines = ["def value():", "    " + body]
        kept = [i for i in (0, 1) if i == 0 and not skip or i == 1 and include]
        start = 23
        kwargs = {"body_lines": lines, "excluded_rel_lines": [i for i in (0, 1) if i not in kept],
                  "raw_body_lines": sep.join(lines).splitlines(keepends=True), "start_line": start,
                  "task_terms": [], "max_slice_tokens": 48, "seam_names": []}
        intervals = [[start + min(kept), start + max(kept)]] if kept else []
        tests.append({"goal": f"short-body-{len(tests)}", "split": "extension",
                      "entry": TARGET + "::" + SYMBOL, "kwargs": kwargs,
                      "sets": ["excluded_rel_lines", "task_terms"], "select": [0, 1],
                      "expect": [sep.join(lines[i] for i in kept), intervals]})
    return tests


HARNESS = """
from pathlib import Path
import sys, json
sys.path.insert(0, str(Path.cwd()))
from prism import furnace
assert Path(furnace.__file__).resolve() == Path.cwd() / "prism/furnace.py"
out = {}
for row in json.load(sys.stdin):
    kw = row["kwargs"]
    for k in row["sets"]:
        kw[k] = set(kw[k])
    value = furnace._slice_monolith_span(**kw)
    out[row["goal"]] = [value[i] for i in row["select"]]
print(json.dumps(out))
"""


def run_tree(tree, tests):
    text = (tree / TARGET).read_text(encoding="utf8")
    event = next(e for e in extract_skeleton(text, TARGET) if e.event_id == TARGET + "::" + SYMBOL)
    info = {"signature": event.signature, "source_sha256": digest(text.encode()),
            "span": [event.start_line, event.end_line]}
    proc = subprocess.run([sys.executable, "-I", "-B", "-c", HARNESS], cwd=tree,
                          input=encode(tests), text=True, capture_output=True, timeout=30)
    if proc.returncode:
        raise RuntimeError(proc.stderr[:1200])
    return info, json.loads(proc.stdout)


def patch(text):
    old = "_split_excl(decl_start, hdr_end) or [(decl_start, hdr_end)]"
    if text.count(old) != 1:
        raise ValueError("Expected the original header fallback once")
    return text.replace(old, "_split_excl(decl_start, hdr_end)")


def run(parent=PRIVATE):
    tests = cases()
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp) / "original"
        materialize(BASE, tree)
        before, base = run_tree(tree, tests)
        old = (tree / TARGET).read_text(encoding="utf8")
        changed = patch(old)
        (tree / TARGET).write_text(changed, encoding="utf8")
        alternative, prediction = run_tree(tree, tests)
        if alternative["signature"] != before["signature"]:
            raise ValueError("Candidate changed the interface")
        diff = "".join(difflib.unified_diff(old.splitlines(True), changed.splitlines(True),
                                            "a/" + TARGET, "b/" + TARGET))
        spec = {"case_id": "prism-0.18.0-header-exclusion", "base_revision": BASE,
                "provenance": "Retrospective H-16. Earlier outcomes known. Extension cases are proposed.",
                "requirement": "When a two-line span fits, return every retained line in order and its source range.",
                "interface": before["signature"],
                "binding": "Map one-based omissions to zero-based exclusions. Observe text and inclusive ranges.",
                "before_source": before, "candidate_source": alternative, "cases": tests}
        folder = freeze(parent, spec, base, prediction, diff,
                        "An empty list after header exclusion is meaningful. The fallback restores excluded lines.")
        write_new(folder / "candidate.py", changed)
        record = load(folder)
        later = Path(tmp) / "reference"
        materialize(LATER, later)
        original, observed = run_tree(later, tests)
        if original["signature"] != before["signature"]:
            raise ValueError("Later interface needs an independently documented binding")
        resolution = {"state": "fixed", "revision": LATER, "contract_sha256": record["contract_sha256"],
                      "source": original, "observations": observed}
        write_new(folder / "resolution-0.18.1.json", encode(resolution))
        write_new(folder / "comparison.json", encode(compare(record, resolution)))
        return folder


if __name__ == "__main__":
    print(run())
