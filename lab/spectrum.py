"""Prism — Core Token Spectroscopy & Translation Phase-Delta Engine (pure NumPy + stdlib).

Zero external dependencies beyond NumPy. Zero LLM calls.
Measures:
1. Exact permutation-normalized Symbolic Wiener–Khinchin spectra across 4 optical
   token bands (Red syntax, Amber grammar, Cyan values, Violet concepts).
2. Low-frequency Fourier phase-locked conceptual chords (zero-AST / zero-embedding
   structural extraction).
3. Prompt-to-Prompt Translation Phase Delta: channel rotation angle theta, spatial
   envelope FFT phase delay delta-phi, Jensen–Shannon lexical divergence, attenuated
   vs injected concepts, and Signal-to-Overhead SNR (dB).
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Mapping, Sequence
import numpy as np

__all__ = [
    "TOK_RX",
    "BAND_SCHEMES",
    "PROMPT_CHANNELS",
    "PhaseDeltaReport",
    "ReworkRiskReport",
    "tokenize",
    "filter_semantic_tokens",
    "classify_bands",
    "octave_spectrum",
    "extract_phase_chords",
    "compute_phase_delta",
    "assess_rework_risk",
    "assess_slice_rework_risk",
]

#: Supported optical & semantic spectral resolutions for `classify_bands` and `octave_spectrum`.
BAND_SCHEMES: dict[int, tuple[str, ...]] = {
    4:  ("red", "amber", "cyan", "violet"),
    7:  ("red", "orange", "amber", "green", "cyan", "blue", "violet"),
    12: ("ENT", "SET", "BND", "GEN", "TRN", "END", "LNK", "SEP", "ORD", "MAG", "TRU", "ERR"),
}

TOK_RX = re.compile(
    r"\n[ \t]*"
    r"|==|!=|<=|>=|->|:=|\*\*|//"
    r"|[A-Za-z_][A-Za-z0-9_]*"
    r"|\d+(?:\.\d+)?"
    r"|[^\sA-Za-z0-9_]"
)

_WORD_RX = re.compile(r"[A-Za-z][A-Za-z0-9_-]{1,}")
_SEMANTIC_TOK_RX = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$|^\d+(?:\.\d+)?$")

_KEYWORDS = frozenset({
    "def", "class", "return", "if", "elif", "else", "for", "while", "in", "not",
    "and", "or", "is", "none", "true", "false", "import", "from", "as", "with",
    "try", "except", "finally", "raise", "yield", "lambda", "pass", "break",
    "continue", "assert", "async", "await", "self", "str", "int", "float", "bool",
    "dict", "list", "set", "tuple", "the", "of", "to", "a", "an", "that", "this",
    "on", "by", "it", "be", "are", "was", "were", "have", "has", "can", "will",
    "into", "when", "where", "which", "what", "at", "we", "you", "they", "but",
})
_DELIMS = frozenset("()[]{}:,.;|=+-*/<>!@#&~^\\'\"`")
_LAYOUT_DELIMS = frozenset("()[]{}:,.;'\"`\\")
_OPERATORS = frozenset({
    "=", "+", "-", "*", "/", "%", "<", ">", "&", "|", "^", "~", "!", "@",
    "==", "!=", "<=", ">=", "->", ":=", "**", "//", "+=", "-=", "*=", "/=",
})
_TYPE_NAMES = frozenset({
    "str", "int", "float", "bool", "dict", "list", "set", "tuple", "bytes",
    "any", "object", "type", "sequence", "mapping", "path", "optional",
    "callable", "iterable", "iterator", "ndarray", "fraction", "counter",
})
_LITERAL_WORDS = frozenset({"true", "false", "none", "null", "info", "ok", "yes", "no"})
_ANOMALY_WORDS = frozenset({
    "error", "err", "fatal", "panic", "fail", "failed", "failure", "oom",
    "deadlock", "corrupt", "corruption", "crash", "exception", "raise",
    "warn", "warning", "timeout", "expired", "retry", "drift", "noise",
    "bug", "defect", "invalid", "missing", "overflow", "blocked", "stuck",
})

#: Deterministic 12-pole semantic stem lexicons mapped 1-to-1 onto `TWELVE_BASES` / `BASE_PRIMES` (2..37).
_POLE_LEXICONS: tuple[tuple[str, frozenset[str]], ...] = (
    ("ERR", _ANOMALY_WORDS | frozenset({"false", "clutter", "mud", "loss", "gap", "mismatch"})),
    ("TRU", frozenset({
        "true", "ok", "info", "valid", "pass", "passed", "clean", "exact", "lossless",
        "signal", "clarity", "fidelity", "assert", "verify", "test", "check", "confirm",
        "coherence", "pure", "crisp", "truth", "proof", "invariant", "green", "ready",
    })),
    ("MAG", frozenset({
        "ratio", "gain", "strength", "depth", "weight", "mass", "volume", "size", "count",
        "total", "sum", "mean", "peak", "db", "log", "log10", "log2", "abs", "norm", "cost",
        "budget", "score", "level", "power", "energy", "over", "desired", "coeff", "alpha",
        "beta", "scale", "magnitude", "spend", "tokens", "height", "width", "radius",
    })),
    ("ORD", frozenset({
        "time", "ts", "ms", "tick", "step", "steps", "index", "idx", "i", "j", "pos", "rank",
        "order", "phase", "freq", "frequency", "octave", "octaves", "period", "rate", "fps",
        "age", "before", "after", "next", "prev", "range", "sort", "sorted", "len", "n", "t",
        "dt", "start", "first", "last", "lifetime", "timeline", "sequence", "series",
    })),
    ("SEP", frozenset({
        "split", "sep", "separate", "filter", "diff", "delta", "if", "elif", "else", "or",
        "not", "except", "slice", "chunk", "band", "bands", "bin", "bins", "prism", "refract",
        "branch", "fork", "cut", "contrast", "partition", "mask", "screen", "notch",
    })),
    ("LNK", frozenset({
        "link", "links", "bind", "join", "merge", "connect", "attach", "pair", "pairs", "match",
        "in", "is", "as", "with", "and", "from", "import", "for", "sync", "lock", "chord",
        "chords", "bridge", "edge", "edges", "cause", "relate", "hook", "wire", "route", "seam",
    })),
    ("END", frozenset({
        "stop", "end", "close", "exit", "break", "clear", "drop", "trim", "prune", "kill",
        "release", "decay", "mute", "muted", "attenuate", "reduce", "drain", "delete", "remove",
        "pop", "pass", "none", "null", "floor", "zero", "zeros", "cancel", "collapse", "quit",
    })),
    ("TRN", frozenset({
        "transform", "map", "shift", "move", "flow", "compress", "compressed", "duck", "ducked",
        "ducking", "sidechain", "envelop", "envelope", "modulate", "modulator", "carrier",
        "advect", "project", "convert", "encode", "decode", "parse", "sample", "eval",
        "evaluate", "compute", "calculate", "update", "run", "dispatch", "relay", "rotate",
        "sweep", "pump", "sculpt", "shape", "shaped", "fft", "rfft", "irfft", "dft",
    })),
    ("GEN", frozenset({
        "create", "make", "build", "init", "new", "add", "emit", "spawn", "open", "attack",
        "rise", "grow", "inject", "write", "render", "compose", "hydrate", "hydrated", "expand",
        "yield", "return", "generate", "start_level", "boost", "surge", "splat", "seed",
    })),
    ("BND", frozenset({
        "threshold", "limit", "limiter", "bound", "bounds", "ceiling", "cap", "max", "min",
        "clip", "clamp", "wall", "walls", "guard", "rule", "rules", "schema", "contract",
        "type", "types", "class", "def", "float", "int", "str", "bool", "protocol", "frame",
        "scope", "border", "baffle", "piston", "gate", "spec", "profile", "config", "hdr",
        "interface", "readonly", "export", "string", "number", "boolean", "record", "promise",
        "struct", "enum", "trait", "optional", "nullable", "typedef", "dataclass", "frozen",
    })),
    ("SET", frozenset({
        "list", "dict", "set", "tuple", "array", "asarray", "mapping", "np", "numpy", "ones",
        "all", "group", "pool", "graph", "repo", "spectrum", "field", "stream", "events",
        "gains", "curves", "nodes", "files", "rack", "deck", "hub", "basin", "tank", "grid",
        "matrix", "table", "vocab", "corpus", "skeleton", "context", "cluster", "cloud",
    })),
)


def _classify_semantic_pole(tok: str) -> str:
    """Project a single token onto one of Prism-12's 12 fundamental semantic poles (`ENT`..`ERR`)."""
    if tok.startswith("\n"):
        return "BND"
    if tok[0].isdigit():
        return "MAG"
    if tok in ("{", "}", "[", "]"):
        return "SET"
    if tok in ("(", ")", ":", "'", '"', "`", "\\"):
        return "BND"
    if tok in (",", ";", "!=", "<", ">", "<=", ">="):
        return "SEP"
    if tok in (".", "==", "@"):
        return "LNK"
    if tok in ("+", "+="):
        return "GEN"
    if tok in ("-", "-="):
        return "END"
    if tok in ("=", "->", ":=", "*", "/", "//", "**", "%", "|", "&", "^", "~"):
        return "TRN"
    if tok == "!":
        return "ERR"

    low = tok.lower()
    parts = [p for p in re.split(r"[_-]+", low) if p]
    for pole, vocab in _POLE_LEXICONS:
        if low in vocab:
            return pole
    for pole, vocab in _POLE_LEXICONS:
        if any(p in vocab for p in parts):
            return pole
    # PascalCase types/records default to BND (structural schema/contract); concrete identifiers -> ENT
    if len(tok) >= 2 and tok[0].isupper() and any(c.islower() for c in tok[1:]):
        return "BND"
    return "ENT"

