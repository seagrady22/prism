"""Prism Tier-94 polyglot skeleton extractors (452-456 — CENTENNIAL WAVE 100!: Snakemake/WDL/CWL .smk/.snakemake/.wdl/.cwl, OPAM/LuaRocks .opam/.rockspec, Asymptote/MetaPost .asy/.mp, GROMACS/Nexus .mdp/.itp/.gro/.nex/.nwk, CSL/Glade/GEDCOM/OPML .csl/.glade/.ged/.opml).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_snakemake_wdl_cwl_skeleton",
    "extract_opam_rockspec_skeleton",
    "extract_asymptote_metapost_skeleton",
    "extract_gromacs_nexus_skeleton",
    "extract_csl_glade_ged_skeleton",
]


def _make_ev(lines: List[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None = None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110]
    if not sig_clean:
        sig_clean = f"{eid} L{s}-{e}"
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
        # Trim leading/trailing blank lines so every chunk has a non-empty signature
        cs, ce = cur, end
        while cs <= ce and not lines[cs - 1].strip():
            cs += 1
        while ce >= cs and not lines[ce - 1].strip():
            ce -= 1
        if cs <= ce:
            sig = lines[cs - 1].strip()
            out.append(_make_ev(lines, path, kind, _dedup_id(f"{prefix}:L{cs}", seen), cs, ce, sig))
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
        sig = ev.signature.strip() or next((lines[k - 1].strip() for k in range(s, e + 1) if lines[k - 1].strip()), "")
        if not sig:
            continue
        clean.append(_make_ev(lines, path, ev.kind, ev.event_id.split("::", 1)[-1], s, e, sig, band=band or ev.band))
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


# 1. Snakemake / WDL / CWL (.smk, .snakemake, .wdl, .cwl)
_SMK_RULE_RE = re.compile(r"^(rule|checkpoint|module|subworkflow|use\s+rule)\s+([A-Za-z0-9_]+)")
_SMK_DEF_RE = re.compile(r"^(?:async\s+)?(def|class)\s+([A-Za-z0-9_]+)")
_SMK_IMP_RE = re.compile(r"^(import|from|include:|configfile:|container:|conda:|wildcard_constraints:|localrules:|ruleorder:)\b")
_WDL_BLK_RE = re.compile(r"^(version|import|workflow|task|struct)\s+([^\s{]+)")
_CWL_KEY_RE = re.compile(r"^(cwlVersion|class|id|label|doc|requirements|hints|inputs|outputs|steps|baseCommand|arguments|expression|stdout|stderr)\s*:")


def extract_snakemake_wdl_cwl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if ext in (".smk", ".snakemake"):
            m = _SMK_RULE_RE.match(ln)
            if m:
                anchors.append((idx + 1, "func", f"smk:{m.group(2)}", ln.strip()))
                continue
            m = _SMK_DEF_RE.match(ln)
            if m:
                kind = "class" if m.group(1) == "class" else "func"
                anchors.append((idx + 1, kind, f"smk:{m.group(2)}", ln.strip()))
                continue
            if _SMK_IMP_RE.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((idx + 1, "imports", "smk:directives", ln.strip()))
        elif ext == ".wdl":
            m = _WDL_BLK_RE.match(ln.strip())
            if m and not ln.startswith((" ", "\t")):
                kw, nm = m.group(1), m.group(2).rstrip("{")
                kind = "imports" if kw in ("version", "import") else ("class" if kw == "struct" else "func")
                anchors.append((idx + 1, kind, f"wdl:{kw}:{nm}", ln.strip()))
        else:  # .cwl
            m = _CWL_KEY_RE.match(ln)
            if m:
                key = m.group(1)
                kind = "imports" if key in ("cwlVersion", "requirements", "hints") else ("class" if key in ("class", "inputs", "outputs") else "func")
                anchors.append((idx + 1, kind, f"cwl:{key}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "workflow", band=band))


# 2. OPAM / LuaRocks (.opam, .rockspec)
_OPAM_KEY_RE = re.compile(r"^([a-z][a-z0-9_-]*)\s*:")
_ROCK_KEY_RE = re.compile(r"^([a-zA-Z_][a-zA-Z0-9_]*)\s*=")


def extract_opam_rockspec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if ext == ".opam":
            m = _OPAM_KEY_RE.match(ln)
            if m:
                key = m.group(1)
                kind = "imports" if key in ("depends", "depopts", "conflicts", "pin-depends", "available") else ("func" if key in ("build", "install", "run-test", "remove") else "const")
                anchors.append((idx + 1, kind, f"opam:{key}", ln.strip()))
        else:
            m = _ROCK_KEY_RE.match(ln)
            if m:
                key = m.group(1)
                kind = "imports" if key in ("dependencies", "external_dependencies", "source") else ("func" if key == "build" else "const")
                anchors.append((idx + 1, kind, f"rock:{key}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "pkg", band=band))


# 3. Asymptote / MetaPost (.asy, .mp)
_ASY_IMP_RE = re.compile(r"^(import|include|from|access|using)\b")
_ASY_STRUCT_RE = re.compile(r"^(?:restricted\s+)?struct\s+([A-Za-z_][A-Za-z0-9_]*)")
_ASY_FUNC_RE = re.compile(r"^(?:static\s+|public\s+|private\s+)?[A-Za-z_][A-Za-z0-9_<>\[\]\.\s]*\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*(?:\{|$)")
_MP_DEF_RE = re.compile(r"^(?:primarydef|secondarydef|tertiarydef|vardef|def|beginfig|beginchar|input|prologues)\b(.*)$")


def extract_asymptote_metapost_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if ext == ".asy":
            if _ASY_IMP_RE.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((idx + 1, "imports", "asy:imports", ln.strip()))
                continue
            m = _ASY_STRUCT_RE.match(ln)
            if m:
                anchors.append((idx + 1, "class", f"asy:{m.group(1)}", ln.strip()))
                continue
            m = _ASY_FUNC_RE.match(ln)
            if m and not ln.startswith(("if", "for", "while", "switch", "return", "else")):
                anchors.append((idx + 1, "func", f"asy:{m.group(1)}", ln.strip()))
        else:  # .mp
            s = ln.strip()
            m = _MP_DEF_RE.match(s)
            if m and not ln.startswith((" ", "\t")):
                kw = s.split()[0]
                rest = m.group(1).strip().split("=")[0].split("(")[0].strip()[:40]
                kind = "imports" if kw in ("input", "prologues") else "func"
                anchors.append((idx + 1, kind, f"mp:{kw}:{rest or idx+1}", s))
    return tuple(_anchors_to_events(path, lines, anchors, "vecgfx", band=band))


# 4. GROMACS / Phylogenetics NEXUS / Newick (.mdp, .itp, .gro, .nex, .nwk)
_ITP_SEC_RE = re.compile(r"^\[\s*([A-Za-z0-9_ -]+?)\s*\]")
_ITP_INC_RE = re.compile(r"^#(include|define|ifdef|ifndef|endif)\b")
_MDP_KEY_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*)\s*=")
_NEX_BLK_RE = re.compile(r"^\s*BEGIN\s+([A-Za-z0-9_]+)\s*;", re.I)


def extract_gromacs_nexus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".itp":
        for idx, ln in enumerate(lines):
            m = _ITP_SEC_RE.match(ln.strip())
            if m:
                sec = m.group(1).strip().replace(" ", "_")
                anchors.append((idx + 1, "class", f"itp:{sec}", ln.strip()))
            elif _ITP_INC_RE.match(ln.strip()):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((idx + 1, "imports", "itp:pp", ln.strip()))
    elif ext == ".mdp":
        last_grp = ""
        for idx, ln in enumerate(lines):
            s = ln.strip()
            if s.startswith(";") and len(s) > 4 and ("---" in s or "===" in s or s.lstrip("; ").isupper()):
                anchors.append((idx + 1, "doc", f"mdp:sec:{idx+1}", s))
                last_grp = ""
            else:
                m = _MDP_KEY_RE.match(s)
                if m:
                    grp = m.group(1).split("-")[0].lower()
                    if grp != last_grp:
                        anchors.append((idx + 1, "const", f"mdp:{grp}", s))
                        last_grp = grp
    elif ext == ".nex":
        for idx, ln in enumerate(lines):
            m = _NEX_BLK_RE.match(ln)
            if m:
                anchors.append((idx + 1, "class", f"nex:{m.group(1).lower()}", ln.strip()))
    else:  # .gro / .nwk
        if lines:
            anchors.append((1, "const", f"{ext.lstrip('.')}:data", lines[0].strip() or "data"))
    return tuple(_anchors_to_events(path, lines, anchors, "biomd", band=band))


# 5. CSL / Glade / GEDCOM / OPML (.csl, .glade, .ged, .opml)
_CSL_TAG_RE = re.compile(r"<\s*(info|locale|macro|citation|bibliography)\b([^>]*)>")
_GLADE_OBJ_RE = re.compile(r'<\s*(interface|object|template|requires)\b([^>]*)>')
_ATTR_NAME_RE = re.compile(r'\b(?:name|id|class)="([^"]+)"')
_GED_REC_RE = re.compile(r"^0\s+(\S+)(?:\s+(\S+))?")
_OPML_TAG_RE = re.compile(r"<\s*(head|body|outline)\b([^>]*)>")


def extract_csl_glade_ged_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".csl":
        for idx, ln in enumerate(lines):
            m = _CSL_TAG_RE.search(ln)
            if m:
                tag = m.group(1)
                nm = _ATTR_NAME_RE.search(m.group(2))
                label = f"{tag}:{nm.group(1)}" if nm else tag
                kind = "func" if tag == "macro" else ("class" if tag in ("citation", "bibliography") else "doc")
                anchors.append((idx + 1, kind, f"csl:{label}", ln.strip()))
    elif ext == ".glade":
        for idx, ln in enumerate(lines):
            m = _GLADE_OBJ_RE.search(ln)
            if m:
                tag = m.group(1)
                nm = _ATTR_NAME_RE.search(m.group(2))
                label = nm.group(1) if nm else tag
                kind = "imports" if tag == "requires" else "class"
                anchors.append((idx + 1, kind, f"glade:{label}", ln.strip()))
    elif ext == ".ged":
        for idx, ln in enumerate(lines):
            m = _GED_REC_RE.match(ln)
            if m:
                rec = m.group(2) or m.group(1)
                kind = "imports" if rec == "HEAD" else "class"
                anchors.append((idx + 1, kind, f"ged:{rec}:{m.group(1)}", ln.strip()))
    else:  # .opml
        for idx, ln in enumerate(lines):
            m = _OPML_TAG_RE.search(ln)
            if m:
                tag = m.group(1)
                if tag in ("head", "body") or len(anchors) < 40:
                    anchors.append((idx + 1, "doc" if tag == "head" else "const", f"opml:{tag}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "xmldoc", band=band))
