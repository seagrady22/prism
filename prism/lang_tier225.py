"""Prism Tier-225 zero-dependency skeleton extractors (#1107-#1111 -> 1,111 Universal Languages, Prism v27.2):
1. Rofi/Dunst/Picom & X11/Wayland WM Configs (.rasi/.dunstrc/.picom/.compton/.i3config/.swayconfig/.openbox/.fluxbox/.icewm, #1107)
2. Harwell-Boeing Sparse Matrix & Medit FEM Mesh (.hb/.rua/.psa/.rsa/.cua/.medit, #1108)
3. Color Grading LUT & SXML/Bencode Specs (.lut/.sxml/.bencode, #1109)
4. Tinker XYZ, HyperChem HIN, Reaction SMILES & QChem Out (.txyz/.hin/.rsmi/.nwc/.qcout/.gout, #1110)
5. Web Archive CDXJ/SURT & Unix Mail/IRC/Rsyncd Configs (.cdxj/.surt/.weechat/.irssi/.mutt/.msmtprc/.isyncrc/.rsyncd, #1111)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "WM_ROFI_DUNST_SUFFIXES",
    "HB_SPARSE_MEDIT_SUFFIXES",
    "LUT_SXML_BENCODE_SUFFIXES",
    "TINKER_HIN_RSMI_SUFFIXES",
    "CDXJ_MAIL_RSYNC_SUFFIXES",
    "extract_wm_rofi_dunst_skeleton",
    "extract_hb_sparse_medit_skeleton",
    "extract_lut_sxml_bencode_skeleton",
    "extract_tinker_hin_rsmi_skeleton",
    "extract_cdxj_mail_rsync_skeleton",
]

WM_ROFI_DUNST_SUFFIXES: frozenset[str] = frozenset({
    ".rasi", ".dunstrc", ".picom", ".compton", ".i3config", ".swayconfig", ".openbox", ".fluxbox", ".icewm",
})

HB_SPARSE_MEDIT_SUFFIXES: frozenset[str] = frozenset({
    ".hb", ".rua", ".psa", ".rsa", ".cua", ".medit",
})

LUT_SXML_BENCODE_SUFFIXES: frozenset[str] = frozenset({
    ".lut", ".sxml", ".bencode",
})

TINKER_HIN_RSMI_SUFFIXES: frozenset[str] = frozenset({
    ".txyz", ".hin", ".rsmi", ".nwc", ".qcout", ".gout",
})

CDXJ_MAIL_RSYNC_SUFFIXES: frozenset[str] = frozenset({
    ".cdxj", ".surt", ".weechat", ".irssi", ".mutt", ".msmtprc", ".isyncrc", ".rsyncd",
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
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if not anchors:
        return _chunk_fallback(lines, path, prefix, band)
    dedup: list[tuple[int, str, str, str]] = []
    seen_ln: set[int] = set()
    for ln, kind, name, sig in sorted(anchors, key=lambda x: x[0]):
        if 1 <= ln <= n and ln not in seen_ln:
            seen_ln.add(ln)
            dedup.append((ln, kind, name, sig))
    if not dedup:
        return _chunk_fallback(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    used: set[str] = set()
    if dedup[0][0] > 1:
        end0 = dedup[0][0] - 1
        sig0 = next((lines[k - 1].strip() for k in range(1, end0 + 1) if lines[k - 1].strip()), f"{prefix} header")
        out.append(_make_ev(lines, path, "block", f"{prefix}:header_L1", 1, end0, sig0, band))
    for idx, (ln, kind, name, sig) in enumerate(dedup):
        nxt = dedup[idx + 1][0] - 1 if idx + 1 < len(dedup) else n
        end = max(ln, nxt)
        cur = ln
        part = 0
        while cur <= end:
            ce = min(end, cur + max_span - 1)
            base_id = f"{prefix}:{name}" if part == 0 else f"{prefix}:{name}_p{part + 1}"
            eid = base_id if base_id not in used else f"{base_id}_L{cur}"
            used.add(eid)
            s_txt = sig if part == 0 else f"{sig} (part {part + 1})"
            out.append(_make_ev(lines, path, kind, eid, cur, ce, s_txt, band))
            cur = ce + 1
            part += 1
    return tuple(out)


_WM_RX = re.compile(r"^\s*(?:([*#.]?[A-Za-z0-9_@.,:\s-]+?)\s*\{|\[([^\]]+)\]|(set|bindsym|mode|bar|exec|exec_always|menu|prog)\s+(\S+)|([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*)")
_HB_RX = re.compile(r"^\s*(?:(MeshVersionFormatted|Dimension|Vertices|Triangles|Tetrahedra|Edges|Corners|Normals|End)\b|([A-Z]{3})\s+\d+)")
_LUT_RX = re.compile(r"^\s*(?:(TITLE|LUT_1D_SIZE|LUT_3D_SIZE|DOMAIN_MIN|DOMAIN_MAX|Input|Output|3DMESH)\b|\(\s*([A-Za-z_*][A-Za-z0-9_:*!-]*))")
_CHM_RX = re.compile(r"^\s*(?:(mol|endmol|forcefield|sys|box|start|geometry|basis|task|scf|dft)\b|(?:Entering Gaussian System|Welcome to Q-Chem|Normal termination))", re.I)
_CDX_RX = re.compile(r"^\s*(?:\[([^\]]+)\]|(account|set|macro|bind|color|folder-hook|MaildirStore|IMAPStore|Channel)\s+(\S+)|([a-z0-9,.-]+\)\S*)\s+\d{14}\b)")


def extract_wm_rofi_dunst_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "rasi"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 45:
            break
        m = _WM_RX.match(ln)
        if m:
            if m.group(1) and not m.group(1).strip().startswith(("//", "/*", "#")):
                anchors.append((i, "block", f"rule_{_slug(m.group(1)[:28])}", ln))
            elif m.group(2):
                anchors.append((i, "block", f"sec_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "const", f"{m.group(3)}_{_slug(m.group(4)[:24])}", ln))
            elif m.group(5) and not ln[0].isspace() and len(anchors) < 30:
                anchors.append((i, "const", f"opt_{_slug(m.group(5))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_hb_sparse_medit_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "hb"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _HB_RX.match(ln)
        if m:
            tok = m.group(1) or m.group(2)
            anchors.append((i, "block", f"sec_{tok.lower()}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_lut_sxml_bencode_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "lut"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 40:
            break
        m = _LUT_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "const", f"lut_{m.group(1).lower()}", ln))
            elif not ln[0].isspace():
                anchors.append((i, "block", f"node_{_slug(m.group(2)[:28])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_tinker_hin_rsmi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "hin"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 40:
            break
        m = _CHM_RX.match(ln)
        if m:
            sec = (m.group(1) or "run").lower()
            anchors.append((i, "block", f"qc_{sec}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_cdxj_mail_rsync_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cdxj"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 40:
            break
        m = _CDX_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"sec_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "const", f"{_slug(m.group(2).lower())}_{_slug(m.group(3)[:24])}", ln))
            else:
                anchors.append((i, "const", f"rec_{_slug(m.group(4)[:28])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
