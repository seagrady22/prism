"""Prism Tier-127 polyglot skeleton extractors (617-621 — ACCOMPANYING HISTORIC 12,000 OSS REPOS MILESTONE!: Automotive CAN-DBC & Drone/ROS Specs .dbc/.param/.parm/.waypoints/.px4/.rosinstall/.repos/.mavlink/.blf, Cloud IaC OpenTofu/Terraform-Test/Vault/Consul/Skaffold/Tilt .tofu/.tftest/.vault/.consul/.helmfile/.kustomize/.tiltfile/.skaffold/.werf/.dagger, Computational Linguistics & Speech Universal-Dependencies/Praat/ELAN/BRAT/USFM .conllu/.conll/.conllx/.textgrid/.eaf/.cha/.ann/.usfm/.usx/.osis/.folia/.naf, NMR Structural Biology & Diffraction NEF/BMRB-STAR/XPLOR/GSAS .nef/.bmrb/.tbl/.mr/.xye/.gsa/.dx/.sparky, Formal-Proof Certificates & Package Descriptors Idris-ipkg/OCaml-merlin/DRAT/LRAT/Coq-glob .ipkg/.merlin/.drat/.lrat/.grat/.glob/.coq/.isabelle).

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
    "extract_candbc_drone_ros_repos_skeleton",
    "extract_opentofu_tftest_cloud_iac_skeleton",
    "extract_conllu_textgrid_usfm_ling_skeleton",
    "extract_nmr_nef_bmrb_spectro_skeleton",
    "extract_ipkg_merlin_drat_proof_skeleton",
]

TIER127_SUFFIXES = (
    ".dbc", ".param", ".parm", ".waypoints", ".px4", ".rosinstall", ".repos", ".mavlink", ".blf",
    ".tofu", ".tftest", ".vault", ".consul", ".helmfile", ".kustomize", ".tiltfile", ".skaffold", ".werf", ".dagger",
    ".conllu", ".conll", ".conllx", ".textgrid", ".eaf", ".cha", ".ann", ".usfm", ".usx", ".osis", ".folia", ".naf",
    ".nef", ".bmrb", ".tbl", ".mr", ".xye", ".gsa", ".dx", ".sparky",
    ".ipkg", ".merlin", ".drat", ".lrat", ".grat", ".glob", ".coq", ".isabelle",
)


# 1. Automotive CAN DBC & Drone/ROS Repos (.dbc, .param, .parm, .waypoints, .px4, .rosinstall, .repos, .mavlink, .blf)
_CAN_RE = re.compile(
    r"^(?:BO_\s+\d+\s+([A-Za-z_][A-Za-z0-9_]*)\s*:|(BU_|NS_|BS_|VAL_TABLE_|CM_|BA_DEF_):?\s*([A-Za-z0-9_.-]*)"
    r"|\s{2}([A-Za-z0-9_./-]+):\s*$"
    r"|repositories:\s*$|-\s+git:\s*$|<message\b[^>]*\bname=\"([^\"]+)\")"
)


def extract_candbc_drone_ros_repos_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _CAN_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(1) or m.group(3) or m.group(2) or m.group(4) or m.group(5) or f"L{idx+1}").strip().rstrip(":") or f"L{idx+1}"
            anchors.append((idx + 1, "class", f"can:{nm[:56]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "canros", band=band))


# 2. Cloud IaC: OpenTofu, Terraform Test, Vault, Consul, Helmfile, Skaffold, Tilt
_TOFU_RE = re.compile(
    r"^\s*(?:(resource|data|module|variable|output|locals|provider|terraform|run|mock_provider|assert|path|service|node|storage|listener|def)\s+(?:\"([^\"]+)\"(?:\s+\"([^\"]+)\")?|([A-Za-z_][A-Za-z0-9_-]*))"
    r"|(apiVersion|kind|metadata|build|deploy|profiles|releases|repositories|resources):\s*(\S*))"
)


def extract_opentofu_tftest_cloud_iac_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _TOFU_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            if m.group(1):
                nm = "_".join(p for p in (m.group(2), m.group(3), m.group(4)) if p) or m.group(1)
                kind = "func" if m.group(1) in ("run", "def") else "class"
            else:
                nm = f"{m.group(5)}_{m.group(6)}" if m.group(6) else m.group(5)
                kind = "class"
            anchors.append((idx + 1, kind, f"iac:{nm[:56]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "cloudiac", band=band))


# 3. Computational Linguistics & Speech Annotation (.conllu, .conll, .textgrid, .eaf, .cha, .ann, .usfm, .usx, .osis, .folia)
_LING_RE = re.compile(
    r"^\s*(?:#\s*(sent_id|newdoc\s+id|newpar\s+id)\s*=\s*(\S+)"
    r"|item\s*\[\d+\]:|name\s*=\s*\"([^\"]+)\""
    r"|\\(id|c|s\d?|mt\d?|p)\s+(.+)"
    r"|@(Begin|Participants|ID|End)\b(.*)"
    r"|<(TIER|ANNOTATION_DOCUMENT|book|chapter|div|text|p)\b(?:[^>]*\b(?:TIER_ID|id|osisID|xml:id)=\"([^\"]+)\")?)"
)


def extract_conllu_textgrid_usfm_ling_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _LING_RE.match(ln)
        if m and len(anchors) < 110 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(3) or (f"{m.group(4)}_{m.group(5)[:24]}" if m.group(4) else None) or m.group(6) or m.group(9) or m.group(8) or f"L{idx+1}").strip().replace(" ", "_")[:48]
            anchors.append((idx + 1, "doc", f"ling:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "ling", band=band))


# 4. NMR Structural Biology & Crystallography (.nef, .bmrb, .tbl, .mr, .xye, .gsa, .dx, .sparky)
_NMR_RE = re.compile(
    r"^\s*(?:(data_|save_)([A-Za-z0-9_.-]+)|(loop_|stop_)\b|##(TITLE|JCAMPDX|DATA TYPE|ORIGIN|OWNER|XYDATA|PEAK TABLE)=\s*(.*)|assign\s+\(([^)]+)\))"
)


def extract_nmr_nef_bmrb_spectro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _NMR_RE.match(ln)
        if m and len(anchors) < 110 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(3) or m.group(4) or f"L{idx+1}").strip().replace(" ", "_")[:56]
            anchors.append((idx + 1, "const", f"nmr:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "nmrspec", band=band))


# 5. Formal-Proof Certificates & Package Descriptors (.ipkg, .merlin, .drat, .lrat, .grat, .glob, .coq, .isabelle)
_PRF_RE = re.compile(
    r"^\s*(?:(package|version|authors|depends|modules|sourcedir|main|executable|opts)\s*=?\s*(\S+)"
    r"|(S|B|PKG|FLG|EXT|SUFFIX)\s+(\S+)"
    r"|(F[A-Za-z0-9_.-]+)\s*$"
    r"|(Theorem|Lemma|Definition|Inductive|Fixpoint|Module|Section|theory|lemma|theorem|fun|datatype)\s+([A-Za-z_][A-Za-z0-9_']*))"
)


def extract_ipkg_merlin_drat_proof_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _PRF_RE.match(ln)
        if m and len(anchors) < 110 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(7) or m.group(2) or m.group(4) or m.group(5) or m.group(1) or f"L{idx+1}").strip()[:56]
            kind = "func" if m.group(6) in ("Theorem", "Lemma", "Definition", "Fixpoint", "lemma", "theorem", "fun") else "class"
            anchors.append((idx + 1, kind, f"prf:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "proofpkg", band=band))
