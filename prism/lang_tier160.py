"""Prism Milestone Tier-160 polyglot skeleton extractors (782-786):
- #782: Quant & Algorithmic Trading DSLs: Pine Script, MQL4/5, AFL, EasyLanguage, ThinkScript (.pine/.mq4/.mq5/.mqh/.mql/.afl/.easylanguage/.ela/.els/.thinkscript)
- #783: Keyboard Layouts, Keyman, KMonad/Kanata, XKB & Terminfo (.kmn/.kps/.kvks/.keylayout/.klc/.kbd/.xkb/.xmodmap/.xcompose/.kmap/.terminfo/.termcap/.ti/.dircolors/.itermcolors)
- #784: Linux Wayland/X11 Window Managers & Desktop Configs (.conky/.conkyrc/.fvwm/.fvwm2rc/.jwm/.jwmrc/.hyprland/.sway/.niri/.sxhkd/.polybar/.rofi/.wofi/.waybar/.dunst/.kitty/.alacritty/.wezterm)
- #785: Dynamics X++/C/AL, Plain-Text Accounting & Embedded Linker/GAL Scripts (.xpp/.xpo/.axpp/.cal/.timedot/.timeclock/.prices/.price/.gld/.lcf/.dld/.gal/.pal)
- #786: BrainVision EEG, Bioinformatics, SIL Graphite GDL & AstrOmatic Specs (.vhdr/.vmrk/.agp/.psl/.lav/.domtbl/.afg/.srx/.gdl/.sex/.swarp/.scamp/.psfex)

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
    "extract_quant_pine_mql_afl_skeleton",
    "extract_keyboard_xkb_terminfo_skeleton",
    "extract_wayland_wm_conky_desktop_skeleton",
    "extract_xpp_pta_linker_script_skeleton",
    "extract_bio_neuro_astro_spec_skeleton",
]

TIER160_SUFFIXES = (
    ".pine", ".mq4", ".mq5", ".mqh", ".mql", ".afl", ".easylanguage", ".ela", ".els", ".thinkscript",
    ".kmn", ".kps", ".kvks", ".keylayout", ".klc", ".kbd", ".xkb", ".xmodmap", ".xcompose", ".kmap", ".terminfo", ".termcap", ".ti", ".dircolors", ".itermcolors",
    ".conky", ".conkyrc", ".fvwm", ".fvwm2rc", ".jwm", ".jwmrc", ".hyprland", ".sway", ".niri", ".sxhkd", ".polybar", ".rofi", ".wofi", ".waybar", ".dunst", ".kitty", ".alacritty", ".wezterm",
    ".xpp", ".xpo", ".axpp", ".cal", ".timedot", ".timeclock", ".prices", ".price", ".gld", ".lcf", ".dld", ".gal", ".pal",
    ".vhdr", ".vmrk", ".agp", ".psl", ".lav", ".domtbl", ".afg", ".srx", ".gdl", ".sex", ".swarp", ".scamp", ".psfex",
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
# #782: Quant & Algorithmic Trading DSLs (Pine, MQL4/5, AFL, EasyLanguage)
# ---------------------------------------------------------------------------
_PINE_HDR_RE = re.compile(r"^\s*(?:export\s+)?(indicator|strategy|library|study|type|enum|method)\s*(?:\(|([A-Za-z_]\w*))")
_PINE_FN_RE = re.compile(r"^(?:export\s+)?([A-Za-z_]\w*)\s*\([^)]*\)\s*=>")
_MQL_DECL_RE = re.compile(
    r"^\s*(?:(?:template\s*<[^>]*>\s*)?(?:class|struct|enum|interface)\s+([A-Za-z_]\w*)|"
    r"(?:void|int|uint|long|ulong|double|float|bool|string|datetime|color|ENUM_\w+|[A-Z]\w*)\s+(?:[A-Za-z_]\w*::)?([A-Za-z_~]\w*)\s*\([^;]*\)\s*(?:const)?\s*\{?)"
)
_AFL_FN_RE = re.compile(r"^\s*(function|procedure|def|script|plot|input)\s+([A-Za-z_]\w*)", re.I)


def extract_quant_pine_mql_afl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".pine":
        for idx, line in enumerate(lines, 1):
            st = line.strip()
            if not st or st.startswith("//"):
                continue
            mh = _PINE_HDR_RE.match(line)
            if mh:
                kw = mh.group(1)
                nm = _clean_ident(mh.group(2) or f"L{idx}")
                anchors.append((idx, "class" if kw in ("type", "enum") else "module", f"pine:{kw}_{nm}", st))
                continue
            mf = _PINE_FN_RE.match(line)
            if mf:
                anchors.append((idx, "func", f"pine:fn_{_clean_ident(mf.group(1))}", st))
        return _apply_band(_build_from_anchors(lines, path, anchors, "pine"), band)
    if ext in (".mq4", ".mq5", ".mqh", ".mql"):
        for idx, line in enumerate(lines, 1):
            st = line.strip()
            if not st or st.startswith(("//", "/*", "*", "#")):
                continue
            m = _MQL_DECL_RE.match(line)
            if m:
                if m.group(1):
                    anchors.append((idx, "class", f"mql:type_{_clean_ident(m.group(1))}", st))
                elif m.group(2) and m.group(2) not in ("if", "for", "while", "switch", "return"):
                    anchors.append((idx, "func", f"mql:fn_{_clean_ident(m.group(2))}", st))
        return _apply_band(_build_from_anchors(lines, path, anchors, "mql"), band)
    for idx, line in enumerate(lines, 1):
        m = _AFL_FN_RE.match(line)
        if m:
            kw = m.group(1).lower()
            anchors.append((idx, "func" if kw in ("function", "procedure", "script") else "const", f"{ext[1:]}:{kw}_{_clean_ident(m.group(2))}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, ext[1:]), band)


# ---------------------------------------------------------------------------
# #783: Keyboard Layouts, Keyman, KMonad/Kanata, XKB & Terminfo
# ---------------------------------------------------------------------------
_KMN_RE = re.compile(r"^\s*(store|group|begin|match|nomatch)\s*\(([^)]*)\)", re.I)
_KBD_SEXP_RE = re.compile(r"^\s*\((defcfg|defsrc|deflayer|defalias|defvar|deftemplate|defchordsv2|defvirtualkeys|defoverrides|defhands)\b(?:\s+([^\s()]+))?")
_XKB_RE = re.compile(r"^\s*(?:default\s+|partial\s+|hidden\s+|alphanumeric_keys\s+|modifier_keys\s+|keypad_keys\s+|function_keys\s+)*(xkb_keymap|xkb_keycodes|xkb_types|xkb_compat|xkb_symbols|xkb_geometry|key\.type|type)\s+\"([^\"]+)\"")
_KEYLAY_XML_RE = re.compile(r"^\s*<(keyboard|layouts|modifierMap|keyMapSet|keyMap|actions|terminators|Package|Info|Files|Keyboards|visualkeyboard|encoding)\b([^>]*)")
_KLC_SEC_RE = re.compile(r"^(KBD|COPYRIGHT|COMPANY|LOCALENAME|LOCALEID|VERSION|SHIFTSTATE|LAYOUT|DEADKEY|LIGATURE|KEYNAME|DESCRIPTIONS|LANGUAGENAMES|ENDKBD)\b(?:\s+(.*))?")
_TI_ENTRY_RE = re.compile(r"^([A-Za-z0-9_.+-]+(?:\|[A-Za-z0-9_.+-]+)*),")


def extract_keyboard_xkb_terminfo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".kmn":
        for idx, line in enumerate(lines, 1):
            m = _KMN_RE.match(line)
            if m:
                anchors.append((idx, "func" if m.group(1).lower() == "group" else "const", f"kmn:{m.group(1).lower()}_{_clean_ident(m.group(2) or f'L{idx}')}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "kmn"), band)
    if ext == ".kbd":
        for idx, line in enumerate(lines, 1):
            m = _KBD_SEXP_RE.match(line)
            if m:
                anchors.append((idx, "module", f"kbd:{m.group(1)}_{_clean_ident(m.group(2) or f'L{idx}')}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "kbd"), band)
    if ext == ".xkb":
        for idx, line in enumerate(lines, 1):
            m = _XKB_RE.match(line)
            if m:
                anchors.append((idx, "module", f"xkb:{m.group(1)}_{_clean_ident(m.group(2))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "xkb"), band)
    if ext in (".keylayout", ".kps", ".kvks", ".itermcolors"):
        for idx, line in enumerate(lines, 1):
            m = _KEYLAY_XML_RE.match(line)
            if m:
                attrs = m.group(2) or ""
                nm = re.search(r'\b(?:id|index|name)\s*=\s*"([^"]+)"', attrs)
                anchors.append((idx, "module", f"kbxml:{m.group(1)}_{_clean_ident(nm.group(1) if nm else f'L{idx}')}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "kbxml"), band)
    if ext == ".klc":
        for idx, line in enumerate(lines, 1):
            m = _KLC_SEC_RE.match(line)
            if m and m.group(1) != "ENDKBD":
                anchors.append((idx, "module", f"klc:{m.group(1)}_{_clean_ident((m.group(2) or f'L{idx}')[:24])}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "klc"), band)
    if ext in (".terminfo", ".termcap", ".ti"):
        for idx, line in enumerate(lines, 1):
            m = _TI_ENTRY_RE.match(line)
            if m:
                anchors.append((idx, "module", f"ti:{_clean_ident(m.group(1).split('|')[0])}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "terminfo"), band)
    return _apply_band(_build_from_anchors(lines, path, anchors, f"kbd_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #784: Linux Wayland/X11 Window Managers & Desktop Configs
# ---------------------------------------------------------------------------
_CONKY_RE = re.compile(r"^\s*(conky\.config|conky\.text|TEXT)\b")
_FVWM_RE = re.compile(r"^\s*(DestroyFunc|AddToFunc|AddToMenu|DestroyMenu|Style|SetEnv|ModuleConfig)\s+(\S+)", re.I)
_JWM_XML_RE = re.compile(r"^\s*<(JWM|RootMenu|Tray|Group|Key|WindowStyle|TrayStyle|MenuStyle|Desktops|StartupCommand)\b([^>]*)")
_WM_SEC_RE = re.compile(r"^\s*\[([^\]]+)\]|^([a-zA-Z_][\w-]*)\s*\{|^([a-zA-Z0-9_+{}-]+)\s*$")


def extract_wayland_wm_conky_desktop_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".conky", ".conkyrc"):
        for idx, line in enumerate(lines, 1):
            m = _CONKY_RE.match(line)
            if m:
                anchors.append((idx, "module", f"conky:{_clean_ident(m.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "conky"), band)
    if ext in (".fvwm", ".fvwm2rc"):
        for idx, line in enumerate(lines, 1):
            m = _FVWM_RE.match(line)
            if m and m.group(1).lower() in ("addtofunc", "addtomenu", "style", "setenv"):
                if not anchors or idx - anchors[-1][0] >= 6 or m.group(1).lower() in ("addtofunc", "addtomenu"):
                    anchors.append((idx, "func", f"fvwm:{m.group(1).lower()}_{_clean_ident(m.group(2))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "fvwm"), band)
    if ext in (".jwm", ".jwmrc"):
        for idx, line in enumerate(lines, 1):
            m = _JWM_XML_RE.match(line)
            if m:
                anchors.append((idx, "module", f"jwm:{m.group(1)}_L{idx}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "jwm"), band)
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith(("#", ";", "//", "--")):
            continue
        if st.startswith("[") and st.endswith("]"):
            anchors.append((idx, "module", f"wm:{_clean_ident(st[1:-1])}", st))
        elif re.match(r"^[a-zA-Z_][\w.:-]*\s*\{", line):
            anchors.append((idx, "module", f"wm:{_clean_ident(st.split('{')[0])}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, f"wm_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #785: Dynamics X++/C/AL, Plain-Text Accounting & Linker/GAL Scripts
# ---------------------------------------------------------------------------
_XPP_RE = re.compile(r"^\s*(?:(?:public|private|protected|internal|final|abstract|static|server|client|display|edit)\s+)*(class|interface|struct|void|int|str|boolean|real|container|Table|Query|Form|Report|PROCEDURE|OBJECT)\s+([A-Za-z_][\w\s]*?)(?:\(|extends|implements|\{|$)")
_LD_SEC_RE = re.compile(r"^\s*(MEMORY|SECTIONS|ENTRY|OUTPUT_FORMAT|OUTPUT_ARCH|PHDRS|VERSION|GROUP|SEARCH_DIR|FORCE_ACTIVE)\b|^\s*(\.[A-Za-z0-9_.-]+)\s*(?:\([^)]*\))?\s*:")
_GAL_SEC_RE = re.compile(r"^(GAL\w+|Name|PartNo|Date|Revision|Designer|Company|Assembly|Location|Device|PIN|DESCRIPTION)\b", re.I)
_PTA_RE = re.compile(r"^(\d{4}[-/]\d{2}[-/]\d{2}|P\s+\d{4}[-/]\d{2}[-/]\d{2}|i\s+\d{4}[-/]\d{2}[-/]\d{2})")


def extract_xpp_pta_linker_script_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".xpp", ".xpo", ".axpp", ".cal"):
        for idx, line in enumerate(lines, 1):
            m = _XPP_RE.match(line)
            if m:
                kw = m.group(1)
                nm = _clean_ident(m.group(2).split()[0] if m.group(2).strip() else f"L{idx}")
                anchors.append((idx, "class" if kw in ("class", "interface", "OBJECT", "Table") else "func", f"erp:{kw.lower()}_{nm}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "erp"), band)
    if ext in (".gld", ".lcf", ".dld"):
        for idx, line in enumerate(lines, 1):
            m = _LD_SEC_RE.match(line)
            if m:
                lbl = _clean_ident(m.group(1) or m.group(2))
                anchors.append((idx, "module", f"ld:{lbl}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "ld"), band)
    if ext in (".gal", ".pal"):
        for idx, line in enumerate(lines, 1):
            m = _GAL_SEC_RE.match(line.strip())
            if m:
                anchors.append((idx, "const", f"gal:{_clean_ident(m.group(1))}_L{idx}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "gal"), band)
    for idx, line in enumerate(lines, 1):
        m = _PTA_RE.match(line.strip())
        if m and (not anchors or idx - anchors[-1][0] >= 25):
            anchors.append((idx, "const", f"pta:{_clean_ident(m.group(1))}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "pta"), band)


# ---------------------------------------------------------------------------
# #786: BrainVision EEG, Bioinformatics, SIL Graphite GDL & AstrOmatic Specs
# ---------------------------------------------------------------------------
_INI_HDR_RE = re.compile(r"^\[([^\]]+)\]")
_GDL_BLK_RE = re.compile(r"^\s*(table|pass|endtable|endpass|feature|language|#define|#include)\b(?:\s*\(([^)]*)\)|\s+([A-Za-z_]\w*))?")
_AFG_MSG_RE = re.compile(r"^\{([A-Z]{3})$")
_SRX_XML_RE = re.compile(r"^\s*<(sparql|head|results|result)\b")
_ASTRO_KV_RE = re.compile(r"^([A-Z][A-Z0-9_]+)\s+\S+")


def extract_bio_neuro_astro_spec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".vhdr", ".vmrk"):
        for idx, line in enumerate(lines, 1):
            m = _INI_HDR_RE.match(line.strip())
            if m:
                anchors.append((idx, "module", f"bv:{_clean_ident(m.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "bv"), band)
    if ext == ".gdl":
        for idx, line in enumerate(lines, 1):
            m = _GDL_BLK_RE.match(line)
            if m and m.group(1) not in ("endtable", "endpass"):
                nm = _clean_ident(m.group(2) or m.group(3) or f"L{idx}")
                anchors.append((idx, "module" if m.group(1) in ("table", "pass", "feature") else "const", f"gdl:{m.group(1).lstrip('#')}_{nm}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "gdl"), band)
    if ext == ".afg":
        for idx, line in enumerate(lines, 1):
            m = _AFG_MSG_RE.match(line.strip())
            if m and (not anchors or idx - anchors[-1][0] >= 20):
                anchors.append((idx, "module", f"afg:{m.group(1)}_L{idx}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "afg"), band)
    if ext == ".srx":
        for idx, line in enumerate(lines, 1):
            m = _SRX_XML_RE.match(line)
            if m and (m.group(1) != "result" or len(anchors) < 80):
                anchors.append((idx, "module", f"srx:{m.group(1)}_L{idx}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "srx"), band)
    if ext in (".sex", ".swarp", ".scamp", ".psfex"):
        for idx, line in enumerate(lines, 1):
            m = _ASTRO_KV_RE.match(line)
            if m and (not anchors or idx - anchors[-1][0] >= 12):
                anchors.append((idx, "const", f"astro:{_clean_ident(m.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "astro"), band)
    return _apply_band(_build_from_anchors(lines, path, anchors, f"sci_{ext[1:]}"), band)
