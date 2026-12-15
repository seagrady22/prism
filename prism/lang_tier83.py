"""Skeleton extractors for Tier-83 universal OSS languages (stdlib only — HISTORIC 400-LANGUAGE MILESTONE · 401 LANGUAGES!):
Linux udev & Device Rules (`.rules`),
Vim / Shell / Git Init RC (`.vimrc`, `.bashrc`, `.zshrc`, `.gitconfig`),
Protein & Crystallographic Structure Files (`.pdb`, `.cif`),
Veryl & Spade Modern Hardware HDLs (`.veryl`, `.spade` — LANGUAGE #400!),
and KCL / SurrealQL / EdgeQL Cloud & Multi-Model Schema DSLs (`.kcl`, `.surql`, `.esdl`, `.edgeql` — LANGUAGE #401!).

Expands Prism v13.0 to 401 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_udev_rules_skeleton",
    "extract_shell_vim_rc_skeleton",
    "extract_pdb_cif_skeleton",
    "extract_veryl_spade_skeleton",
    "extract_kcl_surql_skeleton",
]


def _emit_chunked(
    events: list[SkeletonEvent],
    lines: Sequence[str],
    path: str,
    st: int,
    en: int,
    kind: str,
    base_lbl: str,
    band: str,
    sig: str,
    unique,
) -> None:
    if en - st + 1 <= 180:
        events.append(_mk(lines, path, st, en, kind, unique(base_lbl, st + 1), band, sig))
        return
    cur, part = st, 1
    while cur <= en:
        ce = min(en, cur + 139)
        csig = sig if part == 1 else _sig_from_line(lines[cur].strip() or base_lbl)
        events.append(_mk(lines, path, cur, ce, kind, unique(f"{base_lbl}_p{part}", cur + 1), band, csig))
        cur = ce + 1
        part += 1


def _fallback_doc_event(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    events: list[SkeletonEvent] = []
    if n:
        sig = next((ln.strip() for ln in lines if ln.strip()), "")
        if sig:
            _emit_chunked(events, lines, path, 0, n - 1, kind, "file_doc", band, _sig_from_line(sig), unique)
    return tuple(events)


def _attach_prefix_doc(lines: Sequence[str], idx: int, floor: int, prefixes: tuple[str, ...]) -> int:
    st = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            break
        if any(s.startswith(p) for p in prefixes):
            st = k
            k -= 1
            continue
        break
    return st


# =============================================================================
# 1. Linux udev & Polkit Device Rules (.rules)
# =============================================================================

_UDEV_LBL_RX = re.compile(r'^\s*LABEL\s*=\s*"([^"]+)"')
_UDEV_RULE_RX = re.compile(r'^\s*(ACTION|SUBSYSTEM|SUBSYSTEMS|KERNEL|KERNELS|ATTR|ATTRS|ENV|DRIVERS|PROGRAM|IMPORT|polkit\.addRule)\b')


def extract_udev_rules_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Linux udev & Polkit rules (`.rules`): `LABEL="..."` targets, `ACTION`/`SUBSYSTEM`/`ATTRS` rule groups, or `polkit.addRule`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    last_rule_i = -1000
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith(("#", "//")):
            continue
        ml = _UDEV_LBL_RX.match(ln)
        if ml:
            anchors.append((i, "class", f"label:{ml.group(1)[:26]}", _sig_from_line(ln)))
            last_rule_i = i
            continue
        mr = _UDEV_RULE_RX.match(ln)
        if mr:
            prev_blank_or_cmt = i == 0 or not lines[i - 1].strip() or lines[i - 1].lstrip().startswith("#")
            if prev_blank_or_cmt or (i - last_rule_i >= 25) or not anchors:
                anchors.append((i, "func", f"rule:{mr.group(1)[:24]}", _sig_from_line(ln)))
                last_rule_i = i
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="const")
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "rules_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#", "//"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#", "//")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 2. Vim / Shell / Git Init RC (.vimrc, .bashrc, .zshrc, .gitconfig)
# =============================================================================

_GITCFG_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]")
_VIM_DECL_RX = re.compile(r"^\s*(?:(fun(?:ction)?!?|augroup|command!?)\s+([A-Za-z0-9_:#-]+)|(Plug|Plugin|set|let|colorscheme)\b)")
_SHRC_DECL_RX = re.compile(r"^\s*(?:function\s+([A-Za-z_][A-Za-z0-9_-]*)|([A-Za-z_][A-Za-z0-9_-]*)\s*\(\s*\)\s*\{|(export|alias|source|\.)\s+)")


def extract_shell_vim_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Init RC files (`.vimrc`, `.bashrc`, `.zshrc`, `.gitconfig`): git `[section]` blocks, vim `function`/`augroup`/`Plug`, or shell functions & `export`/`alias` groups."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    low = path.lower()
    is_git = low.endswith(".gitconfig")
    is_vim = low.endswith(".vimrc")
    anchors: list[tuple[int, str, str, str]] = []
    if is_git:
        for i, ln in enumerate(lines):
            ms = _GITCFG_SEC_RX.match(ln)
            if ms:
                nm = re.sub(r'[^A-Za-z0-9_.-]+', "_", ms.group(1)).strip("_")[:28]
                anchors.append((i, "class", f"sec:{nm}", _sig_from_line(ln)))
    elif is_vim:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith('"'):
                continue
            mv = _VIM_DECL_RX.match(ln)
            if mv:
                if mv.group(1):
                    kw, nm = mv.group(1).rstrip("!"), mv.group(2)[:26]
                    anchors.append((i, "func" if kw.startswith("fun") else "class", f"{kw}:{nm}", _sig_from_line(ln)))
                elif mv.group(3):
                    if not anchors or anchors[-1][1] != "imports":
                        anchors.append((i, "imports", "vim_opts", _sig_from_line(ln)))
    else:
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            ms = _SHRC_DECL_RX.match(ln)
            if ms:
                if ms.group(1) or ms.group(2):
                    nm = (ms.group(1) or ms.group(2))[:28]
                    anchors.append((i, "func", f"fn:{nm}", _sig_from_line(ln)))
                elif ms.group(3):
                    if not anchors or anchors[-1][1] != "imports":
                        anchors.append((i, "imports", "rc_env", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="const")
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "rc_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    pfx = ('"',) if is_vim else ("#", ";")
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, pfx)
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, pfx) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 3. Protein & Crystallographic Structures (.pdb, .cif)
# =============================================================================

_PDB_REC_RX = re.compile(r"^(HEADER|TITLE|COMPND|SOURCE|EXPDTA|AUTHOR|REMARK|SEQRES|HELIX|SHEET|MODEL|ATOM|HETATM|CONECT|ENDMDL|MASTER)\b")
_CIF_BLK_RX = re.compile(r"^(data_\S+|loop_|_[A-Za-z0-9_]+\.[A-Za-z0-9_.-]+)")


def extract_pdb_cif_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """PDB & mmCIF structures (`.pdb`, `.cif`): `HEADER`/`REMARK`/`SEQRES`/`MODEL`/`ATOM`/`HETATM` runs or `data_`/`loop_` crystallographic blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    is_cif = path.lower().endswith(".cif")
    anchors: list[tuple[int, str, str, str]] = []
    if is_cif:
        last_cat = ""
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            mc = _CIF_BLK_RX.match(ln)
            if mc:
                tok = mc.group(1)
                if tok.startswith("data_"):
                    anchors.append((i, "imports", f"cif:{tok[:26]}", _sig_from_line(ln)))
                    last_cat = "data"
                elif tok == "loop_":
                    anchors.append((i, "class", f"cif_loop_{len(anchors)+1}", _sig_from_line(ln)))
                    last_cat = "loop"
                else:
                    cat = tok.split(".", 1)[0]
                    if cat != last_cat and last_cat != "loop":
                        anchors.append((i, "const", f"cif:{cat[:26]}", _sig_from_line(ln)))
                        last_cat = cat
    else:
        last_rec = ""
        for i, ln in enumerate(lines):
            mp = _PDB_REC_RX.match(ln)
            if not mp:
                continue
            rec = mp.group(1)
            if rec != last_rec:
                kind = "imports" if rec in ("HEADER", "TITLE", "COMPND", "SOURCE", "EXPDTA", "AUTHOR") else ("class" if rec in ("MODEL", "ATOM", "HETATM") else "const")
                anchors.append((i, kind, f"pdb:{rec}", _sig_from_line(ln)))
                last_rec = rec
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="const")
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "struct_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 4. Veryl & Spade Modern Hardware HDLs (.veryl, .spade — LANGUAGE #400!)
# =============================================================================

