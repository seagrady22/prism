"""Prism Tier-165 polyglot skeleton extractors (807-811 -> 811 UNIVERSAL LANGUAGES!!):
- #807: ASAM OpenDRIVE/OpenSCENARIO, Webots, ARGoS & Mocap (.xodr/.xosc/.wbt/.argos/.htr/.vsk)
- #808: Sublime Text / TextMate Grammars, Snippets & VS Code Workspace (.sublime-syntax/.sublime-build/.sublime-project/.sublime-keymap/.sublime-settings/.sublime-snippet/.sublime-completions/.tmlanguage/.tmtheme/.tmpreferences/.tmsnippet/.vscodeignore/.code-workspace/.code-snippets)
- #809: JetBrains IntelliJ, Eclipse, Xcode Themes, hOCR & DITA Bookmap (.iml/.ipr/.iws/.project/.factorypath/.prefs/.xcsettings/.xccolortheme/.dvtcolortheme/.idekeybindings/.webloc/.hocr/.bookmap)
- #810: EDA / FPGA / MCU Embedded Projects & PCB Lihata (.xise/.cprj/.csolution/.uvoptx/.eww/.lht/.qsch/.kicad_prl/.titxt)
- #811: Audio DAW / Max Gen~ DSP / Carla / Hydrogen / Audacity (.gendsp/.maxhelp/.carxp/.aup/.h2song/.h2drumkit/.h2pattern/.xmz/.kx)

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
    "extract_asam_opendrive_webots_argos_skeleton",
    "extract_sublime_textmate_vscode_ws_skeleton",
    "extract_intellij_eclipse_xcode_hocr_skeleton",
    "extract_eda_xilinx_cmsis_lihata_skeleton",
    "extract_daw_gendsp_carla_hydrogen_skeleton",
]

TIER165_SUFFIXES = (
    ".xodr", ".xosc", ".wbt", ".argos", ".htr", ".vsk",
    ".sublime-syntax", ".sublime-build", ".sublime-project", ".sublime-keymap",
    ".sublime-settings", ".sublime-snippet", ".sublime-completions",
    ".tmlanguage", ".tmtheme", ".tmpreferences", ".tmsnippet",
    ".vscodeignore", ".code-workspace", ".code-snippets",
    ".iml", ".ipr", ".iws", ".project", ".factorypath", ".prefs",
    ".xcsettings", ".xccolortheme", ".dvtcolortheme", ".idekeybindings",
    ".webloc", ".hocr", ".bookmap",
    ".xise", ".cprj", ".csolution", ".uvoptx", ".eww", ".lht", ".qsch", ".kicad_prl", ".titxt",
    ".gendsp", ".maxhelp", ".carxp", ".aup", ".h2song", ".h2drumkit", ".h2pattern", ".xmz", ".kx",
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


# --- #807: ASAM OpenDRIVE/OpenSCENARIO, Webots, ARGoS & Mocap ---
_ASAM_TAG_RE = re.compile(
    r"^\s*<(OpenDRIVE|OpenSCENARIO|header|road|junction|controller|station|ParameterDeclarations|CatalogLocations|RoadNetwork|Entities|Storyboard|Init|Story|Act|ManeuverGroup|Maneuver|Event|argos-configuration|framework|controllers|arena|physics_engines|media|visualization|KinematicModel|Parameters|Segments|Segment)\b([^>]*)"
)
_WBT_NODE_RE = re.compile(r"^(?:EXTERNPROTO|IMPORTABLE EXTERNPROTO|PROTO|DEF\s+([A-Za-z0-9_.-]+)\s+)?([A-Z][A-Za-z0-9_]+)\s*\{")
_WBT_EXTERN_RE = re.compile(r'^(?:IMPORTABLE\s+)?EXTERNPROTO\s+"([^"]+)"')
_HTR_SEC_RE = re.compile(r"^\[([^\]]+)\]\s*$")


def extract_asam_opendrive_webots_argos_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".wbt":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            me = _WBT_EXTERN_RE.match(raw)
            if me:
                anchors.append((idx, "imports", f"webots:extern_{_clean_ident(me.group(1).rsplit('/', 1)[-1])}", st))
                continue
            mn = _WBT_NODE_RE.match(raw)
            if mn:
                lbl = f"{mn.group(2)}_{_clean_ident(mn.group(1))}" if mn.group(1) else mn.group(2)
                anchors.append((idx, "type", f"webots:{lbl}", st))
    elif ext == ".htr":
        for idx, raw in enumerate(lines, 1):
            m = _HTR_SEC_RE.match(raw.strip())
            if m:
                anchors.append((idx, "block", f"htr:{_clean_ident(m.group(1))}", raw.strip()))
    else:
        for idx, raw in enumerate(lines, 1):
            m = _ASAM_TAG_RE.match(raw)
            if m:
                tag, attrs = m.group(1), m.group(2) or ""
                nm = re.search(r'\b(?:name|id|ID)\s*=\s*"([^"]+)"', attrs)
                lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
                anchors.append((idx, "type" if tag in ("OpenDRIVE", "OpenSCENARIO", "road", "junction", "Story", "Act", "arena") else "block", f"asam:{lbl}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "asam_sim"), band)


# --- #808: Sublime Text / TextMate Grammars, Snippets & VS Code Workspace ---
_SUBLIME_YAML_TOP_RE = re.compile(r"^(name|scope|file_extensions|first_line_match|hidden|variables|contexts)\s*:")
_SUBLIME_YAML_CTX_RE = re.compile(r"^\s{2}([A-Za-z0-9_.-]+)\s*:\s*$")
_PLIST_KEY_RE = re.compile(r"^\s*<key>([^<]+)</key>")
_JSON_KEY_RE = re.compile(r'^\s{1,4}"([^"]{1,60})"\s*:\s*[\[{"]')


def extract_sublime_textmate_vscode_ws_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".sublime-syntax":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            mt = _SUBLIME_YAML_TOP_RE.match(raw)
            if mt:
                anchors.append((idx, "module", f"sublime:{mt.group(1)}", st))
                continue
            mc = _SUBLIME_YAML_CTX_RE.match(raw)
            if mc:
                anchors.append((idx, "func", f"sublime:ctx_{_clean_ident(mc.group(1))}", st))
    elif ext in (".tmlanguage", ".tmtheme", ".tmpreferences", ".tmsnippet", ".sublime-snippet"):
        for idx, raw in enumerate(lines, 1):
            mk = _PLIST_KEY_RE.match(raw)
            if mk:
                k = mk.group(1).strip()
                indent = len(raw) - len(raw.lstrip(" \t"))
                if indent <= 4 or k in ("name", "scopeName", "patterns", "repository", "settings", "uuid", "tabTrigger", "scope", "content"):
                    anchors.append((idx, "type" if k in ("repository", "patterns", "settings") else "const", f"tm:{_clean_ident(k)}", raw.strip()))
            elif ext == ".sublime-snippet" and re.match(r"^\s*<(snippet|content|tabTrigger|scope|description)\b", raw):
                tag = re.match(r"^\s*<([A-Za-z0-9_-]+)", raw).group(1)
                anchors.append((idx, "block", f"snippet:{tag}", raw.strip()))
    elif ext == ".vscodeignore":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if st and (st.startswith("#") or idx == 1 or not lines[idx - 2].strip()):
                anchors.append((idx, "doc" if st.startswith("#") else "const", f"vscignore:{_clean_ident(st.lstrip('# '))}", st))
    else:
        for idx, raw in enumerate(lines, 1):
            mj = _JSON_KEY_RE.match(raw)
            if mj:
                anchors.append((idx, "block", f"editor:{_clean_ident(mj.group(1))}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "sublime_tm"), band)


# --- #809: JetBrains IntelliJ, Eclipse, Xcode Themes, hOCR & DITA Bookmap ---
_IDE_XML_RE = re.compile(
    r"^\s*<(module|component|project|projectDescription|buildSpec|buildCommand|natures|orderEntry|sourceFolder|content|bookmap|chapter|part|appendix|frontmatter|backmatter|topicref|div|span)\b([^>]*)"
)
_PREFS_KV_RE = re.compile(r"^([A-Za-z0-9_./-]+)\s*=\s*(.*)$")


def extract_intellij_eclipse_xcode_hocr_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".prefs":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            mp = _PREFS_KV_RE.match(st)
            if mp and len(anchors) < 120:
                anchors.append((idx, "const", f"prefs:{_clean_ident(mp.group(1))}", st))
    elif ext in (".xcsettings", ".xccolortheme", ".dvtcolortheme", ".idekeybindings", ".webloc"):
        for idx, raw in enumerate(lines, 1):
            mk = _PLIST_KEY_RE.match(raw)
            if mk:
                anchors.append((idx, "const", f"xcode:{_clean_ident(mk.group(1))}", raw.strip()))
    else:
        for idx, raw in enumerate(lines, 1):
            mx = _IDE_XML_RE.match(raw)
            if not mx:
                continue
            tag, attrs = mx.group(1), mx.group(2) or ""
            if tag in ("div", "span") and ext != ".hocr":
                continue
            if tag == "span" and "ocr_line" not in attrs and "ocr_carea" not in attrs:
                continue
            nm = re.search(r'\b(?:name|id|href|class|type)\s*=\s*"([^"]+)"', attrs)
            lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
            anchors.append((idx, "type" if tag in ("module", "component", "projectDescription", "bookmap", "chapter") else "block", f"ide:{lbl}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "ide_xml"), band)


# --- #810: EDA / FPGA / MCU Embedded Projects & PCB Lihata ---
_EDA_XML_RE = re.compile(
    r"^\s*<(project|files|file|properties|bindings|cprj|info|packages|compilers|target|components|workspace|ProjectOptx|Target|Group|File)\b([^>]*)"
)
_LHT_NODE_RE = re.compile(r"^\s*(ha|li|sy|te|ta):([A-Za-z0-9_.-]+)\s*\{")
_QSCH_REC_RE = re.compile(r"^([«»]|wire|symbol|text|net|flag|component|pin)\b(.*)$")
_TITXT_ADDR_RE = re.compile(r"^@([0-9A-Fa-f]+)\s*$")
_CSOL_YAML_RE = re.compile(r"^(solution|build-types|target-types|projects|packs|groups|files|components)\s*:")


def extract_eda_xilinx_cmsis_lihata_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".lht":
        for idx, raw in enumerate(lines, 1):
            ml = _LHT_NODE_RE.match(raw)
            if ml:
                indent = len(raw) - len(raw.lstrip(" \t"))
                if indent <= 3 or ml.group(2) in ("data", "objects", "layers", "styles", "netlists", "font", "attributes", "subcircuit"):
                    anchors.append((idx, "type" if ml.group(1) == "ha" else "block", f"lht:{ml.group(1)}_{_clean_ident(ml.group(2))}", raw.strip()))
    elif ext == ".titxt":
        for idx, raw in enumerate(lines, 1):
            ma = _TITXT_ADDR_RE.match(raw.strip())
            if ma:
                anchors.append((idx, "block", f"titxt:addr_{ma.group(1)}", raw.strip()))
    elif ext == ".csolution":
        for idx, raw in enumerate(lines, 1):
            mc = _CSOL_YAML_RE.match(raw)
            if mc:
                anchors.append((idx, "module", f"cmsis:{mc.group(1)}", raw.strip()))
    elif ext == ".kicad_prl":
        for idx, raw in enumerate(lines, 1):
            mj = _JSON_KEY_RE.match(raw)
            if mj:
                anchors.append((idx, "block", f"kicad:{_clean_ident(mj.group(1))}", raw.strip()))
    elif ext == ".qsch":
        for idx, raw in enumerate(lines, 1):
            mq = _QSCH_REC_RE.match(raw.strip())
            if mq and len(anchors) < 120:
                anchors.append((idx, "block", f"qsch:{_clean_ident(mq.group(1))}_L{idx}", raw.strip()))
    else:
        for idx, raw in enumerate(lines, 1):
            mx = _EDA_XML_RE.match(raw)
            if mx:
                tag, attrs = mx.group(1), mx.group(2) or ""
                nm = re.search(r'\b(?:xil_pn:name|name|Cclass|Cgroup|Dname)\s*=\s*"([^"]+)"', attrs)
                lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
                anchors.append((idx, "type" if tag in ("project", "cprj", "workspace", "Target", "Group") else "block", f"eda:{lbl}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "eda_mcu"), band)


# --- #811: Audio DAW / Max Gen~ DSP / Carla / Hydrogen / Audacity ---
_DAW_XML_RE = re.compile(
    r"^\s*<(CARLA-PROJECT|EngineSettings|Plugin|ExternalPatchbay|project|wavetrack|waveclip|sequence|song|instrumentList|instrument|patternList|pattern|drumkit_info|ZynAddSubFX-data|MASTER|PART|INSTRUMENT)\b([^>]*)"
)
_MAX_BOX_RE = re.compile(r'^\s*"(patcher|boxes|lines|box|id|maxclass|text|name)"\s*:\s*(.*)$')


def extract_daw_gendsp_carla_hydrogen_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".gendsp", ".maxhelp"):
        for idx, raw in enumerate(lines, 1):
            mm = _MAX_BOX_RE.match(raw)
            if not mm:
                continue
            k, val = mm.group(1), mm.group(2).strip().rstrip(",").strip('"')
            if k in ("patcher", "boxes", "lines"):
                anchors.append((idx, "module", f"max:{k}", raw.strip()))
            elif k == "id" and val:
                lbl = _clean_ident(val)
                for look in range(idx, min(len(lines), idx + 6)):
                    mt = re.search(r'"(?:text|maxclass)"\s*:\s*"([^"]+)"', lines[look])
                    if mt:
                        lbl = f"{_clean_ident(val)}_{_clean_ident(mt.group(1).split()[0])}"
                        break
                anchors.append((idx, "block", f"max:{lbl}", raw.strip()))
    else:
        for idx, raw in enumerate(lines, 1):
            mx = _DAW_XML_RE.match(raw)
            if mx:
                tag, attrs = mx.group(1), mx.group(2) or ""
                nm = re.search(r'\b(?:name|id|projname)\s*=\s*"([^"]+)"', attrs)
                lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
                anchors.append((idx, "type" if tag in ("CARLA-PROJECT", "Plugin", "project", "wavetrack", "song", "pattern", "MASTER") else "block", f"daw:{lbl}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "daw_dsp"), band)
