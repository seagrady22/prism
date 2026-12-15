"""Prism Tier-256 zero-dependency skeleton extractors (#1262-#1266 -> 1,266 Universal Languages, Prism v30.3 · 24,900 OSS REPOS):
1. Lustre / Heptagon / Zelus / SCADE Synchronous Dataflow (.lus/.lustre/.ept/.zls/.scade, #1262)
2. INTERLIS Conceptual Geo-Modeling & Norwegian SOSI Exchange (.ili/.itf/.xtf/.sos/.sosi, #1263)
3. NIST Speech Diarization / ASR Evaluation & TIMIT Alignments (.rttm/.stm/.ctm/.uem/.phn/.wrd, #1264)
4. Apertium Lexical Selection, HFST pmscript & Semantic UMR/DRS/NIF (.lrx/.t4x/.pmscript/.umr/.drs/.nif, #1265)
5. Formal B-Method XML, HSAIL/SAIR IR, Stratego ATerm & Hets (.bxml/.ebm/.hsail/.sair/.aterm/.het, #1266)
"""
from __future__ import annotations

import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton import SkeletonEvent, infer_se_band

__all__ = [
    "LUSTRE_SYNC_DATAFLOW_SUFFIXES",
    "INTERLIS_SOSI_GEO_SUFFIXES",
    "SPEECH_RTTM_ALIGN_SUFFIXES",
    "APERTIUM_UMR_LING_SUFFIXES",
    "BMETHOD_HSAIL_IR_SUFFIXES",
    "extract_lustre_sync_dataflow_skeleton",
    "extract_interlis_sosi_geo_skeleton",
    "extract_speech_rttm_align_skeleton",
    "extract_apertium_umr_ling_skeleton",
    "extract_bmethod_hsail_ir_skeleton",
]

LUSTRE_SYNC_DATAFLOW_SUFFIXES: frozenset[str] = frozenset({
    ".lus", ".lustre", ".ept", ".zls", ".scade",
})

INTERLIS_SOSI_GEO_SUFFIXES: frozenset[str] = frozenset({
    ".ili", ".itf", ".xtf", ".sos", ".sosi",
})

SPEECH_RTTM_ALIGN_SUFFIXES: frozenset[str] = frozenset({
    ".rttm", ".stm", ".ctm", ".uem", ".phn", ".wrd",
})

APERTIUM_UMR_LING_SUFFIXES: frozenset[str] = frozenset({
    ".lrx", ".t4x", ".pmscript", ".umr", ".drs", ".nif",
})

BMETHOD_HSAIL_IR_SUFFIXES: frozenset[str] = frozenset({
    ".bxml", ".ebm", ".hsail", ".sair", ".aterm", ".het",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(sig_clean)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, prefix: str, band: str | None, chunk: int = 120) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    out: list[SkeletonEvent] = []
    cur = 1
    while cur <= n:
        end = min(n, cur + chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, "block", f"{prefix}:chunk_L{cur}", cur, end, sig, band))
        cur = end + 1
    return tuple(out)


