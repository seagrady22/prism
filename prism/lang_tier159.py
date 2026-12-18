"""Prism Tier-159 polyglot skeleton extractors (777-781):
- #777: Valve Source/Source 2 KV3 & GZDoom Mod Definitions (.kv/.kv3/.qci/.vdata/.vpost/.vtex/.cvarinfo/.keyconf/.lockdefs/.terrain/.voxeldef/.trnslate)
- #778: OpenJDK JASM/JCOD, Krakatau, Parrot VM & Mindstorms NXC/NQC/NBC (.jasm/.jcod/.krakatau/.pasm/.imc/.nxc/.nqc/.nbc)
- #779: FRR/Quagga Routing, Web Servers & Mail/AV Daemons (.bgpd/.ospfd/.knot/.lighttpd/.httpd/.apache/.varnish/.rspamd/.clamd/.freshclam/.opendkim/.amavis/.sendmail/.spamassassin)
- #780: RPM/Linux Provisioning & Web/Media Manifests (.rpmmacros/.specfile/.copr/.cloud-config/.autoinst/.webmanifest/.appcache/.asx/.wpl/.idx)
- #781: RINEX Geodesy/GNSS, Aviation Weather & RouterOS/Roswell (.obs/.nav/.metar/.taf/.synop/.ros)

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import os
import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    apply_band as _apply_band,
    build_from_anchors as _build_from_anchors,
    clean_ident_colon as _clean_ident,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_compact as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_valve_kv3_gzdoom_mod_skeleton",
    "extract_jvm_jasm_parrot_nxc_skeleton",
    "extract_routing_httpd_mail_infra_skeleton",
    "extract_rpm_provisioning_manifest_skeleton",
    "extract_rinex_geodesy_metar_skeleton",
]

TIER159_SUFFIXES = (
    ".kv", ".kv3", ".qci", ".vdata", ".vpost", ".vtex", ".cvarinfo", ".keyconf", ".lockdefs", ".terrain", ".voxeldef", ".trnslate",
    ".jasm", ".jcod", ".krakatau", ".pasm", ".imc", ".nxc", ".nqc", ".nbc",
    ".bgpd", ".ospfd", ".knot", ".lighttpd", ".httpd", ".apache", ".varnish", ".rspamd", ".clamd", ".freshclam", ".opendkim", ".amavis", ".sendmail", ".spamassassin",
    ".rpmmacros", ".specfile", ".copr", ".cloud-config", ".autoinst", ".webmanifest", ".appcache", ".asx", ".wpl", ".idx",
    ".obs", ".nav", ".metar", ".taf", ".synop", ".ros",
)


# ---------------------------------------------------------------------------
# #777: Valve Source/Source 2 KV3 & GZDoom Mod Definitions
# ---------------------------------------------------------------------------
_KV_HDR_RE = re.compile(r'^\s{0,4}(?:"([^"]+)"|([A-Za-z_][\w.-]*))\s*(?:=\s*(?:\{|\[|resource:)?|\{)?\s*$')
_QCI_CMD_RE = re.compile(r"^\s*\$(sequence|animation|bodygroup|body|model|attachment|hboxset|collisionmodel|surfaceprop|definebone|ikchain|poseparameter|include|macro)\s+(\S+)", re.I)
_GZ_DEF_RE = re.compile(r"^\s*(server|user|nosave|lock|splash|terrain|floor|defaultterrain|addkeysection|addmenukey|alias|weaponsection|setslot|defaultbind|voxel)\s+([A-Za-z0-9_.\"-]+)", re.I)


def extract_valve_kv3_gzdoom_mod_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".qci":
        for idx, line in enumerate(lines, 1):
            m = _QCI_CMD_RE.match(line)
            if m:
                raw_q = m.group(2).strip('"')
                anchors.append((idx, "func", f"qci:{m.group(1).lower()}_{_clean_ident(raw_q)}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "qci"), band)
    if ext in (".kv", ".kv3", ".vdata", ".vpost", ".vtex"):
        for idx, line in enumerate(lines, 1):
            st = line.strip()
            if not st or st.startswith(("//", "/*", "*", "<!--")):
                continue
            if len(line) - len(line.lstrip()) <= 4:
                m = _KV_HDR_RE.match(line)
                if m and (
                    "=" in line
                    or "{" in line
                    or (idx < len(lines) and lines[idx].strip().startswith("{"))
                ):
                    nm = _clean_ident(m.group(1) or m.group(2) or f"L{idx}")
                    anchors.append((idx, "module", f"kv:{nm}", st))
        return _apply_band(_build_from_anchors(lines, path, anchors, "kv"), band)
    for idx, line in enumerate(lines, 1):
        m = _GZ_DEF_RE.match(line)
        if m:
            raw_id = m.group(2).strip('"')
            anchors.append((idx, "func", f"gz:{m.group(1).lower()}_{_clean_ident(raw_id)}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, f"gz_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #778: OpenJDK JASM/JCOD, Krakatau, Parrot VM & Mindstorms NXC/NQC/NBC
# ---------------------------------------------------------------------------
_JASM_RE = re.compile(r"^\s*(?:(?:public|private|protected|static|final|abstract|super|synchronized|native|synthetic)\s+)*(class|interface|module|Method|Field|class\s+[A-Za-z0-9_/$]+)\s+([^\s{;]+)")
_KRAK_RE = re.compile(r"^\s*\.(class|interface|super|method|field|end|version|source|innerclasses|bootstrapmethods)\b(?:\s+(.+))?")
_PARROT_RE = re.compile(r"^\s*\.(sub|macro|namespace|HLL|loadlib|include|pcc_sub)\s+(\S+)|^([A-Za-z_]\w*):")
_NXC_FN_RE = re.compile(r"^\s*(task|sub|inline\s+void|void|int|long|byte|bool|string|float|struct|enum|#define)\s+([A-Za-z_]\w*)")
_NBC_RE = re.compile(r"^\s*(thread|subroutine|dseg|segment|#define)\b(?:\s+([A-Za-z_]\w*))?", re.I)


def extract_jvm_jasm_parrot_nxc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".jasm", ".jcod"):
        for idx, line in enumerate(lines, 1):
            m = _JASM_RE.match(line)
            if m:
                kw = m.group(1).split()[0]
                nm = _clean_ident(m.group(2).strip('"'))
                anchors.append((idx, "class" if kw in ("class", "interface", "module") else "func", f"jasm:{kw}_{nm}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "jasm"), band)
    if ext == ".krakatau":
        for idx, line in enumerate(lines, 1):
            m = _KRAK_RE.match(line)
            if m and m.group(1) != "end":
                kw = m.group(1)
                arg = _clean_ident((m.group(2) or f"L{idx}").split()[-1])
                anchors.append((idx, "class" if kw in ("class", "interface") else "func", f"krak:{kw}_{arg}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "krak"), band)
    if ext in (".pasm", ".imc"):
        for idx, line in enumerate(lines, 1):
            m = _PARROT_RE.match(line)
            if m:
                if m.group(1):
                    anchors.append((idx, "func" if m.group(1) in ("sub", "pcc_sub") else "module", f"pir:{m.group(1)}_{_clean_ident(m.group(2))}", line.strip()))
                else:
                    anchors.append((idx, "func", f"pir:lbl_{_clean_ident(m.group(3))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "pir"), band)
    if ext == ".nbc":
        for idx, line in enumerate(lines, 1):
            m = _NBC_RE.match(line)
            if m:
                anchors.append((idx, "func", f"nbc:{m.group(1).lower()}_{_clean_ident(m.group(2) or f'L{idx}')}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "nbc"), band)
    for idx, line in enumerate(lines, 1):
        m = _NXC_FN_RE.match(line)
        if m and (m.group(1) in ("task", "sub", "struct", "enum", "#define") or "(" in line):
            kw = m.group(1).replace("#", "")
            anchors.append((idx, "func" if kw not in ("struct", "enum", "define") else "const", f"nxc:{kw}_{_clean_ident(m.group(2))}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "nxc"), band)


# ---------------------------------------------------------------------------
# #779: FRR/Quagga Routing, Web Servers & Mail/AV Daemons
# ---------------------------------------------------------------------------
_FRR_RE = re.compile(r"^(router|interface|route-map|ip\s+prefix-list|access-list|vrf|line\s+vty|hostname|bfd|key\s+chain)\s+(\S+)", re.I)
_HTTPD_RE = re.compile(r"^\s*<(VirtualHost|Directory|Location|Files|IfModule|Proxy|Macro)\b([^>]*)|^\s*(?:\$[A-Z]+\[[^\]]+\]|sub\s+[A-Za-z_]\w*|backend\s+[A-Za-z_]\w*|acl\s+[A-Za-z_]\w*|probe\s+[A-Za-z_]\w*)")
_KNOT_RE = re.compile(r"^([a-z][a-z0-9_-]*):\s*$")
_DAEMON_KV_RE = re.compile(r"^\s*([A-Za-z_][\w.-]*)\s*(?:=|\{|\s+\S)")


def extract_routing_httpd_mail_infra_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".bgpd", ".ospfd"):
        for idx, line in enumerate(lines, 1):
            m = _FRR_RE.match(line)
            if m:
                kw = re.sub(r"\s+", "_", m.group(1).lower())
                anchors.append((idx, "module", f"frr:{kw}_{_clean_ident(m.group(2))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "frr"), band)
    if ext in (".httpd", ".apache", ".lighttpd", ".varnish"):
        for idx, line in enumerate(lines, 1):
            m = _HTTPD_RE.match(line)
            if m:
                lbl = f"{m.group(1)}_{_clean_ident(m.group(2) or f'L{idx}')}" if m.group(1) else _clean_ident(line.strip()[:36])
                anchors.append((idx, "module", f"web:{lbl}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "web"), band)
    if ext == ".knot":
        for idx, line in enumerate(lines, 1):
            m = _KNOT_RE.match(line)
            if m:
                anchors.append((idx, "module", f"knot:{_clean_ident(m.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "knot"), band)
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith(("#", ";", "//", "dnl")):
            continue
        if len(line) - len(line.lstrip()) == 0 and ("{" in st or not anchors or idx - anchors[-1][0] >= 12):
            m = _DAEMON_KV_RE.match(line)
            if m:
                anchors.append((idx, "const", f"cfg:{_clean_ident(m.group(1))}_L{idx}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, f"infra_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #780: RPM/Linux Provisioning & Web/Media Manifests
# ---------------------------------------------------------------------------
_RPM_MACRO_RE = re.compile(r"^%([A-Za-z_][\w-]*)\b")
_CLOUD_KEY_RE = re.compile(r"^([a-zA-Z_][\w-]*)\s*:")
_MEDIA_XML_RE = re.compile(r"^\s*<(asx|entry|ref|smil|head|body|seq|media|profile|configure|partitioning|software|networking|users)\b([^>]*)", re.I)
_APPCACHE_RE = re.compile(r"^(CACHE MANIFEST|CACHE:|NETWORK:|FALLBACK:|SETTINGS:)")
_WMAN_KEY_RE = re.compile(r'^\s{0,4}"([A-Za-z_][\w-]*)"\s*:')


def extract_rpm_provisioning_manifest_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".rpmmacros", ".specfile"):
        for idx, line in enumerate(lines, 1):
            m = _RPM_MACRO_RE.match(line)
            if m:
                anchors.append((idx, "module", f"rpm:{_clean_ident(m.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "rpm"), band)
    if ext == ".cloud-config":
        for idx, line in enumerate(lines, 1):
            m = _CLOUD_KEY_RE.match(line)
            if m:
                anchors.append((idx, "module", f"cloud:{_clean_ident(m.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "cloud"), band)
    if ext == ".webmanifest":
        for idx, line in enumerate(lines, 1):
            m = _WMAN_KEY_RE.match(line)
            if m:
                anchors.append((idx, "const", f"pwa:{_clean_ident(m.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "pwa"), band)
    if ext == ".appcache":
        for idx, line in enumerate(lines, 1):
            m = _APPCACHE_RE.match(line.strip())
            if m:
                anchors.append((idx, "module", f"appcache:{_clean_ident(m.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "appcache"), band)
    if ext in (".asx", ".wpl", ".autoinst"):
        for idx, line in enumerate(lines, 1):
            m = _MEDIA_XML_RE.match(line)
            if m:
                anchors.append((idx, "module", f"xml:{m.group(1).lower()}_L{idx}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "manifest"), band)
    return _apply_band(_build_from_anchors(lines, path, anchors, f"prov_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #781: RINEX Geodesy/GNSS, Aviation Weather & RouterOS/Roswell
# ---------------------------------------------------------------------------
_RINEX_HDR_RE = re.compile(r"^.{58,62}(RINEX VERSION|PGM / RUN BY|MARKER NAME|APPROX POSITION|SYS / # / OBS TYPES|TIME OF FIRST OBS|END OF HEADER)")
_RINEX_EPOCH_RE = re.compile(r"^>\s*(\d{4}\s+\d{2}\s+\d{2}\s+\d{2}\s+\d{2})")
_ROS_LISP_RE = re.compile(r"^\s*\((defun|defmacro|defpackage|defvar|defparameter|defstruct|defclass|in-package)\s+([^\s()]+)", re.I)
_ROS_MT_RE = re.compile(r"^(/[a-z][a-z0-9/\s-]*)|^:(global|local|function)\s+([A-Za-z_]\w*)")


def extract_rinex_geodesy_metar_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".obs", ".nav"):
        for idx, line in enumerate(lines, 1):
            mh = _RINEX_HDR_RE.match(line)
            if mh:
                anchors.append((idx, "const", f"rinex:{_clean_ident(mh.group(1))}", line.strip()))
                continue
            me = _RINEX_EPOCH_RE.match(line)
            if me and (not anchors or idx - anchors[-1][0] >= 40):
                anchors.append((idx, "module", f"rinex:epoch_{_clean_ident(me.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "rinex"), band)
    if ext == ".ros":
        for idx, line in enumerate(lines, 1):
            ml = _ROS_LISP_RE.match(line)
            if ml:
                anchors.append((idx, "func" if ml.group(1).lower() in ("defun", "defmacro") else "module", f"ros:{ml.group(1).lower()}_{_clean_ident(ml.group(2))}", line.strip()))
                continue
            mm = _ROS_MT_RE.match(line)
            if mm:
                lbl = _clean_ident(mm.group(1) or f"{mm.group(2)}_{mm.group(3)}")
                anchors.append((idx, "module", f"routeros:{lbl}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "ros"), band)
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if st and (not anchors or idx - anchors[-1][0] >= 30):
            anchors.append((idx, "const", f"wx:{ext[1:]}_L{idx}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, f"wx_{ext[1:]}"), band)