_VH_IMP_RX = re.compile(r"^\s*(?:import|use|include|embed)\s+\S")
_VH_DECL_RX = re.compile(
    r"^\s*(?:(?:pub|proto|generic|extern|unsafe)\s+)*(module|interface|package|struct|enum|union|type|const|function|entity|pipeline|fn|impl|trait|mod)\s+([A-Za-z_][A-Za-z0-9_]*)"
)


def extract_veryl_spade_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Veryl & Spade HDLs (`.veryl`, `.spade`): `import`/`use`, `module`/`interface`/`package`/`entity`/`pipeline`/`fn`/`struct`/`enum`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", "*", "#[")):
            continue
        if _VH_IMP_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "hdl_imports", _sig_from_line(ln)))
            continue
        md = _VH_DECL_RX.match(ln)
        if md:
            kw, nm = md.group(1), md.group(2)[:28]
            kind = "func" if kw in ("function", "fn", "pipeline", "entity") else ("const" if kw in ("const", "type") else "class")
            anchors.append((i, kind, f"{kw}:{nm}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "hdl_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("//", "/*", "*", "#["))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("//", "/*", "*", "#[")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 5. KCL / SurrealQL / EdgeQL Schema DSLs (.kcl, .surql, .esdl, .edgeql — LANGUAGE #401!)
# =============================================================================

_KCL_IMP_RX = re.compile(r"^\s*(?:import|using|USE\s+NS|USE\s+DB)\b", re.I)
_KCL_DECL_RX = re.compile(
    r"^\s*(?:(?:abstract|extending)\s+)*(schema|mixin|rule|protocol|lambda|module|type|scalar\s+type|function|DEFINE\s+(?:NAMESPACE|DATABASE|TABLE|FIELD|INDEX|EVENT|FUNCTION|ANALYZER|ACCESS|PARAM))\s+([A-Za-z0-9_:<>.-]+)",
    re.I,
)


def extract_kcl_surql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """KCL / SurrealQL / EdgeQL (`.kcl`, `.surql`, `.esdl`, `.edgeql`): `import`/`USE`, `schema`/`mixin`/`rule`, `DEFINE TABLE/FIELD/FUNCTION`, `module`/`type`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith(("#", "--", "//")):
            continue
        if _KCL_IMP_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "dsl_imports", _sig_from_line(ln)))
            continue
        md = _KCL_DECL_RX.match(ln)
        if md:
            kw = re.sub(r"\s+", "_", md.group(1).lower())
            nm = md.group(2).strip(":{")[:26]
            kind = "func" if ("function" in kw or kw in ("rule", "lambda", "define_event")) else "class"
            anchors.append((i, kind, f"{kw}:{nm}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "doc", "dsl_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#", "--", "//", "@"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#", "--", "//", "@")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)
