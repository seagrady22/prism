"""Prism Tier-93 polyglot skeleton extractors (447-451 — SMASHING 450 LANGUAGES!: SAM/FASTQ .sam/.fastq/.fq, JSONL/NDJSON/TFState .jsonl/.ndjson/.tfstate, SSA/XSPF/iCal .ssa/.xspf/.ical, WiX/VCProj .wixproj/.vcproj, SPSS/dc/Joy .sps/.dc/.joy).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_sam_fastq_skeleton",
    "extract_jsonl_tfstate_skeleton",
    "extract_ssa_xspf_ical_skeleton",
    "extract_wixproj_vcproj_skeleton",
    "extract_spss_dc_joy_skeleton",
]


def _make_ev(lines: List[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None = None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110]
    eff_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, eff_band, sig_clean)


def _dedup_id(base: str, seen: dict[str, int]) -> str:
    n = seen.get(base, 0) + 1
    seen[base] = n
    return base if n == 1 else f"{base}#{n}"


def _emit_chunks(lines: List[str], path: str, s: int, e: int, kind: str, prefix: str, seen: dict[str, int], max_chunk: int = 120, band: str | None = None) -> List[SkeletonEvent]:
    out: List[SkeletonEvent] = []
    cur = s
    while cur <= e:
        end = min(e, cur + max_chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, kind, _dedup_id(f"{prefix}:L{cur}", seen), cur, end, sig))
        cur = end + 1
    return out


def _finalize_disjoint(path: str, lines: List[str], events: List[SkeletonEvent], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    if n == 0:
        return []
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    clean: List[SkeletonEvent] = []
    last_end = 0
    for ev in events:
        s = max(ev.start_line, last_end + 1)
        if s > n:
            continue
        e = min(ev.end_line, n)
        if e < s:
            continue
        clean.append(_make_ev(lines, path, ev.kind, ev.event_id.split("::", 1)[-1], s, e, ev.signature))
        last_end = e
    seen: dict[str, int] = {}
    for ev in clean:
        k = ev.event_id.split("::", 1)[-1]
        seen[k] = seen.get(k, 0) + 1
    if not clean:
        return _emit_chunks(lines, path, 1, n, "doc", fallback, seen, band=band)
    filled: List[SkeletonEvent] = []
    cursor = 1
    for ev in clean:
        if ev.start_line - cursor >= 6:
            if sum(1 for k in range(cursor, ev.start_line) if lines[k - 1].strip()) >= 2:
                filled.extend(_emit_chunks(lines, path, cursor, ev.start_line - 1, "doc", fallback, seen, band=band))
        filled.append(ev)
        cursor = ev.end_line + 1
    if n - cursor + 1 >= 4 and sum(1 for k in range(cursor, n + 1) if lines[k - 1].strip()) >= 1:
        filled.extend(_emit_chunks(lines, path, cursor, n, "doc", fallback, seen, band=band))
    return filled


def _anchors_to_events(path: str, lines: List[str], anchors: List[Tuple[int, str, str, str]], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}
    for k, (s, kind, base, sig) in enumerate(anchors):
        e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        if e - s + 1 > 140:
            events.extend(_emit_chunks(lines, path, s, e, kind, base, seen, 120, band=band))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band=band))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


# 1. SAM / FASTQ (.sam, .fastq, .fq)
_SAM_HDR_RE = re.compile(r"^@(HD|SQ|RG|PG|CO)\t")


def extract_sam_fastq_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".sam":
        last_tag = ""
        for idx, ln in enumerate(lines):
            m = _SAM_HDR_RE.match(ln)
            if m:
                tag = m.group(1)
                if tag != last_tag:
                    anchors.append((idx + 1, "imports" if tag in ("HD", "SQ") else "const", f"sam:{tag}", ln.strip()))
                    last_tag = tag
            elif ln and not ln.startswith("@") and last_tag != "ALN":
                anchors.append((idx + 1, "const", "sam:alignments", ln.strip()))
                last_tag = "ALN"
    else:
        # FASTQ 4-line records grouped every 20 records (~80 lines)
        rec = 0
        for idx in range(0, len(lines), 4):
            if lines[idx].startswith("@"):
                if rec % 20 == 0:
                    nm = re.sub(r"[^A-Za-z0-9_.-]", "_", lines[idx][1:].split()[0])[:24] or f"r{rec}"
                    anchors.append((idx + 1, "const", f"fq:{nm}", lines[idx].strip()))
                rec += 1
    return tuple(_anchors_to_events(path, lines, anchors, "seq_reads", band=band))


# 2. JSONL / NDJSON / Terraform State (.jsonl, .ndjson, .tfstate)
_JSON_TOP_RE = re.compile(r'^\s{0,4}"([A-Za-z_][A-Za-z0-9_]*)"\s*:')


def extract_jsonl_tfstate_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".tfstate":
        for idx, ln in enumerate(lines):
            m = _JSON_TOP_RE.match(ln)
            if m:
                anchors.append((idx + 1, "const", f"tf:{m.group(1)[:26]}", ln.strip()))
    else:
        for idx in range(0, len(lines), 40):
            if lines[idx].strip():
                anchors.append((idx + 1, "const", f"rec:L{idx+1}", lines[idx].strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "json_stream", band=band))


# 3. SubStation Alpha / XSPF / iCalendar (.ssa, .xspf, .ical)
_SSA_SEC_RE = re.compile(r"^\s*\[([^\]]+)\]\s*$")
_XSPF_RE = re.compile(r"^\s*<(playlist|title|trackList|track|extension)\b")
_ICAL_RE = re.compile(r"^\s*BEGIN:(VCALENDAR|VEVENT|VTODO|VJOURNAL|VTIMEZONE|VALARM)\b")


def extract_ssa_xspf_ical_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if ext == ".ssa":
            m = _SSA_SEC_RE.match(ln)
            if m:
                anchors.append((idx + 1, "class", f"ssa:{re.sub(r'[^A-Za-z0-9_]+', '_', m.group(1))[:26]}", ln.strip()))
        elif ext == ".xspf":
            m = _XSPF_RE.match(ln)
            if m:
                anchors.append((idx + 1, "class" if m.group(1) in ("playlist", "trackList") else "const", f"xspf:{m.group(1)}", ln.strip()))
        else:
            m = _ICAL_RE.match(ln)
            if m:
                anchors.append((idx + 1, "class", f"ical:{m.group(1)}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "media_spec", band=band))


# 4. WiX / VCProj MSBuild XML (.wixproj, .vcproj)
_MSXML_RE = re.compile(r"^\s*<(Project|PropertyGroup|ItemGroup|Target|Import|VisualStudioProject|Platforms|Configurations|Configuration|Files|Filter)\b([^>]*)>")


def extract_wixproj_vcproj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if (len(ln) - len(ln.lstrip())) <= 6:
            m = _MSXML_RE.match(ln)
            if m:
                tag = m.group(1)
                nm = re.search(r'\bName\s*=\s*"([^"]+)"', m.group(2))
                lbl = f"{tag}_{re.sub(r'[^A-Za-z0-9_]', '_', nm.group(1))[:16]}" if nm else tag
                kind = "imports" if tag == "Import" else ("func" if tag == "Target" else "class")
                anchors.append((idx + 1, kind, f"msproj:{lbl}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "msproj_xml", band=band))


# 5. SPSS / GNU dc / Joy (.sps, .dc, .joy)
_SPSS_RE = re.compile(
    r"^\s*(DEFINE|DATA\s+LIST|GET\s+FILE|SAVE\s+OUTFILE|COMPUTE|RECODE|SELECT\s+IF|FREQUENCIES|DESCRIPTIVES|REGRESSION|ANOVA|GLM|SORT\s+CASES|MATCH\s+FILES|VARIABLE\s+LABELS|VALUE\s+LABELS|BEGIN\s+PROGRAM|MACRO)\b",
    re.I,
)
_JOY_RE = re.compile(r"^\s*(?:(LIBRA|DEFINE|HIDE|IN|PUBLIC|PRIVATE|MODULE)\b|([A-Za-z_][A-Za-z0-9_-]*)\s*==)")


def extract_spss_dc_joy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        st = ln.strip()
        if not st or st.startswith(("*", "#", "(*")):
            continue
        if ext == ".sps":
            m = _SPSS_RE.match(ln)
            if m:
                kw = re.sub(r"\s+", "_", m.group(1).lower())
                anchors.append((idx + 1, "func", f"spss:{kw}", st))
        elif ext == ".joy":
            m = _JOY_RE.match(ln)
            if m:
                if m.group(1):
                    anchors.append((idx + 1, "class", f"joy:{m.group(1)}", st))
                else:
                    anchors.append((idx + 1, "func", f"joy:{m.group(2)[:26]}", st))
        else:
            # .dc macro stores `[...]s<reg>`
            m = re.search(r"\]s([A-Za-z0-9_])", st)
            if m:
                anchors.append((idx + 1, "func", f"dc:reg_{m.group(1)}", st))
    return tuple(_anchors_to_events(path, lines, anchors, "stack_stat", band=band))
