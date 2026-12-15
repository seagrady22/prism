"""Prism Tier-259 zero-dependency skeleton extractors (#1277-#1281 -> 1,281 Universal Languages, Prism v30.6 · 25,200 OSS REPOS):
1. C/C++/Verilog LSP, Tag & Debugger RC Configs (.ccls/.ctags/.radare2rc/.cgdbrc/.globalrc/.railsrc/.aprc/.verible, #1277)
2. Bioinformatics GenBank Flat, EMBL XML & InterProScan (.gbf/.emblxml/.interpro, #1278)
3. HPC Nek5000 Spectral CFD, Parallel VTK MultiBlock & Fluent (.nek5000/.box/.pvtm/.fluent, #1279)
4. RF CITIfile S-Parameters, CMU BAP IR & QSopt LP (.citifile/.bap/.qsopt, #1280)
5. ML Vowpal Wabbit, CoNLL-2000/2002 NER & DAISY XML (.vowpal/.conll2000/.conll2002/.daisy, #1281)
"""
from __future__ import annotations

import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton import SkeletonEvent, infer_se_band

__all__ = [
    "CCLS_CTAGS_DEV_RC_SUFFIXES",
    "GBF_EMBLXML_BIO_SUFFIXES",
    "NEK5000_PVTM_CFD_SUFFIXES",
    "CITIFILE_BAP_RF_IR_SUFFIXES",
    "VOWPAL_CONLL_ML_SUFFIXES",
    "extract_ccls_ctags_dev_rc_skeleton",
    "extract_gbf_emblxml_bio_skeleton",
    "extract_nek5000_pvtm_cfd_skeleton",
    "extract_citifile_bap_rf_ir_skeleton",
    "extract_vowpal_conll_ml_skeleton",
]

CCLS_CTAGS_DEV_RC_SUFFIXES: frozenset[str] = frozenset({
    ".ccls", ".ctags", ".radare2rc", ".cgdbrc", ".globalrc", ".railsrc", ".aprc", ".verible",
})

GBF_EMBLXML_BIO_SUFFIXES: frozenset[str] = frozenset({
    ".gbf", ".emblxml", ".interpro",
})

NEK5000_PVTM_CFD_SUFFIXES: frozenset[str] = frozenset({
    ".nek5000", ".box", ".pvtm", ".fluent",
})

CITIFILE_BAP_RF_IR_SUFFIXES: frozenset[str] = frozenset({
    ".citifile", ".bap", ".qsopt",
})

VOWPAL_CONLL_ML_SUFFIXES: frozenset[str] = frozenset({
    ".vowpal", ".conll2000", ".conll2002", ".daisy",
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


# 1. C/C++/Verilog LSP, Tag & Debugger RC Configs (.ccls/.ctags/.radare2rc/.cgdbrc/.globalrc/.railsrc/.aprc/.verible)
_DEVRC_RX = re.compile(
    r"^\s*(?:"
    r"(%[a-z0-9_+-]+|-[IDUWfO][^\s]*|--[a-zA-Z0-9_.-]+(?:=[^\s]+)?)"
    r"|(clang\+\+|clang|gcc|g\+\+|set|map|imap|e|eco|scr\.|asm\.|anal\.)\b"
    r"|([a-zA-Z_][a-zA-Z0-9_.-]{1,36}):\s*\\"
    r")"
)


def extract_ccls_ctags_dev_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("#", "//", '"')):
            continue
        m = _DEVRC_RX.match(line)
        if m:
            tok = (m.group(1) or m.group(2) or m.group(3) or f"opt_{idx}").lstrip("-%")
            _append_anchor(anchors, idx, "const", _slug(f"rc_{tok}"), s)
    return _anchors_to_events(lines, path, "devrc", anchors, band)


# 2. Bioinformatics GenBank Flat, EMBL XML & InterProScan (.gbf/.emblxml/.interpro)
_GBF_SEC_RX = re.compile(r"^(LOCUS|DEFINITION|ACCESSION|VERSION|KEYWORDS|SOURCE|REFERENCE|COMMENT|FEATURES|ORIGIN|CONTIG)\b(.*)$")
_BIOXML_TAG_RX = re.compile(r"^\s*<(entry|feature|protein|protein-matches|matches|hmmer3-match|signature|entry-ac|xref|sequence)\b([^>]*)")


def extract_gbf_emblxml_bio_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        gm = _GBF_SEC_RX.match(line)
        if gm:
            kw = gm.group(1)
            toks = gm.group(2).strip().split()
            nm = f"{kw.lower()}_{toks[0]}" if kw == "LOCUS" and toks else kw.lower()
            _append_anchor(anchors, idx, "section" if kw in {"LOCUS", "FEATURES", "ORIGIN"} else "const", _slug(nm), line.strip())
            continue
        xm = _BIOXML_TAG_RX.match(line)
        if xm:
            tag = xm.group(1)
            aid = re.search(r'(?:accession|id|ac|name)\s*=\s*"([^"]+)"', xm.group(2))
            nm = f"{tag}_{aid.group(1)}" if aid else tag
            _append_anchor(anchors, idx, "class" if tag in {"entry", "protein", "signature"} else "block", _slug(nm), line.strip())
    return _anchors_to_events(lines, path, "bio", anchors, band)


# 3. HPC Nek5000 Spectral CFD, Parallel VTK MultiBlock & Fluent (.nek5000/.box/.pvtm/.fluent)
_NEK_KV_RX = re.compile(r"^\s*(filetemplate|firsttimestep|numtimesteps|version|Box|Cylindrical|Mesh)\b(.*)$", re.IGNORECASE)
_PVTM_TAG_RX = re.compile(r"^\s*<(VTKFile|vtkMultiBlockDataSet|Block|DataSet|Piece)\b([^>]*)")
_FLUENT_CMD_RX = re.compile(r"^\s*(/file|/mesh|/define|/solve|/surface|/report|/display|/parallel|rc|wd|solve|define)\b")


def extract_nek5000_pvtm_cfd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("#", ";")):
            continue
        nm_m = _NEK_KV_RX.match(line)
        if nm_m:
            _append_anchor(anchors, idx, "const", _slug(f"nek_{nm_m.group(1).lower()}"), s)
            continue
        pm = _PVTM_TAG_RX.match(line)
        if pm:
            tag = pm.group(1)
            att = re.search(r'(?:name|index|file)\s*=\s*"([^"]+)"', pm.group(2))
            nm = f"{tag}_{att.group(1)}" if att else tag
            _append_anchor(anchors, idx, "class" if tag in {"VTKFile", "vtkMultiBlockDataSet", "Block"} else "block", _slug(nm), s)
            continue
        fm = _FLUENT_CMD_RX.match(line)
        if fm:
            _append_anchor(anchors, idx, "block", _slug(f"fl_{fm.group(1).lstrip('/')}_L{idx}"), s)
    return _anchors_to_events(lines, path, "cfd", anchors, band)