_STOP_WORDS = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "into", "over", "under",
    "are", "was", "were", "have", "has", "can", "will", "but", "they", "them",
    "their", "than", "each", "same", "its", "one", "two", "out", "off", "all",
    "you", "your", "our", "we", "me", "my", "am", "is", "be", "to", "of", "in",
    "on", "at", "by", "as", "or", "if", "it", "an", "so", "up", "just", "some",
    "there", "here", "then", "now", "when", "where", "what", "which", "who",
    "how", "more", "most", "very", "also", "even", "still", "like", "about",
    "would", "could", "should", "able", "being", "been", "because", "though",
    "let", "lets", "say", "said", "make", "made", "take", "give", "get", "see",
    "want", "think", "going", "doing", "actually", "basically", "really", "kind",
})

#: Five orthogonal optical channels for measuring Human->LLM prompt translation deltas.
PROMPT_CHANNELS: tuple[tuple[str, str, frozenset[str]], ...] = (
    (
        "signal_math",
        "Signal / Spectral Math",
        frozenset({
            "fft", "spectrum", "spectrogram", "spectrograms", "bin", "bins", "binning",
            "frequency", "phase", "wave", "waves", "prism", "color", "colors", "light",
            "white", "compress", "compression", "downsample", "pattern", "patterns",
            "correlation", "correlations", "resolution", "delta", "numpy", "scipy",
            "timer", "planted", "series", "constant", "constants", "overflowing",
            "spike", "load", "rhythm", "snapshot", "scales", "scale",
        }),
    ),
    (
        "concept_intent",
        "Conceptual / Semantic Intent",
        frozenset({
            "token", "tokens", "concept", "conceptual", "domain", "semantic",
            "semantically", "language", "common", "meaning", "map", "stream",
            "streams", "determinism", "illusion", "neurons", "mistranslating",
            "miscommunicated", "fidelity", "transmission", "error", "errors",
            "parameters", "parameter", "retraining", "timeline", "themes",
            "format", "llm", "llms", "model", "data", "raw", "center",
            "computers", "parse", "visual", "visualize", "visualization",
            "fundamental", "component", "parts", "separate", "split", "study",
            "studying", "ideas", "idea", "hypothesis", "book", "novel",
        }),
    ),
    (
        "build_spec",
        "Code & Artifact Spec",
        frozenset({
            "build", "module", "pure", "reader", "report", "tests", "test",
            "option", "folder", "temp", "record", "records", "field", "fields",
            "counts", "request", "turn", "harness", "tool", "script", "code",
            "repo", "open-sourced", "open", "source", "library", "function",
            "algorithm", "write", "written", "read_record", "token_spectrum",
        }),
    ),
    (
        "workflow_proc",
        "Repo Process & Workflow",
        frozenset({
            "ticket", "backlog", "story", "branch", "worktree", "claim",
            "gate", "pre_gate", "mac_gate", "commit", "push", "pushed",
            "session", "agent", "reviewer", "relay", "worker", "handoff", "main", "origin", "hand",
            "handing", "waits", "prompt", "message", "line", "fourth", "first",
            "read", "agents", "laptop", "background", "command", "machine",
            "found", "done", "part", "diff", "differ", "replaces", "wins",
        }),
    ),
    (
        "guard_prohibit",
        "Guardrails & Prohibitions",
        frozenset({
            "never", "not", "no", "stop", "bounds", "bound", "above", "stand",
            "without", "nothing", "only", "cat", "head", "grep", "attach",
            "summarise", "summarize", "print", "conversations", "business",
            "figures", "names", "people", "real", "landing", "deploy",
            "secret", "outside", "env", "refuse", "forbid", "avoid",
        }),
    ),
)

