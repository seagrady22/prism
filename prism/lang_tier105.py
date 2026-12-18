"""Prism Tier-105 polyglot skeleton extractors (507-511: Salesforce Visualforce/Aura .page/.component/.cmp/.evt/.intf/.app, Shells/Buildfiles ash/dash/YSH/Earthfile/Buck/Mill .ash/.dash/.oil/.ysh/.earthfile/.buck/.mill, MusicXML/Tab/Strudel/Faust .mxl/.tab/.ptb/.tg/.strudel/.faust, Email MBOX/MIME & Groff Manpages .mbox/.mime/.mdoc/.me/.ms/.2/.7/.8, Game/Mod Assets mcmeta/Twine/Kirikiri/NFO .mcmeta/.tw/.ks/.celtx/.nfo/.ase).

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
    "extract_visualforce_aura_skeleton",
    "extract_shell_earth_mill_skeleton",
    "extract_music_tab_strudel_skeleton",
    "extract_mbox_mdoc_man_skeleton",
    "extract_game_mod_twine_skeleton",
]

TIER105_SUFFIXES = (
    ".page", ".component", ".cmp", ".evt", ".intf", ".app",
    ".ash", ".dash", ".oil", ".ysh", ".earthfile", ".buck", ".mill",
    ".mxl", ".tab", ".ptb", ".tg", ".strudel", ".faust",
    ".mbox", ".mime", ".mdoc", ".me", ".ms", ".2", ".7", ".8",
    ".mcmeta", ".tw", ".ks", ".celtx", ".nfo", ".ase",
)


# 1. Salesforce Visualforce & Aura (.page, .component, .cmp, .evt, .intf, .app)
_SF_TAG_RE = re.compile(r'^\s*<(apex:(?:page|component|form|pageBlock|pageBlockSection|actionFunction|define|composition)|aura:(?:component|application|event|interface|attribute|handler|method|registerEvent))\b([^>]*)')
_SF_NAME_RE = re.compile(r'(?:name|id|controller|title)\s*=\s*"([^"]+)"')


def extract_visualforce_aura_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _SF_TAG_RE.match(ln)
        if m and len(anchors) < 120:
            tag = m.group(1)
            nm_m = _SF_NAME_RE.search(m.group(2))
            nm = nm_m.group(1) if nm_m else f"L{idx+1}"
            kind = "func" if ("method" in tag or "action" in tag or "handler" in tag) else "class"
            anchors.append((idx + 1, kind, f"sf:{tag.split(':')[-1]}:{nm[:24]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "sfui", band=band))


# 2. Shells & Buildfiles (.ash, .dash, .oil, .ysh, .earthfile, .buck, .mill)
_SH_FN_RE = re.compile(r"^\s*(?:(?:proc|func|function)\s+([A-Za-z_][A-Za-z0-9_-]*)|([A-Za-z_][A-Za-z0-9_-]*)\s*\(\)\s*\{)")
_EARTH_TGT_RE = re.compile(r"^([a-zA-Z0-9_.-]+):\s*$")
_BUCK_RULE_RE = re.compile(r"^\s*(load|[a-z][a-z0-9_]+)\s*\(")
_MILL_RE = re.compile(r"^\s*(import|package|object|trait|class|def)\s+([A-Za-z_][A-Za-z0-9_.]*)")


def extract_shell_earth_mill_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".earthfile":
        for idx, ln in enumerate(lines):
            m = _EARTH_TGT_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "func", f"earth:{m.group(1)[:28]}", ln.strip()))
    elif ext == ".buck":
        for idx, ln in enumerate(lines):
            m = _BUCK_RULE_RE.match(ln)
            if m and len(anchors) < 120:
                kw = m.group(1)
                anchors.append((idx + 1, "imports" if kw == "load" else "func", f"buck:{kw}:L{idx+1}", ln.strip()))
    elif ext == ".mill":
        for idx, ln in enumerate(lines):
            m = _MILL_RE.match(ln)
            if m and len(anchors) < 120:
                kw, nm = m.group(1), m.group(2)
                kind = "imports" if kw in ("import", "package") else ("func" if kw == "def" else "class")
                anchors.append((idx + 1, kind, f"mill:{nm[:28]}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _SH_FN_RE.match(ln)
            if m and len(anchors) < 120:
                nm = m.group(1) or m.group(2)
                anchors.append((idx + 1, "func", f"sh:{nm[:28]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "buildsh", band=band))


# 3. MusicXML / Tab / Strudel / Faust (.mxl, .tab, .ptb, .tg, .strudel, .faust)
_FAUST_RE = re.compile(r'^\s*(?:(import|declare)\s*\(?\s*"?([^\s;()")]+)|([A-Za-z_][A-Za-z0-9_]*)\s*(?:\([^)]*\))?\s*=)')
_STRUDEL_RE = re.compile(r"^\s*(?:(const|let|var|function)\s+([A-Za-z_][A-Za-z0-9_]*)|(\$:?)\s*([A-Za-z_][A-Za-z0-9_]*))")
_TAB_SEC_RE = re.compile(r"^\s*\[([A-Za-z0-9 _-]+)\]\s*$")


def extract_music_tab_strudel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".faust":
        for idx, ln in enumerate(lines):
            m = _FAUST_RE.match(ln)
            if m and len(anchors) < 120:
                if m.group(1):
                    anchors.append((idx + 1, "imports" if m.group(1) == "import" else "const", f"faust:{m.group(1)}:{m.group(2)[:20]}", ln.strip()))
                else:
                    anchors.append((idx + 1, "func", f"faust:{m.group(3)[:28]}", ln.strip()))
    elif ext == ".strudel":
        for idx, ln in enumerate(lines):
            m = _STRUDEL_RE.match(ln)
            if m and len(anchors) < 120:
                nm = m.group(2) or m.group(4) or f"L{idx+1}"
                anchors.append((idx + 1, "func", f"strudel:{nm[:28]}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _TAB_SEC_RE.match(ln)
            if m and len(anchors) < 100:
                anchors.append((idx + 1, "doc", f"tab:{m.group(1)[:28]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "music", band=band))


# 4. Email MBOX/MIME & Groff Manpages (.mbox, .mime, .mdoc, .me, .ms, .2, .7, .8)
_MBOX_RE = re.compile(r"^(From\s+\S+|Subject:\s+.+|Content-Type:\s+.+)")
_MDOC_RE = re.compile(r"^\.(Sh|Ss|SH|SS|TH|Dt|Dd|NH|de)\s+(.+)")


def extract_mbox_mdoc_man_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".mbox", ".mime"):
        for idx, ln in enumerate(lines):
            m = _MBOX_RE.match(ln)
            if m and len(anchors) < 120:
                tag = ln.split()[0].rstrip(":")
                anchors.append((idx + 1, "doc", f"mail:{tag}:L{idx+1}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _MDOC_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "doc", f"man:{m.group(1)}:{m.group(2).strip()[:24]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "docman", band=band))


# 5. Game/Mod Assets (.mcmeta, .tw, .ks, .celtx, .nfo, .ase)
_TW_RE = re.compile(r"^::\s*([^\[\{]+)")
_KS_RE = re.compile(r"^\*([A-Za-z0-9_-]+)|^\[macro\s+name\s*=\s*\"?([^\"\s\]]+)")
_ASE_RE = re.compile(r"^\*([A-Z0-9_]+)\s*\{")
_NFO_XML_RE = re.compile(r"^\s*<(movie|tvshow|episodedetails|artist|album|addon|extension)\b")


def extract_game_mod_twine_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".tw":
        for idx, ln in enumerate(lines):
            m = _TW_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "func", f"tw:{m.group(1).strip()[:28]}", ln.strip()))
    elif ext == ".ks":
        for idx, ln in enumerate(lines):
            m = _KS_RE.match(ln)
            if m and len(anchors) < 120:
                nm = m.group(1) or m.group(2)
                anchors.append((idx + 1, "func", f"ks:{nm[:28]}", ln.strip()))
    elif ext == ".ase":
        for idx, ln in enumerate(lines):
            m = _ASE_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "class", f"ase:{m.group(1)[:28]}", ln.strip()))
    elif ext == ".nfo":
        for idx, ln in enumerate(lines):
            m = _NFO_XML_RE.match(ln)
            if m and len(anchors) < 100:
                anchors.append((idx + 1, "class", f"nfo:{m.group(1)}:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "gamemod", band=band))
