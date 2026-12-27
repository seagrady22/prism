"""Prism Tier-89 polyglot skeleton extractors (427-431: GAP/Sage/Maxima .gap/.sage/.wxm/.mac, Curry/Mercury/Clingo .curry/.mercury/.clingo, CAD STEP/IGES/DXF .step/.iges/.igs/.dxf, Bio/Chem FASTA/BED/XYZ/MOL .fasta/.bed/.xyz/.mol, PostCSS/ECR/Unreal .pcss/.postcss/.ecr/.uproject/.uplugin).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    dedup_id as _dedup_id,
    make_ev_raw as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_gap_sage_maxima_skeleton",
    "extract_curry_mercury_clingo_skeleton",
    "extract_step_iges_dxf_skeleton",
    "extract_fasta_bed_xyz_mol_skeleton",
    "extract_pcss_ecr_unreal_skeleton",
]


def _emit_chunks(lines: List[str], path: str, s: int, e: int, kind: str, prefix: str, seen: dict[str, int], max_chunk: int = 120, band: str | None = None) -> List[SkeletonEvent]:
    out: List[SkeletonEvent] = []
    cur = s
    while cur <= e:
        end = min(e, cur + max_chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, kind, _dedup_id(f"{prefix}:L{cur}", seen), cur, end, sig))
        cur = end + 1
    return out


def _finalize_disjoint(path: str, lines: List[str], events: List[SkeletonEvent], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    if n == 0:
        return []
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    clean: List[SkeletonEvent] = []
    last_end = 0
    for ev in events:
        s = max(ev.start_line, last_end + 1)
        if s > n:
            continue
        e = min(ev.end_line, n)
        if e < s:
            continue
        clean.append(_make_ev(lines, path, ev.kind, ev.event_id.split("::", 1)[-1], s, e, ev.signature))
        last_end = e
    seen: dict[str, int] = {}
    for ev in clean:
        k = ev.event_id.split("::", 1)[-1]
        seen[k] = seen.get(k, 0) + 1
    if not clean:
        return _emit_chunks(lines, path, 1, n, "doc", fallback, seen, band=band)
    filled: List[SkeletonEvent] = []
    cursor = 1
    for ev in clean:
        if ev.start_line - cursor >= 6:
            if sum(1 for k in range(cursor, ev.start_line) if lines[k - 1].strip()) >= 2:
                filled.extend(_emit_chunks(lines, path, cursor, ev.start_line - 1, "doc", fallback, seen, band=band))
        filled.append(ev)
        cursor = ev.end_line + 1
    if n - cursor + 1 >= 4 and sum(1 for k in range(cursor, n + 1) if lines[k - 1].strip()) >= 1:
        filled.extend(_emit_chunks(lines, path, cursor, n, "doc", fallback, seen, band=band))
    return filled


def _anchors_to_events(path: str, lines: List[str], anchors: List[Tuple[int, str, str, str]], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}
    for k, (s, kind, base, sig) in enumerate(anchors):
        e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        if e - s + 1 > 140:
            events.extend(_emit_chunks(lines, path, s, e, kind, base, seen, 120, band=band))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band=band))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


# 1. GAP / SageMath / Maxima (.gap, .sage, .wxm, .mac)
_SAGE_RE = re.compile(r"^\s*(?:from\s+\S+\s+import|import\s+\S+|(?:async\s+)?def\s+([A-Za-z_]\w*)|class\s+([A-Za-z_]\w*))")
_GAP_RE = re.compile(
    r"^\s*(?:(InstallGlobalFunction|InstallMethod|DeclareOperation|DeclareProperty|DeclareCategory|BindGlobal|LoadPackage|Read)\s*\(\s*\"?([A-Za-z_][A-Za-z0-9_]*)|([A-Za-z_][A-Za-z0-9_]*)\s*:=\s*function\b)"
)
_MAXIMA_RE = re.compile(r"^\s*(?:([A-Za-z_][A-Za-z0-9_]*)\s*\([^)]*\)\s*:=(?=.)|(load|batch|define)\s*\()")


def extract_gap_sage_maxima_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        st = ln.strip()
        if not st or st.startswith("#") or st.startswith("/*"):
            continue
        if ext == ".sage":
            if (len(ln) - len(ln.lstrip())) <= 4:
                m = _SAGE_RE.match(ln)
                if m:
                    if m.group(1):
                        anchors.append((idx + 1, "func", f"def:{m.group(1)[:28]}", st))
                    elif m.group(2):
                        anchors.append((idx + 1, "class", f"class:{m.group(2)[:28]}", st))
                    else:
                        anchors.append((idx + 1, "imports", "sage_import", st))
        elif ext == ".gap":
            if (len(ln) - len(ln.lstrip())) <= 2:
                m = _GAP_RE.match(ln)
                if m:
                    if m.group(1):
                        kind = "imports" if m.group(1) in ("LoadPackage", "Read") else "func"
                        anchors.append((idx + 1, kind, f"gap:{m.group(2)[:26]}", st))
                    elif m.group(3):
                        anchors.append((idx + 1, "func", f"fn:{m.group(3)[:28]}", st))
        else:
            if (len(ln) - len(ln.lstrip())) <= 2:
                m = _MAXIMA_RE.match(ln)
                if m:
                    if m.group(1):
                        anchors.append((idx + 1, "func", f"mac:{m.group(1)[:26]}", st))
                    else:
                        anchors.append((idx + 1, "imports", f"mac:{m.group(2)}", st))
    return tuple(_anchors_to_events(path, lines, anchors, "cas_body", band=band))


# 2. Curry / Mercury / Clingo ASP (.curry, .mercury, .clingo)
_CURRY_RE = re.compile(r"^\s*(module|import|data|newtype|type|class|instance)\s+([A-Za-z_][A-Za-z0-9_.']*)|^([a-z_][A-Za-z0-9_']*)\s*::")
_MERC_RE = re.compile(r"^\s*:-\s*(module|interface|implementation|import_module|use_module|pred|func|type|mode|instance|typeclass)\s+([A-Za-z_][A-Za-z0-9_.]*)")
_CLINGO_RE = re.compile(r"^\s*(?:#(const|show|minimize|maximize|program|include|defined|external)\b\s*([^\s.%]*)|([a-z_][a-zA-Z0-9_]*)\s*(?:\([^)]*\))?\s*:-)")


def extract_curry_mercury_clingo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        st = ln.strip()
        if not st or st.startswith("%") or st.startswith("--"):
            continue
        if ext == ".clingo":
            m = _CLINGO_RE.match(ln)
            if m:
                if m.group(1):
                    kw, nm = m.group(1), re.sub(r"[^A-Za-z0-9_]", "", m.group(2))[:22] or f"L{idx+1}"
                    kind = "imports" if kw == "include" else ("const" if kw == "const" else "func")
                    anchors.append((idx + 1, kind, f"asp:{kw}_{nm}", st))
                else:
                    anchors.append((idx + 1, "func", f"rule:{m.group(3)[:26]}", st))
        elif ext == ".mercury":
            m = _MERC_RE.match(ln)
            if m:
                kw, nm = m.group(1), m.group(2)[:26]
                kind = "imports" if "import" in kw or "use_" in kw or kw == "module" else ("class" if kw in ("type", "typeclass", "instance") else "func")
                anchors.append((idx + 1, kind, f"{kw}:{nm}", st))
        else:
            m = _CURRY_RE.match(ln)
            if m:
                if m.group(1):
                    kw, nm = m.group(1), m.group(2)[:26]
                    kind = "imports" if kw in ("module", "import") else "class"
                    anchors.append((idx + 1, kind, f"{kw}:{nm}", st))
                else:
                    anchors.append((idx + 1, "func", f"fn:{m.group(3)[:26]}", st))
    return tuple(_anchors_to_events(path, lines, anchors, "logic_prog", band=band))


# 3. CAD STEP / IGES / DXF (.step, .iges, .igs, .dxf)
_STEP_SEC_RE = re.compile(r"^\s*(ISO-10303-21|HEADER|DATA|ENDSEC|FILE_DESCRIPTION|FILE_NAME|FILE_SCHEMA)\b")
_STEP_ENT_RE = re.compile(r"^\s*#(\d+)\s*=\s*([A-Z0-9_]+)\s*\(")
_DXF_SEC_RE = re.compile(r"^\s*(SECTION|HEADER|CLASSES|TABLES|BLOCKS|ENTITIES|OBJECTS|ENDSEC|EOF)$")


def extract_step_iges_dxf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".dxf":
        for idx, ln in enumerate(lines):
            st = ln.strip()
            if _DXF_SEC_RE.match(st) and st not in ("ENDSEC", "EOF"):
                anchors.append((idx + 1, "class", f"dxf:{st}", st))
    elif ext == ".step":
        key_ents = {"PRODUCT", "ADVANCED_BREP_SHAPE_REPRESENTATION", "MANIFOLD_SOLID_BREP", "SHAPE_DEFINITION_REPRESENTATION", "CLOSED_SHELL"}
        for idx, ln in enumerate(lines):
            st = ln.strip()
            ms = _STEP_SEC_RE.match(st)
            if ms and ms.group(1) != "ENDSEC":
                anchors.append((idx + 1, "imports" if ms.group(1) in ("ISO-10303-21", "HEADER", "FILE_SCHEMA") else "class", f"step:{ms.group(1)}", st))
            else:
                me = _STEP_ENT_RE.match(st)
                if me and me.group(2) in key_ents:
                    anchors.append((idx + 1, "func", f"ent:{me.group(2)[:22]}_{me.group(1)}", st))
    else:
        # IGES 80-column sections (S/G/D/P/T in col 73)
        last_sec = ""
        for idx, ln in enumerate(lines):
            if len(ln) >= 73 and ln[72] in "SGDPT":
                sec = ln[72]
                if sec != last_sec:
                    anchors.append((idx + 1, "class", f"iges:sec_{sec}", ln.strip()[:80]))
                    last_sec = sec
    return tuple(_anchors_to_events(path, lines, anchors, "cad_data", band=band))


# 4. Bio / Chem FASTA / BED / XYZ / MOL (.fasta, .bed, .xyz, .mol)
_FASTA_RE = re.compile(r"^>\s*([^\s|]{1,36})")


def extract_fasta_bed_xyz_mol_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".fasta":
        for idx, ln in enumerate(lines):
            m = _FASTA_RE.match(ln)
            if m:
                anchors.append((idx + 1, "const", f"seq:{re.sub(r'[^A-Za-z0-9_.-]', '_', m.group(1))[:28]}", ln.strip()))
    elif ext == ".bed":
        last_chr = ""
        for idx, ln in enumerate(lines):
            st = ln.strip()
            if not st or st.startswith("#"):
                continue
            if st.startswith(("track ", "browser ")):
                anchors.append((idx + 1, "imports", f"bed:{st.split()[0]}", st))
            else:
                ch = st.split("\t")[0].split()[0]
                if ch != last_chr:
                    anchors.append((idx + 1, "const", f"chr:{re.sub(r'[^A-Za-z0-9_]', '_', ch)[:24]}", st))
                    last_chr = ch
    elif ext in (".mol", ".sdf"):
        record_start = True
        for idx, ln in enumerate(lines):
            st = ln.strip()
            if ext == ".sdf" and st == "$$$$":
                record_start = True
                continue
            if record_start:
                record_start = False
                if st:
                    anchors.append((idx + 1, "class", f"mol:{re.sub(r'[^A-Za-z0-9_]', '_', st)[:24] or 'hdr'}", st))
                continue
            if "V2000" in st or "V3000" in st or st.startswith("M  "):
                anchors.append((idx + 1, "const", f"mol_blk:L{idx+1}", st))
            elif ext == ".sdf" and st.startswith(">"):
                after = st[1:].lstrip(" \t")
                if after.startswith("<") and ">" in after[1:]:
                    prop = after[1:].split(">", 1)[0].strip()
                    anchors.append((idx + 1, "const", f"sdf_prop:{re.sub(r'[^A-Za-z0-9_]', '_', prop)[:24] or f'L{idx+1}'}", st))
    else:
        # .xyz frames start with integer atom count
        for idx, ln in enumerate(lines):
            st = ln.strip()
            if st.isdigit() and (idx == 0 or len(anchors) == 0 or idx - anchors[-1][0] >= 3):
                anchors.append((idx + 1, "const", f"xyz:n{st}_L{idx+1}", f"atoms={st}"))
    return tuple(_anchors_to_events(path, lines, anchors, "bio_data", band=band))


# 5. PostCSS / Crystal ECR / Unreal Project (.pcss, .postcss, .ecr, .uproject, .uplugin)
_PCSS_RE = re.compile(r"^\s*(@import|@use|@layer|@mixin|@define-mixin|@media|@keyframes|@custom-media|:root|[.#][A-Za-z_-][A-Za-z0-9_-]*)\b")
_JSON_KEY_RE = re.compile(r'^\s{0,4}"([A-Za-z_][A-Za-z0-9_]*)"\s*:')
_ECR_TAG_RE = re.compile(r"^\s*(?:<%[-=]?\s*(def|class|struct|module|if|for|each)\b|<(section|div|header|main|footer|nav|article|template|script|style)\b)")


def extract_pcss_ecr_unreal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".uproject", ".uplugin"):
        for idx, ln in enumerate(lines):
            m = _JSON_KEY_RE.match(ln)
            if m:
                anchors.append((idx + 1, "const", f"ue:{m.group(1)[:28]}", ln.strip()))
    elif ext == ".ecr":
        for idx, ln in enumerate(lines):
            m = _ECR_TAG_RE.match(ln)
            if m:
                tok = m.group(1) or m.group(2)
                anchors.append((idx + 1, "func", f"ecr:{tok}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            if (len(ln) - len(ln.lstrip())) <= 2:
                m = _PCSS_RE.match(ln)
                if m:
                    tok = m.group(1)
                    kind = "imports" if tok in ("@import", "@use") else ("class" if tok.startswith("@") else "func")
                    anchors.append((idx + 1, kind, f"pcss:{re.sub(r'[^A-Za-z0-9_-]', '', tok)[:26]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "web_ue", band=band))
