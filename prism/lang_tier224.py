"""Prism Tier-224 zero-dependency skeleton extractors (#1102-#1106 -> 1,106 Universal Languages, Prism v27.1):
1. FLTK Fluid GUI & FORM Symbolic CAS Specs (.fl/.form/.sp2, #1102)
2. Linux Traffic Control, Routing & Cloud-Init Specs (.tc/.bgp/.ospf/.cloud-init, #1103)
3. Clangd, Ghidra, IDA Python & WMI Specs (.clangd/.ghidra/.idapython/.wmi, #1104)
4. Resource Menu, Header & Parslet Specs (.mnu/.rh/.plate/.parslet, #1105)
5. Python Packaging & Env Lock/Recipe Specs (.conda/.pip/.poetry/.uv/.hatch/.pdm/.rye/.flit, #1106)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "FLTK_FORM_CAS_SUFFIXES",
    "NET_TC_ROUTING_CLOUDINIT_SUFFIXES",
    "CLANGD_RE_WMI_SUFFIXES",
    "MENU_RES_PARSLET_SUFFIXES",
    "PY_ENV_PKG_SPEC_SUFFIXES",
    "extract_fltk_form_cas_skeleton",
    "extract_net_tc_routing_cloudinit_skeleton",
    "extract_clangd_re_wmi_skeleton",
    "extract_menu_res_parslet_skeleton",
    "extract_py_env_pkg_spec_skeleton",
]

FLTK_FORM_CAS_SUFFIXES: frozenset[str] = frozenset({
    ".fl", ".form", ".sp2",
})

NET_TC_ROUTING_CLOUDINIT_SUFFIXES: frozenset[str] = frozenset({
    ".tc", ".bgp", ".ospf", ".cloud-init",
})

CLANGD_RE_WMI_SUFFIXES: frozenset[str] = frozenset({
    ".clangd", ".ghidra", ".idapython", ".wmi",
})

MENU_RES_PARSLET_SUFFIXES: frozenset[str] = frozenset({
    ".mnu", ".rh", ".plate", ".parslet",
})

PY_ENV_PKG_SPEC_SUFFIXES: frozenset[str] = frozenset({
    ".conda", ".pip", ".poetry", ".uv", ".hatch", ".pdm", ".rye", ".flit",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, prefix: str, band: str | None, chunk: int = 120) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    out: list[SkeletonEvent] = []
    cur = 1
    while cur <= n:
        end = min(n, cur + chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, "block", f"{prefix}:chunk_L{cur}", cur, end, sig, band))
        cur = end + 1
    return tuple(out)


def _anchors_to_events(
    lines: list[str],
    path: str,
    prefix: str,
    anchors: list[tuple[int, str, str, str]],
    band: str | None,
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if not anchors:
        return _chunk_fallback(lines, path, prefix, band)
    dedup: list[tuple[int, str, str, str]] = []
    seen_ln: set[int] = set()
    for ln, kind, name, sig in sorted(anchors, key=lambda x: x[0]):
        if 1 <= ln <= n and ln not in seen_ln:
            seen_ln.add(ln)
            dedup.append((ln, kind, name, sig))
    if not dedup:
        return _chunk_fallback(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    used: set[str] = set()
    if dedup[0][0] > 1:
        end0 = dedup[0][0] - 1
        sig0 = next((lines[k - 1].strip() for k in range(1, end0 + 1) if lines[k - 1].strip()), f"{prefix} header")
        out.append(_make_ev(lines, path, "block", f"{prefix}:header_L1", 1, end0, sig0, band))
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
            out.append(_make_ev(lines, path, kind, eid, cur, ce, s_txt, band))
            cur = ce + 1
            part += 1
    return tuple(out)


_FL_RX = re.compile(r"^\s*(?:(Function|Fl_Window|Fl_Group|widget_class|class)\s+\{?([A-Za-z_][A-Za-z0-9_:()]*)|#procedure\s+([A-Za-z_]\w*)|(?:Local|Global)\s+([A-Za-z_]\w*)\s*=|\.(SUBCKT|MODEL)\s+(\S+))")
_TC_RX = re.compile(r"^\s*(?:(qdisc|class|filter|router|interface|neighbor|area|protocol)\s+(\S+)|([a-z][a-z0-9_-]*):\s*$)")
_RE_RX = re.compile(r"^\s*(?:(CompileFlags|Diagnostics|Index|InlayHints|If)\s*:|(?:def|class)\s+([A-Za-z_]\w*)|([A-Za-z_]\w*)\s*=\s*SELECT\b)")
_MN_RX = re.compile(r"^\s*(?:\*\*\*([A-Za-z0-9_]+)|#define\s+([A-Za-z_]\w*)|rule\s*\(:([A-Za-z_]\w*)\)|([A-Za-z_]\w*)\s*\{)")
_PY_RX = re.compile(r"^\s*(?:\[([^\]]+)\]|([a-z][a-z0-9_-]*):\s*$|([A-Za-z0-9_.-]+)\s*(?:==|>=|<=|~=|!=))")


def extract_fltk_form_cas_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "fl"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _FL_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "class" if m.group(1) != "Function" else "func", f"{m.group(1).lower()}_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "func", f"proc_{_slug(m.group(3))}", ln))
            elif m.group(4):
                anchors.append((i, "const", f"expr_{_slug(m.group(4))}", ln))
            else:
                anchors.append((i, "block", f"{m.group(5).lower()}_{_slug(m.group(6))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_net_tc_routing_cloudinit_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "tc"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 40:
            break
        m = _TC_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"{m.group(1)}_{_slug(m.group(2)[:24])}", ln))
            else:
                anchors.append((i, "block", f"ci_{_slug(m.group(3))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_clangd_re_wmi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "clangd"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _RE_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"cfg_{m.group(1).lower()}_L{i}", ln))
            elif m.group(2):
                anchors.append((i, "func", f"sym_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "const", f"wmi_{_slug(m.group(3))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_menu_res_parslet_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "mnu"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _MN_RX.match(ln)
        if m:
            if len(anchors) >= 45 and (i - anchors[-1][0]) < 120:
                continue
            if m.group(1):
                anchors.append((i, "block", f"sec_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "const", f"id_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "func", f"rule_{_slug(m.group(3))}", ln))
            else:
                anchors.append((i, "block", f"blk_{_slug(m.group(4))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_py_env_pkg_spec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "pip"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 40:
            break
        m = _PY_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"sec_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "block", f"k_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "const", f"dep_{_slug(m.group(3)[:28])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
