"""Prism Tier-136 polyglot skeleton extractors (662-666: Video NLE & VFX Compositing Foundry-Nuke/MLT/Kdenlive/FCPXML/EDL/XGES/Natron .nk/.gizmo/.mlt/.kdenlive/.fcpxml/.edl/.xges/.aepx/.ntp, Quantum Error Correction & Circuit IR Stim/DEM/OpenQASM2-3/cQASM/Quil/QIR .stim/.dem/.qasm2/.qasm3/.openqasm/.cq/.cqasm/.quil/.qir, Automotive Diagnostics & CAN/LIN Scripting CAPL/ODX/FIBEX/ECUC/NCF .capl/.cin/.odx-d/.odx-c/.odx-e/.odx-f/.odx-v/.fibex/.cdd/.ecuc/.ncf, Computational Linguistics FST & Phonetics HFST/LexC/TwolC/XFST/Foma/Praat/Hunspell .lexc/.twolc/.xfst/.foma/.praat/.aff/.dic, Systems Biology & Computational Neuroscience NeuroML/LEMS/BioNetGen/Kappa/Antimony/COPASI .neuroml/.lems/.bngl/.bnl/.kappa/.ka/.antimony/.copasi/.cps).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_video_nle_vfx_compositing_skeleton",
    "extract_quantum_qec_circuit_ir_skeleton",
    "extract_automotive_capl_odx_diag_skeleton",
    "extract_ling_fst_praat_hunspell_skeleton",
    "extract_bio_neuroml_bngl_kappa_skeleton",
]

TIER136_SUFFIXES = (
    ".nk", ".gizmo", ".mlt", ".kdenlive", ".fcpxml", ".edl", ".xges", ".aepx", ".ntp",
    ".stim", ".dem", ".qasm2", ".qasm3", ".openqasm", ".cq", ".cqasm", ".quil", ".qir",
    ".capl", ".cin", ".odx-d", ".odx-c", ".odx-e", ".odx-f", ".odx-v", ".fibex", ".cdd", ".ecuc", ".ncf",
    ".lexc", ".twolc", ".xfst", ".foma", ".praat", ".aff", ".dic",
    ".neuroml", ".lems", ".bngl", ".bnl", ".kappa", ".ka", ".antimony", ".copasi", ".cps",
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


# 662: Video NLE & VFX Compositing (.nk/.gizmo/.mlt/.kdenlive/.fcpxml/.edl/.xges/.aepx/.ntp)
_NLE_NK_RE = re.compile(r"^\s*([A-Z][A-Za-z0-9_.-]*)\s*\{\s*$")
_NLE_XML_RE = re.compile(
    r"^\s*<(mlt|profile|producer|chain|playlist|tractor|multitrack|transition|filter|entry|"
    r"fcpxml|resources|format|asset|effect|library|event|project|sequence|spine|asset-clip|clip|gap|"
    r"ges|timeline|layer|group|AfterEffectsProject|Project|Item|Composition|Layer)\b([^>]*?)(?:/?>|$)",
    re.IGNORECASE,
)
_NLE_ATTR_RE = re.compile(r"""\b(?:id|name|mlt_service|type-name|uid)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_NLE_EDL_RE = re.compile(r"^\s*(?:(TITLE|FCM)\s*:\s*(.+)|(\d{3,4})\s+([A-Za-z0-9_.*-]+)\s+(V|A\d*|AA|B|NONE)\s+([CDWK]\w*))")


