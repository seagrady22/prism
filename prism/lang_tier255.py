"""Prism Tier-255 zero-dependency skeleton extractors (#1257-#1261 -> 1,261 Universal Languages, Prism v30.2 · 24,800 OSS REPOS):
1. OGC CityJSON 3D Urban Models & RailML Railway XML (.cityjson/.railml/.openrail, #1257)
2. Quantum Chemistry Gaussian GJC, Z-Matrix & Chemical JSON (.gjc/.zmt/.cjson/.gamout/.nwout, #1258)
3. Bioinformatics GenPept GPFF, HUPO-PSI mzIdentML & UniProt XML (.gpff/.mzidentml/.uniprotxml/.insd/.gbwithparts, #1259)
4. Phonetics Praat PitchTier/Formant, Penman AMR & ELAN PFSX (.pitchtier/.intensitytier/.formant/.penman/.pfsx/.vislcg3, #1260)
5. Formal VeriPB Proofs, UPPAAL NTA & Zsh/Bash Login Profiles (.veripb/.nta/.aldebaran/.zshenv/.bash_logout, #1261)
"""
from __future__ import annotations

import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton import SkeletonEvent, infer_se_band

__all__ = [
    "CITYJSON_RAILML_3D_SUFFIXES",
    "GAUSSIAN_GJC_CJSON_SUFFIXES",
    "GENPEPT_MZIDENTML_BIO_SUFFIXES",
    "PRAAT_PENMAN_PFSX_SUFFIXES",
    "VERIPB_UPPAAL_ZSHENV_SUFFIXES",
    "extract_cityjson_railml_3d_skeleton",
    "extract_gaussian_gjc_cjson_skeleton",
    "extract_genpept_mzidentml_bio_skeleton",
    "extract_praat_penman_pfsx_skeleton",
    "extract_veripb_uppaal_zshenv_skeleton",
]

CITYJSON_RAILML_3D_SUFFIXES: frozenset[str] = frozenset({
    ".cityjson", ".railml", ".openrail",
})

GAUSSIAN_GJC_CJSON_SUFFIXES: frozenset[str] = frozenset({
    ".gjc", ".zmt", ".cjson", ".gamout", ".nwout",
})

GENPEPT_MZIDENTML_BIO_SUFFIXES: frozenset[str] = frozenset({
    ".gpff", ".mzidentml", ".uniprotxml", ".insd", ".gbwithparts",
})

PRAAT_PENMAN_PFSX_SUFFIXES: frozenset[str] = frozenset({
    ".pitchtier", ".intensitytier", ".formant", ".penman", ".pfsx", ".vislcg3",
})

