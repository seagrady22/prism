"""Shared stdlib-only span, anchor, and chunk primitives for ``prism.lang_*`` extractors.

Sits directly on ``prism.skeleton_types`` with zero dependencies on any ``lang_*``
module so peripheral language extractors never drag sibling tiers into memory or
duplicate hundreds of identical disjoint-finalization / anchor-chunking helpers.
"""
from __future__ import annotations

import re
from typing import Callable, List, Sequence, Tuple
import unicodedata

from prism.skeleton_types import SkeletonEvent, _clip, _make_event, infer_se_band

__all__ = [
    "make_unique",
    "ev",
    "mk",
    "sig_from_line",
    "dedup_id",
    "slug",
    "apply_band",
    "make_ev",
    "make_ev_raw",
    "emit_chunks",
    "emit_chunked",
    "finalize_disjoint_filled",
    "finalize_disjoint_compact",
    "build_from_anchors",
    "anchors_to_events_filled",
    "chunk_fallback_line",
    "chunk_fallback_part",
    "emit_anchored",
    "anchors_to_events_sorted",
    "anchors_to_events_part",
    "anchors_to_events_cont",
    "attach_prefix_doc_strict",
    "attach_prefix_doc_skip_blank",
    "append_anchor_dedup",
    "append_anchor_stride",
    "fallback_doc_event_chunked",
    "fallback_doc_event_single",
    "clean_ident",
    "clean_ident_colon",
]


def make_unique() -> Callable[[str, int], str]:
    seen: dict[str, int] = {}

    def _u(name: str, line_no: int) -> str:
        c = seen.get(name, 0)
        seen[name] = c + 1
        return name if c == 0 else f"{name}@{line_no}"

    return _u


def ev(
    path: str,
    sym: str,
    kind: str,
    start: int,
    end: int,
    sig: str,
    lines: Sequence[str],
    band: str | None,
    *,
    container_end_line: int = 0,
) -> SkeletonEvent:
    return _make_event(
        path,
        f"{path}::{sym}",
        kind,
        start,
        end,
        sig,
        lines,
        band,
        container_end_line=container_end_line,
    )


def mk(
    lines: Sequence[str],
    path: str,
    st0: int,
    en0: int,
    kind: str,
    sym: str,
    band: str | None,
    sig: str,
    *,
    container_end_line: int = 0,
) -> SkeletonEvent:
    return ev(
        path,
        sym,
        kind,
        st0 + 1,
        en0 + 1,
        sig,
        lines,
        band,
        container_end_line=container_end_line,
    )


def sig_from_line(line: str) -> str:
    return _clip(re.sub(r"\s+", " ", line.strip()))


def dedup_id(base: str, seen: dict[str, int]) -> str:
    n = seen.get(base, 0) + 1
    seen[base] = n
    return base if n == 1 else f"{base}#{n}"


def slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def apply_band(events: List[SkeletonEvent], band: str | None) -> tuple[SkeletonEvent, ...]:
    if not band:
        return tuple(events)
    return tuple(item for item in events if item.band == band)


def make_ev(
    lines: Sequence[str],
    path: str,
    kind: str,
    eid: str,
    s: int,
    e: int,
    sig: str,
    band: str | None = None,
) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    eff_band = band or infer_se_band(path)
    return mk(lines, path, s - 1, max(s, e) - 1, kind, eid, eff_band, sig_clean)


def make_ev_raw(
    lines: Sequence[str],
    path: str,
    kind: str,
    eid: str,
    s: int,
    e: int,
    sig: str,
    band: str | None = None,
) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110]
    eff_band = band or infer_se_band(path)
    return mk(lines, path, s - 1, max(s, e) - 1, kind, eid, eff_band, sig_clean)


