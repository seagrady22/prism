"""Recursive Depth-2 12x12 Prism Decomposition with Content-Addressed Memoization.

Applies Prism's 12 semantic poles recursively across ALL 12 primary bins:
  - Depth 1: classifies each structural unit (event/clause/record/line) into its
    dominant primary pole ``P1`` in ``POLES_12``.
  - Depth 2: for every primary bin ``P1`` that has NOT reached an atomic fixed point
    (``tokens <= size_floor`` OR ``top_sub_share >= fixed_point_pct``), re-prisms the
    relational payload of ``P1`` (masking out ``P1``'s own trivial trigger tokens unless
    no other pole exists) across all 12 poles to produce ``P1.P2`` sub-bins (up to 144).
  - Memoization: LRU-bounded cache keyed by ``(sha256(text), label_key, max_depth,
    size_floor, fixed_point_pct)`` gives O(1) hits across repeated turns/agents.

100% pure Python stdlib. Zero external dependencies.
"""
from __future__ import annotations

from collections import Counter, OrderedDict
import hashlib
import math
import re
import threading
from typing import Any, Mapping, Sequence

from prism.bands import SE_BIN_KEYS, SE_MAJOR_MINOR_PAIRS
from prism.skeleton import SkeletonEvent, estimate_tokens, infer_se_band

__all__ = [
    "POLES_12",
    "POLE_PAIRS_6",
    "DEFAULT_SIZE_FLOOR",
    "DEFAULT_FIXED_POINT_PCT",
    "MAX_MEMO_ENTRIES",
    "classify_pole",
    "recursive_prism",
    "compute_file_12x12_matrix",
    "hermitian_purity",
    "analyze_batch_synergy",
    "analyze_additive_duality",
    "clear_recursive_cache",
]

POLES_12: tuple[str, ...] = (
    "ENT", "SET", "BND", "GEN", "TRN", "END", "LNK", "SEP", "ORD", "MAG", "TRU", "ERR",
)

POLE_PAIRS_6: tuple[tuple[str, str], ...] = (
    ("ENT", "SET"),
    ("GEN", "END"),
    ("TRN", "BND"),
    ("LNK", "SEP"),
    ("ORD", "MAG"),
    ("TRU", "ERR"),
)

DEFAULT_SIZE_FLOOR = 400         # GEX-5078 unity passthrough floor (do not split <= 400 tok)
DEFAULT_FIXED_POINT_PCT = 85.0   # Stop splitting when >= 85% concentrates into 1 sub-bin (P(B) ~ B)
MAX_MEMO_ENTRIES = 256

_TOK_RX = re.compile(
    r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?)?"
    r"|0x[0-9a-fA-F]+"
    r"|==|!=|<=|>=|->|:=|\*\*|//"
    r"|[A-Za-z_][A-Za-z0-9_]*"
    r"|\d+(?:\.\d+)?"
    r"|[^\sA-Za-z0-9_]"
)
_ISO_DATE_RX = re.compile(r"^\d{4}-\d{2}-\d{2}")
_DISASM_ADDR_PREFIX_RX = re.compile(r"^[0-9a-fA-F]{8,16}:?\s+", re.M)
_GLUE_STOPWORDS: frozenset[str] = frozenset(
    {"in", "is", "as", "with", "and", "from", "for", "or", "not", "if", "else", "elif", "all", "over", "start", "end", "pass"}
)