def _anchors_to_events(
    lines: list[str],
    path: str,
    prefix: str,
    anchors: list[tuple[int, str, str, str]],
    band: str | None,
    *,
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    if not anchors:
        return _chunk_fallback(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    seen: dict[str, int] = {}
    if anchors[0][0] > 1:
        hsig = next((lines[k - 1].strip() for k in range(1, anchors[0][0]) if lines[k - 1].strip()), f"{prefix} header")
        out.append(_make_ev(lines, path, "block", f"{prefix}:header", 1, anchors[0][0] - 1, hsig, band))
    for idx, (s, kind, name, sig) in enumerate(anchors):
        e = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        if e < s:
            continue
        cur = s
        part = 1
        while cur <= e:
            seg_end = min(e, cur + max_span - 1)
            base_nm = name if part == 1 else f"{name}_p{part}"
            cnt = seen.get(base_nm, 0) + 1
            seen[base_nm] = cnt
            uniq = base_nm if cnt == 1 else f"{base_nm}_{cnt}"
            seg_sig = sig if part == 1 else f"{sig} (part {part})"
            out.append(_make_ev(lines, path, kind, f"{prefix}:{uniq}", cur, seg_end, seg_sig, band))
            cur = seg_end + 1
            part += 1
    return tuple(out)


def _append_anchor(
    anchors: list[tuple[int, str, str, str]],
    line_no: int,
    kind: str,
    name: str,
    sig: str,
    *,
    cap: int = 45,
    stride: int = 120,
) -> None:
    if len(anchors) >= cap and (not anchors or line_no - anchors[-1][0] < stride):
        return
    if anchors and anchors[-1][0] == line_no:
        return
    anchors.append((line_no, kind, name, sig))


# 1. Lustre / Heptagon / Zelus / SCADE Synchronous Dataflow (.lus/.lustre/.ept/.zls/.scade)
_LUSTRE_DECL_RX = re.compile(
    r"^\s*(?:unsafe\s+|imported\s+|extern\s+|private\s+|public\s+|let\s+)?(node|function|contract|package|model|needs|provides|type|const|hybrid|discrete|static|fun|val|open|include)\s+([A-Za-z_][A-Za-z0-9_.-]*)"
)
_LUSTRE_PROP_RX = re.compile(r"^\s*--%\s*(MAIN|PROPERTY|CONTRACT|REALIZABLE)\b(.*)$")
_LUSTRE_AUTOMATON_RX = re.compile(r"^\s*(automaton|state|until|unless|match)\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_lustre_sync_dataflow_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        m = _LUSTRE_DECL_RX.match(line)
        if m:
            kw, nm = m.group(1), m.group(2)
            kind = "function" if kw in {"node", "function", "hybrid", "discrete", "fun"} else ("class" if kw in {"contract", "package", "model", "type"} else "const")
            _append_anchor(anchors, idx, kind, _slug(f"{kw}_{nm}"), line.strip())
            continue
        pm = _LUSTRE_PROP_RX.match(line)
        if pm:
            _append_anchor(anchors, idx, "test", _slug(f"prop_{pm.group(1).lower()}"), line.strip())
            continue
        am = _LUSTRE_AUTOMATON_RX.match(line)
        if am and am.group(1) in {"automaton", "state"}:
            _append_anchor(anchors, idx, "block", _slug(f"{am.group(1)}_{am.group(2)}"), line.strip())
    return _anchors_to_events(lines, path, "lustre", anchors, band)


# 2. INTERLIS Conceptual Geo-Modeling & Norwegian SOSI Exchange (.ili/.itf/.xtf/.sos/.sosi)
_ILI_DECL_RX = re.compile(
    r"^\s*(?:ABSTRACT\s+|FINAL\s+|EXTENDED\s+)?(INTERLIS|MODEL|REFSYSTEM\s+MODEL|SYMBOLOGY\s+MODEL|TYPE\s+MODEL|TOPIC|CLASS|STRUCTURE|ASSOCIATION|DOMAIN|UNIT|FUNCTION|VIEW|GRAPHIC|CONSTRAINTS)\s+([A-Za-z_][A-Za-z0-9_.-]*)",
    re.IGNORECASE,
)
_ITF_SEC_RX = re.compile(r"^(SCNT|MODL|TOPI|TABL|OBJE|ETAB|ETOP|EMOD|ENDE)\b(.*)$")
_SOSI_OBJ_RX = re.compile(r"^\.(HODE|PUNKT|KURVE|FLATE|BUEP|TEKST|DEF|SLUTT)\b(.*)$")
_XTF_TAG_RX = re.compile(r"^\s*<(TRANSFER|HEADERSECTION|DATASECTION|MODEL|MODELS|ALIAS|[A-Za-z_][A-Za-z0-9_.-]+\.[A-Za-z_][A-Za-z0-9_.-]+)\b([^>]*)>")


def extract_interlis_sosi_geo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        m = _ILI_DECL_RX.match(line)
        if m:
            kw = m.group(1).upper().split()[0]
            nm = m.group(2)
            kind = "function" if kw == "FUNCTION" else ("class" if kw in {"MODEL", "TOPIC", "CLASS", "STRUCTURE", "ASSOCIATION", "VIEW"} else "block")
            _append_anchor(anchors, idx, kind, _slug(f"{kw.lower()}_{nm}"), line.strip())
            continue
        im = _ITF_SEC_RX.match(line)
        if im and im.group(1) in {"MODL", "TOPI", "TABL"}:
            toks = im.group(2).strip().split()
            nm = toks[0] if toks else f"L{idx}"
            _append_anchor(anchors, idx, "block", _slug(f"{im.group(1).lower()}_{nm}"), line.strip())
            continue
        sm = _SOSI_OBJ_RX.match(line)
        if sm:
            toks = sm.group(2).strip().split()
            nm = toks[0].rstrip(":") if toks else f"L{idx}"
            _append_anchor(anchors, idx, "block", _slug(f"sosi_{sm.group(1).lower()}_{nm}"), line.strip())
            continue
        xm = _XTF_TAG_RX.match(line)
        if xm:
            tag = xm.group(1)
            bid = re.search(r'(?:BID|TID|NAME)\s*=\s*"([^"]+)"', xm.group(2))
            nm = f"{tag}_{bid.group(1)}" if bid else tag
            _append_anchor(anchors, idx, "class" if "." in tag else "block", _slug(nm), line.strip())
    return _anchors_to_events(lines, path, "interlis", anchors, band)


# 3. NIST Speech Diarization / ASR Evaluation & TIMIT Alignments (.rttm/.stm/.ctm/.uem/.phn/.wrd)
_RTTM_RX = re.compile(r"^(SPEAKER|LEXEME|NON-LEX|NOSCORE|NO-RT-METADATA|SU|CB|IP|EDIT|FILLER|SPKR-INFO)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)")
_STM_CTM_RX = re.compile(r"^([A-Za-z0-9_./-]+)\s+(\S+)\s+([A-Za-z0-9_./<>-]+)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)")
_PHN_WRD_RX = re.compile(r"^(\d+)\s+(\d+)\s+(\S+)\s*$")


def extract_speech_rttm_align_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    last_key: str | None = None
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(";;") or s.startswith("#"):
            continue
        rm = _RTTM_RX.match(s)
        if rm:
            key = f"{rm.group(2)}_{rm.group(8)}"
            if key != last_key or not anchors or (idx - anchors[-1][0] >= 40):
                _append_anchor(anchors, idx, "block", _slug(f"rttm_{key}"), s)
                last_key = key
            continue
        sm = _STM_CTM_RX.match(s)
        if sm:
            key = f"{sm.group(1)}_{sm.group(3)}"
            if key != last_key or not anchors or (idx - anchors[-1][0] >= 40):
                _append_anchor(anchors, idx, "block", _slug(f"seg_{key}"), s)
                last_key = key
            continue
        pm = _PHN_WRD_RX.match(s)
        if pm and (not anchors or (idx - anchors[-1][0] >= 30)):
            _append_anchor(anchors, idx, "block", _slug(f"tok_{pm.group(3)}_L{idx}"), s)
    return _anchors_to_events(lines, path, "speech", anchors, band)


# 4. Apertium Lexical Selection, HFST pmscript & Semantic UMR/DRS/NIF (.lrx/.t4x/.pmscript/.umr/.drs/.nif)
_APERTIUM_XML_RX = re.compile(r"^\s*<(rules|rule|section-def-cats|def-cat|def-attr|def-var|def-list|def-macro|section-rules|section-def-macros)\b([^>]*)>")
_PMSCRIPT_DEF_RX = re.compile(r"^\s*(Define|set|regex|include)\s+([A-Za-z0-9_.-]+)")
_UMR_SEC_RX = re.compile(r"^\s*(?:#\s*::\s*(snt\d+|id|tok|document)|::\s*(snt\d+)|\([a-z]\d*[a-z]*\s*/\s*[^\s()]+)")
_NIF_SUBJ_RX = re.compile(r"^\s*(?:@prefix\s+([A-Za-z0-9_-]*):|<(?:https?://|urn:|file://|#)([^>\s]+)>)")


def extract_apertium_umr_ling_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        xm = _APERTIUM_XML_RX.match(line)
        if xm:
            tag = xm.group(1)
            nm_m = re.search(r'(?:n|c|comment|weight)\s*=\s*"([^"]+)"', xm.group(2))
            nm = f"{tag}_{nm_m.group(1)}" if nm_m else f"{tag}_L{idx}"
            kind = "function" if tag in {"def-macro", "rule"} else "block"
            _append_anchor(anchors, idx, kind, _slug(nm), line.strip())
            continue
        pm = _PMSCRIPT_DEF_RX.match(line)
        if pm:
            _append_anchor(anchors, idx, "function" if pm.group(1) == "Define" else "const", _slug(f"{pm.group(1).lower()}_{pm.group(2)}"), line.strip())
            continue
        um = _UMR_SEC_RX.match(line)
        if um:
            lbl = um.group(1) or um.group(2) or f"graph_L{idx}"
            _append_anchor(anchors, idx, "block", _slug(f"umr_{lbl}"), line.strip())
            continue
        nm_m = _NIF_SUBJ_RX.match(line)
        if nm_m:
            lbl = nm_m.group(1) or nm_m.group(2).rsplit("/", 1)[-1]
            _append_anchor(anchors, idx, "block", _slug(f"nif_{lbl or idx}"), line.strip())
    return _anchors_to_events(lines, path, "ling", anchors, band)


# 5. Formal B-Method XML, HSAIL/SAIR IR, Stratego ATerm & Hets (.bxml/.ebm/.hsail/.sair/.aterm/.het)
_BXML_TAG_RX = re.compile(
    r"^\s*<(Machine|Refinement|Implementation|Sees|Includes|Imports|Uses|Extends|Sets|Concrete_Constants|Abstract_Constants|Properties|Abstract_Variables|Concrete_Variables|Invariant|Initialisation|Operations|Operation|Local_Operations|Assertions)\b([^>]*)"
)
_HSAIL_DECL_RX = re.compile(
    r"^\s*(?:decl\s+|prog\s+|module\s+)?(version|kernel|function|indirect\s+function|global_u\d+|group_u\d+|readonly_u\d+|signature)\s+(&?[A-Za-z0-9_.:$]+)"
)
_HET_DECL_RX = re.compile(r"^\s*(library|logic|spec|view|arch\s+spec|unit\s+spec|refinement|from|alignment|network)\s+([A-Za-z0-9_./-]+)")
_SAIR_FUNC_RX = re.compile(r"^\s*(?:func\.func|func|sair\.program|module)\s+(@?[A-Za-z0-9_.$]+)?")


def extract_bmethod_hsail_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        bm = _BXML_TAG_RX.match(line)
        if bm:
            tag = bm.group(1)
            nm_m = re.search(r'name\s*=\s*"([^"]+)"', bm.group(2))
            nm = f"{tag}_{nm_m.group(1)}" if nm_m else tag
            kind = "function" if tag == "Operation" else ("class" if tag in {"Machine", "Refinement", "Implementation"} else "block")
            _append_anchor(anchors, idx, kind, _slug(nm), line.strip())
            continue
        hm = _HSAIL_DECL_RX.match(line)
        if hm:
            kw, nm = hm.group(1).split()[0], hm.group(2)
            kind = "function" if kw in {"kernel", "function", "indirect"} else "const"
            _append_anchor(anchors, idx, kind, _slug(f"{kw}_{nm}"), line.strip())
            continue
        hetm = _HET_DECL_RX.match(line)
        if hetm:
            kw, nm = hetm.group(1).split()[0], hetm.group(2)
            _append_anchor(anchors, idx, "class" if kw in {"spec", "view", "library"} else "block", _slug(f"{kw}_{nm}"), line.strip())
            continue
        sm = _SAIR_FUNC_RX.match(line)
        if sm and sm.group(1):
            _append_anchor(anchors, idx, "function", _slug(f"ir_{sm.group(1)}"), line.strip())
    return _anchors_to_events(lines, path, "formal_ir", anchors, band)