def emit_chunks(
    lines: Sequence[str],
    path: str,
    s: int,
    e: int,
    kind: str,
    prefix: str,
    seen: dict[str, int],
    max_chunk: int = 120,
    band: str | None = None,
) -> List[SkeletonEvent]:
    out: List[SkeletonEvent] = []
    cur = s
    while cur <= e:
        end = min(e, cur + max_chunk - 1)
        cs, ce = cur, end
        while cs <= ce and not lines[cs - 1].strip():
            cs += 1
        while ce >= cs and not lines[ce - 1].strip():
            ce -= 1
        if cs <= ce:
            out.append(
                make_ev(lines, path, kind, dedup_id(f"{prefix}:L{cs}", seen), cs, ce, lines[cs - 1].strip(), band=band)
            )
        cur = end + 1
    return out


def emit_chunked(
    events: list[SkeletonEvent],
    lines: Sequence[str],
    path: str,
    st: int,
    en: int,
    kind: str,
    base_lbl: str,
    band: str,
    sig: str,
    unique,
) -> None:
    if en - st + 1 <= 180:
        events.append(mk(lines, path, st, en, kind, unique(base_lbl, st + 1), band, sig))
        return
    cur, part = st, 1
    while cur <= en:
        ce = min(en, cur + 139)
        csig = sig if part == 1 else sig_from_line(lines[cur].strip() or base_lbl)
        events.append(mk(lines, path, cur, ce, kind, unique(f"{base_lbl}_p{part}", cur + 1), band, csig))
        cur = ce + 1
        part += 1


def finalize_disjoint_filled(
    path: str,
    lines: Sequence[str],
    events: List[SkeletonEvent],
    fallback: str,
    band: str | None = None,
) -> List[SkeletonEvent]:
    n = len(lines)
    if n == 0:
        return []
    events.sort(key=lambda item: (item.start_line, item.end_line))
    clean: List[SkeletonEvent] = []
    last_end = 0
    for item in events:
        s = max(item.start_line, last_end + 1)
        if s > n:
            continue
        e = min(item.end_line, n)
        if e < s:
            continue
        sig = item.signature.strip() or next(
            (lines[k - 1].strip() for k in range(s, e + 1) if lines[k - 1].strip()), ""
        )
        if not sig:
            continue
        clean.append(
            make_ev(lines, path, item.kind, item.event_id.split("::", 1)[-1], s, e, sig, band=band or item.band)
        )
        last_end = e
    seen: dict[str, int] = {}
    for item in clean:
        k = item.event_id.split("::", 1)[-1]
        seen[k] = seen.get(k, 0) + 1
    if not clean:
        return emit_chunks(lines, path, 1, n, "doc", fallback, seen, band=band)
    filled: List[SkeletonEvent] = []
    cursor = 1
    for item in clean:
        if item.start_line - cursor >= 6:
            if sum(1 for k in range(cursor, item.start_line) if lines[k - 1].strip()) >= 2:
                filled.extend(emit_chunks(lines, path, cursor, item.start_line - 1, "doc", fallback, seen, band=band))
        filled.append(item)
        cursor = item.end_line + 1
    if n - cursor + 1 >= 4 and sum(1 for k in range(cursor, n + 1) if lines[k - 1].strip()) >= 1:
        filled.extend(emit_chunks(lines, path, cursor, n, "doc", fallback, seen, band=band))
    return filled


def finalize_disjoint_compact(
    path: str,
    lines: Sequence[str],
    events: List[SkeletonEvent],
    fallback: str,
    band: str | None = None,
) -> List[SkeletonEvent]:
    n = len(lines)
    if not n:
        return []
    seen: dict[str, int] = {}
    if not events:
        return emit_chunks(lines, path, 1, n, "module", fallback, seen, band=band)
    events.sort(key=lambda item: (item.start_line, item.end_line))
    out: List[SkeletonEvent] = []
    prev_end = 0
    for item in events:
        s = max(item.start_line, prev_end + 1)
        e = min(item.end_line, n)
        if s > e:
            continue
        if s > prev_end + 1:
            out.extend(emit_chunks(lines, path, prev_end + 1, s - 1, "const", f"{fallback}_gap", seen))
        if s != item.start_line or e != item.end_line:
            item = make_ev(lines, path, item.kind, item.event_id, s, e, item.signature)
        out.append(item)
        prev_end = e
    if prev_end < n:
        out.extend(emit_chunks(lines, path, prev_end + 1, n, "const", f"{fallback}_tail", seen))
    return out


