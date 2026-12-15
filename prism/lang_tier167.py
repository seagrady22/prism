"""Prism MILESTONE Tier-167 polyglot skeleton extractors (817-821 -> 821 UNIVERSAL LANGUAGES!!):
- #817: Mailjet MJML Email Markup & Web/Runtime Toolchain Configs (.mjml/.browserslistrc/.browserslist/.swcrc/.postcssrc/.importmap/.pnpmfile/.nvmrc/.node-version/.ruby-version/.python-version/.java-version/.go-version)
- #818: Apple PrivacyInfo .xcprivacy, Xcode Test Plans, Siri Intents & RenderScript (.xcprivacy/.xctestplan/.intentdefinition/.xcdatamodel/.xcmappingmodel/.xctemplate/.r8/.rsh)
- #819: Bioinformatics Pathways (WikiPathways GPML, KEGG KGML), Cytoscape & Madagascar RSF (.gpml/.kgml/.ucinet/.vna/.eda/.noa/.rsf)
- #820: Visual Studio Packaging/VSTest XML, StyleCop & RStudio .rproj (.wapproj/.trx/.testsettings/.rproj/.xproj/.kproj/.stylecop/.msbuildproj/.deployproj/.smproj/.ghostdoc)
- #821: 3D Printing Slicer Profiles (Cura/Simplify3D/Prusa/Bambu) & CAD Scripts (.curaprofile/.fff/.prusa/.bambu/.build123d/.fas)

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
    "extract_mjml_web_toolchain_config_skeleton",
    "extract_apple_xcprivacy_testplan_rsh_skeleton",
    "extract_biopath_gpml_kgml_rsf_skeleton",
    "extract_vs_wapproj_trx_rproj_skeleton",
    "extract_slicer_cura_fff_cad_skeleton",
]

TIER167_SUFFIXES = (
    ".mjml", ".browserslistrc", ".browserslist", ".swcrc", ".postcssrc", ".importmap",
    ".pnpmfile", ".nvmrc", ".node-version", ".ruby-version", ".python-version", ".java-version", ".go-version",
    ".xcprivacy", ".xctestplan", ".intentdefinition", ".xcdatamodel", ".xcmappingmodel", ".xctemplate", ".r8", ".rsh",
    ".gpml", ".kgml", ".ucinet", ".vna", ".eda", ".noa", ".rsf",
    ".wapproj", ".trx", ".testsettings", ".rproj", ".xproj", ".kproj", ".stylecop", ".msbuildproj", ".deployproj", ".smproj", ".ghostdoc",
    ".curaprofile", ".fff", ".prusa", ".bambu", ".build123d", ".fas",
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
    anchors.sort(key=lambda a: a[0])
    dedup_a: List[Tuple[int, str, str, str]] = []
    for a in anchors:
        if not dedup_a or a[0] != dedup_a[-1][0]:
            dedup_a.append(a)
    seen: dict[str, int] = {}
    events: List[SkeletonEvent] = []
    for idx, (s, kind, eid, sig) in enumerate(dedup_a):
        e = (dedup_a[idx + 1][0] - 1) if idx + 1 < len(dedup_a) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        e = max(s, e)
        if e - s + 1 <= max_chunk:
            events.append(_make_ev(lines, path, kind, _dedup_id(eid, seen), s, e, sig))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(eid, seen), s, s + max_chunk - 1, sig))
            events.extend(_emit_chunks(lines, path, s + max_chunk, e, "const", f"{eid}_cont", seen, max_chunk))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


def _apply_band(events: List[SkeletonEvent], band: str | None) -> tuple[SkeletonEvent, ...]:
    if not band:
        return tuple(events)
    return tuple(ev for ev in events if ev.band == band)


# --- #817: Mailjet MJML Email Markup & Web/Runtime Toolchain Configs ---
_MJML_TAG_RE = re.compile(
    r"^\s*<(mjml|mj-head|mj-body|mj-section|mj-column|mj-wrapper|mj-hero|mj-attributes|mj-style|mj-font|mj-include|mj-title|mj-preview|mj-navbar|mj-carousel|mj-accordion|mj-group)\b([^>]*)"
)
_JSON_KEY_RE = re.compile(r'^\s{1,4}"([^"]{1,60})"\s*:\s*[\[{"]')
_INI_SEC_RE = re.compile(r"^\[([^\]]+)\]\s*$")


def extract_mjml_web_toolchain_config_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".mjml":
        for idx, raw in enumerate(lines, 1):
            mm = _MJML_TAG_RE.match(raw)
            if not mm:
                continue
            tag, attrs = mm.group(1), mm.group(2) or ""
            nm = re.search(r'\b(?:css-class|name|path|href)\s*=\s*"([^"]+)"', attrs)
            lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
            kind = "imports" if tag in ("mj-include", "mj-font") else ("type" if tag in ("mjml", "mj-head", "mj-body", "mj-section", "mj-wrapper") else "block")
            anchors.append((idx, kind, f"mjml:{lbl}", raw.strip()))
    elif ext in (".swcrc", ".postcssrc", ".importmap"):
        for idx, raw in enumerate(lines, 1):
            mj = _JSON_KEY_RE.match(raw)
            if mj:
                anchors.append((idx, "block", f"webcfg:{_clean_ident(mj.group(1))}", raw.strip()))
    elif ext in (".browserslistrc", ".browserslist"):
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            mi = _INI_SEC_RE.match(st)
            if mi:
                anchors.append((idx, "block", f"browserslist:{_clean_ident(mi.group(1))}", st))
            elif idx == 1 or (idx > 1 and not lines[idx - 2].strip()):
                anchors.append((idx, "const", f"browserslist:{_clean_ident(st)}", st))
    else:
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if st and not st.startswith("#"):
                anchors.append((idx, "const", f"toolchain:{_clean_ident(st)}", st))
                break
    return _apply_band(_build_from_anchors(lines, path, anchors, "mjml_web"), band)


# --- #818: Apple PrivacyInfo .xcprivacy, Xcode Test Plans, Siri Intents & RenderScript ---
_PLIST_KEY_RE = re.compile(r"^\s*<key>([^<]+)</key>")
_RSH_FN_RE = re.compile(r"^(?:static\s+|inline\s+|extern\s+|const\s+)*(?:void|int|uint(?:8|16|32|64)?|float[234]?|double|bool|uchar4?|rs_allocation|struct)\s+([A-Za-z_][A-Za-z0-9_]*)\s*[({]")
_R8_RULE_RE = re.compile(r"^(-keep\w*|-dontwarn|-dontobfuscate|-dontoptimize|-assumenosideeffects|-whyareyoukeeping|-repackageclasses)\b(.*)$")


def extract_apple_xcprivacy_testplan_rsh_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".xctestplan":
        for idx, raw in enumerate(lines, 1):
            mj = _JSON_KEY_RE.match(raw)
            if mj:
                anchors.append((idx, "block", f"testplan:{_clean_ident(mj.group(1))}", raw.strip()))
    elif ext == ".rsh":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("//"):
                continue
            if st.startswith(("#include", "#pragma", "#define")):
                kw = st.split()[0][1:]
                arg = _clean_ident(st.split()[1]) if len(st.split()) > 1 else str(idx)
                anchors.append((idx, "imports" if kw == "include" else "const", f"rsh:{kw}_{arg}", st))
                continue
            mf = _RSH_FN_RE.match(raw)
            if mf:
                anchors.append((idx, "type" if raw.startswith("struct") else "func", f"rsh:{_clean_ident(mf.group(1))}", st))
    elif ext == ".r8":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            mr = _R8_RULE_RE.match(st)
            if mr:
                anchors.append((idx, "block", f"r8:{_clean_ident(mr.group(1))}_L{idx}", st))
    else:
        for idx, raw in enumerate(lines, 1):
            mk = _PLIST_KEY_RE.match(raw)
            if mk:
                k = mk.group(1).strip()
                indent = len(raw) - len(raw.lstrip(" \t"))
                if indent <= 4 or k.startswith(("NSPrivacy", "INIntent", "Class", "Identifier")):
                    anchors.append((idx, "type" if indent <= 2 else "const", f"apple:{_clean_ident(k)}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "apple_xcode"), band)


# --- #819: Bioinformatics Pathways (WikiPathways GPML, KEGG KGML), Cytoscape & RSF ---
_BIO_XML_RE = re.compile(
    r"^\s*<(Pathway|DataNode|Interaction|GraphicalLine|Label|Shape|Group|State|Biopax|pathway|entry|relation|reaction|substrate|product)\b([^>]*)"
)
_VNA_SEC_RE = re.compile(r"^\*([A-Za-z0-9_ ]+)\s*$")
_RSF_KV_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s*=\s*(.+)$")


def extract_biopath_gpml_kgml_rsf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".gpml", ".kgml"):
        for idx, raw in enumerate(lines, 1):
            mb = _BIO_XML_RE.match(raw)
            if not mb:
                continue
            tag, attrs = mb.group(1), mb.group(2) or ""
            if len(anchors) >= 120 and tag not in ("Pathway", "pathway", "Group", "Biopax"):
                continue
            nm = re.search(r'\b(?:Name|TextLabel|GraphId|name|id|title|Type|type)\s*=\s*"([^"]+)"', attrs)
            lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
            anchors.append((idx, "type" if tag in ("Pathway", "pathway", "Group", "Biopax") else "block", f"bio:{lbl}", raw.strip()))
    elif ext == ".vna":
        for idx, raw in enumerate(lines, 1):
            mv = _VNA_SEC_RE.match(raw.strip())
            if mv:
                anchors.append((idx, "block", f"vna:{_clean_ident(mv.group(1))}", raw.strip()))
    else:
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            mr = _RSF_KV_RE.match(st)
            if mr and len(anchors) < 100:
                anchors.append((idx, "const", f"bio:{_clean_ident(mr.group(1))}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "bio_path"), band)


# --- #820: Visual Studio Packaging/VSTest XML, StyleCop & RStudio .rproj ---
_VS_XML_RE = re.compile(
    r"^\s*<(Project|PropertyGroup|ItemGroup|Target|Import|TestRun|Times|Results|UnitTestResult|TestDefinitions|UnitTest|TestLists|ResultSummary|StyleCopSettings|Analyzers|Analyzer|Rule)\b([^>]*)"
)
_RPROJ_KV_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s*:\s*(.*)$")


def extract_vs_wapproj_trx_rproj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".rproj":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            mr = _RPROJ_KV_RE.match(raw)
            if mr:
                anchors.append((idx, "const", f"rproj:{_clean_ident(mr.group(1))}", st))
    elif ext in (".xproj", ".kproj"):
        for idx, raw in enumerate(lines, 1):
            mx = _VS_XML_RE.match(raw)
            if mx:
                tag, attrs = mx.group(1), mx.group(2) or ""
                nm = re.search(r'\b(?:Name|Condition|Project)\s*=\s*"([^"]+)"', attrs)
                lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
                anchors.append((idx, "type" if tag in ("Project", "Target") else "block", f"vs:{lbl}", raw.strip()))
    else:
        for idx, raw in enumerate(lines, 1):
            mx = _VS_XML_RE.match(raw)
            if not mx:
                continue
            tag, attrs = mx.group(1), mx.group(2) or ""
            if len(anchors) >= 120 and tag in ("UnitTestResult", "UnitTest", "Rule"):
                continue
            nm = re.search(r'\b(?:Name|name|testName|AnalyzerId|Project)\s*=\s*"([^"]+)"', attrs)
            lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
            anchors.append((idx, "imports" if tag == "Import" else ("type" if tag in ("Project", "TestRun", "Target", "Analyzer") else "block"), f"vs:{lbl}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "dotnet_vs"), band)


# --- #821: 3D Printing Slicer Profiles (Cura/Simplify3D/Prusa/Bambu) & CAD Scripts ---
_FFF_TAG_RE = re.compile(r"^\s*<(profile|extruder|autoConfigureMaterial|autoConfigureQuality|autoConfigureExtruders|temperatureController|fanSpeed|gcodeScripts)\b([^>]*)")


def extract_slicer_cura_fff_cad_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".fff":
        for idx, raw in enumerate(lines, 1):
            mf = _FFF_TAG_RE.match(raw)
            if mf:
                tag, attrs = mf.group(1), mf.group(2) or ""
                nm = re.search(r'\bname\s*=\s*"([^"]+)"', attrs)
                lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
                anchors.append((idx, "type" if tag in ("profile", "autoConfigureMaterial", "autoConfigureQuality") else "block", f"slicer:{lbl}", raw.strip()))
    elif ext in (".curaprofile", ".prusa"):
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#") or st.startswith(";"):
                continue
            mi = _INI_SEC_RE.match(st)
            if mi:
                anchors.append((idx, "block", f"slicer:{_clean_ident(mi.group(1))}", st))
    elif ext == ".build123d":
        for idx, raw in enumerate(lines, 1):
            m = re.match(r"^(def|class)\s+([A-Za-z_][A-Za-z0-9_]*)", raw)
            if m:
                anchors.append((idx, "class" if m.group(1) == "class" else "func", f"cad:{m.group(2)}", raw.strip()))
    else:
        for idx, raw in enumerate(lines, 1):
            mj = _JSON_KEY_RE.match(raw)
            if mj and len(anchors) < 100:
                anchors.append((idx, "block", f"slicer:{_clean_ident(mj.group(1))}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "slicer_cad"), band)
