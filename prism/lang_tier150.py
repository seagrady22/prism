"""Prism Tier-150 MILESTONE polyglot skeleton extractors (732-736):
- #732: Semantic Web ShEx / R2RML / OBDA / DOAP (.shexc/.shexj/.r2rml/.rml/.obda/.doap/.foaf/.earl)
- #733: Parallel HPC & Array Languages — X10 / UPC / SAC / Dex (.x10/.upc/.sac/.dex/.coarray/.futhark)
- #734: Probabilistic Model Checking & Statecharts (.rddl/.smc/.jani/.fsm/.alloy/.pluscal)
- #735: Doxygen Docs & Music Notation DSLs (.dox/.doxyfile/.doxygen/.alda/.kern/.hum/.sonicpi)
- #736: Build/Task Automation & LDraw CAD / BeanShell (.scons/.wscript/.taskfile/.nant/.cake/.ldr/.mpd/.bsh)

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_semweb_shexc_obda_r2rml_doap_skeleton",
    "extract_hpc_x10_upc_sac_dex_skeleton",
    "extract_rddl_smc_jani_fsm_model_skeleton",
    "extract_doxygen_alda_kern_music_skeleton",
    "extract_cake_nant_scons_ldraw_bsh_skeleton",
]

TIER150_SUFFIXES = (
    ".shexc", ".shexj", ".r2rml", ".rml", ".obda", ".doap", ".foaf", ".earl",
    ".x10", ".upc", ".sac", ".dex", ".coarray", ".futhark",
    ".rddl", ".smc", ".jani", ".fsm", ".alloy", ".pluscal",
    ".dox", ".doxyfile", ".doxygen", ".alda", ".kern", ".hum", ".sonicpi",
    ".scons", ".wscript", ".taskfile", ".nant", ".cake", ".ldr", ".mpd", ".bsh",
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
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw.strip()).strip("_")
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
# #732: Semantic Web ShEx / R2RML / OBDA / DOAP (.shexc/.shexj/.r2rml/.rml/.obda/.doap/.foaf/.earl)
# ---------------------------------------------------------------------------
_SHEX_PFX_RE = re.compile(r"^(PREFIX|BASE|IMPORT|start)\b\s*(.*)$", re.I)
_SHEX_SHAPE_RE = re.compile(r"^(<[^>]+>|[A-Za-z_][\w-]*:[A-Za-z0-9_.-]*)\s*(?:EXTRA\b|[A-Za-z]+\s*)?[\{\[]")
_OBDA_SEC_RE = re.compile(r"^\[([A-Za-z0-9_]+)\]")
_OBDA_MAP_RE = re.compile(r"^(mappingId|target|source)\s+(.*)$")
_RDF_SUBJ_RE = re.compile(r"^(<[^>]+>|[A-Za-z_][\w-]*:[A-Za-z0-9_.-]+)\s+(?:a|rdf:type|rr:|rml:)")
_DOAP_TAG_RE = re.compile(r"<(?:[A-Za-z0-9_]+:)?(Project|Repository|GitRepository|SVNRepository|Version|release|Person|Organization|Assertion|TestCase|Specification)(?![A-Za-z0-9_-])([^>]*)>")
_RDF_ABOUT_RE = re.compile(r"""\b(?:rdf:about|rdf:ID|rdf:nodeID|name|id)\s*=\s*["']([^"']+)["']""")


def extract_semweb_shexc_obda_r2rml_doap_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".obda"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith(";"):
                continue
            ms = _OBDA_SEC_RE.match(s)
            if ms:
                anchors.append((idx, "module", f"obda:{_clean_ident(ms.group(1))}", s))
                continue
            mm = _OBDA_MAP_RE.match(s)
            if mm and mm.group(1) == "mappingId":
                anchors.append((idx, "func", f"obda:map_{_clean_ident(mm.group(2))}", s))
    elif low.endswith((".doap", ".foaf", ".earl")):
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            if not s:
                continue
            md = _DOAP_TAG_RE.search(s)
            if md:
                tag = md.group(1)
                ma = _RDF_ABOUT_RE.search(md.group(2))
                nm = _clean_ident(ma.group(1).rsplit("/", 1)[-1].rsplit("#", 1)[-1], tag) if ma else tag
                anchors.append((idx, "class", f"rdf:{tag}_{nm}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            mp = _SHEX_PFX_RE.match(s)
            if mp:
                kw = mp.group(1).lower()
                tok = mp.group(2).split()[0] if mp.group(2).strip() else kw
                anchors.append((idx, "const", f"sem:{kw}_{_clean_ident(tok)}", s))
                continue
            if s.startswith(("@prefix", "@base")):
                tok = s.split()[1] if len(s.split()) > 1 else "pfx"
                anchors.append((idx, "const", f"rml:prefix_{_clean_ident(tok)}", s))
                continue
            msh = _SHEX_SHAPE_RE.match(s)
            if msh:
                anchors.append((idx, "class", f"shex:{_clean_ident(msh.group(1))}", s))
                continue
            mr = _RDF_SUBJ_RE.match(line)
            if mr:
                anchors.append((idx, "func", f"rml:{_clean_ident(mr.group(1))}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "semweb_map"), band)


# ---------------------------------------------------------------------------
# #733: Parallel HPC & Array Languages — X10 / UPC / SAC / Dex (.x10/.upc/.sac/.dex/.coarray/.futhark)
# ---------------------------------------------------------------------------
_X10_DECL_RE = re.compile(
    r"^\s*(?:(?:public|private|protected|static|final|abstract|native|global|atomic|safe|property)\s+)*(package|class|struct|interface|type|def|operator)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_DEX_DECL_RE = re.compile(
    r"^(import|data|struct|interface|instance|def|type|foreign)\s+([A-Za-z_][A-Za-z0-9_']*)"
)
_UPC_FN_RE = re.compile(
    r"^(?:(?:static|inline|extern|shared|strict|relaxed)\s+)*[A-Za-z_][\w\s*\[\]]+\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*\{"
)
_SAC_DECL_RE = re.compile(
    r"^\s*(module|class|typedef|external)\s+([A-Za-z_][A-Za-z0-9_]*)"
)


def extract_hpc_x10_upc_sac_dex_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".dex"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("--"):
                continue
            md = _DEX_DECL_RE.match(line)
            if md:
                kw, nm = md.group(1), _clean_ident(md.group(2))
                kind = "class" if kw in ("data", "struct", "interface", "instance") else ("module" if kw == "import" else "func")
                anchors.append((idx, kind, f"dex:{kw}_{nm}", s))
    elif low.endswith((".x10", ".futhark")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("/*") or s.startswith("--"):
                continue
            mx = _X10_DECL_RE.match(line)
            if mx:
                kw, nm = mx.group(1), _clean_ident(mx.group(2))
                kind = "class" if kw in ("class", "struct", "interface") else ("module" if kw == "package" else "func")
                anchors.append((idx, kind, f"hpc:{kw}_{nm}", s))
            elif low.endswith(".futhark"):
                mf = re.match(r"^(module|type|let|def|entry)\s+([A-Za-z_][A-Za-z0-9_']*)", line)
                if mf:
                    anchors.append((idx, "func", f"fut:{mf.group(1)}_{_clean_ident(mf.group(2))}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("/*") or s.startswith("*"):
                continue
            ms = _SAC_DECL_RE.match(line)
            if ms:
                anchors.append((idx, "class", f"hpc:{ms.group(1)}_{_clean_ident(ms.group(2))}", s))
                continue
            mu = _UPC_FN_RE.match(line)
            if mu and mu.group(1) not in ("if", "for", "while", "switch", "upc_forall"):
                anchors.append((idx, "func", f"hpc:fn_{_clean_ident(mu.group(1))}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "hpc_lang"), band)


# ---------------------------------------------------------------------------
# #734: Probabilistic Model Checking & Statecharts (.rddl/.smc/.jani/.fsm/.alloy/.pluscal)
# ---------------------------------------------------------------------------
_RDDL_BLK_RE = re.compile(
    r"^\s*(domain|non-fluents|instance|types|pvariables|cpfs|cdfs|reward|state-action-constraints|action-preconditions|state-invariants|termination)\b\s*([A-Za-z0-9_-]*)"
)
_SMC_DIR_RE = re.compile(r"^%(class|header|include|start|map|package|import|declare|fsmclass|fsmfile)\b\s*(.*)$")
_SMC_STATE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*(?:%\{|\{)")
_ALLOY_DECL_RE = re.compile(r"^\s*(?:abstract\s+|one\s+|lone\s+|some\s+)*(module|open|sig|fact|pred|fun|assert|check|run|enum)\s+([A-Za-z_][A-Za-z0-9_']*)")
_JANI_KEY_RE = re.compile(r'^\s{0,6}"(name|type|constants|variables|automata|locations|edges|properties|system)"\s*:\s*(.*)$')


def extract_rddl_smc_jani_fsm_model_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".jani"):
        for idx, line in enumerate(lines, 1):
            mj = _JANI_KEY_RE.match(line)
            if mj:
                k = mj.group(1)
                v = mj.group(2).strip().strip('",')
                nm = _clean_ident(v, k) if k == "name" and v else k
                anchors.append((idx, "module" if k in ("automata", "properties", "system") else "const", f"jani:{k}_{nm}", line.strip()))
    elif low.endswith(".rddl"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//"):
                continue
            mr = _RDDL_BLK_RE.match(line)
            if mr:
                kw = mr.group(1)
                nm = _clean_ident(mr.group(2), kw) if mr.group(2) else kw
                kind = "class" if kw in ("domain", "instance", "non-fluents") else "func"
                anchors.append((idx, kind, f"rddl:{kw}_{nm}", s))
    elif low.endswith(".smc"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("/*"):
                continue
            md = _SMC_DIR_RE.match(s)
            if md:
                anchors.append((idx, "module", f"smc:{md.group(1)}_{_clean_ident(md.group(2), md.group(1))}", s))
                continue
            ms = _SMC_STATE_RE.match(s)
            if ms:
                anchors.append((idx, "class", f"smc:state_{_clean_ident(ms.group(1))}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("--") or s.startswith("#"):
                continue
            ma = _ALLOY_DECL_RE.match(line)
            if ma:
                kw, nm = ma.group(1), _clean_ident(ma.group(2))
                kind = "class" if kw in ("sig", "enum") else ("module" if kw == "module" else "func")
                anchors.append((idx, kind, f"mdl:{kw}_{nm}", s))
            elif low.endswith(".fsm"):
                mf = re.match(r"^\s*(state|event|transition|machine)\s+([A-Za-z_][A-Za-z0-9_]*)", line, re.I)
                if mf:
                    anchors.append((idx, "func", f"fsm:{mf.group(1).lower()}_{_clean_ident(mf.group(2))}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "model_chk"), band)


# ---------------------------------------------------------------------------
# #735: Doxygen Docs & Music Notation DSLs (.dox/.doxyfile/.doxygen/.alda/.kern/.hum/.sonicpi)
# ---------------------------------------------------------------------------
_DOX_CMD_RE = re.compile(r"[@\\](mainpage|page|defgroup|addtogroup|ingroup|section|subsection|subsubsection|class|struct|namespace|fn|file|module|example)\b\s*([A-Za-z0-9_.:/-]*)")
_DOXYFILE_KEY_RE = re.compile(r"^([A-Z][A-Z0-9_]{2,})\s*\+?=")
_ALDA_PART_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*(?:\s*\"[^\"]+\")?(?:/[A-Za-z0-9_-]+)*)\s*:")
_ALDA_VAR_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*)\s*=")
_SONIC_BLK_RE = re.compile(r"^\s*(live_loop|define|in_thread|with_fx)\s+:?([A-Za-z_][A-Za-z0-9_]*)")
_KERN_META_RE = re.compile(r"^(!!!\w+:|\*\*[A-Za-z]+|=\d+)")


def extract_doxygen_alda_kern_music_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".dox"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            md = _DOX_CMD_RE.search(s)
            if md:
                kw = md.group(1)
                nm = _clean_ident(md.group(2), kw) if md.group(2) else f"L{idx}"
                kind = "module" if kw in ("mainpage", "page", "defgroup", "addtogroup", "file") else "func"
                anchors.append((idx, kind, f"dox:{kw}_{nm}", s))
    elif low.endswith((".doxyfile", ".doxygen")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            mk = _DOXYFILE_KEY_RE.match(s)
            if mk:
                anchors.append((idx, "const", f"doxy:{mk.group(1)}", s))
    elif low.endswith(".alda"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            mp = _ALDA_PART_RE.match(s)
            if mp:
                anchors.append((idx, "class", f"alda:part_{_clean_ident(mp.group(1))}", s))
                continue
            mv = _ALDA_VAR_RE.match(s)
            if mv:
                anchors.append((idx, "func", f"alda:var_{_clean_ident(mv.group(1))}", s))
    elif low.endswith(".sonicpi"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            ms = _SONIC_BLK_RE.match(line)
            if ms:
                anchors.append((idx, "func", f"sonic:{ms.group(1)}_{_clean_ident(ms.group(2))}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            mk = _KERN_META_RE.match(s)
            if mk:
                anchors.append((idx, "const", f"kern:{_clean_ident(mk.group(1), f'L{idx}')}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "dox_music"), band)


# ---------------------------------------------------------------------------
# #736: Build/Task Automation & LDraw CAD / BeanShell (.scons/.wscript/.taskfile/.nant/.cake/.ldr/.mpd/.bsh)
# ---------------------------------------------------------------------------
_CAKE_TASK_RE = re.compile(r'^\s*(Task|Setup|Teardown|TaskSetup|TaskTeardown)\s*\(\s*"([^"]+)"')
_PY_BUILD_DEF_RE = re.compile(r"^(def|class)\s+([A-Za-z_][A-Za-z0-9_]*)\b")
_NANT_TAG_RE = re.compile(r"<(project|target|property|fileset|include|nant|csc|exec)(?![A-Za-z0-9_-])([^>]*)>", re.I)
_NANT_NAME_RE = re.compile(r"""\b(?:name|id)\s*=\s*["']([^"']+)["']""")
_LDRAW_META_RE = re.compile(r"^0\s+(FILE|Name:|Author:|!CATEGORY|!KEYWORDS|STEP|WRITE|PRINT|!LDRAW_ORG)\s*(.*)$")
_BSH_FN_RE = re.compile(r"^\s*(?:(?:public|private|protected|static|synchronized|final)\s+)*(?:class|interface|void|[A-Za-z_][\w<>\[\].]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\([^;]*\)|\{)")
_TASK_TOP_RE = re.compile(r"^(?:  )?([A-Za-z_][A-Za-z0-9_.:-]*)\s*:")


def extract_cake_nant_scons_ldraw_bsh_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".cake"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//"):
                continue
            mc = _CAKE_TASK_RE.match(line)
            if mc:
                anchors.append((idx, "func", f"cake:{mc.group(1)}_{_clean_ident(mc.group(2))}", s))
            elif re.match(r"^\s*#(tool|addin|load|module)\s+", s):
                tok = s.split()[0].lstrip("#")
                anchors.append((idx, "const", f"cake:{tok}_L{idx}", s))
    elif low.endswith(".nant"):
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            mn = _NANT_TAG_RE.search(s)
            if mn:
                tag = mn.group(1).lower()
                ma = _NANT_NAME_RE.search(mn.group(2))
                nm = _clean_ident(ma.group(1), tag) if ma else tag
                kind = "module" if tag == "project" else ("func" if tag == "target" else "const")
                anchors.append((idx, kind, f"nant:{tag}_{nm}", s))
    elif low.endswith((".ldr", ".mpd")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            ml = _LDRAW_META_RE.match(s)
            if ml:
                kw = ml.group(1).rstrip(":").lstrip("!")
                nm = _clean_ident(ml.group(2), kw) if ml.group(2) else f"L{idx}"
                anchors.append((idx, "module" if kw == "FILE" else "const", f"ldraw:{kw}_{nm}", s))
    elif low.endswith((".scons", ".wscript")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            mp = _PY_BUILD_DEF_RE.match(line)
            if mp:
                anchors.append((idx, "class" if mp.group(1) == "class" else "func", f"bld:{_clean_ident(mp.group(2))}", s))
    elif low.endswith(".taskfile"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            mt = _TASK_TOP_RE.match(line)
            if mt:
                anchors.append((idx, "func" if line.startswith("  ") else "module", f"task:{_clean_ident(mt.group(1))}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("/*") or s.startswith("*"):
                continue
            mb = _BSH_FN_RE.match(line)
            if mb and mb.group(1) not in ("if", "for", "while", "switch", "catch", "new", "return"):
                anchors.append((idx, "func", f"bsh:{_clean_ident(mb.group(1))}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "build_cad"), band)
