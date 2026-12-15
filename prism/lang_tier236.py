"""Prism Tier-236 zero-dependency skeleton extractors (#1162-#1166 -> 1,166 Universal Languages, Prism v28.3):
1. Formal Proof Assistant Project & Lambda-Prolog Specs (.coqrc/.agda-lib/.leanpkg/.lakefile/.elpi/.frama-c/.hol4, #1162)
2. Functional Language REPL & Formatter Configs (.ghci/.hlint/.stylish-haskell/.fourmolu/.ormolu/.scalafix/.metals/.ocamlformat/.opam-locked/.utop, #1163)
3. Prolog & Relational Logic Dialect Specs (.bprolog/.swipl/.ciao/.xsb/.sicstus/.gprolog/.scryer/.trealla/.minikanren/.kanren, #1164)
4. Ignore, Lint & Dev-Shell Tooling Policies (.golangci/.shellcheck/.commitmsg/.rvmrc/.direnv/.nix-shell/.trivyignore/.hadolintignore/.yarnignore/.netlifyignore/.darcsignore/.jjignore, #1165)
5. Nek5000 / CFD / DFT Scientific Input Decks (.usr/.par/.tecplot/.ansys/.fenics/.dealii/.openmolcas/.gpaw/.sprkkr/.kkr/.boltztrap/.shengbte/.alamode/.phono3py, #1166)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "PROOF_PROJ_ELPI_SUFFIXES",
    "FP_REPL_FMT_CFG_SUFFIXES",
    "PROLOG_DIALECT_SUFFIXES",
    "TOOL_IGNORE_SHELL_POLICY_SUFFIXES",
    "NEK_CFD_DFT_DECK_SUFFIXES",
    "extract_proof_proj_elpi_skeleton",
    "extract_fp_repl_fmt_cfg_skeleton",
    "extract_prolog_dialect_skeleton",
    "extract_tool_ignore_shell_policy_skeleton",
    "extract_nek_cfd_dft_deck_skeleton",
]

PROOF_PROJ_ELPI_SUFFIXES: frozenset[str] = frozenset({
    ".coqrc", ".agda-lib", ".leanpkg", ".lakefile", ".elpi", ".frama-c", ".hol4",
})

FP_REPL_FMT_CFG_SUFFIXES: frozenset[str] = frozenset({
    ".ghci", ".hlint", ".stylish-haskell", ".fourmolu", ".ormolu",
    ".scalafix", ".metals", ".ocamlformat", ".opam-locked", ".utop",
})

PROLOG_DIALECT_SUFFIXES: frozenset[str] = frozenset({
    ".bprolog", ".swipl", ".ciao", ".xsb", ".sicstus",
    ".gprolog", ".scryer", ".trealla", ".minikanren", ".kanren",
})

TOOL_IGNORE_SHELL_POLICY_SUFFIXES: frozenset[str] = frozenset({
    ".golangci", ".shellcheck", ".commitmsg", ".rvmrc", ".direnv", ".nix-shell",
    ".trivyignore", ".hadolintignore", ".yarnignore", ".netlifyignore", ".darcsignore", ".jjignore",
})

NEK_CFD_DFT_DECK_SUFFIXES: frozenset[str] = frozenset({
    ".usr", ".par", ".tecplot", ".ansys", ".fenics", ".dealii",
    ".openmolcas", ".gpaw", ".sprkkr", ".kkr", ".boltztrap", ".shengbte", ".alamode", ".phono3py",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, prefix: str, band: str | None, chunk: int = 120) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    out: list[SkeletonEvent] = []
    cur = 1
    while cur <= n:
        end = min(n, cur + chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, "block", f"{prefix}:chunk_L{cur}", cur, end, sig, band))
        cur = end + 1
    return tuple(out)


def _anchors_to_events(
    lines: list[str],
    path: str,
    prefix: str,
    anchors: list[tuple[int, str, str, str]],
    band: str | None,
    *,
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    if not anchors:
        return _chunk_fallback(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    seen: dict[str, int] = {}
    if anchors[0][0] > 1:
        hsig = next((lines[k - 1].strip() for k in range(1, anchors[0][0]) if lines[k - 1].strip()), f"{prefix} header")
        out.append(_make_ev(lines, path, "block", f"{prefix}:header", 1, anchors[0][0] - 1, hsig, band))
    for idx, (s, kind, name, sig) in enumerate(anchors):
        e = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        if e < s:
            continue
        cur = s
        part = 1
        while cur <= e:
            seg_end = min(e, cur + max_span - 1)
            base_nm = name if part == 1 else f"{name}_p{part}"
            cnt = seen.get(base_nm, 0) + 1
            seen[base_nm] = cnt
            uniq = base_nm if cnt == 1 else f"{base_nm}_{cnt}"
            seg_sig = sig if part == 1 else f"{sig} (part {part})"
            out.append(_make_ev(lines, path, kind, f"{prefix}:{uniq}", cur, seg_end, seg_sig, band))
            cur = seg_end + 1
            part += 1
    return tuple(out)


def _append_anchor(
    anchors: list[tuple[int, str, str, str]],
    line_no: int,
    kind: str,
    name: str,
    sig: str,
    *,
    cap: int = 45,
) -> None:
    if anchors and anchors[-1][0] == line_no:
        return
    if len(anchors) >= cap and (line_no - anchors[-1][0]) < 120:
        return
    anchors.append((line_no, kind, name, sig))


_PROOF_ELPI_RX = re.compile(
    r"^\s*(?:"
    r"(pred|func|type|kind|typeabbrev|macro|namespace|accumulate|shorten|constraint|rule)\s+([A-Za-z_][A-Za-z0-9_./:-]*)"
    r"|(package|lean_lib|lean_exe|require|script|target|meta|def|theorem|lemma|structure|inductive)\s+([A-Za-z_«][A-Za-z0-9_.-]*)"
    r"|(Add\s+LoadPath|Add\s+Rec\s+LoadPath|Require\s+Import|Set|Unset|From)\s+([^\r\n.]+)"
    r"|(name|include|depend|flags)\s*:\s*(.*)"
    r"|(val|fun|structure|open|load|Theorem|Definition|Datatype)\s+([A-Za-z_][A-Za-z0-9_']*)"
    r"|([A-Za-z_][A-Za-z0-9_.-]*)\s*(?:[^:\r\n]*):-\s*"
    r")"
)


def extract_proof_proj_elpi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1162 Formal proof assistant project & Elpi lambda-Prolog specs."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "elpi"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("%", "--", "/*", "#", "//", "(*")):
            continue
        m = _PROOF_ELPI_RX.match(raw)
        if m:
            if m.group(1):
                kw = m.group(1).lower()
                kind = "func" if kw in ("pred", "func", "macro", "rule") else ("type" if kw in ("type", "kind", "typeabbrev", "namespace") else "const")
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{m.group(2)}", f"L{i}"), st)
            elif m.group(3):
                kw = m.group(3).lower()
                kind = "func" if kw in ("def", "theorem", "lemma", "script") else ("type" if kw in ("structure", "inductive") else "block")
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{m.group(4)}", f"L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "const", _slug(f"coq_{m.group(5)}_{m.group(6)[:20]}", f"L{i}"), st)
            elif m.group(7):
                _append_anchor(anchors, i, "const", _slug(m.group(7), f"L{i}"), st)
            elif m.group(9):
                _append_anchor(anchors, i, "func", _slug(f"{m.group(9)}_{m.group(10)}", f"L{i}"), st)
            elif m.group(11):
                _append_anchor(anchors, i, "func", _slug(m.group(11), f"clause_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_FP_CFG_RX = re.compile(
    r"^\s*(?:"
    r":(set|def|load|module|add|script|browse)\s+([^\r\n]+)"
    r"|#use\s+\"([^\"]+)\"|#require\s+\"([^\"]+)\"|let\s+([A-Za-z_][A-Za-z0-9_']*)"
    r"|\[([A-Za-z0-9_.:/-]+)\]\s*$"
    r"|-\s*(?:ignore|warn|error|hint|fixity|group|modules|functions)\s*:"
    r"|([A-Za-z_][A-Za-z0-9_.-]*)\s*(?:=|:)\s*(.*)"
    r")"
)


def extract_fp_repl_fmt_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1163 Functional language REPL & formatter configs (.ghci/.hlint/.ocamlformat/.scalafix)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ghci"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("#", "--", "//", "(*")) and not st.startswith(("#use", "#require")):
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        m = _FP_CFG_RX.match(raw)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "const", _slug(f"{m.group(1)}_{m.group(2)[:24]}", f"L{i}"), st)
            elif m.group(3) or m.group(4):
                tgt = m.group(3) or m.group(4)
                _append_anchor(anchors, i, "const", _slug(f"use_{tgt}", f"L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "func", _slug(m.group(5), f"let_L{i}"), st)
            elif m.group(6):
                _append_anchor(anchors, i, "block", _slug(m.group(6), f"sec_L{i}"), st)
            elif m.group(7) and indent <= 2:
                _append_anchor(anchors, i, "const", _slug(m.group(7), f"opt_L{i}"), st)
            elif st.startswith("-") and indent <= 2:
                _append_anchor(anchors, i, "block", _slug(st[1:32], f"rule_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_PROLOG_RX = re.compile(
    r"^(?:"
    r":-\s*(module|use_module|import|export|table|dynamic|multifile|discontiguous|op|initialization|meta_predicate|include)\s*\(([^)]+)\)"
    r"|\(\s*(defrel|define|defn|run\*?|fresh|conde)\s+\(?([A-Za-z0-9_!?*+-]+)"
    r"|([a-z][A-Za-z0-9_]*)\s*(?:\([^)]*\))?\s*(?::-|-->|\.)"
    r")"
)


def extract_prolog_dialect_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1164 Prolog & miniKanren relational logic dialect specs."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "swipl"
    anchors: list[tuple[int, str, str, str]] = []
    seen_pred: set[str] = set()
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("%", "/*", ";", "#")):
            continue
        m = _PROLOG_RX.match(raw)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(1)}_{m.group(2)[:24]}", f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "func", _slug(f"{m.group(3)}_{m.group(4)}", f"L{i}"), st)
            elif m.group(5):
                pred = m.group(5)
                if pred not in seen_pred or (anchors and i - anchors[-1][0] >= 40):
                    seen_pred.add(pred)
                    _append_anchor(anchors, i, "func", _slug(pred, f"pred_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_TOOL_POLICY_RX = re.compile(
    r"^\s*(?:"
    r"\[([A-Za-z0-9_.:/-]+)\]\s*$"
    r"|(export|PATH_add|use|layout|source_up|dotenv_if_exists|watch_file|unset)\s+([^\r\n]+)"
    r"|(CVE-\d{4}-\d+|GHSA-[A-Za-z0-9-]+|DL\d{4}|SC\d{4})\b"
    r"|([A-Za-z_][A-Za-z0-9_.-]*)\s*(?:=|:)\s*(.*)"
    r"|(!?[A-Za-z0-9_*./?-][^\r\n]*)"
    r")"
)


def extract_tool_ignore_shell_policy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1165 Ignore, linter & dev-shell tooling policies (.golangci/.shellcheck/.trivyignore/.direnv)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "trivyignore"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        m = _TOOL_POLICY_RX.match(raw)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "block", _slug(m.group(1), f"sec_L{i}"), st)
            elif m.group(2):
                _append_anchor(anchors, i, "func", _slug(f"{m.group(2)}_{m.group(3)[:20]}", f"L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "const", _slug(m.group(4), f"id_L{i}"), st)
            elif m.group(5) and indent <= 2:
                _append_anchor(anchors, i, "const", _slug(m.group(5), f"key_L{i}"), st)
            elif m.group(7) and indent == 0 and (not anchors or i - anchors[-1][0] >= 12):
                _append_anchor(anchors, i, "const", _slug(m.group(7)[:28], f"pat_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_NEK_CFD_RX = re.compile(
    r"^\s*(?:"
    r"(?:(?:recursive|pure|elemental)\s+)?(subroutine|function|program|module)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|\[([A-Za-z0-9_ .:/-]+)\]\s*$"
    r"|&([A-Za-z0-9_]+)\b"
    r"|(TITLE|VARIABLES|ZONE|TEXT|GEOMETRY|DATASET|SOLUTIONTIME)\s*="
    r"|/(PREP7|SOLU|POST1|POST26|FINISH|CLEAR|TITLE|FILNAME)\b"
    r"|(subsection|set|end)\s+([A-Za-z0-9_ .:-]+)"
    r"|(def|class)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|([A-Za-z_][A-Za-z0-9_.-]*)\s*(?:=|:)\s*(.+)"
    r")",
    re.I,
)


def extract_nek_cfd_dft_deck_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1166 Nek5000, Tecplot, ANSYS APDL, deal.II & DFT scientific input decks."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "par"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("#", "!", "*", "c ", "C ")):
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        m = _NEK_CFD_RX.match(raw)
        if m:
            if m.group(1):
                kw = m.group(1).lower()
                kind = "func" if kw in ("subroutine", "function") else "block"
                _append_anchor(anchors, i, kind, _slug(m.group(2), f"L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(m.group(3), f"sec_L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "block", _slug(m.group(4), f"nml_L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(5)}_L{i}", f"tec_L{i}"), st)
            elif m.group(6):
                _append_anchor(anchors, i, "block", _slug(m.group(6).upper(), f"apdl_L{i}"), st)
            elif m.group(7) and m.group(7).lower() == "subsection":
                _append_anchor(anchors, i, "block", _slug(m.group(8), f"sub_L{i}"), st)
            elif m.group(9):
                kind = "type" if m.group(9).lower() == "class" else "func"
                _append_anchor(anchors, i, kind, _slug(m.group(10), f"L{i}"), st)
            elif m.group(11) and indent == 0 and (not anchors or i - anchors[-1][0] >= 10):
                _append_anchor(anchors, i, "const", _slug(m.group(11), f"kv_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)