VERIPB_UPPAAL_ZSHENV_SUFFIXES: frozenset[str] = frozenset({
    ".veripb", ".nta", ".aldebaran", ".zshenv", ".bash_logout",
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
) -> None:
    if anchors and anchors[-1][0] == line_no:
        return
    if len(anchors) >= cap and (line_no - anchors[-1][0]) < 120:
        return
    anchors.append((line_no, kind, name, sig))


_CITY_RAIL_RX = re.compile(
    r"^\s*(?:"
    r"\"(type|version|transform|metadata|CityObjects|vertices|appearance|geometry-templates|extensions|children|geometry)\"\s*:"
    r"|<(railml|infrastructure|tracks|track|signals|switches|timetable|trains|train|rollingstock|interlocking|common)\b([^>]{0,80})>"
    r")",
    re.I,
)


def extract_cityjson_railml_3d_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st:
            continue
        m = _CITY_RAIL_RX.match(line)
        if not m:
            continue
        if m.group(1):
            k = m.group(1)
            kind = "class" if k in {"CityObjects", "vertices", "appearance", "geometry-templates"} else "section"
            nm = _slug(f"{k}_{idx}", f"cj_{idx}")
        else:
            tag = m.group(2).lower()
            kind = "class" if tag in {"railml", "infrastructure", "timetable", "rollingstock", "interlocking"} else "section"
            nm = _slug(f"{tag}_{idx}", f"rm_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "cty", anchors, band)


_GJC_RX = re.compile(
    r"^\s*(?:"
    r"%(chk|mem|nprocshared|nproc|oldchk|rwf|nosave|linda)\s*=?\s*(.{0,50})"
    r"|(#+[pntPNT]?\s+[^\n]{2,70})"
    r"|(--Link1--)"
    r"|\"(chemicalJson|atoms|bonds|vibrations|properties|unitCell|basisSet|molecularOrbitals)\"\s*:"
    r"|(SCF DONE|TOTAL ENERGY|FINAL .* ENERGY|EQUILIBRIUM GEOMETRY|NORMAL TERMINATION)\b(.*)"
    r")",
    re.I,
)


def extract_gaussian_gjc_cjson_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st:
            continue
        m = _GJC_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "const", _slug(f"link0_{m.group(1).lower()}", f"l0_{idx}")
        elif m.group(3):
            kind, nm = "class", _slug(f"route_{idx}", f"rt_{idx}")
        elif m.group(4):
            kind, nm = "class", _slug(f"link1_{idx}", f"lk_{idx}")
        elif m.group(5):
            kind, nm = "section", _slug(f"{m.group(5)}_{idx}", f"cj_{idx}")
        else:
            kind, nm = "section", _slug(f"{m.group(6).lower()}_{idx}", f"qc_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "qch", anchors, band)


_GPFF_RX = re.compile(
    r"^\s*(?:"
    r"(LOCUS|DEFINITION|ACCESSION|VERSION|DBSOURCE|KEYWORDS|SOURCE|REFERENCE|COMMENT|FEATURES|ORIGIN|CONTIG)\s+(.{0,60})"
    r"|<(MzIdentML|SequenceCollection|DBSequence|Peptide|PeptideEvidence|AnalysisCollection|AnalysisProtocolCollection|DataCollection|SpectrumIdentificationList|uniprot|entry|protein|gene|organism|feature|sequence)\b([^>]{0,80})>"
    r")",
)


def extract_genpept_mzidentml_bio_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st:
            continue
        m = _GPFF_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1)
            kind = "class" if kw in {"LOCUS", "FEATURES", "ORIGIN"} else "section"
            nm = _slug(f"{kw.lower()}_{m.group(2).split()[0][:20] if m.group(2).split() else idx}", f"gp_{idx}")
        else:
            tag = m.group(3)
            kind = "class" if tag in {"MzIdentML", "SequenceCollection", "DataCollection", "uniprot", "entry"} else "section"
            nm = _slug(f"{tag}_{idx}", f"mz_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "bio", anchors, band)


_PRAAT_PFSX_RX = re.compile(
    r"^\s*(?:"
    r"(File type|Object class|xmin|xmax|points: size|frames: size|points\s*\[\d+\]|frames\s*\[\d+\])\s*[:=]\s*(.*)"
    r"|<(preferences|prefGroup|prefList|pref)\b([^>]{0,80})>"
    r"|(#\s*::(?:id|snt|tok)\s+.{1,60})"
    r"|\(([a-z][0-9]*)\s*/\s*([A-Za-z0-9_-]+)"
    r"|(DELIMITERS|SOFT-DELIMITERS|LIST|SET|SECTION|BEFORE-SECTIONS|AFTER-SECTIONS|REMOVE|SELECT|MAP|ADD|SUBSTITUTE)\b(.*)"
    r")",
)


def extract_praat_penman_pfsx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st:
            continue
        m = _PRAAT_PFSX_RX.match(line)
        if not m:
            continue
        if m.group(1):
            k = m.group(1).lower()
            kind = "class" if k.startswith(("file type", "object class")) else "section"
            nm = _slug(f"{k}_{idx}", f"pr_{idx}")
        elif m.group(3):
            tag = m.group(3)
            attrs = m.group(4) or ""
            km = re.search(r'key\s*=\s*"([^"]{1,36})"', attrs)
            kind = "class" if tag in {"preferences", "prefGroup"} else "const"
            nm = _slug(f"{tag}_{km.group(1)}" if km else f"{tag}_{idx}", f"pf_{idx}")
        elif m.group(5):
            kind, nm = "class", _slug(f"amr_{idx}", f"am_{idx}")
        elif m.group(6):
            kind, nm = "section", _slug(f"{m.group(6)}_{m.group(7)}", f"nd_{idx}")
        else:
            kind, nm = "func", _slug(f"{m.group(8).lower()}_{idx}", f"cg_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "phn", anchors, band)


_VERIPB_ZSH_RX = re.compile(
    r"^\s*(?:"
    r"(pseudo-Boolean proof version|f\s+\d+|red\s+|rup\s+|pol\s+|ia\s+|del\s+|core\s+|solx\s+|soli\s+|output\s+|conclusion\s+|end pseudo-Boolean proof)\b(.*)"
    r"|<(nta|declaration|template|name|location|init|transition|system|queries|query)\b([^>]{0,80})>"
    r"|(des)\s*\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*\)"
    r"|(?:export|typeset|local|alias)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|(?:function\s+)?([A-Za-z_][A-Za-z0-9_-]*)\s*\(\s*\)\s*\{"
    r")",
)


def extract_veripb_uppaal_zshenv_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("#", "*")):
            continue
        m = _VERIPB_ZSH_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).strip().split()[0].lower()
            kind = "class" if kw in {"pseudo-boolean", "output", "conclusion", "end"} else "section"
            nm = _slug(f"{kw}_{idx}", f"pb_{idx}")
        elif m.group(3):
            tag = m.group(3).lower()
            kind = "class" if tag in {"nta", "template", "system", "queries"} else "section"
            nm = _slug(f"{tag}_{idx}", f"up_{idx}")
        elif m.group(5):
            kind, nm = "class", _slug(f"aut_{idx}", f"au_{idx}")
        elif m.group(6):
            kind, nm = "const", _slug(m.group(6), f"env_{idx}")
        else:
            kind, nm = "func", _slug(m.group(7), f"fn_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "vpb", anchors, band)
