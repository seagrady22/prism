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

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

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


def _make_ev(lines: List[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None = None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    eff_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, eff_band, sig_clean)


def _dedup_id(base: str, seen: dict[str, int]) -> str:
    n = seen.get(base, 0) + 1
    seen[base] = n
    return base if n == 1 else f"{base}#{n}"


def _emit_chunks(lines: List[str], path: str, s: int, e: int, kind: str, prefix: str, seen: dict[str, int], max_chunk: int = 120, band: str | None = None) -> List[SkeletonEvent]:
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
            out.append(_make_ev(lines, path, kind, _dedup_id(f"{prefix}:L{cs}", seen), cs, ce, lines[cs - 1].strip(), band=band))
        cur = end + 1
    return out


def _finalize_disjoint(path: str, lines: List[str], events: List[SkeletonEvent], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    if not n:
        return []
    seen: dict[str, int] = {}
    if not events:
        return _emit_chunks(lines, path, 1, n, "module", fallback, seen, band=band)
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    out: List[SkeletonEvent] = []
    prev_end = 0
    for ev in events:
        s = max(ev.start_line, prev_end + 1)
        e = min(ev.end_line, n)
        if s > e:
            continue
        if s > prev_end + 1:
            out.extend(_emit_chunks(lines, path, prev_end + 1, s - 1, "const", f"{fallback}_gap", seen))
        if s != ev.start_line or e != ev.end_line:
            ev = _make_ev(lines, path, ev.kind, ev.event_id, s, e, ev.signature)
        out.append(ev)
        prev_end = e
    if prev_end < n:
        out.extend(_emit_chunks(lines, path, prev_end + 1, n, "const", f"{fallback}_tail", seen))
    return out


def _clean_ident(raw: str, default: str = "item") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.:-]+", "_", raw.strip()).strip("_")
    return cleaned[:56] if cleaned else default


def _build_from_anchors(
    lines: List[str],
    path: str,
    anchors: List[Tuple[int, str, str, str]],
    fallback: str,
    max_chunk: int = 120,
    band: str | None = None,
) -> List[SkeletonEvent]:
    n = len(lines)
    if not anchors:
        return _finalize_disjoint(path, lines, [], fallback, band=band)
    seen: dict[str, int] = {}
    events: List[SkeletonEvent] = []
    for idx, (ln, kind, label, sig) in enumerate(anchors):
        end = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        while end > ln and not lines[end - 1].strip():
            end -= 1
        if end - ln + 1 <= max_chunk:
            events.append(_make_ev(lines, path, kind, _dedup_id(label, seen), ln, end, sig, band=band))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(label, seen), ln, ln + max_chunk - 1, sig, band=band))
            events.extend(_emit_chunks(lines, path, ln + max_chunk, end, "const", f"{label}_cont", seen, max_chunk, band=band))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


def _apply_band(events: List[SkeletonEvent], band: str | None) -> tuple[SkeletonEvent, ...]:
    if not band:
        return tuple(events)
    return tuple(ev for ev in events if ev.band == band)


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
