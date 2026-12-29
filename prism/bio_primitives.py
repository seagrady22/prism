"""Zero-dependency Bio-Inspired Prism Primitives (`prism.bio_primitives`).

Six empirically derived primitives borrowed from DNA -> mRNA -> Protein folding
and implemented in 100% pure Python stdlib (zero external runtime deps):

  1. Stop-Brake Survival Gate ("Moderna Trap" Guard):
     Ensures aggressive compression never silently deletes hard invariants,
     assertions, early-return guards, or prompt STOP conditions.
  2. 3-Slot Blast-Radius Slew ("Slot-2 Oil-vs-Water vs. Slot-3 Wobble"):
     Separates low-blast cosmetic wobble (Slot 3) from high-blast polarity/
     boundary switches (Slot 2: <= vs <, True vs False, +/-, allow vs deny,
     None guards, ABI/lock boundaries) in code symbols and git diffs.
  3. Blind Co-Occurrence Graph Laplacian (Zero-Dictionary H-13 Fix):
     Uses Prism's pure-stdlib `solve_laplacian_modes()` over local token
     co-occurrence graphs to separate structural boundary walls from domain
     payload entities in ANY language (EN, Latin, Japanese/Kanji, DSLs).
  4. 3D Call-Contact Hermitian Matrix & Blind Fiedler "Active-Site Scissors":
     Computes Prism's 12x12 Hermitian purity over non-local long-range call
     contacts (not flat 1D line order) and pinpoints Fiedler zero-crossing
     hinge functions bridging two halves of a codebase.
  5. Git-History Evolutionary Mid/Side ("Heme Core" vs. "Outer Shell"):
     Combines recent git commit churn with call fan-in to identify immutable
     load-bearing Heme Core files vs. high-churn Outer Shell feature surfaces.
  6. Splice-Before-Scan Demuxer ("Mitochondrial Phase Cancellation" Fix):
     Demuxes interleaved multi-worker logs (e.g. pytest-xdist `[gwN]`, service
     prefixes) and mixed polyglot source files (embedded SQL/HTML/template
     introns vs. code exons) before compression or spectral analysis.
"""
from __future__ import annotations

import argparse
import ast
import io
import json
import math
import re
import subprocess
import sys
import tokenize
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any, Mapping, Sequence

from prism._safe_io import GIT_PLAIN_NAMES, _utf8_output, _utf8_stdio, ends_quietly, git_problem, read_text_file
from prism.eidophone import (
    blind_laplacian_poles,
    find_fiedler_hinge_scissors,
    tokenize_unicode_morphemes,
)
from prism.recursive import POLES_12, _POLE_INDEX, classify_pole, hermitian_purity
from prism.skeleton import (
    CompressedEvent,
    CompressedSkeleton,
    SkeletonEvent,
    estimate_tokens,
    event_mode_tokens,
    extract_call_edges,
    header_tokens_by_band,
    split_source_lines,
)

__all__ = [
    # 1. Stop-Brake Survival Gate
    "extract_stop_brakes",
    "audit_stop_brake_survival",
    "apply_stop_brake_pinning",
    # 2. 3-Slot Blast-Radius Slew
    "classify_line_blast_slot",
    "score_diff_blast_radius",
    # 3. Blind Co-Occurrence Laplacian (H-13)
    "tokenize_unicode_morphemes",
    "blind_laplacian_poles",
    # 4. 3D Contact Hermitian & Fiedler Hinge Scissors
    "compute_3d_contact_12x12",
    "find_fiedler_hinge_scissors",
    # 5. Git Evolutionary Mid/Side (Heme Core vs Outer Shell)
    "compute_git_evolutionary_ms",
    "check_diff_touches_heme_core",
    # 6. Splice-Before-Scan Demuxer
    "splice_interleaved_log",
    "splice_mixed_source",
]


# ===========================================================================
# 1. STOP-BRAKE SURVIVAL GATE ("Moderna Trap" Guard)
# ===========================================================================

_CODE_BRAKE_RX = re.compile(
    r"(?:^\s*(?:assert\b|raise\b|throw\b|panic!|unreachable!|static_assert\b|require\s*\()|"
    r"^\s*if\b[^#\n]{1,120}:\s*(?:return\b|raise\b|continue\b|break\b)|"
    r"^\s*if\s*\([^)\n]{1,120}\)\s*(?:return\b|throw\b|continue\b|break\b)|"
    r"\b(?:fail_closed|hard_refuse|must_not|invariant|boundary_check|overflow)\b|"
    r"==\s*(?:None|null|nullptr|0)\b|\bis\s+None\b|\bis\s+not\s+None\b)",
    re.IGNORECASE,
)

_PROSE_BRAKE_RX = re.compile(
    r"(?:\b(?:never|must\s+not|do\s+not|don't|cannot|can't|forbid(?:den)?|prohibit(?:ed)?|"
    r"refuse|fail[- ]closed|strictly|must\s+remain|unchanged|preserve\s+(?:every|all|existing)|"
    r"restrict\s+(?:edits?|changes?)\s+to|only\s+(?:edit|touch|modify|change)|"
    r"done\s+when|invariant(?:s)?|without\s+breaking|zero\s+(?:deps|dependencies|bypass))\b|"
    r"(?:<=|>=|<|>|!=|==)\s*\d+)",
    re.IGNORECASE,
)

_STOP_NORM_WS_RX = re.compile(r"\s+")
_BRAKE_TOKEN_RX = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}|<=|>=|!=|==|\d+")


_BRAKE_GLUE: frozenset[str] = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "into", "are", "was", "were",
    "every", "all", "any", "your", "our", "its", "can", "will", "should", "must",
})


def _brake_signature_tokens(line: str) -> set[str]:
    toks = {t.lower() for t in _BRAKE_TOKEN_RX.findall(line)}
    meaningful = {t for t in toks if t not in _BRAKE_GLUE}
    return meaningful or toks


def _detect_brake_mode(text: str) -> str:
    code_hits = len(re.findall(r"(?:^|\n)\s*(?:def |class |func |fn |return |import |#include )", text))
    return "code" if code_hits >= 2 else "prose"


def extract_stop_brakes(text: str, *, mode: str = "auto") -> list[dict[str, Any]]:
    """Extract hard STOP-brake lines (guards, assertions, boundary invariants) from code or prose."""
    if not text:
        return []
    resolved = _detect_brake_mode(text) if mode == "auto" else mode
    rx = _CODE_BRAKE_RX if resolved == "code" else _PROSE_BRAKE_RX
    brakes: list[dict[str, Any]] = []
    for lineno, raw_ln in enumerate(split_source_lines(text), start=1):
        stripped = raw_ln.strip()
        if not stripped or len(stripped) < 4:
            continue
        if resolved == "code" and stripped.startswith(("#", "//", "/*", "*")):
            # Still allow explicit invariant/NEVER comments in code
            if not _PROSE_BRAKE_RX.search(stripped):
                continue
        m = rx.search(stripped)
        if not m:
            continue
        norm = _STOP_NORM_WS_RX.sub(" ", stripped)
        brakes.append(
            {
                "line": lineno,
                "trigger": m.group(0).strip()[:40],
                "text": stripped[:160],
                "norm": norm,
            }
        )
    return brakes


