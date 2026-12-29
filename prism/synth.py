"""Digital Synthesis & FX Signal Chain for Prism (100% pure stdlib).

Implements the remaining synthesis & DSP primitives across the Prism Matrix:
  1. **Granular Cloud Synthesis (`granular_cloud`)**: slices multi-file corpora into
     overlapping Hanning-windowed micro-grains (`±window` lines), IDF-scores density,
     de-esses duplicate grains across files, and packs a cross-file cloud under budget.
  2. **FM Traceback Modulator (`extract_fm_modulator`)**: parses stack-trace frames,
     `path:line` citations, and exception symbols inside `task` to warp carrier priority.
  3. **2-Hop Reverb Halo (`apply_reverb_halo`)**: convolves active anchor/FM keys with
     their call-graph impulse response (`0-hop [full] -> 1-hop [stub] -> 2-hop [addr]`).
  4. **Phaser Causal Sort (`phaser_order_events`)**: phase-orders packet blocks into
     optimal attention order (`keys -> anchor/fused -> 1-hop contracts -> addrs`) at
     zero extra token cost.
  5. **Delay Tap Line (`build_delay_tap_digest` / `format_delay_tap`)**: injects a
     <=20-token Turn-1 invariant echo every D=4 turns inside `prism_session` deltas
     without mutating the frozen KV-cache prefix.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import math
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from prism.harmonics import order_for_min_group_delay
from prism.radiation import measure_event_radiation
from prism.skeleton_types import split_source_lines
from prism.skeleton import (
    CompressedEvent,
    CompressedSkeleton,
    SkeletonEvent,
    _terms,
    estimate_tokens,
    event_mode_tokens,
    extract_call_edges,
    header_tokens_by_band,
)

__all__ = [
    "DEFAULT_DELAY_TURNS",
    "granular_cloud",
    "extract_fm_modulator",
    "apply_reverb_halo",
    "phaser_order_events",
    "build_delay_tap_digest",
    "format_delay_tap",
]

DEFAULT_DELAY_TURNS = 4

_QUERY_STOP: frozenset[str] = frozenset(
    {
        "the", "and", "for", "with", "from", "that", "this", "into", "over", "across",
        "find", "check", "audit", "update", "fix", "all", "are", "was", "were", "have",
        "has", "not", "but", "can", "use", "using", "each", "any", "file", "files", "code",
    }
)
_WORD_RX = re.compile(r"[A-Za-z_][A-Za-z0-9_.\-]{1,63}")
_PY_FRAME_RX = re.compile(r'File\s+"([^"]+)",\s+line\s+(\d+)(?:,\s+in\s+([A-Za-z_][A-Za-z0-9_]*))?')
_PATH_LINE_RX = re.compile(r"([A-Za-z0-9_./\-]+\.(?:py|hpp|cpp|cc|c|h|ts|tsx|js|jsx|rs|sql|md)):(\d+)")
_FUNC_CALL_RX = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]{2,48})\(\)")
# C++/Rust qualified symbols: `Class::method`, `ns::Class::fn`, `Type::~Type`
_QUALIFIED_SYM_RX = re.compile(r"(?<![\w:])([A-Za-z_]\w*(?:::~?[A-Za-z_]\w*)+)")
# Explicit identifier mentions: >= 8 chars and visibly an identifier (snake_case or internal uppercase)
_IDENT_MENTION_RX = re.compile(r"(?<![\w.])([A-Za-z_][A-Za-z0-9_]{7,63})(?![\w(])")
_ERROR_SYM_RX = re.compile(r"\b([A-Z][A-Za-z0-9]+(?:Error|Exception|Warning|Fault|Failure))\b")
_CODE_STRUCT_RX = re.compile(r"^\s*(?:def |async def |class |if |elif |except |raise |assert |return |SELECT |UPDATE |DELETE |INSERT |extern |template )")


def _extract_query_tokens(query: str) -> tuple[list[str], list[str]]:
    """Return ``(exact_literals, stemmed_terms)`` from a granular query string."""
    exact: list[str] = []
    seen_e: set[str] = set()
    for m in _WORD_RX.finditer(query):
        tok = m.group(0)
        low = tok.lower()
        if low in _QUERY_STOP or len(low) < 2:
            continue
        if ("." in tok or "_" in tok or "-" in tok or any(c.isupper() for c in tok[1:])) and low not in seen_e:
            seen_e.add(low)
            exact.append(low)
    stems: list[str] = []
    seen_s: set[str] = set()
    for t in _terms(query):
        if len(t) >= 2 and t not in _QUERY_STOP and t not in seen_s:
            seen_s.add(t)
            stems.append(t)
    # Fallback: if query was all stop-words, keep raw lower words
    if not exact and not stems:
        stems = [w.lower() for w in _WORD_RX.findall(query) if len(w) >= 2]
    return exact, stems


def granular_cloud(
    sources_by_path: Mapping[str, str],
    query: str,
    *,
    window: int = 3,
    budget_tokens: int = 2_000,
    max_grains: int = 48,
    blind: bool = False,
    _include_spans: bool = False,
) -> dict[str, Any]:
    """Granular Synthesis: slice multi-file corpora into Hanning-windowed micro-grains under budget."""
    exact_lits, stems = _extract_query_tokens(query)
    if not exact_lits and not stems:
        raise ValueError("Granular query must contain at least one searchable term.")

    window = max(0, min(12, int(window)))
    all_lines_by_path: dict[str, list[str]] = {p: list(split_source_lines(txt)) for p, txt in sources_by_path.items()}
    raw_total_tokens = sum(estimate_tokens(txt) for txt in sources_by_path.values())
    total_files = max(1, len(all_lines_by_path))
    path_to_alias: dict[str, str] = {}
    blind_file_map: dict[str, str] = {}
    if blind:
        from prism.blind_prime import alpha_normalize_source

        for idx_p, p_key in enumerate(sources_by_path.keys()):
            al = f"@F{idx_p}"
            path_to_alias[p_key] = al
            blind_file_map[al] = p_key
    else:
        path_to_alias = {p_key: p_key for p_key in sources_by_path.keys()}

    # Compute document frequency (IDF) across files so rare diagnostic tokens dominate
    df: Counter[str] = Counter()
    for p, txt in sources_by_path.items():
        low_txt = txt.lower()
        file_terms = set(_terms(txt))
        for lit in exact_lits:
            if lit in low_txt:
                df[f"lit:{lit}"] += 1
        for st in stems:
            if st in file_terms or st in low_txt:
                df[f"st:{st}"] += 1

    def _idf(key: str) -> float:
        return math.log((total_files + 1.5) / (df.get(key, 0) + 0.5)) + 1.0

    # Pass 1: Score every line across all files and merge adjacent hits into Hanning-windowed grains
    raw_grains: list[dict[str, Any]] = []
    for p, lines in all_lines_by_path.items():
        n_lines = len(lines)
        if n_lines == 0:
            continue
        path_low = p.lower()
        path_bonus = 0.0 if blind else (0.35 if any(t in path_low for t in (*exact_lits, *stems)) else 0.0)

        hit_lines: list[tuple[int, float, int]] = []  # (1-idx line, score, matched_term_count)
        for idx, ln in enumerate(lines, start=1):
            stripped = ln.strip()
            if not stripped:
                continue
            low_ln = stripped.lower()
            score = 0.0
            hits = 0
            for lit in exact_lits:
                if lit in low_ln:
                    score += 3.0 * _idf(f"lit:{lit}")
                    hits += 1
            ln_terms: set[str] | None = None
            for st in stems:
                if st in low_ln:
                    if ln_terms is None:
                        ln_terms = set(_terms(stripped))
                    w = 1.6 if st in ln_terms else 0.9
                    score += w * _idf(f"st:{st}")
                    hits += 1
            if hits == 0:
                continue
            # Noise Gate: dampen pure import lines and single-word comments
            if stripped.startswith(("import ", "from ", "#")) and hits == 1 and not exact_lits:
                score *= 0.35
            elif _CODE_STRUCT_RX.match(ln):
                score *= 1.25
            hit_lines.append((idx, score + path_bonus, hits))

        if not hit_lines:
            continue

        # Merge overlapping/adjacent windows (within <= 2*window + 1 lines) into contiguous micro-grains
        clusters: list[list[tuple[int, float, int]]] = [[hit_lines[0]]]
        for item in hit_lines[1:]:
            prev_ln = clusters[-1][-1][0]
            if item[0] - prev_ln <= (2 * window + 1):
                clusters[-1].append(item)
            else:
                clusters.append([item])

        for cl in clusters:
            s_ln = max(1, cl[0][0] - window)
            e_ln = min(n_lines, cl[-1][0] + window)
            # Cap single grain height at 28 lines so huge dense blocks split cleanly
            if e_ln - s_ln + 1 > 28:
                peak_ln = max(cl, key=lambda x: x[1])[0]
                s_ln = max(1, peak_ln - max(window, 6))
                e_ln = min(n_lines, peak_ln + max(window, 6))
            body_lines = lines[s_ln - 1 : e_ln]
            raw_body = "\n".join(body_lines)
            body = alpha_normalize_source(raw_body, path=p).blind_source if blind else raw_body
            if not body.strip():
                continue
            peak_sc = max(x[1] for x in cl)
            # Ch. 8 Eq. 8.2 (pp. 192-193) Hann window taper: damp edge sidelobes vs rectangular window
            win_len = max(2, e_ln - s_ln + 1)
            hann_sum = 0.0
            for ln_no, sc, _ in cl:
                rel_pos = max(0, min(win_len - 1, ln_no - s_ln))
                w_hann = 0.5 * (1.0 - math.cos(2.0 * math.pi * rel_pos / max(1, win_len - 1)))
                hann_sum += sc * (0.25 + 0.75 * w_hann)
            max_hits = max(x[2] for x in cl)
            # Combined grain score: Hann-windowed cluster energy favors centered dense hits over edge sidelobes
            grain_score = round(peak_sc + 0.35 * math.log1p(hann_sum) + 0.8 * max_hits, 3)
            norm_hash = hashlib.sha256(
                "\n".join(ln.strip() for ln in split_source_lines(body) if ln.strip()).encode("utf-8", errors="replace")
            ).hexdigest()[:16]
            raw_grains.append(
                {
                    "path": p,
                    "start_line": s_ln,
                    "end_line": e_ln,
                    "score": grain_score,
                    "tokens": estimate_tokens(body) + 12,
                    "body": body,
                    "norm_hash": norm_hash,
                    "dupes": [],
                }
            )

    # Pass 2: De-Esser — collapse exact duplicate micro-grain bodies across files
    by_hash: dict[str, dict[str, Any]] = {}
    unique_grains: list[dict[str, Any]] = []
    deduped_count = 0
    for g in sorted(raw_grains, key=lambda x: (-x["score"], x["path"], x["start_line"])):
        h = g["norm_hash"]
        if h in by_hash:
            by_hash[h]["dupes"].append(f"{path_to_alias[g['path']]}:L{g['start_line']}-L{g['end_line']}")
            deduped_count += 1
        else:
            by_hash[h] = g
            unique_grains.append(g)

    # Pass 3: Select highest-density grains under strict budget_tokens
    safe_query = " ".join(query.split())[:160]
    if blind:
        header = f"# PRISM GRANULAR CLOUD (BLIND) | window=+/-{window}L | files_scanned={len(all_lines_by_path)} | blind=on\n"
    else:
        header = f"# PRISM GRANULAR CLOUD | query: {safe_query} | window=+/-{window}L | files_scanned={len(all_lines_by_path)}\n"
    avail_budget = max(32, budget_tokens - estimate_tokens(header) - 52)
    selected: list[dict[str, Any]] = []
    used_tok = 0
    omitted = 0
    clipped_first = False
    for g in unique_grains:
        if len(selected) >= max_grains:
            omitted += 1
            continue
        if used_tok + g["tokens"] > avail_budget:
            if not selected:
                # Strictly clip an oversized first grain to budget instead of blowing budget silently
                max_chars = max(64, (avail_budget - 16) * 4)
                if len(g["body"]) > max_chars:
                    g = dict(g)
                    g["body"] = g["body"][:max_chars].rstrip() + "\n... [clipped to budget]"
                    g["tokens"] = estimate_tokens(g["body"]) + 12
                    clipped_first = True
                selected.append(g)
                used_tok += g["tokens"]
                continue
            omitted += 1
            continue
        selected.append(g)
        used_tok += g["tokens"]

    # Pass 4: Phaser Causal Sort — group by file's peak score, then ascending line order inside each file
    file_peak: dict[str, float] = {}
    for g in selected:
        if g["score"] > file_peak.get(g["path"], -1.0):
            file_peak[g["path"]] = g["score"]
    selected.sort(key=lambda g: (-file_peak[g["path"]], g["path"], g["start_line"]))

    def _render_cloud(
        sel_grains: list[dict[str, Any]], omit_cnt: int
    ) -> tuple[str, int, list[str], list[dict[str, Any]]]:
        blks: list[str] = []
        spans: list[dict[str, Any]] = []
        cur_ln = len(split_source_lines(header)) + 1
        for g_idx, g in enumerate(sel_grains):
            if g_idx > 0:
                cur_ln += 1
            dup_tag = f" | +{len(g['dupes'])} dupes: {', '.join(g['dupes'][:3])}" if g["dupes"] else ""
            hdr = f"## GRAIN {path_to_alias[g['path']]}:L{g['start_line']}-L{g['end_line']} (score={g['score']:.2f}{dup_tag})"
            hdr_idx = cur_ln
            cur_ln += 1
            g_body_lns = split_source_lines(g["body"])
            real_body_idxs = [
                cur_ln + j
                for j, bl in enumerate(g_body_lns)
                if bl.strip() and bl != "... [clipped to budget]"
            ]
            cur_ln += len(g_body_lns)
            spans.append(
                {
                    "path": g["path"],
                    "alias": path_to_alias[g["path"]],
                    "hdr_idx": hdr_idx,
                    "body_idxs": real_body_idxs,
                }
            )
            blks.append(f"{hdr}\n{g['body']}")
        b_txt = "\n\n".join(blks) if blks else "(No matching granular micro-spans found.)"
        f_hit = sorted({g["path"] for g in sel_grains})
        c_tok = estimate_tokens(header + "\n" + b_txt) + 36
        c_out = ""
        for _ in range(5):
            r_val = round(raw_total_tokens / max(1, c_tok), 2) if raw_total_tokens else 1.0
            s_val = round(100.0 * (1.0 - c_tok / max(1, raw_total_tokens)), 1) if raw_total_tokens else 0.0
            ftr = (
                f"\n# PRISM GRANULAR FOOTER | raw={raw_total_tokens:,} tok -> cloud={c_tok:,} tok "
                f"({r_val:.2f}x, {s_val:.1f}% saved) | grains={len(sel_grains)}/{len(raw_grains)} "
                f"(deduped={deduped_count}, omitted={omit_cnt}) | files_hit={len(f_hit)}/{len(all_lines_by_path)}"
            )
            c_out = f"{header}\n{b_txt}\n{ftr}\n"
            counted = estimate_tokens(c_out)
            if counted == c_tok:
                break
            c_tok = counted
        return c_out, c_tok, f_hit, spans

    cloud, cloud_tok, files_hit, grain_spans = _render_cloud(selected, omitted)
    # Enforce hard final budget_tokens ceiling (drop lowest-scoring grains or trim final grain body)
    while cloud_tok > budget_tokens and len(selected) > 1:
        drop_idx = min(range(len(selected)), key=lambda idx: (selected[idx]["score"], -selected[idx]["tokens"]))
        selected.pop(drop_idx)
        omitted += 1
        cloud, cloud_tok, files_hit, grain_spans = _render_cloud(selected, omitted)
    if cloud_tok > budget_tokens and len(selected) == 1:
        over_chars = max(32, (cloud_tok - budget_tokens + 16) * 4)
        g0 = dict(selected[0])
        if len(g0["body"]) > over_chars + 32:
            g0["body"] = g0["body"][: len(g0["body"]) - over_chars].rstrip() + "\n... [clipped to budget]"
            selected = [g0]
            clipped_first = True
            cloud, cloud_tok, files_hit, grain_spans = _render_cloud(selected, omitted)

    min_req_gc = 0
    if _include_spans and (cloud_tok > budget_tokens or (selected and not any(sp["body_idxs"] for sp in grain_spans))):
        if unique_grains:
            g0_raw = unique_grains[0]
            hdr_tok_gc = estimate_tokens(header)
            omit_one = max(0, len(unique_grains) - 1)

            def _first_grain_req(cand_b: int) -> int:
                av_b = max(32, cand_b - hdr_tok_gc - 52)
                g_sim = dict(g0_raw)
                if g_sim["tokens"] > av_b:
                    mc_b = max(64, (av_b - 16) * 4)
                    if len(g_sim["body"]) > mc_b:
                        g_sim["body"] = g_sim["body"][:mc_b].rstrip() + "\n... [clipped to budget]"
                c_sim, c_tok_sim, _, sp_sim = _render_cloud([g_sim], omit_one)
                if c_tok_sim > cand_b:
                    over_c = max(32, (c_tok_sim - cand_b + 16) * 4)
                    if len(g_sim["body"]) > over_c + 32:
                        g_sim["body"] = g_sim["body"][: len(g_sim["body"]) - over_c].rstrip() + "\n... [clipped to budget]"
                        c_sim, c_tok_sim, _, sp_sim = _render_cloud([g_sim], omit_one)
                if not (sp_sim and sp_sim[0]["body_idxs"]):
                    return max(cand_b + 1, c_tok_sim)
                if c_tok_sim <= cand_b:
                    return cand_b
                sim_lns = split_source_lines(c_sim)
                g_end = sp_sim[0]["body_idxs"][0] + 1
                if g_end <= len(sim_lns):
                    return min(c_tok_sim, estimate_tokens("\n".join(sim_lns[:g_end]) + "\n... [clipped to budget]\n"))
                return c_tok_sim

            req_b = max(budget_tokens + 1, _first_grain_req(budget_tokens))
            converged = False
            for _ in range(10):
                nxt_b = _first_grain_req(req_b)
                if nxt_b <= req_b:
                    converged = True
                    break
                req_b = nxt_b
            if not converged:
                _, hi_tok, _, _ = _render_cloud([g0_raw], omit_one)
                lo_b = req_b
                hi_b = max(req_b, hi_tok)
                for _ in range(14):
                    if lo_b >= hi_b:
                        break
                    mid_b = (lo_b + hi_b) // 2
                    if _first_grain_req(mid_b) <= mid_b:
                        hi_b = mid_b
                    else:
                        lo_b = mid_b + 1
                req_b = hi_b
            min_req_gc = req_b
        else:
            min_req_gc = cloud_tok

    ratio = round(raw_total_tokens / max(1, cloud_tok), 2) if raw_total_tokens else 1.0
    saved = round(100.0 * (1.0 - cloud_tok / max(1, raw_total_tokens)), 1) if raw_total_tokens else 0.0
    res_gc: dict[str, Any] = {
        "grains_total": len(raw_grains),
        "grains_included": len(selected),
        "deduped_grains": deduped_count,
        "omitted_grains": omitted,
        "files_hit": files_hit,
        "raw_tokens": raw_total_tokens,
        "cloud_tokens": cloud_tok,
        "compression_ratio": ratio,
        "savings_pct": saved,
        "truncated": omitted > 0 or clipped_first,
        "cloud": cloud,
    }
    if blind:
        res_gc["blind"] = True
        res_gc["blind_file_map"] = blind_file_map
    if _include_spans:
        res_gc["_grain_spans"] = grain_spans
        if min_req_gc > 0:
            res_gc["_min_required_tokens"] = min_req_gc
    return res_gc


# ---------------------------------------------------------------------------
# FM Traceback Modulator + 2-Hop Reverb Halo + Phaser Causal Sort
# ---------------------------------------------------------------------------


def extract_fm_modulator(task: str, events: Sequence[SkeletonEvent]) -> tuple[list[str], list[str]]:
    """Parse stack-trace frames, `path:line` refs, and error symbols in ``task`` -> matching event_ids.

    Returns ``(matched_event_ids, modulator_signals)``.
    """
    if not task or not events:
        return [], []

    file_line_hits: list[tuple[str, int, str]] = []
    for m in _PY_FRAME_RX.finditer(task):
        file_line_hits.append((Path(m.group(1)).name.lower(), int(m.group(2)), (m.group(3) or "").lower()))
    for m in _PATH_LINE_RX.finditer(task):
        file_line_hits.append((Path(m.group(1)).name.lower(), int(m.group(2)), ""))

    func_mentions = {m.group(1).lower() for m in _FUNC_CALL_RX.finditer(task)}
    err_mentions = {m.group(1).lower() for m in _ERROR_SYM_RX.finditer(task)}

    # C++/Rust `Class::method` / `ns::Class::fn` -> dotted, lowercased (`class.method`), as event ids spell it
    qualified_mentions: dict[str, str] = {}
    for m in _QUALIFIED_SYM_RX.finditer(task):
        parts = [p.lstrip("~") for p in m.group(1).split("::")]
        qualified_mentions.setdefault(".".join(parts).lower(), m.group(1))
    ident_mentions = {
        m.group(1).lower()
        for m in _IDENT_MENTION_RX.finditer(task)
        if "_" in m.group(1).strip("_") or any(c.isupper() for c in m.group(1)[1:]) and not m.group(1).isupper()
    }

    if not file_line_hits and not func_mentions and not err_mentions and not qualified_mentions and not ident_mentions:
        return [], []

    matched: list[str] = []
    seen: set[str] = set()
    signals: list[str] = []

    def _add(eid: str, sig: str) -> None:
        if eid not in seen:
            seen.add(eid)
            matched.append(eid)
            signals.append(sig)

    # Tiered priority: [0] exact file:line frames -> [1] file::fn frames -> [2] symbols named in the task
    # (`Class::method` exact, then `fn()` calls, then a qualified symbol's leaf, then bare identifiers)
    # -> [3] err body terms. Ensures common error terms never crowd out exact traceback frame hits!
    tiered: list[tuple[float, str, str]] = []
    for ev in events:
        ev_base = Path(ev.path).name.lower()
        # Symbol part of the id, split on BOTH `.` and `::` (`Class.method`, `Type::method`), without `@L12` suffixes
        sym = ev.event_id.split("::", 1)[-1].split("@", 1)[0].replace("::", ".").lower() if "::" in ev.event_id else ""
        leaf = ev.event_id.split("::", 1)[-1].replace("::", ".").split(".")[-1].lower()
        sym_leaf = sym.rsplit(".", 1)[-1].lstrip("~")
        if sym:
            for q_norm, q_raw in qualified_mentions.items():
                if sym == q_norm or q_norm.endswith("." + sym) and "." in sym or sym.endswith("." + q_norm):
                    tiered.append((2.0, ev.event_id, f"sym:{q_raw}"))
                elif sym_leaf == q_norm.rsplit(".", 1)[-1] and len(sym_leaf) >= 3:
                    tiered.append((2.2, ev.event_id, f"sym-leaf:{q_raw}"))
            if sym_leaf in ident_mentions:
                tiered.append((2.3, ev.event_id, f"ident:{sym_leaf}"))
        for fname, lineno, fn_name in file_line_hits:
            if ev_base == fname and ev.start_line <= lineno <= ev.end_line:
                tiered.append((0, ev.event_id, f"{fname}:{lineno}"))
            elif fn_name and ev_base == fname and leaf == fn_name:
                tiered.append((1, ev.event_id, f"{fname}::{fn_name}"))
        if leaf in func_mentions:
            tiered.append((2.1, ev.event_id, f"fn:{leaf}()"))
        if err_mentions and any(em in ev.body_terms for em in err_mentions):
            tiered.append((3, ev.event_id, f"err:{ev.event_id}"))

    tiered.sort(key=lambda t: t[0])
    # If exact qualified/traceback hits exist (tier <= 2.1), never dilute them with giant class containers from bare `ident:` hits
    has_exact_hit = any(t[0] <= 2.1 for t in tiered)
    ev_kind_by_id = {ev.event_id: ev.kind for ev in events}
    for pri, eid, sig in tiered:
        if has_exact_hit and pri >= 2.2 and ev_kind_by_id.get(eid) in ("class", "struct", "interface", "enum"):
            continue
        _add(eid, sig)
        if len(matched) >= 6:
            break

    return matched[:6], signals[:6]


def apply_reverb_halo(
    comp: CompressedSkeleton,
    skel_events: Sequence[SkeletonEvent],
    skel_sources: Mapping[str, str],
    *,
    seed_ids: Sequence[str],
    max_added_tokens: int | None = None,
    duck_gain: float = 1.0,
    call_edges: Mapping[str, Sequence[str]] | None = None,
    amortize_paths: bool = False,
) -> tuple[CompressedSkeleton, dict[str, Any]]:
    """Convolve seed symbols with a decaying 2-hop call-graph reverb halo (1-hop [stub], 2-hop [addr]).

    Ch. 12 pp. 298 & 303: runs AFTER EQ/compression/budget-limiting so tails decay naturally,
    and respects envelope-driven pre-reverb ducking (`max_added_tokens`, `duck_gain` in [0, 1]).
    """
    clamped_duck = round(max(0.0, min(1.0, float(duck_gain))), 3)
    if not seed_ids or not comp.events:
        return comp, {"hop0": 0, "hop1": 0, "hop2": 0, "promoted_hop1": 0, "duck_gain": clamped_duck}

    edges = call_edges if call_edges is not None else extract_call_edges(skel_events, skel_sources)
    hop0 = set(seed_ids)
    hop1: set[str] = set()
    for sid in hop0:
        hop1.update(edges.get(sid, ()))
    hop1 -= hop0

    hop2: set[str] = set()
    for n1 in hop1:
        hop2.update(edges.get(n1, ()))
    hop2 -= hop0
    hop2 -= hop1

    if not hop1 and not hop2:
        return comp, {"hop0": len(hop0), "hop1": 0, "hop2": 0, "promoted_hop1": 0, "duck_gain": clamped_duck}

    items = list(comp.events)
    changed = False
    promoted_hop1 = 0
    added_tok = 0

    # Ch. 12 p. 303: duck_gain == 0.0 strictly mutes 1-hop expansion even when called directly
    eff_max_added = 0 if clamped_duck <= 0.0 else max_added_tokens
    _blocked_reverb = frozenset({"synergy_duck", "deess_notch", "unmask_notch", "sidechain_key"})

    # Promote highest-crest 1-hop reflections first within ducked headroom cap
    hop1_cands = [
        i
        for i, ce in enumerate(items)
        if ce.event.event_id in hop1
        and ce.mode == "addr"
        and (
            ce.reason not in _blocked_reverb
            or (
                ce.reason == "synergy_duck"
                and measure_event_radiation(ce.event, skel_sources.get(ce.event.path, "")).gamma >= 1
            )
        )
    ]
    hop1_cands.sort(
        key=lambda i: (
            -items[i].event.novelty_crest,
            event_mode_tokens(items[i].event, "stub", amortize_paths=amortize_paths),
        )
    )
    for i in hop1_cands:
        ce = items[i]
        stub_t = event_mode_tokens(ce.event, "stub", amortize_paths=amortize_paths)
        delta = max(0, stub_t - ce.tokens_used)
        if eff_max_added is not None and (added_tok + delta) > eff_max_added:
            continue
        items[i] = CompressedEvent(ce.event, "stub", stub_t, "reverb_1hop")
        added_tok += delta
        promoted_hop1 += 1
        changed = True

    # 2-hop addr tagging is 0 extra tokens (pure phase label for Phaser ordering)
    for i, ce in enumerate(items):
        eid = ce.event.event_id
        if eid in hop2 and ce.mode == "addr" and ce.reason not in _blocked_reverb:
            addr_t = event_mode_tokens(ce.event, "addr", amortize_paths=amortize_paths)
            items[i] = CompressedEvent(ce.event, "addr", addr_t, "reverb_2hop")
            changed = True

    meta = {
        "hop0": len(hop0),
        "hop1": len(hop1),
        "hop2": len(hop2),
        "promoted_hop1": promoted_hop1,
        "duck_gain": clamped_duck,
    }
    if not changed:
        return comp, meta

    raw_by_b: dict[str, int] = {}
    comp_by_b = header_tokens_by_band(items, amortize_paths=amortize_paths)
    for ce in items:
        raw_by_b[ce.event.band] = raw_by_b.get(ce.event.band, 0) + ce.event.raw_tokens
        comp_by_b[ce.event.band] = comp_by_b.get(ce.event.band, 0) + ce.tokens_used
    comp_tot = sum(comp_by_b.values())
    raw_tot = comp.raw_total_tokens
    rebuilt = CompressedSkeleton(
        events=tuple(items),
        raw_total_tokens=raw_tot,
        compressed_total_tokens=comp_tot,
        compression_ratio=round(raw_tot / max(1, comp_tot), 2),
        per_band_raw=raw_by_b,
        per_band_compressed=comp_by_b,
        sidechain_active=comp.sidechain_active,
    )
    return rebuilt, meta


def phaser_order_events(
    comp: CompressedSkeleton,
    *,
    anchor_path: str = "",
    fused_files: Sequence[str] = (),
    call_edges: Mapping[str, Sequence[str]] | None = None,
    amortize_paths: bool = False,
) -> CompressedSkeleton:
    """All-pass Phaser: reorder events into causal attention phase at zero token cost.

    Order: [0] keys/FM full -> [1] anchor & fused-prime full/stub -> [2] 1-hop reverb/task stubs
    -> [3] remaining stubs -> [4] addr quiet floor (synergy_duck last), preserving line order within each band.

    When ``call_edges`` is provided, each phase tier with >=2 events is additionally reordered
    into minimum-group-delay causal order (callers immediately precede direct callees) at +0 tokens.
    """
    has_edges = bool(call_edges) and any(call_edges.values())
    if len(comp.events) <= (1 if has_edges else 2):
        return comp
    fused_set = set(fused_files)

    def _phase_key(ce: CompressedEvent) -> tuple[int, str, int]:
        r = ce.reason
        m = ce.mode
        p = ce.event.path
        if r in ("sidechain_key", "fm_modulator", "focus"):
            tier = 0
        elif r == "anti_alias" and m == "full":
            tier = 1
        elif m == "full" and (p == anchor_path or p in fused_set or r == "synergy_fuse"):
            tier = 1
        elif m == "full":
            tier = 2
        elif m == "stub" and (p == anchor_path or p in fused_set or r in ("anti_alias", "parallel_upward", "synergy_fuse", "reverb_1hop", "neighbor_guard", "task")):
            tier = 3
        elif m == "stub":
            tier = 4
        elif r == "reverb_2hop":
            tier = 5
        elif r in ("synergy_duck", "unmask_notch", "deess_notch"):
            tier = 7
        else:
            tier = 6
        return (tier, p, ce.event.start_line)

    ordered = tuple(sorted(comp.events, key=_phase_key))
    if has_edges and call_edges is not None:
        tiers: list[list[CompressedEvent]] = []
        last_tier: int | None = None
        for ce in ordered:
            t = _phase_key(ce)[0]
            if t != last_tier:
                tiers.append([])
                last_tier = t
            tiers[-1].append(ce)
        regrouped: list[CompressedEvent] = []
        for tier_events in tiers:
            if len(tier_events) <= 1:
                regrouped.extend(tier_events)
                continue
            by_id: dict[str, list[CompressedEvent]] = {}
            for ce in tier_events:
                by_id.setdefault(ce.event.event_id, []).append(ce)
            new_ids = order_for_min_group_delay([ce.event.event_id for ce in tier_events], call_edges)
            for eid in new_ids:
                regrouped.append(by_id[eid].pop(0))
        ordered = tuple(regrouped)
    if ordered == comp.events:
        return comp
    if amortize_paths:
        comp_by_b = header_tokens_by_band(ordered, amortize_paths=True)
        for ce in ordered:
            comp_by_b[ce.event.band] = comp_by_b.get(ce.event.band, 0) + ce.tokens_used
        comp_tot = sum(comp_by_b.values())
        return CompressedSkeleton(
            events=ordered,
            raw_total_tokens=comp.raw_total_tokens,
            compressed_total_tokens=comp_tot,
            compression_ratio=round(comp.raw_total_tokens / max(1, comp_tot), 2),
            per_band_raw=comp.per_band_raw,
            per_band_compressed=comp_by_b,
            sidechain_active=comp.sidechain_active,
        )
    return CompressedSkeleton(
        events=ordered,
        raw_total_tokens=comp.raw_total_tokens,
        compressed_total_tokens=comp.compressed_total_tokens,
        compression_ratio=comp.compression_ratio,
        per_band_raw=comp.per_band_raw,
        per_band_compressed=comp.per_band_compressed,
        sidechain_active=comp.sidechain_active,
    )


# ---------------------------------------------------------------------------
# Digital Delay Tap Line (Frozen-Prefix Echo for prism_session)
# ---------------------------------------------------------------------------


def build_delay_tap_digest(
    task: str,
    events: Sequence[SkeletonEvent],
    *,
    max_chars: int = 132,
) -> str:
    """Extract a compact <=20-token Turn-1 invariant digest for periodic Delay Line taps."""
    parts: list[str] = []
    if task.strip():
        parts.append("task=" + " ".join(task.strip().split())[:72])
    # Pin top CONTRACT/PROCESS rule or highest-crest anchor symbol
    priority_evs = sorted(
        events,
        key=lambda e: (
            0 if e.band in ("CONTRACT", "PROCESS", "TYPES") else 1,
            -e.novelty_crest,
            e.start_line,
        ),
    )
    if priority_evs:
        top = priority_evs[0]
        parts.append(f"pin={top.event_id}")
    digest = " | ".join(parts) if parts else "frozen-prefix active"
    return digest[:max_chars]


def format_delay_tap(
    turn_index: int,
    prefix_sha256: str,
    digest: str,
    *,
    delay_turns: int = DEFAULT_DELAY_TURNS,
    prime_delay_turns: int = 7,
) -> str | None:
    """Emit a <=20-token delay tap echo using Schroeder mutually-prime intervals (Ch. 11 p. 260).

    Primary tap fires every ``delay_turns`` (default D=4); mutually-prime secondary tap
    (D_prime=7, gcd(4,7)=1) staggers long-session refreshes to prevent periodic flutter echoes.
    """
    if delay_turns > 0 and turn_index >= delay_turns and (turn_index % delay_turns) == 0:
        return f"@delay_tap[D={delay_turns}, turn={turn_index}, prefix={prefix_sha256[:8]}] :: {digest}"
    if (
        delay_turns > 0
        and prime_delay_turns > 1
        and math.gcd(delay_turns, prime_delay_turns) == 1
        and turn_index >= prime_delay_turns
        and (turn_index % prime_delay_turns) == 0
    ):
        return f"@delay_tap[D={prime_delay_turns}p, turn={turn_index}, prefix={prefix_sha256[:8]}] :: {digest}"
    return None
