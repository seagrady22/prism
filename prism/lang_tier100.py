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


def extract_json5_jsonld_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _JSONK_RE.match(ln)
        if m and len(anchors) < 100:
            key = m.group(1) or m.group(2) or m.group(3)
            kind = "imports" if key in ("@context", "$schema", "extends", "imports", "dependencies") else "const"
            anchors.append((idx + 1, kind, f"json:{key[:30]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "jsonx", band=band))
