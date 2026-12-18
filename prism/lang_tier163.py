"""Prism HISTORIC MILESTONE Tier-163 polyglot skeleton extractors (797-801 -> 801 UNIVERSAL LANGUAGES!!):
- #797: NetLogo, GAMA Agent-Based Modeling & EnergyPlus/gbXML (.nlogo/.nlogo3d/.netlogo/.gaml/.gama/.idf/.epw/.ddy/.gbxml/.xcos)
- #798: Apple Seatbelt Sandbox, MobileConfig MDM & WAF/MAC Policies (.sb/.sandbox/.mobileconfig/.entitlement/.coraza/.crs/.waf/.tomoyo/.smack/.arptables)
- #799: SerenityOS Jakt, Ante, Zig ZIR, GLE, Yorick & Logo (.jakt/.ante/.zir/.gle/.yorick/.logo/.lgo/.bds/.asymptote/.pstricks)
- #800: Fastlane, Rake/Gem/Guard, Snakemake/Nextflow & MLproject DSLs (.fastfile/.appfile/.matchfile/.gymfile/.scanfile/.deliverfile/.snapfile/.pluginfile/.rakefile/.gemfile/.guardfile/.capfile/.thorfile/.snakefile/.nextflow/.mlproject/.pipfile/.buildfile/.composefile)
- #801: Adobe XMP RDF, NASA SPICE Meta-Kernels, CCSDS KVN & SKOS/xCal (.xmp/.tm/.metakernel/.kvn/.ndm/.skos/.xcal/.xcard/.icalendar/.ifb)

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
    "extract_netlogo_gaml_energyplus_skeleton",
    "extract_seatbelt_sandbox_mobileconfig_skeleton",
    "extract_jakt_ante_zir_gle_skeleton",
    "extract_fastlane_rake_snake_mlproj_skeleton",
    "extract_xmp_spice_kvn_skos_skeleton",
]

TIER163_SUFFIXES = (
    ".nlogo", ".nlogo3d", ".netlogo", ".gaml", ".gama", ".idf", ".epw", ".ddy", ".gbxml", ".xcos",
    ".sb", ".sandbox", ".mobileconfig", ".entitlement", ".coraza", ".crs", ".waf", ".tomoyo", ".smack", ".arptables",
    ".jakt", ".ante", ".zir", ".gle", ".yorick", ".logo", ".lgo", ".bds", ".asymptote", ".pstricks",
    ".fastfile", ".appfile", ".matchfile", ".gymfile", ".scanfile", ".deliverfile", ".snapfile", ".pluginfile",
    ".rakefile", ".gemfile", ".guardfile", ".capfile", ".thorfile", ".snakefile", ".nextflow", ".mlproject", ".pipfile", ".buildfile", ".composefile",
    ".xmp", ".tm", ".metakernel", ".kvn", ".ndm", ".skos", ".xcal", ".xcard", ".icalendar", ".ifb",
)


# ---------------------------------------------------------------------------
# #797: NetLogo, GAMA Agent-Based Modeling & EnergyPlus/gbXML
# ---------------------------------------------------------------------------
_NLOGO_RE = re.compile(r"^\s*(to-report|to|globals|breed|turtles-own|patches-own|links-own|extensions)\b(?:\s+([A-Za-z0-9_?!.-]+))?", re.I)
_GAML_RE = re.compile(r"^\s*(model|global|species|grid|experiment|action|reflex|aspect|init|output|display|monitor|float|int|bool|list|map)\s+([A-Za-z_]\w*)")
_IDF_OBJ_RE = re.compile(r"^([A-Za-z][A-Za-z0-9:_-]+)\s*,")
_GBXML_RE = re.compile(r"^\s*<(gbXML|Campus|Building|Space|Surface|Zone|Construction|Material|Schedule|XcosDiagram|BasicBlock|SplitBlock)\b([^>]*)")


def extract_netlogo_gaml_energyplus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".nlogo", ".nlogo3d", ".netlogo"):
        for idx, line in enumerate(lines, 1):
            st = line.strip()
            if st == "@#$#@#$#@":
                anchors.append((idx, "module", f"nlogo:section_L{idx}", st))
                continue
            m = _NLOGO_RE.match(line)
            if m and m.group(1).lower() in ("to", "to-report", "globals", "breed", "turtles-own", "patches-own", "links-own", "extensions"):
                kw = m.group(1).lower()
                nm = _clean_ident(m.group(2) or f"L{idx}")
                anchors.append((idx, "func" if kw.startswith("to") else "const", f"nlogo:{kw}_{nm}", st))
        return _apply_band(_build_from_anchors(lines, path, anchors, "nlogo"), band)
    if ext in (".gaml", ".gama"):
        for idx, line in enumerate(lines, 1):
            m = _GAML_RE.match(line)
            if m and m.group(1) in ("model", "global", "species", "grid", "experiment", "action", "reflex", "aspect", "init", "output", "display"):
                kw = m.group(1)
                anchors.append((idx, "class" if kw in ("model", "species", "grid", "experiment") else "func", f"gaml:{kw}_{_clean_ident(m.group(2))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "gaml"), band)
    if ext in (".idf", ".ddy"):
        for idx, line in enumerate(lines, 1):
            m = _IDF_OBJ_RE.match(line)
            if m and len(anchors) < 120:
                anchors.append((idx, "module", f"idf:{_clean_ident(m.group(1))}_L{idx}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "idf"), band)
    if ext in (".gbxml", ".xcos"):
        for idx, line in enumerate(lines, 1):
            m = _GBXML_RE.match(line)
            if m and len(anchors) < 120:
                attrs = m.group(2) or ""
                nm = re.search(r'\bid\s*=\s*"([^"]+)"', attrs)
                anchors.append((idx, "module", f"sim:{m.group(1)}_{_clean_ident(nm.group(1) if nm else f'L{idx}')}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "simxml"), band)
    return _apply_band(_build_from_anchors(lines, path, anchors, f"abm_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #798: Apple Seatbelt Sandbox, MobileConfig MDM & WAF/MAC Policies
# ---------------------------------------------------------------------------
_SB_SEXP_RE = re.compile(r"^\((version|allow|deny|define|import|debug|trace|with-filter|when|unless)\b(?:\s+([^\s()]+))?")
_PLIST_KEY_RE = re.compile(r"^\s*<key>(PayloadType|PayloadIdentifier|PayloadDisplayName|PayloadContent|PayloadUUID|[A-Za-z0-9_.-]+)</key>")
_WAF_RE = re.compile(r"^\s*(SecRule|SecAction|SecMarker|SecDefaultAction|SecRuleEngine)\b(?:\s+(.+))?", re.I)


def extract_seatbelt_sandbox_mobileconfig_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".sb", ".sandbox"):
        for idx, line in enumerate(lines, 1):
            m = _SB_SEXP_RE.match(line)
            if m and (m.group(1) in ("version", "define", "import", "with-filter") or not anchors or idx - anchors[-1][0] >= 8):
                arg = _clean_ident(m.group(2) or f"L{idx}")
                anchors.append((idx, "func" if m.group(1) == "define" else "module", f"sb:{m.group(1)}_{arg}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "sb"), band)
    if ext in (".mobileconfig", ".entitlement"):
        for idx, line in enumerate(lines, 1):
            m = _PLIST_KEY_RE.match(line)
            if m and (m.group(1).startswith("Payload") or len(anchors) < 80):
                anchors.append((idx, "const", f"plist:{_clean_ident(m.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "plist"), band)
    if ext in (".coraza", ".crs", ".waf"):
        for idx, line in enumerate(lines, 1):
            m = _WAF_RE.match(line)
            if m:
                anchors.append((idx, "func", f"waf:{m.group(1)}_L{idx}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "waf"), band)
    return _apply_band(_build_from_anchors(lines, path, anchors, f"sec_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #799: SerenityOS Jakt, Ante, Zig ZIR, GLE, Yorick & Logo
# ---------------------------------------------------------------------------
_JAKT_RE = re.compile(
    r"^\s*(?:(?:public|private|restricted|extern|boxed|comptime|virtual|override|mut|raw)\s+)*"
    r"(class|struct|enum|trait|namespace|function|import|type)\s+([A-Za-z_]\w*)"
)
_ANTE_RE = re.compile(r"^\s*(type|trait|impl|effect|import|module)\s+([A-Za-z_]\w*)|^([a-z_]\w*)\s+[^=]*=")
_ZIR_RE = re.compile(r"^\s*(%\d+)\s*=\s*(decl_val|func|func_inferred|extended|struct_decl|enum_decl|union_decl|block|block_inline)\b")
_GLE_LOGO_RE = re.compile(r"^\s*(sub|begin|to|func|function|struct|extern)\s+([A-Za-z_][\w.-]*)", re.I)


def extract_jakt_ante_zir_gle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".jakt":
        for idx, line in enumerate(lines, 1):
            m = _JAKT_RE.match(line)
            if m:
                kw, nm = m.group(1), _clean_ident(m.group(2))
                kind = "class" if kw in ("class", "struct", "enum", "trait", "namespace") else ("import" if kw == "import" else "func")
                anchors.append((idx, kind, f"jakt:{kw}_{nm}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "jakt"), band)
    if ext == ".ante":
        for idx, line in enumerate(lines, 1):
            m = _ANTE_RE.match(line)
            if m:
                if m.group(1):
                    anchors.append((idx, "class" if m.group(1) in ("type", "trait", "impl", "effect") else "module", f"ante:{m.group(1)}_{_clean_ident(m.group(2))}", line.strip()))
                elif m.group(3):
                    anchors.append((idx, "func", f"ante:fn_{_clean_ident(m.group(3))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "ante"), band)
    if ext == ".zir":
        for idx, line in enumerate(lines, 1):
            m = _ZIR_RE.match(line)
            if m and len(anchors) < 120:
                anchors.append((idx, "func", f"zir:{m.group(2)}_{_clean_ident(m.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "zir"), band)
    for idx, line in enumerate(lines, 1):
        m = _GLE_LOGO_RE.match(line)
        if m:
            anchors.append((idx, "func", f"{ext[1:]}:{m.group(1).lower()}_{_clean_ident(m.group(2))}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, ext[1:]), band)


# ---------------------------------------------------------------------------
# #800: Fastlane, Rake/Gem/Guard, Snakemake/Nextflow & MLproject DSLs
# ---------------------------------------------------------------------------
_PIPE_RE = re.compile(
    r"^\s*(platform|lane|private_lane|before_all|after_all|error|desc|task|namespace|rule|checkpoint|process|workflow|def|class|group|guard|entry_points|services)\b"
    r"(?:\s+[:'\"]?([A-Za-z0-9_.:/-]+))?"
)


def extract_fastlane_rake_snake_mlproj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        m = _PIPE_RE.match(line)
        if m:
            kw = m.group(1)
            nm = _clean_ident(m.group(2) or f"L{idx}")
            anchors.append((idx, "module" if kw in ("platform", "namespace", "workflow", "class", "entry_points", "services") else "func", f"pipe:{kw}_{nm}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, f"pipe_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #801: Adobe XMP RDF, NASA SPICE Meta-Kernels, CCSDS KVN & SKOS/xCal
# ---------------------------------------------------------------------------
_XMP_TAG_RE = re.compile(r"^\s*<(?:(?:x|rdf|dc|xmp|photoshop|exif|tiff|crs|skos):)?(xmpmeta|RDF|Description|Concept|ConceptScheme|Collection|vcalendar|vevent|vcard)\b([^>]*)")
_SPICE_RE = re.compile(r"^\\begindata|^\\begintext|^\s*(KERNELS_TO_LOAD|PATH_VALUES|PATH_SYMBOLS|CCSDS_\w+|META_START|META_STOP|OBJECT_NAME|REF_FRAME|TIME_SYSTEM)\s*=")


def extract_xmp_spice_kvn_skos_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".tm", ".metakernel", ".kvn", ".ndm"):
        for idx, line in enumerate(lines, 1):
            st = line.strip()
            if st.startswith(("\\begindata", "\\begintext")):
                anchors.append((idx, "module", f"spice:{_clean_ident(st.lstrip(chr(92)))}_L{idx}", st))
                continue
            m = _SPICE_RE.match(line)
            if m and m.group(1):
                anchors.append((idx, "const", f"spice:{_clean_ident(m.group(1))}", st))
        return _apply_band(_build_from_anchors(lines, path, anchors, "spice"), band)
    for idx, line in enumerate(lines, 1):
        m = _XMP_TAG_RE.match(line)
        if m and len(anchors) < 100:
            attrs = m.group(2) or ""
            nm = re.search(r'\b(?:rdf:about|xmlns:[a-z]+)\s*=\s*"([^"]+)"', attrs)
            lbl = _clean_ident(nm.group(1).rsplit("#", 1)[-1].rsplit("/", 1)[-1] if nm and nm.group(1) else f"L{idx}")
            anchors.append((idx, "module", f"meta:{m.group(1)}_{lbl}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, f"meta_{ext[1:]}"), band)
