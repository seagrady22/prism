"""Prism Tier-158 polyglot skeleton extractors (772-776):
- #772: EDA / VLSI Logic Netlists & CAD Layout Scripts (.eblif/.irsim/.dru/.cam/.scr/.ext/.x_t/.sat/.exc/.gtp/.gbp)
- #773: Computational Chemistry, Stockholm MSA & Molecular Streams (.stk/.str/.gam/.mop/.mopac/.pwscf)
- #774: REAPER Audio Chains, Nyquist SAL & Troff/Info Docs (.rfxchain/.reapermenu/.reapertheme/.sal/.grap/.soelim/.info)
- #775: Classic Unix Daemons, Mail Sync & REPL/Linter RC Specs (.xinetd/.inetd/.inittab/.exports/.syslog/.mbsyncrc/.offlineimaprc/.fetchmailrc/.irbrc/.pryrc/.rspec/.stylelintrc/.profile)
- #776: Interactive Fiction, Game Scripting & Formal Verification Aliases (.tads/.moo/.mush/.angelscript/.squirrel/.renpy/.why3/.lean4/.verus/.creusot/.prusti/.kani/.daf)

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
    "extract_eda_vlsi_eblif_cad_skeleton",
    "extract_bio_stockholm_charmm_qchem_skeleton",
    "extract_reaper_sal_troff_info_skeleton",
    "extract_unix_xinetd_rc_daemon_skeleton",
    "extract_if_tads_game_formal_alias_skeleton",
]

TIER158_SUFFIXES = (
    ".eblif", ".irsim", ".dru", ".cam", ".scr", ".ext", ".x_t", ".sat", ".exc", ".gtp", ".gbp",
    ".stk", ".str", ".gam", ".mop", ".mopac", ".pwscf",
    ".rfxchain", ".reapermenu", ".reapertheme", ".sal", ".grap", ".soelim", ".info",
    ".xinetd", ".inetd", ".inittab", ".exports", ".syslog", ".mbsyncrc", ".offlineimaprc",
    ".fetchmailrc", ".irbrc", ".pryrc", ".rspec", ".stylelintrc", ".profile",
    ".tads", ".moo", ".mush", ".angelscript", ".squirrel", ".renpy",
    ".why3", ".lean4", ".verus", ".creusot", ".prusti", ".kani", ".daf",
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
# #772: EDA / VLSI Logic Netlists & CAD Layout Scripts
# ---------------------------------------------------------------------------
_EBLIF_RE = re.compile(r"^\.(model|inputs|outputs|names|subckt|latch|clock|blackbox|end)\b(?:\s+(\S+))?")
_CAM_SEC_RE = re.compile(r"^\[([^\]]+)\]")
_MAGIC_EXT_RE = re.compile(r"^(timestamp|version|tech|style|scale|use|merge|equiv|subcircuit)\b(?:\s+(\S+))?")
_CAD_CMD_RE = re.compile(r"^\s*(SET|GRID|LAYER|ADD|NET|SIGNAL|VALUE|CHANGE|WIRE|VIA|POLYGON|CIRCLE|RECT|ARC|TEXT|MENU|EDIT|OPEN|WRITE|EXPORT|DEFINE|PROC|SUB)\b", re.I)
_GERB_RE = re.compile(r"^%(FS|MO|AD|AM|LP|SR|TF|TA|TO|TD)([^%*]+)")


def extract_eda_vlsi_eblif_cad_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".eblif":
        for idx, line in enumerate(lines, 1):
            m = _EBLIF_RE.match(line.strip())
            if m and m.group(1) != "end":
                kw = m.group(1)
                nm = _clean_ident(m.group(2) or f"L{idx}")
                if kw in ("model", "blackbox", "inputs", "outputs", "subckt") or len(anchors) < 120:
                    anchors.append((idx, "module" if kw in ("model", "blackbox") else "func", f"eblif:{kw}_{nm}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "eblif"), band)
    if ext in (".cam", ".dru"):
        for idx, line in enumerate(lines, 1):
            m = _CAM_SEC_RE.match(line.strip())
            if m:
                anchors.append((idx, "module", f"cad:sec_{_clean_ident(m.group(1))}", line.strip()))
            elif "=" in line and len(anchors) < 40 and idx % 20 == 1:
                anchors.append((idx, "const", f"cad:cfg_L{idx}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "cad"), band)
    if ext == ".ext":
        for idx, line in enumerate(lines, 1):
            m = _MAGIC_EXT_RE.match(line.strip())
            if m and len(anchors) < 120:
                anchors.append((idx, "module" if m.group(1) in ("tech", "use", "subcircuit") else "const", f"magic:{m.group(1)}_{_clean_ident(m.group(2) or f'L{idx}')}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "magic"), band)
    if ext in (".gtp", ".gbp", ".exc"):
        for idx, line in enumerate(lines, 1):
            st = line.strip()
            mg = _GERB_RE.match(st)
            if mg and len(anchors) < 100:
                anchors.append((idx, "const", f"gerb:{mg.group(1)}_L{idx}", st))
            elif ext == ".exc" and re.match(r"^(M48|T\d+|%)", st) and len(anchors) < 100:
                anchors.append((idx, "func", f"exc:{_clean_ident(st[:16])}_L{idx}", st))
        return _apply_band(_build_from_anchors(lines, path, anchors, ext[1:]), band)
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if _CAD_CMD_RE.match(st) and len(anchors) < 100:
            if not anchors or idx - anchors[-1][0] >= 8:
                anchors.append((idx, "func", f"cad:cmd_L{idx}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, f"eda_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #773: Computational Chemistry, Stockholm MSA & Molecular Streams
# ---------------------------------------------------------------------------
_STK_HDR_RE = re.compile(r"^#=(GF|GC|GS|GR)\s+(\S+)")
_CHARMM_RE = re.compile(r"^\s*(READ\s+RTF|READ\s+PARA|RESI|PRES|ATOM|BOND|ANGLE|DIHEDRAL|IMPROPER|NONBONDED|HBOND|END|RETURN)\b(?:\s+(\S+))?", re.I)
_GAMESS_RE = re.compile(r"^\s*\$(CONTRL|SYSTEM|BASIS|DATA|SCF|DFT|MP2|STATPT|FORCE|HESS|VEC|GUESS|PCM|TDDFT|CIS|MCSCF|END)\b", re.I)
_PWSCF_RE = re.compile(r"^\s*(?:&(CONTROL|SYSTEM|ELECTRONS|IONS|CELL|FCP|RISM)\b|(ATOMIC_SPECIES|ATOMIC_POSITIONS|K_POINTS|CELL_PARAMETERS|CONSTRAINTS|OCCUPATIONS|ATOMIC_FORCES)\b)", re.I)


def extract_bio_stockholm_charmm_qchem_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".stk":
        for idx, line in enumerate(lines, 1):
            st = line.strip()
            if st.startswith("# STOCKHOLM"):
                anchors.append((idx, "module", f"stk:alignment_L{idx}", st))
                continue
            m = _STK_HDR_RE.match(st)
            if m and m.group(1) == "GF" and m.group(2) in ("ID", "AC", "DE", "TP"):
                anchors.append((idx, "const", f"stk:{m.group(2)}_{_clean_ident(st.split(None, 2)[-1])}", st))
        return _apply_band(_build_from_anchors(lines, path, anchors, "stk"), band)
    if ext == ".str":
        for idx, line in enumerate(lines, 1):
            m = _CHARMM_RE.match(line)
            if m and m.group(1).upper() in ("READ RTF", "READ PARA", "RESI", "PRES", "BOND", "ANGLE", "DIHEDRAL", "IMPROPER", "NONBONDED"):
                kw = re.sub(r"\s+", "_", m.group(1).upper())
                nm = _clean_ident(m.group(2) or f"L{idx}")
                anchors.append((idx, "module" if kw in ("READ_RTF", "READ_PARA", "RESI", "PRES") else "const", f"charmm:{kw}_{nm}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "charmm"), band)
    if ext == ".gam":
        for idx, line in enumerate(lines, 1):
            m = _GAMESS_RE.match(line)
            if m and m.group(1).upper() != "END":
                anchors.append((idx, "module", f"gamess:{m.group(1).upper()}_L{idx}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "gamess"), band)
    if ext == ".pwscf":
        for idx, line in enumerate(lines, 1):
            m = _PWSCF_RE.match(line)
            if m:
                sec = (m.group(1) or m.group(2)).upper()
                anchors.append((idx, "module", f"pwscf:{sec}_L{idx}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "pwscf"), band)
    # .mop / .mopac
    for idx, line in enumerate(lines, 1):
        if idx in (1, 2, 3) and line.strip():
            lbl = ("keywords", "title", "comment")[idx - 1]
            anchors.append((idx, "module" if idx == 1 else "const", f"mopac:{lbl}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "mopac"), band)


# ---------------------------------------------------------------------------
# #774: REAPER Audio Chains, Nyquist SAL & Troff/Info Docs
# ---------------------------------------------------------------------------
_REAPER_BLK_RE = re.compile(r"^\s*<([A-Z0-9_]+)(?:\s+(.+))?$|^\s*\[([^\]]+)\]")
_SAL_DEF_RE = re.compile(r"^\s*(define\s+(?:function|process|variable)|function|process|variable|load|exec|play|plot)\s+([A-Za-z_][\w-]*)", re.I)
_INFO_NODE_RE = re.compile(r"^File:\s*[^,]+,\s*Node:\s*([^,\n]+)")
_TROFF_RE = re.compile(r"^\.(G1|G2|PS|PE|SH|SS|TH|de|de1|so|define|copy)\b(?:\s+(.+))?")


def extract_reaper_sal_troff_info_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".rfxchain", ".reapermenu", ".reapertheme"):
        for idx, line in enumerate(lines, 1):
            m = _REAPER_BLK_RE.match(line)
            if m:
                tag = m.group(1) or m.group(3)
                arg = _clean_ident((m.group(2) or "").strip('"')[:32] or f"L{idx}")
                anchors.append((idx, "module", f"reaper:{_clean_ident(tag)}_{arg}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "reaper"), band)
    if ext == ".sal":
        for idx, line in enumerate(lines, 1):
            m = _SAL_DEF_RE.match(line)
            if m:
                kw = re.sub(r"\s+", "_", m.group(1).lower())
                anchors.append((idx, "func" if ("function" in kw or "process" in kw) else "const", f"sal:{kw}_{_clean_ident(m.group(2))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "sal"), band)
    if ext == ".info":
        for idx, line in enumerate(lines, 1):
            m = _INFO_NODE_RE.match(line)
            if m:
                anchors.append((idx, "module", f"info:node_{_clean_ident(m.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "info"), band)
    for idx, line in enumerate(lines, 1):
        m = _TROFF_RE.match(line)
        if m:
            kw = m.group(1)
            arg = _clean_ident((m.group(2) or f"L{idx}")[:32])
            anchors.append((idx, "module" if kw in ("G1", "SH", "TH", "de", "de1") else "const", f"troff:{kw}_{arg}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "troff"), band)


# ---------------------------------------------------------------------------
# #775: Classic Unix Daemons, Mail Sync & REPL/Linter RC Specs
# ---------------------------------------------------------------------------
_XINETD_RE = re.compile(r"^\s*(service|defaults)\s*(\S*)")
_INI_SEC_RE = re.compile(r"^\s*\[([^\]]+)\]|^\s*(IMAPAccount|IMAPStore|MaildirStore|Channel|Group|poll|skip|defaults)\s+(\S+)", re.I)
_RB_FN_RE = re.compile(r"^\s*(def|class|module)\s+([A-Za-z_][\w:!?=]*)")
_SH_RC_FN_RE = re.compile(r"^\s*(?:function\s+)?([A-Za-z_]\w*)\s*\(\s*\)|^\s*(export|alias)\s+([A-Za-z_]\w*)")


def extract_unix_xinetd_rc_daemon_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".xinetd":
        for idx, line in enumerate(lines, 1):
            m = _XINETD_RE.match(line)
            if m:
                anchors.append((idx, "module", f"xinetd:{m.group(1)}_{_clean_ident(m.group(2) or f'L{idx}')}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "xinetd"), band)
    if ext in (".mbsyncrc", ".offlineimaprc", ".fetchmailrc"):
        for idx, line in enumerate(lines, 1):
            m = _INI_SEC_RE.match(line)
            if m:
                lbl = m.group(1) or f"{m.group(2)}_{m.group(3)}"
                anchors.append((idx, "module", f"mail:{_clean_ident(lbl)}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "mailrc"), band)
    if ext in (".irbrc", ".pryrc"):
        for idx, line in enumerate(lines, 1):
            m = _RB_FN_RE.match(line)
            if m:
                anchors.append((idx, "class" if m.group(1) in ("class", "module") else "func", f"rb:{m.group(1)}_{_clean_ident(m.group(2))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "rbrc"), band)
    if ext == ".profile":
        for idx, line in enumerate(lines, 1):
            m = _SH_RC_FN_RE.match(line)
            if m:
                if m.group(1):
                    anchors.append((idx, "func", f"prof:fn_{_clean_ident(m.group(1))}", line.strip()))
                elif not anchors or idx - anchors[-1][0] >= 10:
                    anchors.append((idx, "const", f"prof:{m.group(2)}_{_clean_ident(m.group(3))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "profile"), band)
    return _apply_band(_build_from_anchors(lines, path, anchors, f"rc_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #776: Interactive Fiction, Game Scripting & Formal Verification Aliases
# ---------------------------------------------------------------------------
_GAME_DECL_RE = re.compile(
    r"^\s*(?:(?:public|private|protected|local|static|export|pub|ghost|proof|exec|spec|open|closed|noncomputable|unsafe)\s+)*"
    r"(class|interface|struct|enum|namespace|module|theory|object|room|actor|verb|function|fn|def|lemma|theorem|predicate|inductive|structure|method|label|screen|transform|init\s+python|@verb|@create)\b"
    r"(?:\s+([A-Za-z_][\w.:-]*))?",
    re.I,
)
_TADS_OBJ_RE = re.compile(r"^(\+{0,3}\s*[A-Za-z_]\w*)\s*:\s*([A-Za-z_][\w,\s]*)$")


def extract_if_tads_game_formal_alias_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith(("//", "#", "--", "/*", "*")):
            continue
        if ext == ".tads":
            tm = _TADS_OBJ_RE.match(line)
            if tm:
                anchors.append((idx, "class", f"tads:obj_{_clean_ident(tm.group(1))}", st))
                continue
        m = _GAME_DECL_RE.match(line)
        if m:
            kw = re.sub(r"\s+", "_", m.group(1).lower())
            nm = _clean_ident(m.group(2) or f"L{idx}")
            kind = "class" if kw in ("class", "interface", "struct", "enum", "module", "theory", "object", "room", "actor", "structure", "inductive") else "func"
            anchors.append((idx, kind, f"{ext[1:]}:{kw}_{nm}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, ext[1:]), band)