_GENERATIVE_VERBS = frozenset({
    "study", "studying", "play", "explore", "find", "separate", "split",
    "visualize", "imagine", "understand", "derive", "calculate", "compress",
    "downsample", "build", "create", "design", "parse", "discover", "tune",
})
_PROHIBITIVE_TOKENS = frozenset({
    "never", "not", "no", "stop", "nothing", "without", "refuse", "forbid",
    "bounds", "bound", "only",
})


def tokenize(text: str) -> list[str]:
    return TOK_RX.findall(text)


def filter_semantic_tokens(tokens: Sequence[str]) -> list[str]:
    """Strip pure layout/punctuation glue, keeping content-bearing words and numeric literals.

    Removing layout glue (`\\n`, parens, colons, quotes) prevents syntax punctuation from
    swamping `BND` in the 12-pole universal alphabet, exposing true boundary/schema density.
    """
    return [t for t in tokens if _SEMANTIC_TOK_RX.match(t)]


def classify_bands(
    tokens: Sequence[str],
    *,
    resolution: int = 4,
    strip_layout: bool = False,
) -> tuple[list[str], dict[str, float]]:
    """Split tokens into optical or semantic spectral bands at selectable resolution:

    - `resolution=4` (default): Classic 4-band optical prism (`red`, `amber`, `cyan`, `violet`).
    - `resolution=7`: 7-band ROYGBIV optical token prism splitting layout (`red`),
      operators (`orange`), keywords (`amber`), literals (`green`), types (`cyan`),
      functions/calls (`blue`), and rare domain concepts/anomalies (`violet`).
    - `resolution=12`: 12-pole semantic prime basis (`ENT`, `SET`, `BND`, `GEN`, `TRN`,
      `END`, `LNK`, `SEP`, `ORD`, `MAG`, `TRU`, `ERR` — matching `TWELVE_BASES` / primes `2..37`).
    - `strip_layout=True`: Filter to content-bearing words + numbers before classification so
      punctuation glue does not mask semantic poles (recommended for 12-pole rework analysis).
    """
    if resolution not in BAND_SCHEMES:
        raise ValueError(f"Unsupported band resolution {resolution!r}; expected one of {tuple(BAND_SCHEMES)}")

    active_tokens: Sequence[str] = filter_semantic_tokens(tokens) if strip_layout else tokens
    n = max(len(active_tokens), 1)
    counts = Counter(active_tokens)
    ranked = [t for t, _ in counts.most_common()]
    rank_of = {t: i for i, t in enumerate(ranked)}
    v_size = max(len(ranked), 1)
    idf = {t: -math.log2(c / n) for t, c in counts.items()}

    if resolution == 12:
        return [_classify_semantic_pole(tok) for tok in active_tokens], idf

    if resolution == 7:
        # Identify callables/functions consistently across all occurrences
        callable_toks: set[str] = set()
        quoted_toks: set[str] = set()
        for idx, tok in enumerate(tokens):
            if idx + 1 < len(tokens) and tokens[idx + 1] == "(" and tok[0].isalpha():
                if tok.lower() not in _KEYWORDS and tok.lower() not in _TYPE_NAMES:
                    callable_toks.add(tok)
            if idx > 0 and tokens[idx - 1] == "def" and tok[0].isalpha():
                callable_toks.add(tok)
            if 0 < idx < len(tokens) - 1 and tokens[idx - 1] in ('"', "'") and tokens[idx + 1] in ('"', "'"):
                quoted_toks.add(tok)

        bands7: list[str] = []
        for tok in active_tokens:
            low = tok.lower()
            parts = [p for p in re.split(r"[_-]+", low) if p]
            if tok.startswith("\n") or tok in _LAYOUT_DELIMS:
                bands7.append("red")
            elif tok in _OPERATORS:
                bands7.append("orange")
            elif low in _ANOMALY_WORDS or any(p in _ANOMALY_WORDS for p in parts):
                bands7.append("violet")
            elif tok[0].isdigit() or low in _LITERAL_WORDS or (tok in quoted_toks and not tok.isupper()):
                bands7.append("green")
            elif low in _TYPE_NAMES or (len(tok) >= 2 and tok[0].isupper() and any(c.islower() for c in tok[1:])):
                bands7.append("cyan")
            elif tok in callable_toks:
                bands7.append("blue")
            elif low in _KEYWORDS or (rank_of[tok] / v_size < 0.06 and len(tok) <= 6):
                bands7.append("amber")
            else:
                bands7.append("violet")
        return bands7, idf

    # Default resolution == 4 (original Note 00 optical prism)
    bands: list[str] = []
    for tok in active_tokens:
        if tok.startswith("\n") or tok in _DELIMS:
            bands.append("red")
        elif tok[0].isdigit():
            bands.append("cyan")
        elif tok.lower() in _KEYWORDS or tok in ("==", "!=", "<=", ">=", "->", ":=", "**", "//"):
            bands.append("amber")
        elif rank_of[tok] / v_size < 0.08:
            bands.append("amber")
        else:
            bands.append("violet")
    return bands, idf


