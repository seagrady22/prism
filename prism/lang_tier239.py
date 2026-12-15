"""Prism Tier-239 zero-dependency skeleton extractors (#1177-#1181 -> 1,181 Universal Languages, Prism v28.6):
1. SLAM Pose-Graph Optimization Specs (.g2o/.toro, #1177)
2. Kaldi ASR, Thrax FST & Darknet/YOLO Specs (.kaldi/.scp/.thrax/.names/.data/.ud, #1178)
3. Infra Audit, Policy & OpenWRT/OpenOCD Specs (.openwrt/.openocd/.aide/.ossec/.opa/.gatekeeper/.goss/.serverspec, #1179)
4. Compiler Lowering IR, Lambda & ESSL Specs (.cranelift/.vcode/.jbc/.kir/.lambda/.anf/.tac/.essl, #1180)
5. ZenScript, Xbase, Fantom, QEF & TMB Specs (.zen/.xbase/.fant/.qef/.tiled/.tmb, #1181)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "SLAM_POSE_GRAPH_SUFFIXES",
    "KALDI_THRAX_DARKNET_SUFFIXES",
    "INFRA_AUDIT_OPENOCD_SUFFIXES",
    "COMPILER_IR_LAMBDA_ESSL_SUFFIXES",
    "ZENSCRIPT_XBASE_QEF_SUFFIXES",
    "extract_slam_pose_graph_skeleton",
    "extract_kaldi_thrax_darknet_skeleton",
    "extract_infra_audit_openocd_skeleton",
    "extract_compiler_ir_lambda_essl_skeleton",
    "extract_zenscript_xbase_qef_skeleton",
]

SLAM_POSE_GRAPH_SUFFIXES: frozenset[str] = frozenset({
    ".g2o", ".toro",
})

KALDI_THRAX_DARKNET_SUFFIXES: frozenset[str] = frozenset({
    ".kaldi", ".scp", ".thrax", ".names", ".data", ".ud",
})

INFRA_AUDIT_OPENOCD_SUFFIXES: frozenset[str] = frozenset({
    ".openwrt", ".openocd", ".aide", ".ossec", ".opa", ".gatekeeper", ".goss", ".serverspec",
})

COMPILER_IR_LAMBDA_ESSL_SUFFIXES: frozenset[str] = frozenset({
    ".cranelift", ".vcode", ".jbc", ".kir", ".lambda", ".anf", ".tac", ".essl",
})

ZENSCRIPT_XBASE_QEF_SUFFIXES: frozenset[str] = frozenset({
    ".zen", ".xbase", ".fant", ".qef", ".tiled", ".tmb",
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


_SLAM_RX = re.compile(
    r"^\s*(VERTEX[A-Z0-9_:]*|EDGE[A-Z0-9_:]*|PARAMS_[A-Z0-9_:]*|FIX|EQUIV|ROBOTLASER\d*|ODOM)\s+([^\r\n]*)"
)


def extract_slam_pose_graph_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1177 g2o & TORO SLAM pose-graph optimization files."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "g2o"
    anchors: list[tuple[int, str, str, str]] = []
    last_tag = ""
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith("#"):
            continue
        m = _SLAM_RX.match(raw)
        if m:
            tag = m.group(1)
            if tag != last_tag or not anchors or (i - anchors[-1][0]) >= 120:
                last_tag = tag
                rest = m.group(2).split()
                vid = rest[0] if rest else f"L{i}"
                _append_anchor(anchors, i, "block", _slug(f"{tag}_{vid}", f"L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_KALDI_RX = re.compile(
    r"^\s*(?:"
    r"(?:export\s+)?(func|import)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|export\s+([A-Za-z_][A-Za-z0-9_]*)\s*="
    r"|([A-Za-z_][A-Za-z0-9_.-]*)\s*=\s*(.+)"
    r"|<([A-Za-z][A-Za-z0-9_]+)>\s*"
    r"|#\s*(sent_id|text)\s*=\s*([^\r\n]+)"
    r"|([A-Za-z0-9_.:/-]+)\s+(\S+)"
    r")"
)


def extract_kaldi_thrax_darknet_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1178 Kaldi ASR scripts, Thrax FST grammars, Darknet/YOLO .names/.data & UD files."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "thrax"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or (st.startswith("#") and not st.startswith(("# sent_id", "# text"))):
            continue
        m = _KALDI_RX.match(raw)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "func" if m.group(1) == "func" else "const", _slug(f"{m.group(1)}_{m.group(2)}", f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "const", _slug(f"export_{m.group(3)}", f"L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "const", _slug(m.group(4), f"kv_L{i}"), st)
            elif m.group(6):
                _append_anchor(anchors, i, "block", _slug(m.group(6), f"sec_L{i}"), st)
            elif m.group(7):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(7)}_{m.group(8)[:24]}", f"ud_L{i}"), st)
            elif m.group(9) and (not anchors or (i - anchors[-1][0]) >= 30):
                _append_anchor(anchors, i, "const", _slug(m.group(9)[:28], f"row_L{i}"), st)
        elif ext == "names" and (not anchors or (i - anchors[-1][0]) >= 20):
            _append_anchor(anchors, i, "const", _slug(st[:28], f"cls_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_AUDIT_OPS_RX = re.compile(
    r"^\s*(?:"
    r"(proc|source|adapter|transport|jtag|swd|target|flash|reset_config|config)\s+([A-Za-z0-9_ .:/\"'-]+)"
    r"|(package|import|default|allow|deny|violation)\b(?:\s+([A-Za-z0-9_.\[\]-]+))?"
    r"|<([A-Za-z_][A-Za-z0-9_.:-]*)\b[^>]*?(?:id|name)=[\"']([^\"']+)[\"']"
    r"|(describe|context|it)\s+[\"']([^\"']+)[\"']"
    r"|(@@define|@@ifdef|@@ifndef|database_in|database_out)\s+([^\r\n]+)"
    r"|([A-Za-z_][A-Za-z0-9_.-]*)\s*(?:=|:)\s*(.*)"
    r")"
)


def extract_infra_audit_openocd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1179 OpenWRT, OpenOCD, AIDE, OSSEC, OPA/Gatekeeper, Goss & Serverspec specs."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "openocd"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("#", "//", "<!--")):
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        m = _AUDIT_OPS_RX.match(raw)
        if m:
            if m.group(1):
                kw = m.group(1)
                _append_anchor(anchors, i, "func" if kw == "proc" else "block", _slug(f"{kw}_{m.group(2)[:22]}", f"L{i}"), st)
            elif m.group(3):
                nm = f"{m.group(3)}_{(m.group(4) or '')[:20]}".strip("_")
                _append_anchor(anchors, i, "func" if m.group(3) in ("allow", "deny", "violation") else "const", _slug(nm, f"L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(5)}_{m.group(6)}", f"xml_L{i}"), st)
            elif m.group(7):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(7)}_{m.group(8)[:24]}", f"spec_L{i}"), st)
            elif m.group(9):
                _append_anchor(anchors, i, "const", _slug(f"{m.group(9)}_{m.group(10)[:20]}", f"aide_L{i}"), st)
            elif m.group(11) and indent == 0:
                _append_anchor(anchors, i, "const", _slug(m.group(11), f"k_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_IR_ESSL_RX = re.compile(
    r"^\s*(?:"
    r"(function|fn|func|define|def|let|proc|method|class|struct|uniform|attribute|varying|in|out)\s+([%$@A-Za-z_][A-Za-z0-9_.:-]*)"
    r"|(block\d+|bb\d+|L[0-9A-Za-z_]+)\s*(?:\([^)]*\))?:"
    r"|(\.class|\.method|\.field|\.super|\.implements)\s+([^\r\n]+)"
    r"|#\s*(version|extension|define|precision)\s+([^\r\n]+)"
    r"|(?:void|float|vec[234]|mat[234]|int|uint|bool)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
    r")"
)


def extract_compiler_ir_lambda_essl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1180 Cranelift/VCode/JBC/KIR/ANF/TAC IR, Lambda calculus & ESSL shaders."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cranelift"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith((";", "//", "/*", "--")):
            continue
        m = _IR_ESSL_RX.match(raw)
        if m:
            if m.group(1):
                kw = m.group(1)
                kind = "type" if kw in ("class", "struct") else ("const" if kw in ("uniform", "attribute", "varying", "in", "out") else "func")
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{m.group(2)}", f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(m.group(3), f"bb_L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "func" if m.group(4) == ".method" else "type", _slug(f"{m.group(4)}_{m.group(5)[:24]}", f"L{i}"), st)
            elif m.group(6):
                _append_anchor(anchors, i, "const", _slug(f"{m.group(6)}_{m.group(7)[:20]}", f"pp_L{i}"), st)
            elif m.group(8):
                _append_anchor(anchors, i, "func", _slug(m.group(8), f"fn_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_ZEN_XBASE_RX = re.compile(
    r"^\s*(?:"
    r"(?:(?:public|private|protected|internal|static|abstract|final|override|const|virtual)\s+)*"
    r"(class|mixin|enum|interface|struct|facet|package|import|using)\s+([A-Za-z_][A-Za-z0-9_.:-]*)"
    r"|(?:(?:public|private|protected|static|global)\s+)*(function|fn|def|fun)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|(?:val|var|global|static)\s+([A-Za-z_][A-Za-z0-9_]*)\b"
    r"|(Qubicle\s+Exchange|Version|Scale|ColorMap|Matrix|DATA_VECTOR|DATA_MATRIX|PARAMETER|PARAMETER_VECTOR|REPORT|ADREPORT)\b\s*([^\r\n]*)"
    r"|<([A-Za-z_][A-Za-z0-9_.:-]*)\b[^>]*?(?:name|id)=[\"']([^\"']+)[\"']"
    r")"
)


def extract_zenscript_xbase_qef_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1181 ZenScript, Xbase, Fantom, Qubicle QEF, Tiled & TMB statistical templates."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "zen"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("//", "/*", "#", "--", "<!--")):
            continue
        m = _ZEN_XBASE_RX.match(raw)
        if m:
            if m.group(1):
                kw = m.group(1)
                kind = "type" if kw in ("class", "mixin", "enum", "interface", "struct", "facet") else "const"
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{m.group(2)}", f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "func", _slug(m.group(4), f"fn_L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "const", _slug(m.group(5), f"var_L{i}"), st)
            elif m.group(6):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(6)}_{m.group(7)[:18]}", f"L{i}"), st)
            elif m.group(8):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(8)}_{m.group(9)}", f"xml_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)
