"""Prism Tier-157 polyglot skeleton extractors (767-771):
- #767: Modelica Scripting, AADL, SysML SSP & Eiffel (.mos/.om/.aadl/.emv2/.ssd/.ssp/.eif/.ace)
- #768: Rust LALRPOP, Parol, Haskell Alex & Formal Parser Grammars (.lalrpop/.parol/.x/.grm/.syn/.fspec)
- #769: Formal Theorem Proving, Verification & Optimization DSLs (.thf/.tff/.dfg/.spass/.zimpl/.osil/.flatzinc/.qbf/.wbo/.elf/.gobra/.acsl/.jml/.run)
- #770: Retro Assembly & Embedded Forth Systems (.kick/.kickasm/.sjasm/.wla/.tass/.pasmo/.xa/.zasm/.65s/.a86/.uxntal/.gforth/.pforth/.mecrisp/.amforth/.cforth/.eforth/.retro)
- #771: Debian Packaging & GTK/GNOME Resource/Schema Specs (.symbols/.shlibs/.maintscript/.lintian-overrides/.postrm/.preinst/.gschema/.gresource/.gtkrc/.copyright/.watch/.templates/.conffiles/.manpages)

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
    "extract_modelica_aadl_ssp_eiffel_skeleton",
    "extract_lalrpop_parol_alex_grammar_skeleton",
    "extract_tptp_zimpl_gobra_formal_skeleton",
    "extract_retro_asm_uxntal_forth_skeleton",
    "extract_debian_pkg_gnome_schema_skeleton",
]

TIER157_SUFFIXES = (
    ".mos", ".om", ".aadl", ".emv2", ".ssd", ".ssp", ".eif", ".ace",
    ".lalrpop", ".parol", ".x", ".grm", ".syn", ".fspec",
    ".thf", ".tff", ".dfg", ".spass", ".zimpl", ".osil", ".flatzinc", ".qbf", ".wbo", ".elf", ".gobra", ".acsl", ".jml", ".run",
    ".kick", ".kickasm", ".sjasm", ".wla", ".tass", ".pasmo", ".xa", ".zasm", ".65s", ".a86", ".uxntal",
    ".gforth", ".pforth", ".mecrisp", ".amforth", ".cforth", ".eforth", ".retro",
    ".symbols", ".shlibs", ".maintscript", ".lintian-overrides", ".postrm", ".preinst",
    ".gschema", ".gresource", ".gtkrc", ".copyright", ".watch", ".templates", ".conffiles", ".manpages",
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
# #767: Modelica Scripting, AADL, SysML SSP & Eiffel
# ---------------------------------------------------------------------------
_AADL_DECL_RE = re.compile(
    r"^\s*(package|property\s+set|system|process|thread(?:\s+group)?|device|"
    r"bus|memory|processor|virtual\s+(?:bus|processor)|subprogram(?:\s+group)?|"
    r"data|abstract|feature\s+group|annex|error\s+(?:behavior|types|propagations))\s+"
    r"(?:implementation\s+)?([A-Za-z_][\w.:-]*)",
    re.I,
)
_AADL_SEC_RE = re.compile(
    r"^\s*(public|private|features|subcomponents|connections|flows|modes|properties|"
    r"prototypes|calls|states|transitions|propagations)\b",
    re.I,
)
_MOS_DECL_RE = re.compile(
    r"^\s*(?:partial\s+|encapsulated\s+)?(model|function|package|record|block|connector|class|type|operator)\s+([A-Za-z_]\w*)"
)
_MOS_CALL_RE = re.compile(
    r"^\s*(?:[A-Za-z_]\w*\s*:=\s*)?(loadFile|loadModel|simulate|buildModel|checkModel|"
    r"instantiateModel|translateModel|setCommandLineOptions|runScript|diffSimulationResults|plot|getErrorString)\s*\("
)
_EIF_DECL_RE = re.compile(
    r"^\s*(?:deferred\s+|expanded\s+|frozen\s+)?(class|system|root|cluster|default|external|feature|inherit|create|creation|invariant|indexing|note)\b(?:\s+([A-Za-z_]\w*))?",
    re.I,
)
_EIF_FEAT_RE = re.compile(r"^\t([a-zA-Z_]\w*)\s*(?:\([^)]*\))?\s*(?::\s*[A-Za-z_][\w\[\],\s]*)?(?:\s+is\b)?\s*$")
_SSP_TAG_RE = re.compile(
    r"^\s*<(?:(?:ssd|ssc|ssv|ssm|ssb):)?(SystemStructureDescription|System|Elements|Component|Connector|Connections|Connection|Annotations|ParameterBindings|ParameterBinding|ParameterSet|Parameter|Enumerations|Units|Unit|SignalDictionary)\b([^>]*)"
)


def extract_modelica_aadl_ssp_eiffel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".ssd", ".ssp"):
        for idx, line in enumerate(lines, 1):
            m = _SSP_TAG_RE.match(line)
            if m:
                tag, attrs = m.group(1), m.group(2) or ""
                nm = re.search(r'\b(?:name|id)\s*=\s*"([^"]+)"', attrs)
                anchors.append((idx, "type", f"ssp:{tag}_{_clean_ident(nm.group(1) if nm else tag)}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "ssp"), band)
    if ext in (".eif", ".ace"):
        skip_kw = {"do", "require", "ensure", "local", "end", "then", "else", "elseif", "loop", "from", "until", "variant", "check", "debug", "rescue", "retry", "once", "deferred", "external", "attribute"}
        for idx, line in enumerate(lines, 1):
            m = _EIF_DECL_RE.match(line)
            if m:
                kw = m.group(1).lower()
                nm = _clean_ident(m.group(2) or f"L{idx}")
                anchors.append((idx, "class" if kw in ("class", "system") else "module", f"eif:{kw}_{nm}", line.strip()))
                continue
            fm = _EIF_FEAT_RE.match(line)
            if fm and fm.group(1).lower() not in skip_kw:
                anchors.append((idx, "func", f"eif:fn_{_clean_ident(fm.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "eif"), band)
    if ext in (".mos", ".om"):
        for idx, line in enumerate(lines, 1):
            m = _MOS_DECL_RE.match(line)
            if m:
                kw, nm = m.group(1), _clean_ident(m.group(2))
                anchors.append((idx, "func" if kw == "function" else "class", f"mos:{kw}_{nm}", line.strip()))
                continue
            cm = _MOS_CALL_RE.match(line)
            if cm:
                anchors.append((idx, "func", f"mos:{cm.group(1)}_L{idx}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "mos"), band)
    # .aadl / .emv2
    for idx, line in enumerate(lines, 1):
        m = _AADL_DECL_RE.match(line)
        if m:
            kw = re.sub(r"\s+", "_", m.group(1).lower())
            anchors.append((idx, "module" if kw in ("package", "property_set") else "class", f"aadl:{kw}_{_clean_ident(m.group(2))}", line.strip()))
            continue
        sm = _AADL_SEC_RE.match(line)
        if sm:
            anchors.append((idx, "const", f"aadl:{sm.group(1).lower()}_L{idx}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "aadl"), band)


# ---------------------------------------------------------------------------
# #768: Rust LALRPOP, Parol, Haskell Alex & Formal Parser Grammars
# ---------------------------------------------------------------------------
_LALR_USE_RE = re.compile(r"^\s*(?:pub\s+)?use\s+([^;]+);")
_LALR_GRAM_RE = re.compile(r"^\s*grammar\b")
_LALR_BLK_RE = re.compile(r"^\s*(match|extern)\s*\{")
_LALR_RULE_RE = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:inline\s+)?([A-Za-z_]\w*(?:<[^>]*>)?)\s*(?::\s*[^=]+)?=\s*(?:\{|=>|[^;])")
_PAROL_DIR_RE = re.compile(r"^\s*%(start|title|comment|line_comment|block_comment|scanner|user_type|grammar_type|nt_type|t_type)\s+(.*)")
_PAROL_RULE_RE = re.compile(r"^([A-Za-z_]\w*)\s*:")
_ALEX_DIR_RE = re.compile(r"^\s*(%wrapper|%token|%encoding|%action|%typeclass)\s+(.*)")
_ALEX_MACRO_RE = re.compile(r"^\s*([@$][A-Za-z_][\w-]*)\s*=")
_ALEX_TOK_RE = re.compile(r"^\s*([A-Za-z_]\w*)\s*:-\s*$")
_BNF_RULE_RE = re.compile(r"^\s*(?:<([A-Za-z_][\w\s-]*)>|([A-Za-z_][\w-]*))\s*(?:::=|:=|->)\s*(.*)")
_GRM_PROP_RE = re.compile(r'^\s*"([^"]+)"\s*=')


def extract_lalrpop_parol_alex_grammar_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".lalrpop":
        in_imports = False
        for idx, line in enumerate(lines, 1):
            st = line.strip()
            if not st or st.startswith("//"):
                continue
            if _LALR_USE_RE.match(line):
                if not in_imports:
                    anchors.append((idx, "import", f"lalrpop:imports_L{idx}", st))
                    in_imports = True
                continue
            in_imports = False
            if _LALR_GRAM_RE.match(line):
                anchors.append((idx, "module", f"lalrpop:grammar_L{idx}", st))
                continue
            bm = _LALR_BLK_RE.match(line)
            if bm:
                anchors.append((idx, "module", f"lalrpop:{bm.group(1)}_L{idx}", st))
                continue
            rm = _LALR_RULE_RE.match(line)
            if rm and not st.startswith(("let ", "if ", "for ", "while ", "/*", "*")):
                anchors.append((idx, "func", f"lalrpop:rule_{_clean_ident(rm.group(1))}", st))
        return _apply_band(_build_from_anchors(lines, path, anchors, "lalrpop"), band)
    if ext == ".parol":
        for idx, line in enumerate(lines, 1):
            dm = _PAROL_DIR_RE.match(line)
            if dm:
                anchors.append((idx, "const", f"parol:{dm.group(1)}_L{idx}", line.strip()))
                continue
            rm = _PAROL_RULE_RE.match(line)
            if rm:
                anchors.append((idx, "func", f"parol:rule_{_clean_ident(rm.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "parol"), band)
    if ext == ".x":
        in_macro = False
        for idx, line in enumerate(lines, 1):
            st = line.strip()
            if st.startswith("{") and not st.startswith("{-"):
                anchors.append((idx, "module", f"alex:code_L{idx}", st))
                in_macro = False
                continue
            dm = _ALEX_DIR_RE.match(line)
            if dm:
                anchors.append((idx, "const", f"alex:{dm.group(1)[1:]}_L{idx}", st))
                in_macro = False
                continue
            mm = _ALEX_MACRO_RE.match(line)
            if mm:
                if not in_macro:
                    anchors.append((idx, "const", f"alex:macros_{_clean_ident(mm.group(1))}", st))
                    in_macro = True
                continue
            in_macro = False
            tm = _ALEX_TOK_RE.match(line)
            if tm:
                anchors.append((idx, "func", f"alex:tokens_{_clean_ident(tm.group(1))}", st))
        return _apply_band(_build_from_anchors(lines, path, anchors, "alex"), band)
    for idx, line in enumerate(lines, 1):
        bm = _BNF_RULE_RE.match(line)
        if bm:
            anchors.append((idx, "func", f"grm:rule_{_clean_ident(bm.group(1) or bm.group(2))}", line.strip()))
            continue
        hm = _GRM_PROP_RE.match(line)
        if hm:
            anchors.append((idx, "const", f"grm:prop_{_clean_ident(hm.group(1))}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "grm"), band)


# ---------------------------------------------------------------------------
# #769: Formal Theorem Proving, Verification & Optimization DSLs
# ---------------------------------------------------------------------------
_TPTP_RE = re.compile(r"^\s*(thf|tff|fof|cnf|tcf|tpi|include)\s*\(\s*([^,)\s]+)")
_DFG_RE = re.compile(r"^\s*(begin_problem|list_of_descriptions|list_of_symbols|list_of_formulae|list_of_clauses|list_of_settings|list_of_declarations)\s*\(([^)]*)\)")
_ZIMPL_RE = re.compile(r"^\s*(set|param|var|subto|maximize|minimize|defnumb|defstrg|defbool|defset|do)\s+([A-Za-z_]\w*)")
_FZN_RE = re.compile(r"^\s*(predicate|constraint|solve|var|array)\b")
_TWELF_RE = re.compile(r"^([A-Za-z_][\w./-]*)\s*:\s*|^%(infix|prefix|postfix|name|mode|worlds|total|covers|unique|terminates|reduces|solve|query|define|abbrev|block|clause|use|theorem|prove|establish|assert)\b")
_GOBRA_RE = re.compile(r"^\s*(package|func|type|pred|ghost\s+func|ghost\s+type|pure\s+func)\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)?")
_ACSL_RE = re.compile(r"^\s*(?:/\*[@]|//[@]|\s*[@])?\s*(axiomatic|logic|predicate|lemma|axiom|type|behavior|class|interface|model|public\s+normal_behavior)\b(?:\s+([A-Za-z_]\w*))?")
_AMPL_RE = re.compile(r"^\s*(reset|model|data|option|solve|let|for|repeat|display|printf|param|set|var|subject\s+to|maximize|minimize|problem|commands|include)\b(?:\s+([A-Za-z_][\w.-]*))?")
_OSIL_RE = re.compile(r"^\s*<(osil|instanceHeader|instanceData|variables|objectives|constraints|linearConstraintCoefficients|quadraticCoefficients|nonlinearExpressions)\b([^>]*)")


def extract_tptp_zimpl_gobra_formal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".thf", ".tff"):
        for idx, line in enumerate(lines, 1):
            m = _TPTP_RE.match(line)
            if m:
                kw = m.group(1)
                nm = _clean_ident(m.group(2).strip("'\""))
                anchors.append((idx, "import" if kw == "include" else "func", f"tptp:{kw}_{nm}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "tptp"), band)
    if ext in (".dfg", ".spass"):
        for idx, line in enumerate(lines, 1):
            m = _DFG_RE.match(line)
            if m:
                anchors.append((idx, "module", f"spass:{m.group(1)}_{_clean_ident(m.group(2) or f'L{idx}')}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "spass"), band)
    if ext == ".osil":
        for idx, line in enumerate(lines, 1):
            m = _OSIL_RE.match(line)
            if m:
                anchors.append((idx, "module", f"osil:{m.group(1)}_L{idx}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "osil"), band)
    if ext == ".gobra":
        for idx, line in enumerate(lines, 1):
            m = _GOBRA_RE.match(line)
            if m:
                kw = re.sub(r"\s+", "_", m.group(1))
                nm = _clean_ident(m.group(2) or f"L{idx}")
                kind = "func" if ("func" in kw or kw == "pred") else ("type" if "type" in kw else "module")
                anchors.append((idx, kind, f"gobra:{kw}_{nm}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "gobra"), band)
    if ext == ".elf":
        for idx, line in enumerate(lines, 1):
            if line.lstrip().startswith(("% ", "%%")):
                continue
            m = _TWELF_RE.match(line)
            if m:
                nm = _clean_ident(m.group(1) or m.group(2))
                anchors.append((idx, "const" if m.group(2) else "func", f"twelf:{nm}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "twelf"), band)
    if ext in (".qbf", ".wbo"):
        for idx, line in enumerate(lines, 1):
            st = line.strip()
            if st.startswith(("p ", "* #variable", "min:")):
                anchors.append((idx, "module", f"{ext[1:]}:hdr_L{idx}", st))
        return _apply_band(_build_from_anchors(lines, path, anchors, ext[1:]), band)
    if ext == ".zimpl":
        for idx, line in enumerate(lines, 1):
            m = _ZIMPL_RE.match(line)
            if m:
                anchors.append((idx, "func", f"zimpl:{m.group(1)}_{_clean_ident(m.group(2))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "zimpl"), band)
    if ext == ".flatzinc":
        last_kw = ""
        for idx, line in enumerate(lines, 1):
            m = _FZN_RE.match(line)
            if m:
                kw = m.group(1)
                if kw != last_kw or kw in ("predicate", "solve"):
                    anchors.append((idx, "func" if kw in ("predicate", "solve") else "const", f"fzn:{kw}_L{idx}", line.strip()))
                    last_kw = kw
        return _apply_band(_build_from_anchors(lines, path, anchors, "fzn"), band)
    if ext == ".run":
        for idx, line in enumerate(lines, 1):
            m = _AMPL_RE.match(line)
            if m and len(anchors) < 120:
                kw = re.sub(r"\s+", "_", m.group(1))
                anchors.append((idx, "func", f"ampl:{kw}_{_clean_ident(m.group(2) or f'L{idx}')}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "ampl"), band)
    for idx, line in enumerate(lines, 1):
        m = _ACSL_RE.match(line)
        if m:
            kw = re.sub(r"\s+", "_", m.group(1))
            anchors.append((idx, "func", f"{ext[1:]}:{kw}_{_clean_ident(m.group(2) or f'L{idx}')}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, ext[1:]), band)


# ---------------------------------------------------------------------------
# #770: Retro Assembly & Embedded Forth Systems
# ---------------------------------------------------------------------------
_FORTH_EXTS = frozenset({".gforth", ".pforth", ".mecrisp", ".amforth", ".cforth", ".eforth", ".retro"})
_FORTH_DEF_RE = re.compile(r"^\s*:\s+(\S+)")
_FORTH_CONST_RE = re.compile(r"^\s*(?:variable|constant|value|2variable|2constant|create|defer|vocabulary|wordlist|marker|require|include|needs)\s+(\S+)", re.I)
_UXN_LBL_RE = re.compile(r"^([@%][A-Za-z0-9_./-]+)")
_ASM_BLK_RE = re.compile(
    r"^\s*(?:\.?(?:macro|function|struct|namespace|section|segment|bank|proc|scope|module)|DEFINE|MACRO|STRUCT|MODULE|SEGMENT|PROC)\s+([A-Za-z_@.$][\w@.$]*)",
    re.I,
)
_ASM_LBL_RE = re.compile(r"^([A-Za-z_.$][\w.$]*)\s*:(?!\s*=)")


def extract_retro_asm_uxntal_forth_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in _FORTH_EXTS:
        in_const = False
        for idx, line in enumerate(lines, 1):
            m = _FORTH_DEF_RE.match(line)
            if m:
                anchors.append((idx, "func", f"forth:word_{_clean_ident(m.group(1))}", line.strip()))
                in_const = False
                continue
            cm = _FORTH_CONST_RE.match(line)
            if cm:
                if not in_const:
                    anchors.append((idx, "const", f"forth:def_{_clean_ident(cm.group(1))}", line.strip()))
                    in_const = True
                continue
            in_const = False
        return _apply_band(_build_from_anchors(lines, path, anchors, "forth"), band)
    if ext == ".uxntal":
        for idx, line in enumerate(lines, 1):
            m = _UXN_LBL_RE.match(line)
            if m:
                sym = m.group(1)
                anchors.append((idx, "const" if sym.startswith("%") else "func", f"uxn:{_clean_ident(sym)}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "uxn"), band)
    for idx, line in enumerate(lines, 1):
        mm = _ASM_BLK_RE.match(line)
        if mm:
            anchors.append((idx, "module", f"asm:blk_{_clean_ident(mm.group(1))}", line.strip()))
            continue
        lm = _ASM_LBL_RE.match(line)
        if lm:
            anchors.append((idx, "func", f"asm:lbl_{_clean_ident(lm.group(1))}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "asm"), band)


# ---------------------------------------------------------------------------
# #771: Debian Packaging & GTK/GNOME Resource/Schema Specs
# ---------------------------------------------------------------------------
_SH_FN_RE = re.compile(r"^\s*(?:function\s+)?([A-Za-z_]\w*)\s*\(\s*\)\s*\{?")
_SH_CASE_RE = re.compile(r"^\s*case\s+(.+?)\s+in\b")
_DEB_LIB_RE = re.compile(r"^([A-Za-z0-9_.+-]+\.so\S*)\s+(.+)$")
_DEB_HDR_RE = re.compile(r"^(Format|Upstream-Name|Files|License|Template|Package|Source|Version|opts)\s*:\s*(.*)$", re.I)
_GTKRC_RE = re.compile(r'^\s*(style|widget_class|widget|class|binding|include|pixmap_path|gtk-color-scheme)\s+("[^"]+"|\S+)')
_GNOME_XML_RE = re.compile(r"^\s*<(schemalist|schema|enum|flags|key|gresources|gresource)\b([^>]*)")


def extract_debian_pkg_gnome_schema_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".gschema", ".gresource"):
        for idx, line in enumerate(lines, 1):
            m = _GNOME_XML_RE.match(line)
            if m:
                tag, attrs = m.group(1), m.group(2) or ""
                nm = re.search(r'\b(?:id|name|prefix)\s*=\s*"([^"]+)"', attrs)
                anchors.append((idx, "module" if tag in ("schemalist", "schema", "gresources", "gresource") else "const", f"gnome:{tag}_{_clean_ident(nm.group(1) if nm else f'L{idx}')}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "gnome"), band)
    if ext == ".gtkrc":
        for idx, line in enumerate(lines, 1):
            m = _GTKRC_RE.match(line)
            if m:
                raw_nm = m.group(2).strip('"')
                anchors.append((idx, "module" if m.group(1) == "style" else "const", f"gtkrc:{m.group(1)}_{_clean_ident(raw_nm)}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "gtkrc"), band)
    if ext in (".postrm", ".preinst"):
        for idx, line in enumerate(lines, 1):
            fm = _SH_FN_RE.match(line)
            if fm and fm.group(1) not in ("if", "for", "while", "until", "case"):
                anchors.append((idx, "func", f"deb:fn_{_clean_ident(fm.group(1))}", line.strip()))
                continue
            cm = _SH_CASE_RE.match(line)
            if cm:
                anchors.append((idx, "module", f"deb:case_L{idx}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "deb"), band)
    if ext == ".symbols":
        for idx, line in enumerate(lines, 1):
            m = _DEB_LIB_RE.match(line)
            if m:
                anchors.append((idx, "module", f"deb:lib_{_clean_ident(m.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "deb"), band)
    if ext in (".copyright", ".templates"):
        for idx, line in enumerate(lines, 1):
            if idx == 1 or not lines[idx - 2].strip():
                m = _DEB_HDR_RE.match(line)
                if m:
                    anchors.append((idx, "module", f"deb:{m.group(1).lower()}_{_clean_ident(m.group(2) or f'L{idx}')}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "deb"), band)
    return _apply_band(_build_from_anchors(lines, path, anchors, f"deb_{ext[1:]}"), band)
