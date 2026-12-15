"""Prism Tier-162 polyglot skeleton extractors (792-796):
- #792: Maya ASCII, Photometric IES/EULUMDAT & 3D Scene ASCII (.ma/.ies/.ldt/.eulumdat/.vta/.iqe/.nff/.vismat/.vrmat/.lws)
- #793: Computer Algebra, Econometrics & Scientific Worksheets (.maxima/.maple/.mathematica/.singular/.fricas/.cadabra/.gss/.gauss/.spss/.stata/.eviews/.sagews/.mws)
- #794: SGML, S1000D Aerospace, NLM BITS, Avro Protocol & NetConf (.sgml/.sgm/.s1000d/.bits/.avpr/.netconf/.restconf/.gnmi)
- #795: DevOps IaC Manifests, Xcode Breakpoints & VCS Ignore Specs (.podfile/.berksfile/.cheffile/.puppetfile/.eyaml/.hiera/.inspec/.kitchen/.molecule/.playbook/.inventory/.waypoint/.vsconfig/.xcbkptlist/.xccheckout/.xcworkspace/.pbxuser/.npmignore/.hgignore/.cvsignore/.bzrignore/.p4ignore/.rgignore/.fdignore/.agignore/.stignore)
- #796: Mainframe Natural/FOCUS/ISPF, Embedded SQL & Thermal Label DSLs (.natural/.nsl/.nsd/.focus/.focexec/.ispf/.pco/.sqb/.exec/.tspl/.cpcl/.lftp/.rclone)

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
    "extract_maya_ies_3d_ascii_skeleton",
    "extract_cas_maxima_gauss_spss_skeleton",
    "extract_sgml_s1000d_avpr_skeleton",
    "extract_devops_iac_ignore_xcode_skeleton",
    "extract_mainframe_natural_label_dsl_skeleton",
]

TIER162_SUFFIXES = (
    ".ma", ".ies", ".ldt", ".eulumdat", ".vta", ".iqe", ".nff", ".vismat", ".vrmat", ".lws",
    ".maxima", ".maple", ".mathematica", ".singular", ".fricas", ".cadabra", ".gss", ".gauss", ".spss", ".stata", ".eviews", ".sagews", ".mws",
    ".sgml", ".sgm", ".s1000d", ".bits", ".avpr", ".netconf", ".restconf", ".gnmi",
    ".podfile", ".berksfile", ".cheffile", ".puppetfile", ".eyaml", ".hiera", ".inspec", ".kitchen", ".molecule", ".playbook", ".inventory", ".waypoint", ".vsconfig",
    ".xcbkptlist", ".xccheckout", ".xcworkspace", ".pbxuser",
    ".npmignore", ".hgignore", ".cvsignore", ".bzrignore", ".p4ignore", ".rgignore", ".fdignore", ".agignore", ".stignore",
    ".natural", ".nsl", ".nsd", ".focus", ".focexec", ".ispf", ".pco", ".sqb", ".exec", ".tspl", ".cpcl", ".lftp", ".rclone",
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
# #792: Maya ASCII, Photometric IES/EULUMDAT & 3D Scene ASCII
# ---------------------------------------------------------------------------
_MAYA_RE = re.compile(r'^(requires|fileInfo|currentUnit|createNode|select|connectAttr|dataStructure)\s+(\S+)(?:.*?-n\s+"([^"]+)")?')
_IES_RE = re.compile(r"^(IESNA\S*|\[[A-Z0-9_]+\]|TILT=)")
_VTA_IQE_RE = re.compile(r"^(nodes|skeleton|vertexanimation|mesh|joint|animation|frame|LoadObjectLayer|AddLight|AddCamera)\b(?:\s+(\S+))?")
_VRMAT_RE = re.compile(r"^\s*<(vismat|vrmat|Asset|parameter)\b([^>]*)")


def extract_maya_ies_3d_ascii_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".ma":
        for idx, line in enumerate(lines, 1):
            m = _MAYA_RE.match(line)
            if m and (m.group(1) in ("createNode", "requires", "currentUnit") or len(anchors) < 100):
                kw = m.group(1)
                nm = _clean_ident(m.group(3) or m.group(2).strip('"'))
                anchors.append((idx, "class" if kw == "createNode" else "const", f"maya:{kw}_{nm}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "maya"), band)
    if ext == ".ies":
        for idx, line in enumerate(lines, 1):
            m = _IES_RE.match(line.strip())
            if m:
                anchors.append((idx, "const", f"ies:{_clean_ident(m.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "ies"), band)
    if ext in (".vismat", ".vrmat"):
        for idx, line in enumerate(lines, 1):
            m = _VRMAT_RE.match(line)
            if m:
                attrs = m.group(2) or ""
                nm = re.search(r'\bname\s*=\s*"([^"]+)"', attrs)
                anchors.append((idx, "module", f"vrmat:{m.group(1)}_{_clean_ident(nm.group(1) if nm else f'L{idx}')}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "vrmat"), band)
    for idx, line in enumerate(lines, 1):
        m = _VTA_IQE_RE.match(line.strip())
        if m:
            raw_a = (m.group(2) or f"L{idx}").strip('"')
            anchors.append((idx, "module", f"geo:{m.group(1)}_{_clean_ident(raw_a)}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, f"geo_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #793: Computer Algebra, Econometrics & Scientific Worksheets
# ---------------------------------------------------------------------------
_CAS_FN_RE = re.compile(
    r"^\s*(?:([A-Za-z_]\w*)\s*\([^)]*\)\s*:=|"
    r"(?:proc|def|define|program|subroutine)\s+(?:\(\d+\)\s*=\s*)?([A-Za-z_]\w*)|"
    r"([A-Za-z_]\w*)\s*\[[^\]]*\]\s*:=)"
)


def extract_cas_maxima_gauss_spss_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith(("#", "//", "/*", "*", "%")):
            continue
        m = _CAS_FN_RE.match(line)
        if m:
            nm = _clean_ident(m.group(1) or m.group(2) or m.group(3) or f"L{idx}")
            anchors.append((idx, "func", f"cas:{nm}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, f"cas_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #794: SGML, S1000D Aerospace, NLM BITS, Avro Protocol & NetConf
# ---------------------------------------------------------------------------
_SGML_TAG_RE = re.compile(
    r"^\s*<(?:!DOCTYPE\s+(\S+)|(book|article|chapter|sect1|sect2|section|refentry|dmodule|identAndStatusSection|"
    r"content|procedure|description|rpc|rpc-reply|config|filter|part|front|body|back)\b([^>]*))",
    re.I,
)
_AVPR_KEY_RE = re.compile(r'^\s{0,6}"(protocol|namespace|types|messages|[A-Za-z_]\w*)"\s*:\s*[\[{]')


def extract_sgml_s1000d_avpr_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".avpr":
        for idx, line in enumerate(lines, 1):
            m = _AVPR_KEY_RE.match(line)
            if m:
                anchors.append((idx, "module", f"avpr:{_clean_ident(m.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "avpr"), band)
    for idx, line in enumerate(lines, 1):
        m = _SGML_TAG_RE.match(line)
        if m:
            if m.group(1):
                anchors.append((idx, "const", f"sgml:doctype_{_clean_ident(m.group(1))}", line.strip()))
            else:
                tag = m.group(2)
                attrs = m.group(3) or ""
                nm = re.search(r'\bid\s*=\s*"([^"]+)"', attrs, re.I)
                anchors.append((idx, "module", f"sgml:{tag}_{_clean_ident(nm.group(1) if nm else f'L{idx}')}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, f"doc_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #795: DevOps IaC Manifests, Xcode Breakpoints & VCS Ignore Specs
# ---------------------------------------------------------------------------
_RUBY_DSL_RE = re.compile(r"^\s*(target|pod|cookbook|mod|control|describe|project|app|build|deploy|release|def|class)\s+['\"]?([A-Za-z0-9_.:/-]+)")
_YAML_KEY_RE = re.compile(r"^([A-Za-z_][\w.-]*)\s*:|^\[([^\]]+)\]")
_XC_XML_RE = re.compile(r"^\s*<(Bucket|Breakpoints|BreakpointProxy|FileRef|Workspace|Group)\b([^>]*)")


def extract_devops_iac_ignore_xcode_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".podfile", ".berksfile", ".cheffile", ".puppetfile", ".inspec", ".waypoint"):
        for idx, line in enumerate(lines, 1):
            m = _RUBY_DSL_RE.match(line)
            if m:
                anchors.append((idx, "module" if m.group(1) in ("target", "control", "describe", "app", "project") else "const", f"iac:{m.group(1)}_{_clean_ident(m.group(2))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "iac"), band)
    if ext in (".xcbkptlist", ".xccheckout", ".xcworkspace"):
        for idx, line in enumerate(lines, 1):
            m = _XC_XML_RE.match(line)
            if m:
                anchors.append((idx, "module", f"xcode:{m.group(1)}_L{idx}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "xcode"), band)
    if ext in (".eyaml", ".hiera", ".kitchen", ".molecule", ".playbook", ".inventory"):
        for idx, line in enumerate(lines, 1):
            m = _YAML_KEY_RE.match(line)
            if m:
                anchors.append((idx, "module", f"ops:{_clean_ident(m.group(1) or m.group(2))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "ops"), band)
    return _apply_band(_build_from_anchors(lines, path, anchors, f"cfg_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #796: Mainframe Natural/FOCUS/ISPF, Embedded SQL & Thermal Label DSLs
# ---------------------------------------------------------------------------
_NAT_RE = re.compile(
    r"^\s*(DEFINE\s+(?:DATA|SUBROUTINE|WINDOW|WORK|PROTOTYPE)|"
    r"IDENTIFICATION\s+DIVISION|PROCEDURE\s+DIVISION|DATA\s+DIVISION|"
    r"TABLE\s+FILE|GRAPH\s+FILE|DEFINE\s+FILE|EXEC\s+SQL|\)[A-Z]+)\b(?:\s+([A-Za-z0-9_-]+))?",
    re.I,
)
_LABEL_RE = re.compile(r"^(SIZE|GAP|CLS|TEXT|BARCODE|BITMAP|PRINT|!|\[[^\]]+\])\b")


def extract_mainframe_natural_label_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".tspl", ".cpcl", ".rclone", ".lftp"):
        for idx, line in enumerate(lines, 1):
            st = line.strip()
            if st.startswith("[") and st.endswith("]"):
                anchors.append((idx, "module", f"sec:{_clean_ident(st[1:-1])}", st))
            elif _LABEL_RE.match(st) and (not anchors or idx - anchors[-1][0] >= 12):
                anchors.append((idx, "func", f"lbl:{_clean_ident(st.split()[0])}_L{idx}", st))
        return _apply_band(_build_from_anchors(lines, path, anchors, ext[1:]), band)
    for idx, line in enumerate(lines, 1):
        m = _NAT_RE.match(line)
        if m:
            kw = re.sub(r"\s+", "_", m.group(1).upper().lstrip(")"))
            nm = _clean_ident(m.group(2) or f"L{idx}")
            anchors.append((idx, "module", f"mf:{kw}_{nm}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, f"mf_{ext[1:]}"), band)
