"""Prism Tier-241 zero-dependency skeleton extractors (#1187-#1191 -> 1,191 Universal Languages, Prism v28.8):
1. Bioinformatics Phred Quality, FASTA-FSA & NCBI Sequin Specs (.qual/.phd/.fsa/.sqn, #1187)
2. Software Supply-Chain Sigstore, DSSE, SWID & Checksum Specs (.sigstore/.dsse/.swid/.minisig/.b2, #1188)
3. systemd Repart/Sysupdate/OOMD & POSIX RPC/Shells Specs (.repart/.sysupdate/.oomd/.homed/.rpc/.shells, #1189)
4. Hardware HLS Dahlia, PipelineC, PyMTL, ROHD & KiCad FP Specs (.dahlia/.pipelinec/.pymtl/.rohd/.kicad_fp, #1190)
5. ASCII/ANSI Scene Art & Text Diagram Specs (.art/.tnd/.xb, #1191)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "BIO_PHRED_SEQUIN_SUFFIXES",
    "SUPPLY_CHAIN_SWID_SUFFIXES",
    "SYSTEMD_REPART_RPC_SUFFIXES",
    "HLS_DAHLIA_KICADFP_SUFFIXES",
    "SCENE_ASCII_ART_SUFFIXES",
    "extract_bio_phred_sequin_skeleton",
    "extract_supply_chain_swid_skeleton",
    "extract_systemd_repart_rpc_skeleton",
    "extract_hls_dahlia_kicadfp_skeleton",
    "extract_scene_ascii_art_skeleton",
]

BIO_PHRED_SEQUIN_SUFFIXES: frozenset[str] = frozenset({
    ".qual", ".phd", ".fsa", ".sqn",
})

SUPPLY_CHAIN_SWID_SUFFIXES: frozenset[str] = frozenset({
    ".sigstore", ".dsse", ".swid", ".minisig", ".b2",
})

SYSTEMD_REPART_RPC_SUFFIXES: frozenset[str] = frozenset({
    ".repart", ".sysupdate", ".oomd", ".homed", ".rpc", ".shells",
})

HLS_DAHLIA_KICADFP_SUFFIXES: frozenset[str] = frozenset({
    ".dahlia", ".pipelinec", ".pymtl", ".rohd", ".kicad_fp",
})

SCENE_ASCII_ART_SUFFIXES: frozenset[str] = frozenset({
    ".art", ".tnd", ".xb",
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


_BIO_PHRED_RX = re.compile(
    r"^\s*(?:"
    r">([^\r\n]+)"
    r"|(BEGIN_SEQUENCE|BEGIN_COMMENT|BEGIN_DNA|BEGIN_QUALITY|END_SEQUENCE|WR\{)\s*([^\r\n]*)"
    r"|(Seq-submit|Seq-entry|Bioseq-set|Bioseq|Seq-annot|Seq-descr)\s*::="
    r")"
)


def extract_bio_phred_sequin_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1187 Bioinformatics Phred quality (.qual/.phd), FASTA (.fsa) & NCBI Sequin (.sqn)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "fsa"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith("#"):
            continue
        m = _BIO_PHRED_RX.match(raw)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "block", _slug(m.group(1).split()[0], f"seq_L{i}"), st)
            elif m.group(2):
                nm = f"{m.group(2)}_{(m.group(3) or '')[:20]}".strip("_")
                _append_anchor(anchors, i, "block", _slug(nm, f"phd_L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "type", _slug(m.group(4), f"sqn_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_SWID_RX = re.compile(
    r"^\s*(?:"
    r"<(SoftwareIdentity|Entity|Meta|Link|Payload|Directory|File|Evidence)\b([^>]*)"
    r"|\"(mediaType|verificationMaterial|dsseEnvelope|messageSignature|payloadType|payload|signatures|tlogEntries)\"\s*:"
    r"|(untrusted\s+comment|trusted\s+comment)\s*:\s*([^\r\n]+)"
    r"|([0-9a-fA-F]{32,128})\s+\*?([^\r\n]+)"
    r")"
)


def extract_supply_chain_swid_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1188 Software supply-chain Sigstore bundles, DSSE envelopes, SWID XML & Minisign/BLAKE2."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "sigstore"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("<!--", "<?", "#")):
            continue
        m = _SWID_RX.match(raw)
        if m:
            if m.group(1):
                am = re.search(r'\b(?:name|tagId|regid)=["\']([^"\']+)["\']', m.group(2))
                nm = f"{m.group(1)}_{am.group(1)[:24]}" if am else f"{m.group(1)}_L{i}"
                _append_anchor(anchors, i, "block", _slug(nm, f"swid_L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "const", _slug(m.group(3), f"fld_L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "const", _slug(f"{m.group(4)}_{m.group(5)[:20]}", f"sig_L{i}"), st)
            elif m.group(6):
                _append_anchor(anchors, i, "const", _slug(m.group(7)[:32], f"hash_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_SYS_REPART_RX = re.compile(
    r"^\s*(?:"
    r"\[([A-Za-z0-9_ .:/-]+)\]\s*$"
    r"|([A-Za-z][A-Za-z0-9_.-]*)\s*=\s*(.*)"
    r"|([A-Za-z][A-Za-z0-9_.-]*)\s+(\d+)\b"
    r"|(/[A-Za-z0-9_./+-]+)\s*$"
    r")"
)


def extract_systemd_repart_rpc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1189 systemd Repart/Sysupdate/OOMD/Homed unit configs & POSIX /etc/rpc, /etc/shells."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "repart"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("#", ";")):
            continue
        m = _SYS_REPART_RX.match(raw)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "block", _slug(m.group(1), f"sec_L{i}"), st)
            elif m.group(2) and (not anchors or (i - anchors[-1][0]) >= 6):
                _append_anchor(anchors, i, "const", _slug(m.group(2), f"kv_L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "const", _slug(f"{m.group(4)}_{m.group(5)}", f"rpc_L{i}"), st)
            elif m.group(6):
                _append_anchor(anchors, i, "const", _slug(m.group(6), f"sh_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_HLS_DAHLIA_RX = re.compile(
    r"^\s*(?:"
    r"(def|decl|import|record|class|module|struct|typedef|enum)\s+([A-Za-z_][A-Za-z0-9_.:-]*)"
    r"|\(\s*(footprint|module|fp_text|pad|model|property)\s+\"?([A-Za-z0-9_.:/-]+)"
    r"|#\s*(pragma|include|define)\s+([^\r\n]+)"
    r"|(?:static\s+|inline\s+)?(?:void|u?int\d+_t|float|double|bool|[A-Za-z_][A-Za-z0-9_]*_t)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
    r")"
)


def extract_hls_dahlia_kicadfp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1190 Hardware HLS Dahlia, PipelineC, PyMTL, ROHD & KiCad footprint specs."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "dahlia"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("//", "/*", "#", "--")) and not st.startswith(("#pragma", "#include", "#define")):
            continue
        m = _HLS_DAHLIA_RX.match(raw)
        if m:
            if m.group(1):
                kw = m.group(1)
                kind = "func" if kw in ("def", "decl") else ("type" if kw in ("record", "class", "module", "struct", "typedef", "enum") else "const")
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{m.group(2)}", f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(3)}_{m.group(4)[:20]}", f"fp_L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "const", _slug(f"{m.group(5)}_{m.group(6)[:20]}", f"pp_L{i}"), st)
            elif m.group(7):
                _append_anchor(anchors, i, "func", _slug(m.group(7), f"fn_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_ART_SEC_RX = re.compile(
    r"^\s*(?:"
    r"([A-Za-z][A-Za-z0-9 _.-]{1,32})\s*:\s*([^\r\n]+)"
    r"|={3,}\s*([^=\r\n]{2,40})\s*={3,}"
    r"|\[([A-Za-z0-9_ .:-]+)\]\s*$"
    r")"
)


def extract_scene_ascii_art_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1191 ASCII/ANSI scene art & text diagram specs (.art/.tnd/.xb)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "art"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st:
            continue
        m = _ART_SEC_RX.match(raw)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "const", _slug(m.group(1), f"meta_L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(m.group(3), f"sec_L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "block", _slug(m.group(4), f"blk_L{i}"), st)
        elif not anchors or (i - anchors[-1][0]) >= 60:
            _append_anchor(anchors, i, "block", f"frame_L{i}", st)
    return _anchors_to_events(lines, path, ext, anchors, band)
