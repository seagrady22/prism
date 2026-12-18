"""Prism HISTORIC Tier-203 zero-dependency skeleton extractors (#997-#1001 -> 1,001 UNIVERSAL LANGUAGES!! Prism v25.0):
1. Cryptographic Checksum Manifests (.sha256/.sha512/.sha1/.md5/.b2sum, #997)
2. Shotcut/OpenShot MLT Video Projects (.shotcut/.openshot/.zpj, #998)
3. CloudFormation/CDK/Pulumi/Drizzle Infra Specs (.cfn/.cdk/.pulumi/.drizzle, #999)
4. CNC Machining EIA/MPT/NCC Toolpaths (.eia/.mpt/.ncc, #1000)
5. Explicit-Extension Compute/Kernel Sources (.opencl/.cuda/.ebpf/.wolfram/.purescript, #1001)
"""
from __future__ import annotations

import os
import re

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    chunk_fallback_part as _chunk_fallback,
    emit_anchored as _emit_anchored,
    make_ev as _make_ev,
    mk as _mk,
    slug as _slug,
)

__all__ = [
    "CHECKSUM_MANIFEST_SUFFIXES",
    "SHOTCUT_MLT_PROJECT_SUFFIXES",
    "CLOUD_INFRA_CFN_DRIZZLE_SUFFIXES",
    "CNC_EIA_MPT_NCC_SUFFIXES",
    "EXPLICIT_KERNEL_COMPUTE_SUFFIXES",
    "extract_checksum_manifest_skeleton",
    "extract_shotcut_mlt_project_skeleton",
    "extract_cloud_infra_cfn_drizzle_skeleton",
    "extract_cnc_eia_mpt_ncc_skeleton",
    "extract_explicit_kernel_compute_skeleton",
]

CHECKSUM_MANIFEST_SUFFIXES: frozenset[str] = frozenset({
    ".sha256", ".sha512", ".sha1", ".md5", ".b2sum",
})

SHOTCUT_MLT_PROJECT_SUFFIXES: frozenset[str] = frozenset({
    ".shotcut", ".openshot", ".zpj",
})

CLOUD_INFRA_CFN_DRIZZLE_SUFFIXES: frozenset[str] = frozenset({
    ".cfn", ".cdk", ".pulumi", ".drizzle",
})

CNC_EIA_MPT_NCC_SUFFIXES: frozenset[str] = frozenset({
    ".eia", ".mpt", ".ncc",
})

EXPLICIT_KERNEL_COMPUTE_SUFFIXES: frozenset[str] = frozenset({
    ".opencl", ".cuda", ".ebpf", ".wolfram", ".purescript",
})


# ---------------------------------------------------------------------------
# 1. Cryptographic Checksum Manifests (.sha256/.sha512/.sha1/.md5/.b2sum, #997)
# ---------------------------------------------------------------------------
_HASH_LINE_RX = re.compile(r"^(?:[0-9a-fA-F]{32,128}\s+\*?(.+)|(?:SHA256|SHA512|SHA1|MD5|BLAKE2b)\s*\(([^)]+)\)\s*=)")


def extract_checksum_manifest_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "sha256"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        m = _HASH_LINE_RX.match(s)
        if m and (not anchors or (idx - anchors[-1][0]) >= 20):
            target = (m.group(1) or m.group(2) or str(idx)).strip()
            anchors.append((idx, "data", f"sum_{_slug(os.path.basename(target))}", s))
    return _emit_anchored(lines, path, pfx, band or "SECURITY", anchors)


# ---------------------------------------------------------------------------
# 2. Shotcut / OpenShot MLT Video Projects (.shotcut/.openshot/.zpj, #998)
# ---------------------------------------------------------------------------
_MLT_TAG_RX = re.compile(r"^\s*<(mlt|profile|producer|chain|playlist|tractor|multitrack|transition|filter)\b([^>]*)>")
_MLT_ID_RX = re.compile(r'\bid="([^"]+)"')


