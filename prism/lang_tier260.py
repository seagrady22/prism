"""Prism Tier-260 zero-dependency skeleton extractors (#1282-#1286 -> 1,286 Universal Languages, Prism v30.7 · 25,300 OSS REPOS):
1. Neuroimaging FreeSurfer ROI Labels, AFNI Headers & GIfTI XML (.label/.head/.gii/.gifti/.afni, #1282)
2. Astrophysics AAS Machine-Readable Tables & HEASARC XSPEC (.mrt/.xspec/.lc/.gti/.simbad, #1283)
3. Universal .ignore & Language Version Pin Dotfiles (.ignore/.pyenv-version/.rbenv-version/.tfenv-version, #1284)
4. Metagenomics / Mothur / SILVA Taxonomy & Formal Spec Files (.tax/.frama/.isasl/.kompile/.raise, #1285)
5. Cscope/Etags/RuboCop-Todo & Compiler Flag Configs (.cscope/.etags/.simplecov/.rubocop_todo/.compile_flags, #1286)
"""
from __future__ import annotations

import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton import SkeletonEvent, infer_se_band

__all__ = [
    "FREESURFER_AFNI_NEURO_SUFFIXES",
    "AAS_MRT_XSPEC_ASTRO_SUFFIXES",
    "IGNORE_VER_PIN_RC_SUFFIXES",
    "METAGENOMICS_TAX_FORMAL_SUFFIXES",
    "CSCOPE_RUBOCOP_DEV_SUFFIXES",
    "extract_freesurfer_afni_neuro_skeleton",
    "extract_aas_mrt_xspec_astro_skeleton",
    "extract_ignore_ver_pin_rc_skeleton",
    "extract_metagenomics_tax_formal_skeleton",
    "extract_cscope_rubocop_dev_skeleton",
]

FREESURFER_AFNI_NEURO_SUFFIXES: frozenset[str] = frozenset({
    ".label", ".head", ".gii", ".gifti", ".afni",
})

AAS_MRT_XSPEC_ASTRO_SUFFIXES: frozenset[str] = frozenset({
    ".mrt", ".xspec", ".lc", ".gti", ".simbad",
})

IGNORE_VER_PIN_RC_SUFFIXES: frozenset[str] = frozenset({
    ".ignore", ".pyenv-version", ".rbenv-version", ".tfenv-version",
})

METAGENOMICS_TAX_FORMAL_SUFFIXES: frozenset[str] = frozenset({
    ".tax", ".frama", ".isasl", ".kompile", ".raise",
})

