"""Prism Tier-103 polyglot skeleton extractors (497-501 — HISTORIC 500+ UNIVERSAL LANGUAGES!: Rebol/DreamMaker/Genie/Golo .reb/.rebol/.dm/.dme/.gs/.golo, ADMX/ADML/systemd-networkd .admx/.adml/.network/.netdev/.link/.slice/.path, Bio GenBank/EMBL/MSF/PIR .gb/.gbk/.embl/.msf/.pir, BIND DNS Zone/RPZ/Squid #500! .zone/.rpz/.squid/.htpasswd, Fountain/FDX/SMIL/Nyquist/Tidal #501! .fountain/.fdx/.smil/.sbv/.ny/.tidal).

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
    "extract_rebol_dm_genie_golo_skeleton",
    "extract_admx_networkd_skeleton",
    "extract_genbank_embl_msf_skeleton",
    "extract_dns_zone_squid_skeleton",
    "extract_fountain_nyquist_tidal_skeleton",
]

TIER103_SUFFIXES = (
    ".reb", ".rebol", ".dm", ".dme", ".gs", ".golo",
    ".admx", ".adml", ".network", ".netdev", ".link", ".slice", ".path",
    ".gb", ".gbk", ".embl", ".msf", ".pir",
    ".zone", ".rpz", ".squid", ".htpasswd",
    ".fountain", ".fdx", ".smil", ".sbv", ".ny", ".tidal",
)


# 1. Rebol / DreamMaker / Genie / Golo (.reb, .rebol, .dm, .dme, .gs, .golo)
_REBOL_FN_RE = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_?!-]*):\s*(?:func|function|has|does|make\s+object!|context)\b")
_DM_PROC_RE = re.compile(r"^(/[A-Za-z0-9_/]+(?:/(?:proc|verb)/[A-Za-z0-9_]+)?)\s*(?:\([^)]*\))?\s*$")
_DM_INC_RE = re.compile(r"^\s*#(?:include|define)\b")
_GENIE_RE = re.compile(r"^\s*(uses|namespace|class|struct|interface|enum|def|init|prop)\b(?:\s+([A-Za-z_][A-Za-z0-9_.]*))?")
_GOLO_RE = re.compile(r"^\s*(module|import|struct|union|augment|pimp|function|local\s+function)\s+([A-Za-z_][A-Za-z0-9_.]*)")


def extract_rebol_dm_genie_golo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".reb", ".rebol"):
        for idx, ln in enumerate(lines):
            if ln.lstrip().startswith("REBOL"):
                anchors.append((idx + 1, "doc", "rebol:header", ln.strip()))
                continue
            m = _REBOL_FN_RE.match(ln)
            if m and len(anchors) < 120:
                kind = "class" if ("object!" in ln or "context" in ln) else "func"
                anchors.append((idx + 1, kind, f"reb:{m.group(1)[:28]}", ln.strip()))
    elif ext in (".dm", ".dme"):
        seen_inc = False
        for idx, ln in enumerate(lines):
            if _DM_INC_RE.match(ln):
                if not seen_inc:
                    seen_inc = True
                    anchors.append((idx + 1, "imports", "dm:includes", ln.strip()))
                continue
            m = _DM_PROC_RE.match(ln)
            if m and len(anchors) < 120:
                p = m.group(1)
                kind = "func" if ("(" in ln or "/proc/" in p or "/verb/" in p) else "class"
                anchors.append((idx + 1, kind, f"dm:{p[-32:]}", ln.strip()))
    elif ext == ".gs":
        for idx, ln in enumerate(lines):
            m = _GENIE_RE.match(ln)
            if m and len(anchors) < 120:
                kw, nm = m.group(1), m.group(2) or f"L{idx+1}"
                kind = "imports" if kw == "uses" else ("func" if kw in ("def", "init") else "class")
                anchors.append((idx + 1, kind, f"gs:{kw}:{nm[:24]}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _GOLO_RE.match(ln)
            if m and len(anchors) < 120:
                kw, nm = m.group(1), m.group(2)
                kind = "imports" if kw == "import" else ("func" if "function" in kw else "class")
                anchors.append((idx + 1, kind, f"golo:{nm[:28]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "lang", band=band))


# 2. Windows ADMX/ADML Group Policy & systemd Networkd (.admx, .adml, .network, .netdev, .link, .slice, .path)
_ADMX_TAG_RE = re.compile(r'^\s*<(policyDefinitions|policyNamespaces|categories|category|policies|policy|stringTable|presentationTable|presentation)\b([^>]*)')
_ADMX_NAME_RE = re.compile(r'(?:name|id)\s*=\s*"([^"]+)"')
_NETD_SEC_RE = re.compile(r"^\s*\[([A-Za-z0-9_.-]+)\]\s*$")


def extract_admx_networkd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".admx", ".adml"):
        for idx, ln in enumerate(lines):
            m = _ADMX_TAG_RE.match(ln)
            if m and len(anchors) < 120:
                tag = m.group(1)
                nm_m = _ADMX_NAME_RE.search(m.group(2))
                nm = nm_m.group(1) if nm_m else f"L{idx+1}"
                kind = "const" if tag in ("stringTable", "policyNamespaces") else "class"
                anchors.append((idx + 1, kind, f"gpo:{tag}:{nm[:24]}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _NETD_SEC_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "class", f"netd:{m.group(1)}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "sys", band=band))


# 3. Bioinformatics GenBank / EMBL / MSF / PIR (.gb, .gbk, .embl, .msf, .pir)
_GB_REC_RE = re.compile(r"^(LOCUS|DEFINITION|ACCESSION|SOURCE|FEATURES|ORIGIN|//)\b(?:\s+([^\s]+))?")
_EMBL_REC_RE = re.compile(r"^(ID|AC|DE|OS|FH|SQ|//)\b(?:\s+([^\s;]+))?")
_MSF_REC_RE = re.compile(r"^\s*(PileUp|Name:|//)\s*([^\s]*)")
_PIR_REC_RE = re.compile(r"^>([A-Z0-9]{2});([^\s]+)")


def extract_genbank_embl_msf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".gb", ".gbk"):
        for idx, ln in enumerate(lines):
            m = _GB_REC_RE.match(ln)
            if m and m.group(1) != "//" and len(anchors) < 120:
                kw, nm = m.group(1), m.group(2) or f"L{idx+1}"
                kind = "class" if kw == "LOCUS" else ("const" if kw in ("FEATURES", "ORIGIN") else "doc")
                anchors.append((idx + 1, kind, f"gb:{kw}:{nm[:24]}", ln.strip()))
    elif ext == ".embl":
        for idx, ln in enumerate(lines):
            m = _EMBL_REC_RE.match(ln)
            if m and m.group(1) != "//" and len(anchors) < 120:
                kw, nm = m.group(1), m.group(2) or f"L{idx+1}"
                kind = "class" if kw == "ID" else "const"
                anchors.append((idx + 1, kind, f"embl:{kw}:{nm[:24]}", ln.strip()))
    elif ext == ".pir":
        for idx, ln in enumerate(lines):
            m = _PIR_REC_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "class", f"pir:{m.group(2)[:28]}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _MSF_REC_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "const", f"msf:{m.group(1)}:{m.group(2)[:20]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "bioseq", band=band))


# 4. BIND DNS Zone / RPZ / Squid / HTPasswd (#500!) (.zone, .rpz, .squid, .htpasswd)
_DNS_DIR_RE = re.compile(r"^(\$ORIGIN|\$TTL|\$INCLUDE|\$GENERATE)\s+(.+)")
_DNS_RR_RE = re.compile(r"^([@A-Za-z0-9_.*-]+)\s+(?:\d+\s+)?(?:IN\s+)?(SOA|NS|MX|TXT|SRV|CAA|CNAME|A|AAAA|PTR|DS|DNSKEY)\b")
_SQUID_RE = re.compile(r"^\s*(acl|http_access|http_port|https_port|cache_peer|cache_dir|refresh_pattern|ssl_bump|icap_service)\s+([^\s]+)")


_DNS_MAX_SCAN_LINES = 50_000
_DNS_ANCHOR_CAP = 120


def _dns_stride_sample(items: List[Tuple[int, str, str, str]], limit: int) -> List[Tuple[int, str, str, str]]:
    if len(items) <= limit:
        return items
    if limit <= 1:
        return items[:limit]
    n = len(items)
    out: List[Tuple[int, str, str, str]] = []
    seen_idx: set[int] = set()
    for i in range(limit):
        idx = round(i * (n - 1) / (limit - 1))
        if idx not in seen_idx:
            seen_idx.add(idx)
            out.append(items[idx])
    return out


def extract_dns_zone_squid_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".squid":
        for idx, ln in enumerate(lines):
            m = _SQUID_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "const", f"squid:{m.group(1)}:{m.group(2)[:20]}", ln.strip()))
    elif ext in (".zone", ".rpz"):
        n_lines = len(lines)
        if n_lines <= _DNS_MAX_SCAN_LINES:
            scan_indices = range(n_lines)
        else:
            scan_indices = [
                round(i * (n_lines - 1) / (_DNS_MAX_SCAN_LINES - 1))
                for i in range(_DNS_MAX_SCAN_LINES)
            ]
        pinned: List[Tuple[int, str, str, str]] = []
        transitions: List[Tuple[int, str, str, str]] = []
        last_rr = ""
        for idx in scan_indices:
            ln = lines[idx]
            if not ln.strip() or ln.lstrip().startswith(";"):
                continue
            m = _DNS_DIR_RE.match(ln)
            if m:
                kind = "imports" if m.group(1) == "$INCLUDE" else "const"
                pinned.append((idx + 1, kind, f"dns:{m.group(1)}:{m.group(2).split()[0][:20]}", ln.strip()))
                last_rr = ""
                continue
            m = _DNS_RR_RE.match(ln)
            if m:
                rr = m.group(2)
                if rr == "SOA":
                    pinned.append((idx + 1, "class", f"dns:SOA:{m.group(1)[:24]}", ln.strip()))
                    last_rr = rr
                elif rr != last_rr:
                    transitions.append((idx + 1, "const", f"dns:{rr}:{m.group(1)[:24]}", ln.strip()))
                    last_rr = rr
        if len(pinned) + len(transitions) <= _DNS_ANCHOR_CAP:
            anchors = sorted(pinned + transitions, key=lambda a: a[0])
        else:
            pinned_cap = min(len(pinned), _DNS_ANCHOR_CAP // 2)
            pinned_kept = _dns_stride_sample(pinned, pinned_cap)
            trans_kept = _dns_stride_sample(transitions, _DNS_ANCHOR_CAP - len(pinned_kept))
            anchors = sorted(pinned_kept + trans_kept, key=lambda a: a[0])
    return tuple(_anchors_to_events(path, lines, anchors, "dns", band=band))


# 5. Fountain / Final Draft / SMIL / SubViewer / Nyquist / TidalCycles (#501!) (.fountain, .fdx, .smil, .sbv, .ny, .tidal)
_FNT_SCENE_RE = re.compile(r"^(?:#{1,3}\s+(.+)|((?:INT|EXT|EST|INT\./EXT|I/E)\.?\s+.+))")
_FDX_SCENE_RE = re.compile(r'^\s*<Paragraph\s+Type="(Scene Heading|Act|Sequence)"')
_SMIL_TAG_RE = re.compile(r"^\s*<(smil|head|body|seq|par|excl|region|layout)\b")
_NY_DEF_RE = re.compile(r"^\s*\((defun|defmacro|setf|setq)\s+([A-Za-z0-9_*+-]+)")
_TIDAL_RE = re.compile(r"^\s*(?:(d\d+|xfade|let|do)\s*[\$:]|([a-z_][A-Za-z0-9_']*)\s*::|([a-z_][A-Za-z0-9_']*)\s*=)")


def extract_fountain_nyquist_tidal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".fountain":
        for idx, ln in enumerate(lines):
            m = _FNT_SCENE_RE.match(ln)
            if m and len(anchors) < 120:
                ttl = (m.group(1) or m.group(2)).strip()
                anchors.append((idx + 1, "doc", f"scene:{ttl[:28]}", ttl))
    elif ext == ".fdx":
        for idx, ln in enumerate(lines):
            m = _FDX_SCENE_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "doc", f"fdx:{m.group(1)}:L{idx+1}", ln.strip()))
    elif ext == ".smil":
        for idx, ln in enumerate(lines):
            m = _SMIL_TAG_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "class", f"smil:{m.group(1)}:L{idx+1}", ln.strip()))
    elif ext == ".ny":
        for idx, ln in enumerate(lines):
            if ln.startswith(";nyquist") or ln.startswith(";control"):
                if not anchors or anchors[-1][1] != "const":
                    anchors.append((idx + 1, "const", f"ny:hdr:L{idx+1}", ln.strip()))
                continue
            m = _NY_DEF_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "func", f"ny:{m.group(2)[:28]}", ln.strip()))
    elif ext == ".tidal":
        for idx, ln in enumerate(lines):
            m = _TIDAL_RE.match(ln)
            if m and len(anchors) < 120:
                nm = m.group(1) or m.group(2) or m.group(3)
                anchors.append((idx + 1, "func", f"tidal:{nm[:24]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "media", band=band))
