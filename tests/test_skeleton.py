"""Unit tests for Prism Pre-LLM Token Skeleton, Multiband Compression, Sidechain Ducking & Span Hydration."""
from __future__ import annotations

from pathlib import Path
from prism.skeleton import (
    assign_relative_tiers,
    compress_skeleton,
    extract_markdown_skeleton,
    extract_python_skeleton,
    hydrate_spans,
    render_skeleton,
)


def test_python_and_markdown_skeleton_compression_and_exact_span_hydration():
    py_src = '''"""Example module."""
def parse_record(raw: str) -> dict:
    """Parse a raw record string into normalized fields."""
    parts = [p.strip() for p in raw.split("|")]
    return {"id": parts[0], "val": float(parts[1]) if len(parts) > 1 else 0.0}

def helper_boilerplate(x: int) -> int:
    a = x + 1
    b = a + 2
    c = b + 3
    d = c + 4
    e = d + 5
    return e
'''
    md_src = """# Architecture Notes

## Big Monolith Runbook
""" + ("Repeated operational checklist line about deployment and server restarts.\n" * 60) + """
## Core Invariant
Zero-net credits must resolve to neutral state before invoicing.
"""

    events = (
        extract_python_skeleton(py_src, "core/records.py")
        + extract_markdown_skeleton(md_src, "docs/infra_deploy.md")
    )
    ranked = assign_relative_tiers(events)
    assert {e.relative_tier for e in ranked} <= {"high", "mid", "low"}

    # Multiband compression hard-limits the bloated DEVOPS doc while preserving core code
    comp = compress_skeleton(ranked, focus_ids=("core/records.py::parse_record",))
    assert comp.compression_ratio > 2.0
    modes = {ce.event.event_id: ce.mode for ce in comp.events}
    assert modes["core/records.py::parse_record"] == "full"
    assert modes["docs/infra_deploy.md#big-monolith-runbook"] in ("stub", "addr")

    # On-demand exact span hydration recovers 100% lossless raw Python source
    sources = {"core/records.py": py_src, "docs/infra_deploy.md": md_src}
    hydrated = hydrate_spans(ranked, sources, ["core/records.py::helper_boilerplate"])
    assert len(hydrated) == 1
    assert "return e" in hydrated[0].source
    rendered = render_skeleton(comp, sources)
    assert "[MODEL:full] core/records.py::parse_record" in rendered


def test_sidechain_key_ducks_background_events_to_clear_headroom():
    prism_root = Path(__file__).resolve().parents[1]
    sources = {}
    all_events = []
    for rel in ("prism/spectrum.py", "prism/envelope.py", "notes/06-twelve-band-eq-and-enveloping.md"):
        txt = (prism_root / rel).read_text(encoding="utf-8")
        sources[rel] = txt
        if rel.endswith(".py"):
            all_events.extend(extract_python_skeleton(txt, rel))
        else:
            all_events.extend(extract_markdown_skeleton(txt, rel))

    normal = compress_skeleton(all_events)
    key_id = "prism/envelope.py::sidechain_compress_signal"
    ducked = compress_skeleton(all_events, sidechain_key_ids=(key_id,))

    assert ducked.sidechain_active is True
    assert ducked.compressed_total_tokens < normal.compressed_total_tokens
    assert ducked.compression_ratio >= 4.0
    by_id = {ce.event.event_id: ce for ce in ducked.events}
    assert by_id[key_id].mode == "full" and by_id[key_id].reason == "sidechain_key"
    # Non-key events ducked cleanly
    non_key_full = [ce for ce in ducked.events if ce.event.event_id != key_id and ce.mode == "full"]
    assert non_key_full == []