_POLE_LEXICONS: tuple[tuple[str, frozenset[str]], ...] = (
    ("ERR", frozenset({
        "error", "err", "fatal", "panic", "fail", "failed", "failure", "oom", "deadlock",
        "corrupt", "corruption", "crash", "exception", "raise", "warn", "warning", "timeout",
        "expired", "retry", "drift", "noise", "bug", "defect", "invalid", "missing", "overflow",
        "blocked", "stuck", "false", "clutter", "mud", "loss", "gap", "mismatch", "unbalanced",
        "anomaly", "outlier", "duplicate", "disputed", "overdue", "breach", "fault", "negative",
    })),
    ("TRU", frozenset({
        "true", "ok", "info", "valid", "pass", "passed", "clean", "exact", "lossless", "signal",
        "clarity", "fidelity", "assert", "verify", "test", "check", "confirm", "coherence",
        "pure", "crisp", "truth", "proof", "invariant", "green", "ready", "balanced", "metest",
        "oracle", "holds", "verified", "deterministic",
    })),
    ("MAG", frozenset({
        "ratio", "gain", "strength", "depth", "weight", "mass", "volume", "size", "count",
        "total", "sum", "mean", "peak", "db", "log", "log10", "log2", "abs", "norm", "cost",
        "budget", "score", "level", "power", "energy", "over", "desired", "coeff", "alpha",
        "beta", "scale", "magnitude", "spend", "tokens", "height", "width", "radius", "amount",
        "debit", "credit", "price", "dollar", "dollars", "bytes", "pct", "percent", "rate",
    })),
    ("ORD", frozenset({
        "time", "ts", "ms", "tick", "step", "steps", "index", "idx", "i", "j", "pos", "rank",
        "order", "phase", "freq", "frequency", "octave", "octaves", "period", "fps", "age",
        "before", "after", "next", "prev", "range", "sort", "sorted", "len", "n", "t", "dt",
        "start", "first", "last", "lifetime", "timeline", "sequence", "series", "date", "day",
        "week", "month", "year", "schedule", "queue", "priority", "when", "until", "since",
    })),
    ("SEP", frozenset({
        "split", "sep", "separate", "filter", "diff", "delta", "if", "elif", "else", "or",
        "not", "except", "slice", "chunk", "band", "bands", "bin", "bins", "prism", "refract",
        "branch", "fork", "cut", "contrast", "partition", "mask", "screen", "notch", "isolate",
        "confine", "confinement", "deny", "exclude", "skip", "only", "distinct", "unique",
    })),
    ("LNK", frozenset({
        "link", "links", "bind", "join", "merge", "connect", "attach", "pair", "pairs", "match",
        "in", "is", "as", "with", "and", "from", "import", "for", "sync", "lock", "chord",
        "chords", "bridge", "edge", "edges", "cause", "relate", "hook", "wire", "route", "seam",
        "call", "caller", "callee", "abi", "shared", "bus", "extern", "push", "pull", "fetch",
    })),
    ("END", frozenset({
        "stop", "end", "close", "exit", "break", "clear", "drop", "trim", "prune", "kill",
        "release", "decay", "mute", "muted", "attenuate", "reduce", "drain", "delete", "remove",
        "pop", "pass", "none", "null", "floor", "zero", "zeros", "cancel", "collapse", "quit",
        "terminate", "termination", "ret", "evict", "clean", "teardown", "halt",
    })),
    ("TRN", frozenset({
        "transform", "map", "shift", "move", "flow", "compress", "compressed", "duck", "ducked",
        "ducking", "sidechain", "envelop", "envelope", "modulate", "modulator", "carrier",
        "advect", "project", "convert", "encode", "decode", "parse", "sample", "eval", "compute",
        "calculate", "update", "run", "dispatch", "relay", "rotate", "sweep", "pump", "sculpt",
        "shape", "shaped", "fft", "rfft", "irfft", "dft", "add", "sub", "mul", "div", "xor",
        "load", "store", "lift", "fold", "hash", "compile", "mutate", "flip",
    })),
    ("GEN", frozenset({
        "create", "make", "build", "init", "new", "emit", "spawn", "open", "attack", "rise",
        "grow", "inject", "write", "render", "compose", "hydrate", "hydrated", "expand", "yield",
        "return", "generate", "start_level", "boost", "surge", "splat", "seed", "claim",
        "propose", "register", "allocate", "mint",
    })),
    ("BND", frozenset({
        "threshold", "limit", "limiter", "bound", "bounds", "ceiling", "cap", "max", "min",
        "clip", "clamp", "wall", "walls", "guard", "rule", "rules", "schema", "contract",
        "type", "types", "class", "def", "float", "int", "str", "bool", "protocol", "frame",
        "scope", "border", "baffle", "piston", "gate", "spec", "profile", "config", "hdr",
        "interface", "readonly", "export", "string", "number", "boolean", "record", "promise",
        "struct", "enum", "trait", "optional", "nullable", "typedef", "dataclass", "frozen",
        "must", "never", "shall", "always", "refuse", "prohibit", "required", "sign", "policy",
    })),
    ("SET", frozenset({
        "list", "dict", "set", "tuple", "array", "asarray", "mapping", "np", "numpy", "ones",
        "all", "group", "pool", "graph", "repo", "spectrum", "field", "stream", "events",
        "gains", "curves", "nodes", "files", "rack", "deck", "hub", "basin", "tank", "grid",
        "matrix", "table", "vocab", "corpus", "skeleton", "context", "cluster", "cloud",
        "rows", "entries", "records", "batch", "span", "vector", "ledger", "backlog",
    })),
)

