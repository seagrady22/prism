"""Prism Tier-194 zero-dependency skeleton extractors (#952-#956 -> 956 Universal Languages, Prism v24.1):
1. PulseAudio Daemon Scripts (.pa) & ALSA Sound Configs (.pa/.asoundrc/.drm, #952)
2. Gerris CFD (.gfs), MOOSE Multiphysics (.moose) & NASA XSPEC (.xcm) (#953)
3. MSBuild VS Project Filters (.filters) & Keil uVision (.uvproj) (#954)
4. ARPA N-Gram Language Models (.arpa) & HTK Master Label Files (.mlf) (#955)
5. CVRPLIB Vehicle Routing (.vrp) & Portable Draughts/Bridge Notation (.pdn/.pbn) (#956)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "PULSEAUDIO_ALSA_SUFFIXES",
    "GERRIS_MOOSE_XSPEC_SUFFIXES",
    "VS_FILTERS_KEIL_UVPROJ_SUFFIXES",
    "ARPA_NGRAM_HTK_MLF_SUFFIXES",
    "CVRPLIB_VRP_PDN_PBN_SUFFIXES",
    "extract_pulseaudio_alsa_skeleton",
    "extract_gerris_moose_xspec_skeleton",
    "extract_vs_filters_keil_uvproj_skeleton",
    "extract_arpa_ngram_htk_mlf_skeleton",
    "extract_cvrplib_vrp_pdn_pbn_skeleton",
]

PULSEAUDIO_ALSA_SUFFIXES: frozenset[str] = frozenset({
    ".pa", ".asoundrc", ".drm",
})

GERRIS_MOOSE_XSPEC_SUFFIXES: frozenset[str] = frozenset({
    ".gfs", ".moose", ".xcm",
})

VS_FILTERS_KEIL_UVPROJ_SUFFIXES: frozenset[str] = frozenset({
    ".filters", ".uvproj",
})

ARPA_NGRAM_HTK_MLF_SUFFIXES: frozenset[str] = frozenset({
    ".arpa", ".mlf",
})

CVRPLIB_VRP_PDN_PBN_SUFFIXES: frozenset[str] = frozenset({
    ".vrp", ".pdn", ".pbn",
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
# 1. PulseAudio Daemon Scripts (.pa) & ALSA Sound Configs (#952)
# ---------------------------------------------------------------------------
_PA_CMD_RX = re.compile(
    r"^\s*(\.ifexists|\.include|\.nofail|\.fail|load-module|unload-module|set-default-sink|set-default-source|set-sink-volume|set-card-profile|update-sink-proplist|add-autoload-sink)\b(.*)$"
)
_ALSA_BLK_RX = re.compile(r"^\s*(pcm|ctl|defaults|cards|hooks)\.[A-Za-z0-9_!-]+\s*\{?")


def extract_pulseaudio_alsa_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "pa"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if ext == ".asoundrc":
            m = _ALSA_BLK_RX.match(ln)
            if m:
                anchors.append((idx, "config", _slug(s.split("{")[0].strip()), s))
            continue
        m_p = _PA_CMD_RX.match(ln)
        if m_p:
            kw, rest = m_p.group(1), m_p.group(2).strip()
            tok = _slug(rest.split()[0]) if rest else _slug(kw)
            if kw in (".ifexists", ".include", "load-module", "set-default-sink", "set-default-source") or not anchors or (idx - anchors[-1][0]) >= 6:
                anchors.append((idx, "imports" if kw in (".include", "load-module") else "config", f"{_slug(kw)}_{tok}", s))
    return _emit_anchored(lines, path, pfx, band or "MEDIA", anchors)


# ---------------------------------------------------------------------------
# 2. Gerris CFD (.gfs), MOOSE Multiphysics & NASA XSPEC (.xcm) (#953)
# ---------------------------------------------------------------------------
_GFS_OBJ_RX = re.compile(r"^\s*(Gfs[A-Za-z0-9_]+|Time|Refine\w*|Solid|Init\w*|Source\w*|Variable\w*|Adapt\w*|Event\w*|Output\w*|PhysicalParams|ProjectionParams|ApproxProjectionParams|GModule|Define|Global)\b")
_MOOSE_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]")
_XCM_CMD_RX = re.compile(r"^\s*(data|model|newpar|fit|ignore|notice|statistic|method|abund|xsect|cosmo|plot|cpd|setplot|flux|error|steppar|bayes)\b", re.IGNORECASE)


def extract_gerris_moose_xspec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "gfs"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if ext == ".moose":
            m = _MOOSE_SEC_RX.match(ln)
            if m and m.group(1) != "":
                anchors.append((idx, "config", f"sec_{_slug(m.group(1))}", s))
            continue
        if ext == ".xcm":
            m = _XCM_CMD_RX.match(ln)
            if m and (m.group(1).lower() in ("data", "model", "fit", "plot", "steppar") or not anchors or (idx - anchors[-1][0]) >= 6):
                anchors.append((idx, "function" if m.group(1).lower() in ("model", "fit") else "config", f"{m.group(1).lower()}_L{idx}", s))
            continue
        m_g = _GFS_OBJ_RX.match(ln)
        if m_g:
            kw = m_g.group(1)
            anchors.append((idx, "class" if kw.startswith(("Gfs", "Output", "Adapt")) else "config", f"{_slug(kw)}_L{idx}", s))
    return _emit_anchored(lines, path, pfx, band or "COMPUTE", anchors)


# ---------------------------------------------------------------------------
# 3. MSBuild VS Project Filters (.filters) & Keil uVision (.uvproj) (#954)
# ---------------------------------------------------------------------------
_VS_TAG_RX = re.compile(r"^\s*<(Project|ItemGroup|Filter|Targets|Target|Groups|Group)\b([^>]*)>")
_VS_INC_RX = re.compile(r'\b(?:Include|Name)="([^"]+)"')


def extract_vs_filters_keil_uvproj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "filters"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("<!--"):
            continue
        m = _VS_TAG_RX.match(ln)
        if m:
            tag, attrs = m.group(1), m.group(2)
            am = _VS_INC_RX.search(attrs)
            nm = am.group(1) if am else tag
            if tag in ("Project", "ItemGroup", "Filter", "Target", "Group"):
                anchors.append((idx, "class" if tag in ("Project", "Target") else "config", f"{tag.lower()}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "BUILD", anchors)


# ---------------------------------------------------------------------------
# 4. ARPA N-Gram Language Models (.arpa) & HTK Master Label Files (.mlf) (#955)
# ---------------------------------------------------------------------------
_ARPA_SEC_RX = re.compile(r"^\s*\\(data|end|\d+-grams):?\\?\s*$")
_MLF_FILE_RX = re.compile(r'^"([^"]+)"\s*$')


def extract_arpa_ngram_htk_mlf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "arpa"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s:
            continue
        if ext == ".mlf":
            m = _MLF_FILE_RX.match(s)
            if m:
                anchors.append((idx, "block", f"utt_{_slug(os.path.basename(m.group(1)))}", s))
            continue
        m_a = _ARPA_SEC_RX.match(ln)
        if m_a:
            sec = m_a.group(1)
            if sec != "end":
                anchors.append((idx, "class", f"sec_{_slug(sec)}", s))
    return _emit_anchored(lines, path, pfx, band or "DATA", anchors)


# ---------------------------------------------------------------------------
# 5. CVRPLIB Vehicle Routing (.vrp) & Portable Draughts/Bridge (.pdn/.pbn) (#956)
# ---------------------------------------------------------------------------
_VRP_SEC_RX = re.compile(
    r"^\s*(NAME|TYPE|DIMENSION|EDGE_WEIGHT_TYPE|CAPACITY|NODE_COORD_SECTION|EDGE_WEIGHT_SECTION|DEMAND_SECTION|DEPOT_SECTION|DISPLAY_DATA_SECTION|TOUR_SECTION)\b"
)
_PDN_EVT_RX = re.compile(r'^\s*\[(Event|Site|Date|Round|White|Black|Dealer|Vulnerable|Deal|Auction|Play)\s+"([^"]*)"\]')


def extract_cvrplib_vrp_pdn_pbn_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "vrp"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("%", ";", "#")):
            continue
        if ext in (".pdn", ".pbn"):
            m = _PDN_EVT_RX.match(ln)
            if m and m.group(1) in ("Event", "Deal", "Auction", "Play"):
                anchors.append((idx, "class" if m.group(1) == "Event" else "block", f"{m.group(1).lower()}_{_slug(m.group(2) or str(idx))}", s))
            continue
        m_v = _VRP_SEC_RX.match(ln)
        if m_v:
            kw = m_v.group(1)
            if kw in ("NAME", "NODE_COORD_SECTION", "EDGE_WEIGHT_SECTION", "DEMAND_SECTION", "DEPOT_SECTION", "TOUR_SECTION"):
                anchors.append((idx, "class" if kw == "NAME" else "block", f"sec_{kw.lower()}", s))
    return _emit_anchored(lines, path, pfx, band or "COMPUTE", anchors)
