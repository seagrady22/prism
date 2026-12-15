"""Prism Tier-252 zero-dependency skeleton extractors (#1242-#1246 -> 1,246 Universal Languages, Prism v29.9 · 24,500 OSS REPOS MILESTONE!!):
1. Raku/MoarVM NQP Compiler IR & Raku Test Specs (.nqp/.t6, #1242)
2. EnergyPlus Macro/Report & Honeybee Daylight/Weather (.imf/.hbjson/.wea/.rdd/.mdd/.eio, #1243)
3. Seismology ISC ISF, CTBTO GSE2 & FDSN StationXML (.isf/.gse/.gse2/.fdsnxml, #1244)
4. NASTRAN Bulk Data, Verilog Legacy & NVIDIA NVVM IR (.bulk/.vlg/.nvvm, #1245)
5. CartoCSS Map Styling, PICA+/UNIMARC Cataloging & AccurateRip (.cartocss/.picaplus/.unimarc/.accurip, #1246)
"""
from __future__ import annotations

import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "NQP_RAKU_IR_SUFFIXES",
    "ENERGYPLUS_HBJSON_WEA_SUFFIXES",
    "SEISMO_ISF_GSE2_SUFFIXES",
    "NASTRAN_VLG_NVVM_SUFFIXES",
    "CARTOCSS_PICA_ACCURIP_SUFFIXES",
    "extract_nqp_raku_ir_skeleton",
    "extract_energyplus_hbjson_wea_skeleton",
    "extract_seismo_isf_gse2_skeleton",
    "extract_nastran_vlg_nvvm_skeleton",
    "extract_cartocss_pica_accurip_skeleton",
]

NQP_RAKU_IR_SUFFIXES: frozenset[str] = frozenset({
    ".nqp", ".t6",
})

ENERGYPLUS_HBJSON_WEA_SUFFIXES: frozenset[str] = frozenset({
    ".imf", ".hbjson", ".wea", ".rdd", ".mdd", ".eio",
})

SEISMO_ISF_GSE2_SUFFIXES: frozenset[str] = frozenset({
    ".isf", ".gse", ".gse2", ".fdsnxml",
})

NASTRAN_VLG_NVVM_SUFFIXES: frozenset[str] = frozenset({
    ".bulk", ".vlg", ".nvvm",
})