_PUNCT_POLE: dict[str, str] = {
    "{": "SET", "}": "SET", "[": "SET", "]": "SET",
    "(": "BND", ")": "BND", ":": "BND", ";": "BND",
    ",": "SEP", "|": "SEP", "/": "SEP", "\\": "SEP", "?": "SEP",
    ".": "LNK", "@": "LNK", "&": "LNK", "->": "LNK", ":=": "LNK",
    "+": "GEN", "*": "GEN", "**": "GEN",
    "-": "END", "~": "END",
    "=": "TRN", "%": "TRN", "^": "TRN", "//": "TRN",
    "<": "ORD", ">": "ORD", "<=": "ORD", ">=": "ORD",
    "==": "TRU",
    "!": "ERR", "!=": "ERR",
}

_MEMO_LOCK = threading.RLock()
_RECURSIVE_MEMO: OrderedDict[tuple[str, int, int, float], dict[str, Any]] = OrderedDict()
_MATRIX_MEMO: OrderedDict[str, tuple[str, list[list[float]]]] = OrderedDict()
_PURITY_MEMO: OrderedDict[tuple[str, ...], dict[str, Any]] = OrderedDict()


def clear_recursive_cache() -> None:
    with _MEMO_LOCK:
        _RECURSIVE_MEMO.clear()
        _MATRIX_MEMO.clear()
        _PURITY_MEMO.clear()


def classify_pole(tok: str) -> str:
    """Classify a single lexical token into one of the 12 semantic poles."""
    if not tok:
        return "ENT"
    if _ISO_DATE_RX.match(tok):
        return "ORD"
    if tok.startswith("0x") or tok[0].isdigit():
        return "MAG"
    if tok in _PUNCT_POLE:
        return _PUNCT_POLE[tok]
    low = tok.lower()
    for pole, lex in _POLE_LEXICONS:
        if low in lex:
            return pole
    # Sub-token decomposition for snake_case / camelCase identifiers (e.g. `max_file_bytes` -> BND/MAG)
    if "_" in low:
        parts = [p for p in low.split("_") if p]
        for pole, lex in _POLE_LEXICONS:
            if any(p in lex for p in parts):
                return pole
    return "ENT"


def _shannon_bits(counts: Counter[str]) -> float:
    total = sum(counts.values())
    if total <= 0:
        return 0.0
    h = -sum((c / total) * math.log2(c / total) for c in counts.values() if c > 0)
    return 0.0 if abs(h) < 1e-12 else round(h, 3)


def _split_units(text: str, events: Sequence[SkeletonEvent] | None = None) -> list[dict[str, Any]]:
    """Partition text into structural units (existing SkeletonEvents or non-empty blocks/lines)."""
    lines = text.splitlines()
    if events:
        units: list[dict[str, Any]] = []
        for ev in events:
            body = "\n".join(lines[ev.start_line - 1 : ev.end_line])
            if body.strip():
                units.append(
                    {
                        "id": ev.event_id,
                        "start": ev.start_line,
                        "end": ev.end_line,
                        "text": body,
                        "tokens": estimate_tokens(body),
                    }
                )
        if units:
            return units

    # Fallback: group into non-empty lines/paragraphs
    units = []
    for idx, ln in enumerate(lines, start=1):
        if ln.strip():
            units.append(
                {
                    "id": f"L{idx}",
                    "start": idx,
                    "end": idx,
                    "text": ln,
                    "tokens": estimate_tokens(ln),
                }
            )
    return units


def _score_unit_poles(unit_text: str) -> Counter[str]:
    """Score semantic-token poles (de-weighting English glue stop-words & bare literals)."""
    cleaned = _DISASM_ADDR_PREFIX_RX.sub("", unit_text)
    counts: Counter[str] = Counter()
    for tok in _TOK_RX.findall(cleaned):
        if len(tok) == 1 and tok in "(),.;:[]{}'\"`#+-=":
            continue
        pole = classify_pole(tok)
        low = tok.lower()
        if pole == "ENT":
            w = 1
        elif low in _GLUE_STOPWORDS:
            w = 1  # low weight so prose glue ('is','in','and','for') never drowns domain verbs
        elif tok.startswith("0x") or (tok[0].isdigit() and not _ISO_DATE_RX.match(tok)):
            w = 1  # bare numeric literals weigh less than explicit semantic keywords
        else:
            w = 4  # strong semantic signal (e.g. 'must', 'never', 'unbalanced', 'load', 'assert')
        counts[pole] += w
    return counts


def _dominant_primary_pole(counts: Counter[str]) -> str:
    if not counts:
        return "ENT"
    # Prefer the strongest explicit non-ENT pole when present (prevents generic identifiers swallowing every clause into ENT)
    non_ent = [(c, p) for p, c in counts.items() if p != "ENT"]
    if non_ent:
        non_ent.sort(key=lambda t: (-t[0], POLES_12.index(t[1])))
        return non_ent[0][1]
    return "ENT"


