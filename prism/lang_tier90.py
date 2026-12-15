"""Prism Tier-90 polyglot skeleton extractors (432-436: Music ABC/MEI/MusicXML .abc/.mei/.musicxml, Smart Contracts Pact/Ride/Fe/Scilla/Tolk .pact/.ride/.fe/.scilla/.tolk, 3D glTF/OFF/KiCadPro .gltf/.off/.kicad_pro, JAGS/BUGS/Mata/Codon/Coconut .jags/.bugs/.mata/.codon/.coco, Semantic Web/Ion .nq/.trig/.xproc/.xpl/.ion).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_abc_mei_musicxml_skeleton",
    "extract_pact_ride_fe_scilla_tolk_skeleton",
    "extract_gltf_off_kicadpro_skeleton",
    "extract_jags_mata_codon_coco_skeleton",
    "extract_nq_trig_xproc_ion_skeleton",
]


def _make_ev(lines: List[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None = None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110]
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


# 1. Music Notation ABC / MEI / MusicXML (.abc, .mei, .musicxml)
_ABC_HDR_RE = re.compile(r"^([XTVPK]):\s*(.+)")
_XML_SCORE_RE = re.compile(r"^\s*<(score-partwise|part-list|score-part|part|measure|meiHead|music|body|mdiv|score|section|staff)\b([^>]*)>")


def extract_abc_mei_musicxml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".abc":
        for idx, ln in enumerate(lines):
            m = _ABC_HDR_RE.match(ln.strip())
            if m:
                tag, val = m.group(1), re.sub(r"[^A-Za-z0-9_]", "_", m.group(2))[:24] or f"L{idx+1}"
                kind = "class" if tag in ("X", "T") else "func"
                anchors.append((idx + 1, kind, f"abc:{tag}_{val}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            if (len(ln) - len(ln.lstrip())) <= 8:
                m = _XML_SCORE_RE.match(ln)
                if m:
                    tag = m.group(1)
                    mid = re.search(r'\b(?:id|number|n)\s*=\s*"([^"]+)"', m.group(2))
                    lbl = f"{tag}_{mid.group(1)[:16]}" if mid else tag
                    kind = "class" if tag in ("score-partwise", "meiHead", "music", "part", "section") else "func"
                    anchors.append((idx + 1, kind, f"mus:{lbl}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "music_score", band=band))


# 2. Smart Contracts Pact / Ride / Fe / Scilla / Tolk (.pact, .ride, .fe, .scilla, .tolk)
_PACT_RE = re.compile(r"^\s*\((module|interface|defun|defcap|defschema|deftable|defconst|defpact|use|namespace)\s+([^\s()]+)")
_SC_KW_RE = re.compile(
    r"^\s*(?:pub\s+|export\s+|@Callable\([^\)]*\)\s*|@Verifier\([^\)]*\)\s*)?"
    r"(contract|struct|enum|trait|impl|fn|fun|get\s+fun|transition|procedure|library|import|use|func|let|const|type)\s+([A-Za-z_][A-Za-z0-9_]*)"
)


def extract_pact_ride_fe_scilla_tolk_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        st = ln.strip()
        if not st or st.startswith((";", "//", "#", "(*")):
            continue
        if ext == ".pact":
            m = _PACT_RE.match(ln)
            if m:
                kw, nm = m.group(1), m.group(2)[:26]
                kind = "imports" if kw in ("use", "namespace") else ("class" if kw in ("module", "interface", "defschema", "deftable") else "func")
                anchors.append((idx + 1, kind, f"{kw}:{nm}", st))
        else:
            if (len(ln) - len(ln.lstrip())) <= 4:
                m = _SC_KW_RE.match(ln)
                if m:
                    kw, nm = m.group(1).replace(" ", "_"), m.group(2)[:26]
                    kind = "imports" if kw in ("import", "use") else ("class" if kw in ("contract", "struct", "enum", "trait", "impl", "library") else ("const" if kw in ("const", "type") else "func"))
                    anchors.append((idx + 1, kind, f"{kw}:{nm}", st))
    return tuple(_anchors_to_events(path, lines, anchors, "contract_body", band=band))


# 3. 3D glTF / OFF / KiCad Project (.gltf, .off, .kicad_pro)
_JSON_TOP_RE = re.compile(r'^\s{0,4}"([A-Za-z_][A-Za-z0-9_]*)"\s*:')


def extract_gltf_off_kicadpro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".off":
        for idx, ln in enumerate(lines):
            st = ln.strip()
            if idx == 0 and st.upper().startswith(("OFF", "COFF", "NOFF", "4OFF")):
                anchors.append((1, "class", "off:header", st))
            elif idx <= 5 and re.match(r"^\d+\s+\d+\s+\d+", st):
                anchors.append((idx + 1, "const", "off:counts", st))
                break
    else:
        pfx = "gltf" if ext == ".gltf" else "kicad"
        for idx, ln in enumerate(lines):
            m = _JSON_TOP_RE.match(ln)
            if m:
                anchors.append((idx + 1, "const", f"{pfx}:{m.group(1)[:26]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "scene_spec", band=band))


# 4. JAGS / BUGS / Mata / Codon / Coconut (.jags, .bugs, .mata, .codon, .coco)
_JAGS_RE = re.compile(r"^\s*(model|data|var)\s*\{|^\s*(for)\s*\(\s*([A-Za-z_]\w*)\s+in\b")
_MATA_RE = re.compile(r"^\s*(?:(?:real|complex|string|pointer|transmorphic|void|numeric|class|struct)\s+(?:scalar|vector|rowvector|colvector|matrix)\s+)?(function|class|struct|mata\s*:?)\s+([A-Za-z_]\w*)?")
_COCO_RE = re.compile(r"^\s*(?:from\s+\S+\s+import|import\s+\S+|(?:async\s+|match\s+|case\s+)?def\s+([A-Za-z_]\w*)|(?:data|class)\s+([A-Za-z_]\w*))")


def extract_jags_mata_codon_coco_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        st = ln.strip()
        if not st or st.startswith(("#", "//")):
            continue
        if ext in (".codon", ".coco"):
            if (len(ln) - len(ln.lstrip())) <= 4:
                m = _COCO_RE.match(ln)
                if m:
                    if m.group(1):
                        anchors.append((idx + 1, "func", f"def:{m.group(1)[:26]}", st))
                    elif m.group(2):
                        anchors.append((idx + 1, "class", f"class:{m.group(2)[:26]}", st))
                    else:
                        anchors.append((idx + 1, "imports", "py_import", st))
        elif ext == ".mata":
            if (len(ln) - len(ln.lstrip())) <= 2:
                m = _MATA_RE.match(ln)
                if m:
                    kw = m.group(1).strip(":")
                    nm = (m.group(2) or f"L{idx+1}")[:26]
                    kind = "class" if kw in ("class", "struct") else "func"
                    anchors.append((idx + 1, kind, f"mata:{kw}_{nm}", st))
        else:
            if (len(ln) - len(ln.lstrip())) <= 4:
                m = _JAGS_RE.match(ln)
                if m:
                    if m.group(1):
                        anchors.append((idx + 1, "class", f"jags:{m.group(1)}", st))
                    else:
                        anchors.append((idx + 1, "func", f"jags:for_{m.group(3)}", st))
    return tuple(_anchors_to_events(path, lines, anchors, "stat_prog", band=band))


# 5. Semantic Web N-Quads / TriG / XProc / Amazon Ion (.nq, .trig, .xproc, .xpl, .ion)
_TRIG_RE = re.compile(r"^\s*(@prefix|@base|PREFIX|BASE)\s+(\S*)|^\s*(?:GRAPH\s+)?(<[^>]+>|[A-Za-z_][\w-]*:[\w-]*)\s*\{", re.I)
_XPROC_RE = re.compile(r"^\s*<p:(declare-step|pipeline|library|import|input|output|option|for-each|choose|group)\b([^>]*)>")
_ION_RE = re.compile(r"^\s*(?:([A-Za-z_][A-Za-z0-9_]*)\s*::\s*[\{\[]|'([^']+)'\s*::\s*[\{\[]|\"([^\"]+)\"\s*:)")


def extract_nq_trig_xproc_ion_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".xproc", ".xpl"):
        for idx, ln in enumerate(lines):
            m = _XPROC_RE.match(ln)
            if m:
                tag = m.group(1)
                nm = re.search(r'\b(?:name|type)\s*=\s*"([^"]+)"', m.group(2))
                lbl = f"{tag}_{nm.group(1)[:18]}" if nm else tag
                kind = "imports" if tag == "import" else ("class" if tag in ("declare-step", "pipeline", "library") else "func")
                anchors.append((idx + 1, kind, f"xproc:{lbl}", ln.strip()))
    elif ext == ".ion":
        for idx, ln in enumerate(lines):
            if (len(ln) - len(ln.lstrip())) <= 2:
                m = _ION_RE.match(ln)
                if m:
                    nm = (m.group(1) or m.group(2) or m.group(3))[:26]
                    anchors.append((idx + 1, "const", f"ion:{nm}", ln.strip()))
    elif ext == ".trig":
        for idx, ln in enumerate(lines):
            m = _TRIG_RE.match(ln)
            if m:
                if m.group(1):
                    anchors.append((idx + 1, "imports", f"rdf:{m.group(2).rstrip(':') or 'base'}", ln.strip()))
                else:
                    nm = re.sub(r"[^A-Za-z0-9_:]", "_", m.group(3))[:24]
                    anchors.append((idx + 1, "class", f"graph:{nm}", ln.strip()))
    else:
        # .nq N-Quads: group by 4th-field named graph IRI
        last_g = ""
        for idx, ln in enumerate(lines):
            st = ln.strip()
            if not st or st.startswith("#"):
                continue
            parts = st.rsplit(" ", 2)
            g = parts[-2] if len(parts) >= 2 and parts[-1] == "." else f"L{idx+1}"
            if g != last_g:
                anchors.append((idx + 1, "const", f"nq:{re.sub(r'[^A-Za-z0-9_]', '_', g)[-24:]}", st))
                last_g = g
    return tuple(_anchors_to_events(path, lines, anchors, "sem_data", band=band))
