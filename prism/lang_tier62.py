"""Skeleton extractors for Tier-62 universal OSS languages (stdlib only):
OWL / RDF XML Ontology (`.owl`, `.rdf`), Notation3 Semantic Logic (`.n3`),
SubStation Alpha Subtitles (`.ass`), Tmux Configuration (`.tmux`),
and NuGet Package Spec (`.nuspec`).

Expands Prism v10.9 to 296 universal languages (100% Python stdlib, zero external deps).

Every extractor enforces the strict Prism `SkeletonEvent` contract:
  - 1-based inclusive `(start_line, end_line)`, strictly ordered & disjoint (`next.start_line > prev.end_line`)
  - Leading comments / docstrings attached to their declaration
  - Non-empty clipped `signature`
  - Container declarations emit a header span (`start..line before first member`) with
    `container_end_line` on the container's closing line so nested members remain disjoint.
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_owl_rdf_skeleton",
    "extract_n3_skeleton",
    "extract_ass_subtitle_skeleton",
    "extract_tmux_skeleton",
    "extract_nuspec_skeleton",
]


def _fallback_doc_event(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    for ln in lines:
        s = ln.strip()
        if s:
            return (_mk(lines, path, 0, n - 1, kind, unique("file_doc", 1), band, _sig_from_line(s)),)
    return ()


def _attach_prefix_doc(lines: Sequence[str], idx: int, floor: int, prefixes: tuple[str, ...]) -> int:
    cur = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            k -= 1
            continue
        if any(s.startswith(p) for p in prefixes):
            cur = k
            k -= 1
            continue
        break
    return cur


# =============================================================================
# 1. OWL / RDF XML Ontology (.owl, .rdf)
# =============================================================================

_OWL_TAG_RX = re.compile(
    r"^\s*<((?:(?:owl|rdfs|rdf):)?(?:Ontology|Class|ObjectProperty|DatatypeProperty|AnnotationProperty|OntologyProperty|NamedIndividual|Property|Description|Axiom|AllDisjointClasses|AllDisjointProperties|AllDifferent|TransitiveProperty|SymmetricProperty|FunctionalProperty|InverseFunctionalProperty|AsymmetricProperty|ReflexiveProperty|IrreflexiveProperty|Restriction|Datatype))\b([^>]*)"
)
_OWL_ABOUT_RX = re.compile(r'\brdf:(?:about|ID|resource)\s*=\s*"([^"]+)"')


def extract_owl_rdf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """OWL/RDF XML (`.owl`, `.rdf`): prefixed or default-xmlns `<Ontology>`, `<Class>`, `<*Property>`, `<Axiom>`, `<rdf:Description>` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        ln = lines[i]
        m = _OWL_TAG_RX.match(ln)
        if not m:
            i += 1
            continue
        if not events and i > 0:
            # Capture <?xml ...?> / <!DOCTYPE ...> / <rdf:RDF xmlns=...> preamble header
            pre_en = _attach_prefix_doc(lines, i, 0, ("<!--",)) - 1
            while pre_en >= 0 and not lines[pre_en].strip():
                pre_en -= 1
            if pre_en >= 0:
                psig = next((lines[k].strip() for k in range(pre_en + 1) if lines[k].strip()), lines[0])
                if pre_en > 180:
                    cur, part = 0, 1
                    while cur <= pre_en:
                        cen = min(pre_en, cur + 139)
                        events.append(_mk(lines, path, cur, cen, "imports", unique(f"rdf_header_p{part}", cur + 1), b, _sig_from_line(psig if part == 1 else lines[cur])))
                        cur, part = cen + 1, part + 1
                else:
                    events.append(_mk(lines, path, 0, pre_en, "imports", unique("rdf_header", 1), b, _sig_from_line(psig)))
                floor = pre_en + 1
        tag, attrs = m.group(1), m.group(2)
        st = _attach_prefix_doc(lines, i, floor, ("<!--",))
        close_tok = f"</{tag}>"
        if "/>" in ln[m.start():] or close_tok in ln:
            en = i
        else:
            depth = 1
            en = i
            j = i + 1
            open_tok = f"<{tag}"
            while j < n:
                lj = lines[j]
                if open_tok in lj and "/>" not in lj and close_tok not in lj:
                    depth += lj.count(open_tok)
                if close_tok in lj:
                    depth -= lj.count(close_tok)
                    if depth <= 0:
                        en = j
                        break
                j += 1
            else:
                en = n - 1
        ma = _OWL_ABOUT_RX.search(attrs)
        raw_id = ma.group(1) if ma else ""
        short_id = raw_id.rsplit("#", 1)[-1].rsplit("/", 1)[-1] if raw_id else ""
        clean = re.sub(r"[^A-Za-z0-9_.-]+", "_", short_id).strip("_")[:36]
        tshort = tag.split(":", 1)[-1]
        sym = f"{tshort}:{clean}" if clean else tshort
        kind = "imports" if tshort == "Ontology" else ("class" if "Class" in tshort else "const")
        if (en - st) > 180:
            cur = st
            part = 1
            while cur <= en:
                cen = min(en, cur + 139)
                csig = _sig_from_line(lines[i] if cur == st else next((lines[k] for k in range(cur, cen + 1) if lines[k].strip()), lines[i]))
                events.append(_mk(lines, path, cur, cen, kind, unique(f"{sym}_p{part}", cur + 1), b, csig))
                cur = cen + 1
                part += 1
        else:
            events.append(_mk(lines, path, st, en, kind, unique(sym, st + 1), b, _sig_from_line(ln)))
        floor = en + 1
        i = en + 1

    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 2. Notation3 Semantic Logic (.n3)
