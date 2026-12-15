"""Prism Tier-257 zero-dependency skeleton extractors (#1267-#1271 -> 1,271 Universal Languages, Prism v30.4 · HISTORIC 25,000 OSS REPOS MILESTONE!!):
1. NMR Structural Biology: CYANA/XEASY Restraints & Bruker JCAMP (.upl/.aco/.xeasy/.cya/.acqus/.procs/.peaks, #1267)
2. Geoscience WITSML/PRODML/RESQML, GSLIB & Hydrology Reports (.witsml/.prodml/.resqml/.gslib/.rpt/.esmf, #1268)
3. IAU Minor Planet Center ADES Astrometry & Orbital Residuals (.ades/.rwo/.mpc/.jpl/.grf, #1269)
4. GNSS Troposphere/NMEA, CDO Grid Descriptions & Powder XRD (.trop/.nme/.cdo/.xy/.mdi/.cpi, #1270)
5. CLI & Scientific Tool RC Configs (.ackrc/.sqliterc/.octaverc/.bcrc/.tflint/.mailrc, #1271)
"""
from __future__ import annotations

import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton import SkeletonEvent, infer_se_band

__all__ = [
    "NMR_CYANA_BRUKER_SUFFIXES",
    "WITSML_GSLIB_GEO_SUFFIXES",
    "MPC_ADES_ASTRO_SUFFIXES",
    "GNSS_CDO_XRD_SUFFIXES",
    "CLI_SCI_TOOL_RC_SUFFIXES",
    "extract_nmr_cyana_bruker_skeleton",
    "extract_witsml_gslib_geo_skeleton",
    "extract_mpc_ades_astro_skeleton",
    "extract_gnss_cdo_xrd_skeleton",
    "extract_cli_sci_tool_rc_skeleton",
]

NMR_CYANA_BRUKER_SUFFIXES: frozenset[str] = frozenset({
    ".upl", ".aco", ".xeasy", ".cya", ".acqus", ".procs", ".peaks",
})

WITSML_GSLIB_GEO_SUFFIXES: frozenset[str] = frozenset({
    ".witsml", ".prodml", ".resqml", ".gslib", ".rpt", ".esmf",
})

MPC_ADES_ASTRO_SUFFIXES: frozenset[str] = frozenset({
    ".ades", ".rwo", ".mpc", ".jpl", ".grf",
})

GNSS_CDO_XRD_SUFFIXES: frozenset[str] = frozenset({
    ".trop", ".nme", ".cdo", ".xy", ".mdi", ".cpi",
})

