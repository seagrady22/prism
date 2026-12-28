"""Prism Tier-100 polyglot skeleton extractors (482-486 — 100TH LANGUAGE TIER!: Unity/Godot Scene .unity/.prefab/.godot/.uss, Vulkan RayTrace/Tess Shaders .rgen/.rmiss/.rchit/.rahit/.tesc/.tese/.geom, pkg-config/StringsDict/Appx .pc/.stringsdict/.appxmanifest/.dlg, GHC hs-boot/LLVM MIR .hs-boot/.mir/.chisel/.spinal, JSON5/JSONC/HJSON/JSON-LD .json5/.jsonc/.hjson/.jsonld).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_filled as _anchors_to_events,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_filled as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_unity_godot_uss_skeleton",
    "extract_vk_rt_shader_skeleton",
    "extract_pkgconfig_manifest_skeleton",
    "extract_hsboot_mir_skeleton",
    "extract_json5_jsonld_skeleton",
]


# 1. Unity/Godot Scene & USS (.unity, .prefab, .godot, .uss)
_UNITY_OBJ_RE = re.compile(r"^---\s+!u!(\d+)\s+&(\d+)")
_GODOT_SEC_RE = re.compile(r"^\[([a-zA-Z0-9_/-]+)(?:\s+[^\]]*)?\]")
_USS_SEL_RE = re.compile(r"^([.#:]?[A-Za-z_][A-Za-z0-9_:#.,\s>-]*)\s*\{")


def extract_unity_godot_uss_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".unity", ".prefab"):
        for idx, ln in enumerate(lines):
            m = _UNITY_OBJ_RE.match(ln)
            if m and len(anchors) < 120:
                nxt = lines[idx + 1].strip().rstrip(":") if idx + 1 < len(lines) else f"u{m.group(1)}"
                anchors.append((idx + 1, "class", f"unity:{nxt[:28]}", f"{ln.strip()} {nxt}"))
    elif ext == ".godot":
        for idx, ln in enumerate(lines):
            m = _GODOT_SEC_RE.match(ln)
            if m:
                anchors.append((idx + 1, "class", f"godot:{m.group(1)}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _USS_SEL_RE.match(ln)
            if m and len(anchors) < 100:
                anchors.append((idx + 1, "class", f"uss:{m.group(1).strip()[:28]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "scene", band=band))


# 2. Vulkan Ray-Tracing & Tessellation Shaders (.rgen, .rmiss, .rchit, .rahit, .tesc, .tese, .geom)
_VK_PP_RE = re.compile(r"^#(version|extension|include|define)\b")
_VK_STRUCT_RE = re.compile(r"^(?:layout\s*\([^)]*\)\s*)*(?:readonly\s+|writeonly\s+|coherent\s+|uniform\s+|buffer\s+|in\s+|out\s+)?(struct|buffer|uniform)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{")
_VK_FN_RE = re.compile(r"^(?:[A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*(?:\{|$)")


def extract_vk_rt_shader_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if _VK_PP_RE.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((idx + 1, "imports", "vk:directives", ln.strip()))
            continue
        m = _VK_STRUCT_RE.match(ln)
        if m:
            anchors.append((idx + 1, "class", f"vk:{m.group(2)}", ln.strip()))
            continue
        m = _VK_FN_RE.match(ln)
        if m and not ln.startswith(("if", "for", "while", "switch", "return", "else", "layout")):
            anchors.append((idx + 1, "func", f"vk:{m.group(1)}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "vkshader", band=band))


# 3. pkg-config / StringsDict / AppxManifest / DLG (.pc, .stringsdict, .appxmanifest, .dlg)
_PC_KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_.-]*)\s*[:=]")
_XML_SEC_RE = re.compile(r"<\s*(Package|Identity|Properties|Applications|Application|Capabilities|Extensions|Dependencies|dict|key)\b([^>]*)>")


def extract_pkgconfig_manifest_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".pc":
        for idx, ln in enumerate(lines):
            m = _PC_KEY_RE.match(ln)
            if m:
                k = m.group(1)
                kind = "imports" if k.lower().startswith("requires") else "const"
                anchors.append((idx + 1, kind, f"pc:{k}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _XML_SEC_RE.search(ln)
            if m and len(anchors) < 100:
                anchors.append((idx + 1, "class", f"pkg:{m.group(1)}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "pkgmeta", band=band))


# 4. GHC hs-boot / LLVM MIR / Chisel / Spinal (.hs-boot, .mir, .chisel, .spinal)
_HSB_RE = re.compile(r"^(module|import|data|newtype|type|class|instance)\s+([A-Za-z_][A-Za-z0-9_.]*)")
_MIR_RE = re.compile(r"^(---|name:|body:|bb\.\d+|define\s+)")


def extract_hsboot_mir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".mir":
        for idx, ln in enumerate(lines):
            s = ln.strip()
            if _MIR_RE.match(s) and len(anchors) < 120:
                tok = s.split()[0].rstrip(":")
                kind = "func" if tok in ("name", "define") else "class"
                anchors.append((idx + 1, kind, f"mir:{tok}:L{idx+1}", s))
    else:
        for idx, ln in enumerate(lines):
            m = _HSB_RE.match(ln)
            if m:
                kw, nm = m.group(1), m.group(2)
                kind = "imports" if kw == "import" else "class"
                anchors.append((idx + 1, kind, f"hsb:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "ir", band=band))


# 5. JSON5 / JSONC / HJSON / JSON-LD (.json5, .jsonc, .hjson, .jsonld)
_JSONK_RE = re.compile(r'^\s{1,4}(?:"(@?[A-Za-z0-9_$.:-]+)"|\'(@?[A-Za-z0-9_$.:-]+)\'|([A-Za-z_][A-Za-z0-9_$-]*))\s*:')
_JSONLD_DEEP_KEY_RE = re.compile(
    r'^[ \t]{5,10}(?:"(@context|@graph|@id|@type|record|records|items|features)"'
    r'|\'(@context|@graph|@id|@type|record|records|items|features)\''
    r'|(record|records|items|features))\s*:'
)
_JSONX_PUNCT_ONLY_RE = re.compile(r"^[ \t{}\[\],:;]+$")
_JSONX_ANCHOR_CAP = 100


def _stride_sample_indices(items: List[int], limit: int) -> List[int]:
    if len(items) <= limit:
        return list(items)
    if limit <= 0:
        return []
    if limit == 1:
        return [items[0]]
    n = len(items)
    out: List[int] = []
    seen_idx: set[int] = set()
    for i in range(limit):
        idx = round(i * (n - 1) / (limit - 1))
        if idx not in seen_idx:
            seen_idx.add(idx)
            out.append(items[idx])
    return out


def _jsonx_reserve_id(base: str, used_ids: set[str]) -> str:
    if base not in used_ids:
        used_ids.add(base)
        return base
    n = 2
    while f"{base}#{n}" in used_ids:
        n += 1
    cand = f"{base}#{n}"
    used_ids.add(cand)
    return cand


def _strip_jsonx_line_comments(
    line: str,
    in_block: bool,
    in_str: str | None = None,
) -> Tuple[str, bool, str | None]:
    """Strip JSON5/JSONC ``//`` and ``/* ... */`` comments while preserving indent & multiline strings."""
    out: List[str] = []
    pos = 0
    n = len(line)
    while pos < n:
        ch = line[pos]
        if in_block:
            end = line.find("*/", pos)
            if end == -1:
                return "".join(out), True, None
            pos = end + 2
            in_block = False
            continue
        if in_str is not None:
            out.append(ch)
            if ch == "\\":
                if pos + 1 < n:
                    out.append(line[pos + 1])
                    pos += 2
                    continue
                return "".join(out), in_block, in_str
            if ch == in_str:
                in_str = None
            pos += 1
            continue
        if ch in ('"', "'"):
            in_str = ch
            out.append(ch)
            pos += 1
            continue
        if ch == "/" and pos + 1 < n:
            nxt = line[pos + 1]
            if nxt == "/":
                break
            if nxt == "*":
                pos += 2
                in_block = True
                continue
        out.append(ch)
        pos += 1
    return "".join(out), in_block, None


