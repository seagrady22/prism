"""Prism Tier-146 polyglot skeleton extractors (712-716):
- #712: Java EE / Jakarta XML Descriptors (JSP Taglib .tld, JAXB .xjb, Java Web Start .jnlp, Hibernate .hbm/.orm/.persistence)
- #713: Intel 8051 / Motorola 6809 / 8085 / Z80-AS Retro Embedded Assembly (.a51/.6809/.6800/.8085/.z8a/.snes)
- #714: Quantum Assembly & Photonic IR (.eqasm/.xbb/.qobj/.qsharp/.braket/.ionq)
- #715: Polyglot Toolchain & Version Pinning Configs (.tool-versions/.mise/.goreleaser/.yamllint/.rubocop)
- #716: LS-DYNA Explicit FEA Crash/Impact Keyword Decks (.lsdyna/.key2/.dat2/.inp3/.gmapping)

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_javaee_tld_xjb_jnlp_xml_skeleton",
    "extract_retro_8051_6809_a51_asm_skeleton",
    "extract_quantum_eqasm_xbb_qobj_skeleton",
    "extract_toolchain_asdf_mise_lint_skeleton",
    "extract_lsdyna_explicit_fea_deck_skeleton",
]

TIER146_SUFFIXES = (
    ".tld", ".xjb", ".jnlp", ".hbm", ".orm", ".persistence",
    ".a51", ".6809", ".6800", ".8085", ".z8a", ".snes",
    ".eqasm", ".xbb", ".qobj", ".qsharp", ".braket", ".ionq",
    ".tool-versions", ".mise", ".goreleaser", ".yamllint", ".rubocop",
    ".lsdyna", ".key2", ".dat2", ".inp3", ".gmapping",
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


# ---------------------------------------------------------------------------
# #712: Java EE / Jakarta XML Descriptors (.tld/.xjb/.jnlp/.hbm/.orm/.persistence)
# ---------------------------------------------------------------------------
_JEE_TAG_RE = re.compile(
    r"^\s*<(?:[A-Za-z0-9_-]+:)?(taglib|tag-file|tag|function|validator|listener|bindings|schemaBindings|globalBindings|class|property|jnlp|information|security|resources|application-desc|applet-desc|hibernate-mapping|entity|mapped-superclass|embeddable|persistence-unit)(?![A-Za-z0-9_-])([^>]*)",
    re.IGNORECASE,
)


def extract_javaee_tld_xjb_jnlp_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("<!--", "<?")):
            continue
        m = _JEE_TAG_RE.match(st)
        if m:
            tag = m.group(1).lower()
            attrs = m.group(2)
            nm = re.search(r'\b(?:name|class|schemaLocation|main-class|table)="([^"]{1,44})"', attrs)
            name_val = nm.group(1) if nm else ""
            if not name_val and tag in ("tag", "tag-file", "function"):
                for k in range(i, min(len(lines), i + 5)):
                    mn = re.search(r"<name>([^<]{1,40})</name>", lines[k])
                    if mn:
                        name_val = mn.group(1).strip()
                        break
            lbl = f"jee:{tag}_{_clean_ident(name_val)}" if name_val else f"jee:{tag}_L{i}"
            kind = "func" if tag in ("function", "application-desc") else "class"
            anchors.append((i, kind, lbl, st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "javaee_xml"), band)


# ---------------------------------------------------------------------------
# #713: Intel 8051 / Motorola 6809 / 8085 / Z80-AS Retro Assembly (.a51/.6809/.6800/.8085/.z8a/.snes)
# ---------------------------------------------------------------------------
_A51_DIR_RE = re.compile(
    r"^\s*(?:\$INCLUDE|\$NOMOD51|NAME|PUBLIC|EXTRN|EXTERN|USING|CSEG|DSEG|XSEG|BSEG|ISEG|RSEG|SEGMENT|ORG|SECTION|INCLUDE|MACRO|ENDM)\b\s*([^\r\n;]{0,48})",
    re.IGNORECASE,
)
_A51_LBL_RE = re.compile(r"^([A-Za-z_?@][A-Za-z0-9_?@.$]*):|^\s*([A-Za-z_][A-Za-z0-9_]*)\s+(?:EQU|SET|BIT|DATA|IDATA|XDATA|CODE|MACRO|PROC)\b", re.IGNORECASE)


def extract_retro_8051_6809_a51_asm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith((";", "*", "//")):
            continue
        ml = _A51_LBL_RE.match(ln)
        if ml:
            nm = ml.group(1) or ml.group(2)
            kind = "func" if ml.group(1) else "const"
            anchors.append((i, kind, f"asm8:{_clean_ident(nm)}", st))
            continue
        md = _A51_DIR_RE.match(st)
        if md:
            kw = _clean_ident(st.split()[0].lstrip("$").lower())
            arg = _clean_ident(md.group(1).split(",")[0] or f"L{i}")
            kind = "imports" if kw in ("include", "extrn", "extern", "public", "name") else "class"
            anchors.append((i, kind, f"asm8:{kw}_{arg}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "retro_asm8"), band)


# ---------------------------------------------------------------------------
# #714: Quantum Assembly & Photonic IR (.eqasm/.xbb/.qobj/.qsharp/.braket/.ionq)
# ---------------------------------------------------------------------------
_QIR_DECL_RE = re.compile(
    r"^\s*(name|version|type|target|namespace|open|operation|function|newtype|bundle|def|circuit|gate|kernel)\s+([A-Za-z_][A-Za-z0-9_.:-]*)",
    re.IGNORECASE,
)
_EQASM_LBL_RE = re.compile(r"^([A-Za-z_.][A-Za-z0-9_.]*):|^\s*\.(register|section|global|def_sym)\b\s*([^\r\n#;]{0,40})")


def extract_quantum_eqasm_xbb_qobj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", "//", ";")):
            continue
        me = _EQASM_LBL_RE.match(ln)
        if me:
            if me.group(1):
                anchors.append((i, "func", f"qir:{_clean_ident(me.group(1))}", st))
            else:
                anchors.append((i, "class", f"qir:{me.group(2)}_{_clean_ident(me.group(3), f'L{i}')}", st))
            continue
        mq = _QIR_DECL_RE.match(st)
        if mq:
            kw, nm = mq.group(1).lower(), _clean_ident(mq.group(2))
            kind = "imports" if kw in ("open", "version", "target") else ("func" if kw in ("operation", "function", "gate", "kernel", "def") else "class")
            anchors.append((i, kind, f"qir:{kw}_{nm}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "quantum_ir"), band)


# ---------------------------------------------------------------------------
# #715: Polyglot Toolchain & Version Pinning Configs (.tool-versions/.mise/.goreleaser/.yamllint/.rubocop)
# ---------------------------------------------------------------------------
_TOOLVER_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s+([0-9A-Za-z_.:/+,-]+)")
_MISE_SEC_RE = re.compile(r"^\s*\[([^\]]{1,56})\]")
_YAML_TOP_RE = re.compile(r"^([A-Za-z0-9_./-]+)\s*:")


def extract_toolchain_asdf_mise_lint_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    is_tv = path.lower().endswith(".tool-versions")
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith("#"):
            continue
        if is_tv:
            mt = _TOOLVER_RE.match(st)
            if mt:
                anchors.append((i, "const", f"tool:{_clean_ident(mt.group(1))}", st))
            continue
        ms = _MISE_SEC_RE.match(st)
        if ms:
            anchors.append((i, "class", f"cfg:{_clean_ident(ms.group(1))}", st))
            continue
        my = _YAML_TOP_RE.match(ln)
        if my:
            anchors.append((i, "class", f"cfg:{_clean_ident(my.group(1))}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "toolchain_cfg"), band)


# ---------------------------------------------------------------------------
# #716: LS-DYNA Explicit FEA Crash/Impact Keyword Decks (.lsdyna/.key2/.dat2/.inp3/.gmapping)
# ---------------------------------------------------------------------------
_DYNA_KW_RE = re.compile(r"^\*([A-Z][A-Z0-9_-]{1,48})")


def extract_lsdyna_explicit_fea_deck_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("$", "#", "!")):
            continue
        md = _DYNA_KW_RE.match(st)
        if md:
            kw = md.group(1)
            kind = "imports" if kw in ("INCLUDE", "KEYWORD", "TITLE") else ("func" if kw.startswith(("CONTROL", "DATABASE", "DEFINE")) else "class")
            anchors.append((i, kind, f"dyna:{_clean_ident(kw)}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "lsdyna_fea"), band)
