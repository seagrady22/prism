"""Prism Tier-103 polyglot skeleton extractors (497-501 — HISTORIC 500+ UNIVERSAL LANGUAGES!: Rebol/DreamMaker/Genie/Golo .reb/.rebol/.dm/.dme/.gs/.golo, ADMX/ADML/systemd-networkd .admx/.adml/.network/.netdev/.link/.slice/.path, Bio GenBank/EMBL/MSF/PIR .gb/.gbk/.embl/.msf/.pir, BIND DNS Zone/RPZ/Squid #500! .zone/.rpz/.squid/.htpasswd, Fountain/FDX/SMIL/Nyquist/Tidal #501! .fountain/.fdx/.smil/.sbv/.ny/.tidal).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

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
    if n == 0:
        return []
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    clean: List[SkeletonEvent] = []
    last_end = 0
    for ev in events:
        s = max(ev.start_line, last_end + 1)
        if s > n:
            continue
        e = min(ev.end_line, n)
        if e < s:
            continue
        sig = ev.signature.strip() or next((lines[k - 1].strip() for k in range(s, e + 1) if lines[k - 1].strip()), "")
        if not sig:
            continue
        clean.append(_make_ev(lines, path, ev.kind, ev.event_id.split("::", 1)[-1], s, e, sig, band=band or ev.band))
        last_end = e
    seen: dict[str, int] = {}
    for ev in clean:
        k = ev.event_id.split("::", 1)[-1]
        seen[k] = seen.get(k, 0) + 1
    if not clean:
        return _emit_chunks(lines, path, 1, n, "doc", fallback, seen, band=band)
    filled: List[SkeletonEvent] = []
    cursor = 1
    for ev in clean:
        if ev.start_line - cursor >= 6:
            if sum(1 for k in range(cursor, ev.start_line) if lines[k - 1].strip()) >= 2:
                filled.extend(_emit_chunks(lines, path, cursor, ev.start_line - 1, "doc", fallback, seen, band=band))
        filled.append(ev)
        cursor = ev.end_line + 1
    if n - cursor + 1 >= 4 and sum(1 for k in range(cursor, n + 1) if lines[k - 1].strip()) >= 1:
        filled.extend(_emit_chunks(lines, path, cursor, n, "doc", fallback, seen, band=band))
    return filled


def _anchors_to_events(path: str, lines: List[str], anchors: List[Tuple[int, str, str, str]], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}
    for k, (s, kind, base, sig) in enumerate(anchors):
        e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        if e - s + 1 > 140:
            events.extend(_emit_chunks(lines, path, s, e, kind, base, seen, 120, band=band))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band=band))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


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
        last_rr = ""
        for idx, ln in enumerate(lines):
            if not ln.strip() or ln.lstrip().startswith(";"):
                continue
            m = _DNS_DIR_RE.match(ln)
            if m and len(anchors) < 120:
                kind = "imports" if m.group(1) == "$INCLUDE" else "const"
                anchors.append((idx + 1, kind, f"dns:{m.group(1)}:{m.group(2).split()[0][:20]}", ln.strip()))
                last_rr = ""
                continue
            m = _DNS_RR_RE.match(ln)
            if m and len(anchors) < 120:
                rr = m.group(2)
                if rr == "SOA" or rr != last_rr:
                    anchors.append((idx + 1, "class" if rr == "SOA" else "const", f"dns:{rr}:{m.group(1)[:24]}", ln.strip()))
                    last_rr = rr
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
