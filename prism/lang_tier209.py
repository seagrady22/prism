"""Prism Tier-209 zero-dependency skeleton extractors (#1027-#1031 -> 1,031 Universal Languages, Prism v25.6):
1. JShell & Groovy/Spock/Geb/Grails Build & Test Scripts (.jsh/.gant/.spock/.geb/.grails, #1027)
2. Smalltalk Pharo / Squeak Chunk Interchange Files (.pharo/.squeak, #1028)
3. CNC & 3D-Printer Firmware Config Dialects (.grbl/.marlin/.klipper, #1029)
4. Java Server Templates: Thymeleaf / Kid / Rocker (.thymeleaf/.kid/.rocker, #1030)
5. OpenCL C++ & SYCL DPC++ Accelerator Kernels (.clc/.dpcpp, #1031)
"""
from __future__ import annotations

import os
import re

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_sorted as _anchors_to_events,
    chunk_fallback_line as _chunk_fallback,
    make_ev as _make_ev,
    mk as _mk,
    slug as _slug,
)

__all__ = [
    "JSHELL_GROOVY_DSL_SUFFIXES",
    "PHARO_SQUEAK_SUFFIXES",
    "CNC_FIRMWARE_CFG_SUFFIXES",
    "JAVA_TPL_THYMELEAF_SUFFIXES",
    "OPENCL_DPCPP_KERNEL_SUFFIXES",
    "extract_jshell_groovy_dsl_skeleton",
    "extract_pharo_squeak_skeleton",
    "extract_cnc_firmware_cfg_skeleton",
    "extract_java_tpl_thymeleaf_skeleton",
    "extract_opencl_dpcpp_kernel_skeleton",
]

JSHELL_GROOVY_DSL_SUFFIXES: frozenset[str] = frozenset({
    ".jsh", ".gant", ".spock", ".geb", ".grails",
})

PHARO_SQUEAK_SUFFIXES: frozenset[str] = frozenset({
    ".pharo", ".squeak",
})

CNC_FIRMWARE_CFG_SUFFIXES: frozenset[str] = frozenset({
    ".grbl", ".marlin", ".klipper",
})

JAVA_TPL_THYMELEAF_SUFFIXES: frozenset[str] = frozenset({
    ".thymeleaf", ".kid", ".rocker",
})

OPENCL_DPCPP_KERNEL_SUFFIXES: frozenset[str] = frozenset({
    ".clc", ".dpcpp",
})


_JSH_RX = re.compile(
    r"^\s*(?:(import)\s+([A-Za-z0-9_.*]+)|"
    r"(?:public|private|static|abstract|\s)*(class|interface|trait|enum)\s+([A-Za-z_]\w*)|"
    r"(def|target|void|int|String|boolean)\s+([A-Za-z_]\w*|\'[^\']+\'|\"[^\"]+\")\s*\()"
)
_PHARO_RX = re.compile(
    r"^\s*(?:([A-Za-z_]\w*)\s+subclass:\s*#([A-Za-z_]\w*)|"
    r"!([A-Za-z_]\w*(?:\s+class)?)\s+methodsFor:\s*'([^']+)'!|"
    r"([A-Za-z_]\w*(?::\s*[A-Za-z_]\w*)?)\s*$)"
)
_CNC_RX = re.compile(
    r"^\s*(?:\[([^\]]+)\]|#define\s+([A-Za-z_]\w*)|(\$[0-9]+)\s*=|(G[0-9]+|M[0-9]+)\b)"
)
_TPL_RX = re.compile(
    r"^\s*(?:@(args|import|option)\s*\(([^)]*)\)|<([a-zA-Z0-9:_-]+)\b[^>]*(?:th:fragment|py:def)\s*=\s*['\"]([^'\"]+)['\"]|<(html|head|body|section|main|div|form|table)\b)"
)
_CLC_RX = re.compile(
    r"^\s*(?:(?:#include\s+([<\"][^>\"]+[>\"]))|"
    r"(?:(?:__kernel|kernel|static|inline|template\s*<[^>]*>)\s+)*(?:struct|class|namespace)\s+([A-Za-z_]\w*)|"
    r"(?:(?:__kernel|kernel|static|inline|__device__|SYCL_EXTERNAL)\s+)+[A-Za-z_][\w:<>*&\s]*\b([A-Za-z_]\w*)\s*\()"
)


def extract_jshell_groovy_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "jsh"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _JSH_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "imports", f"imp_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "class", f"{m.group(3)}_{_slug(m.group(4))}", ln))
            else:
                anchors.append((i, "func", f"fn_{_slug(m.group(6))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_pharo_squeak_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "pharo"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith('"'):
            continue
        m = _PHARO_RX.match(ln)
        if m:
            if m.group(2):
                anchors.append((i, "class", f"cls_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "block", f"cat_{_slug(m.group(3))}_{_slug(m.group(4))}", ln))
            elif m.group(5) and ":" in m.group(5):
                anchors.append((i, "func", f"msg_{_slug(m.group(5))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_cnc_firmware_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "klipper"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _CNC_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"sec_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "const", f"def_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "const", f"reg_{_slug(m.group(3))}", ln))
            else:
                anchors.append((i, "func", f"cmd_{_slug(m.group(4))}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_java_tpl_thymeleaf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "thymeleaf"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _TPL_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "imports" if m.group(1) == "import" else "block", f"{m.group(1)}_L{i}", ln))
            elif m.group(4):
                anchors.append((i, "func", f"frag_{_slug(m.group(4))}", ln))
            else:
                anchors.append((i, "block", f"tag_{_slug(m.group(5))}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_opencl_dpcpp_kernel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "clc"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _CLC_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "imports", f"inc_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "class", f"type_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "func", f"kern_{_slug(m.group(3))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
