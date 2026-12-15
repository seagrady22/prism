"""Prism Tier-164 polyglot skeleton extractors (802-806 -> 806 UNIVERSAL LANGUAGES!!):
- #802: Defold Engine Protobuf-Text & Scripts (.collection/.atlas/.gui/.gui_script/.render_script/.script_api/.fp/.vp/.tilemap/.tilesource/.display_profiles/.gamepads/.input_binding/.render/.sprite/.particlefx/.collisionobject/.factory/.collectionfactory/.collectionproxy)
- #803: Formal Verification, Type Theory & Hardware Model Checking (.ard/.lem/.essence/.eprime/.btor/.btor2/.ttgir/.ced/.drn/.jprf)
- #804: Unity UXML / UI Toolkit / Timeline & Shader Includes (.uxml/.tss/.shadersubgraph/.playable/.spriteatlas/.shadervariants/.lighting/.rendertexture/.physicmaterial/.physicsmaterial2d/.mixer/.overridecontroller/.guiskin/.fontsettings/.terrainlayer/.signal/.timeline/.vfx/.gdshaderinc/.glslinc)
- #805: idTech4/Quake Assets, RF Touchstone S6P/S8P & EDA/FEM (.rmf/.prt/.pda/.af/.xr/.s6p/.s8p/.sgdc/.ldac/.elmer)
- #806: Cloud-Native, Procfile, CoreDNS, Snyk & System Config/Ignore (.procfile/.snyk/.coredns/.dnsmasq/.ntpd/.ptp4l/.gpsd/.limits/.nsswitch/.dracut/.refind/.multipath/.sepa/.bazelignore/.stylelintignore/.cfignore/.gcloudignore/.vercelignore/.slugignore/.ebignore)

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
    "extract_defold_engine_proto_script_skeleton",
    "extract_formal_arend_lem_btor_essence_skeleton",
    "extract_unity_uxml_timeline_shaderinc_skeleton",
    "extract_idtech_rf_sgdc_elmer_skeleton",
    "extract_cloud_procfile_coredns_snyk_sys_skeleton",
]

TIER164_SUFFIXES = (
    ".collection", ".atlas", ".gui", ".gui_script", ".render_script", ".script_api",
    ".fp", ".vp", ".tilemap", ".tilesource", ".display_profiles", ".gamepads",
    ".input_binding", ".render", ".sprite", ".particlefx", ".collisionobject",
    ".factory", ".collectionfactory", ".collectionproxy",
    ".ard", ".lem", ".essence", ".eprime", ".btor", ".btor2", ".ttgir", ".ced", ".drn", ".jprf",
    ".uxml", ".tss", ".shadersubgraph", ".playable", ".spriteatlas", ".shadervariants",
    ".lighting", ".rendertexture", ".physicmaterial", ".physicsmaterial2d", ".mixer",
    ".overridecontroller", ".guiskin", ".fontsettings", ".terrainlayer", ".signal",
    ".timeline", ".vfx", ".gdshaderinc", ".glslinc",
    ".rmf", ".prt", ".pda", ".af", ".xr", ".s6p", ".s8p", ".sgdc", ".ldac", ".elmer",
    ".procfile", ".snyk", ".coredns", ".dnsmasq", ".ntpd", ".ptp4l", ".gpsd", ".limits",
    ".nsswitch", ".dracut", ".refind", ".multipath", ".sepa", ".bazelignore",
    ".stylelintignore", ".cfignore", ".gcloudignore", ".vercelignore", ".slugignore", ".ebignore",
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


# --- #802: Defold Engine Protobuf-Text & Scripts ---
_DEFOLD_PROTO_BLK_RE = re.compile(
    r"^(embedded_instances|instances|collection_instances|embedded_components|components|nodes|layers|animations|images|emitters|modifiers|shapes|key_trigger|mouse_trigger|gamepad_trigger|text_trigger|touch_trigger|render_targets|samplers|vertex_constants|fragment_constants|profiles|qualifiers|textures|materials|fonts|skins)\s*\{"
)
_DEFOLD_PROTO_NAME_RE = re.compile(r'^(?:name|id|script|material|tile_set|image|font|mesh|skeleton|animations)\s*:\s*"([^"]+)"')
_DEFOLD_LUA_FN_RE = re.compile(r"^(?:local\s+)?function\s+([A-Za-z0-9_.:]+)\s*\(")
_DEFOLD_GLSL_FN_RE = re.compile(r"^(?:void|float|vec[234]|mat[234]|int|uint|bool|highp|mediump|lowp)\s+(?:(?:void|float|vec[234]|mat[234]|int|uint|bool)\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_DEFOLD_GLSL_VAR_RE = re.compile(r"^(?:uniform|attribute|varying|in|out|layout\s*\([^)]*\)\s*(?:in|out|uniform))\s+.*?\b([A-Za-z_][A-Za-z0-9_]*)\s*(?:\[[^\]]*\])?\s*;")
_DEFOLD_API_YAML_RE = re.compile(r"^(-\s+name|name|types|elements|functions|members)\s*:\s*(.*)$")


def extract_defold_engine_proto_script_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".gui_script", ".render_script"):
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("--"):
                continue
            m = _DEFOLD_LUA_FN_RE.match(raw)
            if m:
                anchors.append((idx, "func", f"defold:{_clean_ident(m.group(1))}", st))
            elif raw.startswith("local ") and "=" in raw and not raw.startswith("local function"):
                lhs = raw[6:].split("=", 1)[0].strip()
                if lhs and re.match(r"^[A-Z0-9_]+$", lhs):
                    anchors.append((idx, "const", f"defold:{_clean_ident(lhs)}", st))
    elif ext in (".fp", ".vp"):
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("//"):
                continue
            m = _DEFOLD_GLSL_FN_RE.match(raw)
            if m:
                anchors.append((idx, "func", f"shader:{_clean_ident(m.group(1))}", st))
                continue
            m = _DEFOLD_GLSL_VAR_RE.match(raw)
            if m:
                anchors.append((idx, "const", f"shader:{_clean_ident(m.group(1))}", st))
    elif ext == ".script_api":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            m = _DEFOLD_API_YAML_RE.match(raw)
            if m:
                val = _clean_ident(m.group(2) or m.group(1))
                anchors.append((idx, "type" if "name" in m.group(1) else "block", f"defold_api:{val}", st))
    else:
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            m = _DEFOLD_PROTO_BLK_RE.match(raw)
            if m:
                blk = m.group(1)
                lbl = blk
                for look in range(idx, min(len(lines), idx + 6)):
                    lm = re.match(r'^\s*(?:id|name|image|action)\s*:\s*"([^"]+)"', lines[look])
                    if lm:
                        lbl = f"{blk}_{_clean_ident(lm.group(1))}"
                        break
                anchors.append((idx, "block", f"defold:{lbl}", st))
                continue
            m = _DEFOLD_PROTO_NAME_RE.match(raw)
            if m:
                anchors.append((idx, "const", f"defold:{_clean_ident(m.group(1))}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "defold"), band)


# --- #803: Formal Proof & Hardware Model-Checking DSLs ---
_AREND_RE = re.compile(r"^\\(func|sfunc|lemma|data|class|record|instance|module|open|import|meta|truncated|use)\s+([^\s{:(]+)")
_LEM_RE = re.compile(r"^(val|let|type|class|instance|indreln|lemma|theorem|assert|module|open|declare)\s+(?:rec\s+|inline\s+)?([A-Za-z0-9_'\[\]()]+)")
_ESSENCE_RE = re.compile(r"^(language|letting|given|where|find|such that|minimising|maximising|branching on|heuristic)\b(.*)$", re.I)
_BTOR_RE = re.compile(r"^(\d+)\s+(sort|state|input|next|init|bad|constraint|output|fair|justice)\b(.*)$")
_TTGIR_RE = re.compile(r"^(?:(#\w+)\s*=|(module)\b|(tt\.func)\s+(?:public\s+|private\s+)?(@[A-Za-z0-9_.$]+))")
_CED_RE = re.compile(r"^(module|import|data)\s+([A-Za-z0-9_./-]+)")
_DRN_RE = re.compile(r"^(@type|@parameters|@nr_states|@nr_choices|@model|state)\b(.*)$")


def extract_formal_arend_lem_btor_essence_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    btor_count = 0
    for idx, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith("--") or st.startswith(";") or st.startswith("$"):
            continue
        if ext == ".ard":
            m = _AREND_RE.match(st)
            if m:
                kw, nm = m.group(1), _clean_ident(m.group(2))
                kind = "type" if kw in ("data", "class", "record", "module") else ("imports" if kw in ("open", "import") else "func")
                anchors.append((idx, kind, f"arend:{kw}_{nm}", st))
        elif ext == ".lem":
            m = _LEM_RE.match(raw)
            if m:
                kw, nm = m.group(1), _clean_ident(m.group(2))
                kind = "type" if kw in ("type", "class", "module") else ("imports" if kw == "open" else "func")
                anchors.append((idx, kind, f"lem:{kw}_{nm}", st))
        elif ext in (".essence", ".eprime"):
            m = _ESSENCE_RE.match(raw)
            if m:
                kw = m.group(1).lower().replace(" ", "_")
                rest = _clean_ident(m.group(2).split()[0] if m.group(2).strip() else kw)
                anchors.append((idx, "type" if kw in ("letting", "given", "find") else "block", f"essence:{kw}_{rest}", st))
        elif ext in (".btor", ".btor2"):
            m = _BTOR_RE.match(st)
            if m:
                nid, op = m.group(1), m.group(2)
                btor_count += 1
                if op in ("sort", "state", "input", "bad", "constraint", "output", "fair", "justice") or btor_count % 25 == 1:
                    anchors.append((idx, "type" if op == "sort" else "block", f"btor:{op}_{nid}", st))
        elif ext == ".ttgir":
            m = _TTGIR_RE.match(st)
            if m:
                if m.group(1):
                    anchors.append((idx, "type", f"ttgir:{_clean_ident(m.group(1))}", st))
                elif m.group(2):
                    anchors.append((idx, "module", "ttgir:module", st))
                else:
                    anchors.append((idx, "func", f"ttgir:{_clean_ident(m.group(4))}", st))
        elif ext == ".ced":
            m = _CED_RE.match(raw)
            if m:
                anchors.append((idx, "type" if m.group(1) != "import" else "imports", f"ced:{m.group(1)}_{_clean_ident(m.group(2))}", st))
            elif re.match(r"^[A-Za-z_][A-Za-z0-9_'-]*\s*(?:=|:|◂)\s*", raw):
                nm = _clean_ident(raw.split()[0])
                anchors.append((idx, "func", f"ced:{nm}", st))
        elif ext == ".drn":
            m = _DRN_RE.match(st)
            if m:
                kw = _clean_ident(m.group(1))
                rest = _clean_ident(m.group(2).split()[0] if m.group(2).strip() else str(idx))
                anchors.append((idx, "block", f"drn:{kw}_{rest}", st))
        else:
            if st.startswith("(") and len(st) > 2:
                tok = _clean_ident(st[1:].split()[0])
                if tok:
                    anchors.append((idx, "block", f"pvs:{tok}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "formal_hw"), band)


# --- #804: Unity UXML / UI Toolkit / Timeline & Shader Includes ---
_UXML_TAG_RE = re.compile(r"^\s*<([A-Za-z0-9_.:-]+)(?:\s+[^>]*?\bname=\"([^\"]+)\"|\s+[^>]*?\bsrc=\"([^\"]+)\")?")
_TSS_RULE_RE = re.compile(r"^(@import\b.+|(?:\.|#|:|[A-Za-z])[A-Za-z0-9_.:#>\s,-]*\{)")
_UNITY_DOC_RE = re.compile(r"^---\s+!u!(\d+)\s+&(-?\d+)")
_SHADER_INC_FN_RE = re.compile(r"^(?:void|float|vec[234]|ivec[234]|uvec[234]|bvec[234]|mat[234]|int|uint|bool|struct)\s+([A-Za-z_][A-Za-z0-9_]*)\s*[({]")
_SHADER_INC_DEF_RE = re.compile(r"^#(define|include|pragma)\s+([A-Za-z0-9_./\"<>-]+)")


def extract_unity_uxml_timeline_shaderinc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".uxml":
        for idx, raw in enumerate(lines, 1):
            m = _UXML_TAG_RE.match(raw)
            if not m:
                continue
            tag = m.group(1)
            ident = m.group(2) or m.group(3) or ""
            indent = len(raw) - len(raw.lstrip(" \t"))
            if indent <= 4 or ident or tag.endswith(("UXML", "Template", "Style")):
                lbl = f"{_clean_ident(tag)}_{_clean_ident(ident)}" if ident else _clean_ident(tag)
                anchors.append((idx, "imports" if tag.endswith("Style") or tag.endswith("Template") else "block", f"uxml:{lbl}", raw.strip()))
    elif ext == ".tss":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("/*"):
                continue
            m = _TSS_RULE_RE.match(raw)
            if m:
                hdr = m.group(1)
                kind = "imports" if hdr.startswith("@import") else "block"
                anchors.append((idx, kind, f"tss:{_clean_ident(hdr.rstrip('{'))}", st))
    elif ext in (".gdshaderinc", ".glslinc"):
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("//"):
                continue
            m = _SHADER_INC_FN_RE.match(raw)
            if m:
                kind = "type" if raw.startswith("struct") else "func"
                anchors.append((idx, kind, f"shaderinc:{_clean_ident(m.group(1))}", st))
                continue
            m = _SHADER_INC_DEF_RE.match(raw)
            if m:
                anchors.append((idx, "imports" if m.group(1) == "include" else "const", f"shaderinc:{m.group(1)}_{_clean_ident(m.group(2))}", st))
    else:
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            m = _UNITY_DOC_RE.match(st)
            if m:
                cls_id, obj_id = m.group(1), m.group(2)
                lbl = f"u{cls_id}_{obj_id}"
                for look in range(idx, min(len(lines), idx + 8)):
                    nm = re.match(r"^\s*m_Name:\s*(.+)$", lines[look])
                    if nm and nm.group(1).strip():
                        lbl = f"u{cls_id}_{_clean_ident(nm.group(1))}"
                        break
                anchors.append((idx, "type", f"unity:{lbl}", st))
            elif ext == ".shadersubgraph" and re.match(r'^\s*"m_Type"\s*:\s*"([^"]+)"', raw):
                tm = re.search(r'"m_Type"\s*:\s*"([^"]+)"', raw)
                if tm:
                    short = tm.group(1).split(".")[-1]
                    anchors.append((idx, "block", f"subgraph:{_clean_ident(short)}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "unity_ui"), band)


# --- #805: idTech4/Quake Assets, RF Touchstone S6P/S8P & EDA/FEM ---
_IDTECH_BLK_RE = re.compile(r"^(articulatedFigure|pda|email|video|audio|particle|body|universal|hinge|ballAndSocketJoint|spring|fixed|model|settings|stage)\s+([^\s{]+)?")
_SGDC_RE = re.compile(r"^(current_design|clock|reset|set_case_analysis|abstract_port|input|output|quasi_static|cdc_false_path|fifo|gray_signals|sync_cell|qualifier|voltage_domain|power_domain)\s+([^\s;#-]+)?")
_ELMER_SEC_RE = re.compile(r"^(Header|Simulation|Constants|Body(?:\s+Force)?|Equation|Solver|Material|Initial Condition|Boundary Condition|Component)\b(.*)$", re.I)
_TOUCHSTONE_OPT_RE = re.compile(r"^#\s*(.+)$")


def extract_idtech_rf_sgdc_elmer_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".s6p", ".s8p"):
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st:
                continue
            m = _TOUCHSTONE_OPT_RE.match(st)
            if m:
                anchors.append((idx, "type", f"touchstone:option_{_clean_ident(m.group(1))}", st))
            elif st.startswith("[") and "]" in st:
                anchors.append((idx, "block", f"touchstone:{_clean_ident(st)}", st))
            elif idx == 1 and st.startswith("!"):
                anchors.append((idx, "doc", "touchstone:header", st))
    elif ext == ".sgdc":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#") or st.startswith("//"):
                continue
            m = _SGDC_RE.match(st)
            if m:
                kw = m.group(1)
                arg = _clean_ident(m.group(2) or str(idx))
                anchors.append((idx, "type" if kw == "current_design" else "block", f"sgdc:{kw}_{arg}", st))
    elif ext == ".elmer":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("!"):
                continue
            m = _ELMER_SEC_RE.match(st)
            if m:
                sec = _clean_ident(m.group(1))
                arg = _clean_ident(m.group(2)) if m.group(2).strip() else str(idx)
                anchors.append((idx, "block", f"elmer:{sec}_{arg}", st))
    else:
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("//") or st.startswith("#"):
                continue
            m = _IDTECH_BLK_RE.match(st)
            if m:
                kw = m.group(1)
                raw_nm = (m.group(2) or "").strip('"')
                nm = _clean_ident(raw_nm) if raw_nm else str(idx)
                anchors.append((idx, "type" if kw in ("articulatedFigure", "pda", "particle", "model") else "block", f"idtech:{kw}_{nm}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "idtech_rf"), band)


# --- #806: Cloud-Native, Procfile, CoreDNS, Snyk & System Config/Ignore ---
_PROCFILE_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s*:\s*(.+)$")
_COREDNS_BLK_RE = re.compile(r"^([A-Za-z0-9_.:/\s,-]+)\s*\{\s*$")
_INI_SEC_RE = re.compile(r"^\[([^\]]+)\]\s*$")
_REFIND_ENTRY_RE = re.compile(r'^(menuentry|submenu|include|timeout|default_selection|resolution|scanfor)\s+("([^"]+)"|[^\s{]+)')
_MULTIPATH_BLK_RE = re.compile(r"^(defaults|blacklist|blacklist_exceptions|devices|multipaths|overrides)\s*\{")
_SNYK_TOP_RE = re.compile(r"^(version|ignore|patch|exclude|language-settings)\s*:")
_SNYK_ID_RE = re.compile(r"^\s{2}((?:SNYK|npm|pip|maven|golang|rubygems|composer|nuget|cargo|CVE)[A-Za-z0-9_.:-]+)\s*:")
_XML_SEPA_RE = re.compile(r"^\s*<(Document|CstmrCdtTrfInitn|CstmrDrctDbtInitn|GrpHdr|PmtInf|CdtTrfTxInf|DrctDbtTxInf)\b")


def extract_cloud_procfile_coredns_snyk_sys_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".procfile":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            m = _PROCFILE_RE.match(raw)
            if m:
                anchors.append((idx, "func", f"procfile:{_clean_ident(m.group(1))}", st))
    elif ext == ".snyk":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            m = _SNYK_TOP_RE.match(raw)
            if m:
                anchors.append((idx, "block", f"snyk:{m.group(1)}", st))
                continue
            m = _SNYK_ID_RE.match(raw)
            if m:
                anchors.append((idx, "const", f"snyk:{_clean_ident(m.group(1))}", st))
    elif ext == ".sepa":
        for idx, raw in enumerate(lines, 1):
            m = _XML_SEPA_RE.match(raw)
            if m:
                anchors.append((idx, "block", f"sepa:{m.group(1)}", raw.strip()))
    elif ext in (".coredns", ".multipath"):
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            m = _MULTIPATH_BLK_RE.match(raw) or _COREDNS_BLK_RE.match(raw)
            if m:
                anchors.append((idx, "block", f"netcfg:{_clean_ident(m.group(1))}", st))
    elif ext == ".refind":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            m = _REFIND_ENTRY_RE.match(st)
            if m:
                nm = _clean_ident(m.group(3) or m.group(2))
                anchors.append((idx, "block", f"refind:{m.group(1)}_{nm}", st))
    elif ext == ".ptp4l":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            m = _INI_SEC_RE.match(st)
            if m:
                anchors.append((idx, "block", f"ptp4l:{_clean_ident(m.group(1))}", st))
    elif ext.endswith("ignore"):
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st:
                continue
            if st.startswith("#") and len(st) > 2:
                anchors.append((idx, "doc", f"ignore:{_clean_ident(st.lstrip('# '))}", st))
            elif idx == 1 or (idx > 1 and not lines[idx - 2].strip()):
                anchors.append((idx, "const", f"ignore:{_clean_ident(st)}", st))
    else:
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            m = _INI_SEC_RE.match(st)
            if m:
                anchors.append((idx, "block", f"syscfg:{_clean_ident(m.group(1))}", st))
            elif ext == ".nsswitch" and ":" in raw:
                db = _clean_ident(raw.split(":", 1)[0])
                anchors.append((idx, "const", f"nsswitch:{db}", st))
            elif re.match(r"^(server|pool|driftfile|restrict|address|interface|dhcp-range|dhcp-host|domain|add_dracutmodules|omit_dracutmodules|install_items)\b", st):
                kw = _clean_ident(st.split()[0])
                anchors.append((idx, "const", f"syscfg:{kw}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "cloud_sys"), band)
