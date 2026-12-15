"""Skeleton extractors for Tier-60 universal OSS languages (stdlib only):
CocoaPods Podspec (`.podspec`), WebVTT / SubRip Subtitles (`.vtt`, `.srt`),
Perl POD Documentation (`.pod`), LaTeX Package & Class (`.sty`, `.cls`),
and TPTP Automated Theorem Proving (`.tptp`, `.ax`).

Expands Prism v10.7 (HISTORIC TIER-60!) to 286 universal languages (100% Python stdlib, zero external deps).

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
    "extract_podspec_skeleton",
    "extract_subtitles_skeleton",
    "extract_perl_pod_skeleton",
    "extract_latex_pkg_skeleton",
    "extract_tptp_skeleton",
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
# 1. CocoaPods Podspec (.podspec)
# =============================================================================

_POD_SPEC_RX = re.compile(r"^\s*Pod::Spec\.new\s+do\s*\|")
_POD_SUB_RX = re.compile(r"""^\s*[A-Za-z_][A-Za-z0-9_]*\.(subspec|test_spec|app_spec)\s+["']([^"']+)["']\s+do\b""")
_POD_DO_RX = re.compile(r"\bdo\s*(?:\|[^|]*\|)?\s*(?:#.*)?$")
_POD_END_RX = re.compile(r"^\s*end\b")
_POD_IF_RX = re.compile(r"^\s*(?:if|unless|case|begin|def)\b")


def extract_podspec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """CocoaPods Podspec (`.podspec`): `Pod::Spec.new` container with nested `subspec`/`test_spec`/`app_spec` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)

    root_i = next((i for i, ln in enumerate(lines) if _POD_SPEC_RX.match(ln)), -1)
    if root_i < 0:
        return _fallback_doc_event(lines, path, b, unique, kind="const")

    # Find matching `end` for Pod::Spec.new
    def find_ruby_end(start: int, lim: int) -> int:
        depth = 1
        for k in range(start + 1, lim):
            s = lines[k].strip()
            if not s or s.startswith("#"):
                continue
            code = s.split("#", 1)[0]
            if _POD_DO_RX.search(code) or _POD_IF_RX.match(code):
                depth += 1
            elif _POD_END_RX.match(code):
                depth -= 1
                if depth == 0:
                    return k
        return lim - 1

    root_en = find_ruby_end(root_i, n)
    subs: list[tuple[int, int, str, str]] = []
    sfloor = root_i + 1
    k = root_i + 1
    while k < root_en:
        m = _POD_SUB_RX.match(lines[k])
        if m:
            st = _attach_prefix_doc(lines, k, sfloor, ("#",))
            en = min(root_en - 1, find_ruby_end(k, root_en))
            subs.append((st, en, f"{m.group(1)}:{m.group(2)}", _sig_from_line(lines[k])))
            sfloor = en + 1
            k = en + 1
            continue
        k += 1

    events: list[SkeletonEvent] = []
    root_st = _attach_prefix_doc(lines, root_i, 0, ("#",))
    if subs:
        hdr_en = max(root_i, subs[0][0] - 1)
        events.append(_mk(lines, path, root_st, hdr_en, "class", unique("PodSpec", root_st + 1), b, _sig_from_line(lines[root_i]), container_end_line=root_en + 1))
        for st, en, sname, ssig in subs:
            events.append(_mk(lines, path, st, en, "method", unique(f"PodSpec.{sname}", st + 1), b, ssig))
    else:
        events.append(_mk(lines, path, root_st, root_en, "class", unique("PodSpec", root_st + 1), b, _sig_from_line(lines[root_i])))
    return tuple(events)


# =============================================================================
# 2. WebVTT / SubRip Subtitles (.vtt, .srt)
# =============================================================================

_VTT_BLK_RX = re.compile(r"^(WEBVTT|STYLE|REGION|NOTE)\b")
_CUE_TIME_RX = re.compile(r"^\s*\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3}\s*-->\s*")


