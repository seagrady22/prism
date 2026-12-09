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
    "PROMPT_CHANNELS",
    "PhaseDeltaReport",
    "tokenize",
    "classify_bands",
    "octave_spectrum",
    "extract_phase_chords",
    "compute_phase_delta",
]

TOK_RX = re.compile(
    r"\n[ \t]*"
    r"|==|!=|<=|>=|->|:=|\*\*|//"
    r"|[A-Za-z_][A-Za-z0-9_]*"
    r"|\d+(?:\.\d+)?"
    r"|[^\sA-Za-z0-9_]"
)

_WORD_RX = re.compile(r"[A-Za-z][A-Za-z0-9_-]{1,}")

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


def classify_bands(tokens: Sequence[str]) -> tuple[list[str], dict[str, float]]:
    """Split tokens into 4 physical bands: red (syntax), amber (grammar),
    cyan (values), violet (rare concepts)."""
    n = max(len(tokens), 1)
    counts = Counter(tokens)
    ranked = [t for t, _ in counts.most_common()]
    rank_of = {t: i for i, t in enumerate(ranked)}
    v_size = max(len(ranked), 1)
    idf = {t: -math.log2(c / n) for t, c in counts.items()}
    bands: list[str] = []
    for tok in tokens:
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


def octave_spectrum(tokens: Sequence[str]) -> dict[str, dict[str, float | str | None]]:
    """Exact permutation-normalized Symbolic Wiener–Khinchin spectrum across octaves.

    Shuffled white-noise null control equals 1.00 across every band and octave.
    """
    n = len(tokens)
    if n < 8:
        return {}
    bands, idf = classify_bands(tokens)
    freqs = np.fft.rfftfreq(n, d=1.0)
    n_freq = len(freqs)
    pos_map: dict[str, list[int]] = {}
    band_map: dict[str, str] = {}
    for idx, (tok, b) in enumerate(zip(tokens, bands)):
        pos_map.setdefault(tok, []).append(idx)
        band_map[tok] = b

    obs = {b: np.zeros(n_freq, dtype=np.float64) for b in ("red", "amber", "cyan", "violet")}
    exp = {b: np.zeros(n_freq, dtype=np.float64) for b in ("red", "amber", "cyan", "violet")}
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
    for b in ("red", "amber", "cyan", "violet"):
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
