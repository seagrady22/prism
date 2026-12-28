"""Regression tests for Prism scope-honesty invariants:
  1. `prism_packet` sets `body_clipped=True` ONLY when final body clipping occurs,
     and reconciles `event_ids` / `omitted_event_ids` against delivered text.
  2. Static ReDoS analysis covers real 500–4,096-char regexes and explicitly marks
     quantified patterns over `MAX_REDOS_PATTERN_CHARS` as unanalyzed (never silently safe).
  3. `render_worker_brief` embeds the 1-line fix-here / spawn-issue / silence contract
     inside the shared KV-cache prefix.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def test_prism_packet_body_clipped_and_post_clip_event_ids(tmp_path: Path) -> None:
    from prism.mcp_server import PrismMCPServer

    # Small normal file -> unclipped, `body_clipped` key must be absent (0 extra tokens)
    small = tmp_path / "small.py"
    small.write_text("def a():\n    return 1\n\ndef b():\n    return 2\n", encoding="utf-8")
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    def call(args: dict[str, Any]) -> dict[str, Any]:
        resp = srv.handle_message({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "prism_packet", "arguments": args},
        })
        return json.loads(resp["result"]["content"][0]["text"])

    unclipped = call({"paths": ["small.py"], "task": "inspect a", "budget_tokens": 2000})
    assert unclipped["ok"] is True
    assert "body_clipped" not in unclipped

    # Pinned huge function + trailing function forces final safety clip (`pre_clip_bytes > max_body_chars`)
    big = tmp_path / "big.py"
    huge_body = "\n".join(f"    v{i} = {i} * 12345  # filler_line_{i}" for i in range(180))
    big.write_text(
        f"def pinned_huge(x):\n{huge_body}\n    return x\n\ndef trailing_fn(y):\n    return y + 1\n",
        encoding="utf-8",
    )
    clipped = call({
        "paths": ["big.py"],
        "task": "inspect pinned_huge and trailing_fn",
        "sidechain_key_ids": ["big.py::pinned_huge"],
        "budget_tokens": 350,
        "include_event_ids": True,
        "compact_response": False,
    })
    assert clipped["ok"] is True
    assert clipped.get("body_clipped") is True
    assert clipped["truncated"] is True
    # Any event_id claimed in `event_ids` must actually appear in the delivered packet body
    for eid in clipped["event_ids"]:
        assert eid in clipped["packet"]
    if "big.py::trailing_fn" not in clipped["packet"]:
        assert "big.py::trailing_fn" not in clipped["event_ids"]
        assert "big.py::trailing_fn" in clipped["omitted_event_ids"]


def test_redos_analyzes_600_char_pattern_and_flags_over_cap_as_skipped() -> None:
    from prism._defects_regex import MAX_REDOS_PATTERN_CHARS
    from prism.defects import scan_python_defects

    # 600-char pattern containing a genuine nested quantifier was previously silently skipped (>500)
    pad = "|".join(f"kw_{i:03d}" for i in range(85))  # > 550 chars
    src_mid = f'import re\nRX = re.compile(r"^(?:{pad}|(a+)+)$")\n'
    findings_mid = scan_python_defects({"mod.py": src_mid})
    assert any(f["scar_type"] == "redos_nested_quantifier" for f in findings_mid)

    # Pattern over MAX_REDOS_PATTERN_CHARS with quantifiers must be explicitly reported as skipped
    huge_pad = "|".join(f"tok_{i:04d}" for i in range(520))  # > 4,600 chars
    assert len(huge_pad) > MAX_REDOS_PATTERN_CHARS
    src_huge = f'import re\nRX = re.compile(r"^(?:{huge_pad})+$")\n'
    findings_huge = scan_python_defects({"mod.py": src_huge})
    skipped = [f for f in findings_huge if f["scar_type"] == "redos_pattern_too_long_to_analyze"]
    assert len(skipped) == 1 and skipped[0]["severity"] == "low"


def test_tag_team_brief_shared_prefix_carries_scope_rule() -> None:
    from prism._tag_team_plan import render_worker_brief

    b1 = render_worker_brief("w1", "core", 1, (), ["a.py"], "fix bug", "IR", "PKT")
    b2 = render_worker_brief("w2", "tests", 1, (), ["b.py"], "fix bug", "IR", "PKT")
    assert "# SCOPE RULE: edit only OWNED FILES;" in b1
    # Must sit in the shared prefix before `# WORKER KERNEL ARGS` so KV-cache stays identical
    p1 = b1.split("# WORKER KERNEL ARGS", 1)[0]
    p2 = b2.split("# WORKER KERNEL ARGS", 1)[0]
    assert p1 == p2 and "# SCOPE RULE:" in p1