def _is_jsonx_substantive_line(st: str) -> bool:
    return bool(
        st
        and not _JSONX_PUNCT_ONLY_RE.match(st)
        and (any(ch.isalnum() for ch in st) or '"' in st or "'" in st)
    )


def _has_jsonx_content_line(lines: List[str], s: int, e: int) -> bool:
    for ln_no in range(s, e + 1):
        if _is_jsonx_substantive_line(lines[ln_no - 1].strip()):
            return True
    return False


def _pick_jsonx_sig(lines: List[str], cs: int, ce: int, base: str, part: int, first_sig: str = "") -> str:
    if part == 1 and first_sig:
        st = first_sig.strip()
        if _is_jsonx_substantive_line(st):
            return st
    for ln_no in range(cs, ce + 1):
        st = lines[ln_no - 1].strip()
        if _is_jsonx_substantive_line(st):
            return st
    return f"{base} (part {part})"


def _emit_jsonx_chunks(
    lines: List[str],
    path: str,
    s: int,
    e: int,
    kind: str,
    base: str,
    used_ids: set[str],
    *,
    first_sig: str = "",
    max_chunk: int = 120,
    trim_blanks: bool = True,
    band: str | None = None,
) -> List[SkeletonEvent]:
    out: List[SkeletonEvent] = []
    cur = s
    part = 1
    while cur <= e:
        end = min(e, cur + max_chunk - 1)
        cs, ce = cur, end
        if trim_blanks:
            while cs <= ce and not lines[cs - 1].strip():
                cs += 1
            while ce >= cs and not lines[ce - 1].strip():
                ce -= 1
        elif not any(lines[k - 1].strip() for k in range(cs, ce + 1)):
            cur = end + 1
            continue
        if cs <= ce:
            sig = _pick_jsonx_sig(lines, cs, ce, base, part, first_sig=first_sig)
            eid = _jsonx_reserve_id(f"{base}:L{cs}", used_ids)
            out.append(_make_ev(lines, path, kind, eid, cs, ce, sig, band=band))
            part += 1
        cur = end + 1
    return out