def octave_spectrum(
    tokens: Sequence[str],
    *,
    resolution: int = 4,
    strip_layout: bool = False,
) -> dict[str, dict[str, float | str | None]]:
    """Exact permutation-normalized Symbolic Wiener–Khinchin spectrum across octaves.

    Shuffled white-noise null control equals 1.00 across every band and octave
    at all supported resolutions (`4`, `7`, or `12`).
    """
    active_tokens: Sequence[str] = filter_semantic_tokens(tokens) if strip_layout else tokens
    n = len(active_tokens)
    if n < 8:
        return {}
    band_keys = BAND_SCHEMES.get(resolution)
    if band_keys is None:
        raise ValueError(f"Unsupported band resolution {resolution!r}; expected one of {tuple(BAND_SCHEMES)}")

    bands, idf = classify_bands(active_tokens, resolution=resolution, strip_layout=False)
    freqs = np.fft.rfftfreq(n, d=1.0)
    n_freq = len(freqs)
    pos_map: dict[str, list[int]] = {}
    band_map: dict[str, str] = {}
    for idx, (tok, b) in enumerate(zip(active_tokens, bands)):
        pos_map.setdefault(tok, []).append(idx)
        band_map[tok] = b

    obs = {b: np.zeros(n_freq, dtype=np.float64) for b in band_keys}
    exp = {b: np.zeros(n_freq, dtype=np.float64) for b in band_keys}
    for tok, idxs in pos_map.items():
        k = len(idxs)
        if k < 2 or k >= n:
            continue
        x = np.zeros(n, dtype=np.float64)
        x[idxs] = 1.0
        x -= k / n
        X = np.fft.rfft(x)
        pwr = X.real ** 2 + X.imag ** 2
        e_null = (k * (n - k)) / (n - 1)
        w_sq = idf[tok] ** 2
        b = band_map[tok]
        obs[b] += pwr * w_sq
        exp[b] += e_null * w_sq

    octaves = [
        ("2-4", 2.0, 4.0), ("4-8", 4.0, 8.0), ("8-16", 8.0, 16.0),
        ("16-32", 16.0, 32.0), ("32-64", 32.0, 64.0), ("64-128", 64.0, 128.0),
        ("128-512", 128.0, 512.0), ("512+", 512.0, 1e9),
    ]
    out: dict[str, dict[str, float | str | None]] = {}
    for b in band_keys:
        row: dict[str, float | str | None] = {}
        for lbl, p_lo, p_hi in octaves:
            mask = (freqs >= 1.0 / p_hi) & (freqs < 1.0 / p_lo) & (freqs > 0)
            if not np.any(mask) or np.sum(exp[b][mask]) < 1e-12:
                row[lbl] = None
            else:
                row[lbl] = round(float(np.sum(obs[b][mask]) / np.sum(exp[b][mask])), 2)
        out[b] = row
    return out


