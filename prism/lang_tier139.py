"""Prism Tier-139 polyglot skeleton extractors (677-681: Optical Raytracing & Lens Design Zemax/CODE-V/OSLO/CGM .zmx/.seq/.len/.ray/.cgm, GZDoom/ZDoom Engine Defs GLDEFS/SBARINFO/DeHackEd/WADInfo .gldefs/.sbarinfo/.dehacked/.wadinfo/.fmf, Financial Messaging ISO-20022/PACS/FIXML .iso20022/.pacs/.fixml/.fpml2, IBM IMS Mainframe DBD/PSB/MFS .dbd/.psb/.mfs/.cob2/.cbl2, WAF ModSecurity SecLang & SELinux/CPE .modsec/.seclang/.selinux/.cpe/.cve/.yara2/.yar2).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_optics_zemax_codev_lens_skeleton",
    "extract_gzdoom_gldefs_dehacked_skeleton",
    "extract_finance_iso20022_fixml_skeleton",
    "extract_ibm_ims_dbd_psb_mfs_skeleton",
    "extract_waf_modsec_seclang_selinux_skeleton",
]

TIER139_SUFFIXES = (
    ".zmx", ".seq", ".len", ".ray", ".cgm",
    ".gldefs", ".sbarinfo", ".dehacked", ".wadinfo", ".fmf",
    ".iso20022", ".pacs", ".fixml", ".fpml2",
    ".dbd", ".psb", ".mfs", ".cob2", ".cbl2",
    ".modsec", ".seclang", ".selinux", ".cpe", ".cve", ".yara2", ".yar2",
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


# 677: Optical Raytracing & Lens Design (.zmx/.seq/.len/.ray/.cgm)
_OPT_RE = re.compile(
    r"^\s*(?:"
    r"(VERS|MODE|NAME|UNIT|ENPD|WAVL|FLOA|MFE|TOL|BLNK)\b\s*([^\n]*)"
    r"|(SURF|SRF|SO|SI|S\d+)\s*([^\n]*)"
    r"|(TIT|WL|DIM|EPD|RDM|LEN\s+NEW|GO|LCL\s+NUM|FCT)\b\s*([^\n]*)"
    r"|(BEGMF|BEGPIC|BEGPICBODY|ENDPIC|ENDMF)\b\s*([^\n]*)"
    r")",
    re.IGNORECASE,
)


def extract_optics_zemax_codev_lens_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("!") or st.startswith("#") or st.startswith("//"):
            continue
        m = _OPT_RE.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).upper()
            nm = _clean_ident((m.group(2) or "").split()[0], kw) if (m.group(2) or "").strip() else kw
            anchors.append((idx, "const", f"zmx:{kw}_{nm}"[:56], st))
        elif m.group(3):
            kw = m.group(3).upper()
            arg = _clean_ident((m.group(4) or "").split()[0], "0") if (m.group(4) or "").strip() else f"L{idx}"
            anchors.append((idx, "class", f"opt:{kw}_{arg}"[:56], st))
        elif m.group(5):
            kw = _clean_ident(m.group(5).upper())
            anchors.append((idx, "def" if kw in ("FCT", "GO") else "const", f"cv:{kw}_L{idx}"[:56], st))
        elif m.group(7):
            anchors.append((idx, "class", f"cgm:{m.group(7).upper()}_L{idx}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "optics_lens"), band)


# 678: GZDoom/ZDoom Engine Defs (.gldefs/.sbarinfo/.dehacked/.wadinfo/.fmf)
_DOOM_RE = re.compile(
    r"^\s*(?:"
    r"(pointlight|pulselight|flickerlight|flickerlight2|sectorlight|object|glow|brightmap|skybox|material|hardware\s*shader|statusbar|mugshot|base|height|resolution)\s+([^\s{;]+)"
    r"|(Thing|Frame|Pointer|Weapon|Ammo|Cheat|Misc|Text|Sound|Sprite|Pars|Codeptr)\s+([^\n]+)"
    r"|#(include)\s+[\"']?([^\"'\s]+)"
    r"|(\[[A-Za-z0-9_ .-]+\])\s*$"
    r")",
    re.IGNORECASE,
)


def extract_gzdoom_gldefs_dehacked_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("//") or st.startswith("/*") or st.startswith("#") and not st.lower().startswith("#include"):
            continue
        m = _DOOM_RE.match(line)
        if not m:
            continue
        if m.group(1):
            kw = _clean_ident(m.group(1).lower())
            nm = _clean_ident(m.group(2).strip('"'))
            anchors.append((idx, "class", f"gzd:{kw}_{nm}"[:56], st))
        elif m.group(3):
            kw = m.group(3).lower()
            nm = _clean_ident(m.group(4))
            anchors.append((idx, "class" if kw in ("thing", "weapon", "frame") else "def", f"deh:{kw}_{nm}"[:56], st))
        elif m.group(5):
            anchors.append((idx, "import", f"inc:{_clean_ident(m.group(6))}"[:56], st))
        elif m.group(7):
            anchors.append((idx, "class", f"sec:{_clean_ident(m.group(7))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "doom_defs"), band)


# 679: Financial Messaging ISO-20022/PACS/FIXML (.iso20022/.pacs/.fixml/.fpml2)
_FIN_XML_RE = re.compile(
    r"^\s*<(?:[A-Za-z0-9_-]+:)?(Document|FIToFICstmrCdtTrf|FIToFIPmtStsRpt|BkToCstmrStmt|CstmrCdtTrfInitn|"
    r"GrpHdr|CdtTrfTxInf|PmtInf|TxInfAndSts|Stmt|Ntry|FIXML|Batch|Order|ExecRpt|MktDataFull|PosRpt|TrdCaptRpt|dataDocument|trade)\b([^>]*?)(?:/?>|$)",
    re.IGNORECASE,
)
_FIN_ATTR_RE = re.compile(r"""\b(?:ID|OrdID|ExecID|ClOrdID|Sym|v|id)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