CSCOPE_RUBOCOP_DEV_SUFFIXES: frozenset[str] = frozenset({
    ".cscope", ".etags", ".simplecov", ".rubocop_todo", ".compile_flags",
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


# 1. Neuroimaging FreeSurfer ROI Labels, AFNI Headers & GIfTI XML (.label/.head/.gii/.gifti/.afni)
_AFNI_ATTR_RX = re.compile(r"^\s*(type|name|count)\s*=\s*([A-Za-z0-9_.-]+)")
_GIFTI_TAG_RX = re.compile(r"^\s*<(GIFTI|MetaData|MD|LabelTable|Label|DataArray|CoordinateSystemTransformMatrix)\b([^>]*)")
_FS_HDR_RX = re.compile(r"^#!ascii\s+label\b|^\s*(\d+)\s*$")


def extract_freesurfer_afni_neuro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        gm = _GIFTI_TAG_RX.match(line)
        if gm:
            tag = gm.group(1)
            intent = re.search(r'(?:Intent|Key)\s*=\s*"([^"]+)"', gm.group(2))
            nm = f"{tag}_{intent.group(1)}" if intent else f"{tag}_L{idx}"
            _append_anchor(anchors, idx, "class" if tag in {"GIFTI", "DataArray", "LabelTable"} else "block", _slug(nm), s)
            continue
        am = _AFNI_ATTR_RX.match(line)
        if am and am.group(1) == "name":
            _append_anchor(anchors, idx, "const", _slug(f"afni_{am.group(2)}"), s)
            continue
        if idx <= 3 and _FS_HDR_RX.match(s):
            _append_anchor(anchors, idx, "const", _slug(f"fs_hdr_L{idx}"), s)
    return _anchors_to_events(lines, path, "neuro", anchors, band)


# 2. Astrophysics AAS Machine-Readable Tables & HEASARC XSPEC (.mrt/.xspec/.lc/.gti/.simbad)
_MRT_SEC_RX = re.compile(r"^(Title|Authors|Table|Byte-by-byte Description|Notes|References|Note\s*\(\d+\)):?(.*)$")
_XSPEC_CMD_RX = re.compile(r"^\s*(data|model|newpar|fit|error|statistic|method|cpd|plot|ignore|notice|abund|xsect|cosmo|flux|lumin|save|setplot)\b(.*)$")


def extract_aas_mrt_xspec_astro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("#", "!")):
            continue
        mm = _MRT_SEC_RX.match(s)
        if mm:
            _append_anchor(anchors, idx, "section", _slug(f"mrt_{mm.group(1).lower()}"), s)
            continue
        xm = _XSPEC_CMD_RX.match(line)
        if xm:
            _append_anchor(anchors, idx, "block", _slug(f"xspec_{xm.group(1)}_L{idx}"), s)
    return _anchors_to_events(lines, path, "astro_mrt", anchors, band)


# 3. Universal .ignore & Language Version Pin Dotfiles (.ignore/.pyenv-version/.rbenv-version/.tfenv-version)
def extract_ignore_ver_pin_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        _append_anchor(anchors, idx, "const", _slug(f"rule_{s.lstrip('!/')[:32]}_L{idx}"), s)
    return _anchors_to_events(lines, path, "ignrc", anchors, band)


# 4. Metagenomics / Mothur / SILVA Taxonomy & Formal Spec Files (.tax/.frama/.isasl/.kompile/.raise)
_TAX_LINE_RX = re.compile(r"^([A-Za-z0-9_.:-]+)\t([^\t]+)$")
_FORMAL2_RX = re.compile(r"^\s*(?:scheme|object|class|type|value|variable|axiom|lemma|theorem|module|syntax|rule|configuration|ensures|requires|assigns|behavior)\s+([A-Za-z0-9_.:-]+)")


def extract_metagenomics_tax_formal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        fm = _FORMAL2_RX.match(line)
        if fm:
            _append_anchor(anchors, idx, "block", _slug(f"spec_{fm.group(1)}"), s)
            continue
        tm = _TAX_LINE_RX.match(s)
        if tm and (not anchors or idx - anchors[-1][0] >= 25):
            _append_anchor(anchors, idx, "block", _slug(f"tax_{tm.group(1)}"), s)
    return _anchors_to_events(lines, path, "tax_spec", anchors, band)


# 5. Cscope/Etags/RuboCop-Todo & Compiler Flag Configs (.cscope/.etags/.simplecov/.rubocop_todo/.compile_flags)
_DEV2_RX = re.compile(r"^\s*(?:([A-Za-z0-9_]+/[A-Za-z0-9_]+):|(-[IDUWfO][^\s]*|--[a-zA-Z0-9_.-]+(?:=[^\s]+)?)|(SimpleCov\.start|add_filter|add_group|minimum_coverage)\b)")


def extract_cscope_rubocop_dev_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = source.splitlines()
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        dm = _DEV2_RX.match(line)
        if dm:
            tok = (dm.group(1) or dm.group(2) or dm.group(3) or f"opt_{idx}").lstrip("-")
            _append_anchor(anchors, idx, "const", _slug(f"dev_{tok}"), s)
    return _anchors_to_events(lines, path, "devcfg", anchors, band)