def audit_stop_brake_survival(
    raw_text: str,
    compressed_text: str,
    *,
    mode: str = "auto",
    min_survival_pct: float = 80.0,
) -> dict[str, Any]:
    """Measure what % of hard STOP-brakes in `raw_text` survived into `compressed_text`.

    Mirrors the Moderna mRNA-1273 finding (GC3=95.4% compression accidentally deleting
    98.6% of -1/+2 off-frame STOP brakes): flags over-compression that drops guard rails.
    """
    resolved = _detect_brake_mode(raw_text) if mode == "auto" else mode
    raw_brakes = extract_stop_brakes(raw_text, mode=resolved)
    if not raw_brakes:
        return {
            "mode": resolved,
            "raw_brakes": 0,
            "survived_brakes": 0,
            "dropped_brakes": 0,
            "survival_pct": 100.0,
            "watchdog_alert": False,
            "dropped_lines": [],
        }

    def _is_valid_python_line(st: str) -> bool:
        """Return True iff `st` parses as valid Python (so `//` is floor-div, never a C/JS comment)."""
        cands = [st]
        if st.startswith("elif "):
            cands.append("if " + st[5:])
        if st.endswith(":"):
            cands.extend(c + " pass" for c in list(cands))
        for cand in cands:
            for wrapped in (cand, f"async def _f():\n    for _ in ():\n        {cand}\n"):
                try:
                    ast.parse(wrapped)
                    return True
                except (SyntaxError, ValueError, RecursionError):
                    continue
        return False

    def _strip_code_comment(line: str) -> str:
        """Strip trailing `#` or C-style `//` and `/* ... */` comments outside strings, preserving Python `//` floor-div via `ast.parse`."""
        st = line.lstrip()
        if st.startswith(("#", "//")):
            return st if _PROSE_BRAKE_RX.search(st) else ""
        is_py_line = ("//" in st) and _is_valid_python_line(st)
        buf: list[str] = []
        quote: str | None = None
        escaped = False
        i_ch = 0
        n_ch = len(line)
        while i_ch < n_ch:
            ch = line[i_ch]
            if quote is not None:
                buf.append(ch)
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == quote:
                    quote = None
                i_ch += 1
                continue
            if ch in ("'", '"', "`"):
                quote = ch
                buf.append(ch)
                i_ch += 1
                continue
            if ch == "#":
                break
            if not is_py_line and ch == "/" and i_ch + 1 < n_ch:
                nxt = line[i_ch + 1]
                if nxt == "/":
                    break
                if nxt == "*":
                    end_blk = line.find("*/", i_ch + 2)
                    if end_blk < 0:
                        break
                    buf.append(" ")
                    i_ch = end_blk + 2
                    continue
            buf.append(ch)
            i_ch += 1
        cleaned_out = "".join(buf).strip()
        if not cleaned_out and st.startswith("/*") and _PROSE_BRAKE_RX.search(st):
            return st
        return cleaned_out

    def _split_code_slots(line: str) -> list[str]:
        """Split a code line on `;` outside strings/comments, stripping non-invariant comments."""
        cleaned = _strip_code_comment(line)
        if not cleaned:
            return []
        if cleaned.startswith(("#", "//", "/*")):
            return [cleaned]
        slots: list[str] = []
        buf: list[str] = []
        quote: str | None = None
        escaped = False
        i_ch = 0
        n_ch = len(cleaned)
        while i_ch < n_ch:
            ch = cleaned[i_ch]
            if quote is not None:
                buf.append(ch)
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == quote:
                    quote = None
                i_ch += 1
                continue
            if ch in ("'", '"', "`"):
                quote = ch
                buf.append(ch)
                i_ch += 1
                continue
            if ch == ";":
                part = "".join(buf).strip()
                if part:
                    slots.append(part)
                buf = []
                i_ch += 1
                continue
            buf.append(ch)
            i_ch += 1
        tail = "".join(buf).strip()
        if tail:
            slots.append(tail)
        return slots

    def _contains_bounded(needle: str, haystack: str) -> bool:
        """Substring match respecting identifier/number word boundaries at word-char edges."""
        if not needle or len(needle) > len(haystack):
            return False
        need_l = needle[0].isalnum() or needle[0] == "_"
        need_r = needle[-1].isalnum() or needle[-1] == "_"
        pos = haystack.find(needle)
        while pos >= 0:
            ok_l = not need_l or pos == 0 or not (haystack[pos - 1].isalnum() or haystack[pos - 1] == "_")
            end = pos + len(needle)
            ok_r = not need_r or end == len(haystack) or not (haystack[end].isalnum() or haystack[end] == "_")
            if ok_l and ok_r:
                return True
            pos = haystack.find(needle, pos + 1)
        return False

    def _max_bipartite_match_grouped(
        left_groups: Sequence[tuple[Any, list[int]]],
        right_groups: Sequence[tuple[Any, int]],
        edge_fn: Any,
    ) -> list[int]:
        """Iterative Dinic max-flow over multiplicity-grouped bipartite graph (zero recursion, O(E sqrt V))."""
        n_l = len(left_groups)
        n_r = len(right_groups)
        if not n_l or not n_r:
            return []
        src = 0
        snk = 1 + n_l + n_r
        n_nodes = snk + 1
        graph: list[list[list[int]]] = [[] for _ in range(n_nodes)]

        def _add_edge(u: int, v: int, cap: int) -> int:
            fwd_i = len(graph[u])
            rev_i = len(graph[v])
            graph[u].append([v, cap, rev_i])
            graph[v].append([u, 0, fwd_i])
            return fwd_i

        src_edges: list[int] = []
        for i, (_, l_idxs) in enumerate(left_groups):
            src_edges.append(_add_edge(src, 1 + i, len(l_idxs)))
        for j, (_, r_cap) in enumerate(right_groups):
            _add_edge(1 + n_l + j, snk, r_cap)
        for i, (key_l, l_idxs) in enumerate(left_groups):
            l_cap = len(l_idxs)
            u_node = 1 + i
            for j, (key_r, r_cap) in enumerate(right_groups):
                if edge_fn(key_l, key_r):
                    _add_edge(u_node, 1 + n_l + j, min(l_cap, r_cap))

        while True:
            level = [-1] * n_nodes
            level[src] = 0
            q: deque[int] = deque([src])
            while q:
                u = q.popleft()
                if u == snk:
                    continue
                lu = level[u] + 1
                for v, cap, _ in graph[u]:
                    if cap > 0 and level[v] < 0:
                        level[v] = lu
                        q.append(v)
            if level[snk] < 0:
                break
            ptr = [0] * n_nodes
            path_u: list[int] = [src]
            path_e: list[int] = []
            while path_u:
                u = path_u[-1]
                if u == snk:
                    bottleneck = 10**9
                    for pu, pe in zip(path_u[:-1], path_e):
                        c = graph[pu][pe][1]
                        if c < bottleneck:
                            bottleneck = c
                    rewind_idx = len(path_e)
                    for idx_p, (pu, pe) in enumerate(zip(path_u[:-1], path_e)):
                        edge = graph[pu][pe]
                        edge[1] -= bottleneck
                        graph[edge[0]][edge[2]][1] += bottleneck
                        if edge[1] == 0 and idx_p < rewind_idx:
                            rewind_idx = idx_p
                    del path_u[rewind_idx + 1 :]
                    del path_e[rewind_idx:]
                    continue
                adj_u = graph[u]
                advanced = False
                while ptr[u] < len(adj_u):
                    ei = ptr[u]
                    v, cap, _ = adj_u[ei]
                    if cap > 0 and level[v] == level[u] + 1:
                        path_e.append(ei)
                        path_u.append(v)
                        advanced = True
                        break
                    ptr[u] += 1
                if not advanced:
                    level[u] = -1
                    path_u.pop()
                    if path_e:
                        path_e.pop()

        matched_ids: list[int] = []
        for i, (_, l_idxs) in enumerate(left_groups):
            used_flow = len(l_idxs) - graph[src][src_edges[i]][1]
            if used_flow > 0:
                matched_ids.extend(l_idxs[:used_flow])
        return matched_ids

    n_br = len(raw_brakes)
    matched = [False] * n_br
    if resolved == "code":
        comp_lines_raw = [ln.strip() for ln in split_source_lines(compressed_text) if ln.strip()]
        comp_lines_clean = [_strip_code_comment(ln) for ln in comp_lines_raw]
        exact_raw_q: dict[str, deque[int]] = defaultdict(deque)
        exact_clean_q: dict[str, deque[int]] = defaultdict(deque)
        for idx_l, (rln, cln) in enumerate(zip(comp_lines_raw, comp_lines_clean)):
            exact_raw_q[_STOP_NORM_WS_RX.sub(" ", rln).strip().lower()].append(idx_l)
            if cln:
                exact_clean_q[_STOP_NORM_WS_RX.sub(" ", cln).strip().lower()].append(idx_l)

        used_lines: set[int] = set()
        # Pass 0: strict 1-to-1 full-line exact equality BEFORE `;` splitting (no dual-indexing!)
        for idx_b, br in enumerate(raw_brakes):
            needle = br["norm"].lower()
            rq = exact_raw_q.get(needle)
            while rq and rq[0] in used_lines:
                rq.popleft()
            if rq:
                used_lines.add(rq.popleft())
                matched[idx_b] = True
        for idx_b, br in enumerate(raw_brakes):
            if matched[idx_b]:
                continue
            needle = br["norm"].lower()
            cq = exact_clean_q.get(needle)
            while cq and cq[0] in used_lines:
                cq.popleft()
            if cq:
                used_lines.add(cq.popleft())
                matched[idx_b] = True

        # Split unconsumed lines into `;`-separated statement slots while tracking line provenance
        unconsumed_line_slots: list[list[tuple[str, frozenset[str], bool]]] = []
        for idx_l, ln in enumerate(comp_lines_raw):
            if idx_l in used_lines:
                continue
            l_slots = _split_code_slots(ln)
            if l_slots:
                unconsumed_line_slots.append(
                    [
                        (_STOP_NORM_WS_RX.sub(" ", s).strip().lower(), frozenset(_brake_signature_tokens(s)), False)
                        for s in l_slots
                    ]
                )

        def _slot_matches(needle_s: str, sig_s: frozenset[str], cnorm_s: str, ctoks_s: frozenset[str]) -> bool:
            if needle_s == cnorm_s or _contains_bounded(needle_s, cnorm_s):
                return True
            stripped_n = needle_s.rstrip(";").strip()
            if stripped_n and stripped_n != needle_s and (stripped_n == cnorm_s or _contains_bounded(stripped_n, cnorm_s)):
                return True
            return len(sig_s) >= 2 and (len(sig_s & ctoks_s) / len(sig_s)) >= 0.70

        # Pass 0b: match multi-statement raw brakes (`>= 2` `;`-separated slots) against contiguous slot slices
        # Exact contiguous slot matches run first so non-exact matches never steal an exact sibling's slice.
        multi_brakes: list[tuple[int, list[tuple[str, frozenset[str]]]]] = []
        for idx_b, br in enumerate(raw_brakes):
            if matched[idx_b]:
                continue
            b_parts = _split_code_slots(br["text"])
            if len(b_parts) >= 2:
                multi_brakes.append(
                    (
                        idx_b,
                        [
                            (_STOP_NORM_WS_RX.sub(" ", p).strip().lower(), frozenset(_brake_signature_tokens(p)))
                            for p in b_parts
                        ],
                    )
                )
        for exact_only in (True, False):
            for idx_b, b_seq in sorted(multi_brakes, key=lambda x: -len(x[1])):
                if matched[idx_b]:
                    continue
                k_len = len(b_seq)
                found_multi = False
                for line_rec in unconsumed_line_slots:
                    n_ls = len(line_rec)
                    if n_ls < k_len:
                        continue
                    for start_s in range(n_ls - k_len + 1):
                        if any(line_rec[start_s + off][2] for off in range(k_len)):
                            continue
                        ok_slice = (
                            all(b_seq[off][0] == line_rec[start_s + off][0] for off in range(k_len))
                            if exact_only
                            else all(
                                _slot_matches(
                                    b_seq[off][0], b_seq[off][1], line_rec[start_s + off][0], line_rec[start_s + off][1]
                                )
                                for off in range(k_len)
                            )
                        )
                        if ok_slice:
                            for off in range(k_len):
                                cn, ct, _ = line_rec[start_s + off]
                                line_rec[start_s + off] = (cn, ct, True)
                            matched[idx_b] = True
                            found_multi = True
                            break
                    if found_multi:
                        break

        comp_norm_slots: list[str] = []
        comp_tok_slots: list[frozenset[str]] = []
        for line_rec in unconsumed_line_slots:
            for cn, ct, is_used in line_rec:
                if not is_used:
                    comp_norm_slots.append(cn)
                    comp_tok_slots.append(ct)

        slot_exact_q: dict[str, deque[int]] = defaultdict(deque)
        for s_i, cnorm in enumerate(comp_norm_slots):
            slot_exact_q[cnorm].append(s_i)

        used_slots: set[int] = set()
        # Pass 1: O(N) exact full-slot matches
        for idx_b, br in enumerate(raw_brakes):
            if matched[idx_b]:
                continue
            sq = slot_exact_q.get(br["norm"].lower())
            while sq and sq[0] in used_slots:
                sq.popleft()
            if sq:
                used_slots.add(sq.popleft())
                matched[idx_b] = True

        # Pass 2: ONE unified order-independent iterative Dinic matcher for contained-substring + >=70% fuzzy edges
        rem_b = [k for k in range(n_br) if not matched[k]]
        rem_s = [i for i in range(len(comp_norm_slots)) if i not in used_slots]
        if rem_b and rem_s:
            l_grouped: dict[tuple[str, frozenset[str]], list[int]] = defaultdict(list)
            for idx_b in rem_b:
                l_key = (raw_brakes[idx_b]["norm"].lower(), frozenset(_brake_signature_tokens(raw_brakes[idx_b]["text"])))
                l_grouped[l_key].append(idx_b)
            r_grouped: Counter[tuple[str, frozenset[str]]] = Counter()
            for s_i in rem_s:
                r_grouped[(comp_norm_slots[s_i], comp_tok_slots[s_i])] += 1

            def _code_edge(kl: tuple[str, frozenset[str]], kr: tuple[str, frozenset[str]]) -> bool:
                return _slot_matches(kl[0], kl[1], kr[0], kr[1])

            for m_idx in _max_bipartite_match_grouped(list(l_grouped.items()), list(r_grouped.items()), _code_edge):
                matched[m_idx] = True
    else:
        # Prose mode: preserve blank-line and list-item boundaries while allowing wrapped continuations,
        # consume exact wrapped spans (longest first), then iterative order-independent bipartite fuzzy match.
        _list_item_rx = re.compile(r"^\s*(?:[-*•+]|\d+[.)]|#+)\s+")
        para_parts: list[str] = []
        cur_para: list[str] = []
        for raw_ln in split_source_lines(compressed_text):
            st = raw_ln.strip()
            if not st:
                if cur_para:
                    para_parts.append(" ".join(cur_para))
                    cur_para = []
                continue
            if _list_item_rx.match(raw_ln) and cur_para:
                para_parts.append(" ".join(cur_para))
                cur_para = [st]
            else:
                cur_para.append(st)
        if cur_para:
            para_parts.append(" ".join(cur_para))
        rem_flat = "\x00".join(_STOP_NORM_WS_RX.sub(" ", p).lower() for p in para_parts)
        for idx_b in sorted(range(n_br), key=lambda k: -len(raw_brakes[k]["norm"])):
            needle = raw_brakes[idx_b]["norm"].lower()
            pos = rem_flat.find(needle)
            if pos >= 0:
                rem_flat = rem_flat[:pos] + "\x00" + rem_flat[pos + len(needle) :]
                matched[idx_b] = True
        rem_clauses: list[frozenset[str]] = []
        for seg in rem_flat.split("\x00"):
            for clause in re.split(r"(?<=[.!?;])\s+", seg.strip()):
                c_s = clause.strip()
                if c_s:
                    rem_clauses.append(frozenset(_brake_signature_tokens(c_s)))
        rem_bp = [k for k in range(n_br) if not matched[k]]
        if rem_bp and rem_clauses:
            lp_grouped: dict[frozenset[str], list[int]] = defaultdict(list)
            for idx_b in rem_bp:
                sig = frozenset(_brake_signature_tokens(raw_brakes[idx_b]["text"]))
                if len(sig) >= 2:
                    lp_grouped[sig].append(idx_b)
            rp_grouped: Counter[frozenset[str]] = Counter(rem_clauses)
            if lp_grouped:
                for m_idx in _max_bipartite_match_grouped(
                    list(lp_grouped.items()),
                    list(rp_grouped.items()),
                    lambda sl, sr: (len(sl & sr) / len(sl)) >= 0.70,
                ):
                    matched[m_idx] = True

    survived: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    for idx_b, br in enumerate(raw_brakes):
        if matched[idx_b]:
            survived.append(br)
        else:
            dropped.append({"line": br["line"], "trigger": br["trigger"], "text": br["text"]})

    total = len(raw_brakes)
    surv_pct = round(100.0 * len(survived) / total, 1)
    return {
        "mode": resolved,
        "raw_brakes": total,
        "survived_brakes": len(survived),
        "dropped_brakes": len(dropped),
        "survival_pct": surv_pct,
        "watchdog_alert": surv_pct < min_survival_pct and len(dropped) > 0,
        "dropped_lines": dropped[:12],
    }