def extract_subtitles_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """WebVTT / SubRip (`.vtt`, `.srt`): `WEBVTT`/`STYLE`/`REGION`/`NOTE` headers and chunked timed cue blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    i = 0

    # Header blocks (WEBVTT / STYLE / REGION / NOTE)
    while i < n:
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        m = _VTT_BLK_RX.match(s)
        if m:
            en = i
            j = i + 1
            while j < n and lines[j].strip():
                en = j
                j += 1
            events.append(_mk(lines, path, i, en, "imports" if m.group(1) == "WEBVTT" else "const", unique(m.group(1), i + 1), b, _sig_from_line(lines[i])))
            i = en + 1
            continue
        break

    # Chunk remaining timed cue blocks into <=120-line sections
    cur = i
    cue_grp = 1
    while cur < n:
        first_nb = next((k for k in range(cur, n) if lines[k].strip()), -1)
        if first_nb == -1:
            break
        en = min(n - 1, first_nb + 119)
        # Prefer ending on a blank cue boundary
        for k in range(en, first_nb, -1):
            if not lines[k].strip():
                en = k - 1
                break
        while en > first_nb and not lines[en].strip():
            en -= 1
        sig_k = next((k for k in range(first_nb, min(en + 1, first_nb + 3)) if _CUE_TIME_RX.match(lines[k])), first_nb)
        events.append(_mk(lines, path, first_nb, en, "doc", unique(f"cues_{cue_grp}", first_nb + 1), b, _sig_from_line(lines[sig_k])))
        cue_grp += 1
        cur = en + 1

    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 3. Perl POD Documentation (.pod)
# =============================================================================

_POD_HEAD_RX = re.compile(r"^=(head[1-4]|pod|encoding|over)\b\s*(.*)$")


def extract_perl_pod_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Perl POD (`.pod`): `=head1`..`=head4` documentation sections."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors = []
    for i, ln in enumerate(lines):
        m = _POD_HEAD_RX.match(ln)
        if m and m.group(1).startswith("head"):
            title = re.sub(r"[^A-Za-z0-9_.-]+", "_", m.group(2).strip()).strip("_")[:40] or m.group(1)
            anchors.append((i, m.group(1), title, _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    if anchors[0][0] > 0:
        sig_k = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if sig_k != -1:
            events.append(_mk(lines, path, 0, anchors[0][0] - 1, "doc", unique("pod_preamble", 1), b, _sig_from_line(lines[sig_k])))
    for ai, (st, htag, title, sig) in enumerate(anchors):
        en = (anchors[ai + 1][0] - 1) if ai + 1 < len(anchors) else (n - 1)
        while en > st and not lines[en].strip():
            en -= 1
        kind = "class" if htag == "head1" else "doc"
        events.append(_mk(lines, path, st, en, kind, unique(title, st + 1), b, sig))
    return tuple(events)


# =============================================================================
# 4. LaTeX Package & Class (.sty, .cls)
# =============================================================================

_STY_HDR_RX = re.compile(
    r"^\s*\\(NeedsTeXFormat|ProvidesPackageRCS|ProvidesExplPackage|ProvidesExplClass|ProvidesPackage|ProvidesClass|ProvidesFile|LoadClass|RequirePackage|usepgfmodule|usetikzlibrary)\b"
)
_STY_DEF_RX = re.compile(
    r"^\s*\\(?:(?:re)?newcommand\*?|providecommand\*?|DeclareRobustCommand\*?|DeclareOption\*?|Declare[A-Z][A-Za-z]+|"
    r"newenvironment\*?|renewenvironment\*?|NewDocumentCommand|RenewDocumentCommand|NewDocumentEnvironment|"
    r"cs_(?:new|set|gset|generate)[a-z_]*:[A-Za-z]+|keys_define:[A-Za-z]+|msg_new:[A-Za-z]+|hook_gput_code:[A-Za-z]+|"
    r"(?:long\\)?(?:g|e|x)?def)\s*(?:\{\\?([A-Za-z@_*:-]+)\}|\\([A-Za-z@_*:-]+)|\{([^}]+)\})"
)
_STY_VAR_RX = re.compile(
    r"^\s*\\(?:let|new(?:dimen|count|skip|box|toks|if|length|counter|savebox|command)|"
    r"(?:tl|clist|seq|bool|prop|int|fp|dim|skip|box|coffin|str|regex|l_tmpa|g_tmpa)_[a-z_]+:[A-Za-z]+)\b"
)


def extract_latex_pkg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """LaTeX2e / LaTeX3 `expl3` Package & Class (`.sty`, `.cls`): headers, macro/`\\cs_new` defs, variable declarations, and top-level blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def brace_end(start: int, lookahead_brace: bool = True) -> int:
        depth = 0
        seen = False
        for k in range(start, n):
            ln = lines[k]
            j = 0
            while j < len(ln):
                ch = ln[j]
                if ch == "\\" and j + 1 < len(ln):
                    j += 2
                    continue
                if ch == "%":
                    break
                if ch == "{":
                    depth += 1
                    seen = True
                elif ch == "}" and depth > 0:
                    depth -= 1
                j += 1
            if seen and depth == 0:
                # Look ahead 1 line if a multi-argument LaTeX/expl3 def continues with `{` on next line
                if lookahead_brace and k + 1 < n and lines[k + 1].lstrip().startswith("{"):
                    continue
                return k
            if not seen:
                if lookahead_brace and k == start and k + 1 < n and lines[k + 1].lstrip().startswith("{"):
                    continue
                return k
        return n - 1

    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("%"):
            i += 1
            continue

        if _STY_HDR_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("%",))
            en = brace_end(i, lookahead_brace=True)
            j = en + 1
            while j < n:
                js = lines[j].strip()
                if not js or js.startswith("%"):
                    j += 1
                    continue
                if _STY_HDR_RX.match(lines[j]):
                    en = brace_end(j, lookahead_brace=True)
                    j = en + 1
                    continue
                break
            events.append(_mk(lines, path, st, en, "imports", unique("pkg_header", st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue

        md = _STY_DEF_RX.match(ln)
        if md:
            st = _attach_prefix_doc(lines, i, floor, ("%",))
            en = brace_end(i, lookahead_brace=True)
            name = (md.group(1) or md.group(2) or md.group(3) or "macro").strip()
            clean = re.sub(r"[^A-Za-z0-9_@.:-]+", "_", name).strip("_")[:42] or "macro"
            events.append(_mk(lines, path, st, en, "func", unique(clean, st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue

        if _STY_VAR_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("%",))
            en = brace_end(i, lookahead_brace=True)
            j = en + 1
            while j < n and (en - st) < 80:
                js = lines[j].strip()
                if not js or js.startswith("%"):
                    j += 1
                    continue
                if _STY_VAR_RX.match(lines[j]):
                    en = brace_end(j, lookahead_brace=True)
                    j = en + 1
                    continue
                break
            events.append(_mk(lines, path, st, en, "const", unique("tex_vars", st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue

        # Top-level col-0 macro call / conditional block (`\IfPDFManagementActiveF { ... }`, `\pgfkeys { ... }`)
        if not ln[0].isspace() and ln.startswith("\\"):
            st = _attach_prefix_doc(lines, i, floor, ("%",))
            en = brace_end(i, lookahead_brace=True)
            # Coalesce consecutive short col-0 commands (<=80L)
            if en == i:
                j = i + 1
                while j < n and (en - st) < 80:
                    js = lines[j].strip()
                    if not js or js.startswith("%"):
                        j += 1
                        continue
                    if not lines[j][0].isspace() and lines[j].startswith("\\") and not _STY_HDR_RX.match(lines[j]) and not _STY_DEF_RX.match(lines[j]) and not _STY_VAR_RX.match(lines[j]):
                        j_en = brace_end(j, lookahead_brace=False)
                        if j_en == j:
                            en = j
                            j += 1
                            continue
                    break
            mcmd = re.match(r"^\\([A-Za-z@_:]+)", ln)
            cname = mcmd.group(1)[:36] if mcmd else "tex_block"
            events.append(_mk(lines, path, st, en, "func" if en > i else "const", unique(cname, st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue

        i += 1

    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 5. TPTP Automated Theorem Proving (.tptp, .ax)
# =============================================================================

_TPTP_INC_RX = re.compile(r"^\s*include\s*\(")
_TPTP_FORM_RX = re.compile(r"^\s*(fof|cnf|tff|thf|tcf|tpi)\s*\(\s*([A-Za-z0-9_']+)\s*,\s*([A-Za-z0-9_-]+)")


def extract_tptp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """TPTP Theorem Prover (`.tptp`, `.ax`): `include(...)` directives and `fof`/`cnf`/`tff`/`thf` annotated formulas."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def form_end(start: int) -> int:
        depth = 0
        seen = False
        for k in range(start, n):
            code = lines[k].split("%", 1)[0]
            for ch in code:
                if ch == "(":
                    depth += 1
                    seen = True
                elif ch == ")" and depth > 0:
                    depth -= 1
            if seen and depth == 0 and "." in code:
                return k
        return n - 1

    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("%") or s.startswith("/*"):
            i += 1
            continue
        if _TPTP_INC_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("%",))
            en = form_end(i)
            j = en + 1
            while j < n and (not lines[j].strip() or _TPTP_INC_RX.match(lines[j])):
                if _TPTP_INC_RX.match(lines[j]):
                    en = form_end(j)
                j += 1
            events.append(_mk(lines, path, st, en, "imports", unique("tptp_includes", st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue
        mf = _TPTP_FORM_RX.match(ln)
        if mf:
            st = _attach_prefix_doc(lines, i, floor, ("%",))
            en = form_end(i)
            lang, fname, role = mf.group(1), mf.group(2).strip("'"), mf.group(3)
            kind = "func" if role in ("conjecture", "negated_conjecture", "theorem") else "const"
            events.append(_mk(lines, path, st, en, kind, unique(f"{lang}:{fname[:36]}", st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue
        i += 1

    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)