def recursive_prism(
    text: str,
    *,
    events: Sequence[SkeletonEvent] | None = None,
    max_depth: int = 2,
    size_floor: int = DEFAULT_SIZE_FLOOR,
    fixed_point_pct: float = DEFAULT_FIXED_POINT_PCT,
    top_sub_bins: int = 6,
) -> dict[str, Any]:
    """Run memoized recursive Prism across all 12 poles up to ``max_depth`` (1 or 2).

    At depth 1, every structural unit is binned into its dominant pole ``P1`` (``POLES_12``).
    At depth 2, every non-atomic bin ``P1`` (``tokens > size_floor``) is re-prismed on its
    *relational payload* (excluding ``P1``'s own trivial self-tokens unless none remain) across
    all 12 poles, stopping early whenever concentration reaches ``fixed_point_pct`` (atomic prime).
    """
    if max_depth < 1 or max_depth > 2:
        raise ValueError("'max_depth' must be 1 or 2.")

    ev_sig = "" if not events else f"|ev:{len(events)}:{events[0].event_id}:{events[-1].event_id}"
    content_hash = hashlib.sha256((text + ev_sig).encode("utf-8", errors="replace")).hexdigest()[:24]
    cache_key = (content_hash, max_depth, int(size_floor), round(float(fixed_point_pct), 2))

    with _MEMO_LOCK:
        cached = _RECURSIVE_MEMO.get(cache_key)
        if cached is not None:
            _RECURSIVE_MEMO.move_to_end(cache_key)
            out_copy = dict(cached)
            out_copy["memo_hit"] = True
            return out_copy

    units = _split_units(text, events=events)
    total_tokens = sum(u["tokens"] for u in units) or estimate_tokens(text)

    # Depth 1: assign each structural unit to its dominant primary pole P1
    bins_d1: dict[str, list[tuple[dict[str, Any], Counter[str]]]] = {p: [] for p in POLES_12}
    d1_token_counts: Counter[str] = Counter()
    for u in units:
        pcounts = _score_unit_poles(u["text"])
        p1 = _dominant_primary_pole(pcounts)
        bins_d1[p1].append((u, pcounts))
        d1_token_counts[p1] += u["tokens"]

    # Depth 2: recursively re-prism every bin P1 across all 12 poles (relational target P1 -> P2)
    bins_out: dict[str, dict[str, Any]] = {}
    flat_144: list[dict[str, Any]] = []
    atomic_bins: list[str] = []
    split_bins: list[str] = []

    for p1 in POLES_12:
        members = bins_d1[p1]
        bin_tok = sum(u["tokens"] for u, _ in members)
        bin_units = len(members)
        share_pct = round(100.0 * bin_tok / max(1, total_tokens), 1)
        if bin_units == 0:
            continue

        entry: dict[str, Any] = {
            "units": bin_units,
            "tokens": bin_tok,
            "share_pct": share_pct,
        }

        if max_depth == 1:
            entry["status"] = "depth_1"
            bins_out[p1] = entry
            continue

        if bin_tok <= size_floor:
            entry["status"] = "atomic_floor"
            atomic_bins.append(p1)
            bins_out[p1] = entry
            continue

        # Relational re-prisming: for each unit in P1, classify its target/payload across all 12 poles
        sub_tok: Counter[str] = Counter()
        sub_units: Counter[str] = Counter()
        sub_samples: dict[str, list[str]] = {}
        for u, pcounts in members:
            # Exclude P1's own trigger tokens to ask "what is P1 acting on / coupled to?"
            rel_counts = Counter({k: v for k, v in pcounts.items() if k != p1 and k != "ENT"})
            if rel_counts:
                p2 = sorted(rel_counts.items(), key=lambda kv: (-kv[1], POLES_12.index(kv[0])))[0][0]
            elif pcounts.get("ENT", 0) > 0 and p1 != "ENT":
                p2 = "ENT"
            else:
                p2 = p1  # pure self-coupling (e.g. BND.BND meta-rule, ENT.ENT raw data)
            sub_tok[p2] += u["tokens"]
            sub_units[p2] += 1
            sub_samples.setdefault(p2, [])
            if len(sub_samples[p2]) < 3:
                sub_samples[p2].append(u["id"])

        top_p2, top_tok = sub_tok.most_common(1)[0]
        top_sub_pct = round(100.0 * top_tok / max(1, bin_tok), 1)
        sub_h = _shannon_bits(sub_tok)

        if top_sub_pct >= fixed_point_pct:
            entry["status"] = f"atomic_fixed_point({p1}.{top_p2}={top_sub_pct}%)"
            entry["sub_entropy_h"] = sub_h
            atomic_bins.append(p1)
            flat_144.append(
                {
                    "bin": f"{p1}.{top_p2}",
                    "units": sub_units[top_p2],
                    "tokens": top_tok,
                    "share_of_file_pct": round(100.0 * top_tok / max(1, total_tokens), 1),
                    "samples": sub_samples.get(top_p2, []),
                }
            )
            bins_out[p1] = entry
            continue

        split_bins.append(p1)
        sub_map: dict[str, dict[str, Any]] = {}
        for p2, tok_val in sub_tok.most_common(top_sub_bins):
            cell_pct = round(100.0 * tok_val / max(1, bin_tok), 1)
            file_pct = round(100.0 * tok_val / max(1, total_tokens), 1)
            sub_map[f"{p1}.{p2}"] = {
                "units": sub_units[p2],
                "tokens": tok_val,
                "share_of_bin_pct": cell_pct,
                "share_of_file_pct": file_pct,
                "samples": sub_samples.get(p2, []),
            }
            flat_144.append(
                {
                    "bin": f"{p1}.{p2}",
                    "units": sub_units[p2],
                    "tokens": tok_val,
                    "share_of_file_pct": file_pct,
                    "samples": sub_samples.get(p2, []),
                }
            )
        entry["status"] = "split_12"
        entry["active_sub_bins"] = len(sub_tok)
        entry["sub_entropy_h"] = sub_h
        entry["sub_bins"] = sub_map
        bins_out[p1] = entry

    flat_144.sort(key=lambda r: (-r["tokens"], r["bin"]))
    ent_share = (d1_token_counts.get("ENT", 0) / max(1, total_tokens))
    has_non_ascii = any(ord(ch) > 127 for ch in text[:4096])
    blind_lap: dict[str, Any] | None = None
    if has_non_ascii or (ent_share >= 0.85 and d1_token_counts.get("BND", 0) == 0):
        from prism.eidophone import blind_laplacian_poles
        blind_lap = blind_laplacian_poles(text)

    result: dict[str, Any] = {
        "max_depth": max_depth,
        "content_sha": content_hash,
        "memo_hit": False,
        "total_units": len(units),
        "total_tokens": total_tokens,
        "d1_active_bins": len(bins_out),
        "d1_entropy_h": _shannon_bits(d1_token_counts),
        "d2_split_bins": split_bins,
        "d2_atomic_bins": atomic_bins,
        "d2_active_cells": len(flat_144),
        "top_144_cells": flat_144[:12],
        "bins": bins_out,
    }
    if blind_lap is not None:
        result["blind_laplacian"] = blind_lap

    with _MEMO_LOCK:
        _RECURSIVE_MEMO[cache_key] = result
        while len(_RECURSIVE_MEMO) > MAX_MEMO_ENTRIES:
            _RECURSIVE_MEMO.popitem(last=False)

    return dict(result)