def extract_json5_jsonld_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    n = len(lines)
    if n == 0:
        return ()
    # Pass 1: collect matching line indices only (tiny memory on huge files), skipping JSON5/JSONC comments
    match_indices: List[int] = []
    entry_state: dict[int, Tuple[bool, str | None]] = {}
    in_block = False
    in_str: str | None = None
    for idx, ln in enumerate(lines):
        st_blk, st_str = in_block, in_str
        if st_blk or st_str is not None or "/" in ln or "\\" in ln:
            eff, in_block, in_str = _strip_jsonx_line_comments(ln, st_blk, st_str)
        else:
            eff = ln
        if eff and st_str is None and (_JSONK_RE.match(eff) or _JSONLD_DEEP_KEY_RE.match(eff)):
            match_indices.append(idx)
            if st_blk:
                entry_state[idx] = (st_blk, st_str)
    chosen_indices = _stride_sample_indices(match_indices, _JSONX_ANCHOR_CAP)
    # Pass 2: materialize anchor tuples only for the <= 100 sampled indices
    anchors: List[Tuple[int, str, str, str]] = []
    for idx in chosen_indices:
        ln = lines[idx]
        st_blk, st_str = entry_state.get(idx, (False, None))
        eff, _, _ = _strip_jsonx_line_comments(ln, st_blk, st_str) if (st_blk or st_str is not None or "/" in ln) else (ln, False, None)
        m = _JSONK_RE.match(eff) or _JSONLD_DEEP_KEY_RE.match(eff)
        if m:
            key = m.group(1) or m.group(2) or m.group(3)
            kind = "imports" if key in ("@context", "$schema", "extends", "imports", "dependencies") else "const"
            anchors.append((idx + 1, kind, f"json:{key[:30]}", eff.strip() or ln.strip()))
    used_ids: set[str] = set()
    if not anchors:
        events = _emit_jsonx_chunks(lines, path, 1, n, "doc", "jsonx", used_ids, band=band)
        return tuple(_finalize_disjoint(path, lines, events, "jsonx", band=band))
    events: List[SkeletonEvent] = []
    if anchors[0][0] > 1 and _has_jsonx_content_line(lines, 1, anchors[0][0] - 1):
        events.extend(
            _emit_jsonx_chunks(
                lines,
                path,
                1,
                anchors[0][0] - 1,
                "doc",
                "jsonx",
                used_ids,
                trim_blanks=False,
                band=band,
            )
        )
    for k, (s, kind, base, sig) in enumerate(anchors):
        e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        if e - s + 1 > 140:
            events.extend(_emit_jsonx_chunks(lines, path, s, e, kind, base, used_ids, first_sig=sig, band=band))
        else:
            clean_sig = _pick_jsonx_sig(lines, s, e, base, 1, first_sig=sig)
            eid = _jsonx_reserve_id(base, used_ids)
            events.append(_make_ev(lines, path, kind, eid, s, e, clean_sig, band=band))
    return tuple(_finalize_disjoint(path, lines, events, "jsonx", band=band))