# =============================================================================

_N3_PREF_RX = re.compile(r"^\s*(?:@prefix|@base|@keywords|@forAll|@forSome|PREFIX|BASE)\b", re.I)
_N3_SUBJ_RX = re.compile(r"^([A-Za-z_:][A-Za-z0-9_.:-]*|<[^>]+>|\{|\[)")


def _strip_n3_comment_and_strings(line: str) -> str:
    """Strip N3 `#` comments only outside `<IRI#frag>` and `"..."` string literals."""
    out: list[str] = []
    in_str = False
    in_iri = False
    esc = False
    for ch in line:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if in_iri:
            if ch == ">":
                in_iri = False
            continue
        if ch == '"':
            in_str = True
            continue
        if ch == "<":
            in_iri = True
            continue
        if ch == "#":
            break
        out.append(ch)
    return "".join(out)


def extract_n3_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Notation3 (`.n3`): `@prefix`/`@base`/`@forAll` directives, logic rules `{...} => {...}`, blank-node proofs `[...]`, and RDF subject blocks (chunked <=140L)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("#"):
            i += 1
            continue
        if _N3_PREF_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = i
            j = i + 1
            while j < n:
                js = lines[j].strip()
                if not js or js.startswith("#"):
                    j += 1
                    continue
                if _N3_PREF_RX.match(lines[j]):
                    en = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, en, "imports", unique("n3_prefixes", st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue

        ms = _N3_SUBJ_RX.match(ln)
        if ms:
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            depth = 0
            en = i
            j = i
            while j < n:
                code = _strip_n3_comment_and_strings(lines[j])
                for ch in code:
                    if ch in "{[(":
                        depth += 1
                    elif ch in "}])" and depth > 0:
                        depth -= 1
                en = j
                if depth == 0 and code.rstrip().endswith("."):
                    break
                j += 1
            tok = ms.group(1)
            is_rule = tok == "{"
            sym_base = f"rule_L{i+1}" if is_rule else ("bnode" if tok == "[" else (re.sub(r"[^A-Za-z0-9_.:-]+", "_", tok.strip("<>")).strip("_")[:40] or "stmt"))
            kind = "func" if is_rule else "const"
            if (en - st) > 180:
                cur, part = st, 1
                while cur <= en:
                    cen = min(en, cur + 139)
                    csig = _sig_from_line(ln if cur == st else next((lines[k] for k in range(cur, cen + 1) if lines[k].strip()), ln))
                    events.append(_mk(lines, path, cur, cen, kind, unique(f"{sym_base}_p{part}", cur + 1), b, csig))
                    cur, part = cen + 1, part + 1
            else:
                events.append(_mk(lines, path, st, en, kind, unique(sym_base, st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue
        i += 1

    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 3. SubStation Alpha Subtitles (.ass)
# =============================================================================

_ASS_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]\s*$")


def extract_ass_subtitle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """SubStation Alpha (`.ass`): `[Script Info]`, `[V4+ Styles]`, `[Events]` sections (chunked <=140L)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors = [(i, m.group(1).strip()) for i, ln in enumerate(lines) if (m := _ASS_SEC_RX.match(ln))]
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, sec) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, (";",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, (";",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        clean = re.sub(r"[^A-Za-z0-9_.-]+", "_", sec).strip("_") or "section"
        if (en - st) > 180:
            cur = st
            part = 1
            while cur <= en:
                cen = min(en, cur + 139)
                csig = _sig_from_line(lines[idx] if cur == st else next((lines[k] for k in range(cur, cen + 1) if lines[k].strip()), lines[idx]))
                events.append(_mk(lines, path, cur, cen, "class", unique(f"{clean[:36]}_p{part}", cur + 1), b, csig))
                cur = cen + 1
                part += 1
        else:
            events.append(_mk(lines, path, st, en, "class", unique(clean[:48], st + 1), b, _sig_from_line(lines[idx])))
        floor = en + 1
    return tuple(events)


# =============================================================================
# 4. Tmux Configuration (.tmux)
# =============================================================================

_TMUX_SRC_RX = re.compile(r"^\s*source(?:-file)?\b")
_TMUX_BIND_RX = re.compile(r"^\s*(?:bind|bind-key|unbind|unbind-key)\b")
_TMUX_SET_RX = re.compile(r"^\s*(?:set|set-option|setw|set-window-option|set-hook)\b")


def extract_tmux_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Tmux Config (`.tmux`): `source-file`, `set`/`setw` option groups, and `bind-key` keybinding groups."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def cat_of(ln: str) -> str:
        if _TMUX_SRC_RX.match(ln):
            return "imports"
        if _TMUX_BIND_RX.match(ln):
            return "bind"
        if _TMUX_SET_RX.match(ln):
            return "set"
        return "cmd"

    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("#"):
            i += 1
            continue
        cat = cat_of(ln)
        st = _attach_prefix_doc(lines, i, floor, ("#",))
        en = i
        while en + 1 < n and lines[en].rstrip().endswith("\\"):
            en += 1
        j = en + 1
        while j < n and (en - st) < 90:
            js = lines[j].strip()
            if not js:
                j += 1
                continue
            if js.startswith("#"):
                j += 1
                continue
            if cat_of(lines[j]) == cat:
                en = j
                while en + 1 < n and lines[en].rstrip().endswith("\\"):
                    en += 1
                j = en + 1
                continue
            break
        kind = "imports" if cat == "imports" else ("func" if cat == "bind" else "const")
        lbl = {"imports": "tmux_sources", "bind": "tmux_bindings", "set": "tmux_options", "cmd": "tmux_cmds"}[cat]
        events.append(_mk(lines, path, st, en, kind, unique(lbl, st + 1), b, _sig_from_line(ln)))
        floor = en + 1
        i = en + 1

    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 5. NuGet Package Spec (.nuspec)
# =============================================================================

_NUSPEC_TAG_RX = re.compile(r"^\s*<(metadata|dependencies|frameworkReferences|contentFiles|files|references)\b")


def extract_nuspec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """NuGet Spec (`.nuspec`): `<metadata>`, `<dependencies>`, `<files>` XML blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        ln = lines[i]
        m = _NUSPEC_TAG_RX.match(ln)
        if not m:
            i += 1
            continue
        tag = m.group(1)
        st = _attach_prefix_doc(lines, i, floor, ("<!--",))
        close_tok = f"</{tag}>"
        if "/>" in ln[m.start():] or close_tok in ln:
            en = i
        else:
            en = i
            j = i + 1
            while j < n:
                if close_tok in lines[j]:
                    en = j
                    break
                j += 1
            else:
                en = n - 1
        kind = "imports" if tag in ("dependencies", "references", "frameworkReferences") else "class"
        events.append(_mk(lines, path, st, en, kind, unique(tag, st + 1), b, _sig_from_line(ln)))
        floor = en + 1
        i = en + 1

    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)