# ---------------------------------------------------------------------------
# Pure-Stdlib 12x12 Hermitian Eigenvalues & Cross-File Synergy Engine
# ---------------------------------------------------------------------------

_POLE_INDEX: dict[str, int] = {p: i for i, p in enumerate(POLES_12)}


def _hermitian_eigenvalues_12(
    S: list[list[float]],
    A: list[list[float]],
    *,
    max_sweeps: int = 12,
) -> list[float]:
    """Compute exact real eigenvalues of 12x12 Hermitian H = S + iA (zero numpy).

    Embeds H isometrically into the 24x24 real symmetric matrix R = [[S, -A], [A, S]],
    diagonalizes via classical cyclic Jacobi sweeps (converging < 1e-9 in ~5 sweeps),
    and collapses the exact multiplicity-2 spectrum back to 12 eigenvalues sorted by |λ|.
    """
    n = 24
    R = [[0.0] * n for _ in range(n)]
    for i in range(12):
        si = S[i]
        ai = A[i]
        r_top = R[i]
        r_bot = R[i + 12]
        for j in range(12):
            v_s = si[j]
            v_a = ai[j]
            r_top[j] = v_s
            r_top[j + 12] = -v_a
            r_bot[j] = v_a
            r_bot[j + 12] = v_s

    for _ in range(max_sweeps):
        max_off = 0.0
        for p in range(n - 1):
            rp = R[p]
            for q in range(p + 1, n):
                apq = rp[q]
                abs_apq = abs(apq)
                if abs_apq > max_off:
                    max_off = abs_apq
                if abs_apq <= 1e-11:
                    continue
                app = rp[p]
                rq = R[q]
                aqq = rq[q]
                tau = (aqq - app) / (2.0 * apq)
                t = (1.0 / (tau + math.sqrt(1.0 + tau * tau))) if tau >= 0.0 else (-1.0 / (-tau + math.sqrt(1.0 + tau * tau)))
                c = 1.0 / math.sqrt(1.0 + t * t)
                s = t * c
                rp[p] = app - t * apq
                rq[q] = aqq + t * apq
                rp[q] = 0.0
                rq[p] = 0.0
                for k in range(n):
                    if k == p or k == q:
                        continue
                    rk = R[k]
                    rkp = rk[p]
                    rkq = rk[q]
                    new_p = c * rkp - s * rkq
                    new_q = s * rkp + c * rkq
                    rk[p] = new_p
                    rp[k] = new_p
                    rk[q] = new_q
                    rq[k] = new_q
        if max_off <= 1e-9:
            break

    diag = sorted(R[i][i] for i in range(n))
    # Every Hermitian eigenvalue appears twice in R; average adjacent pairs for 12 exact roots
    evals = [0.5 * (diag[2 * i] + diag[2 * i + 1]) for i in range(12)]
    evals.sort(key=lambda x: -abs(x))
    return evals