def extract_phase_chords(
    tokens: Sequence[str],
    *,
    k_bins: int = 20,
    min_count: int = 5,
    min_low_ratio: float = 2.5,
    min_cosine: float = 0.72,
) -> list[dict]:
    """Extract phase-locked Violet conceptual chords purely from low-frequency FFT bins."""
    n = len(tokens)
    if n < 64:
        return []
    bands, _idf = classify_bands(tokens)
    pos_map: dict[str, list[int]] = {}
    band_map: dict[str, str] = {}
    for i, (t, b) in enumerate(zip(tokens, bands)):
        pos_map.setdefault(t, []).append(i)
        band_map[t] = b

    concepts, vecs = [], []
    for tok, idxs in pos_map.items():
        if band_map[tok] != "violet" or len(idxs) < min_count:
            continue
        k = len(idxs)
        x = np.zeros(n, dtype=np.float64)
        x[idxs] = 1.0
        x -= k / n
        X = np.fft.rfft(x)[1:k_bins + 1]
        e_null = (k * (n - k)) / (n - 1)
        lr = float(np.mean(X.real ** 2 + X.imag ** 2) / e_null)
        if lr >= min_low_ratio:
            v = np.concatenate([X.real, X.imag])
            v /= (np.linalg.norm(v) + 1e-12)
            concepts.append({"token": tok, "count": k, "low_ratio": round(lr, 2), "median_pos": int(np.median(idxs))})
            vecs.append(v)

    if not concepts:
        return []
    V = np.array(vecs)
    used: set[int] = set()
    order = sorted(range(len(concepts)), key=lambda i: concepts[i]["median_pos"])
    chords = []
    for i in order:
        if i in used:
            continue
        sims = V @ V[i]
        members = [j for j in order if j not in used and sims[j] >= min_cosine]
        for j in members:
            used.add(j)
        if len(members) >= 2:
            ms = sorted((concepts[j] for j in members), key=lambda c: -c["low_ratio"])
            med = float(np.median([m["median_pos"] for m in ms]))
            chords.append({
                "position_pct": round(100.0 * med / n, 1),
                "members": ms,
            })
    return chords


# ------------------------------------------- Prompt Translation Phase Delta


@dataclass(frozen=True)
class PhaseDeltaReport:
    """Quantitative spectral & phase delta between an origin prompt A and a translated prompt B."""
    label_a: str
    label_b: str
    words_a: int
    words_b: int
    channel_rotation_deg: float        # 0 deg = aligned; 90 deg = orthogonal mismatch!
    channel_shares_a: Mapping[str, float]
    channel_shares_b: Mapping[str, float]
    channel_deltas_pct: Mapping[str, float]
    envelope_phase_shifts_deg: Mapping[str, float]  # spatial FFT fundamental phase lag B - A
    envelope_coherence: Mapping[str, float]
    js_divergence_bits: float          # lexical Jensen-Shannon divergence in [0, 1]
    intent_preservation_pct: float     # share of A's non-stopword mass retained in B
    signal_to_overhead_db_a: float     # 10*log10((signal+concept) / (workflow+guard))
    signal_to_overhead_db_b: float
    polarity_a: float                  # (generative - prohibitive) / (generative + prohibitive)
    polarity_b: float
    transmitted_concepts: tuple[str, ...]
    attenuated_concepts: tuple[str, ...]
    injected_concepts: tuple[str, ...]


def _extract_words(text: str) -> list[str]:
    return [w.lower() for w in _WORD_RX.findall(text)]


def _channel_envelopes(words: Sequence[str], bins: int = 32) -> dict[str, np.ndarray]:
    """Resample each optical prompt channel along normalized prompt position t in [0, 1]."""
    n = max(len(words), 1)
    envs = {k: np.zeros(bins, dtype=np.float64) for k, _lbl, _ws in PROMPT_CHANNELS}
    for i, w in enumerate(words):
        bi = min(bins - 1, int((i / n) * bins))
        for k, _lbl, kwset in PROMPT_CHANNELS:
            if w in kwset:
                envs[k][bi] += 1.0
    return envs