def extract_video_nle_vfx_compositing_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("#") or st.startswith("<!--"):
            continue
        m = _NLE_NK_RE.match(line)
        if m:
            node = _clean_ident(m.group(1), "node")
            # Peek next few lines for `name Foo` in Nuke scripts
            nname = ""
            for look in lines[idx : min(len(lines), idx + 6)]:
                lm = re.match(r"^\s*name\s+([^\s{}]+)", look)
                if lm:
                    nname = _clean_ident(lm.group(1), "")
                    break
            lbl = f"nk:{node}.{nname}" if nname else f"nk:{node}"
            anchors.append((idx, "class", lbl[:56], st))
            continue
        m = _NLE_XML_RE.match(line)
        if m:
            tag = m.group(1).lower()
            attrs = m.group(2) or ""
            am = _NLE_ATTR_RE.search(attrs)
            ident = _clean_ident(am.group(1), tag) if am else tag
            kind = "class" if tag in ("mlt", "producer", "chain", "playlist", "tractor", "fcpxml", "project", "sequence", "timeline", "composition") else "def"
            anchors.append((idx, kind, f"{tag}:{ident}"[:56], st))
            continue
        m = _NLE_EDL_RE.match(line)
        if m:
            if m.group(1):
                anchors.append((idx, "const", f"edl:{m.group(1).lower()}_{_clean_ident(m.group(2), 'hdr')}"[:56], st))
            else:
                anchors.append((idx, "def", f"edl:{m.group(3)}_{_clean_ident(m.group(4), 'reel')}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "nle_vfx"), band)


# 663: Quantum Error Correction & Circuit IR (.stim/.dem/.qasm2/.qasm3/.openqasm/.cq/.cqasm/.quil/.qir)
_QEC_RE = re.compile(
    r"^\s*(?:"
    r"(OPENQASM|INCLUDE|include|version|pragma|PRAGMA)\s+([^\s;]+)"
    r"|(gate|def|defcal|defcalgrammar|cal|extern|DEFGATE|DEFCIRCUIT|DEFCAL|DECLARE|subcircuit)\s+([A-Za-z_][A-Za-z0-9_.$]*)"
    r"|(REPEAT|repeat)\s+(\d+)\s*\{"
    r"|(QUBIT_COORDS|DETECTOR|OBSERVABLE_INCLUDE|SHIFT_COORDS|TICK|MPAD|MPP|detector|logical_observable)\b(.*)"
    r"|(qreg|creg|qubit|bit|int|uint|float|angle|bool|qubits)\b(?:\[[^\]]*\])?\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|(define|declare)\s+[^@]*@([A-Za-z0-9_.$]+)\s*\("
    r"|(error)\s*\(([^)]+)\)"
    r")",
    re.IGNORECASE,
)


def extract_quantum_qec_circuit_ir_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    seen_error_bucket = -100
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("#") or st.startswith("//") or st.startswith(";"):
            continue
        m = _QEC_RE.match(line)
        if not m:
            continue
        if m.group(1):
            anchors.append((idx, "import", f"{m.group(1).lower()}:{_clean_ident(m.group(2))}"[:56], st))
        elif m.group(3):
            kw = m.group(3).lower()
            kind = "class" if kw in ("defcircuit", "subcircuit") else "def"
            anchors.append((idx, kind, f"{kw}:{_clean_ident(m.group(4))}"[:56], st))
        elif m.group(5):
            anchors.append((idx, "class", f"repeat:{m.group(6)}"[:56], st))
        elif m.group(7):
            op = m.group(7).lower()
            # Avoid creating 1000 individual anchors for dense DETECTOR/QUBIT_COORDS lines
            if op in ("qubit_coords", "detector", "observable_include", "logical_observable") and anchors and anchors[-1][2].startswith(f"qec:{op}") and idx - anchors[-1][0] < 25:
                continue
            anchors.append((idx, "def", f"qec:{op}_L{idx}"[:56], st))
        elif m.group(9):
            anchors.append((idx, "const", f"{m.group(9).lower()}:{_clean_ident(m.group(10))}"[:56], st))
        elif m.group(11):
            anchors.append((idx, "def", f"qir:{_clean_ident(m.group(12))}"[:56], st))
        elif m.group(13):
            if idx - seen_error_bucket >= 30:
                seen_error_bucket = idx
                anchors.append((idx, "const", f"dem:error_L{idx}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "quantum_qec"), band)


# 664: Automotive Diagnostics & CAN/LIN Scripting (.capl/.cin/.odx-d/.odx-c/.odx-e/.odx-f/.odx-v/.fibex/.cdd/.ecuc/.ncf)
_AUTO_CAPL_RE = re.compile(
    r"^\s*(?:"
    r"(includes|variables)\s*\{?"
    r"|on\s+(start|preStart|preStop|stopMeasurement|message|envVar|sysvar|sysvar_update|timer|key|errorFrame|busOff|diagRequest|diagResponse|signal|ethernetPacket|linFrame)\b([^{;]*)"
    r"|(testcase|testfunction|export\s+testfunction|void|int|long|dword|word|byte|float|double|char|int64|qword|msTimer|timer)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
    r"|(node|general|diagnostic|frames|encoding|status_management|free_text)\s*([A-Za-z_][A-Za-z0-9_]*)?\s*\{"
    r")"
)
_AUTO_XML_RE = re.compile(
    r"^\s*<(?:[A-Za-z0-9_-]+:)?(DIAG-LAYER-CONTAINER|BASE-VARIANT|ECU-VARIANT|PROTOCOL|FUNCTIONAL-GROUP|DIAG-SERVICE|"
    r"REQUEST|POS-RESPONSE|NEG-RESPONSE|DATA-OBJECT-PROP|STRUCTURE|TABLE|COMPARAM-SPEC|"
    r"FIBEX|CLUSTER|CHANNEL|ECU|CONTROLLER|FRAME|PDU|SIGNAL|CODING|"
    r"ECUC-MODULE-CONFIGURATION-VALUES|ECUC-CONTAINER-VALUE|CONTAINERS|DIAGCLASS|DIAGINST|DID|DTC)\b([^>]*?)(?:/?>|$)",
    re.IGNORECASE,
)
_AUTO_ATTR_RE = re.compile(r"""\b(?:ID|OID|SHORT-NAME|SEMANTIC|NAME)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


def extract_automotive_capl_odx_diag_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("//") or st.startswith("/*") or st.startswith("*") or st.startswith("<!--"):
            continue
        m = _AUTO_CAPL_RE.match(line)
        if m:
            if m.group(1):
                anchors.append((idx, "class", f"capl:{m.group(1)}"[:56], st))
            elif m.group(2):
                tail = _clean_ident(m.group(3), m.group(2))
                anchors.append((idx, "def", f"on:{m.group(2)}_{tail}"[:56], st))
            elif m.group(4):
                anchors.append((idx, "def", f"capl:{_clean_ident(m.group(5))}"[:56], st))
            elif m.group(6):
                nm = _clean_ident(m.group(7) or m.group(6), m.group(6))
                anchors.append((idx, "class", f"ncf:{m.group(6)}_{nm}"[:56], st))
            continue
        m = _AUTO_XML_RE.match(line)
        if m:
            tag = m.group(1).lower()
            attrs = m.group(2) or ""
            am = _AUTO_ATTR_RE.search(attrs)
            ident = _clean_ident(am.group(1), tag) if am else ""
            if not ident:
                # Look ahead 2 lines for <SHORT-NAME>...</SHORT-NAME>
                for look in lines[idx : min(len(lines), idx + 3)]:
                    sm = re.search(r"<(?:[A-Za-z0-9_-]+:)?SHORT-NAME>([^<]+)</", look, re.IGNORECASE)
                    if sm:
                        ident = _clean_ident(sm.group(1), tag)
                        break
            lbl = f"{tag}:{ident}" if ident else f"{tag}:L{idx}"
            kind = "class" if tag in ("diag-layer-container", "base-variant", "ecu-variant", "protocol", "fibex", "cluster", "ecu", "ecuc-module-configuration-values") else "def"
            anchors.append((idx, kind, lbl[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "auto_diag"), band)


# 665: Computational Linguistics FST & Phonetics (.lexc/.twolc/.xfst/.foma/.praat/.aff/.dic)
_LING_FST_RE = re.compile(
    r"^\s*(?:"
    r"(Multichar_Symbols|Alphabet|Diacritics|Sets|Definitions|Rules)\b"
    r"|LEXICON\s+(\S+)"
    r'|"([^"]{2,60})"\s*$'
    r"|(define|read\s+regex|regex|substitute|compose|save\s+stack|clear\s+stack)\s+([^\s;]+)"
    r"|(procedure|form)\s+([^\n:]+)"
    r"|(SET|TRY|FLAG|PFX|SFX|REP|MAP|KEY|BREAK|ICONV|OCONV|COMPOUNDRULE|NOSUGGEST|WORDCHARS)\s+([^\s#]+)"
    r")"
)


def extract_ling_fst_praat_hunspell_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    last_hunspell_key = ""
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("!") or st.startswith("#"):
            continue
        m = _LING_FST_RE.match(line)
        if not m:
            continue
        if m.group(1):
            anchors.append((idx, "class", f"fst:{m.group(1)}"[:56], st))
        elif m.group(2):
            anchors.append((idx, "class", f"lexicon:{_clean_ident(m.group(2))}"[:56], st))
        elif m.group(3):
            anchors.append((idx, "def", f"rule:{_clean_ident(m.group(3))}"[:56], st))
        elif m.group(4):
            kw = re.sub(r"\s+", "_", m.group(4).lower())
            anchors.append((idx, "def", f"{kw}:{_clean_ident(m.group(5))}"[:56], st))
        elif m.group(6):
            kw = m.group(6).lower()
            anchors.append((idx, "def" if kw == "procedure" else "class", f"praat:{_clean_ident(m.group(7))}"[:56], st))
        elif m.group(8):
            kw = m.group(8).upper()
            flag = _clean_ident(m.group(9))
            key = f"{kw}:{flag}"
            # Group consecutive Hunspell PFX/SFX/REP rules for the same flag into one block
            if kw in ("PFX", "SFX", "REP", "MAP", "ICONV", "OCONV") and key == last_hunspell_key:
                continue
            last_hunspell_key = key
            anchors.append((idx, "class" if kw in ("PFX", "SFX") else "const", f"aff:{kw}_{flag}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "ling_fst"), band)


# 666: Systems Biology & Computational Neuroscience (.neuroml/.lems/.bngl/.bnl/.kappa/.ka/.antimony/.copasi/.cps)
_BIO_XML_RE = re.compile(
    r"^\s*<(neuroml|network|cell|ionChannel|ionChannelHH|expTwoSynapse|alphaSynapse|izhikevich2007Cell|"
    r"Lems|ComponentType|Component|Simulation|Include|Target|"
    r"COPASI|Model|ListOfCompartments|ListOfMetabolites|ListOfReactions|Reaction|ListOfTasks|Task|Report)\b([^>]*?)(?:/?>|$)",
    re.IGNORECASE,
)
_BIO_ATTR_RE = re.compile(r"""\b(?:id|name|key|type|file)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_BIO_DSL_RE = re.compile(
    r"^\s*(?:"
    r"begin\s+(model|parameters|molecule\s+types|seed\s+species|species|observables|functions|reaction\s+rules|compartments|actions)\b"
    r"|%(agent|var|init|obs|mod|plot|def|token)\s*:\s*([^\n]+)"
    r"|'([^']{1,56})'\s+"
    r"|(model|function)\s+\*?([A-Za-z_][A-Za-z0-9_]*)\s*\("
    r"|(model|end)\s+([A-Za-z_][A-Za-z0-9_]*)?"
    r")"
)


def extract_bio_neuroml_bngl_kappa_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("#") or st.startswith("//") or st.startswith("<!--"):
            continue
        m = _BIO_XML_RE.match(line)
        if m:
            tag = m.group(1)
            attrs = m.group(2) or ""
            am = _BIO_ATTR_RE.search(attrs)
            ident = _clean_ident(am.group(1), tag) if am else tag
            kind = "class" if tag.lower() in ("neuroml", "network", "cell", "lems", "componenttype", "simulation", "copasi", "model") else "def"
            anchors.append((idx, kind, f"{tag.lower()}:{ident}"[:56], st))
            continue
        m = _BIO_DSL_RE.match(line)
        if m:
            if m.group(1):
                sec = _clean_ident(m.group(1))
                anchors.append((idx, "class", f"bngl:{sec}"[:56], st))
            elif m.group(2):
                kw = m.group(2).lower()
                nm = _clean_ident(m.group(3).split("(")[0].split()[0], kw)
                anchors.append((idx, "const" if kw in ("var", "init", "obs", "plot", "def") else "class", f"ka:{kw}_{nm}"[:56], st))
            elif m.group(4):
                anchors.append((idx, "def", f"ka_rule:{_clean_ident(m.group(4))}"[:56], st))
            elif m.group(5):
                anchors.append((idx, "class" if m.group(5) == "model" else "def", f"ant:{_clean_ident(m.group(6))}"[:56], st))
            elif m.group(7) == "model" and m.group(8):
                anchors.append((idx, "class", f"ant:{_clean_ident(m.group(8))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "bio_neuro"), band)