def _compute_file_12x12_with_key(
    text: str,
    *,
    events: Sequence[SkeletonEvent] | None = None,
) -> tuple[str, list[list[float]]]:
    ev_sig = "" if not events else f"|ev:{len(events)}:{events[0].event_id}:{events[-1].event_id}"
    key = hashlib.sha256((text + ev_sig).encode("utf-8", errors="replace")).hexdigest()[:24]
    with _MEMO_LOCK:
        cached = _MATRIX_MEMO.get(key)
        if cached is not None:
            _MATRIX_MEMO.move_to_end(key)
            return cached

    M = [[0.0] * 12 for _ in range(12)]
    for u in _split_units(text, events=events):
        pcounts = _score_unit_poles(u["text"])
        p1 = _dominant_primary_pole(pcounts)
        rel = Counter({k: v for k, v in pcounts.items() if k != p1 and k != "ENT"})
        if rel:
            p2 = sorted(rel.items(), key=lambda kv: (-kv[1], _POLE_INDEX[kv[0]]))[0][0]
        elif pcounts.get("ENT", 0) > 0 and p1 != "ENT":
            p2 = "ENT"
        else:
            p2 = p1
        M[_POLE_INDEX[p1]][_POLE_INDEX[p2]] += float(u["tokens"])

    pair = (key, M)
    with _MEMO_LOCK:
        _MATRIX_MEMO[key] = pair
        while len(_MATRIX_MEMO) > MAX_MEMO_ENTRIES:
            _MATRIX_MEMO.popitem(last=False)
    return pair


def compute_file_12x12_matrix(
    text: str,
    *,
    events: Sequence[SkeletonEvent] | None = None,
) -> list[list[float]]:
    """Compute (and LRU-memoize) a file's directed 12x12 relational token matrix M[i][j]."""
    _, M = _compute_file_12x12_with_key(text, events=events)
    return M


def _hermitian_purity_cached(cache_key: tuple[str, ...], M: Sequence[Sequence[float]]) -> dict[str, Any]:
    with _MEMO_LOCK:
        cached = _PURITY_MEMO.get(cache_key)
        if cached is not None:
            _PURITY_MEMO.move_to_end(cache_key)
            return cached
    res = hermitian_purity(M)
    with _MEMO_LOCK:
        _PURITY_MEMO[cache_key] = res
        while len(_PURITY_MEMO) > MAX_MEMO_ENTRIES * 2:
            _PURITY_MEMO.popitem(last=False)
    return res


def hermitian_purity(M: Sequence[Sequence[float]]) -> dict[str, Any]:
    """Compute Hermitian top-3 prime energy, dipole purity, active cells, and chirality."""
    tot = sum(sum(row) for row in M)
    if tot <= 0.0:
        return {"top3_pct": 100.0, "dipole_pct": 100.0, "cells": 0, "chirality_pct": 0.0}

    scale = 100.0 / tot
    S = [[0.0] * 12 for _ in range(12)]
    A = [[0.0] * 12 for _ in range(12)]
    cells = 0
    norm_s2 = 0.0
    norm_a2 = 0.0
    for i in range(12):
        for j in range(12):
            if M[i][j] > 0.0:
                cells += 1
            s_ij = 0.5 * (M[i][j] + M[j][i]) * scale
            a_ij = 0.5 * (M[i][j] - M[j][i]) * scale
            S[i][j] = s_ij
            A[i][j] = a_ij
            norm_s2 += s_ij * s_ij
            norm_a2 += a_ij * a_ij

    evals = _hermitian_eigenvalues_12(S, A)
    abs_e = [abs(x) for x in evals]
    e_sum = sum(abs_e) or 1.0
    top3 = round(100.0 * sum(abs_e[:3]) / e_sum, 1)
    dipole = round(100.0 * sum(abs_e[:2]) / e_sum, 1)
    chiral = round(100.0 * math.sqrt(norm_a2 / max(1e-12, norm_s2 + norm_a2)), 1)
    return {
        "top3_pct": top3,
        "dipole_pct": dipole,
        "cells": cells,
        "chirality_pct": chiral,
    }