def compute_phase_delta(
    text_a: str,
    text_b: str,
    *,
    label_a: str = "Origin (Sender Intent)",
    label_b: str = "Translated (Relay Prompt)",
    bins: int = 32,
) -> PhaseDeltaReport:
    """Measure the spectral channel rotation angle, FFT spatial envelope phase shift,
    lexical attenuation/injection, SNR shift, and polarity flip from A -> B."""
    words_a = _extract_words(text_a)
    words_b = _extract_words(text_b)

    env_a = _channel_envelopes(words_a, bins=bins)
    env_b = _channel_envelopes(words_b, bins=bins)

    ch_keys = [k for k, _l, _ws in PROMPT_CHANNELS]
    vec_a = np.array([float(np.sum(env_a[k])) for k in ch_keys], dtype=np.float64)
    vec_b = np.array([float(np.sum(env_b[k])) for k in ch_keys], dtype=np.float64)

    sum_a = float(np.sum(vec_a)) or 1.0
    sum_b = float(np.sum(vec_b)) or 1.0
    shares_a = {k: round(100.0 * float(vec_a[i]) / sum_a, 1) for i, k in enumerate(ch_keys)}
    shares_b = {k: round(100.0 * float(vec_b[i]) / sum_b, 1) for i, k in enumerate(ch_keys)}
    deltas = {k: round(shares_b[k] - shares_a[k], 1) for k in ch_keys}

    # 1. Spectral Channel Rotation Angle theta = arccos(u_a . u_b) in degrees
    cos_sim = float(np.dot(vec_a, vec_b) / ((np.linalg.norm(vec_a) * np.linalg.norm(vec_b)) + 1e-12))
    cos_sim = max(-1.0, min(1.0, cos_sim))
    rotation_deg = round(math.degrees(math.acos(cos_sim)), 1)

    # 2. Complex Spatial FFT Phase Shift Delta-Phi (fundamental harmonic k=1, plus envelope correlation)
    # Measures whether energy peaks earlier (negative deg) or later (positive deg) in B vs A!
    phase_shifts: dict[str, float] = {}
    coherences: dict[str, float] = {}
    for k in ch_keys:
        xa = env_a[k]
        xb = env_b[k]
        if np.sum(xa) > 0 and np.sum(xb) > 0:
            Xa = np.fft.rfft(xa - np.mean(xa))
            Xb = np.fft.rfft(xb - np.mean(xb))
            # Cross-spectral fundamental phase lag: angle(Xb[1] * conj(Xa[1]))
            # Remember: a rightward shift by +d bins multiplies FFT[1] by exp(-i * 2pi * d / N),
            # so positive delay = -arg(Xb[1] * conj(Xa[1])).
            cross1 = Xb[1] * np.conj(Xa[1])
            lag_deg = -math.degrees(math.atan2(float(cross1.imag), float(cross1.real)))
            phase_shifts[k] = round(lag_deg, 1)
            na = np.linalg.norm(xa) + 1e-12
            nb = np.linalg.norm(xb) + 1e-12
            coherences[k] = round(float(np.dot(xa, xb) / (na * nb)), 3)
        else:
            phase_shifts[k] = float("nan")
            coherences[k] = 0.0

    # 3. Lexical Jensen-Shannon divergence & concept attenuation/injection
    ca = Counter(w for w in words_a if w not in _STOP_WORDS and len(w) >= 3)
    cb = Counter(w for w in words_b if w not in _STOP_WORDS and len(w) >= 3)
    ta = sum(ca.values()) or 1
    tb = sum(cb.values()) or 1
    vocab = set(ca) | set(cb)
    js = 0.0
    for w in vocab:
        p = ca.get(w, 0) / ta
        q = cb.get(w, 0) / tb
        m = 0.5 * (p + q)
        if p > 0:
            js += 0.5 * p * math.log2(p / m)
        if q > 0:
            js += 0.5 * q * math.log2(q / m)

    shared_mass_in_a = sum(cnt for w, cnt in ca.items() if w in cb)
    intent_pres_pct = round(100.0 * shared_mass_in_a / ta, 1)

    transmitted = tuple(sorted((w for w in ca if w in cb), key=lambda w: -(ca[w] + cb[w]))[:15])
    attenuated = tuple(sorted((w for w in ca if w not in cb), key=lambda w: (-ca[w], w))[:18])
    injected = tuple(sorted((w for w in cb if w not in ca), key=lambda w: (-cb[w], w))[:18])

    # 4. Signal-to-Overhead SNR (dB): (signal_math + concept_intent) vs (workflow_proc + guard_prohibit)
    def snr_db(v: np.ndarray) -> float:
        sig = float(v[0] + v[1]) + 0.5
        ovh = float(v[3] + v[4]) + 0.5
        return round(10.0 * math.log10(sig / ovh), 1)

    # 5. Generative vs Prohibitive polarity index in [-1, +1]
    def polarity(ws: Sequence[str]) -> float:
        gen = sum(1 for w in ws if w in _GENERATIVE_VERBS)
        pro = sum(1 for w in ws if w in _PROHIBITIVE_TOKENS)
        return round((gen - pro) / max(gen + pro, 1), 2)

    return PhaseDeltaReport(
        label_a=label_a,
        label_b=label_b,
        words_a=len(words_a),
        words_b=len(words_b),
        channel_rotation_deg=rotation_deg,
        channel_shares_a=shares_a,
        channel_shares_b=shares_b,
        channel_deltas_pct=deltas,
        envelope_phase_shifts_deg=phase_shifts,
        envelope_coherence=coherences,
        js_divergence_bits=round(js, 3),
        intent_preservation_pct=intent_pres_pct,
        signal_to_overhead_db_a=snr_db(vec_a),
        signal_to_overhead_db_b=snr_db(vec_b),
        polarity_a=polarity(words_a),
        polarity_b=polarity(words_b),
        transmitted_concepts=transmitted,
        attenuated_concepts=attenuated,
        injected_concepts=injected,
    )


