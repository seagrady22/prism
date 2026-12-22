"""Map AC source ranges without expanding cases or evaluating expressions."""
from __future__ import annotations

import re

from .skeleton_types import SkeletonEvent, _make_event, split_source_lines

_HEADER = re.compile(r"(domain|law)[ \t]+([a-z][a-z0-9_]*)")
_CLAUSE = re.compile(r"(for|given|expect)[ \t]+([a-z][a-z0-9_]*)\b")


def extract_ac_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Expose domains and laws as hydratable entries, even during editing."""
    lines = split_source_lines(source.lstrip("\ufeff"))
    headers = [(i, *match.groups()) for i, line in enumerate(lines, 1)
               if (match := _HEADER.fullmatch(line.strip()))]
    events = []
    domain = ""
    seen = set()
    for i, (line_no, kind, name) in enumerate(headers):
        end = headers[i+1][0] - 1 if i+1 < len(headers) else len(lines)
        while end > line_no and not lines[end-1].strip():
            end -= 1
        if kind == "domain":
            domain = name
        ident = f"{path}::{domain}" + ("." + name if kind == "law" else "")
        if ident in seen:
            ident += f"#{line_no}"
        seen.add(ident)
        inputs, outputs = [], []
        for line in lines[line_no:end]:
            match = _CLAUSE.match(line.strip())
            if match:
                (outputs if match[1] == "expect" else inputs).append(match[2])
        sig = f"{kind} {name}"
        if kind == "law":
            sig += f"({', '.join(inputs)}) -> {', '.join(outputs) or '?'}"
        events.append(_make_event(path, ident, kind, line_no, end, sig, lines, band))
    return tuple(events)
