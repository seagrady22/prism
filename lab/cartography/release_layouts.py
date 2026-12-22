"""Account for both the visible Prism map and the recoverable test payload."""
from __future__ import annotations

import gzip
import json

from prism.llm_anatomy import extract_llm_skeleton
from prism.skeleton import compress_skeleton, estimate_tokens, render_skeleton

from .release_vector import index, pack, unpack


def modules(rows):
    """Emit the same acceptance data as executable unittest modules for the map comparison."""
    base = ("from pathlib import Path\nimport unittest\nfrom _snapshot_runner import check_case\n"
            "ROOT = Path.cwd().resolve()\n\nclass Checks(unittest.TestCase):\n")
    yield "functions", base + "".join(
        f"    def test_{i:04d}(self):\n        check_case(ROOT, {row!r})\n\n"
        for i, row in enumerate(rows))
    check = ("            with self.subTest(goal=row['goal']):\n"
             "                check_case(ROOT, row)\n")
    single = base + "    def test_release(self):\n"
    data = "".join(f"            {row!r},\n" for row in rows)
    yield "single", single + "        for row in [\n" + data + "        ]:\n" + check
    yield "table", ("from release_vector import unpack\n" + single +
                    "        for row in unpack(" + repr(pack(rows)) + "):\n" + check)


def sizes(text):
    raw = text.encode("utf-8")
    return {"bytes": len(raw), "gzip_bytes": len(gzip.compress(raw, mtime=0))}


def indexed_map(view, groups):
    addresses = index(groups)
    return view + "\n## table.json  (group / row / goal)\n" + "".join(
        f"{group}/{offset} {json.dumps(goal, ensure_ascii=False)}\n"
        for goal, (group, offset) in addresses.items())


def measure(source, rows):
    file = "test_release.py"
    events = extract_llm_skeleton(source, file)
    compressed = compress_skeleton(events)
    view = render_skeleton(compressed, {file: source})
    stats = sizes(source) | {"source_tokens": estimate_tokens(source), "events": len(events),
                             "map_tokens": estimate_tokens(view),
                             "map_goals": sum(repr(r["goal"]) in view for r in rows)}
    return stats, view


def payload(rows):
    compact = pack(rows)
    result = {}
    for name, data in (("array", rows), ("table", compact)):
        text = json.dumps(data, allow_nan=False, separators=(",", ":"), ensure_ascii=False)
        result[name] = sizes(text)
    restored = list(unpack(json.loads(json.dumps(compact, allow_nan=False))))
    if json.dumps(restored, sort_keys=True) != json.dumps(rows, sort_keys=True):
        raise AssertionError("Table failed to preserve the release")
    return result
