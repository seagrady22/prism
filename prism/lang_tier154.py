"""Prism Tier-154 polyglot skeleton extractors (752-756):
- #752: Visual Studio Polyglot MSBuild Projects (.pyproj/.njsproj/.esproj/.shproj/.dcproj/.dtproj/.rptproj/.dbproj/.ccproj/.nfproj/.ilproj)
- #753: Coco/R, ANTLR2, OCamlLex/Yacc & TableGen Grammars (.atg/.g2/.ocamllex/.ocamlyacc/.tablegen/.citrus)
- #754: HSPICE/Spectre/Liberty EDA & Silice/Balsa FPGA HDL (.hsp/.hspice/.spectre/.ltspice/.liberty/.silice/.balsa/.handelc/.xsvf)
- #755: Apple TBD Stubs, Metal MSL & Packer/Blaze Configs (.tbd/.msl/.pkrvars/.blazerc/.eslintignore/.prettierignore/.helmignore)
- #756: MD Force-Field Potentials & Quantum-Chemistry Decks (.eam/.meam/.reax/.tersoff/.nwchem/.psi4/.molpro/.gau/.dalton/.adf/.fleur)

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
    "extract_vs_polyglot_msbuild_proj_skeleton",
    "extract_cocor_atg_tablegen_grammar_skeleton",
    "extract_hspice_liberty_silice_eda_skeleton",
    "extract_apple_tbd_msl_pkrvars_cfg_skeleton",
    "extract_md_forcefield_qchem_deck_skeleton",
]

TIER154_SUFFIXES = (
    ".pyproj", ".njsproj", ".esproj", ".shproj", ".dcproj", ".dtproj", ".rptproj", ".dbproj", ".ccproj", ".nfproj", ".ilproj",
    ".atg", ".g2", ".ocamllex", ".ocamlyacc", ".tablegen", ".citrus",
    ".hsp", ".hspice", ".spectre", ".ltspice", ".liberty", ".silice", ".balsa", ".handelc", ".xsvf",
    ".tbd", ".msl", ".pkrvars", ".blazerc", ".eslintignore", ".prettierignore", ".helmignore",
    ".eam", ".meam", ".reax", ".tersoff", ".nwchem", ".psi4", ".molpro", ".gau", ".dalton", ".adf", ".fleur",
)


# ---------------------------------------------------------------------------
# #752: Visual Studio Polyglot MSBuild Projects (.pyproj/.njsproj/.esproj/.shproj/.dcproj/.dtproj/.rptproj/.dbproj/.ccproj/.nfproj/.ilproj)
# ---------------------------------------------------------------------------
_MSBUILD_TAG_RE = re.compile(
    r"<(Project|PropertyGroup|ItemGroup|Target|Import|ProjectExtensions|Choose|When|Otherwise|UsingTask|Compile|Content|Folder|ProjectReference|PackageReference|Reference|Interpreter|Configurations|Configuration)(?![A-Za-z0-9_-])([^>]*)>"
)
_MSBUILD_ATTR_RE = re.compile(r"""\b(?:Name|Include|Label|Project|Condition)\s*=\s*["']([^"']+)["']""")


def extract_vs_polyglot_msbuild_proj_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip().lstrip("\ufeff")
        if not s or s.startswith("<!--"):
            continue
        m = _MSBUILD_TAG_RE.search(s)
        if m:
            tag = m.group(1)
            ma = _MSBUILD_ATTR_RE.search(m.group(2))
            nm = _clean_ident(ma.group(1), tag) if ma else tag
            if tag in ("Compile", "Content", "Folder", "Reference") and len(anchors) > 40:
                continue
            kind = "module" if tag in ("Project", "PropertyGroup", "ItemGroup", "ProjectExtensions") else ("func" if tag in ("Target", "UsingTask") else "const")
            anchors.append((idx, kind, f"vsproj:{tag}_{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "vs_msbuild"), band)


# ---------------------------------------------------------------------------
# #753: Coco/R, ANTLR2, OCamlLex/Yacc & TableGen Grammars (.atg/.g2/.ocamllex/.ocamlyacc/.tablegen/.citrus)
# ---------------------------------------------------------------------------
_COCOR_SEC_RE = re.compile(
    r"^\s*(COMPILER|CHARACTERS|TOKENS|PRAGMAS|COMMENTS|IGNORE|PRODUCTIONS|END)\b\s*([A-Za-z0-9_.]*)"
)
_COCOR_PROD_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*(?:<[^>]*>)?\s*(?:\(\.\s*.*?\.\))?\s*=")
_TD_DECL_RE = re.compile(r"^\s*(class|def|defm|multiclass|defset|let|include|foreach)\s+([A-Za-z_][A-Za-z0-9_<>]*)")
_CITRUS_RE = re.compile(r"^\s*(grammar|rule|include)\s+([A-Za-z_][A-Za-z0-9_:]*)")


def extract_cocor_atg_tablegen_grammar_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".atg"):
        in_prods = False
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            if not s or s.startswith("//") or s.startswith("/*") or s.startswith("*"):
                continue
            ms = _COCOR_SEC_RE.match(line)
            if ms:
                kw = ms.group(1)
                if kw == "PRODUCTIONS":
                    in_prods = True
                elif kw == "END":
                    in_prods = False
                nm = _clean_ident(ms.group(2), kw) if ms.group(2) else kw
                anchors.append((idx, "module", f"cocor:{kw}_{nm}", s))
                continue
            mp = _COCOR_PROD_RE.match(line)
            if mp and not line[0].isspace():
                anchors.append((idx, "func" if in_prods else "const", f"cocor:{'prod' if in_prods else 'tok'}_{_clean_ident(mp.group(1))}", s))
    elif low.endswith(".tablegen"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("/*"):
                continue
            mt = _TD_DECL_RE.match(line)
            if mt:
                kw, nm = mt.group(1), _clean_ident(mt.group(2))
                anchors.append((idx, "class" if kw in ("class", "multiclass") else "func", f"td:{kw}_{nm}", s))
    elif low.endswith(".citrus"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            mc = _CITRUS_RE.match(line)
            if mc:
                anchors.append((idx, "class" if mc.group(1) == "grammar" else "func", f"citrus:{mc.group(1)}_{_clean_ident(mc.group(2))}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("(*"):
                continue
            mg = re.match(r"^(?:rule|let|and|%token|%start|%type|class|options|tokens|([A-Za-z_][A-Za-z0-9_]*)\s*:)\s*([A-Za-z0-9_]*)", line)
            if mg:
                nm = _clean_ident(mg.group(1) or mg.group(2) or s.split()[0], f"L{idx}")
                anchors.append((idx, "func", f"gram:{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "grammar_spec"), band)


# ---------------------------------------------------------------------------
# #754: HSPICE/Spectre/Liberty EDA & Silice/Balsa FPGA HDL (.hsp/.hspice/.spectre/.ltspice/.liberty/.silice/.balsa/.handelc/.xsvf)
# ---------------------------------------------------------------------------
_SPICE_DIR_RE = re.compile(
    r"^\s*\.(subckt|model|param|option|options|tran|ac|dc|op|meas|measure|include|lib|alter|func|global|ic|temp)\b\s*([A-Za-z0-9_.-]*)",
    re.I,
)
_SPECTRE_RE = re.compile(r"^\s*(subckt|model|parameters|simulator|include|section|ahdl_include|library)\s+([A-Za-z0-9_.-]+)", re.I)
_LIBERTY_RE = re.compile(r"^\s*(library|cell|pin|pg_pin|bus|ff|latch|timing|power|lu_table_template|operating_conditions)\s*\(\s*\"?([^\"\)]+)\"?\s*\)\s*\{")
_SILICE_RE = re.compile(r"^\s*(algorithm|circuitry|unit|group|subroutine|bitfield|import|append)\s+([A-Za-z_][A-Za-z0-9_]*)")
_BALSA_RE = re.compile(r"^\s*(import|type|constant|procedure|function)\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_hspice_liberty_silice_eda_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".liberty"):
        for idx, line in enumerate(lines, 1):
            ml = _LIBERTY_RE.match(line)
            if ml:
                kw, nm = ml.group(1), _clean_ident(ml.group(2))
                anchors.append((idx, "class" if kw in ("library", "cell") else "func", f"lib:{kw}_{nm}", line.strip()))
    elif low.endswith(".silice"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("/*"):
                continue
            ms = _SILICE_RE.match(line)
            if ms:
                kw, nm = ms.group(1), _clean_ident(ms.group(2))
                anchors.append((idx, "class" if kw in ("algorithm", "unit", "circuitry", "group") else "func", f"silice:{kw}_{nm}", s))
    elif low.endswith(".balsa"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("--"):
                continue
            mb = _BALSA_RE.match(line)
            if mb:
                anchors.append((idx, "func", f"balsa:{mb.group(1)}_{_clean_ident(mb.group(2))}", s))
    elif low.endswith(".spectre"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("*"):
                continue
            msp = _SPECTRE_RE.match(line)
            if msp:
                anchors.append((idx, "class" if msp.group(1).lower() in ("subckt", "library") else "const", f"spectre:{msp.group(1).lower()}_{_clean_ident(msp.group(2))}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("*"):
                continue
            md = _SPICE_DIR_RE.match(line)
            if md:
                kw = md.group(1).lower()
                nm = _clean_ident(md.group(2), kw) if md.group(2) else kw
                anchors.append((idx, "class" if kw == "subckt" else "const", f"spice:{kw}_{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "eda_hdl"), band)


# ---------------------------------------------------------------------------
# #755: Apple TBD Stubs, Metal MSL & Packer/Blaze Configs (.tbd/.msl/.pkrvars/.blazerc/.eslintignore/.prettierignore/.helmignore)
# ---------------------------------------------------------------------------
_TBD_KEY_RE = re.compile(r"^(?:---\s*!tapi-tbd\S*|([A-Za-z_][A-Za-z0-9_-]*)\s*:\s*(.*))$")
_MSL_FN_RE = re.compile(r"^\s*(?:(kernel|vertex|fragment|struct|class|namespace|constant)\s+([A-Za-z_][A-Za-z0-9_]*)|(?:inline\s+|static\s+)?[A-Za-z_][\w:<>*&\s]+\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*(?:const\s*)?\{)")
_PKR_ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*=")
_BLAZE_CMD_RE = re.compile(r"^(build|test|run|query|common|startup|fetch|coverage)(?::([A-Za-z0-9_-]+))?\s+")


def extract_apple_tbd_msl_pkrvars_cfg_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".tbd"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s.startswith("---"):
                anchors.append((idx, "module", f"tbd:doc_L{idx}", s))
                continue
            mt = _TBD_KEY_RE.match(line)
            if mt and mt.group(1):
                anchors.append((idx, "const", f"tbd:{_clean_ident(mt.group(1))}", s))
    elif low.endswith(".msl"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("/*") or s.startswith("*"):
                continue
            mm = _MSL_FN_RE.match(line)
            if mm:
                if mm.group(1):
                    kw, nm = mm.group(1), _clean_ident(mm.group(2))
                    anchors.append((idx, "class" if kw in ("struct", "class", "namespace") else "func", f"msl:{kw}_{nm}", s))
                elif mm.group(3) and mm.group(3) not in ("if", "for", "while", "switch"):
                    anchors.append((idx, "func", f"msl:fn_{_clean_ident(mm.group(3))}", s))
    elif low.endswith(".blazerc"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            mb = _BLAZE_CMD_RE.match(s)
            if mb:
                cfg = f"{mb.group(1)}_{mb.group(2)}" if mb.group(2) else mb.group(1)
                anchors.append((idx, "const", f"blaze:{_clean_ident(cfg)}", s))
    elif low.endswith(".pkrvars"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#") or s.startswith("//"):
                continue
            mp = _PKR_ASSIGN_RE.match(line)
            if mp:
                anchors.append((idx, "const", f"pkr:{_clean_ident(mp.group(1))}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if s.startswith("#") and len(s) > 3:
                anchors.append((idx, "module", f"ign:{_clean_ident(s.lstrip('# '), f'L{idx}')}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "apple_cfg"), band)


# ---------------------------------------------------------------------------
# #756: MD Force-Field Potentials & Quantum-Chemistry Decks (.eam/.meam/.reax/.tersoff/.nwchem/.psi4/.molpro/.gau/.dalton/.adf/.fleur)
# ---------------------------------------------------------------------------
_QCHEM_BLK_RE = re.compile(
    r"^\s*(start|title|memory|geometry|basis|dft|scf|mp2|ccsd|tddft|task|property|driver|molecule|set|energy|optimize|frequency|proc|memory,|geomtyp=|angstrom|\*\*[A-Z]+|\*[A-Z]+|%\w+|#p?\s+\S+)",
    re.I,
)
_FF_SEC_RE = re.compile(r"^\s*([A-Z][a-z]?(?:\s+[A-Z][a-z]?){0,2})\s+[-+]?\d")


def extract_md_forcefield_qchem_deck_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith((".eam", ".meam", ".reax", ".tersoff")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if idx <= 5:
                anchors.append((idx, "module", f"ff:hdr_L{idx}", s))
            elif low.endswith(".tersoff"):
                mf = _FF_SEC_RE.match(line)
                if mf:
                    anchors.append((idx, "const", f"ff:triple_{_clean_ident(mf.group(1))}", s))
            elif "!" in s and idx <= 60:
                desc = _clean_ident(s.split("!", 1)[1].strip(), f"L{idx}")
                anchors.append((idx, "const", f"reax:{desc}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#") and not s.lower().startswith("#p") and not low.endswith(".gau"):
                continue
            mq = _QCHEM_BLK_RE.match(line)
            if mq:
                tok = _clean_ident(mq.group(1).lstrip("*%#"), f"L{idx}")
                anchors.append((idx, "func", f"qchem:{tok}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "qchem_ff"), band)