def extract_finance_iso20022_fixml_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("<!--"):
            continue
        m = _FIN_XML_RE.match(line)
        if not m:
            continue
        tag = m.group(1)
        attrs = m.group(2) or ""
        am = _FIN_ATTR_RE.search(attrs)
        ident = _clean_ident(am.group(1), tag) if am else f"L{idx}"
        kind = "class" if tag.lower() in ("document", "fitoficstmrcdttrf", "fixml", "batch", "datadocument", "trade", "grphdr") else "def"
        anchors.append((idx, kind, f"fin:{tag.lower()}_{ident}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "fin_iso20022"), band)


# 680: IBM IMS Mainframe DBD/PSB/MFS (.dbd/.psb/.mfs/.cob2/.cbl2)
_IMS_RE = re.compile(
    r"^(?:"
    r"(?:([A-Za-z0-9@#$]{1,12})\s+)?\s*(DBD|DATASET|AREA|SEGM|LCHILD|FIELD|XDFLD|DBDGEN|PCB|SENSEG|SENFLD|PSBGEN|FMT|DEV|DIV|DPAGE|DFLD|DO|MSG|SEG|MFLD|FMTEND|MSGEND|FINISH|END|COLUMNS|LAYOUT|BUILD)\b([^\n]*)"
    r"|\s*(IDENTIFICATION|ENVIRONMENT|DATA|PROCEDURE)\s+DIVISION\b"
    r"|\s*([A-Z0-9][A-Z0-9-]{1,30})\s+SECTION\."
    r")",
    re.IGNORECASE,
)
_IMS_NAME_RE = re.compile(r"\bNAME\s*=\s*\(?([A-Za-z0-9@#$]+)", re.IGNORECASE)


def extract_ibm_ims_dbd_psb_mfs_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("*"):
            continue
        m = _IMS_RE.match(line)
        if not m:
            continue
        if m.group(2):
            op = m.group(2).upper()
            lbl = m.group(1) or ""
            rest = m.group(3) or ""
            nm_m = _IMS_NAME_RE.search(rest)
            nm = _clean_ident(nm_m.group(1) if nm_m else (lbl or f"L{idx}"))
            if op in ("FIELD", "DFLD", "MFLD") and anchors and anchors[-1][2].startswith(f"ims:{op.lower()}") and idx - anchors[-1][0] < 10:
                continue
            kind = "class" if op in ("DBD", "SEGM", "PCB", "FMT", "MSG", "DPAGE") else "def"
            anchors.append((idx, kind, f"ims:{op.lower()}_{nm}"[:56], st))
        elif m.group(4):
            anchors.append((idx, "class", f"cob:{m.group(4).lower()}_div"[:56], st))
        elif m.group(5):
            anchors.append((idx, "def", f"cob:{_clean_ident(m.group(5))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "ibm_ims"), band)


# 681: WAF ModSecurity SecLang & SELinux/CPE (.modsec/.seclang/.selinux/.cpe/.cve/.yara2/.yar2)
_WAF_RE = re.compile(
    r"^\s*(?:"
    r"(SecRule|SecRuleEngine|SecAction|SecMarker|SecDefaultAction|SecRuleUpdateTargetById|SecRuleRemoveById|Include|IncludeOptional)\s+([^\n]+)"
    r"|(policy_module|gen_require|interface|template|type|attribute|role)\s*\(?\s*([A-Za-z_][A-Za-z0-9_]*)"
    r"|(?:private\s+|global\s+)?rule\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|(?:<cpe-item|<entry)\b[^>]*?\b(?:name|id)\s*=\s*[\"']([^\"']+)[\"']"
    r")",
    re.IGNORECASE,
)
_WAF_ID_RE = re.compile(r"\bid\s*:\s*(\d+)")


def extract_waf_modsec_seclang_selinux_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("#") or st.startswith("<!--"):
            continue
        m = _WAF_RE.match(line)
        if not m:
            continue
        if m.group(1):
            op = m.group(1)
            # Look ahead up to 5 continuation lines for `id:NNNNNN` in SecRule
            rid = ""
            for look in lines[idx - 1 : min(len(lines), idx + 6)]:
                im = _WAF_ID_RE.search(look)
                if im:
                    rid = im.group(1)
                    break
                if not look.rstrip().endswith("\\"):
                    break
            nm = f"id_{rid}" if rid else _clean_ident(m.group(2).split()[0], op.lower())
            kind = "import" if op.lower().startswith("include") else ("class" if op.lower() == "secmarker" else "def")
            anchors.append((idx, kind, f"waf:{op.lower()}_{nm}"[:56], st))
        elif m.group(3):
            kw = m.group(3).lower()
            kind = "class" if kw in ("policy_module", "interface", "template") else "const"
            anchors.append((idx, kind, f"sel:{kw}_{_clean_ident(m.group(4))}"[:56], st))
        elif m.group(5):
            anchors.append((idx, "class", f"yar:{_clean_ident(m.group(5))}"[:56], st))
        elif m.group(6):
            anchors.append((idx, "def", f"sec:{_clean_ident(m.group(6))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "waf_modsec"), band)


