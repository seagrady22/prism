"""Prism Tier-182 zero-dependency skeleton extractors (#892-#896 -> 896 Universal Languages, Prism v22.9):
1. GitHub CodeQL & OSQuery Security Query DSLs (.ql/.qll/.qls/.qlref/.qhelp/.qlpack/.osq, #892)
2. Beckhoff TwinCAT 3 & PLCopen IEC 61131-3 XML (.tcpou/.tcgvl/.tcdut/.tcitf/.tcio/.tcapp/.tcproj/.tsproj/.plcxml/.tcvis/.tcmethod/.tcprop/.tcact/.tcglobal/.tcget/.tcset/.tctto, #893)
3. FreeFEM++, Code_Aster, CalculiX, CoCoA5, Magma & Macaulay2 FEM/CAS (.edp/.idp/.comm/.cpkg5/.cpkg/.mgm/.cgx/.ccx/.ufl/.macaulay2/.tst/.input/.freefem/.calculix/.aster/.cocoa, #894)
4. Blizzard JASS / vJASS / WurstScript / SC2 Galaxy / Minecraft Bolt & Trident (.jass/.vjass/.zinc/.wurst/.galaxy/.bolt/.tdn/.nbtdoc/.sqs/.sc2bank/.trident/.byond, #895)
5. GHC C-- (.cmm), Kind2 (.kind/.kind2), Frege (.fr), Logica (.logica), MalloySQL & Core Erlang (.malloysql/.core/.hcr/.flambda/.minizinc/.ballerina/.kics2, #896)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "CODEQL_OSQUERY_SUFFIXES",
    "TWINCAT_PLCOPEN_SUFFIXES",
    "FREEFEM_CAS_SUFFIXES",
    "JASS_WURST_GAME_SUFFIXES",
    "CMM_KIND_FREGE_LOGICA_SUFFIXES",
    "extract_codeql_osquery_skeleton",
    "extract_twincat_plcopen_skeleton",
    "extract_freefem_cas_skeleton",
    "extract_jass_wurst_game_skeleton",
    "extract_cmm_kind_frege_logica_skeleton",
]

CODEQL_OSQUERY_SUFFIXES: frozenset[str] = frozenset({
    ".ql", ".qll", ".qls", ".qlref", ".qhelp", ".qlpack", ".osq",
})

TWINCAT_PLCOPEN_SUFFIXES: frozenset[str] = frozenset({
    ".tcpou", ".tcgvl", ".tcdut", ".tcitf", ".tcio", ".tcapp", ".tcproj", ".tsproj",
    ".plcxml", ".tcvis", ".tcmethod", ".tcprop", ".tcact", ".tcglobal", ".tcget", ".tcset", ".tctto",
})

FREEFEM_CAS_SUFFIXES: frozenset[str] = frozenset({
    ".edp", ".idp", ".comm", ".cpkg5", ".cpkg", ".mgm", ".cgx", ".ccx",
    ".ufl", ".macaulay2", ".tst", ".input", ".freefem", ".calculix", ".aster", ".cocoa",
})

JASS_WURST_GAME_SUFFIXES: frozenset[str] = frozenset({
    ".jass", ".vjass", ".zinc", ".wurst", ".galaxy", ".bolt", ".tdn",
    ".nbtdoc", ".sqs", ".sc2bank", ".trident", ".byond",
})

CMM_KIND_FREGE_LOGICA_SUFFIXES: frozenset[str] = frozenset({
    ".cmm", ".kind", ".kind2", ".fr", ".logica", ".malloysql", ".core",
    ".hcr", ".flambda", ".minizinc", ".ballerina", ".kics2",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, pfx: str, band: str | None, max_chunk: int = 160) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    evs: list[SkeletonEvent] = []
    cur, idx = 1, 1
    while cur <= n:
        end = min(n, cur + max_chunk - 1)
        sig = next((lines[k - 1] for k in range(cur, end + 1) if lines[k - 1].strip()), f"{pfx} part {idx}")
        evs.append(_make_ev(lines, path, "block", f"{pfx}:part_{idx}", cur, end, sig, band))
        cur, idx = end + 1, idx + 1
    return tuple(evs)


def _emit_anchored(
    lines: list[str],
    path: str,
    pfx: str,
    band: str | None,
    anchors: list[tuple[int, str, str, str]],
) -> tuple[SkeletonEvent, ...]:
    if not anchors:
        return _chunk_fallback(lines, path, pfx, band)
    n = len(lines)
    evs: list[SkeletonEvent] = []
    seen: dict[str, int] = {}

    def _uniq(base: str) -> str:
        c = seen.get(base, 0) + 1
        seen[base] = c
        return base if c == 1 else f"{base}_{c}"

    if anchors[0][0] > 1:
        end_h = anchors[0][0] - 1
        while end_h > 1 and not lines[end_h - 1].strip():
            end_h -= 1
        if any(lines[k - 1].strip() for k in range(1, end_h + 1)):
            sub, part = 1, 1
            while sub <= end_h:
                sub_e = min(end_h, sub + 240 - 1)
                sig = next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), f"{pfx} header")
                eid = _uniq(f"{pfx}:header" if part == 1 else f"{pfx}:header_p{part}")
                evs.append(_make_ev(lines, path, "imports" if part == 1 else "block", eid, sub, sub_e, sig, band))
                sub, part = sub_e + 1, part + 1

    for i, (start, kind, name, sig) in enumerate(anchors):
        end = (anchors[i + 1][0] - 1) if (i + 1 < len(anchors)) else n
        while end > start and not lines[end - 1].strip():
            end -= 1
        if end - start + 1 > 420:
            sub, part = start, 1
            while sub <= end:
                sub_e = min(end, sub + 240 - 1)
                eid = _uniq(f"{pfx}:{name}" if part == 1 else f"{pfx}:{name}_p{part}")
                ssig = sig if part == 1 else next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), sig)
                evs.append(_make_ev(lines, path, kind if part == 1 else "block", eid, sub, sub_e, ssig, band))
                sub, part = sub_e + 1, part + 1
        else:
            evs.append(_make_ev(lines, path, kind, _uniq(f"{pfx}:{name}"), start, end, sig, band))
    return tuple(evs)


# ---------------------------------------------------------------------------
# 1. GitHub CodeQL & OSQuery Security Query DSLs (.ql/.qll/.qls/.qhelp/.osq) (#892)
# ---------------------------------------------------------------------------
_QL_IMPORT_RX = re.compile(r"^\s*(?:private\s+|deprecated\s+)?import\s+([A-Za-z0-9_.*]+)")
_QL_MOD_CLS_RX = re.compile(
    r"^\s*(?:(?:abstract|cached|final|private|deprecated|signature|overlay\[[^\]]*\])\s+)*"
    r"(module|class|newtype|algebraic)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_QL_PRED_RX = re.compile(
    r"^\s*(?:(?:private|deprecated|cached|bindingset\[[^\]]*\]|pragma\[[^\]]*\]|override|final|language\[[^\]]*\]|query)\s+)*"
    r"(?:predicate|[A-Za-z_][A-Za-z0-9_:.<>]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
_QL_FROM_SEL_RX = re.compile(r"^\s*(from|select)\b")
_QHELP_TAG_RX = re.compile(r"^\s*<(qhelp|overview|recommendation|example|references|section)\b([^>]*)")
_QLS_YAML_RX = re.compile(r"^-\s*(description|queries|qlpack|import|include|exclude)\s*:\s*(.*)$")
_OSQ_RX = re.compile(r"^\s*(SELECT|WITH|CREATE\s+VIEW|ATTACH)\b", re.I)


def extract_codeql_osquery_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ql"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    if ext == "qhelp":
        for idx, line in enumerate(lines, 1):
            m = _QHELP_TAG_RX.match(line)
            if m:
                tag = m.group(1)
                anchors.append((idx, "doc" if tag in {"overview", "recommendation"} else "block", f"{tag}_L{idx}", line))
        return _emit_anchored(lines, path, ext, b, anchors)
    if ext in {"qls", "qlpack"}:
        for idx, line in enumerate(lines, 1):
            m = _QLS_YAML_RX.match(line.strip())
            if m:
                anchors.append((idx, "const", _slug(f"{m.group(1)}_{m.group(2)}", f"rule_{idx}"), line))
        return _emit_anchored(lines, path, ext, b, anchors)
    if ext == "osq":
        for idx, line in enumerate(lines, 1):
            if _OSQ_RX.match(line):
                anchors.append((idx, "func", f"query_L{idx}", line))
        return _emit_anchored(lines, path, ext, b, anchors)
    in_blk = False
    imp_seen = False
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if in_blk:
            if "*/" in s:
                in_blk = False
            continue
        if s.startswith("/*"):
            if "*/" not in s[2:]:
                in_blk = True
            continue
        if not s or s.startswith("//"):
            continue
        indent = len(line) - len(line.lstrip())
        if _QL_IMPORT_RX.match(line):
            if not imp_seen:
                anchors.append((idx, "imports", "imports", line))
                imp_seen = True
            continue
        mc = _QL_MOD_CLS_RX.match(line)
        if mc:
            kw, nm = mc.group(1), mc.group(2)
            anchors.append((idx, "class", _slug(nm, f"{kw}_{idx}"), line))
            continue
        if indent <= 4:
            mp = _QL_PRED_RX.match(line)
            if mp and mp.group(1) not in {"if", "exists", "forall", "forex", "not", "count", "sum", "min", "max", "rank", "strictcount", "strictconcat", "concat", "any"}:
                anchors.append((idx, "func" if indent == 0 else "method", _slug(mp.group(1), f"pred_{idx}"), line))
                continue
        if indent == 0 and _QL_FROM_SEL_RX.match(line):
            anchors.append((idx, "func", f"query_L{idx}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 2. Beckhoff TwinCAT 3 & PLCopen IEC 61131-3 XML (.tcpou/.tcgvl/.tcdut/.plcxml) (#893)
# ---------------------------------------------------------------------------
_TC_XML_RX = re.compile(
    r"^\s*<(TcPlcObject|POU|GVL|DUT|Itf|Method|Property|Get|Set|Action|Transition|Folder|"
    r"Declaration|Implementation|ST|Project|Plc|Task|Pou|DataType|GlobalVars)\b([^>]*)"
)
_TC_NAME_ATTR_RX = re.compile(r'\b(?:Name|name|Id)\s*=\s*["\']([^"\']+)["\']')
_TC_ST_RX = re.compile(
    r"^\s*(FUNCTION_BLOCK|FUNCTION|PROGRAM|METHOD|PROPERTY|ACTION|INTERFACE|TYPE|VAR_GLOBAL|VAR_INPUT|VAR_OUTPUT|VAR_IN_OUT|VAR)\b\s*([A-Za-z_][A-Za-z0-9_]*)?",
    re.I,
)


def extract_twincat_plcopen_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "tcpou"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        mx = _TC_XML_RX.match(line)
        if mx:
            tag = mx.group(1)
            attrs = mx.group(2)
            nm_m = _TC_NAME_ATTR_RX.search(attrs)
            nm = _slug(nm_m.group(1), f"{tag}_L{idx}") if nm_m else f"{tag}_L{idx}"
            if tag in {"POU", "GVL", "DUT", "Itf", "Project", "Plc", "DataType", "GlobalVars"}:
                anchors.append((idx, "class", nm, line))
            elif tag in {"Method", "Property", "Get", "Set", "Action", "Transition", "Task", "Pou"}:
                anchors.append((idx, "method", nm, line))
            elif tag in {"Declaration", "Implementation"}:
                anchors.append((idx, "block", f"{tag}_{idx}", line))
            continue
        ms = _TC_ST_RX.match(line)
        if ms:
            kw = ms.group(1).upper()
            nm = _slug(ms.group(2) or kw.lower(), f"st_{idx}")
            kind = "class" if kw in {"FUNCTION_BLOCK", "PROGRAM", "INTERFACE", "TYPE"} else ("func" if kw in {"FUNCTION", "METHOD", "PROPERTY", "ACTION"} else "const")
            anchors.append((idx, kind, nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 3. FreeFEM++, Code_Aster, CalculiX, CoCoA5, Magma & Macaulay2 FEM/CAS (#894)
# ---------------------------------------------------------------------------
_EDP_DECL_RX = re.compile(
    r"^\s*(?:(include|load)\s+[\"']([^\"']+)[\"']|"
    r"(func|macro|NewMacro|problem|varf|border|mesh|mesh3|fespace|matrix|solve)\s+(?:[A-Za-z0-9_<>\[\]]+\s+)?([A-Za-z_][A-Za-z0-9_]*))"
)
_COCOA_MAGMA_RX = re.compile(
    r"^\s*(?:(package|define|intrinsic|function|procedure|procedure\s+local|Package|Define)\s+([A-Za-z_][A-Za-z0-9_']*)|"
    r"([A-Za-z_][A-Za-z0-9_]*)\s*:=\s*(?:function|procedure|method)\b)"
)
_ASTER_CMD_RX = re.compile(r"^\s*(?:([A-Za-z_][A-Za-z0-9_]*)\s*=\s*)?([A-Z][A-Z0-9_]{2,})\s*\(")
_M2_DECL_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_']*)\s*(?:=|:=)\s*(?:method|function|\([^)]*\)\s*->)")


def extract_freefem_cas_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "edp"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    if ext in {"edp", "idp", "freefem"}:
        imp_seen = False
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//"):
                continue
            m = _EDP_DECL_RX.match(line)
            if m:
                if m.group(1):
                    if not imp_seen:
                        anchors.append((idx, "imports", "imports", line))
                        imp_seen = True
                else:
                    kw, nm = m.group(3), _slug(m.group(4), f"{m.group(3)}_{idx}")
                    kind = "func" if kw in {"func", "macro", "NewMacro", "solve"} else ("class" if kw in {"problem", "varf", "border", "mesh", "mesh3", "fespace"} else "const")
                    anchors.append((idx, kind, nm, line))
        return _emit_anchored(lines, path, ext, b, anchors)
    if ext in {"comm", "aster"}:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s.startswith(("def ", "class ")):
                nm = _slug(s.split()[1].split("(")[0], f"py_{idx}")
                anchors.append((idx, "class" if s.startswith("class ") else "func", nm, line))
                continue
            ma = _ASTER_CMD_RX.match(line)
            if ma:
                lhs, cmd = ma.group(1), ma.group(2)
                anchors.append((idx, "func", _slug(lhs or cmd, f"{cmd}_{idx}"), line))
        return _emit_anchored(lines, path, ext, b, anchors)
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("--", "//", "#", "%")):
            continue
        mc = _COCOA_MAGMA_RX.match(line)
        if mc:
            kw = (mc.group(1) or "func").lower()
            nm = _slug(mc.group(2) or mc.group(3) or f"fn_{idx}", f"fn_{idx}")
            anchors.append((idx, "class" if kw == "package" else "func", nm, line))
            continue
        mm = _M2_DECL_RX.match(line)
        if mm:
            anchors.append((idx, "func", _slug(mm.group(1), f"m2_{idx}"), line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 4. Blizzard JASS / vJASS / WurstScript / SC2 Galaxy / Minecraft Bolt (#895)
# ---------------------------------------------------------------------------
_JASS_WURST_RX = re.compile(
    r"^\s*(?:(?:public|private|static|constant|abstract|override|compiletime|ondestroy)\s+)*"
    r"(package|import|library|scope|struct|class|interface|module|enum|function|native|globals|type|tuple|extension|def|init|ondestroy)\b\s*([A-Za-z_][A-Za-z0-9_.]*)?"
)
_GALAXY_FN_RX = re.compile(
    r"^\s*(?:static\s+|native\s+)?(?:void|int|fixed|bool|string|text|unit|unitgroup|point|region|player|playergroup|trigger|timer|actor|abilcmd|order|color|byte|char|struct)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
_BOLT_RX = re.compile(r"^\s*(import|from|def|class|function|predicate|advancement|recipe|loot_table|macro)\s+([A-Za-z0-9_.:/-]+)")


def extract_jass_wurst_game_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "wurst"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    imp_seen = False
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("//", "#", ";")):
            continue
        if ext in {"bolt", "tdn", "trident", "nbtdoc"}:
            mb = _BOLT_RX.match(line)
            if mb:
                kw, nm = mb.group(1), _slug(mb.group(2), f"{mb.group(1)}_{idx}")
                if kw in {"import", "from"}:
                    if not imp_seen:
                        anchors.append((idx, "imports", "imports", line))
                        imp_seen = True
                else:
                    anchors.append((idx, "class" if kw == "class" else "func", nm, line))
            continue
        mj = _JASS_WURST_RX.match(line)
        if mj:
            kw = mj.group(1)
            nm = _slug(mj.group(2) or kw, f"{kw}_{idx}")
            if kw == "import":
                if not imp_seen:
                    anchors.append((idx, "imports", "imports", line))
                    imp_seen = True
            elif kw in {"package", "library", "scope", "struct", "class", "interface", "module", "enum", "globals", "type", "tuple", "extension"}:
                anchors.append((idx, "class", nm, line))
            else:
                anchors.append((idx, "func", nm, line))
            continue
        if ext == "galaxy":
            mg = _GALAXY_FN_RX.match(line)
            if mg:
                anchors.append((idx, "func", _slug(mg.group(1), f"fn_{idx}"), line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 5. GHC C-- (.cmm), Kind2 (.kind/.kind2), Frege (.fr), Logica, MalloySQL, Core Erlang (#896)
# ---------------------------------------------------------------------------
_CMM_DECL_RX = re.compile(
    r"^\s*(?:(import|export|section)\s+([^\s{;]+)|"
    r"(INFO_TABLE[A-Z_]*|CLOSURE)\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)|"
    r"([A-Za-z_][A-Za-z0-9_.]*)\s*\([^)]*\)\s*(?:\{|//|$))"
)
_KIND_DECL_RX = re.compile(
    r"^\s*(?:(type|record|data|use|open)\s+([A-Za-z0-9_./#]+)|"
    r"([A-Za-z_][A-Za-z0-9_./#]*)\s*(?:\([^)]*\))?\s*:\s*[^=])"
)
_FREGE_DECL_RX = re.compile(
    r"^(?:(package|module|import)\s+([A-Za-z0-9_.]+)|"
    r"(?:(?:public|private|protected|abstract|native|pure)\s+)*(data|type|class|instance|newtype)\s+([A-Za-z_][A-Za-z0-9_']*)|"
    r"([a-z_][A-Za-z0-9_']*)\s*::)"
)
_LOGICA_RX = re.compile(r"^\s*(?:(@[A-Za-z_][A-Za-z0-9_]*)|import\s+([A-Za-z0-9_.]+)|([A-Z][A-Za-z0-9_]*)\s*\([^)]*\)\s*(?::=|:-|=))")
_MALLOYSQL_RX = re.compile(r"^\s*(>>>(?:sql|malloy|markdown)|source:|query:|run:|import\s+)")
_CORE_ERL_RX = re.compile(r"^\s*(module\s+'[^']+'|'[A-Za-z0-9_@:.-]+'/[0-9]+\s*=)")


def extract_cmm_kind_frege_logica_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cmm"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    imp_seen = False
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("//", "--", "#", "%%")):
            continue
        if ext == "cmm":
            if s.startswith("#include"):
                if not imp_seen:
                    anchors.append((idx, "imports", "imports", line))
                    imp_seen = True
                continue
            mc = _CMM_DECL_RX.match(line)
            if mc:
                if mc.group(1):
                    kw, nm = mc.group(1), _slug(mc.group(2), f"{mc.group(1)}_{idx}")
                    if kw == "import":
                        if not imp_seen:
                            anchors.append((idx, "imports", "imports", line))
                            imp_seen = True
                    else:
                        anchors.append((idx, "class", nm, line))
                elif mc.group(3):
                    anchors.append((idx, "class", _slug(mc.group(4), f"info_{idx}"), line))
                elif mc.group(5) and mc.group(5) not in {"if", "else", "while", "switch", "return", "jump", "call", "ccall", "foreign", "goto"}:
                    anchors.append((idx, "func", _slug(mc.group(5), f"proc_{idx}"), line))
        elif ext in {"kind", "kind2"}:
            mk = _KIND_DECL_RX.match(line)
            if mk:
                if mk.group(1):
                    kw, nm = mk.group(1), _slug(mk.group(2), f"{mk.group(1)}_{idx}")
                    if kw in {"use", "open"}:
                        if not imp_seen:
                            anchors.append((idx, "imports", "imports", line))
                            imp_seen = True
                    else:
                        anchors.append((idx, "class", nm, line))
                elif mk.group(3) and not line.startswith((" ", "\t")):
                    anchors.append((idx, "func", _slug(mk.group(3), f"def_{idx}"), line))
        elif ext in {"fr", "kics2"}:
            mf = _FREGE_DECL_RX.match(line)
            if mf:
                if mf.group(1):
                    kw, nm = mf.group(1), _slug(mf.group(2), f"{mf.group(1)}_{idx}")
                    if kw == "import":
                        if not imp_seen:
                            anchors.append((idx, "imports", "imports", line))
                            imp_seen = True
                    else:
                        anchors.append((idx, "class", nm, line))
                elif mf.group(3):
                    anchors.append((idx, "class", _slug(mf.group(4), f"{mf.group(3)}_{idx}"), line))
                elif mf.group(5):
                    anchors.append((idx, "func", _slug(mf.group(5), f"fn_{idx}"), line))
        elif ext == "logica":
            ml = _LOGICA_RX.match(line)
            if ml:
                if ml.group(2):
                    if not imp_seen:
                        anchors.append((idx, "imports", "imports", line))
                        imp_seen = True
                elif ml.group(3):
                    anchors.append((idx, "func", _slug(ml.group(3), f"pred_{idx}"), line))
                elif ml.group(1):
                    anchors.append((idx, "const", _slug(ml.group(1), f"ann_{idx}"), line))
        elif ext == "malloysql":
            if _MALLOYSQL_RX.match(line):
                anchors.append((idx, "block", f"cell_L{idx}", line))
        elif ext == "core":
            if _CORE_ERL_RX.match(line):
                nm = _slug(s.split("=")[0].replace("'", ""), f"core_{idx}")
                anchors.append((idx, "class" if s.startswith("module ") else "func", nm, line))
        else:
            if re.match(r"^(?:module|function|service|type|predicate|constraint|solve|let|val)\s+([A-Za-z_][A-Za-z0-9_]*)", s):
                nm = _slug(s.split()[1].split("(")[0], f"decl_{idx}")
                anchors.append((idx, "func", nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