def extract_shotcut_mlt_project_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "shotcut"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("<!--"):
            continue
        m = _MLT_TAG_RX.match(ln)
        if m:
            tag, attrs = m.group(1), m.group(2)
            im = _MLT_ID_RX.search(attrs)
            nm = im.group(1) if im else f"L{idx}"
            if tag in ("mlt", "profile", "producer", "chain", "playlist", "tractor"):
                anchors.append((idx, "class" if tag in ("mlt", "tractor", "playlist") else "block", f"{tag}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "MEDIA", anchors)


# ---------------------------------------------------------------------------
# 3. CloudFormation / CDK / Pulumi / Drizzle Infra Specs (#999)
# ---------------------------------------------------------------------------
_CFN_SEC_RX = re.compile(r"^(AWSTemplateFormatVersion|Description|Parameters|Mappings|Conditions|Transform|Resources|Outputs)\s*:")
_CFN_RES_RX = re.compile(r"^  ([A-Z][A-Za-z0-9]+)\s*:")
_INFRA_TS_RX = re.compile(r"^\s*(?:export\s+)?(const|class|function|interface|type)\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_cloud_infra_cfn_drizzle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "cfn"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", "//")):
            continue
        m_s = _CFN_SEC_RX.match(ln)
        if m_s:
            anchors.append((idx, "class", f"sec_{m_s.group(1).lower()}", s))
            continue
        m_r = _CFN_RES_RX.match(ln)
        if m_r:
            anchors.append((idx, "config", f"res_{_slug(m_r.group(1))}", s))
            continue
        m_t = _INFRA_TS_RX.match(ln)
        if m_t:
            kw, nm = m_t.group(1), m_t.group(2)
            anchors.append((idx, "class" if kw in ("class", "interface") else "function", f"{kw}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "INFRA", anchors)


# ---------------------------------------------------------------------------
# 4. CNC Machining EIA/MPT/NCC Toolpaths (.eia/.mpt/.ncc, #1000)
# ---------------------------------------------------------------------------
_CNC_PROG_RX = re.compile(r"^\s*(O\d{2,}|N\d+\s+(?:T\d+|M0?6|G5[4-9]|G0?0)\b|T\d+\s+M0?6|\([^)]{3,40}\))", re.IGNORECASE)


def extract_cnc_eia_mpt_ncc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "eia"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s == "%":
            continue
        m = _CNC_PROG_RX.match(ln)
        if m and (s.upper().startswith("O") or "M6" in s.upper() or "M06" in s.upper() or not anchors or (idx - anchors[-1][0]) >= 25):
            anchors.append((idx, "class" if s.upper().startswith("O") else "block", f"op_{_slug(m.group(1))}_L{idx}", s))
    return _emit_anchored(lines, path, pfx, band or "HARDWARE", anchors)


# ---------------------------------------------------------------------------
# 5. Explicit-Extension Compute/Kernel Sources (.opencl/.cuda/.ebpf/.wolfram/.purescript, #1001)
# ---------------------------------------------------------------------------
_KERN_DECL_RX = re.compile(
    r"^\s*(?:(?:__kernel|kernel|__global__|__device__|__host__|SEC\s*\([^)]*\)|static|inline|extern|module|data|newtype|class|instance|foreign\s+import)\s+)*"
    r"(?:(void|int|float|double|unsigned|struct|enum|module|data|newtype|class|instance)\s+)?([A-Za-z_][A-Za-z0-9_.:]*)\s*(?:\(|=|where\b|\{|:=)"
)


def extract_explicit_kernel_compute_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "opencl"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", "--", "(*", "#")):
            continue
        if ln[0].isspace():
            continue
        m = _KERN_DECL_RX.match(ln)
        if m:
            kw, nm = (m.group(1) or ""), m.group(2)
            if nm not in ("if", "for", "while", "switch", "return"):
                kind = "class" if kw in ("struct", "enum", "module", "data", "newtype", "class", "instance") else "function"
                anchors.append((idx, kind, f"{_slug(kw or 'fn')}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "COMPUTE", anchors)