def build_from_anchors(
    lines: Sequence[str],
    path: str,
    anchors: Sequence[Tuple[int, str, str, str]],
    fallback: str,
    max_chunk: int = 120,
    band: str | None = None,
) -> List[SkeletonEvent]:
    n = len(lines)
    if not anchors:
        return finalize_disjoint_compact(path, lines, [], fallback, band=band)
    seen: dict[str, int] = {}
    events: List[SkeletonEvent] = []
    for idx, (ln, kind, label, sig) in enumerate(anchors):
        end = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        while end > ln and not lines[end - 1].strip():
            end -= 1
        if end - ln + 1 <= max_chunk:
            events.append(make_ev(lines, path, kind, dedup_id(label, seen), ln, end, sig, band=band))
        else:
            events.append(make_ev(lines, path, kind, dedup_id(label, seen), ln, ln + max_chunk - 1, sig, band=band))
            events.extend(
                emit_chunks(lines, path, ln + max_chunk, end, "const", f"{label}_cont", seen, max_chunk, band=band)
            )
    return finalize_disjoint_compact(path, lines, events, fallback, band=band)


def anchors_to_events_filled(
    path: str,
    lines: Sequence[str],
    anchors: Sequence[Tuple[int, str, str, str]],
    fallback: str,
    band: str | None = None,
) -> List[SkeletonEvent]:
    n = len(lines)
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}
    for k, (s, kind, base, sig) in enumerate(anchors):
        e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        if e - s + 1 > 140:
            events.extend(emit_chunks(lines, path, s, e, kind, base, seen, 120, band=band))
        else:
            events.append(make_ev(lines, path, kind, dedup_id(base, seen), s, e, sig, band=band))
    return finalize_disjoint_filled(path, lines, events, fallback, band=band)


def chunk_fallback_line(
    lines: Sequence[str],
    path: str,
    prefix: str,
    band: str | None,
    chunk: int = 120,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    out: list[SkeletonEvent] = []
    cur = 1
    while cur <= n:
        end = min(n, cur + chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(make_ev(lines, path, "block", f"{prefix}:chunk_L{cur}", cur, end, sig, band))
        cur = end + 1
    return tuple(out)


def chunk_fallback_part(
    lines: Sequence[str],
    path: str,
    pfx: str,
    band: str | None,
    max_chunk: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    evs: list[SkeletonEvent] = []
    cur, idx = 1, 1
    while cur <= n:
        end = min(n, cur + max_chunk - 1)
        sig = next((lines[k - 1] for k in range(cur, end + 1) if lines[k - 1].strip()), f"{pfx} part {idx}")
        evs.append(make_ev(lines, path, "block", f"{pfx}:part_{idx}", cur, end, sig, band))
        cur, idx = end + 1, idx + 1
    return tuple(evs)


def emit_anchored(
    lines: Sequence[str],
    path: str,
    pfx: str,
    band: str | None,
    anchors: Sequence[tuple[int, str, str, str]],
) -> tuple[SkeletonEvent, ...]:
    if not anchors:
        return chunk_fallback_part(lines, path, pfx, band)
    n = len(lines)
    evs: list[SkeletonEvent] = []
    seen: dict[str, int] = {}

    def _uniq(base: str) -> str:
        c = seen.get(base, 0) + 1
        seen[base] = c
        return base if c == 1 else f"{base}_{c}"

    if anchors[0][0] > 1:
        end_h = anchors[0][0] - 1
        while end_h > 1 and not lines[end_h - 1].strip():
            end_h -= 1
        if any(lines[k - 1].strip() for k in range(1, end_h + 1)):
            sub, part = 1, 1
            while sub <= end_h:
                sub_e = min(end_h, sub + 240 - 1)
                sig = next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), f"{pfx} header")
                eid = _uniq(f"{pfx}:header" if part == 1 else f"{pfx}:header_p{part}")
                evs.append(make_ev(lines, path, "imports" if part == 1 else "block", eid, sub, sub_e, sig, band))
                sub, part = sub_e + 1, part + 1

    for i, (start, kind, name, sig) in enumerate(anchors):
        end = (anchors[i + 1][0] - 1) if (i + 1 < len(anchors)) else n
        while end > start and not lines[end - 1].strip():
            end -= 1
        if end - start + 1 > 420:
            sub, part = start, 1
            while sub <= end:
                sub_e = min(end, sub + 240 - 1)
                eid = _uniq(f"{pfx}:{name}" if part == 1 else f"{pfx}:{name}_p{part}")
                ssig = sig if part == 1 else next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), sig)
                evs.append(make_ev(lines, path, kind if part == 1 else "block", eid, sub, sub_e, ssig, band))
                sub, part = sub_e + 1, part + 1
        else:
            evs.append(make_ev(lines, path, kind, _uniq(f"{pfx}:{name}"), start, end, sig, band))
    return tuple(evs)