CLI_SCI_TOOL_RC_SUFFIXES: frozenset[str] = frozenset({
    ".ackrc", ".sqliterc", ".octaverc", ".bcrc", ".tflint", ".mailrc",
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


# 1. NMR Structural Biology: CYANA/XEASY Restraints & Bruker JCAMP (.upl/.aco/.xeasy/.cya/.acqus/.procs/.peaks)
_JCAMP_PARAM_RX = re.compile(r"^##\$?([A-Za-z0-9_ -]{1,40})\s*=")
_CYANA_MACRO_RX = re.compile(r"^\s*(subroutine|end|read|write|anneal|calc_all|peaks|restraints|cyanalib)\b\s*([A-Za-z0-9_.-]*)")
_UPL_RES_RX = re.compile(r"^\s*(\d+)\s+([A-Z]{2,4})\s+([A-Za-z0-9_']+)\s+(?:\d+\s+[A-Z]{2,4}|[+-]?\d+(?:\.\d+)?)")


def extract_nmr_cyana_bruker_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    last_res: str | None = None
    for idx, line in enumerate(lines, 1):
        jm = _JCAMP_PARAM_RX.match(line)
        if jm:
            _append_anchor(anchors, idx, "const", _slug(f"nmr_{jm.group(1)}"), line.strip())
            continue
        cm = _CYANA_MACRO_RX.match(line)
        if cm and cm.group(1) in {"subroutine", "read", "write", "anneal", "calc_all", "cyanalib"}:
            nm = f"{cm.group(1)}_{cm.group(2)}" if cm.group(2) else f"{cm.group(1)}_L{idx}"
            _append_anchor(anchors, idx, "function" if cm.group(1) == "subroutine" else "block", _slug(nm), line.strip())
            continue
        um = _UPL_RES_RX.match(line)
        if um:
            key = f"{um.group(1)}_{um.group(2)}"
            if key != last_res and (not anchors or idx - anchors[-1][0] >= 12):
                _append_anchor(anchors, idx, "block", _slug(f"res_{key}"), line.strip())
                last_res = key
    return _anchors_to_events(lines, path, "nmr", anchors, band)


# 2. Geoscience WITSML/PRODML/RESQML, GSLIB & Hydrology Reports (.witsml/.prodml/.resqml/.gslib/.rpt/.esmf)
_WITSML_TAG_RX = re.compile(
    r"^\s*<(wells|well|wellbores|wellbore|logs|log|logCurveInfo|trajectories|trajectory|mudLogs|bhaRuns|rig|tubulars|obj_[\w-]+|EpcExternalPartReference|Grid2dRepresentation|UnstructuredGridRepresentation)\b([^>]*)"
)
_RPT_HDR_RX = re.compile(r"^\s*(?:\*{3,}|={3,}|-{4,})\s*$|^\[([A-Za-z0-9 _./-]{2,50})\]\s*$|^\s*(Page\s+\d+|Node\s+Results|Link\s+Results|Subcatchment\s+Runoff|Summary|Timing\s+Summary|Utilization|Resource\s+Summary)\b(.*)$")


def extract_witsml_gslib_geo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        wm = _WITSML_TAG_RX.match(line)
        if wm:
            tag = wm.group(1)
            uid = re.search(r'(?:uid|uuid)\s*=\s*"([^"]+)"', wm.group(2))
            nm = f"{tag}_{uid.group(1)}" if uid else tag
            _append_anchor(anchors, idx, "class" if tag in {"well", "wellbore", "log", "trajectory"} else "block", _slug(nm), line.strip())
            continue
        rm = _RPT_HDR_RX.match(line)
        if rm and (rm.group(1) or rm.group(2)):
            lbl = rm.group(1) or rm.group(2)
            _append_anchor(anchors, idx, "section", _slug(f"sec_{lbl}"), line.strip())
    return _anchors_to_events(lines, path, "georpt", anchors, band)


# 3. IAU Minor Planet Center ADES Astrometry & Orbital Residuals (.ades/.rwo/.mpc/.jpl/.grf)
_ADES_TAG_RX = re.compile(r"^\s*<(ades|obsBlock|obsContext|observatory|submitter|observers|measurers|telescope|software|obsData|optical|radar|offset|occultation)\b")
_ADES_PSV_RX = re.compile(r"^#\s*([a-zA-Z0-9_ -]{2,30})|^!\s*([a-zA-Z0-9_]+)\s+(.*)$")
_GRF_SEC_RX = re.compile(r"^\s*(version|nRows|nColumns|inDegrees|endheader|time)\b(.*)$")


def extract_mpc_ades_astro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        am = _ADES_TAG_RX.match(line)
        if am:
            _append_anchor(anchors, idx, "class" if am.group(1) in {"ades", "obsBlock", "obsData"} else "block", _slug(am.group(1)), line.strip())
            continue
        pm = _ADES_PSV_RX.match(line)
        if pm:
            lbl = pm.group(1) or pm.group(2)
            _append_anchor(anchors, idx, "const", _slug(f"ades_{lbl}"), line.strip())
            continue
        gm = _GRF_SEC_RX.match(line)
        if gm:
            _append_anchor(anchors, idx, "const", _slug(f"hdr_{gm.group(1)}"), line.strip())
    return _anchors_to_events(lines, path, "astro", anchors, band)


# 4. GNSS Troposphere/NMEA, CDO Grid Descriptions & Powder XRD (.trop/.nme/.cdo/.xy/.mdi/.cpi)
_TROP_SEC_RX = re.compile(r"^\s*(?:[+\-]TROP/[A-Z0-9_]+|%=TRO\b|\*[A-Z]{3,}|\$(GP|GN|GL|GA|GB)[A-Z]{3}\b)")
_CDO_KV_RX = re.compile(r"^\s*(gridtype|gridsize|xsize|ysize|xname|yname|xunits|yunits|xfirst|xinc|yfirst|yinc|zaxistype|size|levels|scanningMode|grid_mapping)\s*=")
_XRD_HDR_RX = re.compile(r"^\s*(SCAN_TYPE|START_ANGLE|STEP_SIZE|WAVELENGTH|SAMPLE_ID|COMMENT|DATA|SCANDATA)\b")


def extract_gnss_cdo_xrd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        tm = _TROP_SEC_RX.match(line)
        if tm:
            tok = line.strip().split(",")[0].split()[0].lstrip("$+%-*")
            _append_anchor(anchors, idx, "block", _slug(f"gnss_{tok}"), line.strip())
            continue
        cm = _CDO_KV_RX.match(line)
        if cm:
            _append_anchor(anchors, idx, "const", _slug(f"cdo_{cm.group(1)}"), line.strip())
            continue
        xm = _XRD_HDR_RX.match(line)
        if xm:
            _append_anchor(anchors, idx, "const", _slug(f"xrd_{xm.group(1).lower()}"), line.strip())
    return _anchors_to_events(lines, path, "grid", anchors, band)


# 5. CLI & Scientific Tool RC Configs (.ackrc/.sqliterc/.octaverc/.bcrc/.tflint/.mailrc)
_TOOL_RC_RX = re.compile(
    r"^\s*(?:"
    r"(--[a-zA-Z0-9_-]+(?:=[^\s]+)?)"
    r"|(\.[a-zA-Z_][a-zA-Z0-9_-]*)\b"
    r"|(define|function|set|unset|alias|plugin|rule|config)\s+([A-Za-z0-9_.\"-]+)"
    r")"
)


def extract_cli_sci_tool_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("#", "%", "/*")):
            continue
        m = _TOOL_RC_RX.match(line)
        if m:
            if m.group(1):
                _append_anchor(anchors, idx, "const", _slug(f"opt_{m.group(1).lstrip('-')}"), s)
            elif m.group(2):
                _append_anchor(anchors, idx, "const", _slug(f"cmd_{m.group(2).lstrip('.')}"), s)
            else:
                kw, nm = m.group(3), m.group(4).strip('"')
                kind = "function" if kw in {"define", "function"} else ("class" if kw in {"plugin", "rule", "config"} else "const")
                _append_anchor(anchors, idx, kind, _slug(f"{kw}_{nm}"), s)
    return _anchors_to_events(lines, path, "toolrc", anchors, band)
