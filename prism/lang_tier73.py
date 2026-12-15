"""Skeleton extractors for Tier-73 universal OSS languages (stdlib only):
W3C XML Schema & DTD (`.xsd`, `.dtd`, `.rng`),
SNMP MIB / SMIv2 Network Management (`.mib`),
AWS Cedar Authorization Policies (`.cedar`),
WiX Windows Installer XML (`.wxs`, `.wxi`),
and HashiCorp Nomad Jobspecs (`.nomad`).

Expands Prism v12.0 to 351 universal languages (CROSSING 350 LANGUAGES! 100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_xsd_dtd_skeleton",
    "extract_snmp_mib_skeleton",
    "extract_cedar_skeleton",
    "extract_wix_skeleton",
    "extract_nomad_skeleton",
]


def _emit_chunked(
    events: list[SkeletonEvent],
    lines: Sequence[str],
    path: str,
    st: int,
    en: int,
    kind: str,
    base_lbl: str,
    band: str,
    sig: str,
    unique,
) -> None:
    if en - st + 1 <= 180:
        events.append(_mk(lines, path, st, en, kind, unique(base_lbl, st + 1), band, sig))
        return
    cur, part = st, 1
    while cur <= en:
        ce = min(en, cur + 139)
        csig = sig if part == 1 else _sig_from_line(lines[cur].strip() or base_lbl)
        events.append(_mk(lines, path, cur, ce, kind, unique(f"{base_lbl}_p{part}", cur + 1), band, csig))
        cur = ce + 1
        part += 1


def _fallback_doc_event(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    events: list[SkeletonEvent] = []
    if n:
        sig = next((ln.strip() for ln in lines if ln.strip()), "")
        if sig:
            _emit_chunked(events, lines, path, 0, n - 1, kind, "file_doc", band, _sig_from_line(sig), unique)
    return tuple(events)


def _attach_prefix_doc(lines: Sequence[str], idx: int, floor: int, prefixes: tuple[str, ...]) -> int:
    st = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            break
        if any(s.startswith(p) for p in prefixes):
            st = k
            k -= 1
            continue
        break
    return st


# =============================================================================
# 1. W3C XML Schema & DTD (.xsd, .dtd, .rng)
# =============================================================================

_XSD_HDR_RX = re.compile(r"^\s*<\?xml|^\s*<(?:[A-Za-z0-9_-]+:)?(?:schema|grammar|import|include)\b", re.I)
_XSD_DEF_RX = re.compile(
    r'^\s*<(?:[A-Za-z0-9_-]+:)?(complexType|simpleType|element|attributeGroup|group|define)\b(?:\s+[^>]*?name="([^"]+)")?',
    re.I,
)
_DTD_DECL_RX = re.compile(r"^\s*<!(ELEMENT|ATTLIST|ENTITY|NOTATION)\s+(?:%\s+)?([A-Za-z0-9_.:-]+)", re.I)


def extract_xsd_dtd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """W3C XSD / DTD / RelaxNG (`.xsd`, `.dtd`, `.rng`): schema header, top-level types/elements or `<!ELEMENT>`/`<!ATTLIST>` decls."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_dtd = path.lower().endswith(".dtd")
    anchors: list[tuple[int, str, str, str]] = []
    if is_dtd:
        for i, ln in enumerate(lines):
            m = _DTD_DECL_RX.match(ln)
            if m:
                kw, nm = m.group(1).upper(), m.group(2)[:28]
                kind = "class" if kw in ("ELEMENT", "ATTLIST") else "const"
                anchors.append((i, kind, f"{kw.lower()}:{nm}", _sig_from_line(ln)))
    else:
        for i, ln in enumerate(lines):
            if _XSD_HDR_RX.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "xsd_header", _sig_from_line(ln)))
                continue
            # Prefer top-level (indent <= 4) definitions to keep skeleton clean
            indent = len(ln) - len(ln.lstrip(" \t"))
            m = _XSD_DEF_RX.match(ln)
            if m and (indent <= 4 or m.group(1).lower() in ("complextype", "simpletype", "define")):
                tag, nm = m.group(1), m.group(2) or ""
                if not nm and indent > 2:
                    continue
                kind = "class" if tag.lower() in ("complextype", "simpletype", "group", "attributegroup", "define") else "const"
                lbl = f"{tag}:{nm[:26]}" if nm else tag
                anchors.append((i, kind, lbl, _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "schema_doc", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("<!--",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("<!--",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 2. SNMP MIB / SMIv2 Network Management (.mib)
# =============================================================================

_MIB_MOD_RX = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_-]*)\s+DEFINITIONS\s*::=\s*BEGIN\b")
_MIB_IMP_RX = re.compile(r"^\s*IMPORTS\b")
_MIB_DEF_RX = re.compile(
    r"^\s*([A-Za-z][A-Za-z0-9_-]*)\s+(?:(MODULE-IDENTITY|OBJECT-IDENTITY|OBJECT-TYPE|NOTIFICATION-TYPE|OBJECT-GROUP|NOTIFICATION-GROUP|MODULE-COMPLIANCE|AGENT-CAPABILITIES|TEXTUAL-CONVENTION|OBJECT\s+IDENTIFIER)|::=\s*(?:TEXTUAL-CONVENTION|SEQUENCE|CHOICE|INTEGER|OCTET))",
)


def extract_snmp_mib_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """SNMP MIB / SMIv2 (`.mib`): `DEFINITIONS ::= BEGIN`, `IMPORTS`, `MODULE-IDENTITY`, `OBJECT-TYPE`, `NOTIFICATION-TYPE`, `TEXTUAL-CONVENTION`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith("--"):
            continue
        mm = _MIB_MOD_RX.match(ln)
        if mm:
            anchors.append((i, "imports", f"mib:{mm.group(1)[:30]}", _sig_from_line(ln)))
            continue
        if _MIB_IMP_RX.match(ln):
            anchors.append((i, "imports", "mib_imports", _sig_from_line(ln)))
            continue
        md = _MIB_DEF_RX.match(ln)
        if md:
            nm = md.group(1)[:28]
            macro = (md.group(2) or "TYPE").replace(" ", "_")
            kind = "class" if any(k in macro for k in ("IDENTITY", "GROUP", "COMPLIANCE", "CONVENTION", "TYPE")) else "const"
            anchors.append((i, kind, f"{macro.lower()[:12]}:{nm}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "mib_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("--",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("--",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 3. AWS Cedar Authorization Policies (.cedar)
# =============================================================================

_CEDAR_ANN_RX = re.compile(r'^\s*@([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*"([^"]*)"\s*\)')
_CEDAR_POL_RX = re.compile(r"^\s*(permit|forbid)\s*\(")


def extract_cedar_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """AWS Cedar Policy (`.cedar`): `@id(...)` annotations and `permit(...)` / `forbid(...)` authorization rules."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    pending_id = ""
    pending_ann_line = -1
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith("//"):
            continue
        ma = _CEDAR_ANN_RX.match(ln)
        if ma:
            if pending_ann_line < 0:
                pending_ann_line = i
            if ma.group(1) == "id":
                pending_id = ma.group(2)[:28]
            continue
        mp = _CEDAR_POL_RX.match(ln)
        if mp:
            eff = mp.group(1)
            start_i = pending_ann_line if pending_ann_line >= 0 else i
            lbl = f"{eff}:{pending_id}" if pending_id else f"{eff}_rule"
            sig = f'@id("{pending_id}") {ln.strip()}' if pending_id else _sig_from_line(ln)
            anchors.append((start_i, "func", lbl, _sig_from_line(sig)))
            pending_id = ""
            pending_ann_line = -1
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "cedar_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("//",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("//",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 4. WiX Windows Installer XML (.wxs, .wxi)
# =============================================================================

_WIX_HDR_RX = re.compile(r"^\s*<\?xml|^\s*<\?(?:define|include)\b|^\s*<(?:Wix|Include)\b", re.I)
_WIX_SEC_RX = re.compile(
    r'^\s*<(Product|Package|Bundle|Module|Fragment|Feature|ComponentGroup|Directory|StandardDirectory|CustomAction|UI|InstallExecuteSequence)\b(?:\s+[^>]*?(?:Id|Name)="([^"]+)")?',
    re.I,
)


def extract_wix_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """WiX Installer XML (`.wxs`, `.wxi`): `<?define?>`/`<Wix>` headers and `<Product>`/`<Package>`/`<Fragment>`/`<Feature>`/`<ComponentGroup>` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if _WIX_HDR_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "wix_header", _sig_from_line(ln)))
            continue
        ms = _WIX_SEC_RX.match(ln)
        if ms:
            tag, ident = ms.group(1), ms.group(2) or ""
            lbl = f"{tag}:{ident[:26]}" if ident else tag
            anchors.append((i, "class", lbl, _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("<!--",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("<!--",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 5. HashiCorp Nomad Jobspecs (.nomad)
# =============================================================================

_NOMAD_BLK_RX = re.compile(
    r'^\s*(job|group|task|service|template|vault|network|volume|variable|locals)\b(?:\s+"([^"]+)")?\s*\{',
)


def extract_nomad_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """HashiCorp Nomad (`.nomad`): `variable`/`locals`, `job`, `group`, `task`, `service`, `template` HCL2 blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith(("#", "//")):
            continue
        mb = _NOMAD_BLK_RX.match(ln)
        if mb:
            kw, nm = mb.group(1), mb.group(2) or ""
            kind = "imports" if kw in ("variable", "locals") else ("func" if kw in ("task", "service", "template") else "class")
            lbl = f"{kw}:{nm[:26]}" if nm else kw
            anchors.append((i, kind, lbl, _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "nomad_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#", "//"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#", "//")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)
