"""Prism Tier-193 zero-dependency skeleton extractors (#947-#951 -> HISTORIC 951 Universal Languages, Prism v24.0):
1. FreeBSD libucl (.ucl) & Illumos IPS pkgmogrify Manifests (.ucl/.mog, #947)
2. BGP/IRR Routing Policy Spec Language (RFC 2622 .rpsl) & DISA STIG Checklists (.rpsl/.ckl, #948)
3. TASVideos Deterministic Emulator Scripts & DOSBox Profiles (.fm2/.bk2/.dtm/.dosbox, #949)
4. VESTA 3D Crystallography & NeXML Phylogenetic Trees (.vesta/.nexml/.3le, #950)
5. NeoMutt, SSSD, PgBouncer & Patroni Unix Service Configs (.neomuttrc/.sssd/.pgbouncer/.patroni/.mycnf, #951)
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
    "FREEBSD_UCL_ILLUMOS_MOG_SUFFIXES",
    "RPSL_STIG_CKL_SUFFIXES",
    "TAS_EMULATOR_DOSBOX_SUFFIXES",
    "VESTA_NEXML_CRYSTAL_SUFFIXES",
    "NEOMUTT_PGBOUNCER_UNIX_SUFFIXES",
    "extract_freebsd_ucl_illumos_mog_skeleton",
    "extract_rpsl_stig_ckl_skeleton",
    "extract_tas_emulator_dosbox_skeleton",
    "extract_vesta_nexml_crystal_skeleton",
    "extract_neomutt_pgbouncer_unix_skeleton",
]

FREEBSD_UCL_ILLUMOS_MOG_SUFFIXES: frozenset[str] = frozenset({
    ".ucl", ".mog",
})

RPSL_STIG_CKL_SUFFIXES: frozenset[str] = frozenset({
    ".rpsl", ".ckl",
})

TAS_EMULATOR_DOSBOX_SUFFIXES: frozenset[str] = frozenset({
    ".fm2", ".bk2", ".dtm", ".dosbox",
})

VESTA_NEXML_CRYSTAL_SUFFIXES: frozenset[str] = frozenset({
    ".vesta", ".nexml", ".3le",
})

NEOMUTT_PGBOUNCER_UNIX_SUFFIXES: frozenset[str] = frozenset({
    ".neomuttrc", ".sssd", ".pgbouncer", ".patroni", ".mycnf",
})


# ---------------------------------------------------------------------------
# 1. FreeBSD libucl (.ucl) & Illumos IPS pkgmogrify Manifests (.mog) (#947)
# ---------------------------------------------------------------------------
_UCL_INC_RX = re.compile(r"^\s*\.(include|try_include|macro)\b(.*)$")
_UCL_BLK_RX = re.compile(r'^\s*([A-Za-z0-9_.:-]+|"[^"]+")\s*(?:(?:[A-Za-z0-9_.:-]+|"[^"]+")\s*)?(?:[:=]\s*)?[\{\[]')
_MOG_ACT_RX = re.compile(r"^\s*(<transform\b|<include\b|set\s+name=|license\b|depend\b|dir\b|file\b|link\b|hardlink\b|driver\b|user\b|group\b)(.*)$")


def extract_freebsd_ucl_illumos_mog_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "ucl"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", "//", "/*")):
            continue
        if ext == ".mog":
            m = _MOG_ACT_RX.match(ln)
            if m:
                kw = m.group(1).strip().lstrip("<").split()[0]
                rest = m.group(2).strip()
                tok = _slug(rest.split()[0]) if rest else kw
                if kw in ("transform", "include", "set", "license") or not anchors or (idx - anchors[-1][0]) >= 8:
                    anchors.append((idx, "imports" if kw == "include" else "config", f"{_slug(kw)}_{tok}", s))
            continue
        m_i = _UCL_INC_RX.match(ln)
        if m_i:
            anchors.append((idx, "imports", f"{m_i.group(1)}_{_slug(m_i.group(2))}", s))
            continue
        ind = len(ln) - len(ln.lstrip())
        if ind <= 2:
            m_b = _UCL_BLK_RX.match(ln)
            if m_b:
                nm = m_b.group(1).strip('"')
                anchors.append((idx, "config", f"sec_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "CONFIG", anchors)


# ---------------------------------------------------------------------------
# 2. BGP/IRR Routing Policy Spec Language (.rpsl) & DISA STIG (.ckl) (#948)
# ---------------------------------------------------------------------------
_RPSL_OBJ_RX = re.compile(
    r"^(aut-num|as-set|route|route6|route-set|filter-set|peering-set|rtr-set|inetnum|inet6num|inet-rtr|mntner|person|role|organisation|domain)\s*:\s*(.+)$",
    re.IGNORECASE,
)
_CKL_TAG_RX = re.compile(r"^\s*<(CHECKLIST|ASSET|STIGS|iSTIG|SI_DATA|VULN|STIG_DATA)\b")


def extract_rpsl_stig_ckl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "rpsl"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", "%", "<!--")):
            continue
        if ext == ".ckl":
            m = _CKL_TAG_RX.match(ln)
            if m:
                tag = m.group(1)
                if tag in ("CHECKLIST", "ASSET", "iSTIG", "VULN"):
                    anchors.append((idx, "class" if tag in ("CHECKLIST", "VULN") else "config", f"{tag.lower()}_L{idx}", s))
            continue
        m_r = _RPSL_OBJ_RX.match(ln)
        if m_r:
            kw, val = m_r.group(1).lower(), m_r.group(2).strip()
            anchors.append((idx, "class", f"{_slug(kw)}_{_slug(val)}", s))
    return _emit_anchored(lines, path, pfx, band or "NET", anchors)


# ---------------------------------------------------------------------------
# 3. TASVideos Deterministic Emulator Scripts & DOSBox Profiles (#949)
# ---------------------------------------------------------------------------
_DOSBOX_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]")
_TAS_HDR_RX = re.compile(r"^\s*(version|emuVersion|rerecordCount|romFilename|romChecksum|guid|subtitle|LogKey|Input|\[Input\])\b")


def extract_tas_emulator_dosbox_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "fm2"
    anchors: list[tuple[int, str, str, str]] = []
    in_frames = False
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if ext == ".dosbox":
            m = _DOSBOX_SEC_RX.match(ln)
            if m:
                anchors.append((idx, "config", f"sec_{_slug(m.group(1))}", s))
            continue
        if s.startswith("|"):
            if not in_frames:
                in_frames = True
                anchors.append((idx, "block", f"frames_L{idx}", s))
            elif anchors and (idx - anchors[-1][0]) >= 240:
                anchors.append((idx, "block", f"frames_L{idx}", s))
            continue
        if not in_frames and _TAS_HDR_RX.match(ln) and (not anchors or (idx - anchors[-1][0]) >= 4):
            tok = _slug(s.split()[0])
            anchors.append((idx, "config", f"hdr_{tok}", s))
    return _emit_anchored(lines, path, pfx, band or "GAME", anchors)


# ---------------------------------------------------------------------------
# 4. VESTA 3D Crystallography & NeXML Phylogenetic Trees (#950)
# ---------------------------------------------------------------------------
_VESTA_SEC_RX = re.compile(
    r"^(#VESTA_FORMAT_VERSION|CRYSTAL|TITLE|GROUP|SYMOP|TRANM|LPARAMETERS|CELLP|STRUC|THERI|SHAPE|BOUND|SBOND|SITET|VECTR|VECTT|SPLAN|SURFS|ATOMT|STYLE|SCENE)\b"
)
_NEXML_TAG_RX = re.compile(r"^\s*<(nex:nexml|nexml|otus|otu|characters|format|matrix|trees|tree|network)\b([^>]*)>")
_ID_ATTR_RX = re.compile(r'\b(?:id|label)="([^"]+)"')


def extract_vesta_nexml_crystal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "vesta"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("<!--"):
            continue
        if ext == ".nexml":
            m = _NEXML_TAG_RX.match(ln)
            if m:
                tag, attrs = m.group(1).split(":")[-1], m.group(2)
                am = _ID_ATTR_RX.search(attrs)
                nm = am.group(1) if am else tag
                if tag in ("nexml", "otus", "characters", "trees", "tree", "network"):
                    anchors.append((idx, "class", f"{tag}_{_slug(nm)}", s))
            continue
        if ext == ".3le":
            if not s.startswith(("1 ", "2 ")) and (not anchors or (idx - anchors[-1][0]) >= 3):
                anchors.append((idx, "type", f"sat_{_slug(s)}", s))
            continue
        m_v = _VESTA_SEC_RX.match(ln)
        if m_v:
            kw = m_v.group(1).lstrip("#")
            anchors.append((idx, "config", f"sec_{_slug(kw)}", s))
    return _emit_anchored(lines, path, pfx, band or "COMPUTE", anchors)


# ---------------------------------------------------------------------------
# 5. NeoMutt, SSSD, PgBouncer & Patroni Unix Service Configs (#951)
# ---------------------------------------------------------------------------
_INI_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]")
_MUTT_CMD_RX = re.compile(
    r"^\s*(source|macro|bind|folder-hook|account-hook|send-hook|message-hook|reply-hook|color|mono|mailboxes|named-mailboxes|set|unset|my_hdr|alternates)\b(.*)$"
)


def extract_neomutt_pgbouncer_unix_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "pgbouncer"
    anchors: list[tuple[int, str, str, str]] = []
    last_kw = ""
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", ";")):
            continue
        m_i = _INI_SEC_RX.match(ln)
        if m_i:
            anchors.append((idx, "config", f"sec_{_slug(m_i.group(1))}", s))
            continue
        if ext == ".neomuttrc":
            m_m = _MUTT_CMD_RX.match(ln)
            if m_m:
                kw, rest = m_m.group(1), m_m.group(2).strip()
                if kw != last_kw or kw in ("source", "folder-hook", "account-hook") or (anchors and idx - anchors[-1][0] >= 10):
                    last_kw = kw
                    tok = _slug(rest.split()[0]) if rest else kw
                    anchors.append((idx, "imports" if kw == "source" else "config", f"{_slug(kw)}_{tok}", s))
    return _emit_anchored(lines, path, pfx, band or "CONFIG", anchors)