def _add_matrices(A: Sequence[Sequence[float]], B: Sequence[Sequence[float]]) -> list[list[float]]:
    return [[A[i][j] + B[i][j] for j in range(12)] for i in range(12)]


def analyze_batch_synergy(
    sources_by_path: Mapping[str, str],
    events_by_path: Mapping[str, Sequence[SkeletonEvent]],
    anchor_path: str,
    *,
    fuse_threshold_pct: float = 0.5,
    duck_threshold_pct: float = -5.0,
) -> dict[str, Any]:
    """Classify batch siblings against ``anchor_path`` into split primes (FUSE) vs orthogonal (DUCK).

    - **FUSE (`delta_max_pct > +0.5%`):** Fusing ``anchor + sibling`` raises Hermitian prime purity
      above BOTH individual files (`4 + 9 = 13` split prime) -> keep pinned together on the shared bus.
    - **DUCK (`delta_avg_pct < -5.0%`):** Fusing ``anchor + sibling`` drops purity > 5% below their
      average (orthogonal concerns) -> aggressively duck sibling non-key symbols to ``[addr]``.
    - **NEUTRAL:** Standard multiband + task ranking.
    """
    paths = list(sources_by_path.keys())
    if len(paths) < 2 or anchor_path not in sources_by_path:
        return {
            "anchor": anchor_path,
            "anchor_purity_pct": 100.0,
            "fused_primes": [],
            "ducked_orthogonal": [],
            "neutral": [],
        }

    keyed = {p: _compute_file_12x12_with_key(sources_by_path[p], events=events_by_path.get(p)) for p in paths}
    purities = {p: _hermitian_purity_cached((keyed[p][0],), keyed[p][1]) for p in paths}
    k_anchor, m_anchor = keyed[anchor_path]
    p_anchor = purities[anchor_path]["top3_pct"]

    fused: list[dict[str, Any]] = []
    ducked: list[dict[str, Any]] = []
    neutral: list[dict[str, Any]] = []

    for p in paths:
        if p == anchor_path:
            continue
        k_sib, m_sib = keyed[p]
        p_sib = purities[p]["top3_pct"]
        pair_key = tuple(sorted((k_anchor, k_sib)))
        joint = _hermitian_purity_cached(pair_key, _add_matrices(m_anchor, m_sib))
        p_ab = joint["top3_pct"]
        delta_max = round(p_ab - max(p_anchor, p_sib), 1)
        delta_avg = round(p_ab - 0.5 * (p_anchor + p_sib), 1)
        rec = {
            "file": p,
            "file_purity_pct": p_sib,
            "joint_purity_pct": p_ab,
            "delta_max_pct": delta_max,
            "delta_avg_pct": delta_avg,
        }
        if delta_max > fuse_threshold_pct:
            fused.append(rec)
        elif delta_avg < duck_threshold_pct:
            ducked.append(rec)
        else:
            neutral.append(rec)

    fused.sort(key=lambda r: -r["delta_max_pct"])
    ducked.sort(key=lambda r: r["delta_avg_pct"])
    return {
        "anchor": anchor_path,
        "anchor_purity_pct": p_anchor,
        "fused_primes": fused,
        "ducked_orthogonal": ducked,
        "neutral": neutral,
    }


