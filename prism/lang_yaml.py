"""Zero-dependency YAML skeleton extractor (`prism/lang_yaml.py`).

Shared by `prism.skeleton` (universal `.yaml`/`.yml` dispatch) and `prism.llm_anatomy`
(eval task specs & dataset mixing recipes with LLM-band classification), keeping
`prism.skeleton` decoupled from `prism.llm_anatomy`.
"""
from __future__ import annotations

from pathlib import Path
import re
from typing import Callable

from prism.skeleton_types import SkeletonEvent, _clip, _make_event, infer_se_band, split_source_lines

__all__ = ["extract_yaml_skeleton"]

_YAML_TOP_KEY_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_.-]*)\s*:(.*)$")
_YAML_DOC_SEP_RX = re.compile(r"^---\s*$")


def extract_yaml_skeleton(
    source: str,
    path: str,
    *,
    band: str | None = None,
    band_fn: Callable[[str, str, str], str] | None = None,
) -> tuple[SkeletonEvent, ...]:
    """Zero-dep YAML skeleton extractor producing strictly ordered, disjoint 1-based spans."""
    lines = split_source_lines(source)
    if not lines:
        return ()

    n = len(lines)
    anchors: list[tuple[int, str, str]] = []
    seen: dict[str, int] = {}

    def _uniq(name: str, lineno: int) -> str:
        c = seen.get(name, 0)
        seen[name] = c + 1
        return name if c == 0 else f"{name}@{lineno}"

    for idx, raw in enumerate(lines):
        if _YAML_DOC_SEP_RX.match(raw):
            continue
        m = _YAML_TOP_KEY_RX.match(raw)
        if m:
            key = m.group(1)
            val = m.group(2).strip()
            sig = f"{key}: {val}" if val else f"{key}:"
            anchors.append((idx, _uniq(key, idx + 1), _clip(sig)))

    def _resolve_band(chunk: str, title: str = "") -> str:
        if band:
            return band
        if band_fn is not None:
            return band_fn(path, chunk, title)
        return infer_se_band(path, signature=title)

    resolved_band = _resolve_band(source)
    if not anchors:
        first_non_empty = next((ln.strip() for ln in lines if ln.strip()), Path(path).name)
        return (
            _make_event(
                path,
                f"{path}::yaml_document",
                "file",
                1,
                n,
                _clip(first_non_empty),
                lines,
                resolved_band,
            ),
        )

    events: list[SkeletonEvent] = []
    # Leading comments/frontmatter before first top-level key
    if anchors[0][0] > 0:
        lead_end = anchors[0][0]
        lead_first = next((lines[i].strip() for i in range(lead_end) if lines[i].strip()), "")
        if lead_first:
            events.append(
                _make_event(
                    path,
                    f"{path}::header",
                    "doc",
                    1,
                    lead_end,
                    _clip(lead_first),
                    lines,
                    resolved_band,
                )
            )

    for idx_a, (start_i, sym, sig) in enumerate(anchors):
        next_start = anchors[idx_a + 1][0] if idx_a + 1 < len(anchors) else n
        end_i = max(start_i, next_start - 1)
        while end_i > start_i and not lines[end_i].strip():
            end_i -= 1
        start_line = start_i + 1
        end_line = end_i + 1
        if events and start_line <= events[-1].end_line:
            continue
        chunk_txt = "\n".join(lines[start_i : end_i + 1])
        ev_band = _resolve_band(chunk_txt, sig)
        kind = "const" if start_line == end_line else "block"
        events.append(
            _make_event(
                path,
                f"{path}::{sym}",
                kind,
                start_line,
                end_line,
                sig,
                lines,
                ev_band,
            )
        )
    return tuple(events)