# 4. RF CITIfile S-Parameters, CMU BAP IR & QSopt LP (.citifile/.bap/.qsopt)
_CITI_RX = re.compile(r"^(CITIFILE|NAME|VAR|DATA|CONSTANT|VAR_LIST_BEGIN|VAR_LIST_END|SEG_LIST_BEGIN|BEGIN|END)\b(.*)$")
_BAP_RX = re.compile(r"^\s*(program|sub|blk|arg|phi|when|goto|call|return)\s+([A-Za-z0-9_@.%-]+)")
_LP_SEC_RX = re.compile(r"^\s*(Minimize|Maximize|Subject\s+To|Bounds|Generals|Binaries|End)\b", re.IGNORECASE)


def extract_citifile_bap_rf_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        cm = _CITI_RX.match(line)
        if cm:
            kw = cm.group(1)
            toks = cm.group(2).strip().split()
            nm = f"{kw.lower()}_{toks[0]}" if toks and kw in {"NAME", "VAR", "DATA", "CONSTANT"} else kw.lower()
            _append_anchor(anchors, idx, "section" if kw in {"CITIFILE", "BEGIN", "VAR_LIST_BEGIN"} else "const", _slug(nm), line.strip())
            continue
        bm = _BAP_RX.match(line)
        if bm and bm.group(1) in {"program", "sub", "blk"}:
            _append_anchor(anchors, idx, "function" if bm.group(1) == "sub" else "block", _slug(f"bap_{bm.group(1)}_{bm.group(2)}"), line.strip())
            continue
        lm = _LP_SEC_RX.match(line)
        if lm:
            _append_anchor(anchors, idx, "section", _slug(f"lp_{lm.group(1).lower()}"), line.strip())
    return _anchors_to_events(lines, path, "rf_ir", anchors, band)


# 5. ML Vowpal Wabbit, CoNLL-2000/2002 NER & DAISY XML (.vowpal/.conll2000/.conll2002/.daisy)
_VW_EX_RX = re.compile(r"^([+-]?\d+(?:\.\d+)?(?:\s+\d+(?:\.\d+)?)?\s+(?:'[^\s|]+)?)\s*\|([A-Za-z0-9_.-]*)")
_DAISY_TAG_RX = re.compile(r"^\s*<(dtbook|book|frontmatter|bodymatter|rearmatter|level[1-6]|doctitle|h[1-6]|smil|seq|par)\b([^>]*)")


def extract_vowpal_conll_ml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        dm = _DAISY_TAG_RX.match(line)
        if dm:
            tag = dm.group(1)
            aid = re.search(r'id\s*=\s*"([^"]+)"', dm.group(2))
            nm = f"{tag}_{aid.group(1)}" if aid else f"{tag}_L{idx}"
            _append_anchor(anchors, idx, "section" if tag.startswith("level") or tag in {"book", "bodymatter"} else "block", _slug(nm), s)
            continue
        if s.startswith("-DOCSTART-"):
            _append_anchor(anchors, idx, "section", _slug(f"docstart_L{idx}"), s)
            continue
        vm = _VW_EX_RX.match(s)
        if vm and (not anchors or idx - anchors[-1][0] >= 25):
            ns = vm.group(2) or "ns"
            _append_anchor(anchors, idx, "block", _slug(f"vw_{ns}_L{idx}"), s)
    return _anchors_to_events(lines, path, "ml_doc", anchors, band)