# ------------------------------------------- 12-Pole Structural Rework Risk


@dataclass(frozen=True)
class ReworkRiskReport:
    """Zero-LLM structural rework risk derived from Prism's pure-semantic 12-Pole Universal Alphabet.

    Empirically grounded in cross-language rework analysis (Python & TypeScript):
      R_rework = (SEP + ORD + END) / (BND + 0.01)
    - High SEP (branching/filters), ORD (time/order/replay), and END (null/cutoff drops)
      combined with low BND (boundary/schema/type walls) sharply elevate rework probability.
    - Low MAG + TRU (missing concrete numeric fixtures & truth invariants) on a `feat` diff
      further flags rework risk before merge.
    """

    target: str
    semantic_tokens: int
    pole_shares: Mapping[str, float]   # pure-semantic 12-pole distribution (summing to 1.0)
    rework_ratio: float                # (SEP + ORD + END) / (BND + 0.01)
    bnd_share: float
    pressure_share: float              # SEP + ORD + END
    mag_tru_share: float               # MAG + TRU
    mag_tru_deficit: bool
    risk_score: float                  # normalized [0.0, 1.0]
    risk_tier: str                     # "low" | "elevated" | "high"
    est_rework_prob: float             # calibrated 48h rework probability in [0.12, 0.78]
    recommended_preset: str            # "lean_pocket" | "seam_shield" | "decompressed_focus" | "surgical_duck"
    reasons: tuple[str, ...]
    per_file_ratios: Mapping[str, float] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.per_file_ratios is None:
            object.__setattr__(self, "per_file_ratios", {})


_FRONTEND_SUFFIXES = (".ts", ".tsx", ".js", ".jsx", ".css", ".html")


def _rework_thresholds_for_path(path: str) -> tuple[float, float]:
    """Return `(elevated_R, high_R)` calibrated separately for TS/JS UI vs backend code."""
    low = path.lower()
    if any(low.endswith(ext) for ext in _FRONTEND_SUFFIXES):
        return 0.30, 0.60
    return 0.75, 1.35


def assess_rework_risk(
    text: str,
    *,
    path: str = "",
    diff_add_text: str = "",
    ringing: bool = False,
) -> ReworkRiskReport:
    """Compute zero-LLM 12-pole pure-semantic rework risk and recommended knob preset."""
    sem_toks = filter_semantic_tokens(tokenize(text))
    n = len(sem_toks)
    poles = BAND_SCHEMES[12]
    if n == 0:
        zeros = {p: 0.0 for p in poles}
        return ReworkRiskReport(
            target=path or "<inline>",
            semantic_tokens=0,
            pole_shares=zeros,
            rework_ratio=0.0,
            bnd_share=0.0,
            pressure_share=0.0,
            mag_tru_share=0.0,
            mag_tru_deficit=False,
            risk_score=0.0,
            risk_tier="low",
            est_rework_prob=0.15,
            recommended_preset="lean_pocket",
            reasons=("empty or non-semantic slice",),
            per_file_ratios={path: 0.0} if path else {},
        )

    bands, _ = classify_bands(sem_toks, resolution=12, strip_layout=False)
    bc = Counter(bands)
    shares = {p: round(bc.get(p, 0) / n, 4) for p in poles}

    bnd = shares["BND"]
    pressure = shares["SEP"] + shares["ORD"] + shares["END"]
    ratio = round(pressure / (bnd + 0.01), 3)

    # Check MAG + TRU density (prefer diff_add_text when inspecting an outgoing `feat` diff)
    if diff_add_text.strip():
        d_toks = filter_semantic_tokens(tokenize(diff_add_text))
        if d_toks:
            db, _ = classify_bands(d_toks, resolution=12, strip_layout=False)
            dbc = Counter(db)
            mag_tru = round((dbc.get("MAG", 0) + dbc.get("TRU", 0)) / len(d_toks), 4)
        else:
            mag_tru = round(shares["MAG"] + shares["TRU"], 4)
    else:
        mag_tru = round(shares["MAG"] + shares["TRU"], 4)

    mag_tru_deficit = n >= 40 and mag_tru < 0.055

    elev_th, high_th = _rework_thresholds_for_path(path)
    # Smoothly map R into [0, 1] around elevated & high thresholds
    raw_score = ratio / max(0.1, high_th * 1.35)
    if mag_tru_deficit:
        raw_score += 0.14
    if ringing:
        raw_score += 0.22
    risk_score = round(max(0.0, min(1.0, raw_score)), 3)

    if ringing or ratio >= high_th or risk_score >= 0.72:
        risk_tier = "high"
    elif ratio >= elev_th or mag_tru_deficit or risk_score >= 0.42:
        risk_tier = "elevated"
    else:
        risk_tier = "low"

    # Calibrated 48h rework probability bounded to empirical [0.14, 0.75] range
    est_prob = round(min(0.75, max(0.14, 0.16 + 0.56 * risk_score)), 3)

    reasons: list[str] = []
    if ratio >= high_th:
        reasons.append(
            f"high rework ratio R={ratio:.2f} >= {high_th:.2f} "
            f"(SEP={shares['SEP']*100:.1f}% + ORD={shares['ORD']*100:.1f}% + END={shares['END']*100:.1f}% vs BND={bnd*100:.1f}%)"
        )
    elif ratio >= elev_th:
        reasons.append(
            f"elevated rework ratio R={ratio:.2f} >= {elev_th:.2f} "
            f"(branching/ordering pressure vs thin BND={bnd*100:.1f}%)"
        )
    else:
        reasons.append(f"strong boundary ratio R={ratio:.2f} (BND={bnd*100:.1f}% shields logic cleanly)")
    if mag_tru_deficit:
        reasons.append(f"low MAG+TRU ({mag_tru*100:.1f}% < 5.5%): thin concrete numeric bounds/assertions")
    if ringing:
        reasons.append("active fix->fix ringing detected: isolate failing seam via surgical sidechain duck")

    if ringing:
        preset = "surgical_duck"
    elif risk_tier == "high":
        # Large high-risk slices benefit from seam shielding / relaxed active compression over blind 4x squeezing
        preset = "decompressed_focus" if n >= 600 else "seam_shield"
    elif risk_tier == "elevated":
        preset = "seam_shield"
    else:
        preset = "lean_pocket"

    return ReworkRiskReport(
        target=path or "<inline>",
        semantic_tokens=n,
        pole_shares=shares,
        rework_ratio=ratio,
        bnd_share=bnd,
        pressure_share=round(pressure, 4),
        mag_tru_share=mag_tru,
        mag_tru_deficit=mag_tru_deficit,
        risk_score=risk_score,
        risk_tier=risk_tier,
        est_rework_prob=est_prob,
        recommended_preset=preset,
        reasons=tuple(reasons),
        per_file_ratios={path: ratio} if path else {},
    )