def apply_stop_brake_pinning(
    comp: CompressedSkeleton,
    sources_by_path: Mapping[str, str],
    *,
    max_pins: int = 5,
    max_pin_tokens: int = 220,
    headroom_tokens: int | None = None,
    amortize_paths: bool = False,
) -> tuple[CompressedSkeleton, dict[str, Any]]:
    """Promote brake-dense stubbed/addr code events (within headroom) & report brake survival.

    When tight compression collapses a guard-heavy symbol to `[addr]`/`[stub]`, this gate
    promotes compact brake-bearing spans (or emits exact dropped brake signatures so the
    agent still sees every `assert`/`raise`/early-return wall).
    """
    if not comp.events:
        return comp, {
            "raw_brakes": 0,
            "survived_brakes": 0,
            "pinned_events": [],
            "survival_pct": 100.0,
            "dropped_brake_snippets": [],
        }

    lines_cache = {p: split_source_lines(src) for p, src in sources_by_path.items()}
    items = list(comp.events)
    candidates: list[tuple[int, int, list[dict[str, Any]]]] = []
    total_raw_brakes = 0
    survived_brakes = 0

    for idx, ce in enumerate(items):
        ev = ce.event
        if ev.kind not in ("func", "async_func", "method", "class", "block"):
            continue
        src_lines = lines_cache.get(ev.path, ())
        if not src_lines:
            continue
        body = "\n".join(src_lines[max(0, ev.start_line - 1) : min(len(src_lines), ev.end_line)])
        brakes = extract_stop_brakes(body, mode="code")
        if not brakes:
            continue
        total_raw_brakes += len(brakes)
        if ce.mode == "full":
            survived_brakes += len(brakes)
        else:
            # Count ONLY brakes whose normalized text survives inside `ev.signature` (multiset-exact)
            if ce.mode == "stub" and ev.signature:
                sig_counts = Counter(sb["norm"].lower() for sb in extract_stop_brakes(ev.signature, mode="code"))
                sig_hits = 0
                for b in brakes:
                    nk = b["norm"].lower()
                    if sig_counts[nk] > 0:
                        sig_counts[nk] -= 1
                        sig_hits += 1
            else:
                sig_hits = 0
            survived_brakes += sig_hits
            missing = len(brakes) - sig_hits
            if missing > 0 and ce.reason != "synergy_duck":
                candidates.append((idx, missing, brakes))

    # Promote most brake-dense compact symbols first while staying inside headroom
    candidates.sort(key=lambda r: (-r[1], items[r[0]].event.raw_tokens, items[r[0]].event.event_id))
    pinned_ids: list[str] = []
    added_tok = 0
    remaining_dropped: list[dict[str, Any]] = []

    for idx, missing, brakes in candidates:
        ce = items[idx]
        ev = ce.event
        full_t = event_mode_tokens(ev, "full", amortize_paths=True) if amortize_paths else ev.raw_tokens
        delta = max(0, full_t - ce.tokens_used)
        can_promote = (
            len(pinned_ids) < max_pins
            and ev.raw_tokens <= max_pin_tokens
            and (headroom_tokens is None or (added_tok + delta) <= headroom_tokens)
        )
        if can_promote:
            items[idx] = CompressedEvent(ev, "full", full_t, "stop_brake_pin")
            pinned_ids.append(ev.event_id)
            added_tok += delta
            survived_brakes += missing
        else:
            for b in brakes[:2]:
                remaining_dropped.append(
                    {
                        "event_id": ev.event_id,
                        "line": ev.start_line + b["line"] - 1,
                        "text": b["text"][:100],
                    }
                )

    if pinned_ids:
        raw_by_b: dict[str, int] = {}
        comp_by_b = header_tokens_by_band(items, amortize_paths=amortize_paths)
        for ce in items:
            raw_by_b[ce.event.band] = raw_by_b.get(ce.event.band, 0) + ce.event.raw_tokens
            comp_by_b[ce.event.band] = comp_by_b.get(ce.event.band, 0) + ce.tokens_used
        comp_tot = sum(comp_by_b.values())
        raw_tot = comp.raw_total_tokens
        comp = CompressedSkeleton(
            events=tuple(items),
            raw_total_tokens=raw_tot,
            compressed_total_tokens=comp_tot,
            compression_ratio=round(raw_tot / max(1, comp_tot), 2),
            per_band_raw=raw_by_b,
            per_band_compressed=comp_by_b,
            sidechain_active=comp.sidechain_active,
        )

    surv_pct = round(100.0 * survived_brakes / max(1, total_raw_brakes), 1) if total_raw_brakes else 100.0
    return comp, {
        "raw_brakes": total_raw_brakes,
        "survived_brakes": survived_brakes,
        "survival_pct": surv_pct,
        "pinned_events": pinned_ids,
        "added_tokens": added_tok,
        "dropped_brake_snippets": remaining_dropped[:8],
    }