def anchors_to_events_sorted(
    lines: Sequence[str],
    path: str,
    prefix: str,
    anchors: Sequence[tuple[int, str, str, str]],
    band: str | None,
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if not anchors:
        return chunk_fallback_line(lines, path, prefix, band)
    dedup: list[tuple[int, str, str, str]] = []
    seen_ln: set[int] = set()
    for ln, kind, name, sig in sorted(anchors, key=lambda x: x[0]):
        if 1 <= ln <= n and ln not in seen_ln:
            seen_ln.add(ln)
            dedup.append((ln, kind, name, sig))
    if not dedup:
        return chunk_fallback_line(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    used: set[str] = set()
    if dedup[0][0] > 1:
        end0 = dedup[0][0] - 1
        sig0 = next((lines[k - 1].strip() for k in range(1, end0 + 1) if lines[k - 1].strip()), f"{prefix} header")
        out.append(make_ev(lines, path, "block", f"{prefix}:header_L1", 1, end0, sig0, band))
    for idx, (ln, kind, name, sig) in enumerate(dedup):
        nxt = dedup[idx + 1][0] - 1 if idx + 1 < len(dedup) else n
        end = max(ln, nxt)
        cur = ln
        part = 0
        while cur <= end:
            ce = min(end, cur + max_span - 1)
            base_id = f"{prefix}:{name}" if part == 0 else f"{prefix}:{name}_p{part + 1}"
            eid = base_id if base_id not in used else f"{base_id}_L{cur}"
            used.add(eid)
            s_txt = sig if part == 0 else f"{sig} (part {part + 1})"
            out.append(make_ev(lines, path, kind, eid, cur, ce, s_txt, band))
            cur = ce + 1
            part += 1
    return tuple(out)


def anchors_to_events_part(
    lines: Sequence[str],
    path: str,
    prefix: str,
    anchors: Sequence[tuple[int, str, str, str]],
    band: str | None,
    *,
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    if not anchors:
        return chunk_fallback_line(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    seen: dict[str, int] = {}
    if anchors[0][0] > 1:
        hsig = next((lines[k - 1].strip() for k in range(1, anchors[0][0]) if lines[k - 1].strip()), f"{prefix} header")
        out.append(make_ev(lines, path, "block", f"{prefix}:header", 1, anchors[0][0] - 1, hsig, band))
    for idx, (s, kind, name, sig) in enumerate(anchors):
        e = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        if e < s:
            continue
        cur = s
        part = 1
        while cur <= e:
            seg_end = min(e, cur + max_span - 1)
            base_nm = name if part == 1 else f"{name}_p{part}"
            cnt = seen.get(base_nm, 0) + 1
            seen[base_nm] = cnt
            uniq = base_nm if cnt == 1 else f"{base_nm}_{cnt}"
            seg_sig = sig if part == 1 else f"{sig} (part {part})"
            out.append(make_ev(lines, path, kind, f"{prefix}:{uniq}", cur, seg_end, seg_sig, band))
            cur = seg_end + 1
            part += 1
    return tuple(out)


def anchors_to_events_cont(
    lines: Sequence[str],
    path: str,
    prefix: str,
    anchors: Sequence[tuple[int, str, str, str]],
    band: str | None,
    *,
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    if not anchors:
        return chunk_fallback_line(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    seen: dict[str, int] = {}
    if anchors[0][0] > 1:
        hsig = next((lines[k - 1].strip() for k in range(1, anchors[0][0]) if lines[k - 1].strip()), f"{prefix} header")
        out.append(make_ev(lines, path, "block", f"{prefix}:header", 1, anchors[0][0] - 1, hsig, band))
    for idx, (s, kind, name, sig) in enumerate(anchors):
        e = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        if e < s:
            continue
        cur = s
        part = 0
        while cur <= e:
            ce = min(e, cur + max_span - 1)
            base_id = f"{prefix}:{name}" if part == 0 else f"{prefix}:{name}_L{cur}"
            cnt = seen.get(base_id, 0)
            seen[base_id] = cnt + 1
            eid = base_id if cnt == 0 else f"{base_id}_{cnt + 1}"
            psig = sig if part == 0 else f"{sig} (cont L{cur})"
            out.append(make_ev(lines, path, kind, eid, cur, ce, psig, band))
            cur = ce + 1
            part += 1
    return tuple(out)


def attach_prefix_doc_strict(
    lines: Sequence[str], idx: int, floor: int, prefixes: tuple[str, ...]
) -> int:
    st = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            break
        if any(s.startswith(p) for p in prefixes):
            st = k
            k -= 1
            continue
        break
    return st


def attach_prefix_doc_skip_blank(
    lines: Sequence[str], idx: int, floor: int, prefixes: tuple[str, ...]
) -> int:
    cur = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            k -= 1
            continue
        if any(s.startswith(p) for p in prefixes):
            cur = k
            k -= 1
            continue
        break
    return cur


def append_anchor_dedup(
    anchors: list[tuple[int, str, str, str]],
    line_no: int,
    kind: str,
    name: str,
    sig: str,
    *,
    cap: int = 45,
) -> None:
    if anchors and anchors[-1][0] == line_no:
        return
    if len(anchors) >= cap and (line_no - anchors[-1][0]) < 120:
        return
    anchors.append((line_no, kind, name, sig))


def append_anchor_stride(
    anchors: list[tuple[int, str, str, str]],
    line_no: int,
    kind: str,
    name: str,
    sig: str,
    *,
    cap: int = 45,
    stride: int = 120,
) -> None:
    if len(anchors) >= cap and (line_no - anchors[-1][0]) < stride:
        return
    anchors.append((line_no, kind, name, sig))


def fallback_doc_event_chunked(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    events: list[SkeletonEvent] = []
    if n:
        sig = next((ln.strip() for ln in lines if ln.strip()), "")
        if sig:
            emit_chunked(events, lines, path, 0, n - 1, kind, "file_doc", band, sig_from_line(sig), unique)
    return tuple(events)


def fallback_doc_event_single(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    for ln in lines:
        s = ln.strip()
        if s:
            return (mk(lines, path, 0, n - 1, kind, unique("file_doc", 1), band, sig_from_line(s)),)
    return ()


def clean_ident(raw: str, default: str = "item") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw.strip()).strip("_")
    return cleaned[:56] if cleaned else default


def clean_ident_colon(raw: str, default: str = "item") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.:-]+", "_", raw.strip()).strip("_")
    return cleaned[:56] if cleaned else default