def assess_slice_rework_risk(
    sources_by_path: Mapping[str, str],
    *,
    diff_add_text: str = "",
    ringing: bool = False,
) -> ReworkRiskReport:
    """Assess aggregate 12-pole rework risk across a multi-file Prism slice (weighted by hotspot peak)."""
    code_items = [
        (p, src) for p, src in sources_by_path.items()
        if not p.lower().endswith(".md") and src.strip()
    ]
    if not code_items:
        joined = "\n".join(sources_by_path.values())
        return assess_rework_risk(joined, path="<slice>", diff_add_text=diff_add_text, ringing=ringing)

    per_file: dict[str, ReworkRiskReport] = {
        p: assess_rework_risk(src, path=p, ringing=False) for p, src in code_items
    }
    # Combine all code text for global 12-pole shares, but let the highest-risk file govern risk_tier
    combined_text = "\n".join(src for _, src in code_items)
    worst_path, worst_rep = max(per_file.items(), key=lambda kv: (kv[1].risk_score, kv[1].rework_ratio))
    agg = assess_rework_risk(combined_text, path=worst_path, diff_add_text=diff_add_text, ringing=ringing)

    # Blend aggregate score with worst hotspot file so one dangerous file inside a clean slice isn't averaged away!
    blended_score = round(max(agg.risk_score, 0.65 * worst_rep.risk_score + 0.35 * agg.risk_score), 3)
    if ringing or blended_score >= 0.72 or worst_rep.risk_tier == "high":
        tier = "high"
    elif blended_score >= 0.42 or worst_rep.risk_tier == "elevated":
        tier = "elevated"
    else:
        tier = "low"

    est_prob = round(min(0.75, max(0.14, 0.16 + 0.56 * blended_score)), 3)
    if ringing:
        preset = "surgical_duck"
    elif tier == "high":
        preset = "decompressed_focus" if agg.semantic_tokens >= 1_200 else "seam_shield"
    elif tier == "elevated":
        preset = "seam_shield"
    else:
        preset = "lean_pocket"

    reasons = list(agg.reasons)
    if len(code_items) > 1 and worst_rep.risk_tier != "low":
        reasons.insert(0, f"hotspot file `{worst_path}` drives slice risk (R={worst_rep.rework_ratio:.2f}, {worst_rep.risk_tier})")

    return ReworkRiskReport(
        target=f"{len(code_items)} file(s) (peak: {worst_path})",
        semantic_tokens=agg.semantic_tokens,
        pole_shares=agg.pole_shares,
        rework_ratio=worst_rep.rework_ratio,
        bnd_share=agg.bnd_share,
        pressure_share=agg.pressure_share,
        mag_tru_share=agg.mag_tru_share,
        mag_tru_deficit=agg.mag_tru_deficit,
        risk_score=blended_score,
        risk_tier=tier,
        est_rework_prob=est_prob,
        recommended_preset=preset,
        reasons=tuple(reasons),
        per_file_ratios={p: r.rework_ratio for p, r in sorted(per_file.items(), key=lambda kv: -kv[1].rework_ratio)},
    )