def analyze_additive_duality(
    sources_by_path: Mapping[str, str],
    events_by_path: Mapping[str, Sequence[SkeletonEvent]],
    *,
    min_func_tokens: int = 100,
    thin_ratio: float = 0.05,
    top_seams: int = 5,
) -> dict[str, Any]:
    """Additive Prism Synthesis: 12-band Major<->Minor closure + intra-file orthogonal bleed seams.

    Complements Subtractive Synergy (which ducks orthogonal siblings):
      1. **12-Band Closure:** Sums tokens across all 12 SE bands to detect missing/thin
         Major<->Minor harmonic complements (what still needs to be built/finished).
      2. **Intra-File Extraction Seams:** Leave-one-out Hermitian purity across functions
         inside each file reveals orthogonal functions whose extraction raises file purity.
    """
    band_tokens: Counter[str] = Counter()
    band_files: Counter[str] = Counter()
    for p, text in sources_by_path.items():
        b = infer_se_band(p)
        band_tokens[b] += estimate_tokens(text)
        band_files[b] += 1

    closed_pairs: list[dict[str, Any]] = []
    open_gaps: list[dict[str, Any]] = []
    active_pairs = 0

    for maj, _, mn, _ in SE_MAJOR_MINOR_PAIRS:
        tm = int(band_tokens[maj])
        tmin = int(band_tokens[mn])
        if tm == 0 and tmin == 0:
            continue
        active_pairs += 1
        if tm > 0 and tmin > 0:
            ratio = round(tmin / max(1, tm), 3)
            if ratio < thin_ratio:
                open_gaps.append(
                    {"pair": f"{maj}<->{mn}", "kind": "thin_minor", "missing": mn, "major_tokens": tm, "minor_tokens": tmin, "ratio": ratio}
                )
            elif ratio > (1.0 / max(1e-6, thin_ratio)):
                open_gaps.append(
                    {"pair": f"{maj}<->{mn}", "kind": "thin_major", "missing": maj, "major_tokens": tm, "minor_tokens": tmin, "ratio": ratio}
                )
            else:
                closed_pairs.append({"pair": f"{maj}<->{mn}", "major_tokens": tm, "minor_tokens": tmin, "ratio": ratio})
        elif tm > 0:
            open_gaps.append({"pair": f"{maj}<->{mn}", "kind": "missing_minor", "missing": mn, "major_tokens": tm, "minor_tokens": 0, "ratio": 0.0})
        else:
            open_gaps.append({"pair": f"{maj}<->{mn}", "kind": "orphan_minor", "missing": maj, "major_tokens": 0, "minor_tokens": tmin, "ratio": 0.0})

    # Intra-file orthogonal bleed: leave-one-out Hermitian purity over substantive functions
    extraction_seams: dict[str, dict[str, Any]] = {}
    for p, text in sources_by_path.items():
        evs = [
            e for e in events_by_path.get(p, ())
            if e.kind in ("func", "async_func", "method", "class") and e.raw_tokens >= min_func_tokens
        ]
        if len(evs) < 4:
            continue
        lines = text.splitlines()
        fn_entries: list[tuple[str, int, int, int, str, list[list[float]], float]] = []
        m_all = [[0.0] * 12 for _ in range(12)]
        for ev in evs:
            body = "\n".join(lines[ev.start_line - 1 : ev.end_line])
            fk, m_fn = _compute_file_12x12_with_key(body)
            p_self = _hermitian_purity_cached((fk,), m_fn)["top3_pct"]
            fn_entries.append((ev.event_id, ev.start_line, ev.end_line, ev.raw_tokens, fk, m_fn, p_self))
            m_all = _add_matrices(m_all, m_fn)

        all_key = ("all", *(e[4] for e in fn_entries))
        core_p = _hermitian_purity_cached(all_key, m_all)["top3_pct"]
        seams: list[dict[str, Any]] = []
        for eid, s_ln, e_ln, rtok, fk, m_fn, p_self in fn_entries:
            m_wo = [[m_all[i][j] - m_fn[i][j] for j in range(12)] for i in range(12)]
            p_wo = hermitian_purity(m_wo)["top3_pct"]
            gain = round(p_wo - core_p, 2)
            if gain > 0.0:
                seams.append(
                    {
                        "event_id": eid,
                        "lines": f"L{s_ln}-L{e_ln}",
                        "tokens": rtok,
                        "self_purity_pct": p_self,
                        "file_purity_gain_pct": gain,
                    }
                )
        if seams:
            seams.sort(key=lambda r: (-r["file_purity_gain_pct"], -r["tokens"]))
            extraction_seams[p] = {
                "core_purity_pct": core_p,
                "candidate_funcs": len(fn_entries),
                "top_seams": seams[:top_seams],
            }

    return {
        "active_bands": sum(1 for k in SE_BIN_KEYS if band_tokens[k] > 0),
        "band_tokens": {k: int(band_tokens[k]) for k in SE_BIN_KEYS if band_tokens[k] > 0},
        "closed_pairs": closed_pairs,
        "open_gaps": open_gaps,
        "closure_pct": round(100.0 * len(closed_pairs) / max(1, active_pairs), 1) if active_pairs else 100.0,
        "extraction_seams": extraction_seams,
    }
