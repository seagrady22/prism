"""Prism Tier-153 MILESTONE polyglot skeleton extractors (747-751 — CROSSING 750+ UNIVERSAL LANGUAGES!!):
- #747: Functional & Python HDL / SPARK Verification (.amaranth/.nmigen/.migen/.myhdl/.clash/.lava/.hardcaml/.spark)
- #748: Ur/Web, ECLiPSe/HPCC ECL, DLV & Research FP/Logic (.ur/.urs/.ecl/.dlv/.links/.pakcs/.frank/.alice)
- #749: Godot GDNative / GameMaker / Haxe Shader & Retro (.gdnlib/.gdns/.escn/.yyp/.hxsl/.as3/.monkey/.monkey2/.cerberus)
- #750: WebRPC/WAPC IDL, HL7 CDA/FHIR, SCAP OCIL & Graph Specs (.ridl/.widl/.xidl/.cda/.fhir/.ocil/.oas/.edql/.cyjs/.sioc/.xpath)
- #751: Plan 9 mk, Ammonite, Jake/Mage, XState & Alt Systems (.mkfile/.gnumakefile/.amm/.jake/.fake/.mage/.xstate/.nickel/.hare/.ponyc/.cone/.c3t)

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
    "extract_pyhdl_clash_hardcaml_spark_skeleton",
    "extract_urweb_ecl_dlv_links_logic_skeleton",
    "extract_godot_gdn_yyp_hxsl_game_skeleton",
    "extract_ridl_widl_cda_ocil_idl_xml_skeleton",
    "extract_mkfile_amm_jake_xstate_build_skeleton",
]

TIER153_SUFFIXES = (
    ".amaranth", ".nmigen", ".migen", ".myhdl", ".clash", ".lava", ".hardcaml", ".spark",
    ".ur", ".urs", ".ecl", ".dlv", ".links", ".pakcs", ".frank", ".alice",
    ".gdnlib", ".gdns", ".escn", ".yyp", ".hxsl", ".as3", ".monkey", ".monkey2", ".cerberus",
    ".ridl", ".widl", ".xidl", ".cda", ".fhir", ".ocil", ".oas", ".edql", ".cyjs", ".sioc", ".xpath",
    ".mkfile", ".gnumakefile", ".amm", ".jake", ".fake", ".mage", ".xstate", ".nickel", ".hare", ".ponyc", ".cone", ".c3t",
)


# ---------------------------------------------------------------------------
# #747: Functional & Python HDL / SPARK Verification (.amaranth/.nmigen/.migen/.myhdl/.clash/.lava/.hardcaml/.spark)
# ---------------------------------------------------------------------------
_PYHDL_RE = re.compile(r"^\s*(class|def)\s+([A-Za-z_][A-Za-z0-9_]*)")
_CLASH_RE = re.compile(r"^(module|data|newtype|type|class|instance|let)\s+([A-Za-z_][A-Za-z0-9_'.]*)")
_SPARK_RE = re.compile(r"^\s*(package(?:\s+body)?|procedure|function|task(?:\s+body)?|type|subtype)\s+([A-Za-z_][A-Za-z0-9_.]*)", re.I)


def extract_pyhdl_clash_hardcaml_spark_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".spark"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("--"):
                continue
            ms = _SPARK_RE.match(line)
            if ms:
                kw = re.sub(r"\s+", "_", ms.group(1).lower())
                anchors.append((idx, "module" if "package" in kw else ("class" if "type" in kw else "func"), f"spark:{kw}_{_clean_ident(ms.group(2))}", s))
    elif low.endswith((".clash", ".lava", ".hardcaml")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("--") or s.startswith("(*"):
                continue
            mc = _CLASH_RE.match(line)
            if mc:
                kw, nm = mc.group(1), _clean_ident(mc.group(2))
                anchors.append((idx, "module" if kw == "module" else ("class" if kw in ("data", "newtype", "type", "class", "instance") else "func"), f"hdl:{kw}_{nm}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            mp = _PYHDL_RE.match(line)
            if mp:
                anchors.append((idx, "class" if mp.group(1) == "class" else "func", f"pyhdl:{_clean_ident(mp.group(2))}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "func_hdl"), band)


# ---------------------------------------------------------------------------
# #748: Ur/Web, ECLiPSe/HPCC ECL, DLV & Research FP/Logic (.ur/.urs/.urp/.ecl/.dlv/.links/.pakcs/.frank/.alice)
# ---------------------------------------------------------------------------
_UR_DECL_RE = re.compile(
    r"^\s*(structure|signature|functor|datatype|con|type|class|val|fun|table|sequence|cookie|style|task|policy|open)\s+([A-Za-z_][A-Za-z0-9_']*)"
)
_URP_KEY_RE = re.compile(r"^(library|rewrite|database|sql|prefix|safeGet|allow|script|exe|debug|profile|file)\b(.*)$")
_ECL_DECL_RE = re.compile(
    r"^\s*(?:EXPORT\s+|SHARED\s+|LOCAL\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*(?:\([^)]*\))?\s*:=\s*(RECORD|MODULE|FUNCTION|MACRO|TRANSFORM|SERVICE|INTERFACE|DATASET|PROJECT|JOIN|TABLE|OUTPUT)\b",
    re.I,
)
_ECL_SHORT_RE = re.compile(r"^\s*(EXPORT|SHARED|LOCAL)\s+([A-Za-z_][A-Za-z0-9_]*)\b", re.I)
_LOGIC_PRED_RE = re.compile(r"^([a-z][A-Za-z0-9_]*)\s*(?:\([^)]*\))?\s*(?::--|:-|-->)")
_LINKS_DECL_RE = re.compile(r"^\s*(typename|fun|sig|module|op|infix[lr]?|alien)\s+([A-Za-z_][A-Za-z0-9_']*)")


def extract_urweb_ecl_dlv_links_logic_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".urp"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            mu = _URP_KEY_RE.match(s)
            if mu:
                tok = mu.group(2).strip().split()[0] if mu.group(2).strip() else mu.group(1)
                anchors.append((idx, "const", f"urp:{mu.group(1)}_{_clean_ident(tok)}", s))
    elif low.endswith(".ecl"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("/*") or s.startswith("%"):
                continue
            me = _ECL_DECL_RE.match(line)
            if me:
                nm, kw = _clean_ident(me.group(1)), me.group(2).lower()
                kind = "class" if kw in ("record", "module", "interface", "service") else "func"
                anchors.append((idx, kind, f"ecl:{kw}_{nm}", s))
                continue
            ms = _ECL_SHORT_RE.match(line)
            if ms:
                anchors.append((idx, "func", f"ecl:{ms.group(1).lower()}_{_clean_ident(ms.group(2))}", s))
                continue
            mp = _LOGIC_PRED_RE.match(line)
            if mp:
                anchors.append((idx, "func", f"ecl:pred_{_clean_ident(mp.group(1))}", s))
    elif low.endswith(".links"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            ml = _LINKS_DECL_RE.match(line)
            if ml:
                kw, nm = ml.group(1), _clean_ident(ml.group(2))
                anchors.append((idx, "class" if kw in ("typename", "module") else "func", f"links:{kw}_{nm}", s))
    elif low.endswith(".dlv"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("%"):
                continue
            mp = _LOGIC_PRED_RE.match(line)
            if mp:
                anchors.append((idx, "func", f"dlv:{_clean_ident(mp.group(1))}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("(*") or s.startswith("--"):
                continue
            mu = _UR_DECL_RE.match(line)
            if mu:
                kw, nm = mu.group(1), _clean_ident(mu.group(2))
                kind = "class" if kw in ("structure", "signature", "functor", "datatype", "class", "table") else "func"
                anchors.append((idx, kind, f"ur:{kw}_{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "ur_ecl_logic"), band)


# ---------------------------------------------------------------------------
# #749: Godot GDNative / GameMaker / Haxe Shader & Retro (.gdnlib/.gdns/.escn/.yyp/.hxsl/.as3/.monkey/.monkey2/.cerberus)
# ---------------------------------------------------------------------------
_GD_SEC_RE = re.compile(r"^\[([A-Za-z0-9_]+)(?:\s+([^\]]+))?\]")
_GD_NAME_RE = re.compile(r"""\b(?:name|id|path)\s*=\s*"([^"]+)" """)
_YYP_NAME_RE = re.compile(r'^\s*"(resources|Folders|RoomOrderNodes|TextureGroups|AudioGroups|IncludedFiles|Configs|name)"\s*:\s*(.*)$')
_HXSL_RE = re.compile(r"^\s*(?:(?:public|private|static|override|inline)\s+)*(package|class|interface|function|var|const|@global|@param|@input|@output)\s+([A-Za-z_][A-Za-z0-9_.]*)")


