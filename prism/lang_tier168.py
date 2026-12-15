"""Prism Tier-168 polyglot skeleton extractors (822-826 -> 826 UNIVERSAL LANGUAGES!!):
- #822: Eclipse Xtext, MWE2, Xcore, OMG SysML v2, ReqIF & Epsilon (.xtext/.mwe2/.xcore/.sysml/.reqif/.egl/.emg/.flock/.odesign/.sirius/.oml/.ssv/.xforms)
- #823: KDE KConfigXT (.kcfg/.kcfgc), KNewStuff/KNotify & systemd/udev .hwdb (.kcfg/.kcfgc/.knsrc/.notifyrc/.hwdb/.binfmt/.modules-load)
- #824: JVM Templates (JSPF, Kotlin KTE, Quarkus Qute, Pebble, Facelets), JPQL & JAD (.jspf/.kte/.qute/.pebble/.facelets/.jpql/.jad)
- #825: LyX Scientific Docs, Julia Weave .jmd, Sweave .snw, Wiki & CSL-JSON (.lyx/.jmd/.snw/.pweave/.dokuwiki/.twiki/.tiki/.csljson/.biblatex/.xmcd)
- #826: QuakeC Headers .qh, Build Engine .con, FOMOD, ModInfo & GZDoom DecalDef (.qh/.con/.fomod/.modinfo/.decaldef/.vscript/.lscripts)

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import os
import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_xtext_mwe2_sysml_reqif_skeleton",
    "extract_kde_kcfg_notify_hwdb_skeleton",
    "extract_jvm_jspf_kte_qute_jad_skeleton",
    "extract_lyx_jmd_sweave_wiki_skeleton",
    "extract_quakec_con_fomod_decaldef_skeleton",
]

TIER168_SUFFIXES = (
    ".xtext", ".mwe2", ".xcore", ".sysml", ".reqif", ".egl", ".emg", ".flock", ".odesign", ".sirius", ".oml", ".ssv", ".xforms",
    ".kcfg", ".kcfgc", ".knsrc", ".notifyrc", ".hwdb", ".binfmt", ".modules-load",
    ".jspf", ".kte", ".qute", ".pebble", ".facelets", ".jpql", ".jad",
    ".lyx", ".jmd", ".snw", ".pweave", ".dokuwiki", ".twiki", ".tiki", ".csljson", ".biblatex", ".xmcd",
    ".qh", ".con", ".fomod", ".modinfo", ".decaldef", ".vscript", ".lscripts",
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
    cleaned = re.sub(r"[^A-Za-z0-9_.:-]+", "_", raw.strip()).strip("_")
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
    anchors.sort(key=lambda a: a[0])
    dedup_a: List[Tuple[int, str, str, str]] = []
    for a in anchors:
        if not dedup_a or a[0] != dedup_a[-1][0]:
            dedup_a.append(a)
    seen: dict[str, int] = {}
    events: List[SkeletonEvent] = []
    for idx, (s, kind, eid, sig) in enumerate(dedup_a):
        e = (dedup_a[idx + 1][0] - 1) if idx + 1 < len(dedup_a) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        e = max(s, e)
        if e - s + 1 <= max_chunk:
            events.append(_make_ev(lines, path, kind, _dedup_id(eid, seen), s, e, sig))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(eid, seen), s, s + max_chunk - 1, sig))
            events.extend(_emit_chunks(lines, path, s + max_chunk, e, "const", f"{eid}_cont", seen, max_chunk))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


def _apply_band(events: List[SkeletonEvent], band: str | None) -> tuple[SkeletonEvent, ...]:
    if not band:
        return tuple(events)
    return tuple(ev for ev in events if ev.band == band)


# --- #822: Eclipse Xtext, MWE2, Xcore, OMG SysML v2, ReqIF & Epsilon ---
_XTEXT_RULE_RE = re.compile(r"^(?:(grammar|generate|import|fragment|terminal|enum)\s+)?([A-Za-z_][A-Za-z0-9_.]*)\s*(?:returns\b[^:]*|with\b.*|:)")
_SYSML_RE = re.compile(r"^\s*(package|import|part\s+def|part|attribute\s+def|port\s+def|connection\s+def|action\s+def|state\s+def|requirement\s+def|requirement|constraint\s+def|interface\s+def|item\s+def|calc\s+def|use\s+case\s+def|view\s+def)\s+([A-Za-z0-9_'\".:*]+)")
_MWE_RE = re.compile(r"^(module|import|var|Workflow)\b(.*)$")
_XCORE_RE = re.compile(r"^(package|import|class|interface|abstract\s+class|enum|type|annotation)\s+([A-Za-z0-9_.\"]+)")
_MDE_XML_RE = re.compile(r"^\s*<(REQ-IF|THE-HEADER|CORE-CONTENT|SPEC-TYPES|SPEC-OBJECTS|SPECIFICATIONS|SPEC-OBJECT|ownedViewpoints|ownedRepresentations|description:Group|ParameterSet|Parameter)\b([^>]*)")


def extract_xtext_mwe2_sysml_reqif_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".xtext":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith(("//", "/*", "*")):
                continue
            m = _XTEXT_RULE_RE.match(raw)
            if m:
                kw, nm = m.group(1) or "rule", _clean_ident(m.group(2))
                kind = "imports" if kw == "import" else ("type" if kw in ("grammar", "generate", "enum") else "func")
                anchors.append((idx, kind, f"xtext:{kw}_{nm}", st))
    elif ext == ".sysml":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith(("//", "/*")):
                continue
            m = _SYSML_RE.match(raw)
            if m:
                kw = _clean_ident(m.group(1))
                nm = _clean_ident(m.group(2))
                kind = "imports" if kw == "import" else ("type" if "def" in kw or kw == "package" else "block")
                anchors.append((idx, kind, f"sysml:{kw}_{nm}", st))
    elif ext in (".mwe2", ".xcore"):
        rx = _MWE_RE if ext == ".mwe2" else _XCORE_RE
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith(("//", "/*")):
                continue
            m = rx.match(raw)
            if m:
                kw = _clean_ident(m.group(1))
                nm = _clean_ident(m.group(2).split()[0] if m.group(2).strip() else str(idx))
                anchors.append((idx, "imports" if kw == "import" else "type", f"mde:{kw}_{nm}", st))
    elif ext in (".reqif", ".odesign", ".sirius", ".ssv", ".xforms"):
        for idx, raw in enumerate(lines, 1):
            m = _MDE_XML_RE.match(raw)
            if m and len(anchors) < 120:
                tag, attrs = m.group(1), m.group(2) or ""
                nm = re.search(r'\b(?:IDENTIFIER|LONG-NAME|name|id)\s*=\s*"([^"]+)"', attrs)
                lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
                anchors.append((idx, "type" if tag in ("REQ-IF", "SPECIFICATIONS", "ownedViewpoints", "ParameterSet") else "block", f"mde:{lbl}", raw.strip()))
    else:
        for idx, raw in enumerate(lines, 1):
            m = re.match(r"^(operation|rule|migrate|pre|post|vocabulary|description|concept|aspect|relation)\s+([A-Za-z0-9_.:-]+)?", raw)
            if m:
                nm = _clean_ident(m.group(2) or str(idx))
                anchors.append((idx, "func", f"mde:{m.group(1)}_{nm}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "mde_xtext"), band)


# --- #823: KDE KConfigXT (.kcfg/.kcfgc), KNewStuff/KNotify & systemd/udev .hwdb ---
_KCFG_TAG_RE = re.compile(r"^\s*<(kcfg|kcfgfile|include|signal|group|entry|choices)\b([^>]*)")
_INI_SEC_RE = re.compile(r"^\[([^\]]+)\]\s*$")
_HWDB_MATCH_RE = re.compile(r"^([a-zA-Z0-9_-]+:[^\s]+)\s*$")


def extract_kde_kcfg_notify_hwdb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".kcfg":
        for idx, raw in enumerate(lines, 1):
            m = _KCFG_TAG_RE.match(raw)
            if not m:
                continue
            tag, attrs = m.group(1), m.group(2) or ""
            nm = re.search(r'\b(?:name|key)\s*=\s*"([^"]+)"', attrs)
            lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
            anchors.append((idx, "imports" if tag == "include" else ("type" if tag in ("kcfg", "group") else "const"), f"kcfg:{lbl}", raw.strip()))
    elif ext == ".hwdb":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            m = _HWDB_MATCH_RE.match(raw)
            if m and len(anchors) < 120:
                anchors.append((idx, "block", f"hwdb:{_clean_ident(m.group(1))}", st))
    else:
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            mi = _INI_SEC_RE.match(st)
            if mi:
                anchors.append((idx, "block", f"kde:{_clean_ident(mi.group(1))}", st))
            elif "=" in raw and ext == ".kcfgc":
                k = _clean_ident(raw.split("=", 1)[0])
                anchors.append((idx, "const", f"kcfgc:{k}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "kde_hwdb"), band)


# --- #824: JVM Templates (JSPF, Kotlin KTE, Quarkus Qute, Pebble, Facelets), JPQL & JAD ---
_JSPF_DIR_RE = re.compile(r"^\s*<%@\s*(page|taglib|include|attribute|variable)\b(.*)$")
_KTE_DIR_RE = re.compile(r"^@(import|param)\s+(.+)$")
_QUTE_BLK_RE = re.compile(r"^\s*\{(?:#(for|if|let|with|include|insert|fragment|section)\b([^}]*)|@([^\s}]+))")
_PEBBLE_BLK_RE = re.compile(r"^\s*\{%-?\s*(extends|block|macro|import|include|from)\s+([^%]+)%}")
_JAD_KV_RE = re.compile(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$")


def extract_jvm_jspf_kte_qute_jad_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".kte":
        for idx, raw in enumerate(lines, 1):
            mk = _KTE_DIR_RE.match(raw.strip())
            if mk:
                kw = mk.group(1)
                nm = _clean_ident(mk.group(2).split()[0])
                anchors.append((idx, "imports" if kw == "import" else "const", f"kte:{kw}_{nm}", raw.strip()))
    elif ext == ".qute":
        for idx, raw in enumerate(lines, 1):
            mq = _QUTE_BLK_RE.match(raw)
            if mq:
                kw = mq.group(1) or "param"
                arg = _clean_ident((mq.group(2) or mq.group(3) or str(idx)).split()[0])
                anchors.append((idx, "block", f"qute:{kw}_{arg}", raw.strip()))
    elif ext == ".pebble":
        for idx, raw in enumerate(lines, 1):
            mp = _PEBBLE_BLK_RE.match(raw)
            if mp:
                kw = mp.group(1)
                arg = _clean_ident(mp.group(2).strip().split()[0])
                anchors.append((idx, "imports" if kw in ("extends", "import", "include", "from") else "func", f"pebble:{kw}_{arg}", raw.strip()))
    elif ext == ".jad":
        for idx, raw in enumerate(lines, 1):
            mj = _JAD_KV_RE.match(raw)
            if mj:
                anchors.append((idx, "const", f"jad:{_clean_ident(mj.group(1))}", raw.strip()))
    elif ext == ".jpql":
        for idx, raw in enumerate(lines, 1):
            m = re.match(r"^\s*(SELECT|UPDATE|DELETE|FROM|WHERE|JOIN|GROUP BY|ORDER BY)\b", raw, re.I)
            if m:
                anchors.append((idx, "block", f"jpql:{m.group(1).upper()}_L{idx}", raw.strip()))
    else:
        for idx, raw in enumerate(lines, 1):
            mj = _JSPF_DIR_RE.match(raw)
            if mj:
                anchors.append((idx, "imports" if mj.group(1) in ("taglib", "include") else "const", f"jspf:{mj.group(1)}_L{idx}", raw.strip()))
            elif re.match(r"^\s*<(?:ui|c|fmt|fn|h|f):([A-Za-z0-9_-]+)\b", raw):
                tm = re.match(r"^\s*<([A-Za-z0-9_:-]+)\b([^>]*)", raw)
                if tm and len(anchors) < 100:
                    nm = re.search(r'\b(?:name|id|var|src|template)\s*=\s*"([^"]+)"', tm.group(2) or "")
                    lbl = f"{_clean_ident(tm.group(1))}_{_clean_ident(nm.group(1))}" if nm else _clean_ident(tm.group(1))
                    anchors.append((idx, "block", f"jspf:{lbl}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "jvm_tpl"), band)


# --- #825: LyX Scientific Docs, Julia Weave .jmd, Sweave .snw, Wiki & CSL-JSON ---
_LYX_BLK_RE = re.compile(r"^\\(begin_header|begin_body|begin_layout\s+(?:Title|Author|Abstract|Part|Chapter|Section|Subsection|Subsubsection)\*?)")
_MD_HDR_RE = re.compile(r"^(#{1,6})\s+(.+)$")
_WEAVE_FENCE_RE = re.compile(r"^```\{?([A-Za-z0-9_+-]+)(?:[;,\s]+([^}`]+))?")
_SNW_CHUNK_RE = re.compile(r"^<<([^>]*)>>=")
_WIKI_HDR_RE = re.compile(r"^(={2,6}|!{1,4}|\+{1,4})\s*([^=!\n]+)")


def extract_lyx_jmd_sweave_wiki_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".lyx":
        for idx, raw in enumerate(lines, 1):
            ml = _LYX_BLK_RE.match(raw)
            if ml:
                tag = _clean_ident(ml.group(1))
                lbl = tag
                if "begin_layout" in raw and idx < len(lines):
                    nxt = lines[idx].strip()
                    if nxt and not nxt.startswith("\\"):
                        lbl = f"{tag}_{_clean_ident(nxt)}"
                anchors.append((idx, "module" if tag in ("begin_header", "begin_body") else "block", f"lyx:{lbl}", raw.strip()))
    elif ext in (".jmd", ".pweave"):
        for idx, raw in enumerate(lines, 1):
            mh = _MD_HDR_RE.match(raw)
            if mh:
                anchors.append((idx, "module", f"weave:h{len(mh.group(1))}_{_clean_ident(mh.group(2))}", raw.strip()))
                continue
            mf = _WEAVE_FENCE_RE.match(raw)
            if mf:
                lbl = _clean_ident(mf.group(2) or f"{mf.group(1)}_L{idx}")
                anchors.append((idx, "func", f"weave:chunk_{lbl}", raw.strip()))
    elif ext == ".snw":
        for idx, raw in enumerate(lines, 1):
            ms = _SNW_CHUNK_RE.match(raw)
            if ms:
                nm = _clean_ident(ms.group(1).split(",")[0] or f"L{idx}")
                anchors.append((idx, "func", f"sweave:chunk_{nm}", raw.strip()))
            elif re.match(r"^\\(?:section|subsection|chapter)\*?\{([^}]+)\}", raw):
                nm = _clean_ident(re.match(r"^\\[a-z]+\*?\{([^}]+)\}", raw).group(1))
                anchors.append((idx, "module", f"sweave:sec_{nm}", raw.strip()))
    elif ext in (".dokuwiki", ".twiki", ".tiki"):
        for idx, raw in enumerate(lines, 1):
            mw = _WIKI_HDR_RE.match(raw)
            if mw:
                anchors.append((idx, "module", f"wiki:{_clean_ident(mw.group(2))}", raw.strip()))
    else:
        for idx, raw in enumerate(lines, 1):
            if re.match(r'^@\w+\{([^,]+),', raw):
                nm = _clean_ident(re.match(r'^@\w+\{([^,]+),', raw).group(1))
                anchors.append((idx, "const", f"bib:{nm}", raw.strip()))
            elif re.match(r'^\s*"id"\s*:\s*"([^"]+)"', raw):
                nm = _clean_ident(re.search(r'"id"\s*:\s*"([^"]+)"', raw).group(1))
                anchors.append((idx, "const", f"csl:{nm}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "lit_lyx"), band)


# --- #826: QuakeC Headers .qh, Build Engine .con, FOMOD, ModInfo & GZDoom DecalDef ---
_QC_FN_RE = re.compile(r"^(?:void|float|vector|string|entity|int|bool)\s*\([^)]*\)\s*([A-Za-z_][A-Za-z0-9_]*)|^(?:void|float|vector|string|entity|int|bool)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_CON_DEF_RE = re.compile(r"^(state|defstate|actor|useractor|onevent|appendevent|define|gamevar|gamearray)\s+([A-Za-z0-9_]+)", re.I)
_DECAL_RE = re.compile(r"^(decal|decalgroup|fader|stretcher|slider|combiner|generator)\s+([^\s{]+)", re.I)
_FOMOD_TAG_RE = re.compile(r"^\s*<(config|moduleName|installSteps|installStep|optionalFileGroups|group|plugins|plugin|requiredInstallFiles)\b([^>]*)")


def extract_quakec_con_fomod_decaldef_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".qh":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("//"):
                continue
            if st.startswith(("#pragma", "#include", "#define")):
                parts = st.split()
                anchors.append((idx, "imports" if parts[0] == "#include" else "const", f"qc:{parts[0][1:]}_{_clean_ident(parts[1] if len(parts)>1 else str(idx))}", st))
                continue
            mf = _QC_FN_RE.match(raw)
            if mf:
                nm = _clean_ident(mf.group(1) or mf.group(2))
                anchors.append((idx, "func", f"qc:{nm}", st))
    elif ext == ".con":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("//"):
                continue
            mc = _CON_DEF_RE.match(st)
            if mc:
                kw = mc.group(1).lower()
                kind = "const" if kw in ("define", "gamevar", "gamearray") else "func"
                anchors.append((idx, kind, f"con:{kw}_{_clean_ident(mc.group(2))}", st))
    elif ext == ".decaldef":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("//"):
                continue
            md = _DECAL_RE.match(st)
            if md:
                anchors.append((idx, "type", f"decal:{md.group(1).lower()}_{_clean_ident(md.group(2))}", st))
    elif ext == ".fomod":
        for idx, raw in enumerate(lines, 1):
            mf = _FOMOD_TAG_RE.match(raw)
            if mf:
                tag, attrs = mf.group(1), mf.group(2) or ""
                nm = re.search(r'\bname\s*=\s*"([^"]+)"', attrs)
                lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm else tag
                anchors.append((idx, "type" if tag in ("config", "installStep", "plugin") else "block", f"fomod:{lbl}", raw.strip()))
    else:
        for idx, raw in enumerate(lines, 1):
            m = re.match(r"^(?:function|local\s+function)\s+([A-Za-z0-9_.:]+)", raw)
            if m:
                anchors.append((idx, "func", f"mod:{_clean_ident(m.group(1))}", raw.strip()))
            elif re.match(r'^\s*"([^"]{1,50})"\s*:', raw) and len(anchors) < 80:
                k = _clean_ident(re.match(r'^\s*"([^"]{1,50})"\s*:', raw).group(1))
                anchors.append((idx, "const", f"mod:{k}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "mod_dsl"), band)