# ===========================================================================
# 2. 3-SLOT BLAST-RADIUS SLEW ("Slot-2 Oil-vs-Water vs. Slot-3 Wobble")
# ===========================================================================

_SLOT3_WOBBLE_RX = re.compile(
    r"^(?:#|//|/\*|\*|--|\"\"\"|'''|logging\.|logger\.|log\.|print\s*\(|console\.log\s*\()"
)

_SLOT2_POLARITY_RX = re.compile(
    r"(?:<=|>=|!=|==|\b(?:assert|raise|throw|return|not|and|or|True|False|None|null|nullptr|"
    r"allow|deny|block|reject|permit|grant|revoke|debit|credit|signed|unsigned|"
    r"async|await|lock|mutex|atomic|unsafe|volatile|extern|readonly|const|final)\b|"
    r"(?<![A-Za-z0-9_])(?:<|>)(?!=))"
)

_SLOT1_STRUCT_RX = re.compile(
    r"\b(?:def|class|if|elif|else|for|while|try|except|finally|with|match|case|switch|"
    r"import|from|struct|enum|interface|type|fn|func|pub|private|public)\b"
)

_CMP_OP_RX = re.compile(r"<=|>=|!=|==|<|>")
_SIGN_OP_RX = re.compile(r"(?<!\w)[+\-](?=\s*[\w(])")
_BOOL_POLAR_WORDS: tuple[tuple[str, str], ...] = (
    ("true", "false"),
    ("allow", "deny"),
    ("permit", "reject"),
    ("grant", "revoke"),
    ("debit", "credit"),
    ("enable", "disable"),
    ("enabled", "disabled"),
    ("include", "exclude"),
    ("and", "or"),
    ("is none", "is not none"),
    ("== none", "!= none"),
    ("== null", "!= null"),
    ("min(", "max("),
    ("floor(", "ceil("),
)
_NUM_CONST_RX = re.compile(r"(?<![A-Za-z0-9_])-?\d+(?:\.\d+)?(?![A-Za-z0-9_])")


