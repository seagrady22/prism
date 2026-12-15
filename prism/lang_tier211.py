"""Prism Tier-211 zero-dependency skeleton extractors (#1037-#1041 -> 1,041 Universal Languages, Prism v25.8):
1. Raku / Perl 6 Scripts & Test Suites (.pl6/.rakutest, #1037)
2. Puppet EPP Templates & Salt/Ansible Specs (.epp/.salt/.ansible, #1038)
3. Borgo, Myrddin, Chapel & SISAL Systems Source (.borgo/.myr/.chapel/.sisal, #1039)
4. Nim Config, Foreman Proc & Systemd Unit Specs (.nimcfg/.foreman/.systemd, #1040)
5. VASP CONTCAR Geometry & Turbomole Quantum Chem (.contcar/.turbomole, #1041)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "RAKU_PL6_TEST_SUFFIXES",
    "PUPPET_EPP_OPS_SUFFIXES",
    "BORGO_MYR_CHAPEL_SUFFIXES",
    "NIMCFG_SYSTEMD_SUFFIXES",
    "CONTCAR_TURBOMOLE_SUFFIXES",
    "extract_raku_pl6_test_skeleton",
    "extract_puppet_epp_ops_skeleton",
    "extract_borgo_myr_chapel_skeleton",
    "extract_nimcfg_systemd_skeleton",
    "extract_contcar_turbomole_skeleton",
]

RAKU_PL6_TEST_SUFFIXES: frozenset[str] = frozenset({
    ".pl6", ".rakutest",
})

PUPPET_EPP_OPS_SUFFIXES: frozenset[str] = frozenset({
    ".epp", ".salt", ".ansible",
})

BORGO_MYR_CHAPEL_SUFFIXES: frozenset[str] = frozenset({
    ".borgo", ".myr", ".chapel", ".sisal",
})

NIMCFG_SYSTEMD_SUFFIXES: frozenset[str] = frozenset({
    ".nimcfg", ".foreman", ".systemd",
})

CONTCAR_TURBOMOLE_SUFFIXES: frozenset[str] = frozenset({
    ".contcar", ".turbomole",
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


_RAKU_RX = re.compile(
    r"^\s*(?:(use|need|unit\s+module)\s+([A-Za-z0-9_:-]+)|"
    r"(?:our|my|multi|proto)?\s*(class|role|grammar|module|enum|subset)\s+([A-Za-z_][\w:-]*)|"
    r"(?:our|my|multi|proto)?\s*(sub|method|submethod|token|rule|regex|subtest)\s+['\"]?([A-Za-z_][\w:-]*))"
)
_EPP_RX = re.compile(
    r"^\s*(?:<%[-=]?\s*(?:\|\s*([^|]+)\|)?\s*(if|unless|each|case|def)\b|-\s+name:\s*(.+)|([A-Za-z0-9_.-]+)\s*:\s*$)"
)
_SYS_RX = re.compile(
    r"^\s*(?:(use|import|pkg)\s+([A-Za-z0-9_.:/-]+)|"
    r"(?:pub\s+|export\s+)?(struct|enum|trait|module|record|class|type)\s+([A-Za-z_]\w*)|"
    r"(?:pub\s+|export\s+|iter\s+)?(fn|proc|function|const)\s+([A-Za-z_]\w*))"
)
_CFG_RX = re.compile(
    r"^\s*(?:\[([^\]]+)\]|@(if|elif|else|end)\b(.*)|([A-Za-z_][A-Za-z0-9_-]*)\s*:\s*(.+))"
)
_QM_RX = re.compile(
    r"^\s*(?:\$([A-Za-z0-9_.-]+)|(Direct|Cartesian|Selective\s+dynamics)\b)",
    re.I,
)


def extract_raku_pl6_test_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "pl6"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _RAKU_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "imports", f"use_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "class", f"{m.group(3)}_{_slug(m.group(4))}", ln))
            else:
                anchors.append((i, "func", f"{m.group(5)}_{_slug(m.group(6))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_puppet_epp_ops_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "epp"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _EPP_RX.match(ln)
        if m:
            if m.group(2):
                anchors.append((i, "block", f"epp_{m.group(2)}_L{i}", ln))
            elif m.group(3):
                anchors.append((i, "func", f"task_{_slug(m.group(3))}", ln))
            else:
                anchors.append((i, "block", f"sec_{_slug(m.group(4))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_borgo_myr_chapel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "borgo"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _SYS_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "imports", f"{m.group(1)}_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "class", f"{m.group(3)}_{_slug(m.group(4))}", ln))
            else:
                kind = "const" if m.group(5) == "const" else "func"
                anchors.append((i, kind, f"{m.group(5)}_{_slug(m.group(6))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_nimcfg_systemd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "nimcfg"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _CFG_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"sec_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "block", f"cond_{m.group(2)}_L{i}", ln))
            else:
                anchors.append((i, "func", f"proc_{_slug(m.group(4))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_contcar_turbomole_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "contcar"
    anchors: list[tuple[int, str, str, str]] = []
    if ext == "contcar" and len(lines) >= 2:
        anchors.append((1, "block", "lattice_header", lines[0] or "CONTCAR"))
    for i, ln in enumerate(lines, 1):
        m = _QM_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"grp_{_slug(m.group(1))}", ln))
            else:
                anchors.append((i, "block", f"coords_{_slug(m.group(2))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