def extract_godot_gdn_yyp_hxsl_game_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith((".gdnlib", ".gdns", ".escn")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith(";"):
                continue
            mg = _GD_SEC_RE.match(s)
            if mg:
                sec = mg.group(1)
                attrs = mg.group(2) or ""
                mn = re.search(r'\b(?:name|id)\s*=\s*"([^"]+)"', attrs)
                nm = _clean_ident(mn.group(1), sec) if mn else sec
                anchors.append((idx, "class" if sec in ("node", "resource", "general") else "module", f"godot:{sec}_{nm}", s))
    elif low.endswith(".yyp"):
        for idx, line in enumerate(lines, 1):
            my = _YYP_NAME_RE.match(line)
            if my:
                k = my.group(1)
                v = my.group(2).strip().strip('",')
                nm = _clean_ident(v, k) if k == "name" and v else k
                anchors.append((idx, "module" if k != "name" else "const", f"yyp:{k}_{nm}", line.strip()))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("/*") or s.startswith("'"):
                continue
            mh = _HXSL_RE.match(line)
            if mh:
                kw, nm = mh.group(1).lstrip("@"), _clean_ident(mh.group(2))
                kind = "class" if kw in ("class", "interface") else ("module" if kw == "package" else "func")
                anchors.append((idx, kind, f"game:{kw}_{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "game_asset"), band)


# ---------------------------------------------------------------------------
# #750: WebRPC/WAPC IDL, HL7 CDA/FHIR, SCAP OCIL & Graph Specs (.ridl/.widl/.xidl/.cda/.fhir/.ocil/.oas/.edql/.cyjs/.sioc/.xpath)
# ---------------------------------------------------------------------------
_RIDL_RE = re.compile(
    r"^\s*(webrpc|name|version|import|enum|struct|message|service|interface|type|role|namespace|union|error)\s+([A-Za-z_][A-Za-z0-9_.:-]*)"
)
_RIDL_RPC_RE = re.compile(r"^\s*-\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_XML_STD_RE = re.compile(
    r"<(?:[A-Za-z0-9_]+:)?(ClinicalDocument|component|section|entry|observation|procedure|questionnaire|question|test_action|result|Bundle|Patient|Observation|StructureDefinition|Resource)(?![A-Za-z0-9_-])([^>]*)>"
)
_XML_ID_RE = re.compile(r"""\b(?:id|code|name|title|root)\s*=\s*["']([^"']+)["']""", re.I)


def extract_ridl_widl_cda_ocil_idl_xml_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith((".cda", ".ocil", ".fhir", ".sioc")):
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            mx = _XML_STD_RE.search(s)
            if mx:
                tag = mx.group(1)
                ma = _XML_ID_RE.search(mx.group(2))
                nm = _clean_ident(ma.group(1), tag) if ma else tag
                anchors.append((idx, "class" if tag in ("ClinicalDocument", "Bundle", "StructureDefinition") else "func", f"std:{tag}_{nm}", s))
    elif low.endswith((".ridl", ".widl", ".xidl")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#") or s.startswith("//") or s.startswith("/*"):
                continue
            mr = _RIDL_RE.match(line)
            if mr:
                kw, nm = mr.group(1), _clean_ident(mr.group(2))
                kind = "class" if kw in ("struct", "enum", "service", "interface", "message", "type", "union") else "module"
                anchors.append((idx, kind, f"idl:{kw}_{nm}", s))
                continue
            mp = _RIDL_RPC_RE.match(line)
            if mp:
                anchors.append((idx, "func", f"idl:rpc_{_clean_ident(mp.group(1))}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            mk = re.match(r'^\s{0,4}"?([A-Za-z_][A-Za-z0-9_.-]*)"?\s*:', line)
            if mk:
                anchors.append((idx, "const", f"spec:{_clean_ident(mk.group(1))}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "idl_std"), band)


# ---------------------------------------------------------------------------
# #751: Plan 9 mk, Ammonite, Jake/Mage, XState & Alt Systems
# ---------------------------------------------------------------------------
_MK_RULE_RE = re.compile(r"^([A-Za-z0-9_.$%/+-]+(?:\s+[A-Za-z0-9_.$%/+-]+)*)\s*:(?!:)")
_MK_VAR_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=")
_AMM_DEF_RE = re.compile(r"^\s*(?:@[A-Za-z0-9_.()]+\s+)*(def|val|object|class|trait|case\s+class|import\s+\$ivy|import\s+\$file)\s+([A-Za-z0-9_.$`-]+)")
_JAKE_RE = re.compile(r"""^\s*(?:desc|task|namespace|rule|directory|file)\s*\(\s*['"]([^'"]+)['"]""")
_HARE_RE = re.compile(r"^\s*(?:export\s+)?(type|fn|def|let|const|use|@test\s+fn)\s+([A-Za-z_][A-Za-z0-9_:]*)")
_PONY_RE = re.compile(r"^\s*(actor|class|struct|primitive|trait|interface|type|fun|be|new)\s+(?:(?:box|ref|val|iso|trn|tag)\s+)?([A-Za-z_][A-Za-z0-9_]*)")


def extract_mkfile_amm_jake_xstate_build_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith((".mkfile", ".gnumakefile")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#") or line[0].isspace():
                continue
            mr = _MK_RULE_RE.match(line)
            if mr and not s.startswith("<"):
                anchors.append((idx, "func", f"mk:target_{_clean_ident(mr.group(1).split()[0])}", s))
                continue
            mv = _MK_VAR_RE.match(line)
            if mv:
                anchors.append((idx, "const", f"mk:var_{_clean_ident(mv.group(1))}", s))
    elif low.endswith(".amm"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//"):
                continue
            ma = _AMM_DEF_RE.match(line)
            if ma:
                kw = re.sub(r"\s+", "_", ma.group(1))
                nm = _clean_ident(ma.group(2))
                kind = "class" if kw in ("object", "class", "trait", "case_class") else ("func" if kw == "def" else "const")
                anchors.append((idx, kind, f"amm:{kw}_{nm}", s))
    elif low.endswith((".jake", ".fake")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//"):
                continue
            mj = _JAKE_RE.match(line)
            if mj:
                anchors.append((idx, "func", f"task:{_clean_ident(mj.group(1))}", s))
    elif low.endswith(".ponyc"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//"):
                continue
            mp = _PONY_RE.match(line)
            if mp:
                kw, nm = mp.group(1), _clean_ident(mp.group(2))
                anchors.append((idx, "class" if kw in ("actor", "class", "struct", "primitive", "trait", "interface") else "func", f"pony:{kw}_{nm}", s))
    elif low.endswith((".hare", ".cone", ".c3t", ".mage")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//"):
                continue
            mh = _HARE_RE.match(line)
            if mh:
                kw = re.sub(r"\s+", "_", mh.group(1).lstrip("@"))
                anchors.append((idx, "class" if kw == "type" else "func", f"sys:{kw}_{_clean_ident(mh.group(2))}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#") or s.startswith("//"):
                continue
            mk = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_-]*)\s*[:=]", line)
            if mk:
                anchors.append((idx, "const", f"cfg:{_clean_ident(mk.group(1))}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "build_sys"), band)