def classify_line_blast_slot(line: str) -> tuple[int, list[str]]:
    """Classify a single line into genetic-code-inspired blast slots:
      - Slot 2 (Polarity Switch / 'Oil-vs-Water'): comparison bounds, signs, auth/null polarity, ABI/guards.
      - Slot 1 (Structural): control flow, calls, bindings.
      - Slot 3 (Wobble): blank, comments, docstrings, debug logging, pure formatting.
    """
    s = line.strip()
    if not s or _SLOT3_WOBBLE_RX.match(s):
        return 3, ["wobble_comment_or_log"]
    # Pure punctuation/braces/quotes line is formatting wobble
    if not re.search(r"[A-Za-z0-9_<>=!+\-]", s):
        return 3, ["wobble_formatting"]
    hits = sorted({m.group(0) for m in _SLOT2_POLARITY_RX.finditer(s)})
    if hits:
        return 2, hits[:6]
    if _SLOT1_STRUCT_RX.search(s):
        return 1, ["structural"]
    return 1, ["expression"]


def _line_ident_tokens(line: str) -> set[str]:
    return {t.lower() for t in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", line)}


def _detect_pair_polarity_flip(old_ln: str, new_ln: str, *, single_line_hunk: bool = False) -> list[str]:
    """Detect high-blast 1-token Slot-2 flips ('Sickle Cell' diffs) between removed & added lines."""
    reasons: list[str] = []
    o = old_ln.strip()
    n = new_ln.strip()
    if not o or not n:
        return reasons
    # Never pair a code line against a pure comment/log wobble line
    if _SLOT3_WOBBLE_RX.match(o) or _SLOT3_WOBBLE_RX.match(n):
        return reasons
    # Require shared identifier context in multi-line hunks so shifted insertions never create false flips
    if not single_line_hunk:
        o_ids = _line_ident_tokens(o)
        n_ids = _line_ident_tokens(n)
        if not o_ids or not n_ids:
            return reasons
        jacc = len(o_ids & n_ids) / len(o_ids | n_ids)
        if jacc < 0.30:
            return reasons

    # 1. Comparison boundary flip (< vs <=, == vs !=, > vs >=, < vs >)
    o_cmps = _CMP_OP_RX.findall(o)
    n_cmps = _CMP_OP_RX.findall(n)
    if o_cmps != n_cmps and (o_cmps or n_cmps):
        reasons.append(f"boundary_op_flip({','.join(o_cmps) or 'none'}->{','.join(n_cmps) or 'none'})")

    # 2. Polarity keyword inversion (True<->False, allow<->deny, and<->or, debit<->credit, etc.)
    ol, nl = o.lower(), n.lower()
    for a, b in _BOOL_POLAR_WORDS:
        a_in_o, b_in_o = (a in ol), (b in ol)
        a_in_n, b_in_n = (a in nl), (b in nl)
        if (a_in_o and not b_in_o and b_in_n and not a_in_n) or (b_in_o and not a_in_o and a_in_n and not b_in_n):
            reasons.append(f"polarity_inversion({a}<->{b})")

    # 3. Negation toggle (`not ` or `!` added/removed on guard/condition)
    o_not = len(re.findall(r"\bnot\b|!(?!=)", ol))
    n_not = len(re.findall(r"\bnot\b|!(?!=)", nl))
    if o_not != n_not:
        reasons.append(f"negation_flip({o_not}->{n_not})")

    # 4. Arithmetic sign flip (+ <-> -)
    o_signs = _SIGN_OP_RX.findall(o)
    n_signs = _SIGN_OP_RX.findall(n)
    if o_signs != n_signs and len(o_signs) == len(n_signs) and o_signs:
        reasons.append(f"sign_flip({''.join(o_signs)}->{''.join(n_signs)})")

    # 5. Numeric boundary threshold mutation on a Slot-2 line (e.g. `> 0` -> `> 1`, `<= 100` -> `<= 50`)
    if not reasons and _CMP_OP_RX.search(o) and _CMP_OP_RX.search(n):
        o_nums = _NUM_CONST_RX.findall(o)
        n_nums = _NUM_CONST_RX.findall(n)
        if o_nums != n_nums and (o_nums or n_nums):
            reasons.append(f"threshold_const_change({','.join(o_nums)}->{','.join(n_nums)})")

    return reasons


def score_diff_blast_radius(diff_text: str) -> dict[str, Any]:
    """Score a unified git diff by genetic-code blast slots (Slot 2 / Slot 1 / Slot 3 Wobble).

    Flags single-line Slot-2 polarity switches ('Sickle Cell Alerts': `<=`->`<`, `True`->`False`,
    `allow`->`deny`, dropped `assert`/`raise`/None guard) while measuring harmless Slot-3 wobble.
    """
    cur_file = "<diff>"
    cur_hunk = ""
    slot_counts = {1: 0, 2: 0, 3: 0}
    sickle_alerts: list[dict[str, Any]] = []
    removed_buf: list[str] = []
    added_buf: list[str] = []

    def _flush_block() -> None:
        if not removed_buf and not added_buf:
            return
        single = len(removed_buf) == 1 and len(added_buf) == 1
        # Pair removed lines with best-matching added line in the hunk (prevents shifted-hunk false alarms!)
        used_add: set[int] = set()
        for r_idx, rem in enumerate(removed_buf):
            if not added_buf:
                break
            best_j = -1
            best_sim = -1.0
            r_ids = _line_ident_tokens(rem)
            for a_idx, add in enumerate(added_buf):
                if a_idx in used_add:
                    continue
                if single:
                    best_j, best_sim = a_idx, 1.0
                    break
                a_ids = _line_ident_tokens(add)
                sim = (len(r_ids & a_ids) / len(r_ids | a_ids)) if (r_ids and a_ids) else 0.0
                if sim > best_sim:
                    best_sim = sim
                    best_j = a_idx
            if best_j >= 0 and (single or best_sim >= 0.30):
                used_add.add(best_j)
                flips = _detect_pair_polarity_flip(rem, added_buf[best_j], single_line_hunk=single)
                if flips:
                    sickle_alerts.append(
                        {
                            "file": cur_file,
                            "hunk": cur_hunk,
                            "reasons": flips,
                            "before": rem.strip()[:110],
                            "after": added_buf[best_j].strip()[:110],
                        }
                    )
        # Deleted stop-brake with no replacement brake in added_buf
        added_joined = "\n".join(added_buf)
        for rem in removed_buf:
            if _CODE_BRAKE_RX.search(rem.strip()) and not _CODE_BRAKE_RX.search(added_joined):
                sickle_alerts.append(
                    {
                        "file": cur_file,
                        "hunk": cur_hunk,
                        "reasons": ["deleted_stop_brake"],
                        "before": rem.strip()[:110],
                        "after": "<removed>",
                    }
                )
        removed_buf.clear()
        added_buf.clear()

    for ln in diff_text.splitlines():
        if ln.startswith("diff --git "):
            _flush_block()
            parts = ln.split()
            cur_file = parts[-1][2:] if len(parts) >= 4 and parts[-1].startswith("b/") else parts[-1]
            continue
        if ln.startswith("@@ "):
            _flush_block()
            cur_hunk = ln.split("@@", 2)[1].strip() if ln.count("@@") >= 2 else ln[:40]
            continue
        if ln.startswith(("--- ", "+++ ")):
            continue
        if ln.startswith("-"):
            body = ln[1:]
            slot, _ = classify_line_blast_slot(body)
            slot_counts[slot] += 1
            removed_buf.append(body)
        elif ln.startswith("+"):
            body = ln[1:]
            slot, _ = classify_line_blast_slot(body)
            slot_counts[slot] += 1
            added_buf.append(body)
        else:
            _flush_block()
    _flush_block()

    total_changed = sum(slot_counts.values())
    wobble_pct = round(100.0 * slot_counts[3] / max(1, total_changed), 1)
    slot2_pct = round(100.0 * slot_counts[2] / max(1, total_changed), 1)
    if sickle_alerts:
        risk = "high"
    elif slot_counts[2] > 0:
        risk = "medium"
    else:
        risk = "low"
    return {
        "total_changed_lines": total_changed,
        "slot2_lines": slot_counts[2],
        "slot1_lines": slot_counts[1],
        "slot3_wobble_lines": slot_counts[3],
        "slot2_pct": slot2_pct,
        "wobble_ratio_pct": wobble_pct,
        "sickle_cell_alerts": sickle_alerts[:15],
        "blast_risk": risk,
    }


# ===========================================================================
# 3. BLIND CO-OCCURRENCE GRAPH LAPLACIAN (Canonical home: prism.eidophone)
#    Re-exported here for One Home Per Concept (zero dependency cycles).
# ===========================================================================


# ===========================================================================
# 4. 3D CALL-CONTACT HERMITIAN MATRIX & BLIND FIEDLER "ACTIVE-SITE SCISSORS"
#    (`find_fiedler_hinge_scissors` canonical home: prism.eidophone)
# ===========================================================================

_SIMPLE_TOK_RX = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _dominant_event_pole(ev: SkeletonEvent, body: str) -> int:
    counts: Counter[str] = Counter()
    for tok in _SIMPLE_TOK_RX.findall(body):
        p = classify_pole(tok)
        if p != "ENT":
            counts[p] += 1
    if not counts:
        return _POLE_INDEX["ENT"]
    best_pole = sorted(counts.items(), key=lambda kv: (-kv[1], _POLE_INDEX[kv[0]]))[0][0]
    return _POLE_INDEX[best_pole]


def compute_3d_contact_12x12(
    sources_by_path: Mapping[str, str],
    events_by_path: Mapping[str, Sequence[SkeletonEvent]],
    *,
    min_line_sep: int = 12,
) -> dict[str, Any]:
    """Compute Prism's 12x12 Hermitian Purity over LONG-RANGE 3D call contacts vs. flat 1D order.

    Mirrors our 1MBN/4HHB/2LYZ discovery: flat 1D adjacent transitions dilute signal, whereas
    long-range 3D contacts (cross-file calls or same-file calls spanning > `min_line_sep` lines)
    expose the true structural Hermitian crystal of the folded system.
    """
    all_events: list[SkeletonEvent] = []
    for p in sorted(events_by_path.keys()):
        all_events.extend(events_by_path[p])
    if len(all_events) < 2:
        return {
            "total_contacts": 0,
            "long_range_contacts": 0,
            "cross_file_contacts": 0,
            "purity_3d_pct": 100.0,
            "chirality_3d_pct": 0.0,
            "purity_1d_pct": 100.0,
            "purity_lift_pct": 0.0,
            "top_3d_couplings": [],
        }

    lines_cache = {p: split_source_lines(src) for p, src in sources_by_path.items()}
    ev_by_id = {ev.event_id: ev for ev in all_events}
    ev_pole: dict[str, int] = {}
    for ev in all_events:
        src_lines = lines_cache.get(ev.path, ())
        body = "\n".join(src_lines[max(0, ev.start_line - 1) : min(len(src_lines), ev.end_line)])
        ev_pole[ev.event_id] = _dominant_event_pole(ev, body)

    # 1D flat adjacent transition matrix within each file
    m_1d = [[0.0] * 12 for _ in range(12)]
    for p in sorted(events_by_path.keys()):
        evs = sorted(events_by_path[p], key=lambda e: e.start_line)
        for a, b in zip(evs, evs[1:]):
            m_1d[ev_pole[a.event_id]][ev_pole[b.event_id]] += 1.0

    # 3D folded contact matrix over actual call edges (extract_call_edges)
    edges = extract_call_edges(all_events, sources_by_path)
    m_3d = [[0.0] * 12 for _ in range(12)]
    total_contacts = 0
    long_range = 0
    cross_file = 0
    pair_counts: Counter[tuple[str, str]] = Counter()

    for caller_id, callees in edges.items():
        caller = ev_by_id.get(caller_id)
        if caller is None:
            continue
        p_u = ev_pole[caller_id]
        for callee_id in callees:
            callee = ev_by_id.get(callee_id)
            if callee is None or callee_id == caller_id:
                continue
            total_contacts += 1
            is_cross = caller.path != callee.path
            line_sep = abs(caller.start_line - callee.start_line)
            if is_cross or line_sep > min_line_sep:
                long_range += 1
                if is_cross:
                    cross_file += 1
                p_v = ev_pole[callee_id]
                w = 1.5 if is_cross else 1.0
                m_3d[p_u][p_v] += w
                pair_counts[(POLES_12[p_u], POLES_12[p_v])] += 1

    hp_3d = hermitian_purity(m_3d)
    hp_1d = hermitian_purity(m_1d)
    p3_3d = hp_3d["top3_pct"] if long_range > 0 else hp_1d["top3_pct"]
    return {
        "total_contacts": total_contacts,
        "long_range_contacts": long_range,
        "cross_file_contacts": cross_file,
        "purity_3d_pct": p3_3d,
        "chirality_3d_pct": hp_3d["chirality_pct"] if long_range > 0 else 0.0,
        "purity_1d_pct": hp_1d["top3_pct"],
        "purity_lift_pct": round(p3_3d - hp_1d["top3_pct"], 1),
        "top_3d_couplings": [
            {"from": a, "to": b, "contacts": c} for (a, b), c in pair_counts.most_common(6)
        ],
    }


# ===========================================================================
# 5. GIT-HISTORY EVOLUTIONARY MID/SIDE ("Heme Core" vs. "Outer Shell")
# ===========================================================================

def compute_git_evolutionary_ms(
    repo_root: str | Path,
    paths: Sequence[str],
    *,
    max_commits: int = 80,
    call_fan_in: Mapping[str, int] | None = None,
    timeout_s: float = 10.0,
) -> dict[str, Any]:
    """Classify files into immutable 'Heme Core' (Mid) vs. high-churn 'Outer Shell' (Side).

    Mirrors our 90-Myr Myoglobin result (100% of Heme-pocket residues locked in Mid while
    outer surface residues drifted 4-6x faster): combines pure-stdlib `git log --numstat`
    commit history with structural fan-in to protect load-bearing engines from silent edits.
    """
    root = Path(repo_root)
    norm_paths = [str(Path(p)).replace("\\", "/") for p in paths]
    path_set = set(norm_paths)
    if not norm_paths:
        return {"git_available": False, "commits_scanned": 0, "heme_core": [], "outer_shell": [], "neutral": [], "files": {}}

    churn_commits: Counter[str] = Counter()
    churn_lines: Counter[str] = Counter()
    commits_seen = 0
    git_ok = False
    log_err = ""

    try:
        # Fast O(ms) window depth count over HEAD (never walks diffs)
        rev_proc = subprocess.run(
            ["git", "-C", str(root), "rev-list", f"--max-count={max(1, int(max_commits))}", "--count", "HEAD"],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            check=False,
        )
        if rev_proc.returncode == 0 and rev_proc.stdout.strip().isdigit():
            commits_seen = int(rev_proc.stdout.strip())
            git_ok = True

        # Pathspec-scoped numstat over the last `max_commits` commits (orders of magnitude faster on large repos!)
        # Note: use `HEAD~N..HEAD` when commits_seen == max_commits so `-n` counts repo commits, not filtered commits.
        log_cmd = [*GIT_PLAIN_NAMES, "-C", str(root), "log", "--relative", "--numstat", "--format=COMMIT:%H"]
        if commits_seen > 0:
            rev_list = subprocess.run(
                ["git", "-C", str(root), "rev-list", f"--max-count={max(1, int(max_commits))}", "HEAD"],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_s,
                check=False,
            )
            shas = [s.strip() for s in rev_list.stdout.splitlines() if s.strip()]
            if len(shas) >= 2:
                log_cmd.append(f"{shas[-1]}^..{shas[0]}" if commits_seen < max_commits else f"{shas[-1]}..{shas[0]}")
            else:
                log_cmd.append(f"-n{max(1, int(max_commits))}")
        else:
            log_cmd.append(f"-n{max(1, int(max_commits))}")

        if len(norm_paths) <= 48:
            log_cmd.extend(["--", *norm_paths])

        proc = subprocess.run(
            log_cmd,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            check=False,
        )
        # Fallback if oldest commit has no parent (`^` on root commit)
        if proc.returncode != 0:
            fallback_cmd = [*GIT_PLAIN_NAMES, "-C", str(root), "log", f"-n{max(1, int(max_commits))}", "--relative", "--numstat", "--format=COMMIT:%H"]
            if len(norm_paths) <= 48:
                fallback_cmd.extend(["--", *norm_paths])
            proc = subprocess.run(
                fallback_cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout_s, check=False
            )

        if proc.returncode == 0:
            git_ok = True
            seen_in_log = 0
            for ln in proc.stdout.splitlines():
                if ln.startswith("COMMIT:"):
                    seen_in_log += 1
                    continue
                if "\t" not in ln:
                    continue
                parts = ln.split("\t", 2)
                if len(parts) != 3:
                    continue
                add_s, del_s, rel = parts
                rel_norm = rel.strip().replace("\\", "/")
                if rel_norm in path_set:
                    churn_commits[rel_norm] += 1
                    adds = int(add_s) if add_s.isdigit() else 0
                    dels = int(del_s) if del_s.isdigit() else 0
                    churn_lines[rel_norm] += adds + dels
            if commits_seen == 0:
                commits_seen = seen_in_log
        else:
            git_ok = False
            log_err = (proc.stderr or "").strip()
    except (OSError, subprocess.SubprocessError):
        git_ok = False

    if not git_ok:
        return {
            "git_available": False,
            "error": git_problem(root) or log_err or "git did not answer",
            "commits_scanned": 0,
            "heme_core": [],
            "outer_shell": [],
            "neutral": sorted(norm_paths),
            "files": {p: {"role": "neutral", "commits": 0, "churn_lines": 0, "fan_in": int((call_fan_in or {}).get(p, 0))} for p in norm_paths},
        }

    fan_map = call_fan_in or {}
    c_vals = sorted(churn_commits.get(p, 0) for p in norm_paths)
    hi_cut = max(3, c_vals[int(len(c_vals) * 0.75)] if c_vals else 3)

    heme_core: list[dict[str, Any]] = []
    outer_shell: list[dict[str, Any]] = []
    neutral: list[str] = []
    files_meta: dict[str, dict[str, Any]] = {}

    for p in norm_paths:
        c = churn_commits.get(p, 0)
        cl = churn_lines.get(p, 0)
        fi = int(fan_map.get(p, 0))
        # Heme Core (Mid): low churn (<= 1 commit in window) AND structurally depended on (fan_in >= 2)
        # OR strictly 0 commits when fan_in >= 1 across an active history (commits_seen >= 5)
        if (c <= 1 and fi >= 2) or (c == 0 and fi >= 1 and commits_seen >= 5):
            role = "heme_core"
            heme_core.append({"file": p, "commits": c, "churn_lines": cl, "fan_in": fi})
        elif c >= hi_cut:
            role = "outer_shell"
            outer_shell.append({"file": p, "commits": c, "churn_lines": cl, "fan_in": fi})
        else:
            role = "neutral"
            neutral.append(p)
        files_meta[p] = {"role": role, "commits": c, "churn_lines": cl, "fan_in": fi}

    heme_core.sort(key=lambda r: (-r["fan_in"], r["commits"], r["file"]))
    outer_shell.sort(key=lambda r: (-r["commits"], -r["churn_lines"], r["file"]))
    return {
        "git_available": True,
        "commits_scanned": commits_seen,
        "heme_core": heme_core,
        "outer_shell": outer_shell,
        "neutral": sorted(neutral),
        "files": files_meta,
    }


def check_diff_touches_heme_core(
    diff_text: str,
    evo_report: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Flag whenever a diff mutates a conserved 'Heme Core' file (high fan-in, low historical churn)."""
    core_by_path = {r["file"]: r for r in evo_report.get("heme_core", ())}
    if not core_by_path:
        return []
    touched: list[dict[str, Any]] = []
    seen: set[str] = set()
    for ln in diff_text.splitlines():
        if ln.startswith("diff --git "):
            parts = ln.split()
            rel = parts[-1][2:] if len(parts) >= 4 and parts[-1].startswith("b/") else parts[-1]
            if rel in core_by_path and rel not in seen:
                seen.add(rel)
                touched.append(
                    {
                        "file": rel,
                        "fan_in": core_by_path[rel]["fan_in"],
                        "historical_commits": core_by_path[rel]["commits"],
                        "warning": "Mutating conserved Heme-Core engine file; verify full downstream tests.",
                    }
                )
    return touched


# ===========================================================================
# 6. SPLICE-BEFORE-SCAN DEMUXER ("Mitochondrial Phase Cancellation" Fix)
# ===========================================================================

_INTERLEAVED_PREFIX_RX = re.compile(
    r"^(?:"
    r"(\[(?:gw\d+|worker[-_]?\w+|rank[-_]?\d+|proc[-_]?\d+|shard[-_]?\w+)\])\s*(.*)"
    r"|([A-Za-z0-9_.-]{2,24})\s*\|\s+(.*)"
    r"|(pid=\d+|worker=\w+)\s+(.*)"
    r")$"
)


def splice_interleaved_log(text: str, *, min_tracks: int = 2, min_tagged_ratio: float = 0.45) -> dict[str, Any]:
    """Demux interleaved multi-worker/service logs into phase-aligned tracks before compression.

    Mirrors mitochondrial phase cancellation: alternating lines `[gw0] ok / [gw1] ok / [gw0] ok`
    defeat naive sequential repeat collapsing. Splicing by track restores exact `[xN]` folding
    and isolates each failing worker's clean traceback.
    """
    lines = text.splitlines()
    if len(lines) < 4:
        return {"spliced": False, "track_count": 0, "tracks": {}, "rendered": text}

    tracks: dict[str, list[str]] = defaultdict(list)
    track_order: list[str] = []
    untagged: list[str] = []
    tagged_count = 0

    for ln in lines:
        m = _INTERLEAVED_PREFIX_RX.match(ln)
        if m:
            if m.group(1) is not None:
                key, body = m.group(1), m.group(2)
            elif m.group(3) is not None:
                key, body = m.group(3), m.group(4)
            else:
                key, body = m.group(5), m.group(6)
            if key not in tracks:
                track_order.append(key)
            tracks[key].append(body)
            tagged_count += 1
        else:
            untagged.append(ln)

    if len(tracks) < min_tracks or (tagged_count / max(1, len(lines))) < min_tagged_ratio:
        return {"spliced": False, "track_count": len(tracks), "tracks": {}, "rendered": text}

    # Within each phase-aligned track, collapse consecutive identical payloads cleanly
    rendered_parts: list[str] = []
    track_stats: dict[str, dict[str, int]] = {}
    for key in track_order:
        t_lines = tracks[key]
        collapsed: list[str] = []
        i = 0
        n = len(t_lines)
        while i < n:
            cur = t_lines[i]
            j = i + 1
            while j < n and t_lines[j] == cur:
                j += 1
            run = j - i
            if run >= 2:
                collapsed.append(f"{cur}  [x{run}]")
            else:
                collapsed.append(cur)
            i = j
        track_stats[key] = {"raw_lines": len(t_lines), "collapsed_lines": len(collapsed)}
        rendered_parts.append(f"--- track {key} ({len(t_lines)} -> {len(collapsed)} lines) ---")
        rendered_parts.extend(collapsed)

    if untagged:
        non_empty_u = [u for u in untagged if u.strip()]
        if non_empty_u:
            rendered_parts.append(f"--- shared ({len(non_empty_u)} lines) ---")
            rendered_parts.extend(non_empty_u)

    return {
        "spliced": True,
        "track_count": len(track_order),
        "tracks": track_stats,
        "rendered": "\n".join(rendered_parts),
    }


_TAG_BLOCK_RX = re.compile(
    r"<(script|style|template)\b[^>]*>(.*?)</\1>",
    re.IGNORECASE | re.DOTALL,
)
_MD_FENCE_RX = re.compile(r"```([A-Za-z0-9_+-]*)\n(.*?)```", re.DOTALL)
_PY_TRIPLE_RX = re.compile(r'(?:"""|\'\'\')([\s\S]{120,}?)(?:"""|\'\'\')')
_SQL_HINT_RX = re.compile(r"\b(?:SELECT|INSERT\s+INTO|UPDATE|DELETE\s+FROM|CREATE\s+TABLE|WITH\s+\w+\s+AS)\b", re.IGNORECASE)
_HTML_HINT_RX = re.compile(r"<(?:div|table|html|head|body|section|form|svg|script)\b", re.IGNORECASE)


def splice_mixed_source(source: str, path: str = "") -> dict[str, Any]:
    """Splice mixed/polyglot files into executable 'exons' vs. embedded 'introns' (SQL/HTML/style/docs).

    Prevents cross-language spectral cancellation on `.vue`, `.svelte`, `.html`, `.mdx`, `.ipynb`,
    or Python files carrying large triple-quoted SQL/HTML templates.
    """
    suf = Path(path).suffix.lower() if path else ""
    exons: list[dict[str, Any]] = []
    introns: list[dict[str, Any]] = []

    if suf == ".ipynb":
        try:
            nb = json.loads(source)
            for idx, cell in enumerate(nb.get("cells", ())):
                ctype = cell.get("cell_type", "unknown")
                txt = "".join(cell.get("source", ()))
                entry = {"kind": ctype, "index": idx, "tokens": estimate_tokens(txt), "text": txt}
                if ctype == "code":
                    exons.append(entry)
                else:
                    introns.append(entry)
            return {
                "mixed": bool(exons and introns),
                "format": "ipynb",
                "exon_tokens": sum(e["tokens"] for e in exons),
                "intron_tokens": sum(i["tokens"] for i in introns),
                "exons": exons,
                "introns": introns,
                "exon_code": "\n\n".join(e["text"] for e in exons),
            }
        except (ValueError, TypeError):
            pass

    if suf in (".vue", ".svelte", ".html", ".htm"):
        for m in _TAG_BLOCK_RX.finditer(source):
            tag = m.group(1).lower()
            body = m.group(2)
            start_ln = source.count("\n", 0, m.start()) + 1
            end_ln = source.count("\n", 0, m.end()) + 1
            entry = {"kind": tag, "start_line": start_ln, "end_line": end_ln, "tokens": estimate_tokens(body), "text": body}
            if tag == "script":
                exons.append(entry)
            else:
                introns.append(entry)
        return {
            "mixed": bool(exons and introns),
            "format": suf.lstrip("."),
            "exon_tokens": sum(e["tokens"] for e in exons),
            "intron_tokens": sum(i["tokens"] for i in introns),
            "exons": exons,
            "introns": introns,
            "exon_code": "\n\n".join(e["text"] for e in exons),
        }

    if suf in (".md", ".mdx"):
        last = 0
        for m in _MD_FENCE_RX.finditer(source):
            prose = source[last : m.start()]
            if prose.strip():
                introns.append({"kind": "markdown_prose", "tokens": estimate_tokens(prose), "text": prose})
            lang = m.group(1) or "code"
            code = m.group(2)
            exons.append({"kind": f"fence:{lang}", "tokens": estimate_tokens(code), "text": code})
            last = m.end()
        tail = source[last:]
        if tail.strip():
            introns.append({"kind": "markdown_prose", "tokens": estimate_tokens(tail), "text": tail})
        return {
            "mixed": bool(exons and introns),
            "format": suf.lstrip("."),
            "exon_tokens": sum(e["tokens"] for e in exons),
            "intron_tokens": sum(i["tokens"] for i in introns),
            "exons": exons,
            "introns": introns,
            "exon_code": "\n\n".join(e["text"] for e in exons),
        }

    # Python files: use exact stdlib `tokenize.generate_tokens` so we NEVER match across two short docstrings!
    if suf in (".py", ".pyw", ""):
        lines_list = source.splitlines(keepends=True)
        # Compute character offsets for each 1-indexed line
        line_offsets = [0]
        for raw_ln in lines_list:
            line_offsets.append(line_offsets[-1] + len(raw_ln))

        intron_spans: list[tuple[int, int, str, int, int, str]] = []
        try:
            for tok in tokenize.generate_tokens(io.StringIO(source).readline):
                if tok.type != tokenize.STRING:
                    continue
                val = tok.string
                if len(val) < 120:
                    continue
                stripped_prefix = val.lstrip("rRbBuUfF")
                if not (stripped_prefix.startswith('"""') or stripped_prefix.startswith("'''")):
                    continue
                inner = stripped_prefix[3:-3]
                if _SQL_HINT_RX.search(inner):
                    ikind = "embedded_sql"
                elif _HTML_HINT_RX.search(inner):
                    ikind = "embedded_html"
                else:
                    ikind = "embedded_doc"
                s_ln, s_col = tok.start
                e_ln, e_col = tok.end
                s_off = line_offsets[s_ln - 1] + s_col
                e_off = line_offsets[e_ln - 1] + e_col
                intron_spans.append((s_off, e_off, ikind, s_ln, e_ln, inner))
        except (tokenize.TokenError, IndentationError):
            intron_spans = []

        exon_chunks: list[str] = []
        last = 0
        for s_off, e_off, ikind, s_ln, e_ln, inner in intron_spans:
            exon_chunks.append(source[last:s_off])
            introns.append(
                {
                    "kind": ikind,
                    "start_line": s_ln,
                    "end_line": e_ln,
                    "tokens": estimate_tokens(inner),
                    "text": inner,
                }
            )
            last = e_off
        exon_chunks.append(source[last:])
        exon_code = "".join(exon_chunks)
    else:
        exon_code = source

    if exon_code.strip():
        exons.append({"kind": "code_exon", "tokens": estimate_tokens(exon_code), "text": exon_code})
    return {
        "mixed": bool(introns),
        "format": suf.lstrip(".") or "code",
        "exon_tokens": sum(e["tokens"] for e in exons),
        "intron_tokens": sum(i["tokens"] for i in introns),
        "exons": exons,
        "introns": introns,
        "exon_code": exon_code,
    }


@ends_quietly
def main(argv: Sequence[str] | None = None) -> int:
    _utf8_output()
    ap = argparse.ArgumentParser(prog="python3 -m prism.bio_primitives", description="Bio-inspired Prism diagnostics.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_blind = sub.add_parser("blind-poles", help="Zero-dictionary Laplacian structural pole detector (H-13)")
    p_blind.add_argument("file", help="Path to text/code file")

    p_diff = sub.add_parser("diff-blast", help="Score a unified diff for Slot-2 'Sickle Cell' flips")
    p_diff.add_argument("file", nargs="?", help="Path to diff file (reads stdin if omitted)")

    p_evo = sub.add_parser("git-evo", help="Git-history Evolutionary Mid/Side (Heme Core vs Outer Shell)")
    p_evo.add_argument("repo", help="Git repository, or a folder of one")
    p_evo.add_argument("paths", nargs="+", help="Relative file paths inside repo")
    p_evo.add_argument("--commits", type=int, default=80)

    args = ap.parse_args(list(argv) if argv is not None else None)
    try:
        if args.cmd == "blind-poles":
            txt = read_text_file(args.file)
            print(json.dumps(blind_laplacian_poles(txt), indent=2, ensure_ascii=False))
        elif args.cmd == "diff-blast":
            txt = read_text_file(args.file) if args.file else _utf8_stdio(sys.stdin, "replace").read()
            print(json.dumps(score_diff_blast_radius(txt), indent=2))
        elif args.cmd == "git-evo":
            print(json.dumps(compute_git_evolutionary_ms(args.repo, args.paths, max_commits=args.commits), indent=2))
    except OSError as exc:
        bad = exc.filename or getattr(args, "file", None) or getattr(args, "repo", "")
        print(f"error: unreadable input path(s): {bad} ({type(exc).__name__})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
