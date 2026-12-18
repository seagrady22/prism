"""Prism Tier-143 polyglot skeleton extractors (697-701 — CROSSING 700 UNIVERSAL LANGUAGES!!):
- #697: Logical Frameworks & Proof IR (Dedukti / LambdaPi / Abella / Beluga / Ott / Metamath2: .dedukti/.dk/.lambdapi/.lprolog/.abella/.beluga/.ott/.thm/.metamath/.mm2)
- #698: idTech4 MD5 Skeletal Assets & 2D Level Maps (.md5mesh/.md5anim/.md5camera/.ldtk/.ogmo)
- #699: AutoDock & Cheminformatics Structure Specs (.dpf/.gpf/.inchi/.ctab)
- #700 (700th LANGUAGE!): Audio Synth Preset & Sampler XML/ASCII (.aupreset/.h2p/.decentsampler/.xpm)
- #701: Hardware PLD / JTAG STAPL & Fuse-Map (.stapl/.bsd/.jed/.jedec/.cupl/.pld/.abel/.abl/.tt2)

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    apply_band as _apply_band,
    build_from_anchors as _build_from_anchors,
    clean_ident as _clean_ident,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_compact as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_proof_dedukti_lambdapi_ott_skeleton",
    "extract_idtech_md5_ldtk_level_skeleton",
    "extract_autodock_dpf_inchi_ctab_skeleton",
    "extract_audio_aupreset_h2p_sampler_skeleton",
    "extract_pld_stapl_bsdl_jedec_cupl_skeleton",
]

TIER143_SUFFIXES = (
    ".dedukti", ".dk", ".lambdapi", ".lprolog", ".abella", ".beluga", ".ott", ".thm", ".metamath", ".mm2",
    ".md5mesh", ".md5anim", ".md5camera", ".ldtk", ".ogmo",
    ".dpf", ".gpf", ".inchi", ".ctab",
    ".aupreset", ".h2p", ".decentsampler", ".xpm",
    ".stapl", ".bsd", ".jed", ".jedec", ".cupl", ".pld", ".abel", ".abl", ".tt2",
)


# ---------------------------------------------------------------------------
# #697: Logical Frameworks & Proof IR (Dedukti / LambdaPi / Abella / Beluga / Ott / Metamath2)
# ---------------------------------------------------------------------------
_PROOF_IMP_RE = re.compile(
    r"^\s*(?:require(?:\s+open)?|open|import|Import|Specification|module|sig|accum_sig|accumulate|#NAME|#REQUIRE|\$\[\s*[^\]]+\s*\$\])\b"
)
_PROOF_DECL_RE = re.compile(
    r"^\s*(?:(?:opaque|private|protected|injective|constant|sequential|commutative|associative|inductive|coinductive)\s+)*"
    r"(symbol|rule|type|theorem|Theorem|Define|CoDefine|Query|Split|rec|mlam|schema|LF|stratified|def|thm|axiom|kind|metavar|indexvar|grammar|defns|funs|substitutions|freevars|subrules|embed|parsing|hom|notation|builtin)\s+"
    r"([A-Za-z_][A-Za-z0-9_'.-]*)",
)
_DEDUKTI_TYPING_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_']*)\s*(?::|:=|-->)")
_METAMATH_STMT_RE = re.compile(r"^\s*([A-Za-z0-9_.-]+)\s+\$([apef])\b")


def extract_proof_dedukti_lambdapi_ott_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("//", "--", "%", "(;", "(*", "$(")):
            continue
        if _PROOF_IMP_RE.match(st):
            anchors.append((i, "imports", f"proof:imp_L{i}", st))
            continue
        m = _PROOF_DECL_RE.match(st)
        if m:
            kw, name = m.group(1), _clean_ident(m.group(2))
            kind = "func" if kw.lower() in ("theorem", "thm", "def", "rec", "rule", "define", "codefine") else "class"
            anchors.append((i, kind, f"proof:{kw.lower()}_{name}", st))
            continue
        m2 = _METAMATH_STMT_RE.match(st)
        if m2:
            name, tag = _clean_ident(m2.group(1)), m2.group(2)
            kind = "func" if tag in ("p", "a") else "const"
            anchors.append((i, kind, f"proof:mm_{tag}_{name}", st))
            continue
        m3 = _DEDUKTI_TYPING_RE.match(ln)
        if m3:
            name = _clean_ident(m3.group(1))
            if name not in ("in", "of", "let", "end", "and", "or"):
                anchors.append((i, "func", f"proof:sym_{name}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "proof_ir"), band)


# ---------------------------------------------------------------------------
# #698: idTech4 MD5 Skeletal Assets & 2D Level Maps (.md5mesh/.md5anim/.md5camera/.ldtk/.ogmo)
# ---------------------------------------------------------------------------
_MD5_HDR_RE = re.compile(r"^\s*(MD5Version|commandline|numJoints|numMeshes|numFrames|frameRate|numAnimatedComponents|numCuts)\b")
_MD5_BLK_RE = re.compile(r"^\s*(joints|mesh|hierarchy|bounds|baseframe|frame|cuts|camera)\s*([0-9]*)\s*\{")
_LDTK_KEY_RE = re.compile(r'^\s*"(defs|levels|layers|tilesets|entities|enums|layerInstances|entityInstances|identifier|__identifier|worldGridWidth|projectName|ogmoVersion|values)"\s*:')


def extract_idtech_md5_ldtk_level_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith("//"):
            continue
        m = _MD5_BLK_RE.match(st)
        if m:
            sec, idx = m.group(1), m.group(2)
            label = f"md5:{sec}_{idx}" if idx else f"md5:{sec}"
            anchors.append((i, "class", label, st))
            continue
        if _MD5_HDR_RE.match(st):
            kw = _clean_ident(st.split()[0])
            anchors.append((i, "imports", f"md5:hdr_{kw}", st))
            continue
        m2 = _LDTK_KEY_RE.match(ln)
        if m2:
            key = _clean_ident(m2.group(1))
            # Avoid anchoring deeply nested per-tile fields; keep indent <= 8 spaces
            if len(ln) - len(ln.lstrip(" \t")) <= 8:
                anchors.append((i, "class", f"lvl:{key}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "md5_level"), band)


# ---------------------------------------------------------------------------
# #699: AutoDock & Cheminformatics Structure Specs (.dpf/.gpf/.inchi/.ctab)
# ---------------------------------------------------------------------------
_AUTODOCK_IMP_RE = re.compile(r"^\s*(autodock_parameter_version|receptor|ligand_types|receptor_types|fld|map|elecmap|desolvmap|move|gridfld|npts|spacing|gridcenter)\b")
_AUTODOCK_RUN_RE = re.compile(r"^\s*(ga_run|do_local_only|do_global_only|simanneal|epdb|analysis|set_ga|set_sw1|set_psw1|unbound_model|rmstol|smooth|dielectric|seed)\b")
_INCHI_RE = re.compile(r"^\s*(InChI=|InChIKey=|AuxInfo=|M\s+V30\s+BEGIN\s+[A-Z]+|M\s+END|\$\$\$\$)")


def extract_autodock_dpf_inchi_ctab_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith("#"):
            continue
        m = _AUTODOCK_IMP_RE.match(st)
        if m:
            anchors.append((i, "imports", f"chem:{_clean_ident(m.group(1))}", st))
            continue
        m2 = _AUTODOCK_RUN_RE.match(st)
        if m2:
            anchors.append((i, "func", f"chem:{_clean_ident(m2.group(1))}", st))
            continue
        m3 = _INCHI_RE.match(st)
        if m3:
            tok = _clean_ident(m3.group(1))
            anchors.append((i, "class", f"chem:{tok}", st))
            continue
        if i == 4 and ("V2000" in st or "V3000" in st):
            anchors.append((1, "class", "chem:ctab_counts", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "cheminfo"), band)


# ---------------------------------------------------------------------------
# #700 (700th LANGUAGE!): Audio Synth Preset & Sampler (.aupreset/.h2p/.decentsampler/.xpm)
# ---------------------------------------------------------------------------
_H2P_SEC_RE = re.compile(r"^\s*#(cm|AM|Meta|Info|VCO|VCF|VCA|ENV|LFO|FX|MOD|ARP|SEQ|[A-Za-z][A-Za-z0-9_ -]{1,36})\b")
_AU_XML_RE = re.compile(
    r"^\s*<(?:(plist|dict|DecentSampler|groups|group|sample|effects|effect|ui|tab|control|labeled-knob|midi|modulators|Program|Instrument|Layers|Layer)\b[^>]*>|key>([^<]{1,48})</key>)",
    re.IGNORECASE,
)
_XPM_DECL_RE = re.compile(r"^\s*(?:static\s+)?(?:const\s+)?char\s*\*\s*([A-Za-z_][A-Za-z0-9_]*)\s*\[\s*\]")


def extract_audio_aupreset_h2p_sampler_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("/*", "//", "<!--")):
            continue
        m = _AU_XML_RE.match(st)
        if m:
            if m.group(2):
                anchors.append((i, "const", f"aud:key_{_clean_ident(m.group(2))}", st))
            else:
                tag = m.group(1)
                nm = re.search(r'\b(?:name|path|type|label)="([^"]{1,40})"', st)
                lbl = f"aud:{tag.lower()}_{_clean_ident(nm.group(1))}" if nm else f"aud:{tag.lower()}"
                anchors.append((i, "class", lbl, st))
            continue
        m2 = _H2P_SEC_RE.match(st)
        if m2:
            anchors.append((i, "class", f"aud:h2p_{_clean_ident(m2.group(1))}", st))
            continue
        m3 = _XPM_DECL_RE.match(st)
        if m3:
            anchors.append((i, "const", f"xpm:{_clean_ident(m3.group(1))}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "audio_preset"), band)


# ---------------------------------------------------------------------------
# #701: Hardware PLD / JTAG STAPL & Fuse-Map (.stapl/.bsd/.jed/.jedec/.cupl/.pld/.abel/.abl/.tt2)
# ---------------------------------------------------------------------------
_PLD_HDR_RE = re.compile(
    r"^\s*(?:Name|PartNo|Date|Revision|Designer|Company|Assembly|Location|Device|MODULE|TITLE|INCLUDE|USE|PACKAGE|LIBRARY|NOTE|CRC)\b",
    re.IGNORECASE,
)
_STAPL_DECL_RE = re.compile(
    r"^\s*(ACTION|PROCEDURE|BOOLEAN|INTEGER|entity|attribute|generic|port|constant|PIN|NODE|FIELD|TABLE|SEQUENCE|EQUATIONS|TRUTH_TABLE|STATE_DIAGRAM|TEST_VECTORS|DECLARATIONS)\s+([A-Za-z_][A-Za-z0-9_.\[\]]*)?",
    re.IGNORECASE,
)
_JEDEC_FIELD_RE = re.compile(r"^\s*\*?\s*(QF|QP|QV|G|F|L|C|N|V|NOTE|DEVICE|STX|ETX)([0-9A-Za-z_]*)\b")


def extract_pld_stapl_bsdl_jedec_cupl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    is_jed = path.lower().endswith((".jed", ".jedec"))
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("--", "//", "/*", "REM ")):
            continue
        if is_jed:
            mj = _JEDEC_FIELD_RE.match(st)
            if mj:
                tag, arg = mj.group(1), mj.group(2)[:24]
                if tag in ("QF", "QP", "L", "C", "N", "V", "NOTE", "DEVICE", "G", "F"):
                    anchors.append((i, "const" if tag in ("L", "V", "C") else "imports", f"jed:{tag}_{_clean_ident(arg, str(i))}", st))
            continue
        m = _STAPL_DECL_RE.match(st)
        if m:
            kw = m.group(1).lower()
            nm = _clean_ident(m.group(2) or f"L{i}")
            kind = "func" if kw in ("action", "procedure", "equations", "sequence") else "class"
            anchors.append((i, kind, f"pld:{kw}_{nm}", st))
            continue
        if _PLD_HDR_RE.match(st):
            kw = _clean_ident(st.split()[0].lower())
            anchors.append((i, "imports", f"pld:hdr_{kw}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "pld_jtag"), band)