CARTOCSS_PICA_ACCURIP_SUFFIXES: frozenset[str] = frozenset({
    ".cartocss", ".picaplus", ".unimarc", ".accurip",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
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


_NQP_RX = re.compile(
    r"^\s*(?:"
    r"(?:my|our|proto|multi|only)?\s*(class|role|grammar|module|package|knowhow)\s+([A-Za-z_][A-Za-z0-9_:-]*)"
    r"|(?:my|our|proto|multi|only)?\s*(sub|method|submethod|token|rule|regex)\s+([A-Za-z_!][A-Za-z0-9_:<>*+-]*)"
    r"|(use|need|import)\s+([A-Za-z_][A-Za-z0-9_:-]*)"
    r"|(subtest|plan)\s+(.{1,60})"
    r")",
)


def extract_nqp_raku_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        m = _NQP_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "class", _slug(m.group(2), f"cls_{idx}")
        elif m.group(3):
            kind = "method" if m.group(3) in {"method", "submethod"} else "func"
            nm = _slug(m.group(4), f"fn_{idx}")
        elif m.group(5):
            kind, nm = "imports", _slug(f"{m.group(5)}_{m.group(6)}", f"imp_{idx}")
        else:
            kind, nm = "section", _slug(f"{m.group(7)}_{idx}", f"tst_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "nqp", anchors, band)


_EPLUS_RX = re.compile(
    r"^\s*(?:"
    r"##(def|if|elseif|else|endif|include|set1|fileprefix|eval)\b(.*)"
    r"|([A-Z][A-Za-z0-9:_-]{2,48}),\s*$"
    r"|!\s*<([A-Za-z0-9 _/-]{3,48})>"
    r"|(place|latitude|longitude|time_zone|site_elevation|weather_data_file_units)\s+(.{1,60})"
    r"|\"(type|identifier|display_name|rooms|faces|apertures|doors|shades|properties|energy|radiance)\"\s*:"
    r")",
    re.I,
)


def extract_energyplus_hbjson_wea_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st:
            continue
        m = _EPLUS_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).lower()
            kind = "imports" if kw == "include" else "section"
            nm = _slug(f"ep_{kw}_{idx}", f"imf_{idx}")
        elif m.group(3):
            kind, nm = "class", _slug(f"{m.group(3)}_{idx}", f"obj_{idx}")
        elif m.group(4):
            kind, nm = "section", _slug(m.group(4), f"eio_{idx}")
        elif m.group(5):
            kind, nm = "const", _slug(f"{m.group(5).lower()}_{m.group(6)[:20]}", f"wea_{idx}")
        else:
            kind, nm = "section", _slug(f"{m.group(7)}_{idx}", f"hb_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "epl", anchors, band)


_SEISMO_ISF_RX = re.compile(
    r"^\s*(?:"
    r"(BEGIN\s+GSE\d\.\d|DATA_TYPE|WID2|STA2|DAT2|CHK2|STOP|EVENT|ORIGIN|MAGNITUDE|PHASE)\b(.*)"
    r"|<(FDSNStationXML|Network|Station|Channel|Response|Stage|PolesZeros|Coefficients|InstrumentSensitivity)\b([^>]{0,80})>"
    r")",
    re.I,
)


def extract_seismo_isf_gse2_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        m = _SEISMO_ISF_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).split()[0].upper()
            kind = "class" if kw in {"BEGIN", "EVENT", "WID2", "STA2"} else "section"
            nm = _slug(f"{kw.lower()}_{(m.group(2) or '').strip()[:20] or idx}", f"gs_{idx}")
        else:
            tag = m.group(3)
            kind = "class" if tag in {"FDSNStationXML", "Network", "Station", "Channel"} else "section"
            nm = _slug(f"{tag}_{idx}", f"fd_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "gse", anchors, band)


_NASTRAN_VLG_RX = re.compile(
    r"^\s*(?:"
    r"(BEGIN\s+BULK|CEND|ENDDATA|SOL|SUBCASE|GRID|CHEXA|CTETRA|CQUAD4|CTRIA3|CBAR|CBEAM|MAT1|PSHELL|PSOLID|SPC1|FORCE|MOMENT|RBE2|RBE3)\b"
    r"|(module|primitive|macromodule|function|task)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|(define|declare)\s+[^@\n]*@([A-Za-z0-9_.$]+)\s*\("
    r"|!([A-Za-z0-9_.-]+)\s*=\s*!"
    r")",
)


def extract_nastran_vlg_nvvm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("$", ";", "//")):
            continue
        m = _NASTRAN_VLG_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).split()[0].lower()
            kind = "class" if kw in {"begin", "subcase", "mat1", "pshell", "psolid"} else "section"
            nm = _slug(f"{kw}_{idx}", f"na_{idx}")
        elif m.group(2):
            kw = m.group(2)
            kind = "class" if kw in {"module", "primitive", "macromodule"} else "func"
            nm = _slug(m.group(3), f"vl_{idx}")
        elif m.group(4):
            kind, nm = "func", _slug(m.group(5), f"nv_{idx}")
        else:
            kind, nm = "const", _slug(f"md_{m.group(6)}", f"md_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "nvl", anchors, band)


_CARTO_PICA_RX = re.compile(
    r"^\s*(?:"
    r"(@[A-Za-z_][A-Za-z0-9_-]*)\s*:\s*([^;]{1,60});"
    r"|([#.][A-Za-z_][A-Za-z0-9_:-]*(?:\[[^\]]*\])?)\s*\{"
    r"|(0\d{2}[A-Z@]|1\d{2}[A-Z@]|2\d{2}[A-Z@])\s+(.{1,60})"
    r"|(Track\s+\d+|Disc\s+\d+|Exact Audio Copy|AccurateRip)\b(.*)"
    r")",
    re.I,
)


def extract_cartocss_pica_accurip_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("//", "/*", "# ")):
            continue
        m = _CARTO_PICA_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "const", _slug(m.group(1).lstrip("@"), f"var_{idx}")
        elif m.group(3):
            kind, nm = "class", _slug(m.group(3), f"sel_{idx}")
        elif m.group(4):
            kind, nm = "section", _slug(f"pica_{m.group(4)}_{idx}", f"pc_{idx}")
        else:
            kind, nm = "section", _slug(f"{m.group(6).lower()}_{idx}", f"ar_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "crt", anchors, band)
